"""Customer behaviour: how often customers order, how big their baskets are, how much they reorder (Gold tables)."""

from typing import Any, Dict

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def build_customer_activity(
    spark: SparkSession,
    silver: Dict[str, DataFrame],
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """One row per customer, a summary over all customers, and customers grouped by number of orders."""
    # Give the clean order items a name so Spark SQL can query them
    silver["order_items"].createOrReplaceTempView("silver_order_items")
    # one row per customer
    cust = spark.sql("""
        SELECT customer_id,
               COUNT(DISTINCT order_id) AS orders,
               COUNT(*) AS items,
               ROUND(COUNT(*) / COUNT(DISTINCT order_id), 2) AS avg_basket_items,
               COUNT(DISTINCT product_id) AS distinct_products,
               ROUND(AVG(reordered) * 100, 1) AS reorder_rate_pct,
               ROUND(AVG(CASE WHEN is_organic THEN 1.0 ELSE 0.0 END) * 100, 1) AS organic_share_pct,
               MAX(order_number) AS last_order_number
        FROM silver_order_items GROUP BY customer_id
    """)

    # averages over all customers (one row)
    summary = cust.agg(
        F.count("*").alias("active_customers"),
        F.round(F.avg("orders"), 2).alias("avg_orders_per_customer"),
        F.expr("percentile_approx(orders, 0.5)").alias("median_orders_per_customer"),
        F.round(F.avg("items"), 2).alias("avg_items_per_customer"),
        F.round(F.avg("avg_basket_items"), 2).alias("avg_basket_items"),
        F.round(F.avg("reorder_rate_pct"), 2).alias("avg_reorder_rate_pct"),
        F.sum(F.when(F.col("orders") >= 20, 1).otherwise(0)).alias("customers_20_plus_orders"),
        F.sum(F.when(F.col("organic_share_pct") >= 50, 1).otherwise(0)).alias("mostly_organic_customers"),
    ).first().asDict()

    # customers grouped by how many orders they placed
    tiers = (
        cust.withColumn(
            "activity_tier",
            F.when(F.col("orders") <= 5, F.lit("1. 1-5 orders"))
             .when(F.col("orders") <= 10, F.lit("2. 6-10 orders"))
             .when(F.col("orders") <= 20, F.lit("3. 11-20 orders"))
             .when(F.col("orders") <= 50, F.lit("4. 21-50 orders"))
             .otherwise(F.lit("5. 51-100 orders"))
        )
        .groupBy("activity_tier")
        .agg(
            F.count("*").alias("customer_count"),
            F.round(F.avg("items"), 1).alias("avg_items"),
            F.round(F.sum("items"), 0).alias("total_items"),
            F.round(F.avg("avg_basket_items"), 2).alias("avg_basket_items"),
            F.round(F.avg("reorder_rate_pct"), 1).alias("avg_reorder_rate_pct"),
        )
        .orderBy("activity_tier")
    )

    if save_outputs:
        # the 2,000 customers with the most items (a sample for the website), the tiers and the summary
        export_gold_dataframe(cust.orderBy(F.col("items").desc()), "customer_activity", max_export_rows=2000)
        export_gold_dataframe(tiers, "customer_activity_distribution", save_parquet_gold=False)
        save_json_metrics(summary, "customer_behavior_summary.json")

    # The customer table is reused by the EDA and the segmentation
    return {"customer_activity_df": cust, "customer_activity_distribution_df": tiers, "summary": summary}
