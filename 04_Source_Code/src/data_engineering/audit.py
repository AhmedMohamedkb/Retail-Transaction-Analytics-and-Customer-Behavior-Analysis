"""Initial audit of the raw Instacart data (run on the Bronze tables, before any cleaning).

Answers: how big is the data, what is missing or invalid, are there duplicates, and are the baskets (orders) rich
enough for "bought together" analysis?
"""

from typing import Any, Dict, Optional

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.data_engineering.sources import discover_dataset_files
from src.utils.config import get_active_mode_config, load_config
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics

# The columns of orders.csv that are checked for missing values
COLS_ORDERS = ["order_id", "user_id", "eval_set", "order_number", "order_dow", "order_hour_of_day",
               "days_since_prior_order"]


def _missing(df: DataFrame, cols) -> Dict[str, int]:
    """Number of empty values (NULL or blank text) in each column, counted in one pass over the data."""
    row = df.agg(*[
        F.sum(F.when(F.col(c).isNull() | (F.trim(F.col(c)) == ""), 1).otherwise(0)).alias(c) for c in cols
    ]).first().asDict()
    return {c: int(row[c] or 0) for c in cols}


def _not_int(c: str) -> F.Column:
    """True when the text in column c is not a whole positive number (or is empty)."""
    return ~F.trim(F.col(c)).rlike(r"^\d+$") | F.col(c).isNull()


def run_dataset_audit(
    spark: SparkSession,
    bronze: Dict[str, DataFrame],
    cfg: Optional[Dict[str, Any]] = None,
    mode_override: Optional[str] = None,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Measure size, missing values, invalid values, duplicates and basket sizes of the raw data."""
    cfg = cfg or load_config()
    mode_cfg = get_active_mode_config(cfg, mode_override)
    orders, items, products = bronze["orders"], bronze["order_products"], bronze["products"]

    # The order items are used by several checks below, so keep them in memory once
    items_c = items.select(F.trim("order_id").alias("order_id"), F.trim("product_id").alias("product_id"),
                           "add_to_cart_order", "reordered", "source_set").cache()
    try:
        # --- order items: size and invalid values (one pass)
        it = items_c.agg(
            F.count("*").alias("rows"),                                        # number of order items
            F.countDistinct("order_id").alias("orders"),                       # orders that have items
            F.countDistinct("product_id").alias("products"),                   # different products sold
            F.sum(F.when(_not_int("order_id") | _not_int("product_id"), 1).otherwise(0)).alias("invalid_ids"),
            F.sum(F.when(~F.trim(F.col("reordered")).isin("0", "1"), 1).otherwise(0)).alias("invalid_reordered"),
            F.sum(F.when(F.col("reordered") == "1", 1).otherwise(0)).alias("reordered_items"),
        ).first().asDict()
        n_items = int(it["rows"] or 0)
        # duplicates: the same product more than once in the same order (count - 1 extra rows per pair)
        dup = items_c.groupBy("order_id", "product_id").count().agg(
            F.sum(F.col("count") - 1).alias("extra")).first()["extra"]

        # --- orders: size and invalid values (one pass)
        od = orders.agg(
            F.count("*").alias("rows"),
            F.countDistinct("user_id").alias("customers"),
            F.min(F.col("order_number").cast("int")).alias("min_order_number"),
            F.max(F.col("order_number").cast("int")).alias("max_order_number"),
            F.sum(F.when(~F.col("order_dow").cast("int").between(0, 6), 1).otherwise(0)).alias("invalid_dow"),
            F.sum(F.when(~F.col("order_hour_of_day").cast("int").between(0, 23), 1).otherwise(0)).alias("invalid_hour"),
            F.sum(F.when(F.col("days_since_prior_order").isNull() | (F.trim("days_since_prior_order") == ""), 1)
                  .otherwise(0)).alias("no_days_since_prior"),
            F.sum(F.when(F.col("order_number").cast("int") == 1, 1).otherwise(0)).alias("first_orders"),
        ).first().asDict()
        n_orders = int(od["rows"] or 0)

        # how many orders belong to each eval_set (prior / train / test) and their share
        eval_sets = (orders.groupBy(F.trim("eval_set").alias("eval_set")).agg(F.count("*").alias("orders"))
                     .withColumn("share_pct", F.round(F.col("orders") * 100.0 / F.lit(max(n_orders, 1)), 2))
                     .orderBy("eval_set"))
        # order items whose product is not in products.csv (left_anti = rows with no match)
        known_products = products.select(F.trim("product_id").alias("product_id")).distinct()
        unknown_products = items_c.join(known_products, "product_id", "left_anti").count()

        # --- basket suitability: one basket = one order (a real receipt)
        sizes = items_c.groupBy("order_id").agg(F.countDistinct("product_id").alias("size"))   # products per order
        b = sizes.agg(
            F.count("*").alias("baskets"),
            F.sum(F.when(F.col("size") == 1, 1).otherwise(0)).alias("single"),     # orders with one product
            F.sum(F.when(F.col("size") >= 2, 1).otherwise(0)).alias("multi"),      # usable for "bought together"
            F.round(F.avg("size"), 3).alias("avg_size"),
            F.expr("percentile_approx(size, 0.5)").alias("median_size"),
            F.max("size").alias("max_size"),
        ).first().asDict()
        n_baskets = max(int(b["baskets"] or 0), 1)
        # distribution of basket sizes (sizes above 50 are grouped as 50 for the chart)
        size_dist = (sizes.withColumn("basket_size", F.least(F.col("size"), F.lit(50)))
                     .groupBy("basket_size").agg(F.count("*").alias("orders")).orderBy("basket_size"))

        # --- missing values per column of each file
        miss = {
            "orders": _missing(orders, COLS_ORDERS),
            "order_products": _missing(items, ["order_id", "product_id", "add_to_cart_order", "reordered"]),
            "products": _missing(products, ["product_name", "aisle_id", "department_id"]),
        }
        n_products = int(products.count())
        files = discover_dataset_files(cfg) if save_outputs else {}        # file names and sizes on disk
        sizes_mb = [f["size_mb"] for fs in files.values() for f in fs] if files else []

        # --- everything in one report (saved as JSON for the website and the report)
        report = {
            "execution_mode": mode_cfg.get("mode_name"),
            "customer_sample_pct": mode_cfg.get("customer_sample_pct"),
            "files": files,
            "raw_size_mb": round(sum(sizes_mb), 1) if sizes_mb else None,
            "order_items": {
                "rows": n_items,
                "orders_with_items": int(it["orders"] or 0),
                "distinct_products": int(it["products"] or 0),
                "invalid_ids": int(it["invalid_ids"] or 0),
                "invalid_reordered_flag": int(it["invalid_reordered"] or 0),
                "duplicate_product_in_same_order": int(dup or 0),
                "products_not_in_catalog": int(unknown_products),
                "reorder_rate_pct": round(int(it["reordered_items"] or 0) * 100.0 / max(n_items, 1), 2),
            },
            "orders": {
                "rows": n_orders,
                "customers": int(od["customers"] or 0),
                "order_number_range": [int(od["min_order_number"] or 0), int(od["max_order_number"] or 0)],
                "invalid_day_of_week": int(od["invalid_dow"] or 0),
                "invalid_hour": int(od["invalid_hour"] or 0),
                "first_orders": int(od["first_orders"] or 0),
                "missing_days_since_prior": int(od["no_days_since_prior"] or 0),
                "days_since_prior_note": "Empty only for a customer's first order (there is no previous order). "
                                         "Values are capped at 30 days by Instacart.",
                "eval_sets": {r["eval_set"]: int(r["orders"]) for r in eval_sets.collect()},
            },
            "catalog": {"products": n_products},
            "missing_values": miss,
            "missing_value_percentages": {
                **{f"orders.{k}": round(v * 100.0 / max(n_orders, 1), 2) for k, v in miss["orders"].items()},
                **{f"order_products.{k}": round(v * 100.0 / max(n_items, 1), 2) for k, v in miss["order_products"].items()},
                **{f"products.{k}": round(v * 100.0 / max(n_products, 1), 2) for k, v in miss["products"].items()},
            },
            "basket_suitability": {
                "definition": "basket = one order (a real Instacart order)",
                "baskets": int(b["baskets"] or 0),
                "single_item_baskets": int(b["single"] or 0),
                "multi_item_baskets": int(b["multi"] or 0),
                "multi_item_share_pct": round(int(b["multi"] or 0) * 100.0 / n_baskets, 2),
                "avg_items": float(b["avg_size"] or 0),
                "median_items": int(b["median_size"] or 0),
                "max_items": int(b["max_size"] or 0),
            },
        }
        if save_outputs:
            save_json_metrics(report, "dataset_audit_report.json")
            export_gold_dataframe(eval_sets, "audit_eval_sets", save_parquet_gold=False)
            export_gold_dataframe(size_dist, "audit_basket_sizes", save_parquet_gold=False)
        return report
    finally:
        items_c.unpersist()                                # free the memory even if a check fails
