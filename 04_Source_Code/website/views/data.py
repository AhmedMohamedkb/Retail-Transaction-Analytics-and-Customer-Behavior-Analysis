"""Data & Cleaning: the files, the cleaning (Bronze -> Silver -> Quarantine -> Gold), Delta Lake checks, limitations."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import CONFIG, SERIES, ranked_bars
from website.components.data_loader import metric
from website.components.ui import (
    AMBER, GREEN, RED, callout, cards, how_to_read, kpis, n, page_header, pct, require, section, short,
)

# Page title and short explanation
page_header(
    "Data",
    "Data & Cleaning",
    "Where the data comes from, what was wrong with it, how it was cleaned with Spark, and how it is stored as Delta Lake tables.",
)

# Read the result files: raw data audit, cleaning report, Delta Lake checks, run summary
audit = metric("dataset_audit_report.json")
quality = metric("data_quality_report.json")
delta = metric("delta_reliability_report.json")
manifest = metric("pipeline_execution_manifest.json")

# ---------------------------------------------------------------- dataset
section(1, "The dataset",
        "Instacart Market Basket Analysis, public on "
        "<a href='https://www.kaggle.com/datasets/psparks/instacart-market-basket-analysis'>Kaggle</a>. "
        "Real online grocery orders of about 200 thousand Instacart customers, in six files.")
# One card per group of files
cards([
    ("order_products (prior + train)", "About <b>33.8 million rows</b>. One row = one product in one order, with its "
     "position in the cart and whether the customer had bought it before (reordered)."),
    ("orders.csv", "About <b>3.4 million orders</b>: customer, order number (1, 2, 3, ... in time order), day of the "
     "week, hour, and days since the previous order."),
    ("products, aisles, departments", "About <b>50 thousand products</b> with readable names, in 134 aisles and "
     "21 departments (produce, dairy eggs, snacks, ...)."),
], cols=3)
st.write("")
# Left: the main columns; right: why this dataset was chosen
left, right = st.columns([1.25, 1], gap="large")
with left:
    st.dataframe(
        pd.DataFrame([
            ("order_id", "orders, order_products", "One order = one real basket"),
            ("user_id", "orders", "Customer ID"),
            ("order_number", "orders", "1st, 2nd, 3rd ... order of that customer (time order)"),
            ("order_dow / order_hour_of_day", "orders", "Day of the week (0-6) and hour (0-23)"),
            ("days_since_prior_order", "orders", "Days since the previous order (empty for the first order; max 30)"),
            ("product_id, add_to_cart_order", "order_products", "Which product, and in what position it was added"),
            ("reordered", "order_products", "1 = the customer had bought this product before"),
            ("aisle / department", "aisles, departments", "fresh fruits, yogurt ... / produce, dairy eggs ..."),
        ], columns=["Column", "File", "Meaning"]),
        hide_index=True, use_container_width=True,
    )
with right:
    cards([
        ("Why this dataset?", "It is <b>large</b> (needs Spark), every basket is a <b>real order</b> with about "
         "<b>10 products</b> (ideal for “bought together” rules), the products are <b>easy to understand</b> "
         "(Banana, Whole Milk), and every customer's orders are numbered in time, so we can learn on earlier orders "
         "and test on the last one."),
    ], cols=1)
    # How many orders went to training and to the test
    split = manifest.get("chronological_split", {})
    if split:
        st.write("")
        kpis([
            ("Training orders", short(split.get("train_orders")), "earlier orders of each customer"),
            ("Test orders", short(split.get("test_orders")), "each customer's last order"),
        ], cols=2)

# ---------------------------------------------------------------- audit
section(2, "What the raw data looks like", "Checked on the Bronze tables, before any cleaning.")
# Only draw this part when the audit exists
if require(audit):
    it, od, b = audit.get("order_items", {}), audit.get("orders", {}), audit.get("basket_suitability", {})
    # Size of the raw data
    kpis([
        ("Raw order items", short(it.get("rows")), f"{short(it.get('distinct_products'))} different products"),
        ("Orders", short(od.get("rows")), f"{short(od.get('customers'))} customers"),
        ("Orders with 2+ products", pct(b.get("multi_item_share_pct")), f"{b.get('avg_items', 0):.1f} products on average"),
        ("Reordered items", pct(it.get("reorder_rate_pct")), "bought before by the same customer"),
    ])
    # Instacart's own prior/train/test labels
    sets = od.get("eval_sets", {})
    if sets:
        st.caption("Instacart's own split of the orders: " + ", ".join(f"**{k}** {n(v)}" for k, v in sets.items())
                   + ". “test” orders have no products (they were Kaggle's hidden answers), so they are not used.")
    # Chart of the columns that have missing values
    miss = audit.get("missing_value_percentages", {})
    mdf = pd.DataFrame([(k, v) for k, v in miss.items() if v > 0], columns=["Column", "Missing (%)"])
    with st.container(border=True):
        if not mdf.empty:
            st.plotly_chart(ranked_bars(mdf, "Column", "Missing (%)", "Missing values (% of rows in each file)",
                                        value_format=".1f", color=SERIES[3], top_n=len(mdf)),
                            use_container_width=True, config=CONFIG)
            st.caption(od.get("days_since_prior_note", ""))
        else:
            st.write("No missing values.")

# ---------------------------------------------------------------- cleaning
section(3, "Cleaning: from raw rows to clean order items",
        "Every raw order item ends up in exactly one place: kept as a clean Silver row, or moved to Quarantine with a reason.")
# Only draw this part when the cleaning report exists
if require(quality):
    # Row counts before and after cleaning
    raw = int(quality.get("original_bronze_row_count", 0))
    rej = int(quality.get("rejected_quarantine_row_count", 0))
    clean = int(quality.get("clean_silver_row_count", 0))
    tables = quality.get("silver_tables", {})
    kpis([
        ("Raw rows (Bronze)", short(raw), f"{n(raw)} rows, exact copy of the CSV files"),
        ("Rejected (Quarantine)", short(rej) if rej else "0", f"{n(rej)} rows ({pct(100 * rej / max(raw, 1), 3)}) kept aside", RED),
        ("Clean rows (Silver)", short(clean), f"{n(clean)} rows ({pct(quality.get('retention_rate_pct'), 2)})", GREEN),
        ("Clean orders", short(tables.get("baskets")), f"{short(tables.get('customers'))} customers"),
    ])
    # Check that raw rows = clean rows + rejected rows
    ok = quality.get("reconciliation_passed")
    callout(f"{'✔' if ok else '✖'} <b>Row check {'passed' if ok else 'FAILED'}:</b> {n(raw)} raw = {n(clean)} clean + "
            f"{n(rej)} rejected. No row is lost without a reason.", "good" if ok else "warn")

    # Left: why rows were rejected; right: what was checked and kept
    c1, c2 = st.columns(2, gap="large")
    with c1.container(border=True):
        st.markdown("**Why rows were rejected**")
        reasons = quality.get("rejection_reasons_breakdown", {})
        if reasons:
            st.dataframe(pd.DataFrame(sorted(reasons.items(), key=lambda kv: -kv[1]), columns=["Reason", "Rows"]),
                         hide_index=True, use_container_width=True)
        else:
            st.write("No rows were rejected: the Instacart data is already very clean. The checks still run every time.")
    with c2.container(border=True):
        fv = quality.get("filled_values", {})
        st.markdown("**Checked and kept**")
        st.markdown(
            f"- **{n(quality.get('orders_rejected_count'))}** invalid orders (day, hour or gap out of range).\n"
            f"- **{n(fv.get('products_in_department_missing'))}** products are in Instacart's own department "
            "`missing`; they are kept as a real category.\n"
            f"- **{n(fv.get('organic_products'))}** products are organic (the name contains “Organic”).\n"
            "- An empty “days since prior order” only means the customer's first order; it is kept."
        )

# ---------------------------------------------------------------- lakehouse
section(4, "Storage: the Lakehouse (Bronze → Silver → Gold)",
        "The Medallion architecture from Lab 6. Every layer is a Delta Lake table: Parquet files plus a transaction log.")
# One card per storage layer
cards([
    ("Bronze", "The raw files as text, plus file name and load time. The two order-product files become one table.", "#a0703c"),
    ("Silver", "Typed and checked. Each order item carries its order (customer, day, hour) and product (name, aisle, "
     "department, organic). Split into one folder per day of the week.", "#8a8f98"),
    ("Quarantine", "Every rejected order item with the reason. Nothing is deleted silently.", RED),
    ("Gold", "Small summary tables (orders by hour, departments, products, segments, rules) used by this website.", AMBER),
], cols=4)

st.write("")
with st.container(border=True):
    st.markdown("**Delta Lake reliability checks**")
    # Table of the four Delta Lake checks and their results
    if delta.get("delta_enabled"):
        se, ev, tt = delta.get("schema_enforcement", {}), delta.get("schema_evolution", {}), delta.get("time_travel_and_restore", {})
        st.dataframe(pd.DataFrame([
            ("Schema enforcement", "Append rows that have an unexpected extra column",
             "✔ Rejected" if se.get("append_with_extra_column_rejected") else "✖ Accepted"),
            ("Schema evolution", "The same append, explicitly allowed (mergeSchema)",
             f"✔ Column added ({n(ev.get('rows_after_append'))} rows)" if ev.get("append_with_mergeSchema_succeeded") else "✖ Failed"),
            ("Time travel", f"Delete every produce item by mistake ({n(tt.get('rows_after_mistaken_delete'))} rows left), "
                            f"then read version {tt.get('version_before_mistake')}",
             f"✔ {n(tt.get('rows_read_with_versionAsOf'))} rows visible again"),
            ("Restore", "Restore the table to the version before the mistake",
             f"✔ All {n(tt.get('rows_after_restore'))} rows back" if tt.get("restore_recovered_all_rows") else "✖ Not restored"),
        ], columns=["Feature", "What we tried", "Result"]), hide_index=True, use_container_width=True)
        st.caption("Run on a small copy of the Silver order items, so the real tables are never changed.")
    else:
        st.info("Delta Lake checks were not run in this output (tables were stored as plain Parquet).")

# ---------------------------------------------------------------- limitations
section(5, "Limitations of the data")
# What the data does not have
cards([
    ("No prices", "Instacart did not publish prices, so customer value is measured in items, not money "
     "(the M of RFM = number of items)."),
    ("No calendar dates", "Only the order of each customer's orders, the day of the week (0-6, names not given) and "
     "the gap in days (capped at 30). The test is each customer's last order."),
    ("Anonymous customers", "No age or location. New customers are simulated by holding 10% of customers out of "
     "training completely."),
], cols=3)

# Help box
how_to_read(
    "- **Bronze / Silver / Gold** are the storage layers of the Medallion architecture (Lab 6).\n"
    "- **Delta Lake** adds safety on top of Parquet files: it blocks writes with the wrong columns and keeps old "
    "versions, so mistakes can be undone (time travel and restore).\n"
    "- **Quarantine** keeps rejected rows instead of deleting them, so every removed row can be explained.",
    title="Terms used on this page",
)
