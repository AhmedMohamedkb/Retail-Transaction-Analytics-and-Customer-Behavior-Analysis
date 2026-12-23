"""Streamlit website. Start it with 3_Open_Website.bat (or, from 04_Source_Code: python -m streamlit run website/app.py).

It only reads the result files in 03_Results (written by the Spark pipeline on Kaggle).
"""

import sys
from pathlib import Path

# The 04_Source_Code folder: added to the import path so that 'website' and 'src' can be imported
CODE_ROOT = Path(__file__).resolve().parents[1]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

import streamlit as st

from website.components.data_loader import PAGES
from website.components.ui import apply_theme, footer, scope_banner, set_icon

st.set_page_config(page_title="Retail Transaction Analytics", page_icon=":material/checkroom:", layout="wide",
                   initial_sidebar_state="auto")
apply_theme()

# The side menu, with the pages in four groups; the first page is the home page
WEBSITE = Path(__file__).parent
st.logo(str(WEBSITE / "logo.svg"), size="large")
groups: dict = {}
for i, (file, title, icon, group) in enumerate(PAGES):
    groups.setdefault(group, []).append(st.Page(str(WEBSITE / "views" / file), title=title, icon=icon, default=(i == 0)))
nav = st.navigation(groups, expanded=True)

set_icon(next((ic.strip(":").split("/")[1] for _, title, ic, _ in PAGES if title == nav.title), "checkroom"))
scope_banner()
nav.run()
footer()
