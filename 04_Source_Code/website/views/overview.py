"""Home: what the project is, the headline numbers, the answer to the research question, how it works."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from website.components.charts import METHOD_COLORS, METHOD_NAMES, METHOD_ORDER
from website.components.data_loader import metric
from website.components.findings import comparison, headline
from website.components.ui import callout, cards, flow, hero, kpis, n, pct, periods, section, short

# Read the result files: retail summary, run summary and the train/test periods
kpi = metric("retail_kpi_summary.json")
manifest = metric("pipeline_execution_manifest.json")
per = periods()

# Big title box at the top of the page
hero(
    "H&M fashion retail data · 34.56 GB",
    "Retail Transaction Analytics and Customer Behavior Analysis",
    "Two years of real H&M purchases (31.8 million rows, about 1.37 million customers, 105,542 articles and their "
    "photos) processed with Apache Spark. We group customers by how they shop and by what they like, find which "
    "articles are bought together, and test whether rules learned for each customer group work better than rules "
    "learned for everyone.",
    chips=[f"{short(manifest.get('bronze_rows'))} purchase rows" if manifest else "H&M dataset",
           f"{short(manifest.get('images_read'))} photos read by Spark" if manifest.get("images_read") else "Product photos",
           "Apache Spark 4.0", "Delta Lake", "Spark MLlib: K-Means + FP-Growth",
           "Learn on earlier baskets → test on the last basket"],
)

# Four headline numbers about the data
if kpi:
    kpis([
        ("Pieces bought", short(kpi.get("total_items")), f"{short(kpi.get('products_sold'))} different articles"),
        ("Baskets", short(kpi.get("total_orders")),
         f"{kpi.get('avg_basket_items', 0):.1f} articles per basket (one customer, one day)"),
        ("Customers", short(kpi.get("active_customers")),
         f"every {kpi.get('avg_days_between_orders', 0):.0f} days on average when they come back"),
        ("Bought online", pct(kpi.get("online_basket_pct")), f"top article: {kpi.get('top_product', '–')}"),
    ])

# 1. The research question
section(1, "The research question")
callout(
    "Are <b>“bought together”</b> rules learned <b>inside each customer segment</b> more useful on future baskets "
    "than rules learned on <b>all customers at once</b>?<br>"
    f"<span style='opacity:.8'>Segments and rules are learned on <b>{per['train']}</b> only and tested once on "
    f"<b>{per['test']}</b>, which the models have never seen.</span>",
    "info",
)
# 2. The answer: Hit@5 of the four methods and a sentence written from the numbers
section(2, "The answer")
comp = comparison()
text = headline()
if comp and text:
    # Hit@5 and coverage for returning customers
    hit = comp["Hit@5, returning (%)"]
    cov = comp["Coverage, returning (%)"]
    # One card per method
    kpis([(METHOD_NAMES[m], f"{hit[m]:.2f}%", f"Hit@5 · coverage {pct(cov[m])}", METHOD_COLORS[m])
          for m in METHOD_ORDER])
    callout(text, "info")
    # Link to the page with all the details
    st.page_link("views/experiment.py", label="Open the full experiment", icon=":material/arrow_forward:")
# The results are missing: say how to get them
else:
    callout("The experiment results are not in <code>03_Results</code> yet. Run the Kaggle notebook and unzip "
            "<code>hm_results.zip</code> into <code>03_Results</code>.", "warn")

# 3. The steps of the pipeline, from the raw files to the test
section(3, "How the system works", "Every step runs in Apache Spark. The website only reads the small result files.")
flow([
    ("Source", "34.56 GB", "3 CSV files (purchases, articles, customers) + ~105K photos"),
    ("Bronze", "Raw copy", "Delta tables, nothing changed"),
    ("Silver", "Clean data", "typed, validated, enriched; bad rows to Quarantine; every photo checked"),
    ("Gold", "Summary tables", "Spark SQL retail analytics"),
    ("MLlib", "Segments", "K-Means: RFM (value) and taste (what they buy)"),
    ("MLlib", "Rules", "FP-Growth: global and per segment"),
    ("Test", "Last basket", "global vs RFM vs taste vs hybrid"),
])

# 4. A short guide to the other pages
section(4, "What is on each page")
cards([
    ("Data & Cleaning", "The three files and the photos, what was wrong with them, how many rows were rejected and why, "
                        "and the Delta Lake checks."),
    ("Retail Insights", "Sales by month, top sections, product types and articles, basket sizes, online vs store, "
                        "age groups."),
    ("Customer Segments", "RFM segments (customer value) and taste segments (what they buy), and how K was chosen."),
], cols=3)
cards([
    ("Bought Together", "Search the FP-Growth rules: which articles or product types are bought on the same day."),
    ("Main Experiment", "How thresholds were tuned on the training baskets, and the final test of the four methods."),
    ("Spark Performance", "The same query before and after optimization (pruning, broadcast join, AQE, cache), and "
                          "scalability with more data and more workers."),
], cols=3)
