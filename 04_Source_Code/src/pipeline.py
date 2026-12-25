"""The whole pipeline, in order:

Bronze (raw copy) -> audit -> Silver + Quarantine -> quality checks -> Delta Lake checks -> image catalog (every
product photo read by Spark) -> Gold analytics + EDA -> split (earlier baskets = training, last basket = test)
-> RFM segments + taste segments (K-Means) -> Spark SQL optimization experiment -> baskets -> rule experiment
(product-type and article level) -> "Try the model" index + photo thumbnails -> manifest.
"""

from pathlib import Path
from typing import Any, Dict, Optional
import time

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.models.baskets import build_baskets
from src.data_preparation.audit import run_dataset_audit
from src.data_preparation.bronze import ingest_raw_to_bronze
from src.data_preparation.delta_reliability import run_delta_reliability_checks
from src.data_preparation.gold import build_core_gold_tables
from src.data_preparation.images import make_thumbnails, run_image_catalog
from src.data_preparation.quality import generate_data_quality_report
from src.data_preparation.preprocessing import transform_bronze_to_silver
from src.data_preparation.read_raw_data import discover_dataset_files
from src.evaluation.explorer_index import build_explorer_index
from src.evaluation.compare_methods import run_rule_experiment
from src.evaluation.spark_optimization import run_spark_optimization_experiments
from src.evaluation.train_test_split import split_by_customer_history
from src.models.kmeans import run_kmeans_segmentation_experiments
from src.models.rfm import compute_customer_rfm, fit_rfm_scaling_pipeline
from src.models.taste_groups import run_taste_segmentation
from src.utils.config import get_active_mode_config, load_config, resolve_path
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics
from src.utils.run_environment import describe_environment
from src.spark_session import get_spark_session


def run_full_analytics_pipeline(
    spark: Optional[SparkSession] = None,
    sources: Optional[Dict[str, DataFrame]] = None,
    cfg: Optional[Dict[str, Any]] = None,
    mode_override: Optional[str] = None,
    write_tables: bool = True,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Run every step and return the main results. Progress lines like '[ 12.3 min] ...' are printed."""
    t_start = time.perf_counter()                             # start time of the whole run
    cfg = cfg or load_config()                                # settings.yaml
    mode_cfg = get_active_mode_config(cfg, mode_override)     # "full" (all customers) or "sample"
    spark = spark or get_spark_session(cfg=cfg)
    # Name of the mode: full or sample
    mode = mode_cfg["mode_name"]

    environment = describe_environment(spark, cfg)            # versions, cores, memory (for reproducibility)
    stage_minutes: Dict[str, float] = {}   # minute mark at which each stage finished (also printed to the log)

    def step(msg: str) -> None:
        """Print and remember how many minutes have passed when a stage finishes."""
        # Minutes since the start
        minutes = (time.perf_counter() - t_start) / 60
        # Save the time of this stage
        stage_minutes[msg] = round(minutes, 1)
        # Print the progress
        print(f"[{minutes:6.1f} min] {msg}", flush=True)

    # 1. Bronze (raw copy) + audit of the raw data
    bronze = ingest_raw_to_bronze(spark, sources=sources, cfg=cfg, mode_override=mode, write_tables=write_tables)
    # Check the raw data: rows, dates and missing values
    audit_report = run_dataset_audit(spark, bronze, cfg=cfg, mode_override=mode, save_outputs=save_outputs)

    # Print that this stage is done
    step("Bronze + audit done")

    # 2. Silver + Quarantine, quality checks, Delta Lake checks
    silver, quarantine, transform_stats = transform_bronze_to_silver(spark, bronze, cfg=cfg, write_tables=write_tables)
    silver["order_items"].cache()                             # used by almost every later step: keep in memory
    quality_report = generate_data_quality_report(silver, quarantine, transform_stats, save_outputs=save_outputs)
    # Test the Delta Lake features on a small copy
    delta_report = run_delta_reliability_checks(spark, silver["order_items"], save_outputs=save_outputs)

    # Print that this stage is done
    step("Silver + quality + Delta checks done")

    # 2b. Every product photo read by Spark: quality check and catalog (no photos in the tests)
    files = discover_dataset_files(cfg) if sources is None else {}
    # The folder with the photos
    images_dir = (files.get("images") or {}).get("path")
    # Spark opens and checks every photo
    images = run_image_catalog(spark, images_dir, silver["products"], cfg, save_outputs=save_outputs,
                               write_tables=write_tables)

    # Print that this stage is done
    step("Image catalog done")

    # 3. Gold retail and customer analytics + EDA (all data)
    gold_outputs = build_core_gold_tables(spark, silver, save_outputs=save_outputs)

    # Print that this stage is done
    step("Gold analytics done")

    # 4. Split: earlier orders of each customer = training, each customer's last order = test
    train_tx, test_tx, split_info = split_by_customer_history(silver["order_items"], mode_cfg.get("new_customer_pct", 10))
    # Keep the training data in memory, because it is used many times
    train_tx.cache()
    # Keep the test data in memory too
    test_tx.cache()

    # 5. RFM-style segments: features per customer -> log + scale -> K-Means (training orders only)
    rfm_df, _ = compute_customer_rfm(train_tx, save_outputs=save_outputs)
    # Put the three numbers of each customer on the same scale
    scaled_rfm, _ = fit_rfm_scaling_pipeline(rfm_df, use_log1p=bool(cfg.get("segmentation", {}).get("use_log1p", True)))
    # Run K-Means and choose the number of groups
    seg_results = run_kmeans_segmentation_experiments(spark, scaled_rfm, cfg=cfg, save_outputs=save_outputs)
    # Keep the group of every customer in memory
    customer_segments_df = seg_results["customer_segments_df"].cache()

    # Print that this stage is done
    step(f"RFM segments done (K={seg_results['selected_k']})")

    # 6. Taste segments (what customers buy), also on the training orders only
    taste = run_taste_segmentation(spark, train_tx, cfg, save_outputs=save_outputs)
    # Keep the taste group of every customer in memory
    customer_taste_df = taste["customer_taste_df"].cache()

    # Print that this stage is done
    step(f"Taste segments done (K={taste['selected_k']})")

    # 7. Spark SQL optimization experiment. Run before the long rule experiments,
    #    so its results are saved even if a rule level is cut short.
    spark_opt = run_spark_optimization_experiments(spark, bronze, silver, n_repeats=3, save_outputs=save_outputs)
    # Print that this stage is done
    step("Spark optimization experiment done")

    experiments: Dict[str, Any] = {}                          # results of each rule level
    skipped_levels = []                                       # levels skipped by the time guard

    def write_manifest() -> Dict[str, Any]:
        """Summary of the run. Written after every stage below, so a stopped run still leaves a valid manifest."""
        # Collect the main facts of the run
        m = {
            "dataset": cfg.get("project", {}).get("dataset_name"),
            "execution_mode": mode,
            "mode_description": mode_cfg.get("description", ""),
            "customer_sample_pct": mode_cfg.get("customer_sample_pct"),
            "chronological_split": split_info,
            "total_pipeline_runtime_sec": round(time.perf_counter() - t_start, 2),
            "stage_minutes": stage_minutes,
            "environment": environment,
            "bronze_rows": transform_stats["bronze_row_count"],
            "silver_rows": transform_stats["silver_clean_row_count"],
            "silver_order_lines": transform_stats["silver_order_line_count"],
            "quarantine_rows": transform_stats["quarantine_rejected_row_count"],
            "images_read": images["report"].get("images_read"),
            "image_gb": images["report"].get("total_image_gb"),
            "storage_format": "delta" if delta_report.get("delta_enabled") else "parquet",
            "selected_k": seg_results["selected_k"],
            "selected_k_taste": taste["selected_k"],
            "product_rules": experiments.get("product", {}).get("counts"),
            "category_rules": experiments.get("category", {}).get("counts"),
            "skipped_levels": skipped_levels,
        }
        # Save them in a JSON file
        if save_outputs:
            save_json_metrics(m, "pipeline_execution_manifest.json")
        return m

    # Save the summary now, in case the run stops later
    write_manifest()

    # 8. Rule experiment at product-type level and article level
    arm_cfg = cfg.get("association_rules", {})
    min_size = int(arm_cfg.get("min_basket_size", 2))         # a basket needs 2+ items to show a "bought together"
    # Time guard (Kaggle stops a notebook after 12 hours): skip a level that would not finish in time.
    max_min = float(cfg.get("execution", {}).get("max_runtime_min", 660))
    # Minutes used by the previous level
    last_level_min = 0.0
    # The product-type level is fast, so it runs first: its results are safe even if the article level is cut short.
    for level_key, level_name, suffix in (("category_level", "category", "_category"), ("product_level", "product", "")):
        # Minutes since the start
        elapsed_min = (time.perf_counter() - t_start) / 60
        # estimate: the next level takes about 1.5x the previous one, plus 20 minutes of safety
        if experiments and elapsed_min + 1.5 * last_level_min + 20 > max_min:
            # Not enough time: say so and skip this level
            step(f"Skipping the {level_name} level: not enough time left before the {max_min:.0f}-minute limit")
            skipped_levels.append(level_name)
            continue
        # Start the clock for this level
        t_level = time.perf_counter()
        # Settings of this level (support limits and so on)
        level_cfg = arm_cfg[level_key]
        item_col = level_cfg["item_column"]                   # "aisle" (product type) or "product_id" (article)
        # one basket per customer and day: training baskets and test baskets
        _, train_baskets, basket_report = build_baskets(train_tx, item_col, min_size, save_outputs, suffix)
        # Build the baskets that are used for the test
        _, test_baskets, _ = build_baskets(test_tx, item_col, min_size, save_outputs=False)
        # tune on validation orders, mine the final rules, test once on the test orders
        experiments[level_name] = run_rule_experiment(
            spark, train_baskets, test_baskets, customer_segments_df, customer_taste_df, taste,
            level_cfg, arm_cfg.get("tuning", {}), level_name=level_name, table_suffix=suffix, save_outputs=save_outputs,
        )
        # Keep the basket numbers with the results
        experiments[level_name]["basket_report"] = basket_report
        # Minutes used by this level
        last_level_min = (time.perf_counter() - t_level) / 60

        # Readable names for the articles that appear in article-level rules (used by the website)
        if level_name == "product" and save_outputs:
            # Start with no items
            rule_items = None
            for df in experiments["product"]["rules_dfs"].values():
                # every article id that appears on either side of a rule
                part = (df.select(F.explode(F.array_union("antecedent", "consequent")).alias("_item"))
                        .select(F.col("_item").cast("long").alias("product_id")))
                # Add these items to the list
                rule_items = part if rule_items is None else rule_items.unionByName(part)
            # Get the name, type and colour of every item in the rules
            lookup = silver["products"].join(F.broadcast(rule_items.distinct()), "product_id", "inner").select(
                "product_id", "product_name", "aisle", "department", "product_group", "colour", "article_code")
            # Save the names for the website
            export_gold_dataframe(lookup, "rule_item_lookup", save_parquet_gold=False, max_export_rows=100000)
        # Update the summary
        write_manifest()
        # Print that this level is done
        step(f"Rule experiment, {level_name} level, done in {last_level_min:.1f} min")

    # 9. Data of the website's "Try the model" page, and small photos of the articles the website shows
    if save_outputs:
        import pandas as pd
        # The folder with all the results
        results = resolve_path(cfg["paths"]["outputs_metrics_dir"]).parent
        # Save the basket lists for the website
        explorer = build_explorer_index(
            spark, train_tx, customer_taste_df, silver["products"], results / "explorer",
            n_segments=int(taste["selected_k"]),
            min_together=int(arm_cfg["product_level"]["min_cooccurrence_count"]))
        # Print that this step is done
        step(f"Try-the-model index done ({explorer['training_orders']:,} training baskets)")
        # photos: the best sellers of the training baskets, every rule item and the 500 best sellers overall
        codes = set(pd.read_parquet(results / "explorer" / "products.parquet")["article_code"]
                    .head(int(cfg["dataset"].get("thumbnails_for_top_products", 3000))))
        # File with the items that appear in the rules
        lookup_file = resolve_path(cfg["paths"]["outputs_tables_dir"]) / "rule_item_lookup.parquet"
        # Add their photos to the list
        if lookup_file.exists():
            codes |= set(pd.read_parquet(lookup_file)["article_code"])
        # Best-selling articles
        best = gold_outputs["retail"]["product_performance"].select("product_id")
        # Add their photos too
        codes |= set(silver["products"].join(F.broadcast(best), "product_id")
                     .select("article_code").toPandas()["article_code"])
        # Make the small photos
        made = make_thumbnails(images_dir, codes, results / "images")
        # Print how many photos were saved
        step(f"{made:,} product photos saved for the website")
        # Update the summary
        write_manifest()

    manifest = write_manifest()                               # final summary
    for df in (train_tx, test_tx, silver["order_items"], customer_segments_df, customer_taste_df):
        df.unpersist()                                        # free the memory

    # Give back all the results
    return {
        "manifest": manifest,
        "audit_report": audit_report,
        "quality_report": quality_report,
        "delta_report": delta_report,
        "gold_outputs": gold_outputs,
        "segmentation": seg_results,
        "sku_evaluation": experiments.get("product", {}).get("report"),
        "category_evaluation": experiments.get("category", {}).get("report"),
        "experiments": experiments,
        "spark_optimization": spark_opt,
    }
