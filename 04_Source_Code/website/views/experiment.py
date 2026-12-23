"""Results: global vs RFM vs taste vs hybrid rules, tuned on training baskets and tested once on each customer's last basket."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import METHOD_ORDER, SITE_COLORS, SITE_NAMES, plot_hits, plot_tuning
from website.components.data_loader import table
from website.components.findings import comparison, noise_margin, popularity, report
from website.components.icons import KNOWN, NEW, TEST
from website.components.ui import tabs, answer, caption, chart, heading, n, numbers, page_title, pct, require, rows, section_name, simple_table, terms, text

page_title("Results",
           "<b>Do personal suggestions beat one list for everyone?</b> We compare four ways to suggest the next article. Each is tested on customers' last baskets, which it had never seen.")

level = st.segmented_control("Guess the", ["Exact article", "Type of product"], default="Exact article",
                             help="There are more than 100,000 articles but only 130 types, so the type is much easier to guess.") or "Exact article"
suffix = "_category" if level == "Type of product" else ""
rep, comp, pop = report(suffix), comparison(suffix), popularity(suffix)
if not require(rep, comp, pop):
    st.stop()
hit, new = comp["Hit@5, returning (%)"], comp["Hit@5, new customers (%)"]
tol, tol_new = noise_margin(suffix), noise_margin(suffix, "Hit@5, new customers (%)")
base, base_new = pop["returning_customers"]["hit_rate_at_5_pct"], pop["new_customers"]["hit_rate_at_5_pct"]


def against(a: float, b: float, margin: float) -> str:
    """Compare two rates using the margin of error."""
    return "better than" if a - b > margin else "worse than" if b - a > margin else "about the same as"


answer([
    f"<b>Customers we know:</b> “Taste, then everyone” is {against(hit['hybrid'], hit['global'], tol)} one list for everyone "
    f"({pct(hit['hybrid'], 2)} against {pct(hit['global'], 2)}).",
    f"<b>New customers:</b> it is {against(new['hybrid'], new['global'], tol_new)} one list for everyone "
    f"({pct(new['hybrid'], 2)} against {pct(new['global'], 2)}).",
    f"<b>Compared with suggesting best sellers:</b> everyone's rules find {pct(hit['global'], 2)}, best sellers {pct(base, 2)}.",
])

result, how, detail = tabs(["The result", "How it was tested", "All the numbers"])

with result:
    c1, c2 = st.columns(2, gap="large")
    with c1:
        heading("Customers we know")
        chart(plot_hits(base, hit))
    with c2:
        heading("New customers")
        chart(plot_hits(base_new, new, skip=("rfm",)))
    caption(f"How often the hidden article was among five suggestions (Hit@5). Differences under {tol:.2f} points for known "
            f"customers and {tol_new:.2f} for new ones are within the margin of error. New customers have no value (RFM) group.")
    heading("The four methods")
    rows([(SITE_NAMES["global"], "The baseline. One set of rules learned from all customers.", SITE_COLORS["global"]),
          (SITE_NAMES["rfm"], "Separate rules for each value group: how recently, how often and how much people buy.", SITE_COLORS["rfm"]),
          (SITE_NAMES["taste"], "Separate rules for each taste group: the H&M sections people buy from.", SITE_COLORS["taste"]),
          (SITE_NAMES["hybrid"], "Our proposal. The taste group's rules come first and everyone's rules fill the empty places.", SITE_COLORS["hybrid"])])

with how:
    t, g = rep.get("tuning", {}), rep.get("tuning", {}).get("grid_size", {})
    pp, chosen = rep.get("test_population", {}), rep.get("chosen_settings", {})
    heading("One article is hidden, the rules guess it",
            "In every test basket we hide one article and ask each method for five suggestions based on the rest.")
    numbers([(n(pp.get("evaluated_baskets")), "test baskets", TEST), (n(pp.get("evaluated_returning_baskets")), "from customers we know", KNOWN),
             (n(pp.get("evaluated_new_customer_baskets")), "from new customers, kept out of training", NEW)])
    rows([("Learn", f"Rules are mined from {n(t.get('fit_baskets'))} earlier baskets."),
          ("Choose settings", f"{n(g.get('global'))} settings for everyone's rules and {n(g.get('segment_methods'))} for each group method are "
                              f"scored on {n(t.get('validation_baskets'))} validation baskets."),
          ("Learn again", "We learn the rules again from all training baskets, with the best settings."),
          ("Test once", "We score every method once, on the same last baskets.")])
    text("The split is made per customer, not by one calendar date. A customer's last basket can be older than some training "
         "baskets of other customers, so this is not a forecast of a future season.")
    heading("Why these measures?")
    rows([("Hit@5", "A shop page shows a few suggestions, so we ask whether the hidden article is one of the five."),
          ("Precision, recall and F1", "The usual measures for a list of suggestions. They also count the wrong ones."),
          ("Coverage", "A rule can only help when it fits the basket, so we count how often a method suggests anything."),
          ("Support, confidence and lift", "They judge the rules themselves: how common, how reliable and how far above chance.")])
    grid = table(f"rule_tuning_results{suffix}")
    if grid is not None and not grid.empty:
        heading("Choosing the settings", "Lower support limits keep more rules. The large dots are the settings that were used.")
        chart(plot_tuning(grid, {m: chosen[m]["min_support"] for m in ("global", "rfm", "taste") if m in chosen}, None))
    simple_table(["Method", "Support limit", "Confidence limit", "Shrinkage (m)", "Rules", "Validation Hit@5"],
                 [[SITE_NAMES[m], f"{100 * chosen[m]['min_support']:g}%", f"{100 * chosen[m]['min_confidence']:g}%",
                   "–" if m == "global" else f"{chosen[m].get('shrinkage_m', 0):g}", n(t.get(m, {}).get("rules_count")),
                   pct(t.get(m, {}).get("hit_rate_at_5_pct"), 2)] for m in ("global", "rfm", "taste") if m in chosen])
    caption("Shrinkage pulls the rules of small groups towards everyone's rules. A value of 0 means it did not help on the "
            "validation baskets and was not used.")

def best(values: dict, margin: float) -> str:
    """The best method, or the methods that tie within the margin of error."""
    top = max(values[m] for m in METHOD_ORDER)
    lead = [SITE_NAMES[m] for m in METHOD_ORDER if top - values[m] <= margin]
    return lead[0] if len(lead) == 1 else "All about the same" if len(lead) == 4 else "Tie: " + " and ".join(lead)


with detail:
    heading("Every measure")
    order = [(k, k.replace(" (%)", "")) for k in comp if "(%)" in k]
    body = []
    for key, name in order:
        margin = 0.0 if "valid" in key else noise_margin(suffix, key)
        body.append([name] + [pct(comp[key][m], 2) for m in METHOD_ORDER] + [best(comp[key], margin)])
    simple_table(["Measure"] + [SITE_NAMES[m] for m in METHOD_ORDER] + ["Best"], body)
    caption("A tie means the difference is within the margin of error.")
    heading("Rule quality on the training baskets")
    simple_table(["Measure"] + [SITE_NAMES[m] for m in METHOD_ORDER],
                 [[k] + [n(v[m]) if k == "Rules" else f"{v[m]:,.1f}×" if "lift" in k.lower() else pct(100 * v[m]) for m in METHOD_ORDER]
                  for k, v in comp.items() if "(%)" not in k])
    cost = rep.get("cost")
    if cost:
        heading("What each method costs")
        simple_table(["Method", "Learning time", "Memory of the rules", "Time per basket"],
                     [[SITE_NAMES[m], f"{cost[m]['mining_sec'] / 60:.1f} min" if cost[m]["mining_sec"] >= 60 else f"{cost[m]['mining_sec']:.0f} s",
                       f"{cost[m]['model_memory_mb']:.1f} MB", f"{cost[m]['ms_per_order']:.3f} ms"] for m in METHOD_ORDER if m in cost])
    per = pd.DataFrame(rep.get("per_segment", []))
    if not per.empty:
        heading("Each group on its own customers")
        fam = st.segmented_control("Groups", ["By taste", "By value (RFM)"], default="By taste") or "By taste"
        d = per[per["segmentation"] == ("taste" if fam == "By taste" else "rfm")]
        simple_table(["Group", "Rules", "Test baskets", "Still valid", "Coverage", "Hit@5"],
                     [[section_name(str(r.segment_name).split(": ", 1)[-1]), n(r.rules_count), n(r.test_baskets_count), pct(r.rule_stability_pct),
                       pct(r.test_basket_coverage_pct), pct(r.hit_rate_at_5_pct, 2)] for r in d.itertuples()])

terms("""
- **Hit@5**: how often the hidden article is one of the five suggestions. Hit@1 and Hit@3 use one and three suggestions.
- **Precision, recall, F1**: with one hidden article, recall@5 is the same as Hit@5. Precision divides by the number of suggestions shown, and F1 combines both.
- **Coverage**: how often a method could suggest anything at all.
- **Still valid**: the share of rules whose items also appear together more than by chance in the test baskets.
- **Margin of error**: a smaller gap could be luck, so it is called “about the same”.
""")
