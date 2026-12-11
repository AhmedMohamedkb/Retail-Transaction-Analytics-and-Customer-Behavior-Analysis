"""Silver layer: typed, validated and enriched data. Rejected order items go to Quarantine with a reason.

Rules for order items (each failing row gets exactly one reject_reason):
    invalid_id               order_id or product_id is empty or not a whole number
    invalid_cart_position    add_to_cart_order is not a positive whole number
    invalid_reordered_flag   reordered is not 0 or 1
    unknown_order            the order is not in the (valid) orders table
    unknown_product          the product is not in the product catalog
    duplicate_item           the same product appears again in the same order (the first one is kept)

Orders are checked too (ids, eval_set, order number, day 0-6, hour 0-23, days since prior order 0-30 or empty for a
first order); items of an invalid order become unknown_order. Every item is enriched with its product name, aisle,
department and an organic flag, so the analytics never need to join again.
"""

from typing import Any, Dict, Optional, Tuple

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from src.utils.config import load_config
from src.utils.io_helpers import ensure_dir
from src.utils.table_io import read_table, write_table


def _int(c: str) -> F.Column:
    """'12' or ' 12 ' -> 12; anything that is not a whole number -> NULL (so it can be caught later)."""
    return F.when(F.trim(F.col(c)).rlike(r"^\d+$"), F.trim(F.col(c)).cast("long"))


def _txt(c: str, default: str = "Unknown") -> F.Column:
    """Trimmed text; an empty value becomes `default`."""
    return F.coalesce(F.nullif(F.trim(F.col(c)), F.lit("")), F.lit(default))


def clean_products(products: DataFrame, aisles: DataFrame, departments: DataFrame) -> DataFrame:
    """One row per product with its aisle, department and an organic flag."""
    # aisles and departments: typed id + name, one row per id
    a = aisles.select(_int("aisle_id").alias("aisle_id"), _txt("aisle").alias("aisle")).dropDuplicates(["aisle_id"])
    d = (departments.select(_int("department_id").alias("department_id"), _txt("department").alias("department"))
         .dropDuplicates(["department_id"]))
    return (
        products
        .select(_int("product_id").alias("product_id"), _txt("product_name").alias("product_name"),
                _int("aisle_id").alias("aisle_id"), _int("department_id").alias("department_id"))
        .filter(F.col("product_id").isNotNull())             # a product without a valid id cannot be used
        .dropDuplicates(["product_id"])                       # one row per product
        .join(F.broadcast(a), "aisle_id", "left")             # small tables: sent to every worker (no shuffle)
        .join(F.broadcast(d), "department_id", "left")
        .withColumn("aisle", F.coalesce("aisle", F.lit("missing")))            # unknown aisle -> "missing"
        .withColumn("department", F.coalesce("department", F.lit("missing")))  # unknown department -> "missing"
        .withColumn("is_organic", F.lower(F.col("product_name")).contains("organic"))   # organic flag from the name
        .select("product_id", "product_name", "aisle_id", "aisle", "department_id", "department", "is_organic")
    )


def clean_orders(orders: DataFrame) -> Tuple[DataFrame, DataFrame]:
    """Check every order. Returns (valid orders, invalid orders with a reason)."""
    days = F.trim(F.col("days_since_prior_order"))
    # convert the text columns to numbers (invalid text becomes NULL)
    typed = orders.select(
        _int("order_id").alias("order_id"), _int("user_id").alias("user_id"),
        F.lower(F.trim(F.col("eval_set"))).alias("eval_set"), _int("order_number").alias("order_number"),
        _int("order_dow").alias("order_dow"), _int("order_hour_of_day").alias("order_hour_of_day"),
        # empty days_since_prior_order = first order of the customer (kept as NULL, not an error)
        F.when((days == "") | days.isNull(), F.lit(None).cast("double")).otherwise(days.cast("double"))
         .alias("days_since_prior_order"),
        F.col("days_since_prior_order").alias("_days_raw"),   # original text, to tell "empty" from "not a number"
    )
    # the first rule that fails gives the reason (NULL reason = valid order)
    reason = (
        F.when(F.col("order_id").isNull() | F.col("user_id").isNull(), F.lit("invalid_id"))
         .when(~F.col("eval_set").isin("prior", "train", "test"), F.lit("unknown_eval_set"))
         .when(F.col("order_number").isNull() | (F.col("order_number") < 1), F.lit("invalid_order_number"))
         .when(F.col("order_dow").isNull() | ~F.col("order_dow").between(0, 6), F.lit("invalid_day_of_week"))
         .when(F.col("order_hour_of_day").isNull() | ~F.col("order_hour_of_day").between(0, 23), F.lit("invalid_hour"))
         .when(F.col("_days_raw").isNotNull() & (F.trim("_days_raw") != "")
               & (F.col("days_since_prior_order").isNull() | ~F.col("days_since_prior_order").between(0, 30)),
               F.lit("invalid_days_since_prior"))
    )
    checked = typed.withColumn("reject_reason", reason)
    valid = (checked.filter(F.col("reject_reason").isNull()).drop("reject_reason", "_days_raw")
             .dropDuplicates(["order_id"]))                   # one row per order
    return valid, checked.filter(F.col("reject_reason").isNotNull())


def transform_bronze_to_silver(
    spark: SparkSession,
    bronze: Dict[str, DataFrame],
    cfg: Optional[Dict[str, Any]] = None,
    write_tables: bool = True,
) -> Tuple[Dict[str, DataFrame], DataFrame, Dict[str, Any]]:
    """Return ({order_items, orders, products} Silver DataFrames, quarantine DataFrame, stats)."""
    cfg = cfg or load_config()
    products = clean_products(bronze["products"], bronze["aisles"], bronze["departments"])
    orders, bad_orders = clean_orders(bronze["orders"])

    items = bronze["order_products"]
    bronze_count = int(items.count())                         # rows before cleaning (for the reconciliation)
    typed = (
        items
        .withColumn("_order_id", _int("order_id"))
        .withColumn("_product_id", _int("product_id"))
        .withColumn("_cart", _int("add_to_cart_order"))
        .withColumn("_reordered", F.when(F.trim(F.col("reordered")).isin("0", "1"), F.trim(F.col("reordered")).cast("int")))
        # add the order's details; _known_order is NULL when the order is missing or invalid
        .join(orders.select(F.col("order_id").alias("_known_order"), "user_id", "eval_set", "order_number",
                            "order_dow", "order_hour_of_day", "days_since_prior_order"),
              F.col("_order_id") == F.col("_known_order"), "left")
        # _known_product is NULL when the product is not in the catalog (catalog is small: broadcast)
        .join(F.broadcast(products.select(F.col("product_id").alias("_known_product"))),
              F.col("_product_id") == F.col("_known_product"), "left")
        # number the copies of the same product in the same order (1 = first, kept; 2+ = duplicates)
        .withColumn("_rank", F.row_number().over(
            Window.partitionBy("_order_id", "_product_id").orderBy(F.col("_cart").asc_nulls_last())))
    )
    # the first rule that fails gives the reason (NULL reason = clean row)
    checked = typed.withColumn(
        "reject_reason",
        F.when(F.col("_order_id").isNull() | F.col("_product_id").isNull(), F.lit("invalid_id"))
         .when(F.col("_cart").isNull() | (F.col("_cart") < 1), F.lit("invalid_cart_position"))
         .when(F.col("_reordered").isNull(), F.lit("invalid_reordered_flag"))
         .when(F.col("_known_order").isNull(), F.lit("unknown_order"))
         .when(F.col("_known_product").isNull(), F.lit("unknown_product"))
         .when(F.col("_rank") > 1, F.lit("duplicate_item"))
    )

    # rejected rows keep their original values + the reason
    quarantine = checked.filter(F.col("reject_reason").isNotNull()).select(
        "order_id", "product_id", "add_to_cart_order", "reordered", "source_set", "_source_file", "_ingested_at",
        "reject_reason")
    # clean rows: typed columns with clear names, joined with the product details
    silver_items = (
        checked.filter(F.col("reject_reason").isNull())
        .select(
            F.col("_order_id").alias("order_id"),
            F.col("_order_id").cast("string").alias("basket_id"),      # one basket = one order
            F.col("user_id").cast("string").alias("customer_id"),
            "eval_set", "order_number", "order_dow", "order_hour_of_day", "days_since_prior_order",
            F.col("_product_id").alias("product_id"),
            F.col("_cart").alias("add_to_cart_order"),
            F.col("_reordered").alias("reordered"),
            "source_set", "_source_file", "_ingested_at",
        )
        .join(F.broadcast(products.drop("aisle_id", "department_id")), "product_id", "inner")
    )

    if write_tables:                                          # store the Silver and Quarantine tables
        paths = cfg.get("paths", {})
        base = paths.get("silver_dir", "01_Dataset/lakehouse/silver")
        it_path, ord_path, prod_path = (ensure_dir(f"{base}/{n}") for n in ("order_items", "orders", "products"))
        q_path = ensure_dir(paths.get("quarantine_dir", "01_Dataset/lakehouse/quarantine/order_items_rejected"))
        write_table(products, prod_path)
        write_table(orders, ord_path)
        # one folder per day of the week: a query about some days reads only those folders (partition pruning)
        write_table(silver_items, it_path, partition_by=["order_dow"])
        write_table(quarantine, q_path)
        # read the stored tables back, so later steps start from the saved data
        products, orders = read_table(spark, prod_path), read_table(spark, ord_path)
        silver_items, quarantine = read_table(spark, it_path), read_table(spark, q_path)

    silver_count = int(silver_items.count())
    quarantine_count = int(quarantine.count())
    stats = {
        "bronze_row_count": bronze_count,
        "silver_clean_row_count": silver_count,
        "quarantine_rejected_row_count": quarantine_count,
        "silver_product_count": int(products.count()),
        "silver_order_count": int(orders.count()),
        "orders_rejected_count": int(bad_orders.count()),
        "orders_rejection_reasons": {r["reject_reason"]: int(r["count"])
                                     for r in bad_orders.groupBy("reject_reason").count().collect()},
        # every Bronze row must end up either in Silver or in Quarantine
        "reconciled": bronze_count == silver_count + quarantine_count,
    }
    return {"order_items": silver_items, "orders": orders, "products": products}, quarantine, stats
