"""Retail Insights: when people order, what they buy, how big the baskets are, and what they reorder (Spark SQL Gold tables)."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from website.components.charts import CONFIG, SERIES, columns, heatmap, ranked_bars
from website.components.data_loader import filter_retail_items, metric, table
from website.components.ui import how_to_read, kpis, n, page_header, pct, require, section, short

# Page title and short explanation
page_header(
    "Data",
    "Retail Insights",
    "When people order, what they buy, how full the baskets are and what they buy again. Every number is computed "
    "with Spark SQL on the clean Silver order items. One item = one product in one order.",
)

# Read the summary files and the Gold tables made with Spark SQL
kpi = metric("retail_kpi_summary.json")
behavior = metric("customer_behavior_summary.json")
dow_hour = table("orders_by_dow_hour")
departments = table("department_performance")
aisles = table("aisle_performance")
products = table("product_performance")
basket_sizes = table("basket_size_distribution")
cart = table("cart_position_reorder")
gaps = table("days_between_orders")
tiers = table("customer_activity_distribution")

# Four headline numbers
if kpi:
    kpis([
        ("Items ordered", short(kpi.get("total_items")), f"in {short(kpi.get('total_orders'))} orders"),
        ("Items per order", f"{kpi.get('avg_basket_items', 0):.1f}", f"median {kpi.get('median_basket_items')}"),
        ("Reordered items", pct(kpi.get("reorder_rate_pct")), "bought by the same customer before"),
        ("Organic items", pct(kpi.get("organic_items_share_pct")), "product name contains “Organic”"),
    ])

# ---------------------------------------------------------------- when
section(1, "When do people order?")
# Heatmap of orders per day and hour, and the busiest times as a sentence
if require(dow_hour):
    with st.container(border=True):
        st.plotly_chart(heatmap(dow_hour, "order_hour_of_day", "order_dow", "orders",
                                "Orders per day of the week and hour", {d: f"Day {d}" for d in range(7)}),
                        use_container_width=True, config=CONFIG)
    # Total orders per day and per hour
    by_day = dow_hour.groupby("order_dow")["orders"].sum()
    by_hour = dow_hour.groupby("order_hour_of_day")["orders"].sum()
    top_days = by_day.sort_values(ascending=False).index[:2].tolist()
    st.caption(f"Busiest days: **{int(top_days[0])}** and **{int(top_days[-1])}**; busiest hour: **{int(by_hour.idxmax())}:00**. "
               "Instacart does not say which weekday is day 0.")
# Chart of the days between orders
if gaps is not None and not gaps.empty:
    with st.container(border=True):
        st.plotly_chart(columns(gaps, "days_since_prior_order", "orders", "Days since the customer's previous order",
                                x_title="Days (30 = 30 or more)", color=SERIES[2]), use_container_width=True, config=CONFIG)
    top_gaps = gaps.sort_values("orders", ascending=False)["days_since_prior_order"].head(2).astype(int).tolist()
    st.caption(f"Most common gaps: **{top_gaps[0]}** and **{top_gaps[-1]}** days. Instacart counts every gap longer than "
               "30 days as 30.")

# ---------------------------------------------------------------- what
section(2, "What do they buy?")
# Top departments and aisles
if require(departments, products):
    c1, c2 = st.columns(2, gap="large")
    with c1.container(border=True):
        st.plotly_chart(ranked_bars(departments, "department", "items", "Items per department", top_n=12),
                        use_container_width=True, config=CONFIG)
    with c2.container(border=True):
        st.plotly_chart(ranked_bars(aisles, "aisle", "items", "Top aisles (items)", top_n=12, color=SERIES[6]),
                        use_container_width=True, config=CONFIG)

    # Table of the most ordered products with department and aisle filters
    st.markdown("**Most ordered products**")
    f1, f2, f3 = st.columns([1, 1.4, 0.8])
    dept = f1.selectbox("Department", ["All departments"] + sorted(products["department"].dropna().astype(str).unique()))
    # the aisle list only shows the aisles of the chosen department
    in_dept = products if dept == "All departments" else products[products["department"] == dept]
    aisle = f2.selectbox("Aisle", ["All aisles"] + sorted(in_dept["aisle"].dropna().astype(str).unique()))
    top_n = f3.slider("How many", 5, 50, 15)
    # Apply the filters and keep the top N products
    prod = filter_retail_items(products.sort_values("items", ascending=False), department=dept, aisle=aisle, top_n=top_n)
    if prod.empty:
        st.info("No product matches these filters.")
    else:
        st.dataframe(
            prod[["product_name", "aisle", "department", "items", "customers", "reorder_rate_pct"]],
            hide_index=True, use_container_width=True,
            column_config={
                "product_name": "Product", "aisle": "Aisle", "department": "Department",
                "items": st.column_config.NumberColumn("Times ordered", format="localized"),
                "customers": st.column_config.NumberColumn("Customers", format="localized"),
                "reorder_rate_pct": st.column_config.ProgressColumn("Reordered", format="%.0f%%", min_value=0, max_value=100),
            },
        )

# ---------------------------------------------------------------- baskets
section(3, "How full are the baskets, and what is bought again?")
# Basket sizes and reorder share by cart position
c1, c2 = st.columns(2, gap="large")
if basket_sizes is not None and not basket_sizes.empty:
    with c1.container(border=True):
        st.plotly_chart(columns(basket_sizes, "basket_size", "orders", "Products per order", x_title="Products (50 = 50+)"),
                        use_container_width=True, config=CONFIG)
if cart is not None and not cart.empty:
    with c2.container(border=True):
        st.plotly_chart(columns(cart, "cart_position", "reorder_rate_pct", "Reordered share by position in the cart",
                                x_title="Position in the cart (30 = 30+)", value_format=".0f", suffix="%",
                                color=SERIES[2]), use_container_width=True, config=CONFIG)
# Compare the first cart position with position 10 or later
if cart is not None and not cart.empty:
    c = cart.set_index("cart_position")["reorder_rate_pct"]
    first, later = float(c.get(1, 0)), float(c[c.index >= 10].mean()) if (c.index >= 10).any() else float("nan")
    if later == later:
        st.caption(f"Items put in the cart first are reordered {first:.0f}% of the time, items at position 10 or later "
                   f"{later:.0f}%.")
# Reordered share of every department
if departments is not None and not departments.empty:
    with st.container(border=True):
        d = departments.sort_values("reorder_rate_pct", ascending=False)
        st.plotly_chart(ranked_bars(d, "department", "reorder_rate_pct", "Reordered share per department (%)",
                                    value_format=".0f", top_n=len(d), keep_order=True, color=SERIES[2]),
                        use_container_width=True, config=CONFIG)

# ---------------------------------------------------------------- customers
section(4, "Customers")
# Headline numbers about customers
if require(behavior):
    kpis([
        ("Customers", short(behavior.get("active_customers")), "with at least one order"),
        ("Orders per customer", f"{behavior.get('avg_orders_per_customer', 0):.1f}",
         f"median {behavior.get('median_orders_per_customer')}"),
        ("Items per customer", f"{behavior.get('avg_items_per_customer', 0):.0f}", "over all their orders"),
        ("20+ orders", short(behavior.get("customers_20_plus_orders")), "very loyal customers"),
    ])
# Customers grouped by how many orders they placed
if tiers is not None and not tiers.empty:
    t = tiers.rename(columns={
        "activity_tier": "Orders", "customer_count": "Customers", "avg_items": "Avg items",
        "total_items": "Total items", "avg_basket_items": "Items per order", "avg_reorder_rate_pct": "Reordered (%)",
    })
    st.dataframe(t, hide_index=True, use_container_width=True,
                 column_config={"Customers": st.column_config.NumberColumn(format="localized"),
                                "Total items": st.column_config.NumberColumn(format="localized")})

# ---------------------------------------------------------------- EDA statistics
# Descriptive statistics and correlations computed with Spark
stats, corr = table("eda_descriptive_statistics"), table("eda_correlations")
section(5, "Descriptive statistics and correlations",
        "Computed with Spark on every order and every customer: the spread of each feature and which features move "
        "together.")
if require(stats, corr):
    # One row per order or one row per customer
    level = st.segmented_control("Level", ["order", "customer"], default="customer",
                                 format_func=lambda s: "One row per order" if s == "order" else "One row per customer")
    level = level or "customer"
    # Table of mean, spread and quartiles of each feature
    s = stats[stats["level"] == level].drop(columns=["level"])
    st.dataframe(s, hide_index=True, use_container_width=True, column_config={
        "feature": "Feature", "meaning": st.column_config.TextColumn("Meaning", width="medium"),
        "count": st.column_config.NumberColumn("Count", format="localized"),
        **{c: st.column_config.NumberColumn(c.title() if c != "q25" else "25 %", format="%.2f")
           for c in ("mean", "std", "min", "median", "max", "skewness")},
        "q25": st.column_config.NumberColumn("25 %", format="%.2f"),
        "q75": st.column_config.NumberColumn("75 %", format="%.2f")})
    # Readable names for the chart (the tables keep the column names used in the code)
    nice = {"items_in_order": "Products in order", "reordered_share": "Reordered share", "order_hour_of_day": "Hour",
            "order_dow": "Day of week", "days_since_prior_order": "Days since last order", "orders": "Orders",
            "items": "Items bought", "avg_basket_items": "Avg basket size", "distinct_products": "Different products",
            "reorder_rate_pct": "Reorder rate", "organic_share_pct": "Organic share",
            "avg_days_between_orders": "Days between orders"}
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
    _style(fig, height=420, title="Pearson correlation (blue = rise together, red = one rises as the other falls)")
    fig.update_yaxes(autorange="reversed")
    with st.container(border=True):
        st.plotly_chart(fig, use_container_width=True, config=CONFIG)
    # The three strongest correlations as a sentence
    top = c.dropna(subset=["pearson"]).assign(a=lambda d: d["pearson"].abs()).sort_values("a", ascending=False).head(3)
    st.caption("Strongest relationships: " + "; ".join(
        f"{r.feature_a} and {r.feature_b} (r = {r.pearson:+.2f})" for r in top.itertuples()) + ".")

# Help box
how_to_read(
    "- **Item** = one product in one order. Instacart has no quantity and no prices, so volumes are counted in items.\n"
    "- **Reordered** = the customer had bought this product in an earlier order.\n"
    "- **Day of week** is a number 0–6; Instacart did not publish which number is which weekday.\n"
    f"- On average a customer waits {kpi.get('avg_days_between_orders', 0):.1f} days between orders." if kpi else ""
)
