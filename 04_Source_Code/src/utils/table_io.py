"""Read/write Lakehouse tables (Bronze, Silver, Quarantine, Gold) in one place.

All layers are stored as Delta tables when storage.format = "delta" in settings.yaml, otherwise as plain Parquet.
Reading detects the format automatically from the folder (a Delta table has a `_delta_log/` sub-folder).
"""

from pathlib import Path
from typing import List, Optional, Union

from pyspark.sql import DataFrame, SparkSession


def _delta_enabled(spark: SparkSession) -> bool:
    """True when the Spark session was started with the Delta Lake extension."""
    # Check if Delta Lake is turned on
    return "DeltaSparkSessionExtension" in spark.conf.get("spark.sql.extensions", "")


def is_delta_table(path: Union[str, Path]) -> bool:
    """A folder is a Delta table when it has a _delta_log sub-folder (the transaction log)."""
    # A Delta table always has this log folder
    return (Path(path) / "_delta_log").is_dir()


def write_table(
    df: DataFrame,
    path: Union[str, Path],
    partition_by: Optional[List[str]] = None,
    mode: str = "overwrite",
) -> str:
    """Write a DataFrame as a Delta table (or Parquet if Delta is not enabled). Returns the format used."""
    # Delta when the session supports it, otherwise Parquet
    fmt = "delta" if _delta_enabled(df.sparkSession) else "parquet"
    # Prepare to save the table (Delta or Parquet)
    writer = df.write.format(fmt).mode(mode)
    if fmt == "delta" and mode == "overwrite":
        # A re-run may change the columns; Delta would otherwise (correctly) refuse a different schema.
        writer = writer.option("overwriteSchema", "true")
    if partition_by:                                          # one sub-folder per value of these columns
        writer = writer.partitionBy(*partition_by)
    # Write the files
    writer.save(str(path))
    # Give back the format that was used
    return fmt


def read_table(spark: SparkSession, path: Union[str, Path]) -> DataFrame:
    """Read a Delta or Parquet table folder."""
    # Pick the reader from the folder contents
    fmt = "delta" if is_delta_table(path) else "parquet"
    # Read the table
    return spark.read.format(fmt).load(str(path))
