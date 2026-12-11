"""Main research experiment: global rules vs segment rules (RFM segments and taste segments) vs hybrid.

Methods
    global  - one rule set mined on all training baskets (baseline)
    rfm     - rules mined inside each RFM-style segment (how often / how much customers buy)
    taste   - rules mined inside each taste segment (what customers buy: departments, organic)  [proposed]
    hybrid  - taste-segment rules first, global rules fill the remaining slots               [proposed]
New customers have no RFM segment (no history), so the rfm method cannot serve them. They are placed in the
nearest taste segment from the items of their basket, so taste and hybrid can serve them.

Protocol (no information from the test orders is used before the final test)
1. Training baskets = every customer's earlier orders. Each customer's LAST training order is the VALIDATION set.
2. Tuning: FP-Growth is mined ONCE on the other training orders at the lowest min_support of the grid. Every
   min_support x min_confidence (x shrinkage for segment rules) setting is an exact subset of those rules and is
   scored on the validation orders. Each method keeps its own best setting (highest validation Hit@5).
3. Final rules are mined on ALL training orders; each method uses its chosen setting.
4. One final test on every test order (each customer's last order): the item added to the cart last is hidden and
   the rules must guess it from the rest of the cart (Hit@1/3/5, coverage, rule stability).
"""

from typing import Any, Dict, List, Optional, Tuple
import time
import tracemalloc

import pandas as pd
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from src.association_rules.fpgrowth_miner import filter_rules_df, mine_fpgrowth_rules, mine_segment_rules
from src.evaluation.rule_recommender import (
    RuleIndex,
    TasteAssigner,
    apply_shrinkage,
    evaluate_popularity,
    evaluate_recommendations,
    evaluate_rule_stability,
    filter_rules,
    index_rules,
    rank_rules,
    segment_index,
    training_means,
)
from src.utils.io_helpers import export_gold_dataframe, save_json_metrics

METHODS = ("global", "rfm", "taste", "hybrid")     # the four compared methods
FAMILIES = ("rfm", "taste")                         # the two kinds of customer segments
METHOD_LABELS = {                                   # readable names used in the results
    "global": "Global rules (baseline)",
    "rfm": "RFM-segment rules",
    "taste": "Taste-segment rules (proposed)",
    "hybrid": "Hybrid: taste segment + global (proposed)",
}
SEG_KEY = {"rfm": "rfm_id", "taste": "taste_id"}   # basket field that holds the segment of each family


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _with_segments(baskets_df: DataFrame, rfm_lookup: DataFrame, taste_lookup: DataFrame) -> DataFrame:
    """Add the customer's RFM segment (rfm_id) and taste segment (taste_id) to every basket.
    Left joins: a new customer has no segment, so the ids stay empty."""
    return (baskets_df
            .join(rfm_lookup.select("customer_id", F.col("segment_id").alias("rfm_id")), "customer_id", "left")
            .join(taste_lookup.select("customer_id", F.col("segment_id").alias("taste_id")), "customer_id", "left"))


def _collect_baskets(df: DataFrame, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Collect baskets to the driver. With a limit, take a fixed pseudo-random sample (ordered by a hash of
    basket_id), so the same baskets are used on every run and for every method."""
    if limit:
        df = df.orderBy(F.xxhash64("basket_id"), "basket_id").limit(int(limit))
    out = []
    for r in df.select("items", "item_groups", "last_item", "rfm_id", "taste_id").collect():
        groups: Dict[str, set] = {}                      # item -> its department(s)
        organic: Dict[str, list] = {}                    # item -> organic flags of its products
        for triple in r["item_groups"] or []:
            # each value looks like "item|department|organic" (see basket_builder)
            item, grp, org = (str(triple).rsplit("|", 2) + ["", "0"])[:3]
            groups.setdefault(item, set()).add(grp)
            organic.setdefault(item, []).append(1.0 if org == "1" else 0.0)
        out.append({
            "items_set": set(str(x) for x in r["items"]),                         # the whole cart
            "hidden": None if r["last_item"] is None else str(r["last_item"]),     # the item to guess
            "item_groups": {it: (groups[it], sum(organic[it]) / len(organic[it])) for it in groups},
            "rfm_id": None if r["rfm_id"] is None else int(r["rfm_id"]),
            "taste_id": None if r["taste_id"] is None else int(r["taste_id"]),
        })
    return out


def _combine(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Results of two disjoint basket groups -> results of both together (no re-scoring needed)."""
    n = a["eligible_test_baskets"] + b["eligible_test_baskets"]
    out = {"eligible_test_baskets": n, "covered_test_baskets": a["covered_test_baskets"] + b["covered_test_baskets"]}
    out["test_basket_coverage_pct"] = round(out["covered_test_baskets"] * 100.0 / max(n, 1), 2)
    # every other rate is an average over baskets, so the combined rate is the basket-weighted average
    for key in a:
        if key.endswith("_pct") and key != "test_basket_coverage_pct" and key in b:
            total = a[key] * a["eligible_test_baskets"] + b[key] * b["eligible_test_baskets"]
            out[key] = round(total / max(n, 1), 2)
    return out


def _collect_rules(df: DataFrame) -> List[Dict[str, Any]]:
    """Bring a Spark rules table to Python as compact rule dicts."""
    return index_rules([r.asDict() for r in df.collect()])


def _score(baskets, method: str, g_idx: Optional[RuleIndex], seg_idx: Dict[str, Dict[int, RuleIndex]],
           assigner: Optional[TasteAssigner]) -> Dict[str, Any]:
    """Hit@K, coverage, precision/recall/F1 of one method on a list of baskets.
    Only taste and hybrid get the assigner, because only taste segments can be guessed from a cart."""
    if method == "global":
        return evaluate_recommendations(baskets, "global", g_idx)
    if method == "rfm":
        return evaluate_recommendations(baskets, "segment", None, seg_idx.get("rfm"), seg_key="rfm_id")
    if method == "taste":
        return evaluate_recommendations(baskets, "segment", None, seg_idx.get("taste"), seg_key="taste_id",
                                        assigner=assigner)
    return evaluate_recommendations(baskets, "hybrid", g_idx, seg_idx.get("taste"), seg_key="taste_id",
                                    assigner=assigner)


def popularity_baseline(train_baskets_df: DataFrame, returning: List[Dict[str, Any]],
                        new_customers: List[Dict[str, Any]], top_n: int = 200) -> Dict[str, Any]:
    """Simplest possible recommender, used as a reference point: suggest the items found in the most training
    baskets (ties broken by item id), skipping items already in the cart. No rules and no segments."""
    # number of training baskets that contain each item; keep the top_n most popular
    counts = (train_baskets_df.select(F.explode("items").alias("_item")).groupBy("_item").count()
              .orderBy(F.col("count").desc(), F.col("_item")).limit(int(top_n)).collect())
    ranked = [str(r["_item"]) for r in counts]              # most popular first
    ret, new = evaluate_popularity(returning, ranked), evaluate_popularity(new_customers, ranked)
    return {
        "label": "Most popular items (no rules)",
        "definition": "suggest the items that appear in the most training baskets, skipping items already in the "
                      "cart; the same test baskets and the same hidden item as the rule methods",
        "top_items": [{"item": str(r["_item"]), "training_baskets": int(r["count"])} for r in counts[:10]],
        "returning_customers": ret,
        "new_customers": new,
        "all_customers": _combine(ret, new),
    }


def _log(msg: str) -> None:
    """Progress line with the clock time (appears in the Kaggle log)."""
    print(f"    [{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _best(rows: List[Dict[str, Any]], method: str) -> Dict[str, Any]:
    """Best validation setting of a method: highest Hit@5, then Hit@3, then coverage, then fewer rules."""
    cands = [r for r in rows if r["method"] == method]
    return max(cands, key=lambda r: (r["hit_rate_at_5_pct"], r["hit_rate_at_3_pct"],
                                     r["test_basket_coverage_pct"], -r["rules_count"]))


def _mine_all(spark, baskets_df, rfm_lookup, taste_lookup, min_support, min_confidence, min_count,
              min_seg_baskets, keep_itemsets=False, timings: Optional[Dict[str, float]] = None):
    """FP-Growth globally and per segment. `timings` (if given) receives the mining seconds of each family."""
    t0 = time.perf_counter()
    itemsets, g_df, g_sum = mine_fpgrowth_rules(spark, baskets_df, min_support=min_support,
                                                min_confidence=min_confidence, min_cooccurrence_count=min_count,
                                                keep_itemsets=keep_itemsets)
    if timings is not None:
        timings["global"] = round(time.perf_counter() - t0, 1)
    seg_dfs, seg_sums = {}, {}
    for fam, lookup in (("rfm", rfm_lookup), ("taste", taste_lookup)):
        t0 = time.perf_counter()
        seg_dfs[fam], seg_sums[fam] = mine_segment_rules(spark, baskets_df, lookup, min_support, min_confidence,
                                                         min_count, min_seg_baskets)
        if timings is not None:
            timings[fam] = round(time.perf_counter() - t0, 1)
    return itemsets, g_df, g_sum, seg_dfs, seg_sums


def _index_memory_mb(build) -> Tuple[Any, float]:
    """Build a rule index and measure the Python memory it needs (tracemalloc peak, MB)."""
    tracemalloc.start()                                      # start counting Python memory
    obj = build()
    _, peak = tracemalloc.get_traced_memory()                # highest memory used while building
    tracemalloc.stop()
    return obj, round(peak / 1e6, 1)                         # bytes -> MB


# ---------------------------------------------------------------------------
# 1-2. Threshold tuning on the validation window (training period only)
# ---------------------------------------------------------------------------
def tune_thresholds(spark, train_baskets_df, rfm_lookup, taste_lookup, assigner, support_grid, confidence_grid,
                    shrinkage_grid, min_count, min_seg_baskets, max_validation_baskets=None, max_tuning_rules=None):
    """Score every threshold setting on validation orders; return (all scores, best setting of each method)."""
    # Validation = each customer's last training order (only customers with 2+ training orders)
    w = Window.partitionBy("customer_id")
    marked = (train_baskets_df.withColumn("_last", F.max("order_number").over(w))     # customer's last order number
              .withColumn("_n", F.count("*").over(w))                                 # customer's number of orders
              .withColumn("_is_val", (F.col("order_number") == F.col("_last")) & (F.col("_n") >= 2)))
    fit_df = marked.filter(~F.col("_is_val")).drop("_last", "_n", "_is_val").persist()   # rules are mined on these
    fit_count = int(fit_df.count())
    val_df = _with_segments(marked.filter(F.col("_is_val")).drop("_last", "_n", "_is_val"), rfm_lookup, taste_lookup)
    val_total = int(val_df.count())
    val = _collect_baskets(val_df, max_validation_baskets)   # fixed sample of validation baskets

    t0 = time.perf_counter()
    support_grid = sorted(set(support_grid), reverse=True)   # highest support first, lowest last
    c_min = min(confidence_grid)
    # mine ONCE at the lowest support and lowest confidence: every other setting is a subset of these rules
    _, g_df, g_sum, seg_dfs, seg_sums = _mine_all(spark, fit_df, rfm_lookup, taste_lookup, support_grid[-1],
                                                  c_min, min_count, min_seg_baskets)

    # Safety cap: drop the lowest supports while the rules would be too many to score in Python
    def total_rules(s: float) -> int:
        """Number of rules of all families at support s."""
        return sum(int(filter_rules_df(df, s, c_min).count()) for df in [g_df, *seg_dfs.values()])

    n_rules = int(g_sum["rules_count"]) + sum(int(x.get("rules_count", 0)) for v in seg_sums.values() for x in v)
    dropped = []
    while max_tuning_rules and len(support_grid) > 1 and n_rules > max_tuning_rules:
        dropped.append(support_grid.pop())
        n_rules = total_rules(support_grid[-1])
    if dropped:
        print(f"Tuning: min_support {dropped} dropped from the grid (more than {max_tuning_rules:,} rules); "
              f"now {n_rules:,} rules at {support_grid[-1]}", flush=True)
    s_low = support_grid[-1]
    # bring the rules to Python once; every setting below is just a filter on them
    g_all = _collect_rules(filter_rules_df(g_df, s_low, c_min))
    seg_all = {fam: _collect_rules(filter_rules_df(df, s_low, c_min)) for fam, df in seg_dfs.items()}
    for df in [g_df, *seg_dfs.values()]:
        df.unpersist()
    fit_df.unpersist()
    mining_sec = round(time.perf_counter() - t0, 1)

    _log(f"tuning rules loaded: {len(g_all):,} global, " + ", ".join(f"{len(v):,} {k}" for k, v in seg_all.items()))
    prior = {r["rule_key"]: r["confidence"] for r in g_all}   # global confidence of each rule (for shrinkage)
    rows: List[Dict[str, Any]] = []
    for s in support_grid:                                   # every support ...
        for c in confidence_grid:                            # ... x every confidence
            g_rules = filter_rules(g_all, c, s)
            g_idx = RuleIndex(rank_rules(g_rules))
            rows.append({"method": "global", "min_support": float(s), "min_confidence": float(c), "shrinkage_m": 0.0,
                         "rules_count": len(g_rules), **_score(val, "global", g_idx, {}, None)})
            for fam in FAMILIES:
                s_rules = filter_rules(seg_all[fam], c, s)
                for m in shrinkage_grid:                     # ... x every shrinkage (segment rules only)
                    idx = {fam: segment_index(apply_shrinkage(s_rules, prior, float(m)))}
                    rows.append({"method": fam, "min_support": float(s), "min_confidence": float(c),
                                 "shrinkage_m": float(m), "rules_count": len(s_rules),
                                 **_score(val, fam, None, idx, assigner)})

    _log(f"tuning scored: {len(rows)} settings on {len(val):,} validation baskets")
    selection = {
        "validation_rule": "each customer's last training order (customers with 2+ training orders); "
                           "the test orders are not used for tuning",
        "fit_baskets": fit_count,
        "validation_baskets_total": val_total,
        "validation_baskets": len(val),
        "mining_note": f"FP-Growth mined once at min_support={s_low}; higher supports are exact subsets",
        "support_grid_used": support_grid,
        "support_grid_dropped": dropped,
        "tuning_rules": n_rules,
        "tuning_mining_sec": mining_sec,
        "grid_size": {"global": len(support_grid) * len(confidence_grid),
                      "segment_methods": len(support_grid) * len(confidence_grid) * len(shrinkage_grid)},
        "selection_metric": "highest validation Hit@5 (ties: Hit@3, then coverage, then fewer rules)",
        **{m: _best(rows, m) for m in ("global", "rfm", "taste")},
    }
    return rows, selection


# ---------------------------------------------------------------------------
# Full experiment
# ---------------------------------------------------------------------------
def run_rule_experiment(
    spark: SparkSession,
    train_baskets_df: DataFrame,
    test_baskets_df: DataFrame,
    rfm_segments_df: DataFrame,
    taste_segments_df: DataFrame,
    taste_info: Dict[str, Any],
    level_cfg: Dict[str, Any],
    tuning_cfg: Dict[str, Any],
    level_name: str,
    table_suffix: str = "",
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Tune on the validation orders, mine final rules on the training orders, evaluate once on the test orders."""
    # customer -> segment tables of both segmentations (same column names, so the same code handles both)
    rfm_lookup = rfm_segments_df.select("customer_id", "segment_id", "segment_name").dropDuplicates(["customer_id"]).cache()
    taste_lookup = (taste_segments_df.select("customer_id", F.col("taste_id").alias("segment_id"),
                                             F.col("taste_name").alias("segment_name"))
                    .dropDuplicates(["customer_id"]).cache())
    assigner = TasteAssigner(taste_info["centroids"], taste_info["groups"])   # places new customers by their cart
    min_count = int(level_cfg.get("min_cooccurrence_count", 3))      # noise floor (orders together)
    min_seg_baskets = int(level_cfg.get("min_segment_baskets", 30))  # smaller segments are not mined
    train_baskets_df = train_baskets_df.persist()

    # 1-2. Tuning inside the training period
    grid_rows, selection = tune_thresholds(
        spark, train_baskets_df, rfm_lookup, taste_lookup, assigner,
        support_grid=[float(x) for x in level_cfg["min_support_grid"]],
        confidence_grid=[float(x) for x in tuning_cfg.get("min_confidence_grid", [0.05])],
        shrinkage_grid=[float(x) for x in tuning_cfg.get("shrinkage_grid", [0])],
        min_count=min_count, min_seg_baskets=min_seg_baskets,
        max_validation_baskets=tuning_cfg.get("max_validation_baskets"),
        max_tuning_rules=tuning_cfg.get("max_tuning_rules"),
    )
    # the best setting of each method (the hybrid reuses the taste and global settings)
    chosen = {m: {k: selection[m][k] for k in ("min_support", "min_confidence", "shrinkage_m")}
              for m in ("global", "rfm", "taste")}

    # 3. Final rules on all training baskets (mined once at the lowest chosen support, then filtered per method)
    s_final = min(v["min_support"] for v in chosen.values())
    c_final = min(v["min_confidence"] for v in chosen.values())
    mine_sec: Dict[str, float] = {}                          # mining seconds of each family
    itemsets, g_df, g_sum, seg_dfs, seg_sums = _mine_all(
        spark, train_baskets_df, rfm_lookup, taste_lookup, s_final, c_final, min_count, min_seg_baskets,
        keep_itemsets=save_outputs, timings=mine_sec)
    final_dfs = {   # Spark copies of the final rules (exported as tables at the end)
        "global": filter_rules_df(g_df, chosen["global"]["min_support"], chosen["global"]["min_confidence"]),
        "rfm": filter_rules_df(seg_dfs["rfm"], chosen["rfm"]["min_support"], chosen["rfm"]["min_confidence"]),
        "taste": filter_rules_df(seg_dfs["taste"], chosen["taste"]["min_support"], chosen["taste"]["min_confidence"]),
    }
    g_all = _collect_rules(g_df)
    prior = {r["rule_key"]: r["confidence"] for r in g_all}   # global confidence of each rule (for shrinkage)
    rules = {   # Python copies of the final rules of each method, used to answer the test carts
        "global": filter_rules(g_all, chosen["global"]["min_confidence"], chosen["global"]["min_support"]),
        **{fam: apply_shrinkage(filter_rules(_collect_rules(seg_dfs[fam]), chosen[fam]["min_confidence"],
                                             chosen[fam]["min_support"]), prior, chosen[fam]["shrinkage_m"])
           for fam in FAMILIES},
    }
    # build the lookup indexes (and measure how much memory each needs)
    g_idx, mem_global = _index_memory_mb(lambda: RuleIndex(rank_rules(rules["global"])))
    seg_idx, mem_seg = {}, {}
    for fam in FAMILIES:
        seg_idx[fam], mem_seg[fam] = _index_memory_mb(lambda fam=fam: segment_index(rules[fam]))
    _log("final rules: " + ", ".join(f"{len(v):,} {k}" for k, v in rules.items()))

    # 4. Final test on the test period
    test_seg = _with_segments(test_baskets_df, rfm_lookup, taste_lookup)
    cnt = test_seg.agg(F.count("*").alias("all"),
                       F.sum(F.when(F.col("rfm_id").isNotNull(), 1).otherwise(0)).alias("returning")).first()
    n_all, n_ret = int(cnt["all"] or 0), int(cnt["returning"] or 0)
    max_test = tuning_cfg.get("max_test_baskets")            # None = every test order
    test_all = _collect_baskets(test_seg, max_test)
    returning = [b for b in test_all if b["rfm_id"] is not None]   # customers seen in training
    new_customers = [b for b in test_all if b["rfm_id"] is None]   # held-out customers (no history)

    population = {
        "test_multi_item_baskets": n_all,
        "returning_customer_baskets": n_ret,
        "new_customer_baskets": n_all - n_ret,
        "returning_share_pct": round(n_ret * 100.0 / max(n_all, 1), 2),
        "new_customer_share_pct": round((n_all - n_ret) * 100.0 / max(n_all, 1), 2),
        "evaluated_baskets": len(test_all),
        "evaluated_returning_baskets": len(returning),
        "evaluated_new_customer_baskets": len(new_customers),
        "evaluation_note": ("Every test order with 2+ items is evaluated; the item added to the cart last is hidden "
                            "and must be guessed from the rest of the cart." if not max_test else
                            f"A fixed hash-ordered sample of {int(max_test):,} test orders is evaluated."),
    }
    recs, score_sec = {}, {}
    for m in METHODS:                                        # score every method on the same test baskets
        t0 = time.perf_counter()
        ret, new = _score(returning, m, g_idx, seg_idx, assigner), _score(new_customers, m, g_idx, seg_idx, assigner)
        score_sec[m] = round(time.perf_counter() - t0, 1)
        recs[m] = {"returning_customers": ret, "new_customers": new, "all_customers": _combine(ret, new)}

    t0 = time.perf_counter()
    popularity = popularity_baseline(train_baskets_df, returning, new_customers)
    pop_sec = round(time.perf_counter() - t0, 1)
    n_test = max(len(test_all), 1)
    cost = {   # Table III of the report: quality and the price paid for it (time, memory)
        "note": "mining_sec = FP-Growth on all training orders (Spark); model_memory_mb = Python memory of the "
                "rule index used to answer a cart (tracemalloc peak); scoring = time to answer every test order",
        "global": {"mining_sec": mine_sec.get("global"), "model_memory_mb": mem_global},
        "rfm": {"mining_sec": mine_sec.get("rfm"), "model_memory_mb": mem_seg["rfm"]},
        "taste": {"mining_sec": mine_sec.get("taste"), "model_memory_mb": mem_seg["taste"]},
        "hybrid": {"mining_sec": round((mine_sec.get("global") or 0) + (mine_sec.get("taste") or 0), 1),
                   "model_memory_mb": round(mem_global + mem_seg["taste"], 1)},
        "popularity": {"mining_sec": pop_sec, "model_memory_mb": 0.0},
    }
    for m in METHODS:
        cost[m]["scoring_sec"] = score_sec[m]
        cost[m]["ms_per_order"] = round(score_sec[m] * 1000.0 / n_test, 3)
    popularity["cost"] = cost.pop("popularity")
    _log(f"test scored: {len(test_all):,} baskets")

    # Rule stability on the test period: global rules on all returning baskets, segment rules in their own segment
    returning_sets = [b["items_set"] for b in returning]
    stab_counts = {"global": evaluate_rule_stability(rules["global"], returning_sets)}
    per_segment: List[Dict[str, Any]] = []
    for fam in FAMILIES:
        retained, by_seg = 0, {}
        for r in rules[fam]:                                 # group the rules by segment
            by_seg.setdefault(r["segment_id"], []).append(r)
        for sid, rs in sorted(by_seg.items()):
            seg_baskets = [b for b in returning if b[SEG_KEY[fam]] == sid]   # test baskets of this segment
            st = evaluate_rule_stability(rs, [b["items_set"] for b in seg_baskets])
            retained += st["retained_rules_count"]
            hit = _score(seg_baskets, fam, g_idx, seg_idx, assigner)
            per_segment.append({"segmentation": fam, "segment_id": sid, "segment_name": rs[0]["segment_name"],
                                "test_baskets_count": len(seg_baskets), "rules_count": len(rs), **st,
                                "hit_rate_at_5_pct": hit["hit_rate_at_5_pct"],
                                "test_basket_coverage_pct": hit["test_basket_coverage_pct"]})
        stab_counts[fam] = {"retained_rules_count": retained,
                            "rule_stability_pct": round(retained * 100.0 / max(len(rules[fam]), 1), 2)}
    g_ret = stab_counts["global"]["retained_rules_count"]
    stab = {   # % of rules still valid (lift > 1) on the test orders
        "global": stab_counts["global"]["rule_stability_pct"],
        "rfm": stab_counts["rfm"]["rule_stability_pct"],
        "taste": stab_counts["taste"]["rule_stability_pct"],
        "hybrid": round((g_ret + stab_counts["taste"]["retained_rules_count"]) * 100.0
                        / max(len(rules["global"]) + len(rules["taste"]), 1), 2),
    }
    counts = {"global": len(rules["global"]), "rfm": len(rules["rfm"]), "taste": len(rules["taste"]),
              "hybrid": len(rules["global"]) + len(rules["taste"])}
    train_avg = {"global": training_means(rules["global"]), "rfm": training_means(rules["rfm"]),
                 "taste": training_means(rules["taste"]), "hybrid": training_means(rules["global"] + rules["taste"])}

    def row(metric: str, values: Dict[str, float], meaning: str) -> Dict[str, Any]:
        """One row of the comparison table: a measure and its value for each method."""
        return {"metric": metric, **{m: float(values[m]) for m in METHODS}, "meaning": meaning}

    rr = {m: recs[m]["returning_customers"] for m in METHODS}   # results for returning customers
    nc = {m: recs[m]["new_customers"] for m in METHODS}         # results for new customers
    ac = {m: recs[m]["all_customers"] for m in METHODS}         # both together
    comparison = [   # the main results table (website and report)
        row("Rules", counts, "number of rules mined on the training period"),
        row("Mean confidence (train)", {m: train_avg[m]["confidence"] for m in METHODS}, "P(B | A) on training data"),
        row("Mean lift (train)", {m: train_avg[m]["lift"] for m in METHODS}, "> 1 means bought together more than by chance"),
        row("Rules still valid in test (%)", stab, "rules with lift > 1 on test-period baskets"),
        row("Coverage, returning (%)", {m: rr[m]["test_basket_coverage_pct"] for m in METHODS}, "test baskets where at least one rule fires"),
        row("Hit@1, returning (%)", {m: rr[m]["hit_rate_at_1_pct"] for m in METHODS}, "hidden item is the first suggestion"),
        row("Hit@3, returning (%)", {m: rr[m]["hit_rate_at_3_pct"] for m in METHODS}, "hidden item is in the top 3"),
        row("Hit@5, returning (%)", {m: rr[m]["hit_rate_at_5_pct"] for m in METHODS}, "hidden item is in the top 5"),
        row("Precision@5, returning (%)", {m: rr[m]["precision_at_5_pct"] for m in METHODS},
            "share of the suggestions shown (at most 5) that were the hidden item"),
        row("Recall@5, returning (%)", {m: rr[m]["recall_at_5_pct"] for m in METHODS},
            "share of hidden items found in the top 5 (one hidden item per order, so = Hit@5)"),
        row("F1@5, returning (%)", {m: rr[m]["f1_at_5_pct"] for m in METHODS},
            "harmonic mean of precision and recall, per order"),
        row("Hit@5, new customers (%)", {m: nc[m]["hit_rate_at_5_pct"] for m in METHODS}, "customers with no training history"),
        row("Coverage, all customers (%)", {m: ac[m]["test_basket_coverage_pct"] for m in METHODS}, "returning + new customers"),
        row("Hit@5, all customers (%)", {m: ac[m]["hit_rate_at_5_pct"] for m in METHODS}, "returning + new customers"),
    ]

    report = {
        "level": level_name,
        "protocol": [
            "Rules are mined only on training orders (each customer's earlier orders); the test orders (each "
            "customer's last order) are used once, for the final test.",
            "Thresholds (and shrinkage for segment rules) are chosen on validation orders inside the training data "
            "(each customer's last training order). Each method keeps its own best setting from the same grid.",
            "Next item: hide the item added to the cart last and check whether the rules suggest it from the rest.",
            "New customers (held out of training) have no RFM segment; they are placed in the nearest taste segment "
            "from their basket.",
        ],
        "tuning": selection,
        "chosen_settings": {**chosen, "hybrid": "taste-segment rules (taste settings) first, then global rules "
                                                "(global settings)"},
        "test_population": population,
        "methods": {m: {"label": METHOD_LABELS[m], "rules_count": counts[m], "training_averages": train_avg[m],
                        "rule_stability_pct": stab[m], **recs[m]} for m in METHODS},
        "popularity_baseline": popularity,
        "cost": cost,
        "global_rule_stability": stab_counts["global"],
        "per_segment": per_segment,
        "comparison_table": comparison,
        "mining_summary": {"global": g_sum, **seg_sums},
    }

    if save_outputs:   # the full report, the tuning grid, per-segment results and the rule tables
        save_json_metrics(report, f"rule_evaluation_report{table_suffix}.json")
        save_json_metrics({"global_baseline": g_sum, "rfm_segments": seg_sums["rfm"], "taste_segments": seg_sums["taste"]},
                          f"fpgrowth_mining_summary{table_suffix}.json")
        export_gold_dataframe(spark.createDataFrame(pd.DataFrame(comparison)), f"rule_evaluation_metrics{table_suffix}",
                              save_parquet_gold=True)
        export_gold_dataframe(spark.createDataFrame(pd.DataFrame(grid_rows)), f"rule_tuning_results{table_suffix}",
                              save_parquet_gold=False)
        if per_segment:
            export_gold_dataframe(spark.createDataFrame(pd.DataFrame(per_segment)),
                                  f"rule_segment_results{table_suffix}", save_parquet_gold=False)
        order = [F.col("confidence").desc(), F.col("lift").desc()]   # strongest rules first
        export_gold_dataframe(final_dfs["global"].orderBy(*order), f"global_association_rules{table_suffix}",
                              max_export_rows=100000)
        export_gold_dataframe(final_dfs["rfm"].orderBy(*order), f"rfm_association_rules{table_suffix}",
                              max_export_rows=1000000)
        export_gold_dataframe(final_dfs["taste"].orderBy(*order), f"taste_association_rules{table_suffix}",
                              max_export_rows=1000000)
        if itemsets is not None:
            export_gold_dataframe(itemsets.orderBy(F.col("itemset_size").desc(), F.col("freq").desc())
                                  .select("itemset_str", "itemset_size", "freq", "support"),
                                  f"frequent_itemsets{table_suffix}", max_export_rows=2000)
    if itemsets is not None:                                 # free the memory
        itemsets.unpersist()
    train_baskets_df.unpersist()

    return {"report": report, "counts": counts, "rules_dfs": final_dfs}
