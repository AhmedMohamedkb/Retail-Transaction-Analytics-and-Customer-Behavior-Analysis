"""Look of the website: one stylesheet and a few small building blocks used by every page."""

import base64
import re
from html import escape
from pathlib import Path
from typing import Optional, Sequence, Tuple

import streamlit as st

from website.components.data_loader import metric
from website.components.icons import ANSWER, ICONS, LIMIT, material

# The look: blue denim with orange stitching (jeans are the best-selling piece in the data), square corners, large photos
DENIM, DEEP, STITCH, INK, INK_2, LINE, SOFT = "#274472", "#1d3559", "#f0a04b", "#16243f", "#56617a", "#d5dae3", "#f0f2f6"
WEAVE = f"{DENIM} repeating-linear-gradient(58deg, #ffffff0d 0 1px, #0000 1px 4px)"
HEAD = "Bahnschrift, 'DIN Alternate', 'Source Sans', 'Source Sans 3', sans-serif"

CSS = f"""
<style>
.block-container {{ max-width: 1110px; padding: 1.6rem 2.2rem 2rem; }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stToolbarActions"], [data-testid="stDecoration"], [data-testid="stAppDeployButton"], #MainMenu {{ display: none; }}
[data-testid="stHeaderActionElements"] {{ display: none; }}
.ic {{ font-family: 'Material Symbols Rounded'; font-weight: 400; font-style: normal; font-size: 1.5rem; line-height: 1; display: inline-block;
  white-space: nowrap; direction: ltr; font-feature-settings: 'liga'; -webkit-font-smoothing: antialiased; }}

/* the menu is a trouser leg: denim with a seam */
[data-testid="stSidebar"] {{ background: {WEAVE}; }}
[data-testid="stSidebar"]::after {{ content: ''; position: absolute; top: 0; bottom: 0; right: 7px; border-right: 2px dashed {STITCH}; pointer-events: none; }}
[data-testid="stSidebarNav"] {{ padding-top: 1.6rem; }}
[data-testid="stSidebarHeader"] {{ padding-top: 1.5rem; height: auto; }}
[data-testid="stLogo"], [data-testid="stSidebarLogo"], .stLogo {{ height: 3.5rem; }}
[data-testid="stSidebarNavLink"] {{ padding: .5rem .7rem; border-radius: 3px; }}
[data-testid="stSidebarNavLink"] span {{ font-size: 1.06rem; color: #fff; }}
[data-testid="stSidebarNavLink"]:hover {{ background: #ffffff1f; }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{ background: #fff; }}
[data-testid="stSidebarNavLink"][aria-current="page"] span {{ color: {DENIM}; font-weight: 700; }}
[data-testid="stNavSectionHeader"], [data-testid="stNavSectionHeader"] * {{ font-size: .95rem; color: #c3d0e6; font-weight: 600; }}

.pg {{ display: grid; grid-template-columns: auto 1fr; gap: 0 1.2rem; padding: .6rem 0 1.5rem; margin: 0 0 .4rem; border-bottom: 2px dashed {STITCH}; }}
.pg > .ic {{ font-size: 2.1rem; color: #fff; background: {DENIM}; padding: .75rem; border-radius: 3px; align-self: start; }}
.pg h1 {{ font-family: {HEAD}; font-size: clamp(1.9rem, 3.7vw, 2.7rem); font-weight: 700; line-height: 1.08; letter-spacing: -.01em; color: {INK};
  margin: 0; padding: .2rem 0 0; max-width: 28ch; text-wrap: balance; }}
.pg p b {{ color: {INK}; }}
.pg p {{ font-size: 1.12rem; line-height: 1.5; color: {INK_2}; max-width: 66ch; margin: .55rem 0 0; }}
.hd {{ margin: 1.5rem 0 0; }}
.hd h2 {{ font-family: {HEAD}; font-size: 1.6rem; font-weight: 700; line-height: 1.18; color: {INK}; margin: 0; padding: 0; display: flex; gap: .6rem; }}
.hd h2 .ic {{ font-size: 1.75rem; line-height: 1.08; color: {DENIM}; flex: none; }}
.hd p {{ font-size: 1.03rem; line-height: 1.5; color: {INK_2}; max-width: 70ch; margin: .3rem 0 0; }}

/* home */
.hero {{ background: {WEAVE}; color: #fff; display: grid; grid-template-columns: 1.32fr 2fr; gap: 2rem; align-items: center; padding: 2.4rem 2.2rem 2.4rem 2.5rem;
  border-radius: 4px; outline: 2px dashed {STITCH}; outline-offset: -11px; }}
.hero h1 {{ font-family: {HEAD}; font-size: clamp(2.2rem, 4.1vw, 3.3rem); font-weight: 700; line-height: 1.02; letter-spacing: -.012em; color: #fff; margin: 0;
  padding: 0; text-wrap: balance; }}
.hero p {{ font-size: 1.13rem; line-height: 1.5; margin: 1rem 0 1.5rem; max-width: 30ch; color: #fff; }}
.hero a.go {{ display: inline-flex; align-items: center; gap: .5rem; background: {STITCH}; color: {INK}; font-weight: 700; font-size: 1.08rem; padding: .75rem 1.2rem;
  border-radius: 3px; text-decoration: none; }}
.hero a.go:hover {{ background: #fff; }}
.stage {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: .8rem; }}
.stage .tile {{ background: #fff; }} .stage .tile .in {{ padding: .6rem .75rem .75rem; }} .stage .tile .or {{ display: none; }} .stage .tile .nt {{ min-height: 0; }}
.shop {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(104px, 1fr)); gap: .7rem; }}
.shop a {{ text-decoration: none; color: {INK}; font-size: 1rem; font-weight: 600; text-align: center; }}
.shop img {{ width: 100%; aspect-ratio: 1; object-fit: cover; object-position: 50% 42%; display: block; margin-bottom: .45rem; }}
.shop a:hover {{ text-decoration: underline; text-decoration-color: {STITCH}; text-decoration-thickness: 3px; text-underline-offset: 5px; }}
.looks {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 1.5rem; }}
.look .pics {{ display: grid; grid-template-columns: repeat(3, 1fr); }}
.look img {{ width: 100%; aspect-ratio: 2 / 3; object-fit: cover; display: block; }}
.look p {{ margin: .6rem 0 0; font-size: 1.02rem; line-height: 1.4; color: {INK}; }}
.steps {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 1.6rem; padding-top: .4rem; }}
.steps .ic {{ font-size: 2.2rem; color: {DENIM}; }}
.steps b {{ display: block; font-size: 1.1rem; margin: .5rem 0 .25rem; color: {INK}; }} .steps span.w {{ font-size: 1rem; line-height: 1.45; color: {INK_2}; }}

.nums {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 1.2rem 1.6rem; margin: .8rem 0; }}
.nums > div {{ display: grid; grid-template-columns: auto 1fr; gap: .75rem; align-items: start; }}
.nums .ic {{ font-size: 2rem; line-height: 1.05; color: {DENIM}; }}
.nums b {{ font-family: {HEAD}; display: block; font-size: 2rem; font-weight: 700; line-height: 1.05; color: {DENIM}; font-variant-numeric: tabular-nums; }}
.nums span {{ display: block; font-size: .98rem; line-height: 1.4; color: {INK_2}; margin-top: .25rem; }}

.txt {{ font-size: 1.05rem; line-height: 1.6; color: {INK}; max-width: 70ch; margin: 0 0 1rem; }}
.txt a, .foot a, .pg a {{ color: {DENIM}; }}
.cap {{ font-size: .95rem; line-height: 1.5; color: {INK_2}; max-width: 80ch; margin: .1rem 0 1.2rem; }}
.answer {{ background: {SOFT}; border-radius: 3px; padding: 1.2rem 1.4rem; font-size: 1.12rem; line-height: 1.5; color: {INK}; margin: 0 0 1.4rem;
  display: grid; grid-template-columns: auto 1fr; gap: .9rem; }}
.answer .ic, .warnbox .ic {{ font-size: 1.7rem; line-height: 1; color: {DENIM}; }} .warnbox .ic {{ color: #a9580a; }}
.answer p {{ margin: 0 0 .5rem; max-width: 95ch; }} .answer p:last-child {{ margin: 0; }}
.warnbox {{ background: #fdefdc; border-radius: 3px; padding: 1rem 1.2rem; color: {INK}; margin: 0 0 1.4rem; line-height: 1.5; display: grid; grid-template-columns: auto 1fr; gap: .8rem; }}

.rows {{ display: grid; margin: 0 0 .6rem; }}
.rows > div {{ display: grid; grid-template-columns: minmax(130px, 15rem) 1fr; gap: .2rem 2rem; padding: .85rem 0; border-bottom: 1px solid {LINE};
  line-height: 1.5; font-size: 1.03rem; }}
.rows > div:last-child {{ border-bottom: 0; }}
.rows b {{ font-weight: 700; color: {INK}; display: flex; align-items: flex-start; gap: .65rem; }} .rows b .ic {{ font-size: 1.35rem; line-height: 1.15; color: {DENIM}; flex: none; }}
.rows b .key {{ margin: .38rem .1rem 0; flex: none; }} .rows span {{ color: {INK_2}; max-width: 82ch; }}
.key {{ display: inline-block; width: .8rem; height: .8rem; margin-right: .55rem; border-radius: 2px; }}

.scroll {{ overflow-x: auto; margin: .3rem 0 1.4rem; }}
.tb {{ border-collapse: collapse; width: 100%; font-size: 1rem; font-variant-numeric: tabular-nums; }}
.tb th {{ text-align: right; font-weight: 600; color: {INK_2}; padding: .5rem .8rem; border-bottom: 2px solid {DENIM}; vertical-align: bottom; }}
.tb td {{ text-align: right; padding: .62rem .8rem; border-bottom: 1px solid {LINE}; color: {INK}; }}
.tb th:first-child, .tb td:first-child {{ text-align: left; padding-left: 0; }}
.tb.left {{ min-width: 620px; }}
.tb a {{ color: {DENIM}; }}
.tb.left th, .tb.left td {{ text-align: left; }}
.tb tr.us td {{ font-weight: 700; background: #fdefdc; }} .tb tr.us td:first-child {{ padding-left: .8rem; }}

/* one article, like on a shop page */
.tiles {{ display: grid; grid-template-columns: repeat(auto-fill, 154px); gap: 1.4rem .75rem; margin: 0 0 .4rem; }}
.tile .ph {{ position: relative; aspect-ratio: 2 / 3; background: #ebeae8; overflow: hidden; display: flex; align-items: center; justify-content: center;
  color: {INK_2}; font-size: .9rem; text-align: center; line-height: 1.4; }}
.tile .ph div {{ padding: .6rem; }} .tile .ph b {{ color: {INK}; font-weight: 700; }}
.tile .ph:has(b) {{ align-items: flex-start; padding-top: 3.6rem; box-sizing: border-box; }}
.tile img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.tile .in {{ padding: .55rem 0 .5rem; }}
.tile .nt {{ min-height: 3.75rem; }}
.tile .nm {{ font-size: 1.02rem; font-weight: 600; line-height: 1.25; color: {INK}; overflow-wrap: anywhere; }}
.tile .or {{ font-size: .87rem; line-height: 1.4; color: {INK_2}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.tile .sb {{ font-size: .92rem; line-height: 1.3; color: {INK}; margin-top: .2rem; }}
.tile .as {{ position: absolute; left: 0; right: 0; bottom: 0; background: rgba(255,255,255,.92); color: {INK}; font-size: .8rem; line-height: 1.3; padding: .25rem .3rem; }}
[class*="st-key-tile_"] {{ position: relative; }}
[class*="st-key-tile_"] .tile .sb {{ min-height: 2.6em; }}
[class*="st-key-tile_"] .tile img {{ transition: transform .25s ease-out; }}
[class*="st-key-tile_"]:hover .tile img {{ transform: scale(1.045); }}
/* the View button sits on the photo */
[class*="st-key-tile_"] [class*="_view_"] {{ position: absolute; top: 180px; left: 9px; width: 136px !important; z-index: 2; }}
[class*="st-key-tile_"] [class*="_view_"] button {{ min-height: 2.3rem; padding: .15rem .5rem; background: #fff; }}

/* folded boxes: an arrow at the end shows that they open */
[data-testid="stExpander"] summary::after {{ content: 'expand_more'; font-family: 'Material Symbols Rounded'; font-size: 1.6rem; line-height: 1; color: {DENIM}; margin-left: auto;
  font-feature-settings: 'liga'; transition: transform .2s; }}
[data-testid="stExpander"] details[open] summary::after {{ transform: rotate(180deg); }}

/* the buttons of a table: always visible, in their own line above it, each with its name */
[data-testid="stElementContainer"]:has([data-testid="stDataFrame"]), [data-testid="stDataFrame"]:has([aria-label="Close fullscreen"]) {{ margin-top: 3.8rem; }}
/* the names are on the buttons, so only the question marks keep their pop-up box */
body:not(:has([data-testid="stTooltipIcon"]:hover, [data-testid="stTooltipIcon"]:focus-within)) [role="tooltip"] {{ display: none !important; }}
[data-testid="stDataFrame"] [data-testid="stElementToolbar"] {{ top: -3rem; right: 0; opacity: 1 !important; height: auto; padding: 0; }}
[data-testid="stDataFrame"] [data-testid="stElementToolbarButtonContainer"] {{ gap: .5rem; padding: 0; background: none; box-shadow: none; border: 0; }}
[data-testid="stDataFrame"] [data-testid="stBaseButton-elementToolbar"] {{ display: inline-flex; align-items: center; gap: .4rem; width: auto; min-height: 2.3rem; padding: .2rem .75rem;
  border: 1px solid {LINE}; border-radius: 3px; background: #fff; color: {INK}; white-space: nowrap; }}
[data-testid="stDataFrame"] [data-testid="stBaseButton-elementToolbar"]:hover {{ border-color: {DENIM}; background: {SOFT}; }}
[data-testid="stDataFrame"] [data-testid="stBaseButton-elementToolbar"]::after {{ font-size: .92rem; font-weight: 600; }}
[aria-label="Show/hide columns"]::after {{ content: 'Columns'; }}
[aria-label="Download as CSV"]::after {{ content: 'Download'; }}
[data-testid="stDataFrame"] [aria-label="Search"]::after {{ content: 'Search'; }}
[data-testid="stDataFrame"] [aria-label="Fullscreen"]::after {{ content: 'Full screen'; }}
[data-testid="stDataFrame"] [aria-label="Close fullscreen"]::after {{ content: 'Close'; }}

/* check two pieces: each menu and its photo in one denim frame */
[class*="st-key-pair_"] {{ border: 2px solid {DENIM}; border-top-width: 8px; border-radius: 4px; padding: 1.1rem 1.2rem .5rem; }}
[class*="st-key-pair_"] .tiles {{ grid-template-columns: 190px; justify-content: center; }}
[class*="st-key-pair_"] .tile .in {{ text-align: center; }}

/* shop by type: each button is a photo with its name; colours are round swatches */
[class*="st-key-kind_"] button {{ width: 100%; height: 98px; min-height: 98px; padding: 72px 0 0; border: 0; border-radius: 0; background-color: #ebeae8; background-size: 100% 68px;
  background-position: top; background-repeat: no-repeat; background-clip: border-box; position: relative; }}
[class*="st-key-kind_"] button::before {{ content: ''; position: absolute; left: 0; right: 0; top: 68px; bottom: 0; background: #fff; }}
[class*="st-key-kind_"] button > * {{ position: relative; }}
[class*="st-key-kind_"] button p {{ font-size: .9rem; font-weight: 600; white-space: nowrap; }}
[class*="st-key-kind_"] button[kind="primary"] p {{ color: {INK}; text-decoration: underline; text-decoration-color: {STITCH}; text-decoration-thickness: 3px;
  text-underline-offset: 5px; }}
[class*="st-key-colour_"] button {{ width: 34px; min-width: 34px; height: 34px; min-height: 34px; padding: 0; border-radius: 50%; border: 1px solid #0003; }}
[class*="st-key-colour_"] button p {{ font-size: 0; }}
[class*="st-key-colour_"] button[kind="primary"] {{ outline: 3px solid {STITCH}; outline-offset: 3px; }}
[data-testid="stPageLink"] p {{ color: {DENIM}; font-weight: 700; text-decoration: underline; text-underline-offset: 3px; font-size: 1.06rem; }}
[data-testid="stPageLink"] a {{ padding-left: 0; }}

.stTabs [role="tablist"] {{ gap: 1.8rem; }}
.stTabs [role="tab"] p {{ font-size: 1.1rem; font-weight: 700; }}
.stButton button p {{ font-weight: 600; }}
.foot {{ border-top: 2px dashed {STITCH}; margin-top: 3.5rem; padding: 1.1rem 0 2rem; font-size: .95rem; line-height: 1.5; color: {INK_2}; }}
@media (min-width: 901px) and (max-width: 1340px) {{
  [data-testid="stSidebar"]:not([aria-expanded="false"]) {{ width: 226px !important; }}
  [data-testid="stSidebarContent"] {{ padding-left: 0; padding-right: 0; }}
  [data-testid="stSidebarNavItems"] {{ padding-left: 0; padding-right: 0; }}
  [data-testid="stSidebarNavLink"] {{ margin-left: 0; margin-right: 0; padding-left: .5rem; padding-right: .3rem; }}
  [data-testid="stSidebarHeader"] [data-testid="stSidebarLogo"], [data-testid="stSidebarHeader"] img {{ max-width: none; flex-shrink: 0; }}
  .block-container {{ padding-left: 1.4rem; padding-right: 1.4rem; }}
}}
@media (max-width: 1150px) {{ .shop {{ grid-template-columns: repeat(4, 1fr); }} }}
@media (max-width: 900px) {{
  .hero {{ grid-template-columns: 1fr; padding: 2rem 1.6rem; gap: 1.4rem; }}
  .steps {{ grid-template-columns: 1fr 1fr; }}
  .looks {{ grid-template-columns: 1fr; }}
}}
@media (max-width: 640px) {{
  .block-container {{ padding: 4.4rem 1rem 1.5rem; }}
  .stage {{ gap: .5rem; }} .stage .tile .in {{ padding: .45rem .5rem .6rem; }} .stage .tile .nm {{ font-size: .92rem; }} .stage .tile .sb {{ font-size: .82rem; }}
  .shop {{ grid-template-columns: repeat(3, 1fr); }}
  .pg {{ grid-template-columns: 1fr; gap: .6rem; }} .pg > .ic {{ justify-self: start; }}
  .rows > div {{ grid-template-columns: 1fr; }}
  .nums {{ grid-template-columns: 1fr 1fr; }} .nums b {{ font-size: 1.7rem; }}
  .stTabs [role="tablist"] {{ gap: 1.2rem; }}
  [data-testid="stButtonGroup"] button {{ padding-left: .55rem; padding-right: .55rem; }} [data-testid="stButtonGroup"] button p {{ font-size: .82rem; }}
  [data-testid="stDataFrame"] [data-testid="stElementToolbarButtonContainer"] {{ gap: .3rem; }}
  [data-testid="stDataFrame"] [data-testid="stBaseButton-elementToolbar"] {{ padding: .2rem .4rem; gap: .25rem; }}
  [data-testid="stDataFrame"] [data-testid="stBaseButton-elementToolbar"]::after {{ font-size: .8rem; }}
}}
@media (prefers-reduced-motion: reduce) {{ [class*="st-key-tile_"] .tile img {{ transition: none; }} }}
</style>
"""


def apply_theme() -> None:
    """Add the site's stylesheet."""
    st.html(CSS)


def _html(s: str) -> None:
    """Show a piece of HTML."""
    st.html(s)


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------
def icon(name: str) -> str:
    """One icon from the icon font that Streamlit already loads (Material Symbols)."""
    return f"<i class='ic' aria-hidden='true'>{name}</i>"


def set_icon(name: str) -> None:
    """The icon of the page heading; app.py sets it from the menu, so both always match."""
    st.session_state["_icon"] = name


def page_title(title: str, lead: str = "") -> None:
    """Page heading: the icon of the page in the menu, the title and a short introduction."""
    _html(f"<div class='pg'>{icon(st.session_state.get('_icon', 'checkroom'))}<div><h1>{title}</h1>" + (f"<p>{lead}</p>" if lead else "") + "</div></div>")


def hero(title: str, lead: str, link: str, label: str, cards: Sequence[str]) -> None:
    """The first screen of the home page: a title, one button and three articles that make an outfit."""
    _html(f"<div class='hero'><div><h1>{title}</h1><p>{lead}</p><a class='go' href='{link}' target='_self'>{icon('checkroom')}{label}</a></div>"
          f"<div class='stage'>{''.join(cards[:3])}</div></div>")


def shop_links(items: Sequence[Tuple[str, str, str]]) -> None:
    """Types of clothes as photos that open the model page: (address, article code, name)."""
    _html("<div class='shop'>" + "".join(f"<a href='{u}' target='_self'><img src='{_photo_data(photo_path(c))}' alt=''>{escape(t)}</a>"
                                         for u, c, t in items) + "</div>")


def looks(items: Sequence[Tuple]) -> None:
    """Complete outfits side by side: (article codes, text)."""
    out = []
    for codes, words in items:
        pics = "".join(f"<img src='{_photo_data(photo_path(c))}' alt=''>" for c in codes)
        out.append(f"<div class='look'><div class='pics'>{pics}</div><p>{words}</p></div>")
    _html(f"<div class='looks'>{''.join(out)}</div>")


def steps(items: Sequence[Tuple[str, str, str]]) -> None:
    """The steps of the system in order: (icon, name, one sentence)."""
    _html("<div class='steps'>" + "".join(f"<div>{icon(i)}<b>{t}</b><span class='w'>{w}</span></div>" for i, t, w in items) + "</div>")


def photo_buttons(css: Sequence[Tuple[str, str]]) -> None:
    """Put a photo or a colour on Streamlit buttons: (button key, CSS background)."""
    _html("<style>" + "".join(f".st-key-{k} button, .st-key-{k} button:hover, .st-key-{k} button:focus {{ {rule} }}" for k, rule in css) + "</style>")


def photo_css(article_code) -> str:
    """The CSS background of a type button."""
    return f"background-image: url('{_photo_data(photo_path(article_code))}');"


def heading(title: str, caption: str = "", sign: str = "") -> None:
    """Heading of one part of a page, with the icon of its words (sign = an icon for a title that changes)."""
    _html(f"<div class='hd'><h2>{icon(sign or ICONS[title])}<span>{title}</span></h2>" + (f"<p>{caption}</p>" if caption else "") + "</div>")


def text(body: str) -> None:
    """A paragraph."""
    _html(f"<div class='txt'>{body}</div>")


def caption(body: str) -> None:
    """Small text under a chart or table."""
    _html(f"<div class='cap'>{body}</div>")


def tabs(names: Sequence[str]) -> list:
    """The parts of a page as tabs, each with its icon."""
    return st.tabs([f"{material(t)} {t}" for t in names])


def fold(name: str):
    """A folded box with its icon."""
    return st.expander(name, icon=material(name))


def answer(lines: Sequence[str]) -> None:
    """The main result of a page, one sentence per line."""
    _html(f"<div class='answer'>{icon(ANSWER)}<div>" + "".join(f"<p>{ln}</p>" for ln in lines) + "</div></div>")


def notice(body: str) -> None:
    """A message about missing or partial results."""
    _html(f"<div class='warnbox'>{icon(LIMIT)}<div>{body}</div></div>")


def numbers(items: Sequence[Tuple[str, str, str]]) -> None:
    """A row of figures: (value, what it is, icon)."""
    _html("<div class='nums'>" + "".join(f"<div>{icon(i)}<div><b>{v}</b><span>{label}</span></div></div>" for v, label, i in items) + "</div>")


def rows(items: Sequence[Tuple]) -> None:
    """A list of name + explanation, with the icon of the name (or, for the methods, its colour in the charts)."""
    out = []
    for it in items:
        key = f"<i class='key' style='background:{it[2]}'></i>" if len(it) > 2 else icon(ICONS[it[0]])
        out.append(f"<div><b>{key}{it[0]}</b><span>{it[1]}</span></div>")
    _html(f"<div class='rows'>{''.join(out)}</div>")


def simple_table(head: Sequence[str], body: Sequence[Sequence], ours: int = -1, left: bool = False) -> None:
    """A small table; the row number `ours` is highlighted; left=True for text tables."""
    h = "".join(f"<th scope='col'>{c}</th>" for c in head)
    b = "".join(f"<tr class='{'us' if i == ours else ''}'>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>"
                for i, r in enumerate(body))
    _html(f"<div class='scroll'><table class='tb {'left' if left else ''}'><thead><tr>{h}</tr></thead>"
          f"<tbody>{b}</tbody></table></div>")


def chart(fig) -> None:
    """A Plotly chart as wide as the page, without the Plotly toolbar."""
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, theme=None)


@st.cache_data(show_spinner=False)
def _photo_data(path: str) -> str:
    """A photo as text, so that it can be placed inside HTML.

    The large copy (03_Results/images_large, made by 02_Notebooks/3_HM_Large_Photos_Kaggle.ipynb) is used when it exists.
    Otherwise the 160-pixel copy is enlarged smoothly, because browsers show small photos blurred or blocky."""
    small = Path(path)
    large = small.parent.parent / "images_large" / small.name
    if large.exists():
        data = large.read_bytes()
    else:
        from io import BytesIO
        from PIL import Image, ImageFilter
        with Image.open(small) as im:
            im = im.convert("RGB")
            im = im.resize((im.width * 3, im.height * 3), Image.Resampling.LANCZOS)
        im = im.filter(ImageFilter.UnsharpMask(radius=3, percent=110, threshold=2))
        out = BytesIO()
        im.save(out, "JPEG", quality=84)
        data = out.getvalue()
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


@st.cache_resource(show_spinner=False)
def _same_piece() -> dict:
    """Saved photos by piece: the first 7 digits of an article code are the piece, the last 3 are the colour."""
    from website.components.data_loader import table
    out: dict = {}
    for name in ("rule_item_lookup", "product_performance"):
        t = table(name)
        for code, full in (zip(t["article_code"], t["product_name"]) if t is not None else ()):
            code = str(code).split(".")[0].zfill(10)
            if photo_path(code):
                out.setdefault(code[:7], {})[code] = str(full).rsplit(", ", 1)[-1]
    return out


def stand_in(article_code, name: str) -> Tuple[Optional[str], str]:
    """For an article that has no photo in the H&M data: the photo of the same piece in the closest colour, and that colour."""
    others = _same_piece().get(str(article_code).split(".")[0].zfill(10)[:7], {})
    if not others:
        return None, ""
    colour = str(name).rsplit(", ", 1)[-1].lower()
    close = lambda c: (c.lower() != colour, not set(c.lower().split()) & set(colour.split()), c)
    code = min(others, key=lambda k: close(others[k]))
    return photo_path(code), others[code]


def has_photo(article_code, name: str) -> bool:
    """True when a tile can show the article, or the same piece in another colour."""
    return photo_path(article_code) is not None or stand_in(article_code, name)[0] is not None


def tile_html(article_code, name: str, sub: str = "", aisle: str = "", hidden: Optional[str] = None, show_name: bool = False) -> str:
    """One article: photo, what it is, H&M's name and one short line. hidden = the reason why the photo is not shown;
    the name is then left out too, unless show_name is True."""
    p = None if hidden else photo_path(article_code)
    shown_in = ""
    if not hidden and p is None:
        p, colour = stand_in(article_code, name)
        shown_in = f"<span class='as'>Shown in {escape(colour)}</span>" if p and not str(name).lower().endswith(", " + colour.lower()) else ""
    pic = (f"<img src='{_photo_data(p)}' alt=''>{shown_in}" if p else f"<div><b>Photo hidden</b><br>{hidden}</div>" if hidden else "<div>H&amp;M has no photo of this piece</div>")
    covered = hidden and not show_name
    title = "Hidden piece" if covered else plain_name(name, aisle) if aisle else name
    small = "" if covered or not aisle else str(name).rsplit(", ", 1)[0].strip(" .")
    return (f"<div class='tile'><div class='ph'>{pic}</div><div class='in'><div class='nt'><div class='nm'>{escape(str(title))}</div>"
            f"<div class='or' title='{escape(small)}'>{escape(small) or '&nbsp;'}</div></div>"
            + (f"<div class='sb'>{sub}</div>" if sub else "") + "</div></div>")


def tiles(items: Sequence[Tuple]) -> None:
    """A grid of articles: (article_code, name, short line, type)."""
    if items:
        _html("<div class='tiles'>" + "".join(tile_html(*it) for it in items) + "</div>")


def terms(body: str) -> None:
    """Folded box with the meaning of the words used on the page."""
    st.space("medium")
    with fold("What the words on this page mean"):
        st.markdown(body)


def footer() -> None:
    """The last lines of every page."""
    _html("<div class='foot'>Retail Transaction Analytics and Customer Behavior Analysis<br>Data: "
          "<a href='https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data'>H&M Personalized "
          "Fashion Recommendations</a>, purchases from September 2018 to September 2020.</div>")


def scope_banner() -> None:
    """Warn when the results are not from the full Kaggle run."""
    manifest = metric("pipeline_execution_manifest.json")
    mode = manifest.get("execution_mode")
    if manifest and mode != "full":
        notice(f"These results come from the {mode} run, not the full run on all customers. Run the Kaggle notebook and "
               "unzip hm_results.zip into 03_Results.")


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
        notice("This part has no results yet. Run <code>02_Notebooks/1_HM_Full_Pipeline_Kaggle.ipynb</code> on Kaggle, "
                "then unzip its <code>hm_results.zip</code> into the project's <code>03_Results</code> folder.")
        return False
    return True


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


# Some pieces are not shown right away: their photo and name are hidden, with the reason, until the visitor asks for them.
# The type of clothes decides. Names decide only for tops, and those lists were made by looking at every photo.
HIDDEN_TYPES = (("Swimwear", r"bikini|swim"), ("Nightwear", r"night gown|robe"), ("Tights", r"^underwear tights$"),
                ("Innerwear", r"\bbra\b|underwear"), ("Bodysuit", r"bodysuit"))
WIDE_STRAPS = re.compile(r"^(audrey|amanda|anita|bunny|cartier|dexter|erik|freja|gabbi|goldie|hilton top|jalin|mint tank|mia|mist|moa|"
                         r"olga tank|pinky|spearmint|vanessa)\b", re.IGNORECASE)
THIN_STRAPS = re.compile(r"\bstrap\b|\btube\b|^(asa smock|edc anki)", re.IGNORECASE)


def hidden_reason(product_group, aisle, department="", name="") -> Optional[str]:
    """Why a piece is hidden at first, in a few words; None for everything a shop window would show."""
    kind, name = str(aisle).lower(), str(name)
    for reason, types in HIDDEN_TYPES:
        if re.search(types, kind):
            return reason
    if re.search(r"\bbras?\b|bralet|thong|bikini|swimsuit", name, re.IGNORECASE):
        return "Innerwear"                                            # e.g. a sports bra that H&M lists as a top
    if kind == "unknown" and "linger" in str(department).lower():
        return "Innerwear"
    if kind == "leggings/tights" and re.search(r"\bden\b|stay up|box 4p", name, re.IGNORECASE):
        return "Tights"                                               # packs with a photo of legs on the box
    if kind == "sarong" and re.match(r"b dk and stormy embroidery top|ls sarong|ls birdie", name, re.IGNORECASE):
        return "Swimwear"
    if kind == "vest top":
        return None if WIDE_STRAPS.search(name) else "Strap top"
    if kind in ("top", "t-shirt", "blouse"):
        if re.search(r"\bbody\b", name, re.IGNORECASE):
            return "Bodysuit"
        if THIN_STRAPS.search(name):
            return "Strap top"
    return None


# Plain words for H&M's product types
PLAIN_TYPES = {"Leggings/Tights": "leggings", "Vest top": "vest", "Costumes": "top", "Pyjama bottom": "lounge trousers",
               "Pyjama set": "pyjamas", "Jumpsuit/Playsuit": "jumpsuit", "Hair string": "hair band", "Sarong": "beach wear", "T-shirt": "T-shirt",
               "Unknown": "piece"}


def plain_type(aisle, name="") -> str:
    """The type of clothes in plain words, e.g. 'Leggings/Tights' -> 'leggings'."""
    if str(aisle) in ("Sarong", "Dress"):                             # H&M files a few bags, dresses and tops under these
        for word in ("bag", "dress", "top"):
            if re.search(rf"\b{word}\b", str(name), re.IGNORECASE):
                return word
    return PLAIN_TYPES.get(str(aisle), str(aisle).lower())


def plain_name(name, aisle, inside: bool = False) -> str:
    """What the piece is, for someone who does not know H&M's names: 'Black trousers' (inside a sentence: 'black trousers')."""
    colour = str(name).rsplit(", ", 1)[1] if ", " in str(name) else ""
    full = f"{colour} {plain_type(aisle, name)}".strip()
    return full if inside else full[:1].upper() + full[1:]


def list_name(name, aisle) -> str:
    """The same for lists: type first, then colour and H&M's name: 'Trousers, black (Jade HW Skinny Denim TRS)'."""
    base, colour = str(name).rsplit(", ", 1) if ", " in str(name) else (str(name), "")
    kind = plain_type(aisle, name)
    return f"{kind[:1].upper() + kind[1:]}{', ' + colour if colour else ''} ({base.strip(' .')})"


def is_outerwear(product_group, aisle, department="", name="") -> bool:
    """True for the pieces that are shown right away."""
    return hidden_reason(product_group, aisle, department, name) is None


def is_shown_type(aisle) -> bool:
    """True when a product type may be named on the site (no underwear, swimwear or nightwear)."""
    return not re.search(r"\bbra\b|bikini|swim|underwear|bodysuit|night gown|robe", str(aisle), re.IGNORECASE)


def section_name(name) -> str:
    """H&M section or taste group with a neutral name."""
    return (str(name).replace("Lingeries/Tights", "Innerwear").replace("Children Accessories, Swimwear", "Children Accessories"))


def photo_path(article_code) -> Optional[str]:
    """Path of the small product photo saved by the Kaggle run (03_Results/images/<code>.jpg), or None."""
    from website.components.data_loader import get_tables_dir
    if article_code is None or str(article_code) in ("", "nan", "None"):
        return None
    p = get_tables_dir().parent / "images" / f"{str(article_code).split('.')[0].zfill(10)}.jpg"
    return str(p) if p.exists() else None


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
