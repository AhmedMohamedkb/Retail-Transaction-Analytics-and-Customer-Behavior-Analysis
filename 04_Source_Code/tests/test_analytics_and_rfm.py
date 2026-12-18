"""Gold analytics totals, customer behaviour, the split, RFM values and segment naming."""

import pytest

from src.analytics.customer_behavior import build_customer_activity
from src.analytics.retail_analytics import run_retail_analytics
from src.evaluation.temporal_eval import split_by_customer_history
from src.segmentation.kmeans_clustering import assign_descriptive_cluster_labels
from src.segmentation.rfm import compute_customer_rfm, fit_rfm_scaling_pipeline
from tests.conftest import U1, U2, U3


def test_gold_retail_totals(spark, silver_data):
    """The headline numbers of the synthetic data are exactly right."""
    silver, _, _ = silver_data
    # Gold summary of the test data
    kpi = run_retail_analytics(spark, silver, save_outputs=False)["kpi_summary"]
    assert kpi["total_items"] == 17                                # pieces (the tee counts twice)
    assert kpi["total_order_lines"] == 16
    assert kpi["total_orders"] == 8
    assert kpi["active_customers"] == 3
    assert kpi["catalog_products"] == 4 and kpi["departments"] == 3
    assert kpi["reorder_rate_pct"] == pytest.approx(56.25)        # 9 of 16 lines were bought before
    assert kpi["multi_item_order_pct"] == pytest.approx(87.5)     # 7 of 8 baskets have 2+ articles
    assert kpi["online_basket_pct"] == pytest.approx(37.5)        # u2's 3 baskets
    assert kpi["total_revenue"] == pytest.approx(0.365)           # u1 0.205 + u2 0.15 + u3 0.01
    assert kpi["top_product"] in ("Strap top, black", "Denim skirt, blue")
    assert kpi["first_day"] == "2019-01-06" and kpi["last_day"] == "2019-03-05"

    # Customer summary
    behavior = build_customer_activity(spark, silver, save_outputs=False)["summary"]
    assert behavior["active_customers"] == 3
    assert behavior["median_orders_per_customer"] == 3
    assert behavior["one_time_customers"] == 1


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
    assert stats[("order", "units_in_order")]["max"] == 4                  # 2019-01-13: 3 articles, 4 pieces
    assert stats[("customer", "orders")]["count"] == 3
    assert stats[("customer", "customer_age")]["count"] == 2               # u3 has no age
    assert all(-1.0 <= c["pearson"] <= 1.0 for c in eda["strongest_correlations"])


def test_split_and_rfm_values(spark, silver_data):
    """Earlier baskets are training, the last basket is test; R, F, M are exact."""
    silver, _, _ = silver_data
    # Split without new customers: last baskets are the test
    train, test, info = split_by_customer_history(silver["order_items"], new_customer_pct=0)
    assert info["train_items"] == 12 and info["test_items"] == 4
    assert info["train_orders"] == 6 and info["test_orders"] == 2

    # R, F and M of each customer from the training baskets (last training day = 2019-03-05)
    rfm, stats = compute_customer_rfm(train, save_outputs=False)
    r = {row["customer_id"]: row.asDict() for row in rfm.collect()}
    assert set(r) == {U1, U2, U3}
    assert stats["reference_day"] == "2019-03-05"
    assert r[U1]["recency_days"] == 46.0          # last training basket 2019-01-18
    assert r[U2]["recency_days"] == 20.0          # 2019-02-13
    assert r[U3]["recency_days"] == 0.0
    assert r[U1]["frequency_sessions"] == 3.0 and r[U3]["frequency_sessions"] == 1.0
    assert r[U1]["monetary_value"] == pytest.approx(0.155)   # 0.05 + 0.08 + 0.025
    assert r[U2]["monetary_value"] == pytest.approx(0.10)

    # Scaling adds the feature vector for K-Means
    scaled, _ = fit_rfm_scaling_pipeline(rfm, use_log1p=True)
    assert "scaled_features" in scaled.columns and scaled.count() == 3

    # A held-out customer never appears in training
    train_all_new, _, info_new = split_by_customer_history(silver["order_items"], new_customer_pct=100)
    assert info_new["train_items"] == 0 and info_new["test_new_customers"] == 2


def test_segment_names_are_relative_to_other_segments():
    """Segment names come from comparing segments with each other."""
    # Three segments with clearly different R, F and M (R = days since the last purchase)
    profiles = [
        {"segment_id": 0, "customer_count": 500, "avg_recency": 300.0, "avg_frequency": 2.0, "avg_monetary": 0.1},
        {"segment_id": 1, "customer_count": 100, "avg_recency": 20.0, "avg_frequency": 40.0, "avg_monetary": 2.5},
        {"segment_id": 2, "customer_count": 400, "avg_recency": 30.0, "avg_frequency": 3.0, "avg_monetary": 0.2},
    ]
    # Each segment gets the name that fits it
    labels = assign_descriptive_cluster_labels(profiles)
    assert labels[1].endswith("Loyal Big Spenders")
    assert labels[0].endswith("Lapsed Customers")
    assert labels[2].endswith("New or Recent Shoppers")
