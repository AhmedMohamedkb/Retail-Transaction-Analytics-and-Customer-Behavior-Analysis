"""Spark SQL optimization experiment: the same question answered four ways.

Question: how many items, and how many reordered items, per department and day of week, for orders placed on
days 0 and 1 of the week.

    1. Baseline        raw Bronze text tables: parse, join order items -> orders -> products -> departments
                       with SortMergeJoin, AQE off
    2. Silver, no tuning   clean Silver tables, the day still comes from a join with the orders table,
                       SortMergeJoin, AQE off                                       (isolates the storage gain)
    3. Optimized       Silver order items are partitioned by day of week: partition pruning (2 of 7 folders),
                       column pruning, broadcast join of the small product table, AQE  (isolates the query gain)
    4. Optimized+cache the pruned data cached in memory, query repeated

All four must return the same numbers (checked at the end).
"""

from io import StringIO
from typing import Any, Dict, List
import contextlib
import time

import numpy as np
import pandas as pd
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.functions import broadcast

from src.utils.config import resolve_path
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics
from src.utils.table_io import read_table

DAYS = [0, 1]   # the query looks at orders placed on these days of the week


def _plan(df: DataFrame) -> str:
    """The physical plan that Spark will run (the text of explain()), to show joins and pruning."""
    try:
        return df._sc._jvm.PythonSQLUtils.explainString(df._jdf.queryExecution(), "simple")
    except Exception:                                         # fallback: capture what explain() prints
        buf = StringIO()
        with contextlib.redirect_stdout(buf):
            df.explain(False)
        return buf.getvalue()


def _aggregate(df: DataFrame) -> DataFrame:
    """The question itself: items and reordered items per department and day."""
    return (
        df.groupBy("department", "order_dow")
        .agg(F.count("*").alias("items"), F.sum("reordered").alias("reordered_items"))
        .orderBy("department", "order_dow")
    )


def _timed(build, n: int, clear: bool = True):
    """Run the query n times and return (run times in seconds, result rows of the last run)."""
    times, rows = [], []
    for _ in range(max(n, 1)):
        if clear:                                             # start every run without cached data (fair timing)
            SparkSession.getActiveSession().catalog.clearCache()
        t0 = time.perf_counter()
        rows = build().collect()                              # collect() forces Spark to really run the query
        times.append(round(time.perf_counter() - t0, 4))
    return times, rows


def _int(c: str) -> F.Column:
    """Text -> whole number (NULL when the text is not a whole number)."""
    return F.when(F.trim(F.col(c)).rlike(r"^\d+$"), F.trim(F.col(c)).cast("long"))


def run_spark_optimization_experiments(
    spark: SparkSession,
    bronze: Dict[str, DataFrame],
    silver: Dict[str, DataFrame],
    n_repeats: int = 3,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Time the four versions of the query, check they give the same answer, and save the results."""
    def table(path: str, fallback: DataFrame) -> DataFrame:
        """Read the stored Lakehouse table (or use the in-memory one when nothing was stored, e.g. in tests)."""
        p = resolve_path(path)
        return read_table(spark, p) if p.exists() else fallback

    # raw text tables (Bronze) and clean tables (Silver)
    b_items = table("01_Dataset/lakehouse/bronze/order_products", bronze["order_products"])
    b_orders = table("01_Dataset/lakehouse/bronze/orders", bronze["orders"])
    b_products = table("01_Dataset/lakehouse/bronze/products", bronze["products"])
    b_depts = table("01_Dataset/lakehouse/bronze/departments", bronze["departments"])
    s_items = table("01_Dataset/lakehouse/silver/order_items", silver["order_items"])
    s_orders = table("01_Dataset/lakehouse/silver/orders", silver["orders"])
    s_products = table("01_Dataset/lakehouse/silver/products", silver["products"])

    # remember the current settings, so they can be put back at the end
    prev = {k: spark.conf.get(k, d) for k, d in (("spark.sql.adaptive.enabled", "true"),
                                                 ("spark.sql.autoBroadcastJoinThreshold", "10485760"))}
    try:
        # ---------------------------------------------------------------- 1. baseline
        spark.conf.set("spark.sql.adaptive.enabled", "false")           # AQE off
        spark.conf.set("spark.sql.autoBroadcastJoinThreshold", "-1")    # no automatic broadcast joins

        def baseline() -> DataFrame:
            """Raw text: convert and check every row, then join the four tables."""
            items = (b_items.select(_int("order_id").alias("order_id"), _int("product_id").alias("product_id"),
                                    _int("add_to_cart_order").alias("cart"),
                                    F.trim(F.col("reordered")).cast("int").alias("reordered"))
                     .filter(F.col("order_id").isNotNull() & F.col("product_id").isNotNull()
                             & (F.col("cart") >= 1) & F.col("reordered").isin(0, 1))
                     .dropDuplicates(["order_id", "product_id"]))
            orders = (b_orders.select(_int("order_id").alias("order_id"), _int("order_dow").alias("order_dow"))
                      .filter(F.col("order_dow").isin(DAYS)))
            products = b_products.select(_int("product_id").alias("product_id"),
                                         _int("department_id").alias("department_id"))
            depts = b_depts.select(_int("department_id").alias("department_id"),
                                   F.trim(F.col("department")).alias("department"))
            return _aggregate(items.join(orders, "order_id").join(products, "product_id")
                              .join(depts, "department_id", "left")
                              .withColumn("department", F.coalesce("department", F.lit("missing"))))

        base_plan = _plan(baseline())
        base_times, base_rows = _timed(baseline, n_repeats)

        # ---------------------------------------------------------------- 2. Silver, no tuning
        def silver_plain() -> DataFrame:
            """Clean tables, but the day still comes from a join with the orders table (no pruning)."""
            items = s_items.drop("department", "order_dow")
            days = s_orders.select("order_id", "order_dow").filter(F.col("order_dow").isin(DAYS))
            return _aggregate(items.join(days, "order_id").join(s_products.select("product_id", "department"), "product_id"))

        plain_plan = _plan(silver_plain())
        plain_times, plain_rows = _timed(silver_plain, n_repeats)

        # ---------------------------------------------------------------- 3. optimized
        spark.conf.set("spark.sql.adaptive.enabled", "true")            # AQE on
        spark.conf.set("spark.sql.autoBroadcastJoinThreshold", "10485760")   # broadcast tables under 10 MB

        def pruned() -> DataFrame:
            """Only the 2 day folders and the 3 needed columns are read."""
            return (s_items.filter(F.col("order_dow").isin(DAYS))              # partition pruning
                    .select("product_id", "reordered", "order_dow"))           # column pruning

        def optimized(src=None) -> DataFrame:
            """Pruned data + broadcast join of the small product table."""
            src = src if src is not None else pruned()
            return _aggregate(src.join(broadcast(s_products.select("product_id", "department")), "product_id"))

        opt_plan = _plan(optimized())
        opt_times, opt_rows = _timed(optimized, n_repeats)

        # ---------------------------------------------------------------- 4. optimized + cache
        cached = pruned().cache()
        t0 = time.perf_counter()
        cached.count()                                        # fill the cache once (time reported separately)
        cache_fill = round(time.perf_counter() - t0, 4)
        warm_times, warm_rows = _timed(lambda: optimized(cached), n_repeats, clear=False)
        cached.unpersist()

        # ---------------------------------------------------------------- equivalence
        def as_map(rows):
            """Result rows as {(department, day): (items, reordered items)} so they can be compared."""
            return {(r["department"], int(r["order_dow"])): (int(r["items"]), int(r["reordered_items"] or 0)) for r in rows}

        ref = as_map(base_rows)
        # every version must give exactly the same numbers as the baseline
        equivalent = all(as_map(rows) == ref for rows in (plain_rows, opt_rows, warm_rows))

        # median of the repeated runs (less sensitive to one slow run)
        med = {k: round(float(np.median(v)), 4) for k, v in
               (("base", base_times), ("plain", plain_times), ("opt", opt_times), ("warm", warm_times))}
        rows_bronze = int(b_items.count())
        rows_window = int(pruned().count())

        variants = [
            ("1. Baseline (raw Bronze text, 3 SortMergeJoins, AQE off)", rows_bronze, med["base"], base_times,
             "SortMergeJoin", "No", "No (all text columns parsed)", "false", "none"),
            ("1b. Silver tables, SortMergeJoin, AQE off", int(s_items.count()), med["plain"], plain_times,
             "SortMergeJoin", "No (day taken from a join)", "Automatic only", "false", "none"),
            ("2. Optimized (partition + column pruning, broadcast join, AQE)", rows_window, med["opt"], opt_times,
             "BroadcastHashJoin", "Yes (2 of 7 day partitions)", "Yes (3 columns)", "true", "none"),
            ("3. Optimized + cache", rows_window, med["warm"], warm_times,
             "BroadcastHashJoin", "Yes", "Yes (3 columns cached)", "true", f"warm (fill {cache_fill}s)"),
        ]
        metrics_rows = [
            {"query_variant": name, "input_rows_scanned": scanned, "median_runtime_sec": m,
             "min_runtime_sec": min(ts), "max_runtime_sec": max(ts),
             "speedup_vs_baseline": round(med["base"] / max(m, 1e-4), 2), "join_strategy": join,
             "partition_pruning": pp, "column_pruning": cp, "aqe_enabled": aqe, "cache_state": cache,
             "output_rows": len(opt_rows), "result_equivalence_verified": equivalent}
            for name, scanned, m, ts, join, pp, cp, aqe, cache in variants
        ]
        perf_pdf = pd.DataFrame(metrics_rows)

        report = {
            "question": "Items and reordered items per department and day of week, for orders placed on days 0 and 1",
            "window": {"days_of_week": DAYS},
            "computing_environment": {
                "spark_version": spark.version,
                "master": spark.sparkContext.master,
                "default_parallelism": spark.sparkContext.defaultParallelism,
                "environment_note": "Single machine (local[*]). Speed-ups come from reading less data and avoiding "
                                    "shuffles, not from adding machines.",
            },
            "dataset_scale": {"bronze_rows": rows_bronze, "rows_in_window": rows_window},
            "timings": {
                "n_repeats": n_repeats,
                "baseline_median_sec": med["base"],
                "silver_unoptimized_median_sec": med["plain"],
                "optimized_cold_median_sec": med["opt"],
                "optimized_warm_median_sec": med["warm"],
                "cache_materialization_sec": cache_fill,
                "speedup_lakehouse_storage_only": round(med["base"] / max(med["plain"], 1e-4), 2),
                "speedup_join_and_aqe_only": round(med["plain"] / max(med["opt"], 1e-4), 2),
                "speedup_cold_vs_baseline": round(med["base"] / max(med["opt"], 1e-4), 2),
                "speedup_warm_vs_baseline": round(med["base"] / max(med["warm"], 1e-4), 2),
            },
            "result_correctness": {"output_row_count": len(opt_rows), "exact_equivalence_verified": equivalent},
            "physical_plans": {"baseline_physical_plan": base_plan, "silver_unoptimized_physical_plan": plain_plan,
                               "optimized_physical_plan": opt_plan},
            "comparison_table": metrics_rows,
        }
        if save_outputs:
            export_gold_dataframe(spark.createDataFrame(perf_pdf), "spark_performance_metrics", save_parquet_gold=True)
            save_json_metrics(report, "spark_optimization_report.json")
        return {"metrics_pdf": perf_pdf, "report": report}
    finally:
        for k, v in prev.items():                             # put the original Spark settings back
            spark.conf.set(k, v)
