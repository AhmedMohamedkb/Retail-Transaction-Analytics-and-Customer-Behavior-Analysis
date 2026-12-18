"""Baskets, association metrics, taste segments, the rule experiment protocol and the recommender."""

import copy

import pandas as pd
import pytest

from src.association_rules.basket_builder import build_baskets
from src.association_rules.fpgrowth_miner import compute_exact_association_metrics, mine_fpgrowth_rules
from src.evaluation.rule_experiment import run_rule_experiment
from src.evaluation.temporal_eval import split_by_customer_history
from tests.conftest import SKIRT, TEE, TOP, U1, U2, U3

GROUPS = ["Ladieswear", "Menswear", "Sport"]


def _split(silver):
    """Split the synthetic data with no held-out customers."""
    return split_by_customer_history(silver["order_items"], new_customer_pct=0)


def test_baskets_are_days_with_unique_items(silver_data):
    """A basket is one customer's day, each article once, the hidden item remembered."""
    silver, _, _ = silver_data
    train, test, _ = _split(silver)
    all_b, eligible, rep = build_baskets(train, "product_id", 2, save_outputs=False)
    assert rep["total_baskets"] == 6                 # six training baskets
    assert rep["single_item_baskets"] == 1           # u3: socks only
    assert eligible.count() == 5
    b = eligible.filter((eligible["customer_id"] == U1) & (eligible["order_number"] == 2)).first()
    assert set(b["items"]) == {TOP, SKIRT, TEE} and b["last_item"] in {TOP, SKIRT, TEE}
    assert set(b["item_groups"]) == {f"{TOP}|Ladieswear", f"{SKIRT}|Ladieswear", f"{TEE}|Menswear"}

    _, type_b, _ = build_baskets(train, "aisle", 2, save_outputs=False)
    assert {tuple(sorted(r["items"])) for r in type_b.collect()} == {
        ("Skirt", "Vest top"), ("Skirt", "T-shirt", "Vest top"), ("Socks", "T-shirt")}

    _, test_b, _ = build_baskets(test, "product_id", 2, save_outputs=False)
    hidden = {r["customer_id"]: r["last_item"] for r in test_b.collect()}
    assert set(hidden) == {U1, U2} and set(hidden.values()) <= {TOP, SKIRT}


def test_association_metric_formulas():
    """Support, confidence, lift and leverage formulas."""
    m = compute_exact_association_metrics(support_ab=0.30, support_a=0.50, support_b=0.40)
    assert m["confidence"] == pytest.approx(0.60)
    assert m["lift"] == pytest.approx(1.50)
    assert m["leverage"] == pytest.approx(0.10)


def test_taste_segments_group_customers_by_what_they_buy(spark, silver_data):
    """Customers with similar section shares share a segment."""
    from src.segmentation.taste import run_taste_segmentation
    from src.utils.config import load_config

    silver, _, _ = silver_data
    train, _, _ = _split(silver)
    cfg = copy.deepcopy(load_config())
    cfg["segmentation"]["taste"]["k_candidates"] = [2]
    res = run_taste_segmentation(spark, train, cfg, save_outputs=False)
    seg = {r["customer_id"]: r for r in res["customer_taste_df"].collect()}
    assert seg[U1]["taste_id"] == seg[U2]["taste_id"] != seg[U3]["taste_id"]   # Ladieswear buyers vs a Sport buyer
    assert seg[U2]["share_ladieswear"] == 1.0
    assert seg[U1]["share_ladieswear"] == pytest.approx(4 / 7)                 # 4 of u1's 7 training lines
    assert "Sport shoppers" in seg[U3]["taste_name"]
    assert res["groups"][0] == "Ladieswear" and len(res["centroids"][0]) == len(res["groups"])


def test_rule_experiment_train_validate_test(spark, silver_data):
    """The whole rule experiment on known data gives the expected results."""
    silver, _, _ = silver_data
    train, test, _ = _split(silver)
    _, train_b, _ = build_baskets(train, "product_id", 2, save_outputs=False)
    _, test_b, _ = build_baskets(test, "product_id", 2, save_outputs=False)

    _, rules, summary = mine_fpgrowth_rules(spark, train_b, min_support=0.1, min_confidence=0.1, min_cooccurrence_count=1)
    assert summary["rules_count"] >= 2
    r = rules.filter(rules["rule_key"] == f"{SKIRT} -> {TOP}").first()
    assert r["cooccurrence_count"] == 4 and r["antecedent_count"] == 4 and r["confidence"] == 1.0

    # Customer u2 is left out of both segment tables, so in the test they act as a NEW customer
    rfm = spark.createDataFrame(pd.DataFrame([
        {"customer_id": U1, "segment_id": 0, "segment_name": "Segment 0: Regular Shoppers"},
        {"customer_id": U3, "segment_id": 1, "segment_name": "Segment 1: Occasional Shoppers"},
    ]))
    taste = spark.createDataFrame(pd.DataFrame([
        {"customer_id": U1, "taste_id": 0, "taste_name": "Taste 0: Ladieswear shoppers"},
        {"customer_id": U3, "taste_id": 1, "taste_name": "Taste 1: Sport shoppers"},
    ]))
    taste_info = {"centroids": [[0.8, 0.15, 0.05], [0, 0, 1]], "groups": GROUPS}
    res = run_rule_experiment(
        spark, train_b, test_b, rfm, taste, taste_info,
        level_cfg={"min_support_grid": [0.1, 0.3], "min_cooccurrence_count": 1, "min_segment_baskets": 1},
        tuning_cfg={"min_confidence_grid": [0.1], "shrinkage_grid": [0, 10],
                    "max_tuning_rules": 1},   # forces the safety cap: support 0.1 is dropped, 0.3 is kept
        level_name="product", save_outputs=False,
    )
    rep = res["report"]
    assert rep["tuning"]["support_grid_dropped"] == [0.1] and rep["tuning"]["support_grid_used"] == [0.3]
    pop = rep["test_population"]
    assert pop["test_multi_item_baskets"] == 2       # u1's last basket (returning) and u2's (new)
    assert pop["returning_customer_baskets"] == 1 and pop["new_customer_baskets"] == 1
    m = rep["methods"]
    # The hidden top or skirt must be guessed from the other one: top <-> skirt was learned in training
    assert m["global"]["returning_customers"]["hit_rate_at_1_pct"] == 100.0
    assert m["global"]["all_customers"]["hit_rate_at_1_pct"] == 100.0
    # RFM rules cannot serve the new customer (no history) ...
    assert m["rfm"]["all_customers"]["test_basket_coverage_pct"] == 50.0
    # ... but their Ladieswear basket places them in the Ladieswear taste segment
    assert m["taste"]["new_customers"]["test_basket_coverage_pct"] == 100.0
    assert m["hybrid"]["all_customers"]["test_basket_coverage_pct"] == 100.0
    # Popularity baseline: top and skirt are in the most training baskets; the visible one is skipped,
    # so the hidden one is the first suggestion for both test baskets
    pb = rep["popularity_baseline"]
    assert {pb["top_items"][0]["item"], pb["top_items"][1]["item"]} == {TOP, SKIRT}
    assert pb["all_customers"]["hit_rate_at_1_pct"] == 100.0 and pb["all_customers"]["test_basket_coverage_pct"] == 100.0
    # Precision / recall / F1: one hidden item per basket, so recall@5 = Hit@5 and precision@5 <= recall@5
    for meth in ("global", "rfm", "taste", "hybrid"):
        r = m[meth]["all_customers"]
        assert r["recall_at_5_pct"] == r["hit_rate_at_5_pct"]
        assert 0 <= r["precision_at_5_pct"] <= r["recall_at_5_pct"] and 0 <= r["f1_at_5_pct"] <= r["recall_at_5_pct"]
    # Time and memory of every method are recorded (Table III of the report)
    assert set(rep["cost"]) >= {"global", "rfm", "taste", "hybrid"}
    assert all(rep["cost"][meth]["scoring_sec"] >= 0 for meth in ("global", "rfm", "taste", "hybrid"))
    assert set(rep["chosen_settings"]) == {"global", "rfm", "taste", "hybrid"}
    assert {r["metric"] for r in rep["comparison_table"]} >= {"Hit@5, returning (%)", "Hit@5, new customers (%)"}


def test_popularity_baseline_skips_items_in_cart():
    """The popularity baseline never suggests an item already in the basket."""
    from src.evaluation.rule_recommender import evaluate_popularity
    baskets = [{"items_set": {"a", "x"}, "hidden": "x"},      # a is visible, so the suggestions are b, c, x
               {"items_set": {"b", "y"}, "hidden": "y"}]      # y is not popular -> miss
    res = evaluate_popularity(baskets, ["a", "b", "c", "x"])
    assert res["hit_rate_at_1_pct"] == 0.0 and res["hit_rate_at_3_pct"] == 50.0
    assert res["test_basket_coverage_pct"] == 100.0
    # Basket 1: 3 suggestions shown, 1 correct -> precision 1/3, recall 1, F1 0.5; basket 2: all 0
    assert res["recall_at_5_pct"] == 50.0
    assert res["precision_at_5_pct"] == round(100 * (1 / 3) / 2, 2)
    assert res["f1_at_5_pct"] == 25.0


def test_rule_recommender_shrinkage_filter_and_cold_start():
    """Shrinkage, threshold filters and placing new customers."""
    from src.evaluation.rule_recommender import (TasteAssigner, apply_shrinkage, build_indexes, evaluate_recommendations,
                                                 evaluate_rule_stability, filter_rules, index_rules)

    g = index_rules([
        {"segment_id": -1, "antecedent": ["a"], "consequent": ["b"], "confidence": 0.5, "lift": 2.0, "support": 0.1,
         "cooccurrence_count": 50, "basket_population": 500},
        {"segment_id": -1, "antecedent": ["a"], "consequent": ["c"], "confidence": 0.4, "lift": 2.0, "support": 0.1,
         "cooccurrence_count": 40, "basket_population": 500},
    ])
    s = index_rules([{"segment_id": 0, "antecedent": ["a"], "consequent": ["c"], "confidence": 0.9, "lift": 3.0,
                      "support": 0.1, "cooccurrence_count": 9, "antecedent_count": 10, "basket_population": 90}])
    g_idx, s_idx = build_indexes(g, s)
    baskets = [{"items_set": {"a", "c"}, "segment_id": 0, "hidden": "c"}]
    assert evaluate_recommendations(baskets, "global", g_idx, s_idx)["hit_rate_at_1_pct"] == 0.0
    assert evaluate_recommendations(baskets, "global", g_idx, s_idx)["hit_rate_at_3_pct"] == 100.0
    assert evaluate_recommendations(baskets, "segment", g_idx, s_idx)["hit_rate_at_1_pct"] == 100.0
    assert evaluate_recommendations(baskets, "hybrid", g_idx, s_idx)["hit_rate_at_1_pct"] == 100.0

    # filter = what a higher min_support would give: 40 / 500 = 0.08 < 0.09
    assert len(filter_rules(g, 0.0, 0.09)) == 1 and len(filter_rules(g, 0.0, 0.08)) == 2
    # shrinkage: (9 + 10 * 0.4) / (10 + 10) = 0.65; m = 0 keeps 0.9
    assert apply_shrinkage(s, {"a -> c": 0.4}, 10)[0]["rank_confidence"] == pytest.approx(0.65)
    assert apply_shrinkage(s, {"a -> c": 0.4}, 0)[0]["rank_confidence"] == pytest.approx(0.9)

    # cold start: a new customer's visible Sport item goes to the Sport segment, Ladieswear to segment 0
    a = TasteAssigner([[0.8, 0.15, 0.05], [0, 0, 1]], GROUPS)
    assert a.assign({"x"}, {"x": {"Sport"}}) == 1
    assert a.assign({"y"}, {"y": {"Ladieswear"}}) == 0
    new = [{"items_set": {"a", "c"}, "segment_id": None, "hidden": "c",
            "item_groups": {"a": {"Ladieswear"}, "c": {"Ladieswear"}}}]
    assert evaluate_recommendations(new, "segment", None, s_idx)["test_basket_coverage_pct"] == 0.0
    assert evaluate_recommendations(new, "segment", None, s_idx, assigner=a)["hit_rate_at_1_pct"] == 100.0

    st = evaluate_rule_stability(g[:1], [{"a", "b"}, {"a"}, {"c"}, {"d"}])
    assert st["retained_rules_count"] == 1 and st["mean_test_lift"] == 2.0
