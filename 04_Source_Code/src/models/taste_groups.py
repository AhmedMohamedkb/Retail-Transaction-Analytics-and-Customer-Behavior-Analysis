"""Taste segments: group customers by WHAT they buy (Spark MLlib K-Means).

RFM segments describe customer value (how recently, how often, how much). They do not say what a customer likes,
so two customers in the same RFM segment can fill their baskets with completely different clothes. Taste segments
use:

    share of the customer's items in each H&M section (Ladieswear, Divided, Menswear, Sport, Baby, Children, ...)

All features are shares between 0 and 1, so they are already on the same scale (no scaler is needed) and the
K-Means centroids can be read directly ("70% Ladieswear, 20% Divided").

Because the features only describe items, a NEW customer (no training orders) can be placed in a taste segment
from the items in their current basket: see TasteAssigner in src/evaluation/recommender.py.
"""

from typing import Any, Dict, List
import re

import numpy as np
import pandas as pd
from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import ClusteringEvaluator
from pyspark.ml.feature import VectorAssembler
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.models.kmeans import compute_dbi_and_chi_from_centroids
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def feature_name(group: str) -> str:
    """Column name for a section, e.g. 'Baby Sizes 50-98' -> 'share_baby_sizes_50_98'."""
    # Use small letters, and replace spaces and symbols with _
    return "share_" + re.sub(r"[^a-z0-9]+", "_", group.lower()).strip("_")


def compute_taste_features(train_items: DataFrame, groups: List[str]) -> DataFrame:
    """One row per training customer: share of items in each section."""
    # Count the pieces of each customer
    aggs = [F.count("*").alias("total_units")]
    for g in groups:
        # average of 1/0 = share of the customer's items that are in section g
        aggs.append(F.avg(F.when(F.col("department") == g, 1.0).otherwise(0.0)).alias(feature_name(g)))
    # One row per customer
    return train_items.groupBy("customer_id").agg(*aggs)


def name_taste_segments(profiles: List[Dict[str, Any]], groups: List[str]) -> Dict[int, str]:
    """Readable names from the centroids: the main section(s) of each segment."""
    # The names will be stored here
    names: Dict[int, str] = {}
    # Names that were already used
    used = set()
    for p in sorted(profiles, key=lambda r: -r["customer_count"]):   # biggest segment named first
        sid = int(p["segment_id"])
        # the two departments with the largest share in this segment
        shares = sorted(((float(p[feature_name(g)]), g) for g in groups), reverse=True)
        # The first and second biggest sections
        (s1, g1), (s2, g2) = shares[0], shares[1]
        # Write the names with capital letters
        g1, g2 = g1.title(), g2.title()
        if s1 >= 0.6:                                         # one section dominates
            base = f"{g1} shoppers"
        elif s1 + s2 >= 0.6:                                  # two sections together dominate
            base = f"{g1} + {g2}"
        elif s1 >= 0.3:                                       # one section leads
            base = f"Mostly {g1}"
        else:                                                 # no clear leader
            base = "Mixed sections"
        # Start with this name
        name = base
        if name in used:                                      # keep names unique
            name = f"{name} ({sid})"
        # Remember that this name is used
        used.add(name)
        # Save the name of the group
        names[sid] = f"Taste {sid}: {name}"
    # Give back all the names
    return names


def run_taste_segmentation(
    spark: SparkSession,
    train_items: DataFrame,
    cfg: Dict[str, Any],
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Taste features per customer, K sweep, K selection, segment profiles and names."""
    # Settings of the customer groups
    seg_cfg = cfg.get("segmentation", {})
    # Settings of the taste groups
    t_cfg = seg_cfg.get("taste", {})
    # The numbers of groups to try
    k_candidates = [int(k) for k in t_cfg.get("k_candidates", [2, 3, 4, 5, 6, 7, 8])]
    # The smallest size allowed for a group
    min_share = float(t_cfg.get("min_segment_share_pct", 1.5))
    # Fixed random number, so every run gives the same result
    seed = int(cfg.get("project", {}).get("random_seed", 42))
    # The highest number of rounds for K-Means
    max_iter = int(seg_cfg.get("max_iter", 50))

    # Sections in order of volume (the feature order is fixed by the data, not by hand)
    groups = [r["department"] for r in
              train_items.groupBy("department").count().orderBy(F.col("count").desc(), "department").collect()]
    # One column name per section
    feature_cols = [feature_name(g) for g in groups]
    # Calculate the shares of every customer
    feats = compute_taste_features(train_items, groups)
    # all features of a customer in one vector column (what K-Means needs)
    data = VectorAssembler(inputCols=feature_cols, outputCol="features").transform(feats).cache()
    # Number of customers
    total = int(data.count())
    # K must be smaller than the number of customers
    k_candidates = [k for k in k_candidates if k < total] or [2]

    # The tool that calculates the Silhouette score
    evaluator = ClusteringEvaluator(featuresCol="features", predictionCol="taste_id",
                                    metricName="silhouette", distanceMeasure="squaredEuclidean")
    # The scores of every K will be stored here
    sweep: List[Dict[str, Any]] = []
    # The trained models will be stored here
    models: Dict[int, Any] = {}
    for k in k_candidates:                                    # train and measure one model per K
        model = KMeans(featuresCol="features", predictionCol="taste_id", k=k, seed=seed,
                       maxIter=max_iter, initMode="k-means||").fit(data)
        # Give each customer a group
        preds = model.transform(data)
        # Number of customers in each group
        sizes = [int(s) for s in model.summary.clusterSizes]
        # The center of each group
        centers = [np.array(c, dtype=float) for c in model.clusterCenters()]
        # How far the customers are from their centers
        wssse = float(model.summary.trainingCost)
        # Two more scores of the groups
        dbi, chi = compute_dbi_and_chi_from_centroids(preds, centers, wssse, total,
                                                      features_col="features", prediction_col="taste_id")
        # Save the scores of this K
        sweep.append({
            "k": k,
            "silhouette_score": round(float(evaluator.evaluate(preds)), 4),
            "wssse_inertia": round(wssse, 2),
            "davies_bouldin_index": dbi,
            "calinski_harabasz_index": chi,
            "min_cluster_size": min(sizes),
            "min_cluster_share_pct": round(min(sizes) * 100.0 / max(total, 1), 2),
            "max_cluster_share_pct": round(max(sizes) * 100.0 / max(total, 1), 2),
            "cluster_sizes": str(sizes),
        })
        # Keep the trained model
        models[k] = model

    # Same rule as the RFM segments: K >= 3, smallest segment >= min_share %, highest Silhouette
    viable = [r for r in sweep if r["k"] >= 3 and r["min_cluster_share_pct"] >= min_share] or sweep
    # Take the best score
    best = sorted(viable, key=lambda r: (r["silhouette_score"], -r["davies_bouldin_index"]), reverse=True)[0]
    # The chosen number of groups
    k_sel = int(best["k"])
    # The model with this number of groups
    model = models[k_sel]
    clustered = model.transform(data).drop("features")        # taste segment of every customer

    # average features of each segment (= its centroid in readable form)
    prof_df = (
        clustered.groupBy("taste_id")
        .agg(F.count("*").alias("customer_count"), F.sum("total_units").alias("total_units"),
             *[F.round(F.avg(c), 4).alias(c) for c in feature_cols])
        .withColumnRenamed("taste_id", "segment_id")
        .withColumn("customer_share_pct", F.round(F.col("customer_count") * 100.0 / F.lit(max(total, 1)), 2))
        .orderBy("segment_id")
    )
    # Bring the group averages to Python
    profiles = [r.asDict() for r in prof_df.collect()]
    # Give each group a readable name
    names = name_taste_segments(profiles, groups)
    # Add the name to every group
    for p in profiles:
        p["segment_name"] = names[int(p["segment_id"])]

    # Spark expression that turns a segment id into its name
    name_expr = F.lit("Unassigned")
    # Write the name next to the group number
    for sid, nm in names.items():
        name_expr = F.when(F.col("taste_id") == sid, F.lit(nm)).otherwise(name_expr)
    # Add the group name to every customer
    customer_taste = clustered.withColumn("taste_name", name_expr)

    centroids = [[float(x) for x in c] for c in model.clusterCenters()]   # used to place new customers
    report = {
        "features": feature_cols,
        "groups": groups,
        "total_segmented_training_customers": total,
        "selected_k": k_sel,
        "selected_k_metrics": best,
        "k_sweep_results": sweep,
        "centroids": centroids,
        "cluster_profiles": profiles,
        "methodology_notes": [
            "Features: share of the customer's training items in each H&M section (index).",
            "All features are shares between 0 and 1, so no scaling is applied and centroids are directly readable.",
            f"K selection rule: among K >= 3 whose smallest segment holds at least {min_share}% of customers, "
            "pick the highest Silhouette (ties: lower Davies-Bouldin).",
            f"Selected K={k_sel} with Silhouette={best['silhouette_score']} and DBI={best['davies_bouldin_index']}.",
            "New customers are placed in the nearest taste segment from the items of their basket (cold start).",
        ],
    }

    # Save the tables and the report
    if save_outputs:
        export_gold_dataframe(spark.createDataFrame(pd.DataFrame(profiles)), "taste_cluster_profiles", save_parquet_gold=True)
        export_gold_dataframe(spark.createDataFrame(pd.DataFrame(sweep)), "taste_clustering_metrics", save_parquet_gold=True)
        export_gold_dataframe(customer_taste, "customer_taste_segments", max_export_rows=5000)
        save_json_metrics(report, "taste_segmentation_report.json")

    # Free the memory
    data.unpersist()
    # Give back the results
    return {
        "customer_taste_df": customer_taste.select("customer_id", "taste_id", "taste_name", *feature_cols),
        "report": report,
        "selected_k": k_sel,
        "centroids": centroids,
        "groups": groups,
    }
