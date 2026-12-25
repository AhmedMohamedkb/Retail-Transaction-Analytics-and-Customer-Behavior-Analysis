"""Data quality checks after cleaning: row reconciliation, reject reasons, integrity of the Silver tables."""

from typing import Any, Dict

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def generate_data_quality_report(
    silver: Dict[str, DataFrame],
    quarantine_df: DataFrame,
    transform_stats: Dict[str, Any],
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Raise ValueError if rows went missing or Silver breaks an integrity rule; otherwise save the report."""
    # Row counts from the cleaning step (Silver rows = raw rows kept, i.e. the units of the order lines)
    bronze_rows = int(transform_stats["bronze_row_count"])
    # Rows that were kept
    silver_rows = int(transform_stats["silver_clean_row_count"])
    # Rows that were removed
    quarantine_rows = int(transform_stats["quarantine_rejected_row_count"])
    # Reconciliation: no row may be lost; every raw row is either kept (a unit in Silver) or rejected (Quarantine)
    if bronze_rows != silver_rows + quarantine_rows:
        raise ValueError(f"Row reconciliation failed: Bronze {bronze_rows} != Silver {silver_rows} + Quarantine {quarantine_rows}")

    # How many rows were rejected for each reason (most common first)
    reasons_df = (
        quarantine_df.groupBy("reject_reason").agg(F.count("*").alias("rejected_count"))
        .orderBy(F.col("rejected_count").desc())
    )
    # As a dictionary: reason -> rows
    reasons = {r["reject_reason"]: int(r["rejected_count"]) for r in reasons_df.collect()}

    # Integrity of the clean order items (one pass)
    items = silver["order_items"]
    s = items.agg(
        F.sum(F.when(F.col("customer_id").isNull() | F.col("product_id").isNull() | F.col("order_id").isNull(), 1)
              .otherwise(0)).alias("critical_nulls"),                  # must be 0
        F.sum(F.when(F.col("aisle") == "Unknown", 1).otherwise(0)).alias("rows_unknown_type"),
        F.sum(F.when(F.col("customer_age").isNull(), 1).otherwise(0)).alias("rows_without_age"),
        F.sum(F.when((F.col("quantity") < 1) | (F.col("spend") <= 0), 1).otherwise(0)).alias("bad_amounts"),
        F.countDistinct("basket_id").alias("baskets"),
        F.countDistinct("customer_id").alias("customers"),
    ).first().asDict()
    # the same article twice in the same basket must not survive cleaning (it became a quantity)
    duplicates_left = items.groupBy("order_id", "product_id").count().filter(F.col("count") > 1).count()
    # Stop the pipeline if the clean data breaks a rule
    if int(s["critical_nulls"] or 0) or duplicates_left or int(s["bad_amounts"] or 0):
        raise ValueError("Silver order items contain critical NULLs, repeated articles in a basket or bad amounts.")

    # Product catalog summary
    p = silver["products"].agg(
        F.count("*").alias("products"),
        F.sum(F.when(F.col("product_name").startswith("Unknown"), 1).otherwise(0)).alias("unknown_name"),
        F.sum(F.when(F.col("aisle") == "Unknown", 1).otherwise(0)).alias("unknown_type"),
        F.sum(F.when(F.col("description") == "", 1).otherwise(0)).alias("no_description"),
    ).first().asDict()
    # Count the customers and the missing ages
    c = silver["customers"].agg(F.count("*").alias("customers"),
                                F.sum(F.when(F.col("age").isNull(), 1).otherwise(0)).alias("no_age")).first()

    # Everything in one report
    report = {
        "original_bronze_row_count": bronze_rows,
        "clean_silver_row_count": silver_rows,
        "rejected_quarantine_row_count": quarantine_rows,
        "reconciliation_passed": True,
        "retention_rate_pct": round(silver_rows * 100.0 / max(bronze_rows, 1), 4),   # % of rows kept
        "rejection_reasons_breakdown": reasons,
        "orders_rejected_count": int(transform_stats.get("orders_rejected_count", 0)),
        "orders_rejection_reasons": transform_stats.get("orders_rejection_reasons", {}),
        "silver_tables": {
            "raw_rows_kept": silver_rows,
            "order_lines": int(transform_stats.get("silver_order_line_count", 0)),
            "rows_merged_into_quantity": int(transform_stats.get("rows_merged_into_quantity", 0)),
            "orders": int(transform_stats.get("silver_order_count", 0)),
            "products": int(p["products"] or 0),
            "customers_in_catalog": int(c["customers"] or 0),
            "baskets": int(s["baskets"] or 0),
            "customers": int(s["customers"] or 0),
        },
        "filled_values": {
            "products_without_name": int(p["unknown_name"] or 0),
            "products_with_unknown_type": int(p["unknown_type"] or 0),
            "products_without_description": int(p["no_description"] or 0),
            "order_lines_with_unknown_type": int(s["rows_unknown_type"] or 0),
            "customers_without_valid_age": int(c["no_age"] or 0),
            "order_lines_without_customer_age": int(s["rows_without_age"] or 0),
        },
        # the cleaning decisions in plain words (shown on the website and in the report)
        "transformation_decisions": [
            "Bronze keeps the raw files as text, plus source file name and load time; the transactions are stored "
            "in one folder per month.",
            "Purchase rows with an invalid date, customer id, article id, price or sales channel, or an article / "
            "customer missing from the other files, are moved to Quarantine with the reason.",
            "H&M writes one row per piece: identical rows (same customer, day and article) are merged into one order "
            "line with a quantity and the summed spend. Bronze rows = units in Silver + rows in Quarantine.",
            "A basket (order) = one customer's purchases on one day. Each basket gets its number in the customer's "
            "history, its day of week and the days since the previous basket.",
            "Each order line gets the article (name with colour, product type, section, product group) and the "
            "customer's age, so analytics never need to join again.",
            "An age outside 16-99 or a missing product type is kept as unknown; no purchase is dropped for it.",
        ],
    }
    # Save the report and the reject summary
    if save_outputs:
        # Save the report
        save_json_metrics(report, "data_quality_report.json")
        # Save the reasons for removing rows
        export_gold_dataframe(reasons_df, "quarantine_rejection_summary", save_parquet_gold=False)
    # Give back the report
    return report
