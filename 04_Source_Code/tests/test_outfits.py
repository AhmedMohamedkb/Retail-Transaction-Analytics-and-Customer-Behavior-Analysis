"""Tests for "To wear with it": only pieces that make an outfit, from enough baskets, in the right order."""

import pandas as pd

from website.components.outfits import base_name, build_outfits, kind_of, worn_together


class _Baskets:
    """Stands in for the basket index: the companions of one pair of trousers."""

    def companions(self, a, seg, min_together, top):
        """Six candidate articles; the index already removes rare pairs."""
        rows = [(2, "Lucy shirt, white", "Shirt", 0.10, 9.0), (3, "Lucy shirt, black", "Shirt", 0.09, 9.0),
                (4, "Other jeans, blue", "Trousers", 0.30, 9.0), (5, "Mary blazer, black", "Blazer", 0.05, 9.0),
                (6, "Best seller tee, white", "T-shirt", 0.20, 1.2), (7, "Ann strap top, black", "Top", 0.40, 9.0)]
        return pd.DataFrame([{"product_id": i, "product_name": n, "aisle": t, "article_code": str(i), "n_ab": 50,
                              "p_b_given_a": c, "lift": lift} for i, n, t, c, lift in rows])


def test_kinds_that_are_worn_together():
    """Trousers go with a shirt or a blazer, not with other trousers or with a dress."""
    assert worn_together("Trousers", "Shirt") and worn_together("Leggings/Tights", "Sweater") and worn_together("Blazer", "Trousers") and worn_together("Dress", "Cardigan")
    assert not worn_together("Trousers", "Shorts") and not worn_together("Dress", "Shirt") and not worn_together("Bra", "Shirt")
    assert kind_of("Socks") is None and base_name("Lucy shirt (1), black") == "lucy shirt"


def test_outfit_rules():
    """No second colour of a piece, no same type, no plain best seller (low lift); the hidden piece comes last."""
    seeds = pd.DataFrame({"product_id": [1], "aisle": ["Trousers"]})
    ids = [2, 3, 4, 5, 6, 7]
    out = build_outfits(_Baskets(), seeds, pd.Series(True, index=ids), pd.Series([False] * 5 + [True], index=ids))
    assert out["product_id"].tolist() == [2, 5, 7]
    assert out["place"].tolist() == [0, 1, 2] and set(out["for_id"]) == {1}
