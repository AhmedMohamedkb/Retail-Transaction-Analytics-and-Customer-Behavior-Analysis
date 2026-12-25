"""Initial audit of the raw H&M data (run on the Bronze tables, before any cleaning).

Answers: how big is the data, what is missing or invalid, are there repeated rows, and are the baskets (one
customer's purchases on one day) rich enough for "bought together" analysis?
"""

from typing import Any, Dict, List, Optional

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.data_preparation.preprocessing import CUSTOMER_ID
from src.data_preparation.read_raw_data import COLUMNS, discover_dataset_files
from src.utils.config import get_active_mode_config, load_config
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics


def _missing(df: DataFrame, cols: List[str]) -> Dict[str, int]:
    """Number of empty values (NULL or blank text) in each column, counted in one pass over the data."""
    # Count the empty values of every column in one pass
    row = df.agg(*[
        F.sum(F.when(F.col(c).isNull() | (F.trim(F.col(c)) == ""), 1).otherwise(0)).alias(c) for c in cols
    ]).first().asDict()
    # Give back the counts as whole numbers
    return {c: int(row[c] or 0) for c in cols}


def run_dataset_audit(
    spark: SparkSession,
    bronze: Dict[str, DataFrame],
    cfg: Optional[Dict[str, Any]] = None,
    mode_override: Optional[str] = None,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Measure size, missing values, invalid values, repeated rows and basket sizes of the raw data."""
    # Read the settings if they were not given
    cfg = cfg or load_config()
    # Settings of the chosen mode
    mode_cfg = get_active_mode_config(cfg, mode_override)
    # The three raw tables
    tx, articles, customers = bronze["transactions"], bronze["articles"], bronze["customers"]

    # The purchase rows are used by several checks below, so keep the needed columns in memory once
    day = F.trim(F.col("t_dat"))
    # Give the purchase columns their types
    t = tx.select(day.alias("t_dat"), F.lower(F.trim("customer_id")).alias("customer_id"),
                  F.trim("article_id").alias("article_id"), F.trim("price").alias("price"),
                  F.trim("sales_channel_id").alias("channel")).cache()
    try:
        # --- purchase rows: size and invalid values (one pass)
        it = t.agg(
            F.count("*").alias("rows"),
            F.countDistinct("customer_id").alias("customers"),
            F.countDistinct("article_id").alias("articles"),
            F.min(F.when(F.col("t_dat").rlike(r"^\d{4}-\d{2}-\d{2}$"), F.col("t_dat"))).alias("first_day"),
            F.max(F.when(F.col("t_dat").rlike(r"^\d{4}-\d{2}-\d{2}$"), F.col("t_dat"))).alias("last_day"),
            F.sum(F.when(~F.col("t_dat").rlike(r"^\d{4}-\d{2}-\d{2}$") | F.col("t_dat").isNull(), 1)
                  .otherwise(0)).alias("invalid_dates"),
            F.sum(F.when(~F.col("customer_id").rlike(CUSTOMER_ID) | F.col("customer_id").isNull(), 1)
                  .otherwise(0)).alias("invalid_customer_ids"),
            F.sum(F.when(~F.col("article_id").rlike(r"^\d+$") | F.col("article_id").isNull(), 1)
                  .otherwise(0)).alias("invalid_article_ids"),
            F.sum(F.when(F.col("price").cast("double").isNull() | (F.col("price").cast("double") <= 0), 1)
                  .otherwise(0)).alias("invalid_prices"),
            F.sum(F.when(~F.col("channel").isin("1", "2") | F.col("channel").isNull(), 1)
                  .otherwise(0)).alias("invalid_channels"),
            F.sum(F.when(F.col("channel") == "2", 1).otherwise(0)).alias("online_rows"),
        ).first().asDict()
        # Number of purchase rows
        n_rows = int(it["rows"] or 0)

        # repeated rows: the same customer, day and article more than once (= more than one piece bought)
        repeats = (t.groupBy("customer_id", "t_dat", "article_id").count()
                   .agg(F.sum(F.col("count") - 1).alias("extra"),
                        F.sum(F.when(F.col("count") > 1, 1).otherwise(0)).alias("lines"))).first()

        # purchase rows whose article / customer is not in the other files (left_anti = rows with no match)
        known_articles = articles.select(F.trim("article_id").alias("article_id")).distinct()
        # Purchases of articles that are not in the catalog
        unknown_articles = t.join(known_articles, "article_id", "left_anti").count()
        # All customer IDs, once each
        known_customers = customers.select(F.lower(F.trim("customer_id")).alias("customer_id")).distinct()
        # Purchases of customers that are not in the file
        unknown_customers = t.join(known_customers, "customer_id", "left_anti").count()

        # rows per month (shows the time span and the seasons)
        months = (t.withColumn("month", F.substring("t_dat", 1, 7)).groupBy("month")
                  .agg(F.count("*").alias("rows"), F.countDistinct("customer_id").alias("customers"))
                  .orderBy("month"))

        # --- basket suitability: one basket = one customer's purchases on one day
        sizes = t.groupBy("customer_id", "t_dat").agg(F.countDistinct("article_id").alias("size"))
        b = sizes.agg(
            F.count("*").alias("baskets"),
            F.sum(F.when(F.col("size") == 1, 1).otherwise(0)).alias("single"),     # baskets with one article
            F.sum(F.when(F.col("size") >= 2, 1).otherwise(0)).alias("multi"),      # usable for "bought together"
            F.round(F.avg("size"), 3).alias("avg_size"),
            F.expr("percentile_approx(size, 0.5)").alias("median_size"),
            F.max("size").alias("max_size"),
        ).first().asDict()
        # Number of baskets (at least 1, so we never divide by zero)
        n_baskets = max(int(b["baskets"] or 0), 1)
        # customers who come back on another day (needed to learn from the past and test on the next basket)
        per_cust = sizes.groupBy("customer_id").count()
        # Customers who bought on two days or more
        repeat_customers = per_cust.filter(F.col("count") >= 2).count()
        # distribution of basket sizes (sizes above 30 are grouped as 30 for the chart)
        size_dist = (sizes.withColumn("basket_size", F.least(F.col("size"), F.lit(30)))
                     .groupBy("basket_size").agg(F.count("*").alias("orders")).orderBy("basket_size"))

        # --- missing values per column of each file
        miss = {
            "transactions": _missing(tx, COLUMNS["transactions"]),
            "articles": _missing(articles, COLUMNS["articles"]),
            "customers": _missing(customers, COLUMNS["customers"]),
        }
        # Count the articles and the customers
        n_articles, n_customers = int(articles.count()), int(customers.count())
        # Articles that appear twice
        dup_articles = n_articles - int(known_articles.count())
        # Turn the ages into numbers
        ages = customers.select(F.trim("age").cast("double").alias("age"))
        # Count the ages that make no sense
        bad_age = ages.filter(F.col("age").isNotNull() & ~F.col("age").between(16, 99)).count()

        files = discover_dataset_files(cfg, measure_images=True) if save_outputs else {}   # names and sizes on disk
        csv_mb = sum(files[k]["size_mb"] for k in COLUMNS) if files else None
        # Size of the photos in MB
        img_mb = files.get("images", {}).get("size_mb") if files else None

        # --- everything in one report (saved as JSON for the website and the report)
        n_total = {"transactions": max(n_rows, 1), "articles": max(n_articles, 1), "customers": max(n_customers, 1)}
        # Put all the numbers in one report
        report = {
            "execution_mode": mode_cfg.get("mode_name"),
            "customer_sample_pct": mode_cfg.get("customer_sample_pct"),
            "files": files,
            "raw_size_mb": round((csv_mb or 0) + (img_mb or 0), 1) if files else None,
            "csv_size_mb": round(csv_mb, 1) if csv_mb else None,
            "images_size_mb": img_mb,
            "transactions": {
                "rows": n_rows,
                "customers": int(it["customers"] or 0),
                "articles_bought": int(it["articles"] or 0),
                "first_day": it["first_day"], "last_day": it["last_day"],
                "invalid_dates": int(it["invalid_dates"] or 0),
                "invalid_customer_ids": int(it["invalid_customer_ids"] or 0),
                "invalid_article_ids": int(it["invalid_article_ids"] or 0),
                "invalid_prices": int(it["invalid_prices"] or 0),
                "invalid_sales_channels": int(it["invalid_channels"] or 0),
                "online_share_pct": round(int(it["online_rows"] or 0) * 100.0 / max(n_rows, 1), 2),
                "repeated_rows_same_day_article": int(repeats["extra"] or 0),
                "lines_with_quantity_above_1": int(repeats["lines"] or 0),
                "articles_not_in_catalog": int(unknown_articles),
                "customers_not_in_customer_file": int(unknown_customers),
                "repeated_rows_note": "H&M writes one row per piece: identical rows on the same day are pieces of "
                                      "the same purchase and are merged into a quantity in Silver.",
            },
            "articles": {"rows": n_articles, "duplicate_article_ids": int(dup_articles)},
            "customers": {"rows": n_customers, "age_outside_16_99": int(bad_age)},
            "missing_values": miss,
            "missing_value_percentages": {f"{table}.{c}": round(v * 100.0 / n_total[table], 2)
                                          for table, cols in miss.items() for c, v in cols.items()},
            "basket_suitability": {
                "definition": "basket = one customer's purchases on one day",
                "baskets": int(b["baskets"] or 0),
                "single_item_baskets": int(b["single"] or 0),
                "multi_item_baskets": int(b["multi"] or 0),
                "multi_item_share_pct": round(int(b["multi"] or 0) * 100.0 / n_baskets, 2),
                "avg_items": float(b["avg_size"] or 0),
                "median_items": int(b["median_size"] or 0),
                "max_items": int(b["max_size"] or 0),
                "customers_with_2_plus_baskets": int(repeat_customers),
            },
        }
        # Save the report and the two tables
        if save_outputs:
            save_json_metrics(report, "dataset_audit_report.json")
            export_gold_dataframe(months, "audit_rows_per_month", save_parquet_gold=False)
            export_gold_dataframe(size_dist, "audit_basket_sizes", save_parquet_gold=False)
        # Give back the report
        return report
    finally:
        t.unpersist()                                      # free the memory even if a check fails
