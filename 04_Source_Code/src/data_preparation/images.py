"""Product photos: quality check of every image with Spark, and small thumbnails for the website.

The images are most of the dataset's 34.56 GB (about 105,000 JPEG files in images/<first 3 digits>/<article>.jpg).
Spark reads every file twice, with its own built-in sources (no Python code runs on the workers):
    binaryFile  - the size of every file in bytes (only the file listing, not the content)
    image       - Spark decodes every JPEG and gives its width, height and colour channels; a file that does not
                  decode is kept as an invalid image (width -1), so broken photos are found
The result is a Silver image catalog (without the image bytes), linked to the articles:
    articles without a photo, photos of unknown articles, files that do not open, size distribution.
Thumbnails (160 px) are only made for the articles the website shows (rule items and best sellers), so the
website stays small.
"""

from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.io_helpers import ensure_dir, export_gold_dataframe, save_json_metrics
from src.utils.table_io import read_table, write_table


def _code(path_col: str) -> F.Column:
    """Article code from a file path: '.../images/010/0108775015.jpg' -> '0108775015'."""
    # Take the article code from the photo's file name
    return F.regexp_extract(F.col(path_col), r"([^/\\]+)\.jpg$", 1)


def run_image_catalog(
    spark: SparkSession,
    images_dir: Optional[str],
    products: DataFrame,
    cfg: Dict[str, Any],
    save_outputs: bool = True,
    write_tables: bool = True,
) -> Dict[str, Any]:
    """Read every image with Spark, check it, link it to the articles and save the image quality report."""
    if not images_dir or not Path(images_dir).exists():      # tests or a copy without photos: nothing to do
        report = {"images_found": False, "note": "No images folder found; the photo checks were skipped."}
        # No photos: save an empty report and stop
        if save_outputs:
            save_json_metrics(report, "image_quality_report.json")
        return {"report": report, "catalog": None}

    # every file and its size (the content column is not selected, so the bytes are not loaded here)
    sizes = (spark.read.format("binaryFile")
             .option("pathGlobFilter", "*.jpg").option("recursiveFileLookup", "true").load(images_dir)
             .select(_code("path").alias("article_code"), "path", F.col("length").alias("bytes")))
    # every image decoded by Spark; dropInvalid=false keeps the files that do not decode (width = -1)
    decoded = (spark.read.format("image").option("dropInvalid", "false")
               .option("pathGlobFilter", "*.jpg").option("recursiveFileLookup", "true").load(images_dir)
               .select(_code("image.origin").alias("article_code"), F.col("image.width").alias("width"),
                       F.col("image.height").alias("height"), F.col("image.nChannels").alias("channels")))
    # One row per photo: article, size and format
    catalog = (sizes.join(decoded, "article_code", "left")
               .withColumn("opens", F.coalesce(F.col("width") > 0, F.lit(False)))
               .withColumn("width", F.when(F.col("opens"), F.col("width")))
               .withColumn("height", F.when(F.col("opens"), F.col("height"))))
    if write_tables:                                          # store the catalog (no image bytes) as a Silver table
        base = cfg.get("paths", {}).get("silver_dir", "01_Dataset/lakehouse/silver")
        # The folder for the photo table
        path = ensure_dir(f"{base}/images")
        # Save the photo table
        write_table(catalog, path)
        catalog = read_table(spark, path)                     # later checks read the stored catalog
    catalog = catalog.cache()

    # The articles and their sections
    arts = products.select("article_code", "product_id", "department")
    # Count the photos and measure their sizes
    s = catalog.agg(
        F.count("*").alias("images"), F.sum("bytes").alias("bytes"),
        F.sum(F.when(~F.col("opens"), 1).otherwise(0)).alias("broken"),
        F.expr("percentile_approx(width, 0.5)").alias("median_width"),
        F.expr("percentile_approx(height, 0.5)").alias("median_height"),
        F.round(F.avg("bytes") / 1024, 1).alias("avg_kb"),
    ).first().asDict()
    # Articles without a photo
    no_photo = arts.join(catalog.select("article_code"), "article_code", "left_anti")
    # Photos that belong to no article
    unknown = catalog.join(arts.select("article_code"), "article_code", "left_anti").count()
    # Count all the articles
    n_articles = int(arts.count())
    # Count the articles without a photo
    n_no_photo = int(no_photo.count())
    # share of articles with a photo, per section (are some sections photographed less?)
    by_section = (arts.join(catalog.select("article_code", "opens"), "article_code", "left")
                  .groupBy("department")
                  .agg(F.count("*").alias("articles"),
                       F.round(F.avg(F.when(F.col("opens"), 1.0).otherwise(0.0)) * 100, 2).alias("with_photo_pct"))
                  .orderBy(F.col("articles").desc()))
    # image file sizes in 50 KB steps (for a chart)
    size_dist = (catalog.withColumn("kb_bucket", (F.floor(F.col("bytes") / 51200) * 50).cast("int"))
                 .groupBy("kb_bucket").agg(F.count("*").alias("images")).orderBy("kb_bucket"))

    # Put all the numbers in one report
    report = {
        "images_found": True,
        "images_read": int(s["images"] or 0),
        "total_image_gb": round(int(s["bytes"] or 0) / 1e9, 2),
        "average_image_kb": float(s["avg_kb"] or 0),
        "broken_images": int(s["broken"] or 0),
        "median_width_px": s["median_width"], "median_height_px": s["median_height"],
        "articles": n_articles,
        "articles_without_photo": n_no_photo,
        "articles_with_photo_pct": round((n_articles - n_no_photo) * 100.0 / max(n_articles, 1), 2),
        "photos_of_unknown_articles": int(unknown),
        "note": "Every image file was read by Spark: binaryFile for the file sizes and the built-in image source, "
                "which decodes each JPEG, for the width, height and validity.",
    }
    # Save the report and the tables
    if save_outputs:
        save_json_metrics(report, "image_quality_report.json")
        export_gold_dataframe(by_section, "image_coverage_by_section", save_parquet_gold=False)
        export_gold_dataframe(size_dist, "image_size_distribution", save_parquet_gold=False)
    # Give back the report and the photo table
    return {"report": report, "catalog": catalog}


def make_thumbnails(images_dir: Optional[str], article_codes: Iterable[str], out_dir: Path, size: int = 160) -> int:
    """Small JPEG copies (longest side `size` px) of the given articles' photos; returns how many were made."""
    # Stop if there is no photos folder
    if not images_dir:
        return 0
    from PIL import Image
    # Make the output folder
    out_dir.mkdir(parents=True, exist_ok=True)
    # Counter of the photos made
    made = 0
    # Go through the articles one by one
    for code in sorted(set(article_codes)):
        src = Path(images_dir) / code[:3] / f"{code}.jpg"     # H&M layout: images/010/0108775015.jpg
        if not src.exists():
            continue
        # Try to open the photo
        try:
            with Image.open(src) as im:
                # Use normal RGB colours
                im = im.convert("RGB")
                # Make the photo smaller
                im.thumbnail((size, size))
                # Save it as a JPEG
                im.save(out_dir / f"{code}.jpg", "JPEG", quality=85, optimize=True)
                made += 1
        except Exception:                                     # a broken photo is simply skipped
            continue
    # Give back how many photos were made
    return made
