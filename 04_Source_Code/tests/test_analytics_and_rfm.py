"""Gold analytics totals, customer behaviour, the split, RFM values and segment naming."""

import pytest

from src.analytics.customer_behavior import build_customer_activity
from src.analytics.retail_analytics import run_retail_analytics
from src.evaluation.temporal_eval import split_by_customer_history
from src.segmentation.kmeans_clustering import assign_descriptive_cluster_labels
from src.segmentation.rfm import compute_customer_rfm, fit_rfm_scaling_pipeline


def test_gold_retail_totals(spark, silver_data):
    """The headline numbers of the synthetic data are exactly right."""
    silver, _, _ = silver_data
    # Gold summary of the test data
    kpi = run_retail_analytics(spark, silver, save_outputs=False)["kpi_summary"]
    assert kpi["total_items"] == 16
    assert kpi["total_orders"] == 8
    assert kpi["active_customers"] == 3
    assert kpi["catalog_products"] == 4 and kpi["departments"] == 3
    assert kpi["reorder_rate_pct"] == pytest.approx(50.0)          # 8 of 16 items were reorders
    assert kpi["multi_item_order_pct"] == pytest.approx(87.5)      # 7 of 8 orders have 2+ products
    assert kpi["top_product"] in ("Banana", "Organic Strawberries")

    # Customer summary
    behavior = build_customer_activity(spark, silver, save_outputs=False)["summary"]
    assert behavior["active_customers"] == 3
    assert behavior["median_orders_per_customer"] == 3


def test_eda_statistics_and_correlations(spark, silver_data):
    """EDA gives statistics for every feature and valid correlations."""
    from src.analytics.eda import CUSTOMER_FEATURES, ORDER_FEATURES, run_eda
    silver, _, _ = silver_data
    # EDA on the test data
    cust = build_customer_activity(spark, silver, save_outputs=False)["customer_activity_df"]
    eda = run_eda(spark, silver, cust, save_outputs=False)
    # Statistics keyed by (level, feature)
    stats = {(s["level"], s["feature"]): s for s in eda["descriptive_statistics"]}
    assert len(stats) == len(ORDER_FEATURES) + len(CUSTOMER_FEATURES)
    size = stats[("order", "items_in_order")]
    assert size["count"] == 8 and size["mean"] == pytest.approx(2.0) and size["min"] == 1 and size["max"] == 3
    assert stats[("customer", "orders")]["count"] == 3
    assert all(-1.0 <= c["pearson"] <= 1.0 for c in eda["strongest_correlations"])


def test_split_and_rfm_values(spark, silver_data):
    """Earlier orders are training, the last order is test; R, F, M are exact."""
    silver, _, _ = silver_data
    # Split without new customers: last orders are the test
    train, test, info = split_by_customer_history(silver["order_items"], new_customer_pct=0)
    assert info["train_items"] == 12 and info["test_items"] == 4
    assert info["train_orders"] == 6 and info["test_orders"] == 2

    # R, F and M of each customer from the training orders
    rfm, _ = compute_customer_rfm(train, save_outputs=False)
    r = {row["customer_id"]: row.asDict() for row in rfm.collect()}
    assert set(r) == {"1", "2", "3"}
    assert r["1"]["recency_days"] == 6.0          # gaps 7 and 5 days (first order has no gap)
    assert r["1"]["frequency_sessions"] == 3.0
    assert r["1"]["monetary_value"] == 7.0        # 2 + 3 + 2 items
    assert r["3"]["recency_days"] == 30.0         # a single order: no gap yet -> longest gap (30)

    # Scaling adds the feature vector for K-Means
    scaled, _ = fit_rfm_scaling_pipeline(rfm, use_log1p=True)
    assert "scaled_features" in scaled.columns and scaled.count() == 3

    # A held-out customer never appears in training
    train_all_new, _, info_new = split_by_customer_history(silver["order_items"], new_customer_pct=100)
    assert info_new["train_items"] == 0 and info_new["test_new_customers"] == 2


def test_segment_names_are_relative_to_other_segments():
    """Segment names come from comparing segments with each other."""
    # Three segments with clearly different R, F and M
    profiles = [
        {"segment_id": 0, "customer_count": 500, "avg_recency": 25.0, "avg_frequency": 4.0, "avg_monetary": 30.0},
        {"segment_id": 1, "customer_count": 100, "avg_recency": 6.0, "avg_frequency": 40.0, "avg_monetary": 400.0},
        {"segment_id": 2, "customer_count": 400, "avg_recency": 9.0, "avg_frequency": 6.0, "avg_monetary": 50.0},
    ]
    # Each segment gets the name that fits it
    labels = assign_descriptive_cluster_labels(profiles)
    assert labels[1].endswith("Loyal Big Buyers")
    assert labels[0].endswith("Occasional Shoppers")
    assert labels[2].endswith("Quick Returners")
