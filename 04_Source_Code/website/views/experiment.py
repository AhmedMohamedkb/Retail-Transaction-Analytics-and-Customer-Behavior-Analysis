"""Main Experiment: global vs RFM-segment vs taste-segment vs hybrid rules.
Tuned on the training baskets, tested once on each customer's last basket."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import CONFIG, METHOD_COLORS, METHOD_NAMES, METHOD_ORDER, plot_methods, plot_tuning
from website.components.data_loader import table
from website.components.findings import METHODS, comparison, headline, noise_margin, popularity, report, winner
from website.components.ui import (
    callout, cards, flow, how_to_read, kpis, n, note, page_header, pct, periods, require, section, tags,
)

# Page title and short explanation
page_header(
    "Results",
    "Main Experiment",
    "Do “bought together” rules learned inside customer segments work better on future data than rules learned on "
    "all customers? Four methods are compared on the same test baskets.",
)
# Names of the training and test periods
per = periods()

# ---------------------------------------------------------------- protocol
section(1, "The four methods and the test protocol")
# One card per method
cards([
    ("Global rules (baseline)", "One set of rules mined on all training baskets. Every customer gets the same rules.",
     METHOD_COLORS["global"]),
    ("RFM-segment rules", "Rules mined inside each RFM segment (how much / how often customers buy). "
     "New customers have no history, so they get nothing.", METHOD_COLORS["rfm"]),
    ("Taste-segment rules (proposed)", "Rules mined inside each taste segment (what customers buy: the H&M sections). "
     "A new customer is placed in a taste segment from the items in their basket.", METHOD_COLORS["taste"]),
    ("Hybrid: taste + global (proposed)", "Taste-segment rules first; if they give fewer than 5 suggestions, "
     "global rules fill the rest.", METHOD_COLORS["hybrid"]),
], cols=2)
st.write("")
# The four steps of the protocol
flow([
    ("Step 1 · training", "Fit", "earlier training baskets: FP-Growth mined once"),
    ("Step 2 · training", "Validate", "each customer's last training basket: score every setting, keep the best per method"),
    ("Step 3 · training", "Final rules", "mine again on all training baskets with the chosen settings"),
    ("Step 4 · test", "Test once", "each customer's last basket: never used before; same baskets for all methods"),
])
# Why the comparison is fair
callout("<b>Why this is fair:</b> the test baskets are used only once, at the end. Thresholds are chosen on training data, "
        "and every method gets its own best setting from the same grid, so no method is helped by hand-picked numbers. "
        "Segment rules may also use <b>shrinkage</b> (rules seen in few baskets lean towards the global estimate); "
        "whether it helps is decided by the same validation.", "info")

# The visitor chooses articles or product types
level_label = st.segmented_control("Item level", ["Articles", "Product types"], default="Articles",
                                   help="An article is one product in one colour. Product types (Trousers, "
                                        "Sweater, ...) group articles, so they repeat more.")
suffix = "_category" if level_label == "Product types" else ""
level_name = "Product-type level" if suffix else "Article level"

# Read the experiment report of the chosen level
rep = report(suffix)
comp = comparison(suffix)

# Only draw this part when the results exist
if require(rep, comp):
    tuning = rep.get("tuning", {})
    chosen = rep.get("chosen_settings", {})
    grid_size = tuning.get("grid_size", {})

    # ------------------------------------------------------------ tuning
    section(2, "Steps 1–2: choosing the settings on the training baskets",
            f"FP-Growth was mined once on {n(tuning.get('fit_baskets'))} baskets at the lowest support; every higher "
            f"threshold is an exact subset of those rules. {n(grid_size.get('global'))} settings were scored for the "
            f"global rules and {n(grid_size.get('segment_methods'))} for each segment method (with shrinkage), on "
            f"{n(tuning.get('validation_baskets'))} validation baskets (each customer's last training basket).")
    # Chart: validation Hit@5 for every support, and the chosen setting
    grid = table(f"rule_tuning_results{suffix}")
    with st.container(border=True):
        if grid is not None and not grid.empty:
            st.plotly_chart(plot_tuning(grid, {m: chosen[m]["min_support"] for m in ("global", "rfm", "taste") if m in chosen},
                                        level_name), use_container_width=True, config=CONFIG)
            st.caption("Each point = the best confidence / shrinkage for that support. Big dot = chosen setting.")
    # Table of the chosen settings per method
    rows = []
    for m in ("global", "rfm", "taste"):
        c, best = chosen.get(m, {}), tuning.get(m, {})
        rows.append({"Method": METHOD_NAMES[m], "Min support": c.get("min_support"),
                     "Min confidence": c.get("min_confidence"),
                     "Shrinkage m": "—" if m == "global" else f"{c.get('shrinkage_m', 0):g}",
                     "Rules (validation)": best.get("rules_count"), "Validation Hit@5": best.get("hit_rate_at_5_pct")})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True,
                 column_config={"Min support": st.column_config.NumberColumn(format="%.6f"),
                                "Validation Hit@5": st.column_config.NumberColumn(format="%.2f%%")})
    st.caption("Chosen settings. The hybrid method reuses the taste and global settings: no extra tuning.")

    # ------------------------------------------------------------ final test
    # How many test orders were evaluated
    pop = rep.get("test_population", {})
    section(3, "Step 4: the final test on each customer's last basket",
            "Next item: in each test basket with 2+ articles we hide one article (chosen by a fixed hash, because H&M "
            "does not record the order of the pieces bought on one day), ask the rules for suggestions using the "
            "rest of the basket, and check whether the hidden article is among them.")
    kpis([
        ("Test baskets (2+ articles)", n(pop.get("test_multi_item_baskets")), "all evaluated" if
         pop.get("evaluated_baskets") == pop.get("test_multi_item_baskets") else f"{n(pop.get('evaluated_baskets'))} evaluated"),
        ("Returning customers", n(pop.get("returning_customer_baskets")),
         f"{pct(pop.get('returning_share_pct'))} · they have training baskets"),
        ("New customers", n(pop.get("new_customer_baskets")),
         f"{pct(pop.get('new_customer_share_pct'))} · no training history"),
    ])
    # The answer, written from the numbers
    text = headline(suffix)
    if text:
        callout(text, "info")

    # Colour legend of the methods
    tags([(METHOD_NAMES[m], METHOD_COLORS[m]) for m in METHOD_ORDER])
    # Chart: coverage and Hit@1/3/5 of returning customers
    keys = [("Coverage, returning (%)", "Coverage"), ("Hit@1, returning (%)", "Hit@1"),
            ("Hit@3, returning (%)", "Hit@3"), ("Hit@5, returning (%)", "Hit@5")]
    c1, c2 = st.columns([1.6, 1], gap="medium")
    with c1.container(border=True):
        st.plotly_chart(plot_methods([lbl for _, lbl in keys], {m: [comp[k][m] for k, _ in keys] for m in METHODS},
                                     "Returning customers"), use_container_width=True, config=CONFIG)
    # Chart: Hit@5 of new customers and of all customers
    keys_new = [("Hit@5, new customers (%)", "New customers"), ("Hit@5, all customers (%)", "All customers")]
    with c2.container(border=True):
        st.plotly_chart(plot_methods([lbl for _, lbl in keys_new],
                                     {m: [comp[k][m] for k, _ in keys_new] for m in METHODS}, "Hit@5"),
                        use_container_width=True, config=CONFIG)
    note("Percent of test baskets; higher is better. New customers have no RFM segment, so RFM rules score 0 for them.")
    with st.expander('Details: popularity reference, cost of each method and all measures'):
        # Reference point: suggesting the most popular items
        pb = popularity(suffix)
        if pb:
            st.markdown("**Reference point: most popular items, no rules**")
            ref = []
            for key, who in (("returning_customers", "Returning customers"), ("new_customers", "New customers")):
                r = pb[key]
                ref.append({"Customers": who, "Hit@1": r["hit_rate_at_1_pct"], "Hit@3": r["hit_rate_at_3_pct"],
                            "Hit@5": r["hit_rate_at_5_pct"],
                            "Global rules Hit@5": comp["Hit@5, returning (%)" if key == "returning_customers"
                                                       else "Hit@5, new customers (%)"]["global"]})
            st.dataframe(pd.DataFrame(ref), hide_index=True, use_container_width=True,
                         column_config={c: st.column_config.NumberColumn(format="%.2f%%")
                                        for c in ("Hit@1", "Hit@3", "Hit@5", "Global rules Hit@5")})
            st.caption("Every basket gets the items found in the most training baskets, skipping items already in the "
                       "basket. Same test baskets and same hidden item as the rules. Rules must beat this to be useful.")

        # Time and memory of each method
        cost = rep.get("cost")
        if cost:
            st.markdown("**What each method costs**")
            crow = [{"Method": METHOD_NAMES[m], "FP-Growth mining (s)": cost[m].get("mining_sec"),
                     "Model memory (MB)": cost[m].get("model_memory_mb"),
                     "Answer every test basket (s)": cost[m].get("scoring_sec"),
                     "Per basket (ms)": cost[m].get("ms_per_order")} for m in METHOD_ORDER if m in cost]
            st.dataframe(pd.DataFrame(crow), hide_index=True, use_container_width=True)
            st.caption(cost.get("note", ""))

        st.markdown("**All measures**")
        # Table of all measures, with the best method (or ≈ when within the margin of error)
        fmt_pct = lambda v: f"{v:.2f}%"
        table_rows = []
        for row in rep.get("comparison_table", []):
            name = row["metric"]
            # Each kind of measure gets its own number format
            if name == "Rules":
                f, best = (lambda v: f"{v:,.0f}"), "—"
            elif "lift" in name.lower():
                f, best = (lambda v: f"{v:.2f}"), "—"
            elif "confidence" in name.lower():
                f, best = (lambda v: f"{100 * v:.1f}%"), "—"
            else:
                # "still valid" uses every rule; hit and coverage carry a margin of error from the number of baskets
                f, best = fmt_pct, winner(row, tol=0.0 if "valid" in name else noise_margin(suffix, name))
            # One row per measure
            table_rows.append({"Measure": name.replace(" (%)", ""), **{METHOD_NAMES[m]: f(row[m]) for m in METHOD_ORDER},
                               "Best": best, "Meaning": row.get("meaning", "")})
        st.dataframe(pd.DataFrame(table_rows), hide_index=True, use_container_width=True,
                     column_config={"Meaning": st.column_config.TextColumn(width="medium")})
        st.caption("“train” rows describe the rules on the data they were learned from. All other rows are measured on "
                   "the test baskets, which the rules never saw. “≈” = the difference is within the margin of error.")

    # ------------------------------------------------------------ per segment
    # Results of each segment's rules on that segment's customers
    per_seg = rep.get("per_segment", [])
    if per_seg:
        section(4, "Segment rules, segment by segment",
                "Each segment's rules tested on the test baskets of that segment's returning customers.")
        ps = pd.DataFrame(per_seg)
        # Short segment names
        ps["segment_name"] = ps["segment_name"].astype(str).str.split(": ", n=1).str[-1]
        cfg_cols = {"segment_name": "Segment", "rules_count": "Rules", "test_baskets_count": "Test baskets",
                    "rule_stability_pct": st.column_config.NumberColumn("Still valid", format="%.1f%%"),
                    "test_basket_coverage_pct": st.column_config.NumberColumn("Coverage", format="%.1f%%"),
                    "hit_rate_at_5_pct": st.column_config.NumberColumn("Hit@5", format="%.2f%%")}
        # One table for taste segments and one for RFM segments
        for fam, title in (("taste", "Taste segments"), ("rfm", "RFM segments")):
            with st.expander(f"{title}: rules and Hit@5 of each segment"):
                st.dataframe(ps[ps["segmentation"] == fam].reindex(columns=list(cfg_cols)), hide_index=True,
                         use_container_width=True, column_config=cfg_cols)

# Help box
how_to_read(
    "- **Coverage**: % of test baskets where at least one rule can make a suggestion.\n"
    "- **Hit@K**: % of test baskets where the hidden article was in the rules' top-K suggestions.\n"
    "- **Still valid**: % of training rules whose items still appear together more than by chance in the test baskets (lift > 1).\n"
    "- **Returning customers** have training baskets, so they have both segments. **New customers** (10% held out of "
    "training) do not: RFM needs a purchase history, but a taste segment can be guessed from the basket itself.\n"
    "- **Margin of error**: with the number of test baskets used, a gap smaller than about two standard errors could be "
    "luck, so it is reported as “about equal”.\n"
    "- This is an offline test on historical data. It does not prove that real sales would increase."
)
