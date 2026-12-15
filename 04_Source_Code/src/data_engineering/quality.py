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
    # Row counts from the cleaning step
    bronze_rows = int(transform_stats["bronze_row_count"])
    silver_rows = int(transform_stats["silver_clean_row_count"])
    quarantine_rows = int(transform_stats["quarantine_rejected_row_count"])
    # Reconciliation: no row may be lost; every raw row is either clean (Silver) or rejected (Quarantine)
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
        F.sum(F.when(F.col("department") == "missing", 1).otherwise(0)).alias("rows_missing_department"),
        F.countDistinct("basket_id").alias("baskets"),
        F.countDistinct("customer_id").alias("customers"),
    ).first().asDict()
    # the same product twice in the same order must not survive cleaning
    duplicates_left = items.groupBy("order_id", "product_id").count().filter(F.col("count") > 1).count()
    # Stop the pipeline if the clean data breaks a rule
    if int(s["critical_nulls"] or 0) or duplicates_left:
        raise ValueError("Silver order items contain critical NULLs or duplicate products in an order.")

    # Product catalog summary
    p = silver["products"].agg(
        F.count("*").alias("products"),
        F.sum(F.when(F.col("product_name") == "Unknown", 1).otherwise(0)).alias("unknown_name"),
        F.sum(F.when(F.col("department") == "missing", 1).otherwise(0)).alias("missing_department"),
        F.sum(F.when(F.col("is_organic"), 1).otherwise(0)).alias("organic"),
    ).first().asDict()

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
            "order_items": silver_rows,
            "orders": int(transform_stats.get("silver_order_count", 0)),
            "products": int(p["products"] or 0),
            "baskets": int(s["baskets"] or 0),
            "customers": int(s["customers"] or 0),
        },
        "filled_values": {
            "products_without_name": int(p["unknown_name"] or 0),
            "products_in_department_missing": int(p["missing_department"] or 0),
            "items_in_department_missing": int(s["rows_missing_department"] or 0),
            "organic_products": int(p["organic"] or 0),
        },
        # the cleaning decisions in plain words (shown on the website and in the report)
        "transformation_decisions": [
            "Bronze keeps the raw files as text, plus source file name and load time; the two order-product files "
            "become one table with a source_set column (prior / train).",
            "Order items with invalid IDs, cart position or reordered flag, an unknown order or product, or a product "
            "repeated in the same order are moved to Quarantine with the reason.",
            "Orders are checked too (day 0-6, hour 0-23, days since prior order 0-30); an empty value there only means "
            "the customer's first order and is kept.",
            "Each order item gets the order (customer, order number, day, hour) and the product (name, aisle, "
            "department, organic flag), so analytics never need to join again.",
            "Instacart's own 'missing' department/aisle is kept as a real category; nothing is dropped for it.",
        ],
    }
    # Save the report and the reject summary
    if save_outputs:
        save_json_metrics(report, "data_quality_report.json")
        export_gold_dataframe(reasons_df, "quarantine_rejection_summary", save_parquet_gold=False)
    return report
