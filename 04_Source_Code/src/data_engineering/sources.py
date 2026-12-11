"""Find and read the Instacart CSV files as raw text.

Files: orders, order_products (prior + train, read into ONE table with a `source_set` column), products, aisles,
departments. Plain CSV files are read directly; zipped copies (orders.csv.zip, ...) are unzipped once into a
temporary folder. Everything is read as text first, so a malformed value can never be silently dropped while
reading; types are checked later in the Silver step.
"""

import os                      # environment variables (DATA_DIR, DATA_UNZIP_DIR)
import tempfile                # the system temporary folder (for unzipped files)
import zipfile                 # to open .zip copies of the CSV files
from pathlib import Path       # file and folder paths
from typing import Any, Dict, List, Optional   # type hints only

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from src.utils.config import get_active_mode_config, load_config, resolve_path

# The columns of every source file, in the order they appear in the CSV header
COLUMNS = {
    "orders": ["order_id", "user_id", "eval_set", "order_number", "order_dow", "order_hour_of_day",
               "days_since_prior_order"],
    "order_products": ["order_id", "product_id", "add_to_cart_order", "reordered"],
    "products": ["product_id", "product_name", "aisle_id", "department_id"],
    "aisles": ["aisle_id", "aisle"],
    "departments": ["department_id", "department"],
}
# The five sources, in a fixed order
SOURCES = tuple(COLUMNS)


def _schema(name: str) -> StructType:
    """Spark schema of one source where every column is text (nothing is converted while reading)."""
    return StructType([StructField(c, StringType(), True) for c in COLUMNS[name]])


def _wanted(cfg: Dict[str, Any]) -> Dict[str, List[str]]:
    """File names of each source, taken from settings.yaml (order_products has two files)."""
    d = cfg["dataset"]
    return {"orders": [d["orders_file"]], "order_products": list(d["order_products_files"]),
            "products": [d["products_file"]], "aisles": [d["aisles_file"]], "departments": [d["departments_file"]]}


def _unzip_if_needed(base: Path, names: List[str]) -> Optional[Path]:
    """Return the folder that holds the plain CSV files.

    If `base` already has them, return `base`. If it only has name.csv.zip copies, unzip them once into a temporary
    folder and return that folder. If neither is there, return None."""
    if all((base / n).exists() for n in names):          # all plain CSV files are present
        return base
    if not all((base / f"{n}.zip").exists() for n in names):   # neither CSV nor zip copies: not this folder
        return None
    out = Path(os.environ.get("DATA_UNZIP_DIR", Path(tempfile.gettempdir()) / "instacart_raw"))
    out.mkdir(parents=True, exist_ok=True)                # create the target folder if needed
    for n in names:
        if not (out / n).exists():                        # unzip each file only once
            with zipfile.ZipFile(base / f"{n}.zip") as z:
                member = next(m for m in z.namelist() if m.endswith(n))   # the CSV inside the zip
                with z.open(member) as src, open(out / n, "wb") as dst:
                    while chunk := src.read(1 << 24):     # copy in 16 MB pieces (low memory use)
                        dst.write(chunk)
    return out


def discover_dataset_files(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Locate the files: first DATA_DIR (if set), then Kaggle inputs (/kaggle/input/...), then 01_Dataset/raw.

    Returns {source: [{filename, path, size_mb}, ...]} or {} when the files are not found."""
    cfg = cfg or load_config()
    wanted = _wanted(cfg)
    all_names = [n for names in wanted.values() for n in names]   # the six file names

    candidates: List[Path] = []                            # folders to look in, in order of preference
    if os.environ.get("DATA_DIR"):
        candidates.append(Path(os.environ["DATA_DIR"]))
    kaggle_root = Path("/kaggle/input")
    if kaggle_root.exists():                               # on Kaggle: any input folder that contains orders.csv
        for pattern in ("orders.csv", "orders.csv.zip"):
            candidates += [hit.parent for hit in sorted(kaggle_root.rglob(pattern))]
    candidates.append(resolve_path(cfg.get("paths", {}).get("local_raw_dir", "01_Dataset/raw")))

    for base in candidates:
        folder = _unzip_if_needed(base, all_names)
        if folder is None:                                 # files not in this folder: try the next one
            continue
        return {                                           # first folder that has every file wins
            k: [{"filename": n, "path": str((folder / n).resolve()),
                 "size_mb": round((folder / n).stat().st_size / (1024 * 1024), 2)} for n in names]
            for k, names in wanted.items()
        }
    return {}


def sample_bucket(col: str = "user_id") -> F.Column:
    """A number from 0 to 99 for each customer, used to take a fixed sample of customers.

    The hash is salted with 'sample' so it is independent of the hash that picks the held-out new customers
    (otherwise a 10 % sample would contain only new customers and no training data)."""
    return F.pmod(F.xxhash64(F.lit("sample"), F.trim(F.col(col))), F.lit(100))


def sample_filter(df: DataFrame, pct: Optional[float], col: str = "user_id") -> DataFrame:
    """Keep pct % of the customers. Whole customers are kept, so every kept customer keeps all their orders."""
    if not pct:                                            # no sample: keep everything
        return df
    return df.filter(sample_bucket(col) < F.lit(int(pct)))


def read_raw_sources(
    spark: SparkSession,
    cfg: Optional[Dict[str, Any]] = None,
    mode_override: Optional[str] = None,
    sources: Optional[Dict[str, DataFrame]] = None,
) -> Dict[str, DataFrame]:
    """Return {orders, order_products, products, aisles, departments} as raw text DataFrames.

    Each row also records which file it came from. `sources` lets the tests pass small in-memory tables instead of
    files."""
    cfg = cfg or load_config()
    mode_cfg = get_active_mode_config(cfg, mode_override)
    pct = mode_cfg.get("customer_sample_pct")              # None = all customers

    raw: Dict[str, DataFrame] = {}
    if sources is None:                                    # normal run: read the CSV files
        files = discover_dataset_files(cfg)
        if not files:
            raise FileNotFoundError(
                "Instacart files not found. On Kaggle, add the dataset 'psparks/instacart-market-basket-analysis' "
                "as notebook input (or put the six CSV files in <project>/01_Dataset/raw)."
            )
        for k in SOURCES:
            parts = []
            for f in files[k]:
                # header=True: first line is the header; quote/escape handle commas inside product names
                df = spark.read.csv(f["path"], header=True, schema=_schema(k), quote='"', escape='"')
                df = df.withColumn("_source_file", F.lit(f["filename"]))   # remember the file of every row
                if k == "order_products":
                    # prior file = earlier orders, train file = each customer's last order
                    df = df.withColumn("source_set", F.lit("train" if "train" in f["filename"] else "prior"))
                parts.append(df)
            # order_products has two files: stack them into one table
            raw[k] = parts[0] if len(parts) == 1 else parts[0].unionByName(parts[1])
    else:                                                  # tests: small tables given in memory
        for k in SOURCES:
            df = sources[k]
            for c in df.columns:
                df = df.withColumn(c, F.col(c).cast("string"))   # same as the files: everything as text
            if k == "order_products" and "source_set" not in df.columns:
                df = df.withColumn("source_set", F.lit("prior"))
            raw[k] = df.withColumn("_source_file", F.lit(f"in_memory_{k}.csv"))

    if pct:                                                # sample mode: keep pct % of the customers
        raw["orders"] = sample_filter(raw["orders"], pct)
        kept = raw["orders"].select(F.trim(F.col("order_id")).alias("_oid")).distinct()
        # keep only the order items of the kept orders (left_semi = filter, no columns added)
        raw["order_products"] = raw["order_products"].join(
            kept, F.trim(F.col("order_id")) == F.col("_oid"), "left_semi")
    return raw
