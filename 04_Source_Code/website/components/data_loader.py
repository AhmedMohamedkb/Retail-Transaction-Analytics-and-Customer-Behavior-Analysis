"""Everything the website reads comes from <project>/03_Results (written by the Spark pipeline).

The website never runs Spark: it only loads small CSV/Parquet/JSON result files, so it is fast.
Set the environment variable RESULTS_DIR to read another results folder.
"""

from pathlib import Path
from typing import Any, Dict, Optional
import json
import os

import pandas as pd
import streamlit as st

from src.utils.config import resolve_path


# (file in views/, title, icon, group in the side menu) in navigation order
PAGES = [
    ("overview.py", "Home", ":material/home:", "Start here"),
    ("try_model.py", "Try the model", ":material/checkroom:", "Start here"),
    ("data.py", "The data", ":material/database:", "The data"),
    ("retail.py", "What sells", ":material/storefront:", "The data"),
    ("segments.py", "Customer groups", ":material/groups:", "The models"),
    ("rules.py", "Bought together", ":material/shopping_basket:", "The models"),
    ("experiment.py", "Results", ":material/verified:", "The results"),
    ("performance.py", "Spark speed", ":material/speed:", "The results"),
    ("about.py", "About the project", ":material/info:", "The results"),
]
# Page titles only
REQUIRED_PAGES = [p[1] for p in PAGES]

# Result files the site needs; the site counts as 'ready' only when all of them exist
EXPECTED_TABLES = [
    "sales_by_month", "orders_by_dow_month", "department_performance", "aisle_performance", "product_performance",
    "basket_size_distribution", "channel_comparison", "days_between_orders", "customer_activity_distribution",
    "cluster_profiles", "clustering_metrics", "taste_cluster_profiles", "global_association_rules",
    "rfm_association_rules", "taste_association_rules", "rule_evaluation_metrics", "rule_tuning_results",
    "spark_performance_metrics",
]
EXPECTED_METRICS = [
    "pipeline_execution_manifest.json", "dataset_audit_report.json", "data_quality_report.json",
    "retail_kpi_summary.json", "customer_behavior_summary.json", "segmentation_evaluation_report.json",
    "taste_segmentation_report.json",
    "rule_evaluation_report.json", "spark_optimization_report.json",
]


def _results_root() -> str:
    """Results folder: RESULTS_DIR if set, otherwise 03_Results."""
    return os.environ.get("RESULTS_DIR") or "03_Results"


def get_tables_dir(custom_dir: Optional[str] = None) -> Path:
    """Folder with the result tables."""
    return resolve_path(custom_dir or f"{_results_root()}/tables")


def get_metrics_dir(custom_dir: Optional[str] = None) -> Path:
    """Folder with the JSON metric files."""
    return resolve_path(custom_dir or f"{_results_root()}/metrics")


def check_outputs_status(tables_dir: Optional[str] = None, metrics_dir: Optional[str] = None) -> Dict[str, Any]:
    """Which result files exist? `ready` is True only when every expected file is there."""
    # Folders to look in
    tdir, mdir = get_tables_dir(tables_dir), get_metrics_dir(metrics_dir)
    # Tables and metric files that are there
    tables = [t for t in EXPECTED_TABLES if (tdir / f"{t}.parquet").exists() or (tdir / f"{t}.csv").exists()]
    metrics = [m for m in EXPECTED_METRICS if (mdir / m).exists()]
    return {
        "ready": len(tables) == len(EXPECTED_TABLES) and len(metrics) == len(EXPECTED_METRICS),
        "available_tables": tables,
        "missing_tables": [t for t in EXPECTED_TABLES if t not in tables],
        "available_metrics": metrics,
        "missing_metrics": [m for m in EXPECTED_METRICS if m not in metrics],
    }


def load_output_table(table_name: str, tables_dir: Optional[str] = None) -> Optional[pd.DataFrame]:
    """Load 03_Results/tables/<name>.parquet (or .csv). Returns None if it does not exist."""
    # Prefer Parquet, fall back to CSV
    tdir = get_tables_dir(tables_dir)
    pq, csv = tdir / f"{table_name}.parquet", tdir / f"{table_name}.csv"
    if pq.exists():
        return pd.read_parquet(pq)
    if csv.exists():
        return pd.read_csv(csv)
    return None


def load_output_metric(filename: str, metrics_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Load 03_Results/metrics/<filename>. Returns None if it does not exist."""
    # Path of the JSON file
    target = get_metrics_dir(metrics_dir) / filename
    if not target.exists():
        return None
    # Read and parse the JSON
    with open(target, "r", encoding="utf-8") as f:
        return json.load(f)


# Cached versions for the pages (files are read once per session, not on every click)
@st.cache_data(show_spinner=False)
def table(name: str) -> Optional[pd.DataFrame]:
    """Load a result table once per session (cached)."""
    return load_output_table(name)


@st.cache_data(show_spinner=False)
def metric(name: str) -> Dict[str, Any]:
    """Load a JSON metric file once per session (cached); {} when it is missing."""
    return load_output_metric(name) or {}


# ---------------------------------------------------------------------------
# Readable names for rule items
# ---------------------------------------------------------------------------
def item_label(product_name: Any, product_id: Any) -> str:
    """Readable article name, or 'article #id' when the name is missing."""
    # Clean the name; use 'article #id' when it is empty or 'Unknown'
    name = str(product_name).strip() if product_name is not None else ""
    return name if name and not name.startswith("Unknown") else f"article #{product_id}"


@st.cache_data(show_spinner=False)
def item_name_map() -> Dict[str, str]:
    """article id -> article name, using 03_Results/tables/rule_item_lookup."""
    # Small table written by the pipeline: product_id, product_name
    lookup = load_output_table("rule_item_lookup")
    if lookup is None or lookup.empty:
        return {}
    return {str(int(r.product_id)): item_label(r.product_name, r.product_id) for r in lookup.itertuples(index=False)}


def items_to_text(items: Any, level: str, names: Dict[str, str]) -> str:
    """Turn '706016001, 610776002' (or a list) into readable names. Product types are already names."""
    # Accept a list or a comma-separated text
    parts = items if isinstance(items, (list, tuple)) else str(items).split(",")
    out = []
    # Product-type names stay as they are; article ids become names
    for p in parts:
        p = str(p).strip()
        if not p:
            continue
        out.append(p if level == "category" else names.get(p, f"article #{p}"))
    return " + ".join(out)


# ---------------------------------------------------------------------------
# Filters (pure pandas, no Spark)
# ---------------------------------------------------------------------------
def filter_retail_items(
    df: Optional[pd.DataFrame],
    department: Optional[str] = None,
    aisle: Optional[str] = None,
    min_items: int = 0,
    top_n: int = 25,
) -> pd.DataFrame:
    """Top articles filtered by section, product type (chosen from a list) and a minimum number of pieces sold."""
    if df is None or df.empty:
        return pd.DataFrame()
    # Apply each filter only when it is set
    out = df.copy()
    if department and department not in ("All departments", "All sections") and "department" in out.columns:
        out = out[out["department"] == department]
    if aisle and aisle not in ("All aisles", "All types") and "aisle" in out.columns:
        out = out[out["aisle"] == aisle]
    count_col = "units" if "units" in out.columns else "items"
    if min_items > 0 and count_col in out.columns:
        out = out[out[count_col] >= int(min_items)]
    # Keep the first top_n rows
    return out.head(int(top_n)).reset_index(drop=True)

def filter_association_rules(
    df: Optional[pd.DataFrame],
    segment_name: Optional[str] = None,
    min_support: float = 0.0,
    min_confidence: float = 0.0,
    min_lift: float = 0.0,
    item: Optional[str] = None,
    sort_by: str = "rule_score",
    top_n: int = 100,
) -> pd.DataFrame:
    """Rules filtered by segment, thresholds and one item (chosen from a list), sorted and cut to top_n.

    item is a product id or an aisle name; a rule is kept when that exact item is on either side of it."""
    if df is None or df.empty:
        return pd.DataFrame()
    # Segment filter, then the three thresholds
    out = df.copy()
    if segment_name and segment_name != "All segments" and "segment_name" in out.columns:
        out = out[out["segment_name"] == segment_name]
    out = out[(out["support"] >= min_support) & (out["confidence"] >= min_confidence) & (out["lift"] >= min_lift)]
    # Keep rules that have the item on the 'if' side or the 'then' side
    if item:
        has = lambda s: str(item) in [p.strip() for p in str(s).split(",")]   # exact item, not part of a word
        out = out[out["antecedent_str"].map(has) | out["consequent_str"].map(has)]
    # Strongest rules first
    if sort_by in out.columns:
        out = out.sort_values(by=sort_by, ascending=False)
    return out.head(int(top_n)).reset_index(drop=True)
