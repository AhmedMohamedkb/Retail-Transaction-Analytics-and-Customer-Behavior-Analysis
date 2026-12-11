"""Bronze layer: an exact copy of the raw files, plus load metadata (Medallion architecture).

Columns stay as text; nothing is removed or changed. order_products (prior + train files) is partitioned by the
file it came from (source_set = prior / train).
"""

from typing import Any, Dict, Optional

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.data_engineering.sources import SOURCES, read_raw_sources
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
    """Return {orders, order_products, products, aisles, departments} Bronze DataFrames (Delta tables)."""
    cfg = cfg or load_config()
    raw = read_raw_sources(spark, cfg=cfg, mode_override=mode_override, sources=sources)   # raw text tables
    # add the load time to every row (when the data entered the Lakehouse)
    bronze = {k: df.withColumn("_ingested_at", F.current_timestamp()) for k, df in raw.items()}
    if not write_tables:                                   # tests / experiments: keep in memory only
        return bronze

    base = cfg.get("paths", {}).get("bronze_dir", "01_Dataset/lakehouse/bronze")
    out = {}
    for k in SOURCES:
        path = ensure_dir(f"{base}/{k}")                   # one folder per table
        # order_products is split into sub-folders by source_set (prior / train)
        write_table(bronze[k], path, partition_by=["source_set"] if k == "order_products" else None)
        out[k] = read_table(spark, path)                   # read back the stored table (later steps use it)
    return out
