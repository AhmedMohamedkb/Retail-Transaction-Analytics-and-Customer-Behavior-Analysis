"""Tests for the "Try the model" logic on a tiny hand-made set of orders with known answers."""

import numpy as np
import pandas as pd

from website.components.explorer import CoOccurrence, cart_taste_segment, hybrid, prepare_rules, suggest


def _tiny() -> CoOccurrence:
    """Four tiny orders with known answers, in the same format as 03_Results/explorer."""
    # orders: 0 {1,2}  1 {1,2,3}  2 {1}  3 {3}   (products 1, 2, 3); orders 0,1 in segment 0, orders 2,3 in segment 1
    order_products = [[1, 2], [1, 2, 3], [1], [3]]
    # order -> products as one flat array plus start positions
    op = np.array([p for o in order_products for p in o], dtype=np.int32)
    op_off = np.cumsum([0] + [len(o) for o in order_products])
    # product -> orders in the same format
    po = {1: [0, 1, 2], 2: [0, 1], 3: [1, 3]}
    po_orders = np.array([o for p in (0, 1, 2, 3) for o in po.get(p, [])], dtype=np.int32)
    po_off = np.cumsum([0] + [len(po.get(p, [])) for p in (0, 1, 2, 3)])
    # Product table
    products = pd.DataFrame({"product_id": [1, 2, 3], "product_name": ["Milk", "Bread", "Chips"],
                             "aisle": ["milk", "bread", "chips"], "department": ["dairy eggs", "bakery", "snacks"],
                             "is_organic": [True, False, False], "training_orders": [3, 2, 2]})
    # Orders 0 and 1 are in segment 0, orders 2 and 3 in segment 1
    return CoOccurrence(products, po_orders, po_off, op, op_off, np.array([0, 0, 1, 1], dtype=np.int8),
                        {"segment_orders": {"0": 2, "1": 2}})


def test_pair_probabilities_and_lift():
    """P(B | A), P(B) and lift are exact, overall and inside a segment."""
    # Milk is in 3 of 4 orders, Bread in 2, both together in 2
    p = _tiny().pair(1, 2)
    assert (p["n_a"], p["n_b"], p["n_ab"], p["orders"]) == (3, 2, 2, 4)
    assert abs(p["p_b_given_a"] - 2 / 3) < 1e-9 and abs(p["p_b"] - 0.5) < 1e-9
    assert abs(p["lift"] - (2 / 3) / 0.5) < 1e-9
    seg1 = _tiny().pair(1, 2, seg=1)          # in segment 1 Milk is never with Bread
    assert seg1["n_ab"] == 0 and seg1["n_a"] == 1 and seg1["orders"] == 2


def test_companions_counts_and_floor():
    """Companion counts are exact and the minimum-orders floor is applied."""
    # Milk is with Bread twice and with Chips once
    c = _tiny().companions(1, min_together=1)
    got = dict(zip(c["product_id"], c["n_ab"]))
    assert got == {2: 2, 3: 1}
    assert _tiny().companions(1, min_together=2)["product_id"].tolist() == [2]


def test_suggest_uses_strongest_fitting_rule_and_hybrid_fills_gaps():
    """Cart suggestions follow the experiment's rules."""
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
    assert suggest(["1"], g)["cons_item"].tolist() == ["2"]              # rule {1,3} -> 4 needs product 3 too
    assert suggest(["1", "3"], g)["cons_item"].tolist() == ["4", "2"]    # stronger rule first
    assert suggest(["1", "2"], g).empty                                  # never suggest what is already in the cart
    # Hybrid: the taste rule first, then the global rule
    h = hybrid(["1"], t, g, segment_id=0)
    assert h["cons_item"].tolist() == ["5", "2"] and h["source"].tolist() == ["taste segment", "all customers"]


def test_cart_is_placed_in_nearest_taste_segment():
    """A cart goes to the taste segment with the closest centre."""
    # Two centres: dairy + organic, and snacks
    products = _tiny().products
    groups = ["dairy eggs", "bakery", "snacks"]
    centroids = [[1, 0, 0, 1], [0, 0, 1, 0]]       # dairy + organic  vs  snacks
    assert cart_taste_segment([1], products, centroids, groups) == 0
    assert cart_taste_segment([3], products, centroids, groups) == 1
