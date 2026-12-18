"""Retail Insights: when people buy, what they buy, how big the baskets are, who the customers are (Spark SQL Gold
tables)."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from website.components.charts import CONFIG, SERIES, columns, heatmap, line_over_time, ranked_bars
from website.components.data_loader import filter_retail_items, metric, table
from website.components.ui import how_to_read, kpis, n, page_header, pct, photo_strip, require, section, short

# Page title and short explanation
page_header(
    "Data",
    "Retail Insights",
    "When people buy, what they buy, how full the baskets are and who the customers are. Every number is computed "
    "with Spark SQL on the clean Silver order lines. A basket = one customer's purchases on one day.",
)

# Read the summary files and the Gold tables made with Spark SQL
kpi = metric("retail_kpi_summary.json")
behavior = metric("customer_behavior_summary.json")
by_month = table("sales_by_month")
dow_month = table("orders_by_dow_month")
departments = table("department_performance")
aisles = table("aisle_performance")
products = table("product_performance")
basket_sizes = table("basket_size_distribution")
channels = table("channel_comparison")
gaps = table("days_between_orders")
tiers = table("customer_activity_distribution")
ages = table("age_group_performance")
DAYS = {0: "Sunday", 1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday", 5: "Friday", 6: "Saturday"}

# Four headline numbers
if kpi:
    kpis([
        ("Pieces bought", short(kpi.get("total_items")), f"in {short(kpi.get('total_orders'))} baskets"),
        ("Articles per basket", f"{kpi.get('avg_basket_items', 0):.2f}",
         f"{pct(kpi.get('multi_item_order_pct'))} of baskets have 2 or more"),
        ("Bought again", pct(kpi.get("reorder_rate_pct")), "article bought before by the same customer"),
        ("Online", pct(kpi.get("online_basket_pct")), "of the baskets were bought online"),
    ])

# ---------------------------------------------------------------- when
section(1, "When do people buy?", f"From {kpi.get('first_day', '')} to {kpi.get('last_day', '')}." if kpi else "")
# Sales per month (seasons, sales periods)
if require(by_month):
    c1, c2 = st.columns(2, gap="large")
    with c1.container(border=True):
        st.plotly_chart(line_over_time(by_month, "order_month", "baskets", "Baskets per month"),
                        use_container_width=True, config=CONFIG)
    with c2.container(border=True):
        st.plotly_chart(line_over_time(by_month, "order_month", "revenue", "Revenue per month (H&M units)",
                                       y_format=",.0f", color=SERIES[2]), use_container_width=True, config=CONFIG)
    top = by_month.sort_values("baskets", ascending=False).head(3)["order_month"].tolist()
    st.caption(f"Busiest months: **{', '.join(top)}**.")
# Heatmap of baskets per day of the week and month
if dow_month is not None and not dow_month.empty:
    with st.container(border=True):
        st.plotly_chart(heatmap(dow_month, "order_month", "order_dow", "baskets", "Baskets per day of the week and month",
                                DAYS), use_container_width=True, config=CONFIG)
    by_day = dow_month.groupby("order_dow")["baskets"].sum().sort_values(ascending=False)
    st.caption(f"Busiest day of the week: **{DAYS.get(int(by_day.index[0]))}**; quietest: "
               f"**{DAYS.get(int(by_day.index[-1]))}**.")
# Chart of the days between baskets
if gaps is not None and not gaps.empty:
    with st.container(border=True):
        st.plotly_chart(columns(gaps, "days_since_prior_order", "orders", "Days since the customer's previous basket",
                                x_title="Days (120 = 120 or more)", color=SERIES[2]), use_container_width=True, config=CONFIG)
    st.caption(f"On average a returning customer comes back after {kpi.get('avg_days_between_orders', 0):.0f} days."
               if kpi else "")

# ---------------------------------------------------------------- what
section(2, "What do they buy?")
# Top sections and product types
if require(departments, products):
    c1, c2 = st.columns(2, gap="large")
    with c1.container(border=True):
        st.plotly_chart(ranked_bars(departments, "department", "units", "Pieces per section", top_n=12),
                        use_container_width=True, config=CONFIG)
    with c2.container(border=True):
        st.plotly_chart(ranked_bars(aisles, "aisle", "units", "Top product types (pieces)", top_n=12, color=SERIES[6]),
                        use_container_width=True, config=CONFIG)

    # The best sellers with their photos, then a table with filters
    st.markdown("**Best-selling articles**")
    top6 = products.sort_values("units", ascending=False).head(6)
    if "article_code" in top6.columns:
        photo_strip([(r.article_code, f"{r.product_name} · {n(r.units)} pieces") for r in top6.itertuples()])
    f1, f2, f3 = st.columns([1, 1.4, 0.8])
    dept = f1.selectbox("Section", ["All sections"] + sorted(products["department"].dropna().astype(str).unique()))
    # the product-type list only shows the types of the chosen section
    in_dept = products if dept == "All sections" else products[products["department"] == dept]
    aisle = f2.selectbox("Product type", ["All types"] + sorted(in_dept["aisle"].dropna().astype(str).unique()))
    top_n = f3.slider("How many", 5, 50, 15)
    # Apply the filters and keep the top N articles
    prod = filter_retail_items(products.sort_values("units", ascending=False),
                               department=None if dept == "All sections" else dept,
                               aisle=None if aisle == "All types" else aisle, top_n=top_n)
    if prod.empty:
        st.info("No article matches these filters.")
    else:
        st.dataframe(
            prod[["product_name", "aisle", "department", "units", "customers", "avg_price", "reorder_rate_pct"]],
            hide_index=True, use_container_width=True,
            column_config={
                "product_name": "Article", "aisle": "Product type", "department": "Section",
                "units": st.column_config.NumberColumn("Pieces sold", format="localized"),
                "customers": st.column_config.NumberColumn("Customers", format="localized"),
                "avg_price": st.column_config.NumberColumn("Avg price (H&M units)", format="%.4f"),
                "reorder_rate_pct": st.column_config.ProgressColumn("Bought again", format="%.0f%%", min_value=0, max_value=100),
            },
        )

# ---------------------------------------------------------------- baskets
section(3, "How full are the baskets, and where are they bought?")
# Basket sizes and store vs online
c1, c2 = st.columns(2, gap="large")
if basket_sizes is not None and not basket_sizes.empty:
    with c1.container(border=True):
        st.plotly_chart(columns(basket_sizes, "basket_size", "orders", "Articles per basket", x_title="Articles (30 = 30+)"),
                        use_container_width=True, config=CONFIG)
if channels is not None and not channels.empty:
    with c2.container(border=True):
        st.markdown("**Store vs online baskets**")
        st.dataframe(channels, hide_index=True, use_container_width=True, column_config={
            "channel": "Channel", "baskets": st.column_config.NumberColumn("Baskets", format="localized"),
            "avg_articles": st.column_config.NumberColumn("Articles per basket", format="%.2f"),
            "avg_spend": st.column_config.NumberColumn("Spend per basket", format="%.4f"),
            "reorder_rate_pct": st.column_config.NumberColumn("Bought again (%)", format="%.1f")})
        st.caption("A customer who bought both in a store and online on the same day counts as online.")
# Bought-again share of every section
if departments is not None and not departments.empty:
    with st.container(border=True):
        d = departments.sort_values("reorder_rate_pct", ascending=False)
        st.plotly_chart(ranked_bars(d, "department", "reorder_rate_pct", "Share of articles bought again, per section (%)",
                                    value_format=".1f", top_n=len(d), keep_order=True, color=SERIES[2]),
                        use_container_width=True, config=CONFIG)

# ---------------------------------------------------------------- customers
section(4, "Customers")
# Headline numbers about customers
if require(behavior):
    kpis([
        ("Customers", short(behavior.get("active_customers")), "with at least one purchase"),
        ("Baskets per customer", f"{behavior.get('avg_orders_per_customer', 0):.1f}",
         f"median {behavior.get('median_orders_per_customer')}"),
        ("One-time customers", short(behavior.get("one_time_customers")), "bought on one day only"),
        ("20+ baskets", short(behavior.get("customers_20_plus_orders")), "very loyal customers"),
    ])
# Customers grouped by how many baskets they have
if tiers is not None and not tiers.empty:
    t = tiers.rename(columns={
        "activity_tier": "Baskets", "customer_count": "Customers", "avg_items": "Avg pieces",
        "total_items": "Total pieces", "total_spend": "Total spend", "avg_basket_items": "Articles per basket",
        "avg_reorder_rate_pct": "Bought again (%)",
    })
    st.dataframe(t, hide_index=True, use_container_width=True,
                 column_config={"Customers": st.column_config.NumberColumn(format="localized"),
                                "Total pieces": st.column_config.NumberColumn(format="localized")})
# Age groups
if ages is not None and not ages.empty:
    c1, c2 = st.columns(2, gap="large")
    with c1.container(border=True):
        st.plotly_chart(columns(ages, "age_group", "customers", "Customers per age group", x_title="Age"),
                        use_container_width=True, config=CONFIG)
    with c2.container(border=True):
        st.plotly_chart(columns(ages, "age_group", "spend_per_basket", "Spend per basket by age group (H&M units)",
                                x_title="Age", value_format=".4f", color=SERIES[2]), use_container_width=True, config=CONFIG)

# ---------------------------------------------------------------- EDA statistics
# Descriptive statistics and correlations computed with Spark
stats, corr = table("eda_descriptive_statistics"), table("eda_correlations")
section(5, "Descriptive statistics and correlations",
        "Computed with Spark on every basket and every customer: the spread of each feature and which features move "
        "together.")
if require(stats, corr):
    # One row per basket or one row per customer
    level = st.segmented_control("Level", ["order", "customer"], default="customer",
                                 format_func=lambda s: "One row per basket" if s == "order" else "One row per customer")
    level = level or "customer"
    # Table of mean, spread and quartiles of each feature
    s = stats[stats["level"] == level].drop(columns=["level"])
    st.dataframe(s, hide_index=True, use_container_width=True, column_config={
        "feature": "Feature", "meaning": st.column_config.TextColumn("Meaning", width="medium"),
        "count": st.column_config.NumberColumn("Count", format="localized"),
        **{c: st.column_config.NumberColumn(c.title() if c != "q25" else "25 %", format="%.3f")
           for c in ("mean", "std", "min", "median", "max", "skewness")},
        "q25": st.column_config.NumberColumn("25 %", format="%.3f"),
        "q75": st.column_config.NumberColumn("75 %", format="%.3f")})
    # Readable names for the chart (the tables keep the column names used in the code)
    nice = {"items_in_order": "Articles in basket", "units_in_order": "Pieces in basket", "basket_spend": "Basket spend",
            "reordered_share": "Bought-again share", "online": "Online", "order_dow": "Day of week",
            "days_since_prior_order": "Days since last basket", "customer_age": "Age", "orders": "Baskets",
            "items": "Pieces bought", "avg_basket_items": "Avg basket size", "distinct_products": "Different articles",
            "reorder_rate_pct": "Bought-again rate", "online_share_pct": "Online share", "total_spend": "Total spend",
            "avg_days_between_orders": "Days between baskets"}
    # The correlation pairs of the chosen level, with readable names
    c = corr[corr["level"] == level].copy()
    c["feature_a"], c["feature_b"] = c["feature_a"].map(lambda f: nice.get(f, f)), c["feature_b"].map(lambda f: nice.get(f, f))
    # List of features, in first-seen order
    feats = list(dict.fromkeys(list(c["feature_a"]) + list(c["feature_b"])))
    import numpy as np
    import plotly.graph_objects as go
    from website.components.charts import _style
    # Square correlation matrix (1 on the diagonal)
    m = np.eye(len(feats))
    for r in c.itertuples(index=False):
        i, j = feats.index(r.feature_a), feats.index(r.feature_b)
        m[i, j] = m[j, i] = r.pearson if r.pearson is not None else np.nan
    # Heatmap: blue = rise together, red = opposite
    fig = go.Figure(go.Heatmap(z=m, x=feats, y=feats, zmin=-1, zmax=1, xgap=2, ygap=2,
                               colorscale=[[0, "#d6604d"], [0.5, "#f2f2ef"], [1, "#2a78d6"]],
                               text=np.round(m, 2), texttemplate="%{text}", colorbar=dict(thickness=10),
                               hovertemplate="%{y} × %{x}<br>r = %{z:.3f}<extra></extra>"))
    _style(fig, height=460, title="Pearson correlation (blue = rise together, red = one rises as the other falls)")
    fig.update_yaxes(autorange="reversed")
    with st.container(border=True):
        st.plotly_chart(fig, use_container_width=True, config=CONFIG)
    # The three strongest correlations as a sentence
    top = c.dropna(subset=["pearson"]).assign(a=lambda d: d["pearson"].abs()).sort_values("a", ascending=False).head(3)
    st.caption("Strongest relationships: " + "; ".join(
        f"{r.feature_a} and {r.feature_b} (r = {r.pearson:+.2f})" for r in top.itertuples()) + ".")

# Help box
how_to_read(
    "- **Basket** = everything one customer bought on one day. **Piece** = one item bought (an article bought twice "
    "counts as 2 pieces).\n"
    "- **Bought again** = the customer had bought this exact article on an earlier day.\n"
    "- **Prices** are scaled by H&M (not a real currency): use them to compare, not as money amounts.\n"
    "- **Section** = H&M's index (Ladieswear, Divided, Menswear, ...); **product type** = Trousers, Dress, Sweater, ..."
)
