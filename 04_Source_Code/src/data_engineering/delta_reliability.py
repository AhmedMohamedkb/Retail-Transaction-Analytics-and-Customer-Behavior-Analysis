"""Delta Lake reliability checks on the project's own Silver data.

1. History: every write to a Delta table is a numbered version.
2. Schema enforcement: appending rows with an unexpected column is rejected.
3. Schema evolution: the same append succeeds only when we explicitly allow it (mergeSchema).
4. Time travel + restore: delete rows by mistake, read the old version, restore it.

Works on a small copy of the Silver order items (01_Dataset/lakehouse/delta_demo/silver_sample),
so the real tables are never modified.
"""

from typing import Any, Dict

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.config import resolve_path
from src.utils.io_helpers import save_json_metrics
from src.utils.table_io import is_delta_table


def _history_rows(spark: SparkSession, path: str):
    """List of (version, operation) of a Delta table, oldest first."""
    from delta.tables import DeltaTable
    hist = DeltaTable.forPath(spark, path).history().select("version", "operation").orderBy("version")
    return [{"version": int(r["version"]), "operation": str(r["operation"])} for r in hist.collect()]


def run_delta_reliability_checks(
    spark: SparkSession,
    silver_df: DataFrame,
    sample_rows: int = 1000,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Run the four Delta Lake checks and save the results."""
    silver_path = resolve_path("01_Dataset/lakehouse/silver/order_items")
    if not is_delta_table(silver_path):                       # Parquet mode: nothing to check
        report = {"delta_enabled": False, "note": "Silver is not stored as a Delta table; checks skipped."}
        if save_outputs:
            save_json_metrics(report, "delta_reliability_report.json")
        return report

    from delta.tables import DeltaTable

    # 1. History of the real Silver table (written by the pipeline)
    silver_history = _history_rows(spark, str(silver_path))

    # Small demo copy (1,000 rows) so we can break things safely
    demo_path = str(resolve_path("01_Dataset/lakehouse/delta_demo/silver_sample"))
    cols = ["order_id", "customer_id", "product_id", "product_name", "department", "reordered"]
    order = ["order_id", "product_id"]
    # the section with the most order lines is the one "deleted by mistake" below
    target = silver_df.groupBy("department").count().orderBy(F.col("count").desc(), "department").first()["department"]
    n_target = sample_rows // 3   # make sure the "mistaken delete" removes something
    sample = (
        silver_df.filter(F.col("department") == target).select(*cols).orderBy(*order).limit(n_target)
        .unionByName(
            silver_df.filter(F.col("department") != target).select(*cols).orderBy(*order).limit(sample_rows - n_target)
        )
    )
    sample.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(demo_path)
    v0_count = spark.read.format("delta").load(demo_path).count()

    # 2. Schema enforcement: rows with an extra column must be rejected
    bad_rows = sample.limit(5).withColumn("coupon_code", F.lit("SAVE10"))
    try:
        bad_rows.write.format("delta").mode("append").save(demo_path)
        schema_rejected, schema_error = False, ""
    except Exception as exc:  # Delta raises an AnalysisException: schema mismatch
        schema_rejected, schema_error = True, str(exc).splitlines()[0][:300]

    # 3. Schema evolution: the same rows are accepted when we explicitly allow new columns
    bad_rows.write.format("delta").mode("append").option("mergeSchema", "true").save(demo_path)
    after_merge = spark.read.format("delta").load(demo_path)
    merge_added_column = "coupon_code" in after_merge.columns
    count_after_merge = after_merge.count()

    # 4. A mistake (delete every produce item), then time travel and restore
    table = DeltaTable.forPath(spark, demo_path)
    version_before_delete = int(table.history(1).collect()[0]["version"])   # latest version before the mistake
    table.delete(F.col("department") == target)
    count_after_delete = spark.read.format("delta").load(demo_path).count()
    count_time_travel = (                                     # read the table as it was before the delete
        spark.read.format("delta").option("versionAsOf", version_before_delete).load(demo_path).count()
    )
    table.restoreToVersion(version_before_delete)             # undo the mistake
    count_after_restore = spark.read.format("delta").load(demo_path).count()

    report = {
        "delta_enabled": True,
        "silver_table_history": silver_history,
        "demo_table": demo_path,
        "demo_initial_rows": int(v0_count),
        "schema_enforcement": {
            "append_with_extra_column_rejected": schema_rejected,
            "error_message": schema_error,
        },
        "schema_evolution": {
            "append_with_mergeSchema_succeeded": merge_added_column,
            "rows_after_append": int(count_after_merge),
        },
        "time_travel_and_restore": {
            "version_before_mistake": version_before_delete,
            "mistake": f"deleted every order line of the {target} section",
            "rows_after_mistaken_delete": int(count_after_delete),
            "rows_read_with_versionAsOf": int(count_time_travel),
            "rows_after_restore": int(count_after_restore),
            "restore_recovered_all_rows": int(count_after_restore) == int(count_time_travel),
        },
        "demo_table_history": _history_rows(spark, demo_path),
    }
    if save_outputs:
        save_json_metrics(report, "delta_reliability_report.json")
    return report
