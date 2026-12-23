"""The data: the files, the cleaning, the photos, the Delta Lake storage and the limitations."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import ranked_bars
from website.components.data_loader import metric, table
from website.components.icons import BASKET, BOUGHT, CLEAN, CLOTHES, DATA, LEARN, NEW, PEOPLE, PHOTO, REJECTED, TEST
from website.components.ui import (tabs, chart, heading, n, notice, numbers, page_title, pct, require, rows, section_name, short,
                                   simple_table, terms, text)

audit, quality = metric("dataset_audit_report.json"), metric("data_quality_report.json")
images, delta = metric("image_quality_report.json"), metric("delta_reliability_report.json")
manifest = metric("pipeline_execution_manifest.json")

page_title("The data",
           "<b>34.56 GB of real H&M data.</b> Everything on this site comes from the public <a href='https://www.kaggle.com/competitions/h-and-m-personalized-fashion-"
           "recommendations/data'>H&M dataset on Kaggle</a>: what people bought, the articles, the customers and the product photos.")
if not require(audit, quality):
    st.stop()
tx, b = audit.get("transactions", {}), audit.get("basket_suitability", {})
numbers([(short(tx.get("rows")), "purchase rows", BOUGHT), (short(audit.get("customers", {}).get("rows")), "customers", PEOPLE),
         (n(audit.get("articles", {}).get("rows")), "articles", CLOTHES), (n(images.get("images_read")), "product photos", PHOTO)])

files, clean, photos, storage, limits = tabs(["The files", "Cleaning", "Photos", "Storage", "Limits"])

with files:
    heading("The files")
    simple_table(["File", "Rows", "Columns", "What is inside"], [
        ["transactions_train.csv", n(tx.get("rows")), 5, "One row per piece bought: date, customer, article, price, store or online"],
        ["articles.csv", n(audit.get("articles", {}).get("rows")), 25, "Name, product type, section, colour and description"],
        ["customers.csv", n(audit.get("customers", {}).get("rows")), 7, "Age, club membership and news settings"],
        ["images", n(images.get("images_read")), "JPEG", "A photo of almost every article"]], left=True)
    heading("Why this dataset?")
    rows([("It needs big data tools", "31.8M purchases and 105,100 photos, 34.56 GB in all. The rules also need FP-Growth, which Spark has and pandas and scikit-learn do not."),
          ("It has real baskets", f"{pct(b.get('multi_item_share_pct'), 0)} of the {short(b.get('baskets'))} baskets hold two or more articles, "
                                  "which is what “bought together” rules need."),
          ("Customers come back", f"{short(b.get('customers_with_2_plus_baskets'))} customers bought on more than one day, so we can learn "
                                  "from earlier baskets and test on the last one."),
          ("It is a real shop problem", "H&M published it to get better product suggestions.")])
    split = manifest.get("chronological_split", {})
    if split:
        heading("Learning and testing")
        numbers([(short(split.get("train_orders")), "training baskets: earlier baskets of each customer", LEARN),
                 (short(split.get("test_orders")), "test baskets: each customer's last one", TEST),
                 (f"{split.get('new_customer_pct')}%", "of customers kept out of training, to act as new customers", NEW)])

with clean:
    raw, rej = int(quality.get("original_bronze_row_count", 0)), int(quality.get("rejected_quarantine_row_count", 0))
    good, tb, fv = int(quality.get("clean_silver_row_count", 0)), quality.get("silver_tables", {}), quality.get("filled_values", {})
    heading("Before and after")
    numbers([(n(raw), "rows before cleaning", DATA), (n(tb.get("order_lines")), "order lines after", CLEAN), (n(rej), "rows rejected", REJECTED),
             (n(tb.get("baskets")), "baskets built", BASKET)])
    if quality.get("reconciliation_passed"):
        text(f"No row was lost: {n(raw)} raw rows equal {n(good)} kept pieces plus {n(rej)} rejected.")
    else:
        notice("The row check failed: raw rows do not equal kept plus rejected rows.")
    heading("What was checked")
    simple_table(["Problem", "What we found", "What we did"], [
        ["Missing values", f"None in the purchases. {n(fv.get('customers_without_valid_age'))} customers have no age and "
                           f"{n(fv.get('products_without_description'))} articles have no description.", "Kept and marked as unknown"],
        ["Repeated rows", f"{n(tx.get('repeated_rows_same_day_article'))} rows repeat the same customer, day and article.",
         "Merged into one line with a quantity, because H&M writes one row per piece"],
        ["Invalid values", f"{n(sum(int(tx.get(k) or 0) for k in ('invalid_dates', 'invalid_customer_ids', 'invalid_article_ids', 'invalid_prices', 'invalid_sales_channels')))} "
                           "wrong dates, IDs, prices or channels.", "Any such row would move to a separate table with the reason"],
        ["Unknown codes", f"{n(tx.get('articles_not_in_catalog'))} purchases of unknown articles. {n(fv.get('products_with_unknown_type'))} articles have no known type.",
         "Kept as “Unknown” type"],
        ["Outliers", f"The largest basket has {metric('retail_kpi_summary.json').get('max_basket_items')} articles.",
         "Kept as real purchases. A rule needs at least 150 baskets, so one basket cannot create it"]], left=True)
    miss = pd.DataFrame([(k, v) for k, v in audit.get("missing_value_percentages", {}).items() if v > 0], columns=["Column", "Missing"])
    if not miss.empty:
        heading("Where values are missing", "Share of empty values in each column, in percent. Other columns are complete.")
        chart(ranked_bars(miss, "Column", "Missing", None, value_format=".1f", top_n=len(miss)))

with photos:
    if images.get("images_found"):
        heading("Every photo was opened and checked", "Spark read each file, its size in pixels and the article it belongs to.")
        numbers([(f"{images.get('total_image_gb', 0):.1f} GB", "of photos", PHOTO), (n(images.get("broken_images")), "broken files", "broken_image"),
                 (n(images.get("articles_without_photo")), "articles without a photo", "hide_image"),
                 (f"{images.get('median_width_px')} × {images.get('median_height_px')}", "pixels in a typical photo", "aspect_ratio")])
        cov = table("image_coverage_by_section")
        if cov is not None and not cov.empty:
            simple_table(["Section", "Articles with a photo"],
                         [[section_name(r.department), pct(r.with_photo_pct)] for r in cov.sort_values("with_photo_pct", ascending=False).itertuples()])
        text("This website shows some of these photos. The suggestion models do not use them yet.")
    else:
        notice("The photo check is not in these results.")

with storage:
    heading("Four layers in Delta Lake", "Each layer is a set of Parquet files with a log of every change.")
    rows([("Bronze", "An exact copy of the raw files, with one folder per month of purchases."),
          ("Silver", "Clean order lines, baskets, articles, customers and photo details, with one folder per day of the week."),
          ("Quarantine", "Rejected rows, each with the reason."),
          ("Gold", "Small summary tables. This website reads the results and never the raw files.")])
    if delta.get("delta_enabled"):
        se, ev, tt = delta.get("schema_enforcement", {}), delta.get("schema_evolution", {}), delta.get("time_travel_and_restore", {})
        yes = lambda ok, good: good if ok else "Failed"
        heading("Safety checks", "Run on a small copy of the Silver table.")
        simple_table(["We tried to", "What happened"], [
            ["Add rows with an unexpected column", yes(se.get("append_with_extra_column_rejected"), "Delta Lake refused the write")],
            ["Add the same column on purpose", yes(ev.get("append_with_mergeSchema_succeeded"), "The column was added")],
            [f"Delete rows as if by mistake, leaving {n(tt.get('rows_after_mistaken_delete'))}, then read the older version",
             f"All {n(tt.get('rows_read_with_versionAsOf'))} rows were readable"],
            ["Restore the table", yes(tt.get("restore_recovered_all_rows"), f"All {n(tt.get('rows_after_restore'))} rows came back")]], left=True)

with limits:
    heading("What the data cannot tell us")
    rows([("Prices are scaled", "H&M changed the prices before publishing them. They are good for comparing amounts, but they are not real money."),
          ("Only the day is known", "A basket is one customer's day, and the order of the pieces inside it is unknown."),
          ("Customers are anonymous", "We only have their age and a few settings."),
          ("New customers are simulated", "They are existing customers who were kept out of training."),
          ("One machine", "The work ran on a single Kaggle computer with 4 cores, not on a cluster.")])

terms("""
- **Order line**: one article in one basket, with the number of pieces.
- **Bronze, Silver, Gold**: raw, clean and summarised data, the usual three steps of a lakehouse.
- **Delta Lake**: adds safety to plain files. It refuses wrong columns and keeps old versions, so mistakes can be undone.
""")
