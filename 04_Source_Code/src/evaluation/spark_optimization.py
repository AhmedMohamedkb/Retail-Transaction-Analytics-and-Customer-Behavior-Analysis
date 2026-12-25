"""Spark SQL optimization experiment: the same question answered four ways.

Question: how many pieces were sold, and for how much, per section and day of week, for baskets bought on days 0
and 1 of the week (Sunday and Monday).

    1. Baseline        raw Bronze text tables: parse and check every purchase row (the same rules as Silver),
                       compute the day of week, join transactions -> articles and customers with SortMergeJoin,
                       AQE off
    2. Silver, no tuning   clean Silver tables, the day still comes from a join with the orders table,
                       SortMergeJoin, AQE off                                       (isolates the storage gain)
    3. Optimized       Silver order lines are partitioned by day of week: partition pruning (2 of 7 folders),
                       column pruning, broadcast join of the small article table, AQE  (isolates the query gain)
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

from src.data_preparation.preprocessing import CUSTOMER_ID
from src.utils.config import resolve_path
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics
from src.utils.table_io import read_table

DAYS = [0, 1]   # the query looks at baskets bought on these days of the week (0 = Sunday, 1 = Monday)


def _plan(df: DataFrame) -> str:
    """The physical plan that Spark will run (the text of explain()), to show joins and pruning."""
    # Ask Spark for its plan as text
    try:
        return df._sc._jvm.PythonSQLUtils.explainString(df._jdf.queryExecution(), "simple")
    except Exception:                                         # fallback: capture what explain() prints
        buf = StringIO()
        # If that fails, catch the text that Spark prints
        with contextlib.redirect_stdout(buf):
            df.explain(False)
        return buf.getvalue()


def _aggregate(df: DataFrame) -> DataFrame:
    """The question itself: pieces and revenue per section and day (input has `units` and `revenue` per row)."""
    # Add up the pieces and the money for each section and day
    return (
        df.groupBy("department", "order_dow")
        .agg(F.sum("units").alias("items"), F.sum("revenue").alias("revenue"))
        .orderBy("department", "order_dow")
    )


def _timed(build, n: int, clear: bool = True):
    """Run the query n times and return (run times in seconds, result rows of the last run)."""
    # The times will be stored here
    times, rows = [], []
    # Repeat the query a few times
    for _ in range(max(n, 1)):
        if clear:                                             # start every run without cached data (fair timing)
            SparkSession.getActiveSession().catalog.clearCache()
        # Start the clock
        t0 = time.perf_counter()
        rows = build().collect()                              # collect() forces Spark to really run the query
        times.append(round(time.perf_counter() - t0, 4))
    # Give back the times and the result
    return times, rows


def _int(c: str) -> F.Column:
    """Text -> whole number (NULL when the text is not a whole number)."""
    # Keep the value only if it has digits only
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
        # Use the saved table if it exists
        p = resolve_path(path)
        return read_table(spark, p) if p.exists() else fallback

    # raw text tables (Bronze) and clean tables (Silver)
    b_tx = table("01_Dataset/lakehouse/bronze/transactions", bronze["transactions"])
    # The raw tables
    b_articles = table("01_Dataset/lakehouse/bronze/articles", bronze["articles"])
    b_customers = table("01_Dataset/lakehouse/bronze/customers", bronze["customers"])
    # The clean tables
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
            """Raw text: convert and check every row (the Silver rules), then join articles and customers."""
            # Remove the spaces around the date and the price
            day = F.trim(F.col("t_dat"))
            price = F.trim(F.col("price"))
            # Read the purchases from the raw text
            tx = (b_tx.select(
                      F.when(day.rlike(r"^\d{4}-\d{2}-\d{2}$"), F.to_date(day, "yyyy-MM-dd")).alias("d"),
                      F.lower(F.trim(F.col("customer_id"))).alias("customer_id"),
                      _int("article_id").alias("product_id"),
                      F.when(price.rlike(r"^\d+(\.\d+)?([eE]-?\d+)?$"), price.cast("double")).alias("price"),
                      _int("sales_channel_id").alias("channel"))
                  .filter(F.col("d").isNotNull() & F.col("customer_id").rlike(CUSTOMER_ID)
                          & F.col("product_id").isNotNull() & (F.col("price") > 0) & F.col("channel").isin(1, 2))
                  .withColumn("order_dow", F.dayofweek("d") - 1)
                  .filter(F.col("order_dow").isin(DAYS)))
            # Read the articles from the raw text
            arts = (b_articles.select(_int("article_id").alias("product_id"),
                                      F.coalesce(F.nullif(F.trim(F.col("index_name")), F.lit("")),
                                                 F.lit("Unknown")).alias("department"))
                    .filter(F.col("product_id").isNotNull()).dropDuplicates(["product_id"]))
            # Read the customers from the raw text
            custs = (b_customers.select(F.lower(F.trim(F.col("customer_id"))).alias("customer_id"))
                     .filter(F.col("customer_id").rlike(CUSTOMER_ID)).dropDuplicates(["customer_id"]))
            # one raw row = one piece; its price is the revenue of that piece
            return _aggregate(tx.join(arts, "product_id").join(custs, "customer_id")
                              .select("department", "order_dow", F.lit(1).alias("units"),
                                      F.col("price").alias("revenue")))

        # Save the plan of version 1
        base_plan = _plan(baseline())
        # Measure the time of version 1
        base_times, base_rows = _timed(baseline, n_repeats)

        # ---------------------------------------------------------------- 2. Silver, no tuning
        def silver_plain() -> DataFrame:
            """Clean tables, but the day still comes from a join with the orders table (no pruning)."""
            # Read the clean lines
            items = s_items.select("order_id", "product_id", F.col("quantity").alias("units"),
                                   F.col("spend").alias("revenue"))
            # Keep only Sunday and Monday
            days = s_orders.select("order_id", "order_dow").filter(F.col("order_dow").isin(DAYS))
            # Join the tables without any help to Spark
            return _aggregate(items.join(days, "order_id").join(s_products.select("product_id", "department"), "product_id"))

        # Save the plan of version 1b
        plain_plan = _plan(silver_plain())
        # Measure the time of version 1b
        plain_times, plain_rows = _timed(silver_plain, n_repeats)

        # ---------------------------------------------------------------- 3. optimized
        spark.conf.set("spark.sql.adaptive.enabled", "true")            # AQE on
        spark.conf.set("spark.sql.autoBroadcastJoinThreshold", "10485760")   # broadcast tables under 10 MB

        def pruned() -> DataFrame:
            """Only the 2 day folders and the 4 needed columns are read."""
            return (s_items.filter(F.col("order_dow").isin(DAYS))              # partition pruning
                    .select("product_id", F.col("quantity").alias("units"),    # column pruning
                            F.col("spend").alias("revenue"), "order_dow"))

        def optimized(src=None) -> DataFrame:
            """Pruned data + broadcast join of the small product table."""
            # Read only the folders and columns we need
            src = src if src is not None else pruned()
            # Send the small table to every worker (broadcast join)
            return _aggregate(src.join(broadcast(s_products.select("product_id", "department")), "product_id"))

        # Save the plan of version 2
        opt_plan = _plan(optimized())
        # Measure the time of version 2
        opt_times, opt_rows = _timed(optimized, n_repeats)

        # ---------------------------------------------------------------- 4. optimized + cache
        cached = pruned().cache()
        # Start the clock
        t0 = time.perf_counter()
        cached.count()                                        # fill the cache once (time reported separately)
        cache_fill = round(time.perf_counter() - t0, 4)
        # Measure the time with the data in memory
        warm_times, warm_rows = _timed(lambda: optimized(cached), n_repeats, clear=False)
        # Free the memory
        cached.unpersist()

        # ---------------------------------------------------------------- equivalence
        def as_map(rows):
            """Result rows as {(section, day): (pieces, revenue)} so they can be compared."""
            # Turn the rows into a dictionary, so they are easy to compare
            return {(r["department"], int(r["order_dow"])): (int(r["items"]), float(r["revenue"] or 0)) for r in rows}

        def same(a, b) -> bool:
            """Same groups and pieces; revenue equal up to floating-point rounding (sums run in another order)."""
            # Same keys and almost the same numbers
            return a.keys() == b.keys() and all(
                a[k][0] == b[k][0] and abs(a[k][1] - b[k][1]) <= 1e-6 * max(1.0, abs(a[k][1])) for k in a)

        # The result of version 1 is the correct one
        ref = as_map(base_rows)
        # every version must give the same numbers as the baseline
        equivalent = all(same(as_map(rows), ref) for rows in (plain_rows, opt_rows, warm_rows))

        # median of the repeated runs (less sensitive to one slow run)
        med = {k: round(float(np.median(v)), 4) for k, v in
               (("base", base_times), ("plain", plain_times), ("opt", opt_times), ("warm", warm_times))}
        # Rows read by version 1
        rows_bronze = int(b_tx.count())
        # Rows read by version 2
        rows_window = int(pruned().count())

        # Name and details of the four versions
        variants = [
            ("1. Baseline (raw Bronze text, 2 SortMergeJoins, AQE off)", rows_bronze, med["base"], base_times,
             "SortMergeJoin", "No", "No (all text columns parsed)", "false", "none"),
            ("1b. Silver tables, SortMergeJoin, AQE off", int(s_items.count()), med["plain"], plain_times,
             "SortMergeJoin", "No (day taken from a join)", "Automatic only", "false", "none"),
            ("2. Optimized (partition + column pruning, broadcast join, AQE)", rows_window, med["opt"], opt_times,
             "BroadcastHashJoin", "Yes (2 of 7 day partitions)", "Yes (4 columns)", "true", "none"),
            ("3. Optimized + cache", rows_window, med["warm"], warm_times,
             "BroadcastHashJoin", "Yes", "Yes (4 columns cached)", "true", f"warm (fill {cache_fill}s)"),
        ]
        # One row per version, with its middle time
        metrics_rows = [
            {"query_variant": name, "input_rows_scanned": scanned, "median_runtime_sec": m,
             "min_runtime_sec": min(ts), "max_runtime_sec": max(ts),
             "speedup_vs_baseline": round(med["base"] / max(m, 1e-4), 2), "join_strategy": join,
             "partition_pruning": pp, "column_pruning": cp, "aqe_enabled": aqe, "cache_state": cache,
             "output_rows": len(opt_rows), "result_equivalence_verified": equivalent}
            for name, scanned, m, ts, join, pp, cp, aqe, cache in variants
        ]
        # Put the rows in a table
        perf_pdf = pd.DataFrame(metrics_rows)

        # Put all the results in one report
        report = {
            "question": "Pieces sold and revenue per section and day of week, for baskets bought on days 0 and 1 "
                        "(Sunday and Monday)",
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
        # Save the table and the report
        if save_outputs:
            export_gold_dataframe(spark.createDataFrame(perf_pdf), "spark_performance_metrics", save_parquet_gold=True)
            save_json_metrics(report, "spark_optimization_report.json")
        # Give back the results
        return {"metrics_pdf": perf_pdf, "report": report}
    finally:
        for k, v in prev.items():                             # put the original Spark settings back
            spark.conf.set(k, v)
