"""Streamlit website. Start it with 3_Open_Website.bat (or, from 04_Source_Code: python -m streamlit run website/app.py).

It only reads the result files in 03_Results (written by the Spark pipeline on Kaggle).
"""

import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

import streamlit as st

from website.components.data_loader import PAGES, metric
from website.components.ui import apply_theme, periods, short

st.set_page_config(page_title="Retail Big Data Analytics", page_icon=":material/shopping_cart:", layout="wide")
apply_theme()

VIEWS = Path(__file__).parent / "views"
groups: dict = {}
for i, (file, title, icon, group) in enumerate(PAGES):
    groups.setdefault(group, []).append(st.Page(str(VIEWS / file), title=title, icon=icon, default=(i == 0)))
nav = st.navigation(groups)

with st.sidebar:
    st.markdown(
        "<div class='side-brand'><div class='t'>Retail Transaction Analytics</div>"
        "<div class='s'>Big Data Analytics (CS455) · MSA University</div></div>",
        unsafe_allow_html=True,
    )

nav.run()

with st.sidebar:
    manifest = metric("pipeline_execution_manifest.json")
    if manifest:
        per = periods()
        minutes = float(manifest.get("total_pipeline_runtime_sec", 0)) / 60
        st.markdown(
            "<div class='side-facts'>"
            "<b>Data:</b> Instacart orders<br>"
            f"<b>Clean rows:</b> {short(manifest.get('silver_rows'))}<br>"
            f"<b>Train:</b> {per['train']}<br>"
            f"<b>Test:</b> {per['test']}<br>"
            f"<b>Storage:</b> {str(manifest.get('storage_format', 'parquet')).title()} Lake<br>"
            f"<b>Engine:</b> Apache Spark 4.0<br>"
            f"<b>Pipeline time:</b> {minutes:.0f} min on Kaggle</div>",
            unsafe_allow_html=True,
        )
    else:
        st.caption("No results yet. Run the Kaggle notebook, then unzip instacart_results.zip into 03_Results.")
