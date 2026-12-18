"""Data & Cleaning: the files, the cleaning (Bronze -> Silver -> Quarantine -> Gold), the photos, Delta Lake checks,
limitations."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import CONFIG, SERIES, ranked_bars
from website.components.data_loader import metric, table
from website.components.ui import (
    AMBER, GREEN, RED, callout, cards, how_to_read, kpis, n, page_header, pct, require, section, short,
)

# Page title and short explanation
page_header(
    "Data",
    "Data & Cleaning",
    "Where the data comes from, what was wrong with it, how it was cleaned with Spark, how the product photos were "
    "checked, and how everything is stored as Delta Lake tables.",
)

# Read the result files: raw data audit, cleaning report, photo report, Delta Lake checks, run summary
audit = metric("dataset_audit_report.json")
quality = metric("data_quality_report.json")
images = metric("image_quality_report.json")
delta = metric("delta_reliability_report.json")
manifest = metric("pipeline_execution_manifest.json")

# ---------------------------------------------------------------- dataset
section(1, "The dataset",
        "H&M Personalized Fashion Recommendations, the public data of an H&M competition on "
        "<a href='https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data'>Kaggle</a>: "
        "<b>34.56 GB</b> of real purchases, articles, customers and product photos.")
# One card per file
cards([
    ("transactions_train.csv", "About <b>31.8 million rows</b> (Sep 2018 – Sep 2020). One row = one piece bought: "
     "date, customer, article, price and sales channel (store or online)."),
    ("articles.csv", "<b>105,542 articles</b> with a name, product type (Trousers, Dress, ...), section (Ladieswear, "
     "Menswear, ...), colour and a description."),
    ("customers.csv", "About <b>1.37 million customers</b> with age, club member status and fashion news settings."),
    ("images/", "About <b>105,000 product photos</b> (JPEG), most of the 34.56 GB. Every one is read by Spark."),
], cols=4)
st.write("")
# Left: the main columns; right: why this dataset was chosen
left, right = st.columns([1.25, 1], gap="large")
with left:
    st.dataframe(
        pd.DataFrame([
            ("t_dat", "transactions", "Day of the purchase (no time of day)"),
            ("customer_id", "transactions, customers", "Customer ID (64 hexadecimal characters)"),
            ("article_id", "transactions, articles", "Article = one product in one colour (10 digits)"),
            ("price", "transactions", "Price of the piece, scaled by H&M (not a real currency)"),
            ("sales_channel_id", "transactions", "1 = store, 2 = online"),
            ("product_type_name / index_name", "articles", "Trousers, Sweater, ... / Ladieswear, Divided, Sport, ..."),
            ("age", "customers", "Age of the customer (empty for some)"),
        ], columns=["Column", "File", "Meaning"]),
        hide_index=True, use_container_width=True,
    )
with right:
    cards([
        ("Why this dataset?", "It is <b>large</b> (34.56 GB: needs Spark), it is <b>real</b> H&M data, customers "
         "<b>come back</b> many times over two years (so we can learn on earlier baskets and test on the last one), "
         "a day of shopping often holds <b>several articles</b> (good for “bought together” rules), and it has "
         "<b>prices, dates, ages and photos</b>."),
    ], cols=1)
    # How many baskets went to training and to the test
    split = manifest.get("chronological_split", {})
    if split:
        st.write("")
        kpis([
            ("Training baskets", short(split.get("train_orders")), "earlier baskets of each customer"),
            ("Test baskets", short(split.get("test_orders")), "each customer's last basket"),
        ], cols=2)

# ---------------------------------------------------------------- audit
section(2, "What the raw data looks like", "Checked on the Bronze tables, before any cleaning.")
# Only draw this part when the audit exists
if require(audit):
    tx, b = audit.get("transactions", {}), audit.get("basket_suitability", {})
    size_gb = (audit.get("raw_size_mb") or 0) / 1024
    # Size of the raw data
    kpis([
        ("Raw purchase rows", short(tx.get("rows")), f"{short(tx.get('articles_bought'))} different articles"),
        ("Customers", short(tx.get("customers")),
         f"{short(b.get('customers_with_2_plus_baskets'))} came back on another day"),
        ("Baskets with 2+ articles", pct(b.get("multi_item_share_pct")),
         f"{b.get('avg_items', 0):.2f} articles per basket on average"),
        ("Data on disk", f"{size_gb:.2f} GB" if size_gb else "–",
         f"CSV {(audit.get('csv_size_mb') or 0) / 1024:.2f} GB + photos {(audit.get('images_size_mb') or 0) / 1024:.2f} GB"),
    ])
    st.caption(f"Purchases from **{tx.get('first_day')}** to **{tx.get('last_day')}**; "
               f"{pct(tx.get('online_share_pct'))} of the rows were bought online. "
               f"{n(tx.get('repeated_rows_same_day_article'))} rows repeat the same customer, day and article: "
               "H&M writes one row per piece, so these are extra pieces of the same purchase (merged into a quantity).")
    # Chart of the columns that have missing values
    miss = audit.get("missing_value_percentages", {})
    mdf = pd.DataFrame([(k, v) for k, v in miss.items() if v > 0], columns=["Column", "Missing (%)"])
    with st.container(border=True):
        if not mdf.empty:
            st.plotly_chart(ranked_bars(mdf, "Column", "Missing (%)", "Missing values (% of rows in each file)",
                                        value_format=".1f", color=SERIES[3], top_n=len(mdf)),
                            use_container_width=True, config=CONFIG)
            st.caption("The purchase rows have no missing values; the gaps are in optional customer settings "
                       "(fashion news, club, age) and in some article descriptions.")
        else:
            st.write("No missing values.")

# ---------------------------------------------------------------- cleaning
section(3, "Cleaning: from raw rows to clean order lines",
        "Every raw row ends up in exactly one place: kept in Silver (as a piece of an order line), or moved to "
        "Quarantine with a reason.")
# Only draw this part when the cleaning report exists
if require(quality):
    # Row counts before and after cleaning
    raw = int(quality.get("original_bronze_row_count", 0))
    rej = int(quality.get("rejected_quarantine_row_count", 0))
    clean = int(quality.get("clean_silver_row_count", 0))
    tables = quality.get("silver_tables", {})
    kpis([
        ("Raw rows (Bronze)", short(raw), f"{n(raw)} rows, exact copy of the CSV file"),
        ("Rejected (Quarantine)", short(rej) if rej else "0", f"{n(rej)} rows ({pct(100 * rej / max(raw, 1), 3)}) kept aside", RED),
        ("Kept (Silver)", short(clean), f"{n(clean)} pieces in {n(tables.get('order_lines'))} order lines", GREEN),
        ("Clean baskets", short(tables.get("baskets")), f"{short(tables.get('customers'))} customers"),
    ])
    # Check that raw rows = kept rows + rejected rows
    ok = quality.get("reconciliation_passed")
    callout(f"{'✔' if ok else '✖'} <b>Row check {'passed' if ok else 'FAILED'}:</b> {n(raw)} raw rows = {n(clean)} "
            f"kept pieces + {n(rej)} rejected. No row is lost without a reason. "
            f"{n(tables.get('rows_merged_into_quantity'))} repeated rows became quantities.", "good" if ok else "warn")

    # Left: why rows were rejected; right: what was checked and kept
    c1, c2 = st.columns(2, gap="large")
    with c1.container(border=True):
        st.markdown("**Why rows were rejected**")
        reasons = quality.get("rejection_reasons_breakdown", {})
        if reasons:
            st.dataframe(pd.DataFrame(sorted(reasons.items(), key=lambda kv: -kv[1]), columns=["Reason", "Rows"]),
                         hide_index=True, use_container_width=True)
        else:
            st.write("No rows were rejected: the H&M purchase rows passed every check. The checks still run every time.")
    with c2.container(border=True):
        fv = quality.get("filled_values", {})
        st.markdown("**Checked and kept**")
        st.markdown(
            f"- **{n(fv.get('customers_without_valid_age'))}** customers have no age (or one outside 16-99); "
            "they are kept with an unknown age.\n"
            f"- **{n(fv.get('products_with_unknown_type'))}** articles have an unknown product type; kept as "
            "“Unknown”.\n"
            f"- **{n(fv.get('products_without_description'))}** articles have no description.\n"
            "- A basket = one customer's purchases on one day; identical rows of that day are one line with a quantity."
        )

# ---------------------------------------------------------------- photos
section(4, "The product photos",
        "Spark reads every photo file (binaryFile for the sizes, and its built-in image source, which decodes each "
        "JPEG) and links it to the articles.")
if images.get("images_found"):
    kpis([
        ("Photos read", short(images.get("images_read")), f"{images.get('total_image_gb', 0):.2f} GB of JPEG files"),
        ("Articles with a photo", pct(images.get("articles_with_photo_pct")),
         f"{n(images.get('articles_without_photo'))} articles have none"),
        ("Broken files", n(images.get("broken_images")), "files that do not decode as an image"),
        ("Typical size", f"{images.get('median_width_px')} × {images.get('median_height_px')} px",
         f"{images.get('average_image_kb', 0):.0f} KB on average"),
    ])
    cov = table("image_coverage_by_section")
    if cov is not None and not cov.empty:
        with st.container(border=True):
            st.plotly_chart(ranked_bars(cov, "department", "with_photo_pct", "Articles with a photo, per section (%)",
                                        value_format=".1f", color=SERIES[2], top_n=len(cov)),
                            use_container_width=True, config=CONFIG)
    st.caption("Small copies of the photos of the articles this website shows are saved with the results "
               "(the full photos stay in the dataset).")
else:
    callout("The photo check is not in these results (no images folder was attached to the run).", "warn")

# ---------------------------------------------------------------- lakehouse
section(5, "Storage: the Lakehouse (Bronze → Silver → Gold)",
        "The Medallion architecture from Lab 6. Every layer is a Delta Lake table: Parquet files plus a transaction log.")
# One card per storage layer
cards([
    ("Bronze", "The raw files as text, plus file name and load time. The purchases are stored in one folder per month.",
     "#a0703c"),
    ("Silver", "Typed and checked order lines (with quantity and spend), baskets, articles, customers and the photo "
     "catalog. Order lines are split into one folder per day of the week.", "#8a8f98"),
    ("Quarantine", "Every rejected purchase row with the reason. Nothing is deleted silently.", RED),
    ("Gold", "Small summary tables (sales by month, sections, articles, segments, rules) used by this website.", AMBER),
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
            ("Time travel", f"{str(tt.get('mistake', 'A delete')).capitalize()} by mistake "
                            f"({n(tt.get('rows_after_mistaken_delete'))} rows left), then read version "
                            f"{tt.get('version_before_mistake')}",
             f"✔ {n(tt.get('rows_read_with_versionAsOf'))} rows visible again"),
            ("Restore", "Restore the table to the version before the mistake",
             f"✔ All {n(tt.get('rows_after_restore'))} rows back" if tt.get("restore_recovered_all_rows") else "✖ Not restored"),
        ], columns=["Feature", "What we tried", "Result"]), hide_index=True, use_container_width=True)
        st.caption("Run on a small copy of the Silver order lines, so the real tables are never changed.")
    else:
        st.info("Delta Lake checks were not run in this output (tables were stored as plain Parquet).")

# ---------------------------------------------------------------- limitations
section(6, "Limitations of the data")
# What the data does not have
cards([
    ("Scaled prices", "H&M published the prices scaled, not in a real currency. Spend and revenue are in H&M's "
     "units: good for comparing, not for real money amounts."),
    ("No time of day", "Only the day of each purchase, so a basket = one customer's day, and the order of pieces "
     "inside a day is unknown (the test hides one item chosen by a fixed hash)."),
    ("Anonymous customers", "Only age and club settings. New customers are simulated by holding 10% of customers "
     "out of training completely."),
], cols=3)

# Help box
how_to_read(
    "- **Bronze / Silver / Gold** are the storage layers of the Medallion architecture (Lab 6).\n"
    "- **Delta Lake** adds safety on top of Parquet files: it blocks writes with the wrong columns and keeps old "
    "versions, so mistakes can be undone (time travel and restore).\n"
    "- **Quarantine** keeps rejected rows instead of deleting them, so every removed row can be explained.\n"
    "- **Order line** = one article in one basket, with how many pieces were bought (quantity).",
    title="Terms used on this page",
)
