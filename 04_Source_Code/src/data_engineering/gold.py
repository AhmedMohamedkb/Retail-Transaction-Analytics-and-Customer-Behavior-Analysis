"""Gold layer: business tables built from the Silver tables (retail analytics, customer behaviour, EDA)."""

from typing import Any, Dict

from pyspark.sql import DataFrame, SparkSession

from src.analytics.customer_behavior import build_customer_activity
from src.analytics.eda import run_eda
from src.analytics.retail_analytics import run_retail_analytics


def build_core_gold_tables(
    spark: SparkSession,
    silver: Dict[str, DataFrame],
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Build every Gold table and return their results."""
    behaviour = build_customer_activity(spark, silver, save_outputs=save_outputs)   # one row per customer
    return {
        "retail": run_retail_analytics(spark, silver, save_outputs=save_outputs),     # departments, products, time
        "customer_behavior": behaviour,
        # descriptive statistics and correlations, using the customer table built above
        "eda": run_eda(spark, silver, behaviour["customer_activity_df"], save_outputs=save_outputs),
    }
