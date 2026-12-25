"""Spark MLlib K-Means on the RFM features: K selection sweep, quality measures and segment profiles."""

from typing import Any, Dict, List, Optional, Tuple
import math
import numpy as np
import pandas as pd

from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import ClusteringEvaluator
from pyspark.ml.functions import vector_to_array
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.config import load_config
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def compute_dbi_and_chi_from_centroids(
    clustered_df: DataFrame,
    centers: List[np.ndarray],
    wssse: float,
    total_n: int,
    features_col: str = "scaled_features",
    prediction_col: str = "segment_id",
) -> Tuple[float, float]:
    """Davies-Bouldin Index (DBI, lower is better) and Calinski-Harabasz Index (CHI, higher is better).

    Computed with Spark aggregations and the K-Means centroids, so the customer rows are never collected.
    Works for any number of feature dimensions."""
    # Number of groups
    k = len(centers)
    if k < 2 or total_n <= k:                                 # not defined for a single cluster
        return 0.0, 0.0
    # Number of features
    dims = len(centers[0])

    arr_df = clustered_df.withColumn("_vec", vector_to_array(F.col(features_col)))   # vector -> array of numbers

    # Distance of every row to the centroid of its own cluster (built as one Spark expression)
    dist_expr = F.lit(0.0)
    # Go through the group centers
    for cid, cvec in enumerate(centers):
        # Start the sum at zero
        sq_sum = F.lit(0.0)
        # Add the squared difference of every feature
        for d in range(dims):
            sq_sum = sq_sum + (F.col("_vec").getItem(d) - F.lit(float(cvec[d]))) ** 2
        # The square root gives the distance to the center
        dist_expr = F.when(F.col(prediction_col) == cid, F.sqrt(sq_sum)).otherwise(dist_expr)

    # per cluster: size and average distance to its centroid (the "spread" s_i of DBI)
    stats_rows = (
        arr_df.withColumn("_dist_to_center", dist_expr)
        .groupBy(prediction_col)
        .agg(
            F.count("*").alias("n_k"),
            F.avg("_dist_to_center").alias("s_i"),
        )
        .collect()
    )

    # Average distance inside each group
    s_map = {int(r[prediction_col]): float(r["s_i"] or 0.0) for r in stats_rows}
    # Number of customers in each group
    n_map = {int(r[prediction_col]): int(r["n_k"] or 0) for r in stats_rows}

    # Overall mean = size-weighted mean of the centroids
    global_mean = np.zeros(dims, dtype=float)
    # Total number of customers
    total_Count = sum(n_map.values())
    # Average point of all customers
    if total_Count > 0:
        global_mean = sum(n_map.get(i, 0) * centers[i] for i in range(k)) / float(total_Count)

    # CHI = (between-cluster spread / (k-1)) / (within-cluster spread / (n-k))
    bgss = sum(
        n_map.get(i, 0) * float(np.sum((centers[i] - global_mean) ** 2))
        for i in range(k)
    )
    wgss = max(float(wssse), 1e-9)                            # within-cluster sum of squares from K-Means
    chi = (bgss / max(k - 1, 1)) / (wgss / max(total_n - k, 1))

    # DBI = average over clusters of the worst (s_i + s_j) / distance(centroid_i, centroid_j)
    r_max_sum = 0.0
    # Compare every group with the other groups
    for i in range(k):
        # The worst (highest) ratio of this group
        max_ratio = 0.0
        for j in range(k):
            # Do not compare a group with itself
            if i == j:
                continue
            m_ij = float(np.linalg.norm(centers[i] - centers[j]))   # distance between the two centroids
            if m_ij > 1e-9:
                # Spread of the two groups divided by the distance between them
                ratio = (s_map.get(i, 0.0) + s_map.get(j, 0.0)) / m_ij
                # Keep the highest ratio
                if ratio > max_ratio:
                    max_ratio = ratio
        # Add it to the total
        r_max_sum += max_ratio
    # The score is the average over all groups
    dbi = r_max_sum / float(k)

    # Give back both scores
    return round(float(dbi), 4), round(float(chi), 2)


def assign_descriptive_cluster_labels(profiles: List[Dict[str, Any]]) -> Dict[int, str]:
    """Readable segment names computed from the segment averages (never fixed by hand)."""
    # No groups, no names
    if not profiles:
        return {}

    # Names compare segments with each other (customer-weighted averages over all segments).
    total = sum(float(p["customer_count"]) for p in profiles) or 1.0
    # Average of all customers
    mean = {k: sum(float(p[k]) * float(p["customer_count"]) for p in profiles) / total
            for k in ("avg_recency", "avg_frequency", "avg_monetary")}
    # The group that spends the most
    top_value_id = int(max(profiles, key=lambda p: (p["avg_monetary"], p["avg_frequency"]))["segment_id"])
    most_lapsed_id = int(max(profiles, key=lambda p: p["avg_recency"])["segment_id"])   # longest since last buy

    # The names will be stored here
    label_map: Dict[int, str] = {}
    # Names that were already used
    used_names = set()
    # Go through the groups, biggest spenders first
    for prof in sorted(profiles, key=lambda p: p["avg_monetary"], reverse=True):
        # Number of the group
        cid = int(prof["segment_id"])
        recent = float(prof["avg_recency"]) < mean["avg_recency"]      # bought more recently than average
        frequent = float(prof["avg_frequency"]) > mean["avg_frequency"]   # more shopping days than average

        # recency = days since the customer's last purchase, so "recent" means a customer who is still active
        if cid == top_value_id:
            base = "Loyal Big Spenders" if frequent else "Big-Basket Spenders"
        # The group that has not bought for the longest time
        elif cid == most_lapsed_id:
            base = "Lapsed Customers"
        # Bought recently and buys often
        elif recent and frequent:
            base = "Regular Shoppers"
        # Bought recently, but not often
        elif recent:
            base = "New or Recent Shoppers"
        else:
            # All other groups
            base = "Occasional Shoppers"

        if base in used_names:                                # two segments with the same name: add the id
            base = f"{base} {cid}"
        # Remember that this name is used
        used_names.add(base)
        # Save the name of the group
        label_map[cid] = f"Segment {cid}: {base}"
    # Give back all the names
    return label_map


def run_kmeans_segmentation_experiments(
    spark: SparkSession,
    scaled_rfm_df: DataFrame,
    cfg: Optional[Dict[str, Any]] = None,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """K-Means customer segmentation (RFM-style):
    1. Try every candidate K (e.g. K=2..8) and measure Silhouette, WSSSE, Davies-Bouldin, Calinski-Harabasz and
       segment sizes. The fixed baseline K (3) is marked for comparison.
    2. Select K: among K >= 3 whose smallest segment holds >= 1.5 % of customers, the highest Silhouette.
    3. Profile the segments with their real RFM averages and save each customer's segment."""
    # Read the settings if they were not given
    if cfg is None:
        cfg = load_config()
    # Settings of the customer groups
    seg_cfg = cfg.get("segmentation", {})
    seed = int(cfg.get("project", {}).get("random_seed", 42))   # same seed = same result on every run
    baseline_k = int(seg_cfg.get("baseline_k", 3))
    # The numbers of groups to try
    k_candidates = [int(k) for k in seg_cfg.get("k_candidates", [2, 3, 4, 5, 6])]
    # The highest number of rounds for K-Means
    max_iter = int(seg_cfg.get("max_iter", 50))
    init_mode = seg_cfg.get("init_mode", "k-means||")         # parallel version of k-means++ start points

    scaled_rfm_df.cache()                                     # every K reads the same data
    total_customers = int(scaled_rfm_df.count())

    # K cannot be larger than the number of customers (only matters for tiny test data)
    if total_customers < max(k_candidates):
        k_candidates = [k for k in k_candidates if k < total_customers]
        if not k_candidates:
            k_candidates = [2]

    # Silhouette: how well each customer fits its own segment compared with the nearest other one (-1 to 1)
    evaluator = ClusteringEvaluator(
        featuresCol="scaled_features",
        predictionCol="segment_id",
        metricName="silhouette",
        distanceMeasure="squaredEuclidean",
    )

    # The scores of every K will be stored here
    k_sweep_results: List[Dict[str, Any]] = []
    # The trained models will be stored here
    trained_models: Dict[int, Any] = {}

    # Try every number of groups
    for k in k_candidates:
        # Prepare K-Means with this number of groups
        km = KMeans(
            featuresCol="scaled_features",
            predictionCol="segment_id",
            k=k,
            seed=seed,
            maxIter=max_iter,
            initMode=init_mode,
        )
        model = km.fit(scaled_rfm_df)                         # train K-Means with this K
        preds = model.transform(scaled_rfm_df)                # segment of every customer
        # Silhouette score: are the groups clear and separate?
        sil = float(evaluator.evaluate(preds))
        wssse = float(model.summary.trainingCost)             # within-cluster sum of squared distances
        # The center of each group
        centers = [np.array(c, dtype=float) for c in model.clusterCenters()]
        # Two more scores of the groups
        dbi, chi = compute_dbi_and_chi_from_centroids(preds, centers, wssse, total_customers)

        # Number of customers in each group
        cluster_sizes = [int(s) for s in model.summary.clusterSizes]
        # Size of the smallest group
        min_cluster_size = min(cluster_sizes) if cluster_sizes else 0
        # Size of the biggest group
        max_cluster_size = max(cluster_sizes) if cluster_sizes else 0

        # Save the scores of this K
        k_sweep_results.append({
            "k": k,
            "is_baseline_k": (k == baseline_k),
            "silhouette_score": round(sil, 4),
            "wssse_inertia": round(wssse, 2),
            "davies_bouldin_index": dbi,
            "calinski_harabasz_index": chi,
            "min_cluster_size": min_cluster_size,
            "min_cluster_share_pct": round(min_cluster_size * 100.0 / max(total_customers, 1), 2),
            "max_cluster_size": max_cluster_size,
            "max_cluster_share_pct": round(max_cluster_size * 100.0 / max(total_customers, 1), 2),
            "cluster_sizes": str(cluster_sizes),
        })
        # Keep the trained model
        trained_models[k] = model

    # Select K: among K >= 3 whose smallest segment holds >= 1.5% of customers, take the highest Silhouette
    viable_candidates = [
        r for r in k_sweep_results
        if r["k"] >= 3 and r["min_cluster_share_pct"] >= 1.5
    ]
    if not viable_candidates:                                 # fall back to all K if none qualifies
        viable_candidates = k_sweep_results

    # Take the K with the best score
    best_k_entry = sorted(
        viable_candidates,
        key=lambda r: (r["silhouette_score"], -r["davies_bouldin_index"]),   # ties: lower DBI wins
        reverse=True,
    )[0]
    # The chosen number of groups
    selected_k = int(best_k_entry["k"])
    # The model with this number of groups
    selected_model = trained_models[selected_k]

    clustered_df = selected_model.transform(scaled_rfm_df)   # final segment of every customer

    # Real (unscaled) RFM averages of every segment
    profile_df = (
        clustered_df.groupBy("segment_id")
        .agg(
            F.count("*").alias("customer_count"),
            F.round(F.avg("recency_days"), 2).alias("avg_recency"),
            F.expr("percentile_approx(recency_days, 0.5)").alias("median_recency"),
            F.round(F.avg("frequency_sessions"), 2).alias("avg_frequency"),
            F.expr("percentile_approx(frequency_sessions, 0.5)").alias("median_frequency"),
            F.round(F.avg("raw_purchase_event_count"), 2).alias("avg_raw_purchase_events"),
            F.round(F.avg("monetary_value"), 5).alias("avg_monetary"),
            F.expr("percentile_approx(monetary_value, 0.5)").alias("median_monetary"),
            F.round(F.sum("monetary_value"), 3).alias("total_segment_recorded_value"),
        )
        .withColumn("customer_share_pct", F.round(F.col("customer_count") * 100.0 / F.lit(max(total_customers, 1)), 2))
        .orderBy("segment_id")
    )

    # Bring the group averages to Python
    raw_profiles = [r.asDict() for r in profile_df.collect()]
    # Give each group a readable name
    label_map = assign_descriptive_cluster_labels(raw_profiles)

    # Spark expression that turns a segment id into its readable name
    label_expr = F.lit("Unassigned")
    # Write the name next to the group number
    for cid, cname in label_map.items():
        label_expr = F.when(F.col("segment_id") == cid, F.lit(cname)).otherwise(label_expr)

    # one row per customer with the segment and the RFM values
    customer_segments_df = (
        clustered_df
        .withColumn("segment_name", label_expr)
        .select(
            "customer_id",
            "segment_id",
            "segment_name",
            "recency_days",
            "frequency_sessions",
            "raw_purchase_event_count",
            "distinct_products_purchased",
            "monetary_value",
            "recency_log1p",
            "frequency_log1p",
            "monetary_log1p",
        )
    )

    # one row per segment with its name and averages
    enriched_profile_df = (
        profile_df.withColumn("segment_name", label_expr)
        .select(
            "segment_id",
            "segment_name",
            "customer_count",
            "customer_share_pct",
            "avg_recency",
            "median_recency",
            "avg_frequency",
            "median_frequency",
            "avg_raw_purchase_events",
            "avg_monetary",
            "median_monetary",
            "total_segment_recorded_value",
        )
        .orderBy("segment_id")
    )

    metrics_spark_df = spark.createDataFrame(pd.DataFrame(k_sweep_results))   # the K sweep as a table

    # The scores of the fixed K, used for comparison
    baseline_entry = next((r for r in k_sweep_results if r["k"] == baseline_k), k_sweep_results[0])

    # Put all the results in one report
    report = {
        "total_segmented_training_customers": total_customers,
        "baseline_k": baseline_k,
        "baseline_metrics": baseline_entry,
        "selected_k": selected_k,
        "selected_k_metrics": best_k_entry,
        "k_sweep_results": k_sweep_results,
        "cluster_profiles": [r.asDict() for r in enriched_profile_df.collect()],
        "methodology_notes": [
            "RFM computed on training baskets only (each customer's earlier baskets), so the test baskets are never seen.",
            "R = days from the customer's last training basket to the last day of the training data (lower = more "
            "recent), F = number of baskets (shopping days), M = money spent (H&M's scaled prices).",
            "Log1p transformation and Spark StandardScaler fitted only on training customers.",
            "K selection rule: among K >= 3 whose smallest segment holds at least 1.5% of buyers, pick the highest Silhouette (ties: lower Davies-Bouldin).",
            f"Selected K={selected_k} with Silhouette={best_k_entry['silhouette_score']} and DBI={best_k_entry['davies_bouldin_index']}.",
        ],
    }

    # Save the tables and the report
    if save_outputs:
        export_gold_dataframe(customer_segments_df, "customer_segments", max_export_rows=5000)
        export_gold_dataframe(enriched_profile_df, "cluster_profiles", save_parquet_gold=True)
        export_gold_dataframe(metrics_spark_df, "clustering_metrics", save_parquet_gold=True)
        save_json_metrics(report, "segmentation_evaluation_report.json")

    # Free the memory
    scaled_rfm_df.unpersist()

    # Give back the results
    return {
        "customer_segments_df": customer_segments_df,
        "cluster_profiles_df": enriched_profile_df,
        "clustering_metrics_df": metrics_spark_df,
        "report": report,
        "selected_k": selected_k,
        "selected_model": selected_model,
    }
