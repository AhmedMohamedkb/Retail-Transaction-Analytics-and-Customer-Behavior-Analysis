"""Find and read the H&M files as raw text.

H&M Personalized Fashion Recommendations (Kaggle competition data, 34.56 GB):
    transactions_train.csv   one row per article bought: t_dat, customer_id, article_id, price, sales_channel_id
    articles.csv             one row per article: name, product type, section, colour, ... (25 columns)
    customers.csv            one row per customer: age, club member status, fashion news, ...
    images/                  about 105,000 product photos (images/<first 3 digits>/<article_id>.jpg)

Everything is read as text first, so a malformed value can never be silently dropped while reading; types are
checked later in the Silver step.
"""

import os                      # environment variable DATA_DIR
from pathlib import Path       # file and folder paths
from typing import Any, Dict, List, Optional   # type hints only

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from src.utils.config import get_active_mode_config, load_config, resolve_path

# The columns of every CSV file, in the order they appear in the header
COLUMNS = {
    "transactions": ["t_dat", "customer_id", "article_id", "price", "sales_channel_id"],
    "articles": ["article_id", "product_code", "prod_name", "product_type_no", "product_type_name",
                 "product_group_name", "graphical_appearance_no", "graphical_appearance_name", "colour_group_code",
                 "colour_group_name", "perceived_colour_value_id", "perceived_colour_value_name",
                 "perceived_colour_master_id", "perceived_colour_master_name", "department_no", "department_name",
                 "index_code", "index_name", "index_group_no", "index_group_name", "section_no", "section_name",
                 "garment_group_no", "garment_group_name", "detail_desc"],
    "customers": ["customer_id", "FN", "Active", "club_member_status", "fashion_news_frequency", "age",
                  "postal_code"],
}
# The three tables, in a fixed order
SOURCES = tuple(COLUMNS)


def _schema(name: str) -> StructType:
    """Spark schema of one file where every column is text (nothing is converted while reading)."""
    # Read every column as text; the types are fixed later in Silver
    return StructType([StructField(c, StringType(), True) for c in COLUMNS[name]])


def _wanted(cfg: Dict[str, Any]) -> Dict[str, str]:
    """File name of each table, taken from settings.yaml."""
    # Names of the files from the settings
    d = cfg["dataset"]
    return {"transactions": d["transactions_file"], "articles": d["articles_file"], "customers": d["customers_file"]}


def _folder_size_mb(folder: Path) -> float:
    """Total size of all files in a folder (and its sub-folders), in MB."""
    # Add up the size of all files and turn it into MB
    return round(sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / (1024 * 1024), 1)


def discover_dataset_files(cfg: Optional[Dict[str, Any]] = None, measure_images: bool = False) -> Dict[str, Any]:
    """Locate the files: first DATA_DIR (if set), then Kaggle inputs (/kaggle/input/...), then 01_Dataset/raw.

    Returns {table: {filename, path, size_mb}, ..., "images": {path, size_mb or None}} or {} when not found.
    Measuring the image folder walks 105,000 files, so it is only done when measure_images is True."""
    # Read the settings if they were not given
    cfg = cfg or load_config()
    # The files we are looking for
    wanted = _wanted(cfg)

    candidates: List[Path] = []                            # folders to look in, in order of preference
    if os.environ.get("DATA_DIR"):
        # First choice: a folder given by the user
        candidates.append(Path(os.environ["DATA_DIR"]))
    # Second choice: the Kaggle inputs
    kaggle_root = Path("/kaggle/input")
    if kaggle_root.exists():                               # on Kaggle: any input folder that holds the transactions
        candidates += [hit.parent for hit in sorted(kaggle_root.rglob(wanted["transactions"]))]
    # Last choice: the data folder of the project
    candidates.append(resolve_path(cfg.get("paths", {}).get("local_raw_dir", "01_Dataset/raw")))

    # Check the folders one by one
    for base in candidates:
        if not all((base / n).exists() for n in wanted.values()):   # files not in this folder: try the next one
            continue
        # Save the path, name and size of each file
        out: Dict[str, Any] = {
            k: {"filename": n, "path": str((base / n).resolve()),
                "size_mb": round((base / n).stat().st_size / (1024 * 1024), 2)}
            for k, n in wanted.items()
        }
        # The photos folder next to the files
        images = base / cfg["dataset"].get("images_dir", "images")
        out["images"] = {"path": str(images.resolve()) if images.exists() else None,
                         "size_mb": _folder_size_mb(images) if (measure_images and images.exists()) else None}
        # All files were found, so stop searching
        return out
    # Nothing was found
    return {}


def sample_bucket(col: str = "customer_id") -> F.Column:
    """A number from 0 to 99 for each customer, used to take a fixed sample of customers.

    The hash is salted with 'sample' so it is independent of the hash that picks the held-out new customers
    (otherwise a 10 % sample would contain only new customers and no training data)."""
    # Give each customer a fixed number from 0 to 99
    return F.pmod(F.xxhash64(F.lit("sample"), F.trim(F.col(col))), F.lit(100))


def sample_filter(df: DataFrame, pct: Optional[float], col: str = "customer_id") -> DataFrame:
    """Keep pct % of the customers. Whole customers are kept, so every kept customer keeps all their purchases."""
    if not pct:                                            # no sample: keep everything
        return df
    # Keep only the customers under the chosen percent
    return df.filter(sample_bucket(col) < F.lit(int(pct)))


def read_raw_sources(
    spark: SparkSession,
    cfg: Optional[Dict[str, Any]] = None,
    mode_override: Optional[str] = None,
    sources: Optional[Dict[str, DataFrame]] = None,
) -> Dict[str, DataFrame]:
    """Return {transactions, articles, customers} as raw text DataFrames.

    Each row also records which file it came from. `sources` lets the tests pass small in-memory tables instead of
    files."""
    # Read the settings if they were not given
    cfg = cfg or load_config()
    # Settings of the chosen mode
    mode_cfg = get_active_mode_config(cfg, mode_override)
    pct = mode_cfg.get("customer_sample_pct")              # None = all customers

    # The three tables will be stored here
    raw: Dict[str, DataFrame] = {}
    if sources is None:                                    # normal run: read the CSV files
        files = discover_dataset_files(cfg)
        # Stop if the files are missing
        if not files:
            raise FileNotFoundError(
                "H&M files not found. On Kaggle, add the competition data 'h-and-m-personalized-fashion-"
                "recommendations' as notebook input (or put the three CSV files in <project>/01_Dataset/raw)."
            )
        for k in SOURCES:
            # header=True: first line is the header; quote/escape handle commas inside product descriptions;
            # multiLine: a product description can contain a line break inside its quotes
            df = spark.read.csv(files[k]["path"], header=True, schema=_schema(k), quote='"', escape='"',
                                multiLine=(k == "articles"))
            raw[k] = df.withColumn("_source_file", F.lit(files[k]["filename"]))   # remember the file of every row
    else:                                                  # tests: small tables given in memory
        for k in SOURCES:
            # Use the tables given by the tests
            df = sources[k]
            # Turn every column into text
            for c in df.columns:
                df = df.withColumn(c, F.col(c).cast("string"))   # same as the files: everything as text
            raw[k] = df.withColumn("_source_file", F.lit(f"in_memory_{k}.csv"))

    if pct:                                                # sample mode: keep pct % of the customers
        raw["transactions"] = sample_filter(raw["transactions"], pct)
        raw["customers"] = sample_filter(raw["customers"], pct)
    # Give back the three raw tables
    return raw
