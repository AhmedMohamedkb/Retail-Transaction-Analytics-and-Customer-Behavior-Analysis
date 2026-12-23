"""Bought together: the association rules, with filters."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import plot_rule_network_graph, plot_rules_scatter
from website.components.data_loader import filter_association_rules, items_to_text, metric, table
from website.components.findings import report
from website.components.picks import article_tile
from website.components.icons import BASKET, MONEY, RULE, TASTE
from website.components.ui import (fold, caption, chart, heading, hidden_reason, is_outerwear, list_name, n, numbers, page_title, pct, require, section_name, short,
                                   terms, text)

page_title("Bought together", "If a basket has one piece, what else does it often have? FP-Growth in Spark found these rules, first for "
                              "everyone and then inside each customer group.")

c1, c2 = st.columns([1, 1.9], gap="medium")
level_label = c1.segmented_control("Rules between", ["Articles", "Product types"], default="Articles") or "Articles"
level = "category" if level_label == "Product types" else "product"
suffix = "_category" if level == "category" else ""

baskets, rep = metric(f"basket_construction_report{suffix}.json"), report(suffix)
sets = {"Everyone": table(f"global_association_rules{suffix}"), "Each taste group": table(f"taste_association_rules{suffix}"),
        "Each value group (RFM)": table(f"rfm_association_rules{suffix}")}
if not require(baskets, sets["Everyone"]):
    st.stop()
rule_set = c2.segmented_control("Learned from", list(sets), default="Everyone") or "Everyone"
rules = sets[rule_set]
if rules is None or rules.empty:
    text("There are no rules in this set.")
    st.stop()

label = (lambda i: names.get(str(i), f"article #{i}")) if level == "product" else (lambda i: str(i))
look = table("rule_item_lookup")
look = look.assign(product_id=look["product_id"].astype("int64").astype(str)) if look is not None else pd.DataFrame()
names = {r.product_id: list_name(r.product_name, r.aisle) for r in look.itertuples()} if level == "product" and len(look) else {}
if len(look):
    look["hidden"] = [hidden_reason(r.product_group, r.aisle, r.department, r.product_name) for r in look.itertuples()]
raw = {r.product_id: r for r in look.itertuples()}
outer = {r.product_id for r in look.itertuples() if is_outerwear(r.product_group, r.aisle, r.department, r.product_name)} if len(look) else set()
split = lambda s: [p.strip() for p in str(s).split(",") if p.strip()]

heading("Look through the rules")
f1, f2, f3, f4 = st.columns([1.7, 1.4, 1, .8] if rule_set != "Everyone" else [3.1, .01, 1, .8], gap="medium")
group = "All segments"
if rule_set != "Everyone":
    group = f2.selectbox("Group", ["All segments"] + sorted(rules["segment_name"].dropna().astype(str).unique()),
                         format_func=lambda s: "All groups" if s == "All segments" else section_name(s.split(": ", 1)[-1]))
pool = rules if group == "All segments" else rules[rules["segment_name"] == group]
ids = sorted({p for s in pd.concat([pool["antecedent_str"], pool["consequent_str"]]) for p in split(s)}, key=lambda i: label(i).lower())
item = f1.selectbox("Article" if level == "product" else "Product type", [""] + ids, format_func=lambda i: label(i) if i else "Any")
min_conf = f3.slider("Confidence at least", 0, 100, 0, 5, format="%d%%") / 100
min_lift = f4.number_input("Lift at least", min_value=0.0, value=1.0, step=0.5)

found = filter_association_rules(pool, min_confidence=min_conf, min_lift=min_lift, item=item or None, sort_by="confidence", top_n=10**9)
if found.empty:
    text("No rule matches. Lower the limits or choose another item.")
else:
    shown = found.head(300).copy()
    shown["antecedent_text"] = shown["antecedent_str"].map(lambda s: items_to_text(s, level, names))
    shown["consequent_text"] = shown["consequent_str"].map(lambda s: items_to_text(s, level, names))
    shown["rule_text"] = shown["antecedent_text"] + " → " + shown["consequent_text"]
    if level == "product" and item:
        partners = [p for p in dict.fromkeys(p for s in shown["consequent_str"] for p in split(s)) if p != item and p in outer][:6]
        with st.container(horizontal=True, gap=12):                    # a hidden piece has a View / Hide button on its photo
            for i in [item] + partners:
                if i in raw:
                    article_tile(raw[i], "", "rule", show_name=True)
    view = shown.assign(support=shown["support"] * 100, confidence=shown["confidence"] * 100)
    if "segment_name" in view:
        view["segment_name"] = view["segment_name"].astype(str).str.split(": ", n=1).str[-1].map(section_name)
    cols = (["segment_name"] if rule_set != "Everyone" else []) + ["antecedent_text", "consequent_text", "confidence", "lift", "support", "cooccurrence_count"]
    st.dataframe(view[cols], hide_index=True, width="stretch", height=min(430, 38 + 35 * len(view)), column_config={
        "segment_name": "Group", "antecedent_text": st.column_config.TextColumn("If the basket has", width="medium"),
        "consequent_text": st.column_config.TextColumn("it often also has", width="medium"),
        "confidence": st.column_config.NumberColumn("Confidence", format="%.0f%%"),
        "lift": st.column_config.NumberColumn("Lift", format="%.1f×"), "support": st.column_config.NumberColumn("Support", format="%.3f%%"),
        "cooccurrence_count": st.column_config.NumberColumn("Baskets", format="localized")})
    caption(f"{n(len(found))} rules match, most reliable first." + (" The first 300 are shown." if len(found) > 300 else ""))
    with fold("See these rules as charts"):
        a, b = st.columns(2, gap="large")
        with a:
            chart(plot_rules_scatter(shown))
        with b:
            chart(plot_rule_network_graph(shown, top_n=15))

heading("How the rules were made")
numbers([(short(baskets.get("multi_item_baskets")), "training baskets with two or more items", BASKET),
         *[(n(0 if t is None else len(t)), f"rules from {s[0].lower() + s[1:]}", i) for (s, t), i in zip(sets.items(), (RULE, TASTE, MONEY))]])
chosen = rep.get("chosen_settings", {})
if chosen:
    g = chosen.get("global", {})
    low = rep.get("mining_summary", {}).get("global", {}).get("min_cooccurrence_count", "–")
    text(f"We tried several limits on validation baskets and kept the best. Everyone's rules need a support of at least {100 * g.get('min_support', 0):g}% of baskets and a confidence of at least {pct(100 * g.get('min_confidence', 0), 0)}. "
         f"Every rule also needs at least {low} baskets, so a few shoppers cannot create one.")
summary = rep.get("mining_summary", {}).get("taste", []) + rep.get("mining_summary", {}).get("rfm", [])
if summary:
    with fold("Rules found in each group"):
        st.dataframe(pd.DataFrame(summary).assign(segment_name=lambda d: d["segment_name"].astype(str).map(section_name)).reindex(columns=["segment_name", "total_baskets", "effective_min_support", "rules_count"]),
                     hide_index=True, width="stretch", column_config={
                         "segment_name": "Group", "total_baskets": st.column_config.NumberColumn("Baskets", format="localized"),
                         "effective_min_support": st.column_config.NumberColumn("Support limit", format="%.5f"), "rules_count": "Rules"})

terms("""
- **Support**: the share of all baskets that contain both sides of the rule. It shows how common the pair is.
- **Confidence**: of the baskets with the first side, the share that also have the second. Only baskets with two or more articles count. It shows how reliable the rule is.
- **Lift**: how many times more often the two appear together than by chance. Above 1 is a real link.
- **Article**: one product in one colour. **Product type**: a wider group, such as Trousers.
""")
