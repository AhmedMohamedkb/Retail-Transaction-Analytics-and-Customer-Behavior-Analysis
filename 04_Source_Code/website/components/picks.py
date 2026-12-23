"""The suggestion tool of the website: which clothes can be chosen, and what the trained rules suggest with them.
Used by the home page and by "Try the model". It needs only the small rule tables, never the big basket index."""

from typing import Dict, List, Optional

import pandas as pd
import streamlit as st

from website.components.data_loader import metric, table
from website.components.explorer import cart_taste_segment, hybrid, prepare_rules, suggest
from website.components.ui import has_photo, hidden_reason, photo_path, section_name, tile_html

METHODS = {"Similar shoppers, then everyone": "hybrid", "Similar shoppers only": "taste", "Everyone": "global"}


# H&M's detailed colour names, grouped into the colours a visitor would click
COLOURS = {"Black": ("black",), "White": ("white",), "Grey": ("grey", "silver"), "Beige": ("beige", "khaki", "mole"),
           "Blue": ("blue", "turquoise"), "Green": ("green",), "Red": ("red",), "Pink": ("pink",), "Brown": ("brown", "bronze"),
           "Yellow": ("yellow", "orange", "gold")}


# What each colour looks like on its round button
SWATCHES = {"Black": "#17181b", "White": "#ffffff", "Grey": "#9a9da3", "Beige": "#d9c3a1", "Blue": "#2f5597", "Green": "#4d7a55", "Red": "#b3262e",
            "Pink": "#e59aa9", "Brown": "#7a4e2f", "Yellow": "#e8b93a"}


@st.cache_resource(show_spinner=False)
def articles() -> pd.DataFrame:
    """Every article that appears in a rule. `hidden` = why its photo is hidden at first (None = shown right away)."""
    a = table("rule_item_lookup")
    if a is None:
        return pd.DataFrame()
    a = a.copy()
    a["product_id"] = a["product_id"].astype("int64")
    a["hidden"] = [hidden_reason(*x) for x in zip(a["product_group"], a["aisle"], a["department"], a["product_name"])]
    a["photo"] = [has_photo(c, n) for c, n in zip(a["article_code"], a["product_name"])]
    a["basic_colour"] = [next((k for k, words in COLOURS.items() if any(w in str(c).lower() for w in words)), "Other")
                         for c in a["colour"]]
    return a


@st.cache_resource(show_spinner=False)
def load_rules() -> Dict[str, pd.DataFrame]:
    """The trained article rules, ranked like in the experiment."""
    chosen = metric("rule_evaluation_report.json").get("chosen_settings", {})
    g = table("global_association_rules")
    prior = dict(zip(g["rule_key"], g["confidence"])) if g is not None else {}
    return {"global": prepare_rules(g),
            "taste": prepare_rules(table("taste_association_rules"), prior,
                                   float(chosen.get("taste", {}).get("shrinkage_m", 0) or 0))}


@st.cache_resource(show_spinner=False)
def outfits() -> pd.DataFrame:
    """Pieces to wear with each article, counted from the training baskets (see outfits.py)."""
    o = table("outfit_pairs")
    if o is None:
        return pd.DataFrame(columns=["for_id", "hidden"])
    info = table("rule_item_lookup").set_index("product_id") if table("rule_item_lookup") is not None else None
    o = o.copy()
    o["hidden"] = [hidden_reason("Garment Upper body" if info is None or i not in info.index else info.at[i, "product_group"], t, "", n)
                   for i, t, n in zip(o["product_id"], o["aisle"], o["product_name"])]
    return o


def wear_with(pid: int, k: int = 5) -> pd.DataFrame:
    """Up to k pieces to wear with an article."""
    o = outfits()
    return o[o["for_id"] == int(pid)].head(k)


def _mixed(c: pd.DataFrame) -> List[int]:
    """The same order, but neighbours differ in colour and type, so a page is not six black trousers. Hidden pieces stay last."""
    order: List[int] = []
    for _, part in c.groupby("place", sort=True):
        left = list(zip(part.index, part["basic_colour"], part["aisle"]))
        if not order:                                                 # the best-known blazer opens the shop
            blazers = part[part["aisle"] == "Blazer"]
            if len(blazers):
                first = blazers["baskets"].idxmax()
                left.sort(key=lambda x: x[0] != first)
        recent: List[tuple] = []
        while left:
            colours, types = {x[1] for x in recent[-3:]}, {x[2] for x in recent[-3:]}
            i = next((k for k, x in enumerate(left[:60]) if x[1] not in colours and x[2] not in types),
                     next((k for k, x in enumerate(left[:60]) if x[1] not in colours), 0))
            recent.append(left.pop(i))
            order.append(recent[-1][0])
    return order


@st.cache_resource(show_spinner=False)
def catalogue() -> pd.DataFrame:
    """The clothes a visitor can choose; each has at least one suggestion. Order: pieces with a full outfit, other everyday
    pieces, pieces without a saved photo, and hidden pieces at the very end. The types take turns, so that each page is mixed."""
    a = articles()
    if a.empty:
        return a
    g = load_rules()["global"]
    one = g[g["ant_set"].map(len) == 1].copy()
    one["product_id"] = one["ant_set"].map(lambda s: int(next(iter(s))))
    c = a.merge(one.groupby("product_id")["antecedent_count"].max().rename("baskets"), left_on="product_id", right_index=True)
    o = outfits()
    ready = o[o["hidden"].isna()].groupby("for_id").size() if len(o) else pd.Series(dtype=int)
    c["place"] = 1
    c.loc[c["product_id"].map(ready).fillna(0) >= 3, "place"] = 0
    c.loc[~c["photo"], "place"] = 2
    c.loc[c["hidden"].notna(), "place"] = 3
    c = c.sort_values(["place", "baskets"], ascending=[True, False])
    c["turn"] = c.groupby(["place", "aisle"]).cumcount()
    c = c.sort_values(["place", "turn", "baskets"], ascending=[True, True, False]).reset_index(drop=True)
    return c.loc[_mixed(c)].reset_index(drop=True)


@st.cache_resource(show_spinner=False)
def main_types(least: int = 10) -> List[tuple]:
    """The types of clothes to browse, biggest first, each with the code of one photo: (type, article code)."""
    c = catalogue()
    c = c[c["hidden"].isna() & (c["aisle"] != "Unknown") & c["article_code"].map(lambda x: photo_path(x) is not None)]
    sizes = c["aisle"].value_counts()
    out = []
    for i, k in enumerate(k for k, n in sizes.items() if n >= least):
        part = c[c["aisle"] == k]
        colourful = part[~part["basic_colour"].isin(["Black", "White"])] if i % 2 else part       # not twelve black photos
        out.append((k, (colourful if len(colourful) else part).iloc[0]["article_code"]))
    return out


def taste_group(chosen: List[int]) -> Optional[int]:
    """The taste group of the chosen clothes, found from their sections (like for a new customer)."""
    rep = metric("taste_segmentation_report.json")
    return cart_taste_segment(chosen, articles(), rep["centroids"], rep["groups"]) if rep and chosen else None


def group_name(seg: Optional[int]) -> str:
    """Readable name of a taste group."""
    names = {int(p["segment_id"]): str(p["segment_name"]).split(": ", 1)[-1]
             for p in metric("taste_segmentation_report.json").get("cluster_profiles", [])}
    return section_name(names.get(seg, "–"))


def suggestions(chosen: List[int], method: str = "hybrid", k: int = 5) -> pd.DataFrame:
    """Up to k suggestions for the chosen clothes, with the article details."""
    rules, cart = load_rules(), [str(i) for i in chosen]
    if method == "global":
        rec = suggest(cart, rules["global"], k).assign(source="all customers")
    elif method == "taste":
        rec = suggest(cart, rules["taste"], k, segment_id=taste_group(chosen)).assign(source="taste segment")
    else:
        rec = hybrid(cart, rules["taste"], rules["global"], taste_group(chosen), k)
    if rec.empty:
        return rec
    rec["product_id"] = rec["cons_item"].astype("int64")
    return rec.merge(articles()[["product_id", "product_name", "aisle", "article_code", "hidden"]], on="product_id", how="left")


def how_often(r) -> str:
    """How many shoppers bought the suggestion too, and which shoppers were counted."""
    return f"{100 * r.confidence:.0f} of 100 {'similar ' if r.source == 'taste segment' else ''}shoppers"


def _revealed() -> set:
    """The hidden pieces this visitor asked to see."""
    return st.session_state.setdefault("revealed", set())


def article_tile(r, sub: str, key: str, button: Optional[str] = None, primary: bool = False, show_name: bool = False) -> bool:
    """One article with an optional button. A hidden piece shows the reason, with a View button on the photo.
    True when the main button was pressed."""
    pid, seen = int(r.product_id), _revealed()
    why = r.hidden if isinstance(r.hidden, str) else None
    pressed = False
    with st.container(width=154, gap=None, key=f"tile_{key}_{pid}"):
        st.html(tile_html(r.article_code, r.product_name, sub, r.aisle, why if pid not in seen else None, show_name))
        if button:
            pressed = st.button(button, key=f"{key}_{pid}", type="primary" if primary else "secondary", width="stretch",
                                icon=":material/check:" if primary else ":material/add:")
        if why and st.button("Hide" if pid in seen else "View", key=f"{key}_view_{pid}", width="stretch",
                             icon=":material/visibility_off:" if pid in seen else ":material/visibility:"):
            seen.symmetric_difference_update({pid})
            st.rerun()
    return pressed


def suggestion_tiles(rec: pd.DataFrame, key: str) -> None:
    """The suggested articles in a row, with how often they were bought together."""
    with st.container(horizontal=True, gap=12):
        for r in rec.itertuples():
            article_tile(r, f"{int(r.n_ab):,} baskets had both" if hasattr(r, "n_ab") else how_often(r), key)
