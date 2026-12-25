"""Baskets for "bought together" analysis.

A basket = one customer's purchases on one day. Items are the distinct values of `item_col` in the basket:
product_id (article level) or aisle (product-type level). FP-Growth needs unique items, so collect_set is used.
Each basket also keeps the item with the highest position: the test hides it and asks the rules to guess it from
the rest of the basket. H&M does not record the order of pieces in a day, so the position is a fixed hash (see
preprocessing.py) and the hidden item is in effect chosen at random, the same in every run.
"""

from typing import Any, Dict, Tuple

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def build_baskets(
    items: DataFrame,
    item_col: str = "product_id",
    min_basket_size: int = 2,
    save_outputs: bool = True,
    table_suffix: str = "",
) -> Tuple[DataFrame, DataFrame, Dict[str, Any]]:
    """Return (all baskets, baskets with >= min_basket_size distinct items, report)."""
    item = F.col(item_col).cast("string")                     # items are handled as text everywhere
    all_baskets = (
        items.filter(F.col(item_col).isNotNull())
        .groupBy("basket_id")                                 # one row per basket
        .agg(
            F.first("customer_id").alias("customer_id"),
            F.first("order_number").alias("order_number"),
            F.collect_set(item).alias("items"),               # the distinct items of the basket
            # "item|section": lets a new customer be placed in a taste segment from the basket alone
            F.collect_set(F.concat_ws("|", item, F.col("department"))).alias("item_groups"),
            F.max_by(item, F.col("add_to_cart_order")).alias("last_item"),   # the item that will be hidden
            F.count("*").alias("units"),                      # order lines (before removing repeats)
        )
        .withColumn("basket_size", F.size("items"))
    )
    # only orders with 2+ items can show a "bought together" pattern
    eligible = all_baskets.filter(F.col("basket_size") >= int(min_basket_size))

    # summary numbers of the baskets (one pass)
    s = all_baskets.agg(
        F.count("*").alias("baskets"),
        F.countDistinct("customer_id").alias("customers"),
        F.sum(F.when(F.col("basket_size") == 1, 1).otherwise(0)).alias("single"),
        F.sum(F.when(F.col("basket_size") >= int(min_basket_size), 1).otherwise(0)).alias("eligible"),
        F.round(F.avg("basket_size"), 4).alias("avg_size"),
        F.round(F.avg(F.when(F.col("basket_size") >= int(min_basket_size), F.col("basket_size"))), 4).alias("avg_size_eligible"),
        F.max("basket_size").alias("max_size"),
    ).first().asDict()
    # Total number of baskets (at least 1, so we never divide by zero)
    total = max(int(s["baskets"] or 0), 1)

    # Put the numbers in one report
    report = {
        "item_level": item_col,
        "basket_definition": "one customer's purchases on one day",
        "min_basket_size": int(min_basket_size),
        "total_baskets": int(s["baskets"] or 0),
        "customers": int(s["customers"] or 0),
        "single_item_baskets": int(s["single"] or 0),
        "single_item_share_pct": round(int(s["single"] or 0) * 100.0 / total, 2),
        "multi_item_baskets": int(s["eligible"] or 0),
        "multi_item_share_pct": round(int(s["eligible"] or 0) * 100.0 / total, 2),
        "avg_items_all_baskets": float(s["avg_size"] or 0.0),
        "avg_items_multi_item_baskets": float(s["avg_size_eligible"] or 0.0),
        "max_items_in_basket": int(s["max_size"] or 0),
    }

    if save_outputs:
        # a sample of 2,000 baskets (largest first) for the website, and the summary
        export_gold_dataframe(
            eligible.drop("item_groups").orderBy(F.col("basket_size").desc(), "basket_id"),
            f"purchase_baskets{table_suffix}", max_export_rows=2000, save_parquet_gold=False,
        )
        save_json_metrics(report, f"basket_construction_report{table_suffix}.json")
    # Give back all baskets, the useful baskets and the report
    return all_baskets, eligible, report
