"""Pure-Python rule scoring used by the evaluation (no Spark needed, so it is fast and easy to test).

Ways to recommend items from association rules:
    global   - every customer gets the rules mined on all training baskets (baseline)
    segment  - a customer gets the rules mined inside their own segment
               (returning customers: segment from training; new customers: only if an `assigner` can place them)
    hybrid   - segment rules first, then global rules fill the remaining slots

Shrinkage (for segment rules): a segment rule seen in few baskets is not trusted fully. Its confidence is pulled
towards the global confidence of the same rule:
    shrunk = (count(A and B in segment) + m * global_confidence) / (count(A in segment) + m)
m = 0 keeps the plain segment confidence. When the rule has no global version, its prior is P(B) in the segment
(the confidence the rule would have if A and B were unrelated).

Evaluation (next item): hide one item, recommend from the visible items, and check whether the hidden item is in
the top-K. Coverage = share of baskets where at least one rule fires.
"""

import heapq
import math
from functools import reduce
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set
import numpy as np
import pandas as pd

K_VALUES = (1, 3, 5)   # Hit@1, Hit@3, Hit@5 are measured


def _as_list(value: Any) -> List[str]:
    """Items as a list of text: accepts a list/array or a comma-separated text such as '24852, 13176'."""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set, np.ndarray)):
        return [str(x).strip() for x in value if str(x).strip()]
    return [x.strip() for x in str(value).split(",") if x.strip()]


def index_rules(rules: Any) -> List[Dict[str, Any]]:
    """Turn a rules table (pandas DataFrame or list of dicts) into compact rule dicts."""
    if rules is None:
        return []
    records = rules.to_dict("records") if isinstance(rules, pd.DataFrame) else list(rules)
    out = []
    for row in records:
        ant = set(_as_list(row.get("antecedent", row.get("antecedent_str"))))    # the "if" items
        cons = _as_list(row.get("consequent", row.get("consequent_str")))        # the "then" item
        if not ant or not cons:
            continue
        conf = float(row.get("confidence", 0.0) or 0.0)
        n_ab = int(row.get("cooccurrence_count", 0) or 0)
        n_a = row.get("antecedent_count")
        # orders with A: stored in the table, or recovered as count(A and B) / confidence
        n_a = int(n_a) if n_a is not None and not pd.isna(n_a) else (int(round(n_ab / conf)) if conf > 0 else 0)
        sid = row.get("segment_id")
        out.append({
            "segment_id": int(sid) if sid is not None and not pd.isna(sid) else -1,
            "segment_name": str(row.get("segment_name", "Global")),
            "rule_key": str(row.get("rule_key") or (", ".join(sorted(ant)) + " -> " + cons[0])),
            "antecedent_set": ant,
            "consequent_set": set(cons),
            "consequent_item": cons[0],
            "cooccurrence_count": n_ab,
            "antecedent_count": n_a,
            "basket_population": int(row.get("basket_population", 0) or 0),
            "support": float(row.get("support", 0.0) or 0.0),
            "consequent_support": float(row.get("consequent_support", 0.0) or 0.0),
            "confidence": conf,
            "lift": float(row.get("lift", 0.0) or 0.0),
            "leverage": float(row.get("leverage", 0.0) or 0.0),
            "rule_score": float(row.get("rule_score", 0.0) or 0.0),
        })
    return out


def filter_rules(rules: List[Dict[str, Any]], min_confidence: float,
                 min_support: Optional[float] = None) -> List[Dict[str, Any]]:
    """Rules that a higher min_confidence / min_support would have produced (exact, using the counts)."""
    out = []
    for r in rules:
        if r["confidence"] < min_confidence:
            continue
        if min_support is not None and r["basket_population"] > 0:
            # the support threshold expressed as a number of orders
            if r["cooccurrence_count"] < math.ceil(min_support * r["basket_population"] - 1e-9):
                continue
        out.append(r)
    return out


def apply_shrinkage(segment_rules: List[Dict[str, Any]], global_confidence: Dict[str, float],
                    m: float) -> List[Dict[str, Any]]:
    """Copy of the rules with rank_confidence = shrunk confidence (see module docstring)."""
    out = []
    for r in segment_rules:
        if m <= 0:                                            # m = 0: no shrinkage
            rc = r["confidence"]
        else:
            prior = global_confidence.get(r["rule_key"], r["consequent_support"])
            rc = (r["cooccurrence_count"] + m * prior) / (r["antecedent_count"] + m)
        out.append({**r, "rank_confidence": rc})
    return out


def rank_rules(rules: List[Dict[str, Any]], rank_by: str = "confidence") -> List[Dict[str, Any]]:
    """Order rules for recommendation: (shrunk) confidence first; 'rule_score' = balanced score first."""
    if rank_by == "rule_score":
        key = lambda r: (r["rule_score"], r["confidence"], r["lift"], r["support"])
    else:
        key = lambda r: (r.get("rank_confidence", r["confidence"]), r["lift"], r["support"], r["rule_score"])
    return sorted(rules, key=key, reverse=True)               # strongest rule first


class RuleIndex:
    """Ranked rules indexed by antecedent item, so a basket only checks rules that can fire.

    Every rule is stored under exactly one item of its antecedent (the smallest), in rank order. A basket merges
    the lists of its visible items lazily and stops as soon as k suggestions are found, so it never sorts the
    (possibly huge) lists of common items such as aisles.
    """

    def __init__(self, ranked_rules: List[Dict[str, Any]]):
        """Store the ranked rules under one item of their 'if' part, for fast lookup."""
        self.rules = ranked_rules
        self.by_item: Dict[str, List[int]] = {}               # item -> positions of the rules stored under it
        for pos, r in enumerate(ranked_rules):
            anchor = min(r["antecedent_set"])
            self.by_item.setdefault(anchor, []).append(pos)

    def recommend(self, visible: Set[str], k: int, exclude: Optional[Set[str]] = None) -> List[str]:
        """Up to k suggested items for a cart (`visible`), strongest rule first, never an item already in the cart."""
        lists = [self.by_item[item] for item in visible if item in self.by_item]
        if not lists:                                         # no rule starts from any item of the cart
            return []
        recs: List[str] = []
        seen = set(exclude or ())
        # heapq.merge walks the sorted lists together, so rules come out in rank order
        for pos in (lists[0] if len(lists) == 1 else heapq.merge(*lists)):
            r = self.rules[pos]
            if r["antecedent_set"] <= visible:                # every "if" item is in the cart: the rule fires
                c = r["consequent_item"]
                if c not in visible and c not in seen:        # do not suggest the same item twice
                    seen.add(c)
                    recs.append(c)
                    if len(recs) >= k:
                        break
        return recs


class TasteAssigner:
    """Places a basket in the nearest taste segment using only its visible items (for new customers).

    Features = share of the visible items in each department + share of organic items, the same features the
    taste K-Means used for training customers.
    item_info: item -> (set of departments, organic share between 0 and 1).
    """

    def __init__(self, centroids: Sequence[Sequence[float]], groups: Sequence[str]):
        """Store the K-Means centres and the department order of the features."""
        self.centroids = np.asarray(centroids, dtype=float)
        self.groups = list(groups)
        self.pos = {g: i for i, g in enumerate(self.groups)}   # department -> position in the feature vector

    def assign(self, visible: Set[str], item_info: Dict[str, Any]) -> Optional[int]:
        """Taste segment id of the cart, or None for an empty cart."""
        vec = np.zeros(len(self.groups) + 1, dtype=float)
        n = 0
        for it in visible:
            gs, organic = item_info.get(it) or ((), 0.0)
            n += 1
            for g in gs:                                      # an aisle can belong to several departments
                if g in self.pos:
                    vec[self.pos[g]] += 1.0 / len(gs)
            vec[-1] += organic
        if n == 0:
            return None
        vec /= n                                              # counts -> shares
        return int(np.argmin(((self.centroids - vec) ** 2).sum(axis=1)))   # closest centroid


def _empty_rec_result(n: int) -> Dict[str, Any]:
    """All measures at 0 (used when there are no baskets)."""
    out = {"eligible_test_baskets": n, "covered_test_baskets": 0, "test_basket_coverage_pct": 0.0}
    for k in K_VALUES:
        out[f"hit_rate_at_{k}_pct"] = 0.0
    for name in ("precision", "recall", "f1"):
        out[f"{name}_at_{max(K_VALUES)}_pct"] = 0.0
    return out


class _Tally:
    """Counts hits and precision / recall / F1 at K over baskets.

    One item is hidden per basket, so: recall@K = 1 if it is in the top K (= Hit@K);
    precision@K = hits / number of suggestions actually shown (at most K; 0 when nothing is suggested);
    F1@K = 2·P·R / (P + R) per basket. All are averaged over every eligible basket."""

    def __init__(self) -> None:
        """Start all counters at zero."""
        self.covered = 0                                      # baskets where at least one suggestion was made
        self.hits = {k: 0 for k in K_VALUES}
        self.prec = self.rec = self.f1 = 0.0

    def add(self, triggered: bool, hit: Dict[int, bool], shown: int) -> None:
        """Add the result of one basket."""
        kmax = max(K_VALUES)
        self.covered += int(triggered)
        for k in K_VALUES:
            self.hits[k] += int(hit[k])
        r = 1.0 if hit[kmax] else 0.0
        p = (1.0 / shown) if (hit[kmax] and shown) else 0.0
        self.prec += p
        self.rec += r
        self.f1 += (2 * p * r / (p + r)) if (p + r) else 0.0

    def result(self, n: int) -> Dict[str, Any]:
        """Percentages over the n eligible baskets."""
        kmax = max(K_VALUES)
        out = {"eligible_test_baskets": n, "covered_test_baskets": self.covered,
               "test_basket_coverage_pct": round(self.covered * 100.0 / n, 2)}
        for k in K_VALUES:
            out[f"hit_rate_at_{k}_pct"] = round(self.hits[k] * 100.0 / n, 2)
        out[f"precision_at_{kmax}_pct"] = round(self.prec * 100.0 / n, 2)
        out[f"recall_at_{kmax}_pct"] = round(self.rec * 100.0 / n, 2)
        out[f"f1_at_{kmax}_pct"] = round(self.f1 * 100.0 / n, 2)
        return out


def evaluate_recommendations(
    baskets: Sequence[Dict[str, Any]],
    method: str,
    global_index: Optional[RuleIndex],
    segment_indexes: Optional[Dict[int, RuleIndex]] = None,
    seg_key: str = "segment_id",
    assigner: Optional[TasteAssigner] = None,
) -> Dict[str, Any]:
    """Next-item evaluation of one method on a list of baskets.

    Each basket: {"items_set": set[str], seg_key: int or None, optional "hidden" (the item to guess; when absent,
    every item is hidden in turn = leave-one-out), and for the assigner "item_groups" (item -> (groups, organic))}.
    """
    n = len(baskets)
    if n == 0:
        return _empty_rec_result(0)
    segment_indexes = segment_indexes or {}
    kmax = max(K_VALUES)
    tally = _Tally()

    for b in baskets:
        items = b["items_set"]
        if len(items) < 2:                                    # nothing is left to recommend from
            continue
        sid = b.get(seg_key)                                  # the customer's segment (None = new customer)
        fixed_idx = segment_indexes.get(int(sid)) if sid is not None else None
        # a new customer is placed in a taste segment from the cart itself
        place_new = sid is None and assigner is not None and method != "global"

        triggered = False
        hit = {k: False for k in K_VALUES}
        shown = 0
        hides = [b["hidden"]] if b.get("hidden") in items else sorted(items)
        for hidden in hides:
            visible = items - {hidden}                        # what the customer has in the cart so far
            seg_idx = fixed_idx
            if place_new:
                new_sid = assigner.assign(visible, b.get("item_groups", {}))
                seg_idx = segment_indexes.get(new_sid) if new_sid is not None else None
            if method == "global":
                recs = global_index.recommend(visible, kmax) if global_index else []
            elif method == "segment":
                recs = seg_idx.recommend(visible, kmax) if seg_idx else []
            else:  # hybrid: segment rules first, global rules fill the rest
                recs = seg_idx.recommend(visible, kmax) if seg_idx else []
                if len(recs) < kmax and global_index:
                    recs += global_index.recommend(visible, kmax - len(recs), exclude=set(recs))
            if recs:
                triggered = True
                if not hit[kmax] or hidden in recs[:kmax]:
                    shown = len(recs[:kmax])                  # number of suggestions shown (for precision)
                for k in K_VALUES:
                    if hidden in recs[:k]:                    # the hidden item is among the first k suggestions
                        hit[k] = True
        tally.add(triggered, hit, shown)
    return tally.result(n)


def evaluate_popularity(baskets: Sequence[Dict[str, Any]], ranked_items: Sequence[str]) -> Dict[str, Any]:
    """Popularity baseline (no rules): every basket gets the most frequent training items that are not already in
    the visible cart. Same baskets, same hidden item and same Hit@K as evaluate_recommendations."""
    n = len(baskets)
    if n == 0:
        return _empty_rec_result(0)
    kmax = max(K_VALUES)
    ranked = [str(x) for x in ranked_items]                  # most popular first
    tally = _Tally()
    for b in baskets:
        items = b["items_set"]
        if len(items) < 2:
            continue
        hides = [b["hidden"]] if b.get("hidden") in items else sorted(items)
        hit = {k: False for k in K_VALUES}
        triggered, shown = False, 0
        for hidden in hides:
            visible = items - {hidden}
            recs = []
            for it in ranked:                                 # the top items that are not in the cart yet
                if it not in visible:
                    recs.append(it)
                    if len(recs) >= kmax:
                        break
            if recs:
                triggered = True
                if not hit[kmax] or hidden in recs:
                    shown = len(recs)
                for k in K_VALUES:
                    if hidden in recs[:k]:
                        hit[k] = True
        tally.add(triggered, hit, shown)
    return tally.result(n)


def evaluate_rule_stability(rules: List[Dict[str, Any]], basket_sets: Sequence[Set[str]]) -> Dict[str, Any]:
    """Recompute each rule's support / confidence / lift on later baskets.

    A rule is 'retained' when it still appears (count > 0) and its later lift is above 1.
    Each item gets the set of baskets that contain it. With few distinct items (aisles) these sets are
    huge, so they are stored as bitmasks (one bit per basket) and intersected with a fast AND + bit count.
    Counts of repeated itemsets (antecedents, consequents) are computed once.
    """
    n = len(basket_sets)
    base = {
        "evaluated_rules_count": len(rules),
        "retained_rules_count": 0,
        "rule_stability_pct": 0.0,
        "mean_test_support": 0.0,
        "mean_test_confidence": 0.0,
        "mean_test_lift": 0.0,
        "mean_test_leverage": 0.0,
        "mean_lift_drift": 0.0,
    }
    if not rules or n == 0:
        return base

    # item -> list of the baskets (positions) that contain it
    positions: Dict[str, List[int]] = {}
    for i, b in enumerate(basket_sets):
        for it in b:
            positions.setdefault(it, []).append(i)

    if len(positions) <= 5000:   # few, common items (aisles): bitmasks (memory = items x baskets / 8 bytes)
        masks = {}
        for it, idx in positions.items():
            bits = np.zeros(n, dtype=bool)
            bits[idx] = True
            masks[it] = int.from_bytes(np.packbits(bits, bitorder="little").tobytes(), "little")

        def raw_count(itemset: frozenset) -> int:
            """Baskets that contain every item of the itemset: AND of the bitmasks, then count the 1 bits."""
            ms = [masks.get(it) for it in itemset]
            return 0 if any(m is None for m in ms) else reduce(lambda a, b: a & b, ms).bit_count()
    else:                        # many, rarer items (products): small sets
        item_sets = {it: set(idx) for it, idx in positions.items()}

        def raw_count(itemset: frozenset) -> int:
            """Baskets that contain every item: intersect the sets, smallest first (stop early when empty)."""
            sets = [item_sets.get(it) for it in itemset]
            if any(s is None for s in sets):
                return 0
            sets.sort(key=len)
            acc = set(sets[0])
            for s in sets[1:]:
                acc &= s
                if not acc:
                    return 0
            return len(acc)

    cache: Dict[frozenset, int] = {}

    def count(itemset: Iterable[str]) -> int:
        """raw_count with a cache (the same antecedents and consequents appear in many rules)."""
        key = frozenset(itemset)
        if key not in cache:
            cache[key] = raw_count(key)
        return cache[key]

    retained, supports, confs, lifts, levs, drifts = 0, [], [], [], [], []
    for r in rules:
        ca = count(r["antecedent_set"])                       # test baskets with A
        cb = count(r["consequent_set"])                       # test baskets with B
        cab = count(r["antecedent_set"] | r["consequent_set"])   # test baskets with A and B
        sa, sb, sab = ca / n, cb / n, cab / n
        conf = sab / sa if sa > 0 else 0.0
        lift = conf / sb if sb > 0 else 0.0
        supports.append(sab)
        confs.append(conf)
        lifts.append(lift)
        levs.append(sab - sa * sb)
        if cab > 0 and lift > 1.0:                            # the rule still holds on later orders
            retained += 1
            drifts.append(abs(r["lift"] - lift))              # how much the lift changed

    base.update({
        "retained_rules_count": retained,
        "rule_stability_pct": round(retained * 100.0 / len(rules), 2),
        "mean_test_support": round(float(np.mean(supports)), 6),
        "mean_test_confidence": round(float(np.mean(confs)), 6),
        "mean_test_lift": round(float(np.mean(lifts)), 4),
        "mean_test_leverage": round(float(np.mean(levs)), 6),
        "mean_lift_drift": round(float(np.mean(drifts)) if drifts else 0.0, 4),
    })
    return base


def training_means(rules: List[Dict[str, Any]]) -> Dict[str, float]:
    """Average support, confidence, lift and leverage of a rule set (on the training orders)."""
    if not rules:
        return {"support": 0.0, "confidence": 0.0, "lift": 0.0, "leverage": 0.0}
    return {
        "support": round(float(np.mean([r["support"] for r in rules])), 8),
        "confidence": round(float(np.mean([r["confidence"] for r in rules])), 4),
        "lift": round(float(np.mean([r["lift"] for r in rules])), 4),
        "leverage": round(float(np.mean([r["leverage"] for r in rules])), 8),
    }


def segment_index(segment_rules: List[Dict[str, Any]], rank_by: str = "confidence") -> Dict[int, RuleIndex]:
    """One RuleIndex per segment: {segment_id: index}."""
    by_seg: Dict[int, List[Dict[str, Any]]] = {}
    for r in segment_rules:
        by_seg.setdefault(r["segment_id"], []).append(r)
    return {sid: RuleIndex(rank_rules(rs, rank_by)) for sid, rs in by_seg.items()}


def build_indexes(global_rules: List[Dict[str, Any]], segment_rules: List[Dict[str, Any]],
                  rank_by_global: str = "confidence", rank_by_segment: str = "confidence"):
    """Global index + per-segment indexes in one call."""
    return RuleIndex(rank_rules(global_rules, rank_by_global)), segment_index(segment_rules, rank_by_segment)
