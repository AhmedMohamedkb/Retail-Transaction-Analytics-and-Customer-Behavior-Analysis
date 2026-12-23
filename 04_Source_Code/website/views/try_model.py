"""Try the model: choose a piece and see what the trained rules suggest, or check two pieces."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from src.utils.config import resolve_path
from website.components.data_loader import _results_root
from website.components.explorer import CoOccurrence
from website.components.picks import COLOURS, METHODS, SWATCHES, article_tile, catalogue, group_name, main_types, suggestion_tiles, suggestions, taste_group, wear_with
from website.components.ui import (fold, tabs, answer, caption, heading, list_name, n, notice, page_title, pct, photo_buttons, photo_css, plain_name, plain_type,
                                   simple_table, terms, text, tiles)

page_title("Try the model", "Choose a piece of clothing and see what shoppers bought with it.")

cat = catalogue()
if cat.empty:
    notice("The rules are not in 03_Results yet. Run the Kaggle notebook and unzip hm_results.zip into 03_Results.")
    st.stop()
PER_PAGE = 6
if st.session_state.get("chosen") not in set(cat["product_id"]):
    blazers = cat[cat["aisle"] == "Blazer"]                        # a good first example: a blazer
    st.session_state["chosen"] = int((blazers if len(blazers) else cat).iloc[0].product_id)


def set_filter(name: str, value) -> None:
    """Click a type or a colour (click it again to clear it): back to the first clothes, and choose the first one."""
    st.session_state[name] = None if st.session_state.get(name) == value else value
    st.session_state["page"], st.session_state["follow"] = 0, True


# The photos of the home page open this page with a type, e.g. try_model?type=Blazer
if "type" in st.query_params:
    wanted = st.query_params["type"]
    del st.query_params["type"]
    if wanted in set(cat["aisle"]):
        st.session_state["kind"], st.session_state["colour"], st.session_state["page"], st.session_state["follow"] = wanted, None, 0, True

tab_try, tab_two = tabs(["Get suggestions", "Check two pieces"])

with tab_try:
    heading("1. Choose a piece")
    everyday = cat[cat["hidden"].isna()]
    kinds = main_types()
    kind = st.session_state.get("kind")
    photo_buttons([(f"kind_{i}", photo_css(code)) for i, (_, code) in enumerate(kinds)])
    with st.container(horizontal=True, gap=11):
        for i, (k, _) in enumerate(kinds):
            with st.container(width=66):
                st.button(plain_type(k)[:1].upper() + plain_type(k)[1:], key=f"kind_{i}", type="primary" if k == kind else "secondary", width="stretch",
                          on_click=set_filter, args=("kind", k))
    in_kind = everyday[everyday["aisle"] == kind] if kind else everyday
    colours = [c for c in COLOURS if c in set(in_kind["basic_colour"])]    # only the colours this type really has
    if st.session_state.get("colour") not in colours:
        st.session_state["colour"] = None
    colour = st.session_state["colour"]
    photo_buttons([(f"colour_{c}", f"background: {SWATCHES[c]};") for c in colours])
    with st.container(horizontal=True, gap=12, vertical_alignment="center"):
        for c in colours:
            st.button(c, key=f"colour_{c}", type="primary" if c == colour else "secondary", on_click=set_filter, args=("colour", c))
        if kind or colour:
            if st.button("Show all", icon=":material/close:", type="tertiary"):
                st.session_state["kind"] = st.session_state["colour"] = None
                st.session_state["page"], st.session_state["follow"] = 0, True
                st.rerun()
    shown = cat
    if kind:
        shown = shown[shown["aisle"] == kind]
    if colour:
        shown = shown[shown["basic_colour"] == colour]
    if st.session_state.pop("follow", False) and len(shown) and not isinstance(shown.iloc[0].hidden, str):
        st.session_state["chosen"] = int(shown.iloc[0].product_id)
    pages = max(1, -(-len(shown) // PER_PAGE))
    page = min(st.session_state.get("page", 0), pages - 1)
    if shown.empty:
        text("There is nothing here. Press “Show all”.")
    with st.container(horizontal=True, gap=12):
        for r in shown.iloc[page * PER_PAGE:(page + 1) * PER_PAGE].itertuples():
            on = r.product_id == st.session_state["chosen"]
            if article_tile(r, "", "pick", "Chosen" if on else "Choose", primary=on):
                st.session_state["chosen"] = int(r.product_id)
                st.rerun()
    if pages > 1:
        with st.container(horizontal=True):
            if st.button("Previous", icon=":material/arrow_back:", disabled=page == 0):
                st.session_state["page"] = page - 1
                st.rerun()
            if st.button("More clothes", icon=":material/arrow_forward:", icon_position="right", disabled=page == pages - 1):
                st.session_state["page"] = page + 1
                st.rerun()

    chosen = st.session_state["chosen"]
    mine = cat.set_index("product_id").loc[chosen]
    method = METHODS[st.session_state.get("rule_choice") or list(METHODS)[0]]
    rec = suggestions([chosen], method)
    outfit = wear_with(chosen)
    covered = isinstance(mine.hidden, str) and chosen not in st.session_state.get("revealed", set())
    piece = "a hidden piece" if covered else plain_name(mine.product_name, mine.aisle, inside=True)
    alike = rec[~rec["product_id"].isin(outfit["product_id"])] if len(rec) else rec
    if len(outfit):
        heading("2. To wear with it", f"Your piece: <b>{piece}</b>. These are often in the same basket.")
        suggestion_tiles(outfit, "wear")
        if len(alike):
            heading("You may also like", "Similar pieces and other colours that the same shoppers bought.")
            suggestion_tiles(alike, "rec")
    elif len(alike):
        heading("2. You may also like", f"Your piece: <b>{piece}</b>. Shoppers mostly bought these similar pieces with it.")
        suggestion_tiles(alike, "rec")
    else:
        heading("2. The shop suggests", f"Your piece: <b>{piece}</b>.")
        text("There is no suggestion for this piece. Open “How did it choose?” and learn from everyone, or choose another piece.")
    with fold("How did it choose?"):
        text("<b>To wear with it</b> counts what was in the same baskets as your piece, and keeps only clothes that are worn "
             "together, such as a shirt with trousers.")
        text(f"The table shows the five suggestions of the trained rules, in their own order. This is the model we tested on the Results page. Your piece fits the group <b>{group_name(taste_group([chosen]))}</b>, so the rules of shoppers with that taste come first.")
        st.segmented_control("Learn from", list(METHODS), default=list(METHODS)[0], key="rule_choice")
        if not rec.empty:
            simple_table(["Suggestion", "Confidence", "Lift", "Baskets with both", "Learned from"],
                         [[list_name(r.product_name, r.aisle) if not isinstance(r.hidden, str) or int(r.product_id) in st.session_state.get("revealed", set()) else f"Hidden piece ({r.hidden.lower()})", pct(100 * r.confidence, 0), f"{r.lift:,.0f}×", n(r.cooccurrence_count),
                           "similar shoppers" if r.source == "taste segment" else "everyone"] for r in rec.itertuples()])


@st.cache_resource(show_spinner="Opening the training baskets")
def load_counts():
    """Load the training-basket lists once (shared by all visitors)."""
    return CoOccurrence.load(resolve_path(f"{_results_root()}/explorer"))


with tab_two:
    heading("Do these two go together?", "Counted in every training basket, for all shoppers.")
    co = load_counts()
    if co is None:
        notice("This tool needs the 245 MB basket index (03_Results/explorer), which is only in the full copy of the project. "
               "“Get suggestions” works without it.")
    else:
        p = everyday.drop_duplicates("product_id")
        label = {int(r.product_id): list_name(r.product_name, r.aisle) for r in p.itertuples()}
        info = p.set_index("product_id")
        options = sorted(label, key=lambda i: label[i].lower())        # all shirts together, all trousers together, ...
        a0 = chosen if chosen in label else options[0]
        b0 = next((i for i in outfit["product_id"].tolist() + (rec["product_id"].tolist() if len(rec) else []) if i in label and i != a0),
                  next(i for i in options if i != a0))
        c1, c2 = st.columns(2, gap="medium")
        picked = []
        for column, key, name, start in ((c1, "pair_first", "First piece", a0), (c2, "pair_second", "Second piece", b0)):
            with column.container(key=key):                            # a frame with the menu and, under it, the photo
                i = st.selectbox(name, options, index=options.index(start), format_func=label.get)
                tiles([(info.at[i, "article_code"], info.at[i, "product_name"], "", info.at[i, "aisle"])])
                picked.append(i)
        pa, pb = picked
        if pa == pb:
            text("Choose two different pieces.")
        else:
            d = co.pair(pa, pb)
            word = ("Yes, much more often than by chance" if d["lift"] > 2 else "A little more often than by chance" if d["lift"] > 1.05
                    else "No, less often than by chance" if d["lift"] < 0.95 else "About as often as by chance")
            answer([f"<b>{word}.</b> Of 100 baskets with the first piece, {100 * d['p_b_given_a']:.1f} also have the second. "
                    f"In an average basket it is {100 * d['p_b']:.2f}. {n(d['n_ab'])} baskets had both."])
            seg = [[group_name(int(k)), co.pair(pa, pb, int(k))] for k in co.info["segment_orders"]]
            with fold("The same pair in each customer group"):
                simple_table(["Group", "Of 100 baskets with the first", "Of 100 average baskets", "Lift", "Baskets with both"],
                             [[who, f"{100 * x['p_b_given_a']:.1f}", f"{100 * x['p_b']:.2f}", f"{x['lift']:.1f}×", n(x["n_ab"])] for who, x in seg])
                caption("Groups with only a few baskets give less reliable percentages.")

terms("""
- **Basket**: everything one customer bought on one day.
- **Confidence**: of the baskets with the first piece, the share that also have the second. “24 of 100 shoppers” is a confidence of 24%. The trained rules count only baskets with two or more pieces. “Similar shoppers” counts only the same taste group.
- **Lift**: that share compared with an average basket. Above 1 means they go together more often than by chance.
- **Photo hidden**: innerwear, swimwear, nightgowns, tights, bodysuits and strap tops are covered at first. Press View to see one. The model uses them like any other piece.
- All counts come from the training baskets only, never from the test baskets.
""")
