"""RFM-style features per customer (training orders only) and Spark MLlib preprocessing.

Instacart has no prices and no calendar dates, so the classic RFM is adapted:
- R (recency_days): average number of days between the customer's orders. Lower = the customer comes back sooner.
  (Instacart caps each gap at 30 days.)
- F (frequency_sessions): number of training orders.
- M (monetary_value): number of items bought in those orders (volume instead of money).
"""

from typing import Any, Dict, Tuple
from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.feature import StandardScaler, VectorAssembler
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def compute_customer_rfm(train_items: DataFrame, save_outputs: bool = True) -> Tuple[DataFrame, Dict[str, Any]]:
    """One row per training customer with R, F, M (raw and log1p) and some distribution statistics."""
    # one row per order: the gap since the previous order and the number of items in it
    orders = train_items.groupBy("customer_id", "order_id").agg(
        F.first("days_since_prior_order").alias("gap"), F.count("*").alias("items"))
    rfm_df = (
        orders.groupBy("customer_id")
        .agg(
            F.avg("gap").alias("recency_days"),            # first order has no gap; avg ignores it
            F.count("*").alias("frequency_sessions"),      # number of orders
            F.sum("items").alias("monetary_value"),        # number of items
        )
        # extra information: how many different products the customer bought
        .join(train_items.groupBy("customer_id").agg(F.countDistinct("product_id").alias("distinct_products_purchased")),
              "customer_id")
        # a customer with a single order has no gap yet: use the longest possible gap (30 days)
        .withColumn("recency_days", F.round(F.coalesce(F.col("recency_days"), F.lit(30.0)), 3).cast("double"))
        .withColumn("frequency_sessions", F.col("frequency_sessions").cast("double"))
        .withColumn("monetary_value", F.col("monetary_value").cast("double"))
        .withColumn("raw_purchase_event_count", F.col("monetary_value"))
        # log1p = log(1 + x): shrinks very large values, so a few heavy buyers do not dominate K-Means
        .withColumn("recency_log1p", F.log1p(F.col("recency_days")))
        .withColumn("frequency_log1p", F.log1p(F.col("frequency_sessions")))
        .withColumn("monetary_log1p", F.log1p(F.col("monetary_value")))
    )

    # mean, median and skewness of each feature (skewness shows why log1p is needed)
    stats_row = rfm_df.agg(
        F.count("*").alias("eligible_purchasing_customers"),
        F.round(F.avg("recency_days"), 3).alias("recency_mean"),
        F.expr("percentile_approx(recency_days, 0.5)").alias("recency_median"),
        F.round(F.skewness("recency_days"), 3).alias("recency_skewness"),
        F.round(F.avg("frequency_sessions"), 3).alias("frequency_mean"),
        F.expr("percentile_approx(frequency_sessions, 0.5)").alias("frequency_median"),
        F.round(F.skewness("frequency_sessions"), 3).alias("frequency_skewness"),
        F.round(F.avg("monetary_value"), 3).alias("monetary_mean"),
        F.expr("percentile_approx(monetary_value, 0.5)").alias("monetary_median"),
        F.round(F.skewness("monetary_value"), 3).alias("monetary_skewness"),
        F.round(F.skewness("frequency_log1p"), 3).alias("frequency_log1p_skewness"),
        F.round(F.skewness("monetary_log1p"), 3).alias("monetary_log1p_skewness"),
    ).first().asDict()
    stats_row["definitions"] = {
        "recency_days": "average days between the customer's orders (capped at 30 per gap by Instacart)",
        "frequency_sessions": "number of training orders",
        "monetary_value": "number of items bought (Instacart has no prices)",
    }

    if save_outputs:
        export_gold_dataframe(rfm_df.orderBy(F.col("monetary_value").desc()), "customer_rfm", max_export_rows=3000)
        save_json_metrics(stats_row, "rfm_feature_distributions.json")
    return rfm_df, stats_row


def fit_rfm_scaling_pipeline(train_rfm_df: DataFrame, use_log1p: bool = True) -> Tuple[DataFrame, PipelineModel]:
    """VectorAssembler + StandardScaler fitted on the training customers only; output column 'scaled_features'."""
    input_cols = (["recency_log1p", "frequency_log1p", "monetary_log1p"] if use_log1p
                  else ["recency_days", "frequency_sessions", "monetary_value"])
    pipeline = Pipeline(stages=[
        # put the three numbers of each customer into one vector column
        VectorAssembler(inputCols=input_cols, outputCol="unscaled_features", handleInvalid="skip"),
        # mean 0 and standard deviation 1 for every feature, so all three count equally in the distances
        StandardScaler(inputCol="unscaled_features", outputCol="scaled_features", withMean=True, withStd=True),
    ])
    model = pipeline.fit(train_rfm_df)                     # learn the means and standard deviations
    return model.transform(train_rfm_df), model
