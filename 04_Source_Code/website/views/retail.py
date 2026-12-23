"""What sells: when people buy, what they buy, baskets, customers and the descriptive statistics."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from website.components.charts import _style, columns, heatmap, line_over_time, ranked_bars
from website.components.data_loader import filter_retail_items, metric, table
from website.components.icons import AGAIN, BASKET, BOUGHT, DATE, PEOPLE
from website.components.ui import (tabs, caption, chart, has_photo, heading, is_outerwear, is_shown_type, list_name, n, numbers, page_title, pct, require, section_name, short,
                                   simple_table, terms, text, tiles)

kpi, behavior = metric("retail_kpi_summary.json"), metric("customer_behavior_summary.json")
by_month, dow_month = table("sales_by_month"), table("orders_by_dow_month")
departments, aisles, products = table("department_performance"), table("aisle_performance"), table("product_performance")
DAYS = {0: "Sunday", 1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday", 5: "Friday", 6: "Saturday"}
has = lambda df: df is not None and not df.empty
month = lambda m: pd.Period(m, "M").strftime("%B %Y")

page_title("What sells", "Two years of H&M purchases, summarised with Spark SQL. A basket is everything one "
                                   "customer bought on one day.")
if kpi:
    numbers([(short(kpi.get("total_items")), "pieces bought", BOUGHT), (f"{kpi.get('avg_basket_items', 0):.1f}", "articles in an average basket", BASKET),
             (pct(kpi.get("online_basket_pct"), 0), "of baskets bought online", "computer"),
             (pct(kpi.get("reorder_rate_pct")), "of articles bought again by the same customer", AGAIN)])

when, what, basket, people, stats_tab = tabs(["When", "What", "Baskets", "Shoppers", "Statistics"])

with when:
    if require(by_month):
        best = by_month.sort_values("baskets", ascending=False).iloc[0]
        heading("Baskets each month", f"{month(best.order_month)} was the busiest month, with {short(best.baskets)} baskets.")
        chart(line_over_time(by_month, "order_month", "baskets", None))
        heading("Money spent each month", "In H&M's own price units, not a real currency.")
        chart(line_over_time(by_month, "order_month", "revenue", None))
    if has(dow_month):
        day = dow_month.groupby("order_dow")["baskets"].sum().sort_values(ascending=False)
        heading("Days of the week", f"{DAYS[int(day.index[0])]} is the busiest day and {DAYS[int(day.index[-1])]} the quietest.")
        chart(heatmap(dow_month, "order_month", "order_dow", "baskets", None, DAYS, x_title=""))

with what:
    if require(departments, products, aisles):
        heading("Best-selling clothes", "The everyday clothes that sold most in two years.")
        top = products.sort_values("units", ascending=False)
        ok = [is_outerwear(r.product_group, r.aisle, r.department, r.product_name) and has_photo(r.article_code, r.product_name) for r in top.itertuples()]
        tiles([(r.article_code, r.product_name, f"{n(r.units)} sold", r.aisle) for r in top[ok].head(6).itertuples()])
        c1, c2 = st.columns(2, gap="large")
        with c1:
            heading("By section")
            chart(ranked_bars(departments.assign(department=departments["department"].map(section_name)), "department", "units", None, top_n=10))
        with c2:
            heading("By type of clothes")
            chart(ranked_bars(aisles[aisles["aisle"].map(is_shown_type)], "aisle", "units", None, top_n=10))
        caption("The list of types leaves out innerwear, nightwear and beachwear. The sections and totals count everything sold.")
        heading("Best sellers in a list", "From the 500 best-selling articles.")
        products, top = top, None
        f1, f2, f3 = st.columns([1, 1.3, .9], gap="medium")
        dept = f1.selectbox("Section", ["All sections"] + sorted(products["department"].dropna().astype(str).unique()), format_func=section_name)
        in_dept = products if dept == "All sections" else products[products["department"] == dept]
        aisle = f2.selectbox("Product type", ["All types"] + sorted(in_dept["aisle"].dropna().astype(str).unique()))
        top_n = f3.slider("How many", 5, 50, 10)
        prod = filter_retail_items(products, department=dept, aisle=aisle, top_n=top_n)
        if not prod.empty:                                             # plain names for the reader
            prod = prod.assign(product_name=[list_name(n_, t_) for n_, t_ in zip(prod["product_name"], prod["aisle"])],
                               department=prod["department"].map(section_name))
        if prod.empty:
            text("No article matches these filters.")
        else:
            st.dataframe(prod[["product_name", "department", "units", "customers", "reorder_rate_pct"]],
                         hide_index=True, width="stretch", column_config={
                             "product_name": st.column_config.TextColumn("Article", width="large"), "department": "Section",
                             "units": st.column_config.NumberColumn("Pieces sold", format="localized"),
                             "customers": st.column_config.NumberColumn("Customers", format="localized"),
                             "reorder_rate_pct": st.column_config.NumberColumn("Bought again", format="%.0f%%")})

with basket:
    sizes, channels, gaps = table("basket_size_distribution"), table("channel_comparison"), table("days_between_orders")
    if has(sizes):
        heading("How many articles are in a basket?", f"{pct(kpi.get('multi_item_order_pct'), 0)} of baskets have two or more, "
                "so most of them show what goes together.")
        chart(columns(sizes, "basket_size", "orders", None, x_title="Articles in the basket (30 means 30 or more)"))
    if has(channels):
        heading("Store or online")
        simple_table(["Bought", "Baskets", "Articles per basket", "Spend per basket", "Bought again"],
                     [[r.channel, n(r.baskets), f"{r.avg_articles:.2f}", f"{r.avg_spend:.4f}", pct(r.reorder_rate_pct)]
                      for r in channels.itertuples()], left=False)
        caption("A customer who bought in a store and online on the same day counts as online. Spend is in H&M's price units.")
    if has(gaps):
        heading("How long until they come back?", f"On average {kpi.get('avg_days_between_orders', 0):.0f} days between two baskets.")
        g = gaps.copy()
        chart(line_over_time(g.sort_values("days_since_prior_order").query("days_since_prior_order < 120"),
                             "days_since_prior_order", "orders", None))
        caption("Days since the previous basket. Gaps of 120 days or more are not drawn.")

with people:
    if require(behavior):
        numbers([(short(behavior.get("active_customers")), "customers", PEOPLE),
                 (f"{behavior.get('avg_orders_per_customer', 0):.1f}", "baskets per customer on average", BASKET),
                 (short(behavior.get("one_time_customers")), "bought on one day only", DATE),
                 (short(behavior.get("customers_20_plus_orders")), "have 20 or more baskets", AGAIN)])
    ages, tiers = table("age_group_performance"), table("customer_activity_distribution")
    if has(ages):
        c1, c2 = st.columns(2, gap="large")
        with c1:
            heading("Customers by age")
            chart(columns(ages, "age_group", "customers", None))
        with c2:
            heading("Spend per basket by age", "In H&M's price units.")
            chart(columns(ages, "age_group", "spend_per_basket", None, value_format=".2f"))
    if has(tiers):
        heading("From one visit to regulars")
        simple_table(["Baskets in two years", "Customers", "Pieces each", "Articles per basket", "Bought again"],
                     [[str(r.activity_tier).split(". ", 1)[-1], n(r.customer_count), f"{r.avg_items:.0f}", f"{r.avg_basket_items:.2f}",
                       pct(r.avg_reorder_rate_pct)] for r in tiers.itertuples()])

with stats_tab:
    stats, corr = table("eda_descriptive_statistics"), table("eda_correlations")
    if require(stats, corr):
        heading("Descriptive statistics", "Computed with Spark on every basket and every customer.")
        level = st.segmented_control("One row per", ["customer", "order"], default="customer",
                                     format_func=lambda s: "Basket" if s == "order" else "Customer") or "customer"
        st.dataframe(stats[stats["level"] == level].drop(columns=["level"]), hide_index=True, width="stretch", column_config={
            "feature": "Feature", "meaning": st.column_config.TextColumn("Meaning", width="medium"),
            "count": st.column_config.NumberColumn("Count", format="localized"),
            **{c: st.column_config.NumberColumn(c.title(), format="%.3f") for c in ("mean", "std", "min", "median", "max", "skewness")},
            "q25": st.column_config.NumberColumn("25%", format="%.3f"), "q75": st.column_config.NumberColumn("75%", format="%.3f")})
        nice = {"items_in_order": "Articles in basket", "units_in_order": "Pieces in basket", "basket_spend": "Basket spend",
                "reordered_share": "Bought-again share", "online": "Online", "order_dow": "Day of week",
                "days_since_prior_order": "Days since last basket", "customer_age": "Age", "orders": "Baskets",
                "items": "Pieces bought", "avg_basket_items": "Avg basket size", "distinct_products": "Different articles",
                "reorder_rate_pct": "Bought-again rate", "online_share_pct": "Online share", "total_spend": "Total spend",
                "avg_days_between_orders": "Days between baskets"}
        c = corr[corr["level"] == level].copy()
        c["feature_a"], c["feature_b"] = c["feature_a"].map(lambda f: nice.get(f, f)), c["feature_b"].map(lambda f: nice.get(f, f))
        feats = list(dict.fromkeys(list(c["feature_a"]) + list(c["feature_b"])))
        m = np.eye(len(feats))
        for r in c.itertuples(index=False):
            i, j = feats.index(r.feature_a), feats.index(r.feature_b)
            m[i, j] = m[j, i] = r.pearson if r.pearson is not None else np.nan
        top = c.dropna(subset=["pearson"]).assign(a=lambda d: d["pearson"].abs()).sort_values("a", ascending=False).iloc[0]
        heading("Which features move together?", f"The strongest link is between {top.feature_a.lower()} and "
                f"{top.feature_b.lower()} (r = {top.pearson:.2f}). Blue: they rise together. Orange: one rises as the other falls.")
        fig = go.Figure(go.Heatmap(z=m, x=feats, y=feats, zmin=-1, zmax=1, xgap=2, ygap=2, showscale=False,
                                   colorscale=[[0, "#e08a2e"], [0.5, "#f4f5f8"], [1, "#274472"]], text=np.round(m, 2),
                                   texttemplate="%{text}", hovertemplate="%{y} and %{x}<br>r = %{z:.3f}<extra></extra>"))
        _style(fig, height=480)
        fig.update_yaxes(autorange="reversed", automargin=True)
        fig.update_xaxes(automargin=True)
        chart(fig)

terms("""
- **Basket**: everything one customer bought on one day.
- **Piece**: one item. The same article bought twice counts as two pieces.
- **Bought again**: the customer had already bought this exact article on an earlier day.
- **Section**: H&M's own division, such as Ladieswear, Divided or Menswear.
- **Price units**: H&M scaled the prices before publishing them, so they are good for comparing amounts, but they are not real money.
""")
