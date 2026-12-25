"""Customer behaviour: how often customers buy, how big their baskets are, how much they spend (Gold tables)."""

from typing import Any, Dict

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def build_customer_activity(
    spark: SparkSession,
    silver: Dict[str, DataFrame],
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """One row per customer, a summary over all customers, and customers grouped by number of baskets."""
    # Give the clean order lines a name so Spark SQL can query them
    silver["order_items"].createOrReplaceTempView("silver_order_items")
    # one row per customer
    cust = spark.sql("""
        SELECT customer_id,
               COUNT(DISTINCT order_id) AS orders,
               SUM(quantity) AS items,
               ROUND(COUNT(*) / COUNT(DISTINCT order_id), 2) AS avg_basket_items,
               COUNT(DISTINCT product_id) AS distinct_products,
               ROUND(AVG(reordered) * 100, 1) AS reorder_rate_pct,
               ROUND(AVG(CASE WHEN sales_channel_id = 2 THEN 1.0 ELSE 0.0 END) * 100, 1) AS online_share_pct,
               ROUND(SUM(spend), 5) AS total_spend,
               FIRST(customer_age, true) AS customer_age,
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
        F.round(F.avg("total_spend"), 5).alias("avg_spend_per_customer"),
        F.sum(F.when(F.col("orders") == 1, 1).otherwise(0)).alias("one_time_customers"),
        F.sum(F.when(F.col("orders") >= 20, 1).otherwise(0)).alias("customers_20_plus_orders"),
        F.sum(F.when(F.col("online_share_pct") >= 50, 1).otherwise(0)).alias("mostly_online_customers"),
    ).first().asDict()

    # customers grouped by how many baskets (shopping days) they have
    tiers = (
        cust.withColumn(
            "activity_tier",
            F.when(F.col("orders") == 1, F.lit("1. 1 basket"))
             .when(F.col("orders") <= 3, F.lit("2. 2-3 baskets"))
             .when(F.col("orders") <= 10, F.lit("3. 4-10 baskets"))
             .when(F.col("orders") <= 30, F.lit("4. 11-30 baskets"))
             .otherwise(F.lit("5. 31+ baskets"))
        )
        .groupBy("activity_tier")
        .agg(
            F.count("*").alias("customer_count"),
            F.round(F.avg("items"), 1).alias("avg_items"),
            F.round(F.sum("items"), 0).alias("total_items"),
            F.round(F.sum("total_spend"), 2).alias("total_spend"),
            F.round(F.avg("avg_basket_items"), 2).alias("avg_basket_items"),
            F.round(F.avg("reorder_rate_pct"), 1).alias("avg_reorder_rate_pct"),
        )
        .orderBy("activity_tier")
    )

    if save_outputs:
        # the 2,000 customers with the most pieces (a sample for the website), the tiers and the summary
        export_gold_dataframe(cust.orderBy(F.col("items").desc()), "customer_activity", max_export_rows=2000)
        # Save the table and the summary
        export_gold_dataframe(tiers, "customer_activity_distribution", save_parquet_gold=False)
        save_json_metrics(summary, "customer_behavior_summary.json")

    # The customer table is reused by the EDA and the segmentation
    return {"customer_activity_df": cust, "customer_activity_distribution_df": tiers, "summary": summary}
