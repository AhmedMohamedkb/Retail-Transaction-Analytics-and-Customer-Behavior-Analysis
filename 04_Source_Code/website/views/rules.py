"""Bought Together: FP-Growth rules (Spark MLlib), global and per segment, learned on the training baskets."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import CONFIG, plot_rule_network_graph, plot_rules_scatter
from website.components.data_loader import filter_association_rules, item_name_map, items_to_text, metric, table
from website.components.findings import report
from website.components.ui import (
    callout, cards, how_to_read, kpis, n, page_header, pct, photo_strip, require, section, short,
)

# Page title and short explanation
page_header(
    "Models",
    "Bought Together",
    "Which items are bought <b>in the same basket</b>? Spark MLlib FP-Growth finds rules like "
    "<i>“customers who buy A also buy B”</i>, once for all buyers (global) and once inside each customer segment "
    "(RFM segments and taste segments).",
)

# What support, confidence and lift mean
cards([
    ("Support", "% of all baskets that contain both A and B. <i>How common is it?</i>"),
    ("Confidence", "Of the baskets with A, the % that also have B. <i>How reliable is it?</i>"),
    ("Lift", "How many times more often A and B appear together than by chance. Above 1 = a real link."),
], cols=3)
st.write("")

# The visitor chooses articles or product types
level_label = st.segmented_control("Item level", ["Articles", "Product types"], default="Articles",
                                   help="An article is one product in one colour (e.g. a black strap top). Product "
                                        "types (Trousers, Sweater, ...) group articles, so they repeat more.")
level = "category" if level_label == "Product types" else "product"
suffix = "_category" if level == "category" else ""

# Read the basket report and the three rule tables of the chosen level
baskets = metric(f"basket_construction_report{suffix}.json")
global_rules = table(f"global_association_rules{suffix}")
rfm_rules = table(f"rfm_association_rules{suffix}")
taste_rules = table(f"taste_association_rules{suffix}")
rep = report(suffix)

section(1, "Baskets and rules", "A basket = one customer's purchases on one day. Only baskets with 2 or more items "
        "can show what is bought together. Rules are learned on training baskets only.")
# Only draw this part when the results exist
if require(baskets, global_rules):
    # How many baskets and rules there are
    kpis([
        ("Baskets (training)", short(baskets.get("total_baskets")), "training baskets"),
        ("Baskets with 2+ items", short(baskets.get("multi_item_baskets")),
         f"{pct(baskets.get('multi_item_share_pct'))} of all baskets"),
        ("Global rules", n(len(global_rules)), "mined on all training baskets"),
        ("RFM-segment rules", n(0 if rfm_rules is None else len(rfm_rules)), "mined inside each RFM segment"),
        ("Taste-segment rules", n(0 if taste_rules is None else len(taste_rules)), "mined inside each taste segment"),
    ])
    # The thresholds chosen on the validation orders, written as a sentence
    chosen = rep.get("chosen_settings", {})
    if chosen:
        g, r, t = chosen.get("global", {}), chosen.get("rfm", {}), chosen.get("taste", {})
        callout(
            f"<b>Thresholds were not picked by hand.</b> They were tuned on each customer's last training basket (see Main Experiment): "
            f"global rules use min support {g.get('min_support')} and min confidence {g.get('min_confidence')}; "
            f"RFM-segment rules {r.get('min_support')} and {r.get('min_confidence')}; "
            f"taste-segment rules {t.get('min_support')} and {t.get('min_confidence')}. "
            f"Every rule must also appear in at least {rep.get('mining_summary', {}).get('global', {}).get('min_cooccurrence_count', '–')} baskets.",
            "info",
        )

    # article id -> article name (product types already have names)
    names = item_name_map() if level == "product" else {}

    def prepare(df: pd.DataFrame) -> pd.DataFrame:
        """Add readable article names to a rules table."""
        if df is None or df.empty:
            return pd.DataFrame()
        out = df.copy()
        out["antecedent_text"] = out["antecedent_str"].map(lambda s: items_to_text(s, level, names))
        out["consequent_text"] = out["consequent_str"].map(lambda s: items_to_text(s, level, names))
        out["rule_text"] = out["antecedent_text"] + "  →  " + out["consequent_text"]
        return out

    # All three rule sets in one table, with the set each rule comes from
    all_rules = pd.concat([prepare(global_rules).assign(rule_set="Global (all buyers)"),
                           prepare(taste_rules).assign(rule_set="Per taste segment"),
                           prepare(rfm_rules).assign(rule_set="Per RFM segment")], ignore_index=True)

    # ------------------------------------------------------------ explorer
    section(2, "Explore the rules")
    # Filters: rule set, segment, minimum confidence, minimum lift, article
    f1, f2 = st.columns(2)
    f3, f4, f5 = st.columns([1, 1, 2])
    rule_set = f1.selectbox("Rule set", ["Global (all buyers)", "Per taste segment", "Per RFM segment"])
    # Segment filter only makes sense for segment rules
    per_segment = rule_set != "Global (all buyers)"
    subset = all_rules[all_rules["rule_set"] == rule_set]
    seg_options = (["All segments"] + sorted(subset["segment_name"].dropna().astype(str).unique().tolist())
                   if per_segment else ["All segments"])
    segment = f2.selectbox("Customer segment", seg_options, disabled=not per_segment)
    # Minimum confidence and minimum lift chosen by the visitor
    min_conf = f3.slider("Min confidence", 0.0, 1.0, 0.0, 0.05)
    min_lift = f4.number_input("Min lift", min_value=0.0, value=1.0, step=0.5)
    # Only the articles / product types that appear in this rule set can be chosen, so every choice has rules
    seg_rules = subset if segment == "All segments" else subset[subset["segment_name"] == segment]
    ids = sorted({p.strip() for s in pd.concat([seg_rules["antecedent_str"], seg_rules["consequent_str"]])
                  for p in str(s).split(",") if p.strip()})
    # Readable names for the item list, sorted A to Z
    label = (lambda i: names.get(i, f"article #{i}")) if level == "product" else (lambda i: i)
    by_label = dict(sorted(((label(i), i) for i in ids), key=lambda kv: kv[0].lower()))
    pick = f5.selectbox("Article" if level == "product" else "Product type", ["Any"] + list(by_label),
                        help="Show only the rules that contain this item (on either side). Type to jump in the list.")
    # The id (or product-type name) of the chosen item, or no filter
    item = None if pick == "Any" else by_label[pick]

    # The 300 most reliable rules that pass the filters
    shown = filter_association_rules(subset, segment_name=segment, min_confidence=min_conf, min_lift=min_lift,
                                     item=item, sort_by="confidence", top_n=300)
    # No rule passes the filters
    if shown.empty:
        st.info("No rule matches these filters. Lower the minimum confidence / lift or choose another item.")
    else:
        # Photos: the chosen article and the articles its strongest rules lead to
        if level == "product" and item is not None:
            lookup = table("rule_item_lookup")
            if lookup is not None and "article_code" in lookup.columns:
                code = dict(zip(lookup["product_id"].astype(str), lookup["article_code"]))
                partners = [c for c in shown["consequent_str"].astype(str).str.split(",").str[0].str.strip()
                            if c != str(item)]
                strip = [str(item)] + list(dict.fromkeys(partners))[:5]
                photo_strip([(code.get(i), ("Chosen: " if i == str(item) else "→ ") + names.get(i, i)) for i in strip])
        # Columns of the rules table (support and confidence shown in %)
        cols = ["antecedent_text", "consequent_text", "cooccurrence_count", "support", "confidence", "lift"]
        if per_segment:
            cols = ["segment_name"] + cols
        view = shown[cols].assign(support=shown["support"] * 100, confidence=shown["confidence"] * 100)
        st.dataframe(
            view, hide_index=True, use_container_width=True, height=min(430, 38 + 35 * len(view)),
            column_config={
                "segment_name": "Segment",
                "antecedent_text": st.column_config.TextColumn("If the basket has …", width="medium"),
                "consequent_text": st.column_config.TextColumn("… it often also has", width="medium"),
                "cooccurrence_count": st.column_config.NumberColumn("Baskets with both", format="%d"),
                "support": st.column_config.NumberColumn("Support", format="%.3f%%"),
                "confidence": st.column_config.ProgressColumn("Confidence", format="%.0f%%", min_value=0, max_value=100),
                "lift": st.column_config.NumberColumn("Lift", format="%.1f×"),
            },
        )
        # how many rules match in total (the table shows at most 300)
        total = len(filter_association_rules(subset, segment_name=segment, min_confidence=min_conf,
                                             min_lift=min_lift, item=item, top_n=10**9))
        st.caption(f"{n(total)} rules match; " + (f"the {len(shown)} most reliable are shown" if total > len(shown)
                                                  else "all shown") + " (highest confidence first).")
        # Two charts: support vs confidence, and a network of the strongest rules
        left, right = st.columns(2, gap="large")
        with left.container(border=True):
            st.plotly_chart(plot_rules_scatter(shown), use_container_width=True, config=CONFIG)
        with right.container(border=True):
            st.plotly_chart(plot_rule_network_graph(shown, top_n=15), use_container_width=True, config=CONFIG)

    # How many rules were found in each segment (hidden until clicked)
    seg_summary = rep.get("mining_summary", {}).get("taste", []) + rep.get("mining_summary", {}).get("rfm", [])
    if seg_summary:
        with st.expander("Rules found in each segment"):
            st.dataframe(
                pd.DataFrame(seg_summary).reindex(columns=["segment_name", "total_baskets", "effective_min_support",
                                                           "rules_count", "status"]),
                hide_index=True, use_container_width=True,
                column_config={"segment_name": "Segment", "total_baskets": "Baskets (2+ items)",
                               "effective_min_support": st.column_config.NumberColumn("Min support used", format="%.5f"),
                               "rules_count": "Rules", "status": "Status"},
            )
            st.caption("Segments with too few baskets would be skipped, because rules from tiny samples are unreliable.")

# Help box
how_to_read(
    "- A **basket** = everything one customer bought on one day.\n"
    "- Articles are very specific (one product in one colour), so each article pair is rarer. Product types repeat "
    "much more, which is why the experiment is run at both levels.\n"
    "- High lift with very low support can be luck. That is why every rule must appear in a minimum number of baskets."
)
