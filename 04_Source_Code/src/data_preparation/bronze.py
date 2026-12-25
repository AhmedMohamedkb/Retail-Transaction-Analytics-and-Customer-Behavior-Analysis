"""Bronze layer: an exact copy of the raw files, plus load metadata (Medallion architecture).

Columns stay as text; nothing is removed or changed. The transactions table (31.8 million rows) is split into one
folder per month of the purchase date (taken from the text of t_dat), so a later question about some months only
reads those folders.
"""

from typing import Any, Dict, Optional

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.data_preparation.read_raw_data import SOURCES, read_raw_sources
from src.utils.config import load_config
from src.utils.io_helpers import ensure_dir
from src.utils.table_io import read_table, write_table


def ingest_raw_to_bronze(
    spark: SparkSession,
    sources: Optional[Dict[str, DataFrame]] = None,
    cfg: Optional[Dict[str, Any]] = None,
    mode_override: Optional[str] = None,
    write_tables: bool = True,
) -> Dict[str, DataFrame]:
    """Return {transactions, articles, customers} Bronze DataFrames (Delta tables)."""
    # Read the settings if they were not given
    cfg = cfg or load_config()
    raw = read_raw_sources(spark, cfg=cfg, mode_override=mode_override, sources=sources)   # raw text tables
    # add the load time to every row (when the data entered the Lakehouse)
    bronze = {k: df.withColumn("_ingested_at", F.current_timestamp()) for k, df in raw.items()}
    # month of the purchase ("2019-07"), only used to split the stored table into folders
    bronze["transactions"] = bronze["transactions"].withColumn(
        "_month", F.coalesce(F.substring(F.trim(F.col("t_dat")), 1, 7), F.lit("unknown")))
    if not write_tables:                                   # tests / experiments: keep in memory only
        return bronze

    # The folder of the Bronze layer
    base = cfg.get("paths", {}).get("bronze_dir", "01_Dataset/lakehouse/bronze")
    # The stored tables will be kept here
    out = {}
    # Save the three tables one by one
    for k in SOURCES:
        path = ensure_dir(f"{base}/{k}")                   # one folder per table
        write_table(bronze[k], path, partition_by=["_month"] if k == "transactions" else None)
        out[k] = read_table(spark, path)                   # read back the stored table (later steps use it)
    return out
