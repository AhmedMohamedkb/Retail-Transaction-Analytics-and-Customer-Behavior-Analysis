"""Logic behind the "Try the model" page (plain numpy / pandas, no Spark, no Streamlit).

Two sources:
1. The co-occurrence lists in 03_Results/explorer (src/evaluation/explorer_index.py, built on Kaggle): every
   TRAINING basket and its articles. They give exact counts for ANY pair of articles: how many baskets contain A,
   B, and both. The lists use a small article index (pidx); products.parquet maps article ids to it.
2. The association rules the Kaggle run learned (03_Results/tables/*_association_rules): the trained model that is
   tested in the main experiment. They give the basket suggestions.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from src.evaluation.rule_recommender import _as_list


# ---------------------------------------------------------------------------------------------------------------------
# 1. Exact counts on the training orders
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class CoOccurrence:
    """The training baskets as lookup lists: article -> baskets and basket -> articles (by article index pidx)."""
    products: pd.DataFrame        # product_id, pidx, product_name, aisle, department, ..., training_orders
    po_orders: np.ndarray         # article index -> baskets (sliced with po_off)
    po_off: np.ndarray
    op_products: np.ndarray       # basket -> article indexes (sliced with op_off)
    op_off: np.ndarray
    order_seg: np.ndarray         # taste segment of each training basket (its customer's segment)
    info: Dict[str, Any]

    def __post_init__(self) -> None:
        """Article id -> index, and index -> article id."""
        p = self.products.sort_values("pidx")
        self._pos = dict(zip(p["product_id"].astype("int64"), p["pidx"].astype("int64")))
        self._ids = p["product_id"].to_numpy()

    @classmethod
    def load(cls, folder: Path) -> Optional["CoOccurrence"]:
        """Load the lists saved by the Kaggle run (None when they are missing)."""
        # All seven files must be there
        need = ["product_orders.npy", "product_offsets.npy", "order_products.npy", "order_offsets.npy",
                "order_taste_segment.npy", "products.parquet", "explorer_info.json"]
        if not all((folder / f).exists() for f in need):
            return None
        import json
        # Memory-map the big arrays (read from disk only when needed)
        ld = lambda f: np.load(folder / f, mmap_mode="r")
        return cls(pd.read_parquet(folder / "products.parquet"), ld("product_orders.npy"), ld("product_offsets.npy"),
                   ld("order_products.npy"), ld("order_offsets.npy"), np.load(folder / "order_taste_segment.npy"),
                   json.loads((folder / "explorer_info.json").read_text(encoding="utf-8")))

    # -- basic counts
    def total_orders(self, seg: Optional[int] = None) -> int:
        """Number of training baskets (inside one taste segment when seg is given)."""
        return int(len(self.order_seg)) if seg is None else int(self.info["segment_orders"].get(str(seg), 0))

    def _orders_at(self, i: int, seg: Optional[int] = None) -> np.ndarray:
        """The training baskets of the article at index i (inside one taste segment when seg is given)."""
        o = np.asarray(self.po_orders[self.po_off[i]:self.po_off[i + 1]])
        return o if seg is None else o[self.order_seg[o] == seg]

    def orders_of(self, pid: int, seg: Optional[int] = None) -> np.ndarray:
        """The training baskets that contain article pid (inside one taste segment when seg is given)."""
        i = self._pos.get(int(pid))
        if i is None:                                         # article never bought in training: no baskets
            return np.empty(0, dtype=np.int32)
        return self._orders_at(i, seg)

    def pair(self, a: int, b: int, seg: Optional[int] = None) -> Dict[str, float]:
        """Counts and probabilities for products a and b (inside one taste segment when seg is given)."""
        # Orders with A, orders with B, and orders with both
        oa, ob = self.orders_of(a, seg), self.orders_of(b, seg)
        n = self.total_orders(seg)
        n_ab = int(len(np.intersect1d(oa, ob, assume_unique=True)))
        n_a, n_b = int(len(oa)), int(len(ob))
        # P(B), P(B | A), P(A | B) and lift
        p_b = n_b / n if n else 0.0
        p_b_a = n_ab / n_a if n_a else 0.0
        return {"orders": n, "n_a": n_a, "n_b": n_b, "n_ab": n_ab, "p_b": p_b, "p_b_given_a": p_b_a,
                "p_a_given_b": n_ab / n_b if n_b else 0.0, "lift": p_b_a / p_b if p_b else 0.0}

    def companions(self, a: int, seg: Optional[int] = None, min_together: int = 150, top: int = 10,
                   sort_by: str = "p_b_given_a") -> pd.DataFrame:
        """Articles most often in the same basket as article a: P(B | A), how usual B is, lift."""
        # Baskets that contain article a
        oa = self.orders_of(a, seg)
        if len(oa) == 0:
            return pd.DataFrame()
        # All articles of those baskets in one array (no Python loop)
        starts, ends = np.asarray(self.op_off[oa]), np.asarray(self.op_off[oa + 1])
        lengths = ends - starts
        idx = np.repeat(starts - np.concatenate(([0], np.cumsum(lengths)[:-1])), lengths) + np.arange(lengths.sum())
        # How many of those baskets contain each article (not a itself)
        together = np.bincount(np.asarray(self.op_products[idx]), minlength=len(self.po_off) - 1)
        together[self._pos[int(a)]] = 0
        # Keep articles seen together at least min_together times
        cand = np.flatnonzero(together >= min_together)
        if len(cand) == 0:
            return pd.DataFrame()
        # How common each candidate is on its own
        n = self.total_orders(seg)
        if seg is None:
            base = np.diff(np.asarray(self.po_off))[cand]
        else:
            base = np.array([len(self._orders_at(int(i), seg)) for i in cand])
        # Probabilities, sorted, with readable article names
        df = pd.DataFrame({"product_id": self._ids[cand], "n_ab": together[cand], "n_b": base})
        df["p_b_given_a"] = df["n_ab"] / len(oa)
        df["p_b"] = df["n_b"] / n
        df["lift"] = df["p_b_given_a"] / df["p_b"]
        df = df.sort_values([sort_by, "n_ab"], ascending=False).head(top)
        cols = [c for c in ("product_id", "product_name", "aisle", "department", "article_code") if c in self.products]
        return df.merge(self.products[cols], on="product_id")


# ---------------------------------------------------------------------------------------------------------------------
# 2. Cart suggestions from the trained rules
# ---------------------------------------------------------------------------------------------------------------------
def prepare_rules(rules: Optional[pd.DataFrame], prior: Optional[Dict[str, float]] = None,
                  shrinkage_m: float = 0.0) -> pd.DataFrame:
    """Rules table -> sets for fast matching + the rank used by the experiment (shrunk confidence, lift, support)."""
    if rules is None or rules.empty:
        return pd.DataFrame()
    # Work on a copy of the rules
    r = rules.copy()
    # Saved tables store item lists as text ("20119, 21709"); in memory they can be lists
    r["ant_set"] = r["antecedent"].apply(lambda a: frozenset(_as_list(a)))
    r["cons_item"] = r["consequent"].apply(lambda c: _as_list(c)[0])
    # Shrink the confidence of small-segment rules towards the global rule (same as the experiment)
    if shrinkage_m > 0 and prior is not None:
        pr = r["rule_key"].map(prior).fillna(r["consequent_support"])
        r["rank_confidence"] = (r["cooccurrence_count"] + shrinkage_m * pr) / (r["antecedent_count"] + shrinkage_m)
    else:
        r["rank_confidence"] = r["confidence"]
    # Most reliable rules first
    return r.sort_values(["rank_confidence", "lift", "support"], ascending=False).reset_index(drop=True)


def suggest(cart: Sequence[str], rules: pd.DataFrame, k: int = 5, exclude: Sequence[str] = (),
            segment_id: Optional[int] = None) -> pd.DataFrame:
    """Top-k suggestions for a cart: the strongest rule whose 'if' part is all in the cart, one row per product.
    Same order as the recommender used in the experiment."""
    if rules is None or rules.empty or not cart:
        return pd.DataFrame()
    # Rules of the chosen segment whose 'if' part is in the cart and whose 'then' item is new
    cart_set = frozenset(str(c) for c in cart)
    r = rules if segment_id is None else rules[rules["segment_id"] == segment_id]
    fired = r[r["ant_set"].apply(lambda s: s <= cart_set) & ~r["cons_item"].isin(cart_set | set(exclude))]
    # One suggestion per product, best rule first
    return fired.drop_duplicates("cons_item").head(k)


def hybrid(cart: Sequence[str], taste_rules: pd.DataFrame, global_rules: pd.DataFrame, segment_id: Optional[int],
           k: int = 5) -> pd.DataFrame:
    """Taste-segment rules first; global rules fill the remaining places (the hybrid method)."""
    # Taste-segment suggestions first
    first = suggest(cart, taste_rules, k, segment_id=segment_id) if segment_id is not None else pd.DataFrame()
    if len(first):
        first = first.assign(source="taste segment")
    # Fill the rest with global rules, without repeating products
    rest = suggest(cart, global_rules, k - len(first), exclude=list(first.get("cons_item", [])))
    if len(rest):
        rest = rest.assign(source="all customers")
    return pd.concat([first, rest], ignore_index=True)


def cart_taste_segment(cart: Sequence[int], products: pd.DataFrame, centroids: List[List[float]],
                       groups: List[str]) -> Optional[int]:
    """Nearest taste segment for a basket: share of its articles in each section."""
    if not cart:
        return None
    # Basket profile: share per section
    info = products.set_index("product_id").reindex([int(c) for c in cart])
    vec = np.array([float((info["department"] == g).mean()) for g in groups])
    # Index of the closest centroid
    c = np.asarray(centroids, dtype=float)
    return int(((c - vec) ** 2).sum(axis=1).argmin())
