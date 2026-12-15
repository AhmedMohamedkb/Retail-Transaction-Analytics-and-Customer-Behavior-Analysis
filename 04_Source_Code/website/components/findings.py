"""Conclusions written FROM the numbers (never pre-written), so the text always matches the results."""

from typing import Any, Dict, Optional

from website.components.data_loader import metric

# The four rule methods and their names in the text
METHODS = ("global", "rfm", "taste", "hybrid")
NAMES = {"global": "Global rules", "rfm": "RFM-segment rules", "taste": "Taste-segment rules", "hybrid": "Hybrid rules"}
SHORT = {"global": "Global", "rfm": "RFM", "taste": "Taste", "hybrid": "Hybrid"}
# Fewer test orders than this are too few for a firm conclusion
MIN_RELIABLE_TEST_BASKETS = 100  # below this the comparison is too small to trust

# Measured on the test period (unseen data). Higher is better for all of them.
FUTURE_METRICS = [
    ("Rules still valid in test (%)", "Still valid"),
    ("Coverage, returning (%)", "Coverage"),
    ("Hit@1, returning (%)", "Hit@1"),
    ("Hit@3, returning (%)", "Hit@3"),
    ("Hit@5, returning (%)", "Hit@5"),
]


def report(suffix: str = "") -> Dict[str, Any]:
    """The rule experiment report, or {} if it is missing or from an older pipeline version."""
    # Use the report only if it has all four methods
    rep = metric(f"rule_evaluation_report{suffix}.json")
    return rep if set(METHODS) <= set(rep.get("methods", {})) else {}


def comparison(suffix: str = "") -> Dict[str, Dict[str, float]]:
    """{metric name: {global, rfm, taste, hybrid, meaning}}"""
    # Turn the list of rows into a dictionary keyed by metric name
    return {row["metric"]: row for row in report(suffix).get("comparison_table", [])}


def noise_margin(suffix: str = "", metric_name: str = "Hit@5, returning (%)") -> float:
    """Smallest difference (percentage points) we call real: two standard errors of the difference between two
    methods' rates measured on the same baskets. Smaller gaps are reported as 'about equal'."""
    # How many test orders the metric was measured on
    pop = report(suffix).get("test_population", {})
    n_eval = int(pop.get("evaluated_new_customer_baskets", 0) if "new customers" in metric_name
                 else pop.get("evaluated_baskets" if "all customers" in metric_name else "evaluated_returning_baskets", 0))
    # The measured values of this metric
    row = comparison(suffix).get(metric_name)
    if not n_eval or not row:
        return 0.0
    # Rate of the baseline as a fraction between 0 and 1
    p = min(max(row["global"] / 100.0, 0.0), 1.0)
    # Two standard errors of a difference of two rates, in percentage points
    return round(100 * 2 * (2 * p * (1 - p) / n_eval) ** 0.5, 2)


def popularity(suffix: str = "") -> Dict[str, Any]:
    """The 'most popular items, no rules' reference point, or {} if the results do not have it."""
    return report(suffix).get("popularity_baseline", {}) or {}


def popularity_sentence(suffix: str = "", html: bool = True) -> Optional[str]:
    """How the rule methods compare with simply suggesting the most popular items (returning customers, Hit@5)."""
    pop, comp = popularity(suffix), comparison(suffix)
    if not pop or not comp:
        return None
    # Hit@5 of suggesting the most popular items
    base = float(pop["returning_customers"]["hit_rate_at_5_pct"])
    hit = comp["Hit@5, returning (%)"]
    tol = noise_margin(suffix)
    # Bold text in HTML (website) or in Markdown (report)
    b = (lambda s: f"<b>{s}</b>") if html else (lambda s: f"**{s}**")
    parts = []
    # Compare the baseline and the hybrid rules with the popularity reference
    for m in ("global", "hybrid"):
        rel = (hit[m] / base - 1) * 100 if base > 0 else 0.0
        verdict = _versus(hit[m], base, tol)
        extra = f", {rel:+.0f}% relative" if verdict != "about as good as" else ""
        parts.append(f"{NAMES[m].lower()} were {verdict} it ({hit[m]:.2f}%{extra})")
    return (f"Reference point: just suggesting the {b('most popular items')} (no rules) reaches Hit@5 {base:.2f}% for "
            f"returning customers; " + " and ".join(parts) + ".")


def winner(values: Dict[str, float], methods=METHODS, tol: float = 1e-9) -> str:
    """Name of the best method, or 'A ≈ B' when the leaders are within the margin of error."""
    # The method(s) within the margin of error of the best one
    methods = [m for m in methods if m in values]
    best = max(values[m] for m in methods)
    leaders = [m for m in methods if best - values[m] <= tol]
    # One clear winner
    if len(leaders) == 1:
        return NAMES[leaders[0]]
    if len(leaders) == len(methods):
        return "About equal"
    return " ≈ ".join(SHORT[m] for m in leaders)


def _versus(a: float, b: float, tol: float) -> str:
    """'better than' / 'worse than' / 'about as good as', using the margin of error tol."""
    # Only gaps bigger than the margin of error count
    if a - b > tol:
        return "better than"
    if b - a > tol:
        return "worse than"
    return "about as good as"


def headline(suffix: str = "") -> Optional[str]:
    """One paragraph comparing the methods on test-period Hit@5 (returning customers, then new customers).
    Gaps smaller than noise_margin() are called 'about equal', so tiny differences are never sold as wins."""
    comp = comparison(suffix)
    if not comp:
        return None
    hit = comp["Hit@5, returning (%)"]
    tol = noise_margin(suffix)
    # Hit@5 of the global, RFM, taste and hybrid methods
    g, r, t, h = (hit[m] for m in METHODS)
    # Sentences built from the numbers
    parts = [
        f"<b>Taste-segment rules were {_versus(t, g, tol)} the global rules</b> for returning customers "
        f"(Hit@5 {t:.2f}% vs {g:.2f}%).",
        f"RFM-segment rules were {_versus(r, g, tol)} the global rules ({r:.2f}%).",
    ]
    # Is the hybrid better than the best of the three single methods?
    best_single = max(g, r, t)
    verdict = _versus(h, best_single, tol)
    if verdict == "better than":
        parts.append(f"<b>The hybrid method was the best</b> (Hit@5 {h:.2f}%): taste rules give personal suggestions "
                     "and global rules fill the gaps.")
    else:
        parts.append(f"The hybrid method was {verdict} the best single method ({h:.2f}%).")
    # New customers (no training history)
    new = comp.get("Hit@5, new customers (%)")
    if new:
        parts.append(f"For <b>new customers</b>, RFM rules cannot help (no history); taste segments placed them from "
                     f"their basket: Hit@5 {new['taste']:.2f}% (global {new['global']:.2f}%).")
    # Comparison with the popularity reference
    pop_text = popularity_sentence(suffix)
    if pop_text:
        parts.append(pop_text)
    # Explain the margin of error
    parts.append(f"<span style='opacity:.75'>Differences smaller than ±{tol:.2f} points are within the margin of "
                 "error and are called “about as good as”.</span>")
    # Warn when there are too few test orders
    n_test = int(report(suffix).get("test_population", {}).get("returning_customer_baskets", 0))
    if n_test < MIN_RELIABLE_TEST_BASKETS:
        parts.append(f"Only {n_test} returning-customer baskets could be tested, which is too few for a firm conclusion.")
    return " ".join(parts)
