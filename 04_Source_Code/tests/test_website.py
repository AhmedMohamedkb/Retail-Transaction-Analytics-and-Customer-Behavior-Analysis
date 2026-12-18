"""Website tests: data loading, filters, readable names, charts, findings, and every page renders without errors."""

import json

import pandas as pd
import pytest

from website.components.data_loader import (
    PAGES,
    REQUIRED_PAGES,
    check_outputs_status,
    filter_association_rules,
    filter_retail_items,
    items_to_text,
    load_output_metric,
    item_label,
    load_output_table,
)
from website.components.charts import (
    funnel,
    plot_kmeans_k_sweep,
    plot_methods,
    plot_rule_network_graph,
    plot_rules_scatter,
    plot_taste_mix,
    plot_tuning,
)
from website.components.findings import winner


def test_navigation_pages():
    """Every page in the menu has a file."""
    # The menu has exactly these pages, in this order
    assert REQUIRED_PAGES == [
        "Overview", "Try the model", "Data & Cleaning", "Retail Insights", "Customer Segments",
        "Bought Together", "Main Experiment", "Spark Performance",
    ]
    from src.utils.config import get_code_root
    # Each page file exists in the views folder
    views = get_code_root() / "website" / "views"
    assert all((views / f).exists() for f, *_ in PAGES)


def test_data_loading_from_a_temporary_folder(tmp_path):
    """Result files are found and loaded from any results folder."""
    # Make a small results folder with one table and one metric file
    tables_dir, metrics_dir = tmp_path / "tables", tmp_path / "metrics"
    tables_dir.mkdir()
    metrics_dir.mkdir()
    pd.DataFrame([{"product_id": 1001, "purchase_event_count": 25}]).to_parquet(tables_dir / "product_performance.parquet")
    (metrics_dir / "retail_kpi_summary.json").write_text(json.dumps({"total_recorded_events": 50000}), encoding="utf-8")

    # Both files are read back, and a missing table gives None
    assert len(load_output_table("product_performance", tables_dir=str(tables_dir))) == 1
    assert load_output_metric("retail_kpi_summary.json", metrics_dir=str(metrics_dir))["total_recorded_events"] == 50000
    assert load_output_table("does_not_exist", tables_dir=str(tables_dir)) is None
    # The folder is not 'ready' because most result files are missing
    status = check_outputs_status(tables_dir=str(tables_dir), metrics_dir=str(metrics_dir))
    assert "product_performance" in status["available_tables"]
    assert status["ready"] is False


def test_filters_readable_names_and_winner():
    """Filters, readable article names and the 'best method' label."""
    # Three articles in two sections
    prod = pd.DataFrame([
        {"product_id": 706016001, "product_name": "Jade HW Skinny Denim TRS, black", "aisle": "Trousers",
         "department": "Divided", "units": 30},
        {"product_id": 706016002, "product_name": "Jade HW Skinny Denim TRS, light blue", "aisle": "Trousers",
         "department": "Divided", "units": 15},
        {"product_id": 372860001, "product_name": "7p Basic Shaftless, black", "aisle": "Socks",
         "department": "Lingeries/Tights", "units": 40},
    ])
    # Section + product type + minimum pieces filter, and product-type filter alone
    out = filter_retail_items(prod, department="Divided", aisle="Trousers", min_items=20)
    assert out["product_id"].tolist() == [706016001]
    assert filter_retail_items(prod, aisle="Socks")["product_id"].tolist() == [372860001]
    assert len(filter_retail_items(prod, department="All sections", aisle="All types")) == 3
    # Two rules in two segments
    rules = pd.DataFrame([
        {"segment_name": "A", "rule_key": "1 -> 2", "antecedent_str": "1001", "consequent_str": "1002",
         "support": 0.05, "confidence": 0.4, "lift": 3.2, "rule_score": 0.12, "cooccurrence_count": 25},
        {"segment_name": "B", "rule_key": "3 -> 4", "antecedent_str": "2001", "consequent_str": "2002",
         "support": 0.01, "confidence": 0.15, "lift": 1.1, "rule_score": 0.02, "cooccurrence_count": 10},
    ])
    # Segment, confidence and lift filters keep only the first rule
    f = filter_association_rules(rules, segment_name="A", min_confidence=0.2, min_lift=2.0)
    assert f["rule_key"].tolist() == ["1 -> 2"]
    assert filter_association_rules(rules, item="2002")["rule_key"].tolist() == ["3 -> 4"]   # exact item, either side
    assert filter_association_rules(rules, item="200").empty                                 # no partial match

    # Article names, with 'article #id' when the name is unknown
    assert item_label("Strap top, black", 706016001) == "Strap top, black"
    assert item_label("Unknown", 7) == "article #7"
    names = {"706016001": "Strap top, black"}
    assert items_to_text("706016001, 13176", "product", names) == "Strap top, black + article #13176"
    assert items_to_text("Trousers, Sweater", "category", {}) == "Trousers + Sweater"

    # The best method, or 'About equal' when the gap is inside the margin of error
    four = lambda g, r, t, h: {"global": g, "rfm": r, "taste": t, "hybrid": h}
    assert winner(four(10, 5, 6, 7)) == "Global rules"
    assert winner(four(5, 5, 6, 9)) == "Hybrid rules"
    assert winner(four(3, 3, 3, 3)) == "About equal"
    assert winner(four(12.64, 12.67, 12.70, 13.35), tol=0.41) == "Hybrid rules"
    assert winner(four(81.13, 81.16, 81.10, 81.19), tol=0.48) == "About equal"
    assert winner(four(12.0, 9.0, 12.1, 12.2), tol=0.4) == "Global ≈ Taste ≈ Hybrid"

def test_chart_builders_return_figures():
    """Every chart function returns a figure, also for small inputs."""
    # Each chart builder returns the expected number of traces
    assert len(funnel(["View", "Cart", "Purchase"], [100, 20, 5], "t").data) == 1
    sweep = pd.DataFrame({"k": [2, 3, 4], "silhouette_score": [0.5, 0.6, 0.55], "davies_bouldin_index": [0.9, 0.7, 0.8]})
    assert len(plot_kmeans_k_sweep(sweep, selected_k=3).data) == 4
    rules = pd.DataFrame({"support": [0.05], "confidence": [0.4], "lift": [3.2], "rule_score": [0.1],
                          "rule_key": ["a -> b"], "antecedent_str": ["a"], "consequent_str": ["b"]})
    assert len(plot_rules_scatter(rules).data) == 1
    assert len(plot_rule_network_graph(rules).data) == 2
    assert len(plot_methods(["x"], {"global": [1.0], "rfm": [1.5], "taste": [2.0], "hybrid": [3.0]}, "t").data) == 4
    grid = pd.DataFrame({"method": ["global", "global", "taste"], "min_support": [0.002, 0.001, 0.002],
                         "hit_rate_at_5_pct": [5.0, 7.0, 4.0], "rules_count": [10, 30, 12],
                         "min_confidence": [0.05, 0.05, 0.05], "shrinkage_m": [0, 0, 10]})
    assert len(plot_tuning(grid, {"global": 0.001, "taste": 0.002}, "Article level").data) == 4
    profiles = pd.DataFrame({"short_name": ["Ladieswear shoppers"], "customer_count": [10],
                             "share_ladieswear": [0.8], "share_baby_sizes_50_98": [0.2]})
    assert len(plot_taste_mix(profiles, ["Ladieswear", "Baby Sizes 50-98"]).data) == 3   # 2 sections + "other"


@pytest.mark.parametrize("page_file", [p[0] for p in PAGES])
def test_every_page_renders_without_errors(page_file):
    """Runs each page headless on the real 03_Results folder (skipped if the pipeline has not been run)."""
    # Skip when 03_Results is empty
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from src.utils.config import get_code_root
    from streamlit.testing.v1 import AppTest
    # Start the site without a browser, open the page and check for errors
    at = AppTest.from_file(str(get_code_root() / "website" / "app.py"), default_timeout=60)
    at.run()
    at.switch_page(f"views/{page_file}").run()
    assert not at.exception, at.exception
