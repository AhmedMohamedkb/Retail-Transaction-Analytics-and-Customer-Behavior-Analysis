"""Design system of the website: one stylesheet + small HTML building blocks used by every page."""

import re
from html import escape
from typing import Iterable, Optional, Sequence, Tuple

import streamlit as st

from website.components.data_loader import metric

# Colors (validated categorical palette, fixed order)
BLUE, ORANGE, GREEN, AMBER, PINK, PURPLE, RED = "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#6250d6", "#e34948"
NAVY, INK, INK_2, MUTED, LINE, BG = "#0f1f3d", "#0b0b0b", "#4a4a46", "#7c7b75", "#e6e7ec", "#f5f6f9"

# The stylesheet of the whole site (fonts, colours, cards, boxes)
CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stMarkdown, .stDataFrame, button, input, textarea {{
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;
}}
.stApp {{ background: {BG}; }}
[data-testid="stHeader"] {{ background: transparent; height: 0; }}
[data-testid="stToolbar"], [data-testid="stDecoration"], footer {{ display: none !important; }}
.block-container {{ max-width: 1240px; padding: 1.6rem 2.2rem 4rem 2.2rem; }}

/* sidebar */
[data-testid="stSidebar"] {{ background: #ffffff; border-right: 1px solid {LINE}; }}
[data-testid="stSidebarNav"] a span {{ font-size: 0.92rem; }}
[data-testid="stSidebarNav"] [data-testid="stNavSectionHeader"] {{
  text-transform: uppercase; letter-spacing: .08em; font-size: .70rem; color: {MUTED}; font-weight: 700;
}}
.side-brand {{ padding: 0.2rem 0 0.9rem 0; border-bottom: 1px solid {LINE}; margin-bottom: 0.6rem; }}
.side-brand .t {{ font-weight: 800; font-size: 1.02rem; color: {NAVY}; line-height: 1.25; }}
.side-brand .s {{ font-size: .78rem; color: {MUTED}; margin-top: .2rem; }}
.side-facts {{ font-size: .78rem; color: {INK_2}; line-height: 1.7; border-top: 1px solid {LINE}; padding-top: .7rem; }}
.side-facts b {{ color: {INK}; }}

/* headings */
h1, h2, h3 {{ color: {INK}; letter-spacing: -0.01em; }}
.page-head {{ margin: 0 0 1.2rem 0; }}
.page-head .eyebrow {{ font-size: .74rem; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: {BLUE}; }}
.page-head h1 {{ font-size: 2.0rem; font-weight: 800; margin: .15rem 0 .35rem 0; padding: 0; }}
.page-head p {{ font-size: 1.02rem; color: {INK_2}; max-width: 860px; margin: 0; line-height: 1.55; }}

.sec {{ display: flex; align-items: baseline; gap: .7rem; margin: 2.1rem 0 .2rem 0; }}
.sec .num {{ flex: none; width: 1.75rem; height: 1.75rem; border-radius: 8px; background: {NAVY}; color: #fff;
  font-size: .82rem; font-weight: 700; display: flex; align-items: center; justify-content: center; transform: translateY(-2px); }}
.sec .tt {{ font-size: 1.28rem; font-weight: 750; color: {INK}; }}
.sec-cap {{ color: {INK_2}; font-size: .95rem; margin: 0 0 .9rem 2.45rem; line-height: 1.5; max-width: 900px; }}

/* hero */
.hero {{ background: linear-gradient(120deg, {NAVY} 0%, #1d4f8f 55%, {BLUE} 100%); color: #fff;
  border-radius: 18px; padding: 2.0rem 2.2rem 1.7rem 2.2rem; margin-bottom: 1.2rem; }}
.hero .eyebrow {{ font-size: .75rem; letter-spacing: .12em; text-transform: uppercase; opacity: .8; font-weight: 700; }}
.hero h1 {{ color: #fff; font-size: 2.15rem; font-weight: 800; margin: .3rem 0 .5rem 0; line-height: 1.15; padding: 0; }}
.hero p {{ font-size: 1.02rem; opacity: .9; max-width: 820px; line-height: 1.55; margin: 0; }}
.hero .chips {{ margin-top: 1.1rem; display: flex; flex-wrap: wrap; gap: .45rem; }}
.chip {{ background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.25); border-radius: 999px;
  padding: .22rem .7rem; font-size: .78rem; font-weight: 600; }}

/* KPI cards */
.kpis {{ display: grid; gap: .8rem; margin: .2rem 0 .6rem 0; }}
.kpi {{ background: #fff; border: 1px solid {LINE}; border-radius: 14px; padding: .95rem 1.1rem; }}
.kpi .l {{ font-size: .72rem; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: {MUTED}; }}
.kpi .v {{ font-size: 1.75rem; font-weight: 800; color: {INK}; margin-top: .15rem; line-height: 1.15; }}
.kpi .s {{ font-size: .8rem; color: {INK_2}; margin-top: .25rem; line-height: 1.4; }}
.kpi.accent {{ border-top: 4px solid var(--c, {BLUE}); }}

/* cards / callouts */
.card {{ background: #fff; border: 1px solid {LINE}; border-radius: 14px; padding: 1.05rem 1.2rem; height: 100%; }}
.card .h {{ font-weight: 750; color: {INK}; font-size: 1.0rem; margin-bottom: .3rem; display: flex; align-items: flex-start; gap: .45rem; }}
.card .h .dot {{ margin-top: .38rem; }}
.card .b {{ font-size: .88rem; color: {INK_2}; line-height: 1.55; }}
.dot {{ width: .7rem; height: .7rem; border-radius: 50%; display: inline-block; flex: none; }}
.callout {{ border-radius: 14px; padding: 1.0rem 1.2rem; font-size: .95rem; line-height: 1.6; margin: .4rem 0 1rem 0;
  border: 1px solid; }}
.callout.info {{ background: #eef4fc; border-color: #cfe0f6; color: #163a66; }}
.callout.good {{ background: #eaf7f1; border-color: #c4eadb; color: #0f5137; }}
.callout.warn {{ background: #fff6e5; border-color: #f6dfae; color: #6b4a00; }}
.callout b {{ color: inherit; }}

/* flow diagram */
.flow {{ display: flex; flex-wrap: wrap; align-items: stretch; gap: .35rem; margin: .3rem 0 .6rem 0; }}
.flow .st {{ flex: 1 1 120px; background: #fff; border: 1px solid {LINE}; border-radius: 12px; padding: .7rem .8rem; }}
.flow .st .k {{ font-size: .68rem; font-weight: 700; color: {MUTED}; letter-spacing: .06em; text-transform: uppercase; }}
.flow .st .n {{ font-weight: 750; color: {INK}; font-size: .93rem; margin-top: .1rem; }}
.flow .st .d {{ font-size: .78rem; color: {INK_2}; margin-top: .2rem; line-height: 1.4; }}
.flow .ar {{ align-self: center; color: {MUTED}; font-size: 1.1rem; }}

/* method legend tags */
.tag {{ display: inline-flex; align-items: center; gap: .35rem; font-size: .8rem; font-weight: 650; color: {INK};
  background: #fff; border: 1px solid {LINE}; border-radius: 999px; padding: .18rem .65rem; margin-right: .35rem; }}

/* streamlit widgets */
[data-testid="stVerticalBlockBorderWrapper"] {{ background: #fff; border-radius: 14px !important; border-color: {LINE} !important; }}
[data-testid="stExpander"] details {{ background: #fff; border-radius: 12px; border-color: {LINE}; }}
.stTabs [data-baseweb="tab-list"] {{ gap: .3rem; }}
.stTabs [data-baseweb="tab"] {{ font-weight: 600; }}
[data-testid="stDataFrame"] {{ border-radius: 10px; overflow: hidden; }}
.small {{ font-size: .82rem; color: {MUTED}; }}
</style>
"""


def apply_theme() -> None:
    """Add the site's CSS (colors, cards, spacing)."""
    st.markdown(CSS, unsafe_allow_html=True)


def _html(s: str) -> None:
    """Show a piece of HTML."""
    st.markdown(s, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------
def page_header(eyebrow: str, title: str, lead: str) -> None:
    """Page title with a small label above and a short introduction below."""
    # Title block, then the warning if the results are not the full run
    _html(f"<div class='page-head'><div class='eyebrow'>{eyebrow}</div><h1>{title}</h1><p>{lead}</p></div>")
    scope_banner()


def hero(eyebrow: str, title: str, lead: str, chips: Iterable[str] = ()) -> None:
    """Large title block of the home page with small chips."""
    # Small rounded labels under the title
    chip_html = "".join(f"<span class='chip'>{escape(c)}</span>" for c in chips)
    _html(f"<div class='hero'><div class='eyebrow'>{eyebrow}</div><h1>{title}</h1><p>{lead}</p>"
          f"<div class='chips'>{chip_html}</div></div>")
    scope_banner()


def section(num: int, title: str, caption: str = "") -> None:
    """Numbered section title with an optional caption."""
    # Number in a dark square, then the title
    _html(f"<div class='sec'><div class='num'>{num}</div><div class='tt'>{title}</div></div>")
    if caption:
        _html(f"<div class='sec-cap'>{caption}</div>")


def kpis(items: Sequence[Tuple], cols: Optional[int] = None) -> None:
    """items: (label, value, sub[, color]). A color adds a colored top border."""
    # One column per card unless a number of columns is given
    cols = cols or len(items)
    cards = []
    # Build the HTML of each card
    for it in items:
        label, value, sub = it[0], it[1], it[2] if len(it) > 2 else ""
        color = it[3] if len(it) > 3 else None
        cls = "kpi accent" if color else "kpi"
        style = f" style='--c:{color}'" if color else ""
        cards.append(f"<div class='{cls}'{style}><div class='l'>{label}</div><div class='v'>{value}</div>"
                     f"<div class='s'>{sub}</div></div>")
    # Put the cards in a grid
    _html(f"<div class='kpis' style='grid-template-columns:repeat({cols},minmax(0,1fr))'>{''.join(cards)}</div>")


def cards(items: Sequence[Tuple], cols: Optional[int] = None) -> None:
    """items: (title, body[, dot color])."""
    # One column per card unless a number of columns is given
    cols = cols or len(items)
    html = []
    # Each card: optional coloured dot, title and text
    for it in items:
        dot = f"<span class='dot' style='background:{it[2]}'></span>" if len(it) > 2 and it[2] else ""
        html.append(f"<div class='card'><div class='h'>{dot}{it[0]}</div><div class='b'>{it[1]}</div></div>")
    _html(f"<div class='kpis' style='grid-template-columns:repeat({cols},minmax(0,1fr))'>{''.join(html)}</div>")


def callout(text: str, kind: str = "info") -> None:
    """Colored box with a message (info / good / warn)."""
    _html(f"<div class='callout {kind}'>{text}</div>")


def flow(steps: Sequence[Tuple[str, str, str]]) -> None:
    """steps: (small label, name, description) joined by arrows."""
    parts = []
    # One box per step with an arrow between boxes
    for i, (k, name, d) in enumerate(steps):
        if i:
            parts.append("<div class='ar'>→</div>")
        parts.append(f"<div class='st'><div class='k'>{k}</div><div class='n'>{name}</div><div class='d'>{d}</div></div>")
    _html(f"<div class='flow'>{''.join(parts)}</div>")


def tags(items: Sequence[Tuple[str, str]]) -> None:
    """Small colored labels (used as a legend)."""
    _html("".join(f"<span class='tag'><span class='dot' style='background:{c}'></span>{t}</span>" for t, c in items))


def note(text: str) -> None:
    """Small grey text under a chart or table."""
    _html(f"<div class='small'>{text}</div>")


def scope_banner() -> None:
    """Warn when the results are not from the full Kaggle run."""
    # The run summary says which mode the pipeline ran in
    manifest = metric("pipeline_execution_manifest.json")
    mode = manifest.get("execution_mode")
    if manifest and mode != "full":
        callout(f"<b>These results come from the <code>{mode}</code> run, not the full run on all customers.</b> "
                "Run the Kaggle notebook and unzip its <code>hm_results.zip</code> into <code>03_Results</code>.", "warn")


def require(*items: Optional[object]) -> bool:
    """Show a friendly message and return False if a result file is missing."""
    def missing(i) -> bool:
        """True when a result is missing or empty."""
        if i is None:
            return True
        if hasattr(i, "empty"):
            return bool(i.empty)
        return len(i) == 0

    # If anything is missing, show how to get the results
    if any(missing(i) for i in items):
        callout("This part has no results yet. Run <code>02_Notebooks/1_HM_Full_Pipeline_Kaggle.ipynb</code> on Kaggle, "
                "then unzip its <code>hm_results.zip</code> into the project's <code>03_Results</code> folder.", "warn")
        return False
    return True


def how_to_read(text: str, title: str = "How to read this") -> None:
    """Folded box that explains how to read the page."""
    with st.expander(title, icon=":material/help:"):
        st.markdown(text)


# ---------------------------------------------------------------------------
# Number formatting
# ---------------------------------------------------------------------------
def n(x) -> str:
    """Whole number with thousands separators, e.g. 1234567 -> '1,234,567'."""
    try:
        return f"{int(round(float(x))):,}"
    except (TypeError, ValueError):
        return "–"


def value(x, digits: int = 3) -> str:
    """A plain number with a few decimals (large numbers are shortened)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "–"
    if abs(v) >= 1000:
        return short(v)
    return f"{v:,.{digits}f}"


def periods() -> dict:
    """How training and test are split (a basket = one customer's purchases on one day)."""
    return {"train": "each customer's earlier baskets", "test": "each customer's last basket"}


# Only photos of outer clothes, shoes and accessories are shown (no underwear, swimwear or nightwear)
SHOWN_GROUPS = {"Garment Upper body", "Garment Lower body", "Garment Full body", "Shoes", "Accessories"}
HIDDEN_WORDS = ("bikini", "swim", "underwear", "brief", "sock", "tights", "bodysuit", "night", "pyjama", "robe",
                "linger")


def is_outerwear(product_group, aisle, department="") -> bool:
    """True for outer clothes, shoes and accessories; False for underwear, swimwear, nightwear, socks and tights."""
    text = f"{aisle} {department}".lower()
    words = set(re.split(r"[^a-z]+", text))
    hidden = "bra" in words or any(w in text for w in HIDDEN_WORDS)
    return str(product_group) in SHOWN_GROUPS and not hidden


@st.cache_data(show_spinner=False)
def _outerwear_codes(tables_dir: str) -> set:
    """Article codes whose photo may be shown (read once from the article tables of the run)."""
    import pandas as pd
    from pathlib import Path
    root = Path(tables_dir)
    files = [root.parent / "explorer" / "products.parquet", root / "product_performance.parquet",
             root / "rule_item_lookup.parquet"]
    codes = set()
    for f in files:
        if f.exists():
            df = pd.read_parquet(f, columns=["article_code", "product_group", "aisle", "department"])
            keep = [is_outerwear(g, a, d) for g, a, d in zip(df["product_group"], df["aisle"], df["department"])]
            codes.update(str(c).split(".")[0].zfill(10) for c in df.loc[keep, "article_code"])
    return codes


def photo_path(article_code) -> Optional[str]:
    """Path of the small product photo saved by the Kaggle run (03_Results/images/<code>.jpg), or None.
    Only outer clothes, shoes and accessories get a photo."""
    from website.components.data_loader import get_tables_dir
    if article_code is None or str(article_code) in ("", "nan", "None"):
        return None
    code = str(article_code).split(".")[0].zfill(10)          # 10 digits with the leading zero
    if code not in _outerwear_codes(str(get_tables_dir())):
        return None
    p = get_tables_dir().parent / "images" / f"{code}.jpg"
    return str(p) if p.exists() else None


def photo_strip(rows: Sequence[Tuple], height_px: int = 120) -> None:
    """A row of product photos with captions. rows: (article_code, caption)."""
    shown = [(photo_path(code), cap) for code, cap in rows]
    shown = [(p, cap) for p, cap in shown if p]
    if not shown:
        return
    cols = st.columns(len(shown))
    for col, (p, cap) in zip(cols, shown):
        with col:
            st.image(p, width=height_px)
            st.caption(cap)

def pct(x, digits: int = 1) -> str:
    """Number with a % sign."""
    try:
        return f"{float(x):.{digits}f}%"
    except (TypeError, ValueError):
        return "–"


def short(x) -> str:
    """1234567 -> 1.23M"""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "–"
    # Use B, M or K for billions, millions and thousands
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"{v / div:.1f}{suf}" if v / div >= 100 else f"{v / div:.2f}{suf}"
    return f"{v:,.0f}"
