"""Delta Lake tests (Lab 06): tables are written as Delta, schema is enforced, old versions can be restored."""

import pandas as pd
import pytest
from pyspark.sql import functions as F

from src.utils.table_io import write_table, read_table, is_delta_table


def test_write_table_creates_delta_table(spark, tmp_path):
    """write_table creates a real Delta table (with _delta_log)."""
    # Small table with two rows
    df = spark.createDataFrame(pd.DataFrame({"user_id": [1, 2], "event_type": ["view", "purchase"]}))
    path = tmp_path / "events"
    # Write it partitioned by event_type
    fmt = write_table(df, path, partition_by=["event_type"])
    # It is a Delta table and both rows can be read back
    assert fmt == "delta"
    assert is_delta_table(path)
    assert read_table(spark, path).count() == 2


def test_delta_schema_enforcement_and_time_travel(spark, tmp_path):
    """Delta rejects a wrong schema and can read an old version."""
    from delta.tables import DeltaTable

    # Write a first version (version 0) with three rows
    path = str(tmp_path / "demo")
    df = spark.createDataFrame(pd.DataFrame({"user_id": [1, 2, 3], "event_type": ["view", "purchase", "purchase"]}))
    write_table(df, path)

    # An append with an unexpected column must be rejected
    bad = df.limit(1).withColumn("coupon_code", F.lit("X"))
    with pytest.raises(Exception):
        bad.write.format("delta").mode("append").save(path)

    # Delete by mistake, then read the old version and restore it
    # Open the table to change it
    table = DeltaTable.forPath(spark, path)
    table.delete(F.col("event_type") == "purchase")
    # Only one row is left after the delete
    assert spark.read.format("delta").load(path).count() == 1
    # Version 0 still has the three rows
    assert spark.read.format("delta").option("versionAsOf", 0).load(path).count() == 3
    # Restore brings the three rows back
    table.restoreToVersion(0)
    assert spark.read.format("delta").load(path).count() == 3
