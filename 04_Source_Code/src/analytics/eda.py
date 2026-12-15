"""Exploratory data analysis with Spark: descriptive statistics and correlations.

Two levels:
    order level    - one row per order: items in the order, share of reordered items, hour, day of week,
                     days since the customer's previous order
    customer level - one row per customer: orders, items, average basket size, distinct products, reorder rate,
                     organic share, average days between orders
For every feature: count, mean, standard deviation, min, quartiles, max and skewness.
Pearson correlations between the features of each level show which behaviours go together.
"""

from itertools import combinations
from typing import Any, Dict, List

import pandas as pd
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics

# feature name -> meaning (the meanings are shown next to the numbers on the website)
ORDER_FEATURES = {
    "items_in_order": "products in the order",
    "reordered_share": "share of the order's products bought before",
    "order_hour_of_day": "hour the order was placed (0-23)",
    "order_dow": "day of week (0-6)",
    "days_since_prior_order": "days since the customer's previous order (empty for the first order)",
}
CUSTOMER_FEATURES = {
    "orders": "orders placed",
    "items": "products bought in total",
    "avg_basket_items": "average products per order",
    "distinct_products": "different products bought",
    "reorder_rate_pct": "% of products bought before",
    "organic_share_pct": "% organic products",
    "avg_days_between_orders": "average days between orders",
}


def _describe(df: DataFrame, features: Dict[str, str], level: str) -> List[Dict[str, Any]]:
    """count, mean, std, min, quartiles, max and skewness of every feature, computed in ONE pass over the data."""
    # Build all the statistics as one list of Spark expressions
    aggs = []
    for c in features:
        aggs += [F.count(c).alias(f"{c}__count"), F.avg(c).alias(f"{c}__mean"), F.stddev(c).alias(f"{c}__std"),
                 F.min(c).alias(f"{c}__min"), F.max(c).alias(f"{c}__max"), F.skewness(c).alias(f"{c}__skew"),
                 # 25 %, 50 % (median) and 75 % points; 10000 = accuracy of the approximation
                 F.percentile_approx(c, [0.25, 0.5, 0.75], 10000).alias(f"{c}__q")]
    # Run them together and get one row back
    row = df.agg(*aggs).first().asDict()
    out = []
    # One output row per feature
    for c, meaning in features.items():
        q = row[f"{c}__q"] or [None, None, None]
        out.append({"level": level, "feature": c, "meaning": meaning, "count": int(row[f"{c}__count"] or 0),
                    "mean": _r(row[f"{c}__mean"]), "std": _r(row[f"{c}__std"]), "min": _r(row[f"{c}__min"]),
                    "q25": _r(q[0]), "median": _r(q[1]), "q75": _r(q[2]), "max": _r(row[f"{c}__max"]),
                    "skewness": _r(row[f"{c}__skew"])})
    return out


def _correlations(df: DataFrame, features: List[str], level: str) -> List[Dict[str, Any]]:
    """Pearson correlation of every pair of features (one pass over the data)."""
    pairs = list(combinations(features, 2))                   # every pair once (a with b, not b with a)
    # All correlations in one Spark job
    row = df.agg(*[F.corr(a, b).alias(f"{a}__{b}") for a, b in pairs]).first().asDict()
    return [{"level": level, "feature_a": a, "feature_b": b, "pearson": _r(row[f"{a}__{b}"], 4)} for a, b in pairs]


def _r(x: Any, digits: int = 3) -> Any:
    """Round a number (keep None as None)."""
    return None if x is None else round(float(x), digits)


def run_eda(spark: SparkSession, silver: Dict[str, DataFrame], customer_activity: DataFrame,
            save_outputs: bool = True) -> Dict[str, Any]:
    """Descriptive statistics and correlations at order level and customer level."""
    # Clean order items from the Silver layer
    items = silver["order_items"]
    # one row per order (all values of an order are the same on every item row, so FIRST is enough)
    orders = items.groupBy("order_id").agg(
        F.count("*").alias("items_in_order"),
        F.avg("reordered").alias("reordered_share"),
        F.first("order_hour_of_day").cast("double").alias("order_hour_of_day"),
        F.first("order_dow").cast("double").alias("order_dow"),
        F.first("days_since_prior_order").cast("double").alias("days_since_prior_order"),
        F.first("customer_id").alias("customer_id"),
    ).cache()                                                 # used twice below
    # average gap between orders per customer, added to the customer table
    gaps = orders.groupBy("customer_id").agg(F.avg("days_since_prior_order").alias("avg_days_between_orders"))
    customers = (customer_activity.join(gaps, "customer_id", "left")
                 .select(*[F.col(c).cast("double").alias(c) for c in CUSTOMER_FEATURES]))

    # Statistics and correlations at both levels
    stats = _describe(orders, ORDER_FEATURES, "order") + _describe(customers, CUSTOMER_FEATURES, "customer")
    corr = _correlations(orders, list(ORDER_FEATURES), "order") + \
        _correlations(customers, list(CUSTOMER_FEATURES), "customer")
    # Free the cached orders
    orders.unpersist()

    # the 5 strongest relationships (largest absolute correlation, positive or negative)
    strongest = sorted((c for c in corr if c["pearson"] is not None), key=lambda c: -abs(c["pearson"]))[:5]
    summary = {"descriptive_statistics": stats, "strongest_correlations": strongest,
               "note": "Pearson correlation on all orders / all customers (Spark F.corr); quartiles with "
                       "percentile_approx (accuracy 10000)."}
    # Save the tables for the website and the summary for the report
    if save_outputs:
        export_gold_dataframe(spark.createDataFrame(pd.DataFrame(stats)), "eda_descriptive_statistics",
                              save_parquet_gold=False)
        export_gold_dataframe(spark.createDataFrame(pd.DataFrame(corr)), "eda_correlations", save_parquet_gold=False)
        save_json_metrics(summary, "eda_summary.json")
    return summary
