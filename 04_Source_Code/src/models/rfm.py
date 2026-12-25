"""RFM features per customer (training baskets only) and Spark MLlib preprocessing.

H&M has real dates and prices, so this is the classic RFM:
- R (recency_days): days from the customer's last training basket to the last day of the training data.
  Lower = bought more recently.
- F (frequency_sessions): number of training baskets (shopping days).
- M (monetary_value): money spent in those baskets. H&M publishes its prices scaled (not in a real currency), so M
  is in H&M's own units; it still ranks customers correctly.
"""

from typing import Any, Dict, Tuple
from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.feature import StandardScaler, VectorAssembler
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def compute_customer_rfm(train_items: DataFrame, save_outputs: bool = True) -> Tuple[DataFrame, Dict[str, Any]]:
    """One row per training customer with R, F, M (raw and log1p) and some distribution statistics."""
    # last day of the training data = the reference day for recency
    ref_day = train_items.agg(F.max("order_date").alias("d")).first()["d"]
    rfm_df = (
        train_items.groupBy("customer_id")
        .agg(
            F.max("order_date").alias("last_basket_date"),
            F.countDistinct("order_id").alias("frequency_sessions"),   # number of baskets
            F.sum("spend").alias("monetary_value"),                    # money spent
            F.sum("quantity").alias("units_bought"),
            F.countDistinct("product_id").alias("distinct_products_purchased"),
        )
        .withColumn("recency_days", F.datediff(F.lit(ref_day), F.col("last_basket_date")).cast("double"))
        .withColumn("frequency_sessions", F.col("frequency_sessions").cast("double"))
        .withColumn("monetary_value", F.round(F.col("monetary_value"), 6).cast("double"))
        .withColumn("raw_purchase_event_count", F.col("units_bought").cast("double"))
        .drop("last_basket_date")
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
        F.round(F.avg("monetary_value"), 5).alias("monetary_mean"),
        F.expr("percentile_approx(monetary_value, 0.5)").alias("monetary_median"),
        F.round(F.skewness("monetary_value"), 3).alias("monetary_skewness"),
        F.round(F.skewness("frequency_log1p"), 3).alias("frequency_log1p_skewness"),
        F.round(F.skewness("monetary_log1p"), 3).alias("monetary_log1p_skewness"),
    ).first().asDict()
    # Save the last training day
    stats_row["reference_day"] = str(ref_day)
    # Explain what each number means
    stats_row["definitions"] = {
        "recency_days": f"days from the customer's last training basket to {ref_day} (last training day)",
        "frequency_sessions": "number of training baskets (shopping days)",
        "monetary_value": "money spent in the training baskets (H&M's scaled prices)",
    }

    # Save the table and the statistics
    if save_outputs:
        export_gold_dataframe(rfm_df.orderBy(F.col("monetary_value").desc()), "customer_rfm", max_export_rows=3000)
        save_json_metrics(stats_row, "rfm_feature_distributions.json")
    # Give back the table and the statistics
    return rfm_df, stats_row


def fit_rfm_scaling_pipeline(train_rfm_df: DataFrame, use_log1p: bool = True) -> Tuple[DataFrame, PipelineModel]:
    """VectorAssembler + StandardScaler fitted on the training customers only; output column 'scaled_features'."""
    # Use the log values (or the raw ones if log is turned off)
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
