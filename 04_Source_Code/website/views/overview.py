"""Home: what the project is, the headline numbers, the answer to the research question, how it works."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from website.components.charts import METHOD_COLORS, METHOD_NAMES, METHOD_ORDER
from website.components.data_loader import metric
from website.components.findings import comparison, headline
from website.components.ui import callout, cards, flow, hero, kpis, n, pct, periods, section, short

kpi = metric("retail_kpi_summary.json")
manifest = metric("pipeline_execution_manifest.json")
per = periods()

hero(
    "CS455 Big Data Analytics · Course project",
    "Retail Transaction Analytics and Customer Behavior Analysis",
    "About 3.4 million real Instacart grocery orders (33.8 million order items) processed with Apache Spark. "
    "We group customers by how they shop and by what they like, find which products are bought together, and "
    "test whether rules learned for each customer group work better than rules learned for everyone.",
    chips=[f"{short(manifest.get('bronze_rows'))} order items" if manifest else "Instacart dataset",
           "Apache Spark 4.0", "Delta Lake", "Spark MLlib: K-Means + FP-Growth",
           "Learn on earlier orders → test on the last order"],
)

if kpi:
    kpis([
        ("Items ordered", short(kpi.get("total_items")), f"{short(kpi.get('products_sold'))} different products"),
        ("Orders", short(kpi.get("total_orders")), f"{kpi.get('avg_basket_items', 0):.1f} products per order"),
        ("Customers", short(kpi.get("active_customers")), f"every {kpi.get('avg_days_between_orders', 0):.0f} days on average"),
        ("Reordered items", pct(kpi.get("reorder_rate_pct")), f"top product: {kpi.get('top_product', '–')}"),
    ])

section(1, "The research question")
callout(
    "Are <b>“bought together”</b> rules learned <b>inside each customer segment</b> more useful on future orders "
    "than rules learned on <b>all customers at once</b>?<br>"
    f"<span style='opacity:.8'>Segments and rules are learned on <b>{per['train']}</b> only and tested once on "
    f"<b>{per['test']}</b>, which the models have never seen.</span>",
    "info",
)
section(2, "The answer")
comp = comparison()
text = headline()
if comp and text:
    hit = comp["Hit@5, returning (%)"]
    cov = comp["Coverage, returning (%)"]
    kpis([(METHOD_NAMES[m], f"{hit[m]:.2f}%", f"Hit@5 · coverage {pct(cov[m])}", METHOD_COLORS[m])
          for m in METHOD_ORDER])
    callout(text, "info")
    st.page_link("views/experiment.py", label="Open the full experiment", icon=":material/arrow_forward:")
else:
    callout("The experiment results are not in <code>03_Results</code> yet. Run the Kaggle notebook and unzip "
            "<code>instacart_results.zip</code> into <code>03_Results</code>.", "warn")

section(3, "How the system works", "Every step runs in Apache Spark. The website only reads the small result files.")
flow([
    ("Source", "6 CSV files", "orders, order items, products, aisles, departments"),
    ("Bronze", "Raw copy", "Delta tables, nothing changed"),
    ("Silver", "Clean data", "typed, validated, enriched; bad rows to Quarantine"),
    ("Gold", "Summary tables", "Spark SQL retail analytics"),
    ("MLlib", "Segments", "K-Means: RFM (value) and taste (what they buy)"),
    ("MLlib", "Rules", "FP-Growth: global and per segment"),
    ("Test", "Last order", "global vs RFM vs taste vs hybrid"),
])

section(4, "What is on each page")
cards([
    ("Data & Cleaning", "The six files, what was wrong with them, how many rows were rejected and why, and the Delta Lake checks."),
    ("Retail Insights", "When people order, top departments and products, basket sizes and reorders."),
    ("Customer Segments", "RFM segments (customer value) and taste segments (what they buy), and how K was chosen."),
], cols=3)
cards([
    ("Bought Together", "Search the FP-Growth rules: which products or aisles are bought in the same order."),
    ("Main Experiment", "How thresholds were tuned on the training orders, and the final test of the four methods."),
    ("Spark Performance", "The same query before and after optimization: pruning, broadcast join, AQE and cache."),
], cols=3)
