"""Tests for the "Try the model" logic on a tiny hand-made set of baskets with known answers."""

import numpy as np
import pandas as pd

from website.components.explorer import CoOccurrence, cart_taste_segment, hybrid, prepare_rules, suggest

# Article ids (large, like H&M's) and their small indexes 0, 1, 2
TOP, SKIRT, SOCKS = 706016001, 610776002, 372860001


def _tiny() -> CoOccurrence:
    """Four tiny baskets with known answers, in the same format as 03_Results/explorer."""
    # baskets: 0 {top, skirt}  1 {top, skirt, socks}  2 {top}  3 {socks}; baskets 0,1 in segment 0, 2,3 in segment 1
    basket_items = [[0, 1], [0, 1, 2], [0], [2]]          # article indexes: top 0, skirt 1, socks 2
    # basket -> articles as one flat array plus start positions
    op = np.array([p for o in basket_items for p in o], dtype=np.int32)
    op_off = np.cumsum([0] + [len(o) for o in basket_items])
    # article -> baskets in the same format
    po = {0: [0, 1, 2], 1: [0, 1], 2: [1, 3]}
    po_orders = np.array([o for p in (0, 1, 2) for o in po[p]], dtype=np.int32)
    po_off = np.cumsum([0] + [len(po[p]) for p in (0, 1, 2)])
    # Article table with the id -> index map
    products = pd.DataFrame({"product_id": [TOP, SKIRT, SOCKS], "pidx": [0, 1, 2],
                             "product_name": ["Strap top, black", "Denim skirt, blue", "Sport socks, grey"],
                             "aisle": ["Vest top", "Skirt", "Socks"], "department": ["Ladieswear", "Ladieswear", "Sport"],
                             "article_code": ["0706016001", "0610776002", "0372860001"], "training_orders": [3, 2, 2]})
    # Baskets 0 and 1 are in segment 0, baskets 2 and 3 in segment 1
    return CoOccurrence(products, po_orders, po_off, op, op_off, np.array([0, 0, 1, 1], dtype=np.int8),
                        {"segment_orders": {"0": 2, "1": 2}})


def test_pair_probabilities_and_lift():
    """P(B | A), P(B) and lift are exact, overall and inside a segment."""
    # The top is in 3 of 4 baskets, the skirt in 2, both together in 2
    p = _tiny().pair(TOP, SKIRT)
    assert (p["n_a"], p["n_b"], p["n_ab"], p["orders"]) == (3, 2, 2, 4)
    assert abs(p["p_b_given_a"] - 2 / 3) < 1e-9 and abs(p["p_b"] - 0.5) < 1e-9
    assert abs(p["lift"] - (2 / 3) / 0.5) < 1e-9
    seg1 = _tiny().pair(TOP, SKIRT, seg=1)     # in segment 1 the top is never with the skirt
    assert seg1["n_ab"] == 0 and seg1["n_a"] == 1 and seg1["orders"] == 2
    assert _tiny().pair(123, SKIRT)["n_a"] == 0   # an article never bought in training


def test_companions_counts_and_floor():
    """Companion counts are exact, ids are mapped back, and the minimum-baskets floor is applied."""
    # The top is with the skirt twice and with the socks once
    c = _tiny().companions(TOP, min_together=1)
    got = dict(zip(c["product_id"], c["n_ab"]))
    assert got == {SKIRT: 2, SOCKS: 1}
    assert _tiny().companions(TOP, min_together=2)["product_id"].tolist() == [SKIRT]
    assert _tiny().companions(TOP, seg=0, min_together=1)["product_id"].tolist()[0] == SKIRT


def test_suggest_uses_strongest_fitting_rule_and_hybrid_fills_gaps():
    """Basket suggestions follow the experiment's rules."""
    # Two global rules
    g = prepare_rules(pd.DataFrame([
        {"segment_id": -1, "antecedent": "1", "consequent": "2", "rule_key": "1 -> 2", "confidence": 0.6,
         "lift": 1.2, "support": 0.5, "cooccurrence_count": 2, "antecedent_count": 3, "consequent_support": 0.5},
        {"segment_id": -1, "antecedent": "1, 3", "consequent": "4", "rule_key": "1, 3 -> 4", "confidence": 0.9,
         "lift": 3.0, "support": 0.1, "cooccurrence_count": 1, "antecedent_count": 1, "consequent_support": 0.3},
    ]))
    # One taste rule for segment 0
    t = prepare_rules(pd.DataFrame([
        {"segment_id": 0, "antecedent": "1", "consequent": "5", "rule_key": "1 -> 5", "confidence": 0.7,
         "lift": 2.0, "support": 0.2, "cooccurrence_count": 2, "antecedent_count": 3, "consequent_support": 0.2},
    ]))
    assert suggest(["1"], g)["cons_item"].tolist() == ["2"]              # rule {1,3} -> 4 needs item 3 too
    assert suggest(["1", "3"], g)["cons_item"].tolist() == ["4", "2"]    # stronger rule first
    assert suggest(["1", "2"], g).empty                                  # never suggest what is already in the basket
    # Hybrid: the taste rule first, then the global rule
    h = hybrid(["1"], t, g, segment_id=0)
    assert h["cons_item"].tolist() == ["5", "2"] and h["source"].tolist() == ["taste segment", "all customers"]


def test_cart_is_placed_in_nearest_taste_segment():
    """A basket goes to the taste segment with the closest centre."""
    # Two centres: Ladieswear and Sport
    products = _tiny().products
    groups = ["Ladieswear", "Sport"]
    centroids = [[0.9, 0.1], [0.1, 0.9]]
    assert cart_taste_segment([TOP, SKIRT], products, centroids, groups) == 0
    assert cart_taste_segment([SOCKS], products, centroids, groups) == 1
