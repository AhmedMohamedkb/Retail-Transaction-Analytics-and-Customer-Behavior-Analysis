"""Try the model: build a basket and get suggestions from the trained rules, see what is bought with an article,
and check the chance of any two articles in the same basket."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from src.utils.config import resolve_path
from website.components.charts import CONFIG, METHOD_COLORS, SERIES, ranked_bars
from website.components.data_loader import _results_root, metric, table
from website.components.explorer import CoOccurrence, cart_taste_segment, hybrid, prepare_rules, suggest
from website.components.ui import callout, how_to_read, is_outerwear, kpis, n, note, page_header, photo_strip, section

# Page title and short explanation
page_header(
    "Try it",
    "Try the model",
    "Put H&M articles in a basket and see what the trained rules suggest next, or ask how likely two articles are to "
    "be bought on the same day. All numbers come from the training baskets and the rules learned on Kaggle.",
)


@st.cache_resource(show_spinner="Loading the training baskets ...")
def load_counts():
    """Load the training-basket lists once (shared by all visitors)."""
    return CoOccurrence.load(resolve_path(f"{_results_root()}/explorer"))


@st.cache_resource(show_spinner="Loading the trained rules ...")
def load_rules():
    """Load the trained rules once, ranked like in the experiment."""
    rep = metric("rule_evaluation_report.json")
    chosen = rep.get("chosen_settings", {})
    g = table("global_association_rules")
    prior = dict(zip(g["rule_key"], g["confidence"])) if g is not None else {}
    return {
        "global": prepare_rules(g),
        "taste": prepare_rules(table("taste_association_rules"), prior,
                               float(chosen.get("taste", {}).get("shrinkage_m", 0) or 0)),
    }


# Load the data; stop with a message if it is missing
co = load_counts()
taste_rep = metric("taste_segmentation_report.json")
if co is None or not taste_rep:
    callout("This page needs the training-basket lists that the Kaggle run writes to <code>03_Results/explorer</code>. "
            "Run <code>02_Notebooks/1_HM_Full_Pipeline_Kaggle.ipynb</code> and unzip <code>hm_results.zip</code> into "
            "<code>03_Results</code>.", "warn")
    st.stop()

# Lookup tables: taste segment names, article names and photos
rules = load_rules()
products = co.products
SEG_NAMES = {int(p["segment_id"]): str(p["segment_name"]).split(": ", 1)[-1] for p in taste_rep["cluster_profiles"]}
# Only the 15,000 most-bought articles are offered in the lists (covers every article that has a rule)
choices = products.head(15000).copy()
# The same name can exist twice (same product and colour, other article): add the id to keep every label unique
dup = choices["product_name"].duplicated(keep=False)
choices["label"] = choices["product_name"].where(~dup, choices["product_name"] + " #" + choices["product_id"].astype(str))
label_of = dict(zip(products["product_id"].astype("int64"), products["product_name"].astype(str)))
label_of.update(dict(zip(choices["product_id"].astype("int64"), choices["label"])))
code_of = dict(zip(products["product_id"].astype("int64"), products["article_code"]))
# article label -> article id
name_to_id = dict(zip(choices["label"], choices["product_id"].astype("int64")))
names = choices["label"].tolist()


def pick(label: str, key: str, default: str = "", multi: bool = False, defaults=()):
    """Article chooser (one article, or several with multi=True), most-bought articles first."""
    if multi:
        return st.multiselect(label, names, default=[d for d in defaults if d in names], key=key,
                              placeholder="Type to search an article ...")
    return st.selectbox(label, names, index=names.index(default) if default in names else 0, key=key)


def photos(ids, captions=None) -> None:
    """Photos of the given articles (when the Kaggle run saved them)."""
    ids = [int(i) for i in ids]
    photo_strip([(code_of.get(i), (captions or {}).get(i, label_of.get(i, str(i)))) for i in ids])


# Starting choices taken from the data: the "if" part of the strongest rule, and the best seller
# Starting examples use outer clothes only (no underwear or swimwear)
outer_ids = {int(r.product_id) for r in products.itertuples(index=False)
             if is_outerwear(r.product_group, r.aisle, r.department)}
choice_ids = set(name_to_id.values())                       # articles offered in the lists
start_cart = []
for r in rules["global"].itertuples(index=False):
    items = [int(x) for x in r.ant_set] + [int(r.cons_item)]
    if all(i in outer_ids and i in choice_ids for i in items):
        start_cart = [label_of.get(i) for i in sorted(int(x) for x in r.ant_set)]
        break
outer_names = [nm for nm in names if name_to_id[nm] in outer_ids]
top_name = outer_names[0] if outer_names else (names[0] if names else "")
# Format a fraction as a percentage
pct = lambda x: f"{100 * x:.1f}%"

# =====================================================================================================================
section(1, "Your basket → what the model suggests next",
        "Choose a few articles. The basket is placed in a taste segment from what is in it (like a new customer), "
        "then the rules learned on the training baskets suggest the next article.")
# Left: the basket; right: which rules to use
c1, c2 = st.columns([2, 1], gap="large")
with c1:
    cart_names = pick("Articles in the basket", "cart", multi=True, defaults=start_cart)
with c2:
    method = st.radio("Rules to use", ["Hybrid (taste segment + all customers)", "Taste segment only",
                                       "All customers (global)"], index=0,
                      help="The four methods are compared on the test baskets in the Main Experiment page.")

# Turn the chosen names into article ids
cart_ids = [name_to_id[nm] for nm in cart_names]
if not cart_ids:
    note("Add at least one article to the basket.")
else:
    photos(cart_ids)
    # Find the taste segment of the basket, like for a new customer
    seg = cart_taste_segment(cart_ids, products, taste_rep["centroids"], taste_rep["groups"])
    cart = [str(i) for i in cart_ids]
    # Get up to 5 suggestions from the chosen rules
    if method.startswith("Hybrid"):
        rec = hybrid(cart, rules["taste"], rules["global"], seg)
    elif method.startswith("Taste"):
        rec = suggest(cart, rules["taste"], segment_id=seg).assign(source="taste segment")
    else:
        rec = suggest(cart, rules["global"]).assign(source="all customers")
    # Show the segment and how many suggestions were found
    kpis([("Taste segment of this basket", SEG_NAMES.get(seg, "–"), "from the sections of the articles in the basket",
           METHOD_COLORS["taste"]),
          ("Suggestions found", f"{len(rec)} of 5", "rules whose 'if' part is all in the basket")])
    if rec.empty:
        callout("No learned rule fits this basket. Rules need an article (or pair) bought together in at least "
                f"{co.info.get('min_orders_together', 150)} training baskets; try more common articles.", "info")
    else:
        st.markdown("**Suggested next**")
        photos([int(x) for x in rec["cons_item"]])
        # One table row per suggestion, with the rule behind it
        rows = []
        for i, r in enumerate(rec.itertuples(index=False), 1):
            because = " + ".join(label_of.get(int(x), x) for x in sorted(r.ant_set))
            rows.append({"#": i, "Suggested article": label_of.get(int(r.cons_item), r.cons_item),
                         "Chance": r.confidence, "Because the basket has": because,
                         "Times more likely than usual": r.lift, "Baskets seen together": r.cooccurrence_count,
                         "Rule from": r.source})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True, column_config={
            "Chance": st.column_config.ProgressColumn("Chance", format="percent", min_value=0, max_value=1,
                                                      help="Of the training baskets that had the 'because' articles, "
                                                           "this share also had the suggested article (confidence)."),
            "Times more likely than usual": st.column_config.NumberColumn(format="×%.1f",
                                                                          help="Lift: chance with the basket ÷ chance in any basket."),
            "Baskets seen together": st.column_config.NumberColumn(format="%d"),
        })
        # Explain the first suggestion in plain words
        top = rec.iloc[0]
        callout(f"<b>Reading the first line:</b> in the training baskets that had "
                f"{' + '.join(label_of.get(int(x), x) for x in sorted(top.ant_set))}, "
                f"<b>{100 * top.confidence:.0f} out of 100</b> also had "
                f"{label_of.get(int(top.cons_item), top.cons_item)}, which is <b>{top.lift:.1f} times</b> more often "
                "than in an average basket.", "info")
    note(f"These are the same rules the experiment used on Kaggle ({n(len(rules['taste']))} taste-segment rules and "
         f"{n(len(rules['global']))} rules for all customers). Suggestions never repeat an article that is already in "
         "the basket.")

# =====================================================================================================================
section(2, "What is bought with …?",
        "Pick one article: the articles most often bought on the same day, counted on every training basket.")
# Choose an article, a customer group and the sort order
c1, c2, c3 = st.columns([2, 1.2, 1], gap="medium")
with c1:
    a_name = pick("Article", "comp_a", default=top_name)
with c2:
    seg_opt = st.selectbox("Customers", ["All customers"] + [f"Taste {k}: {v}" for k, v in SEG_NAMES.items()],
                           key="comp_seg")
with c3:
    sort_opt = st.radio("Order by", ["Chance", "Times more likely"], key="comp_sort")
# None = all customers, otherwise the taste segment number
seg_sel = None if seg_opt == "All customers" else int(seg_opt.split(":")[0].split()[1])
# Articles most often in the same basket as the chosen one
comp = co.companions(name_to_id[a_name], seg_sel, min_together=int(co.info.get("min_orders_together", 150)),
                     sort_by="p_b_given_a" if sort_opt == "Chance" else "lift")
# How many training baskets have the chosen article
n_a = len(co.orders_of(name_to_id[a_name], seg_sel))
photos([name_to_id[a_name]])
kpis([("Training baskets with this article", n(n_a), seg_opt),
      ("Share of all baskets", pct(n_a / max(co.total_orders(seg_sel), 1)), "how common the article is")])
if comp.empty:
    note("No article appears often enough together with this one.")
else:
    photos(comp["product_id"].head(6))
    # Bar chart and table of the companion articles
    comp["label"] = comp["product_id"].astype("int64").map(label_of)
    with st.container(border=True):
        value_col = "p_b_given_a" if sort_opt == "Chance" else "lift"
        fig = ranked_bars(comp, "label", value_col,
                          f"Baskets with {a_name}: chance that they also have …" if sort_opt == "Chance"
                          else f"Articles bought with {a_name} far more than usual",
                          value_format=".0%" if sort_opt == "Chance" else ".1f", keep_order=True,
                          color=SERIES[0] if sort_opt == "Chance" else SERIES[2])
        st.plotly_chart(fig, use_container_width=True, config=CONFIG)
    st.dataframe(comp.rename(columns={"label": "Article", "aisle": "Product type", "p_b_given_a": "Chance with it",
                                      "p_b": "Chance in any basket", "lift": "Times more likely",
                                      "n_ab": "Baskets together"})
                 [["Article", "Product type", "Chance with it", "Chance in any basket", "Times more likely",
                   "Baskets together"]],
                 hide_index=True, use_container_width=True, column_config={
                     "Chance with it": st.column_config.NumberColumn(format="percent"),
                     "Chance in any basket": st.column_config.NumberColumn(format="percent"),
                     "Times more likely": st.column_config.NumberColumn(format="×%.1f")})
    note(f"Only articles bought together with it in at least {co.info.get('min_orders_together', 150)} baskets "
         "(the same noise floor as the rules).")

# =====================================================================================================================
section(3, "How likely is B when A is in the basket?",
        "Pick any two articles. The chance is measured on every training basket, for all customers and inside each "
        "taste segment.")
# Starting pair: the best seller and its strongest companion
default_b = names[1] if len(names) > 1 else top_name
first_comp = co.companions(name_to_id[top_name], None, min_together=1, top=30) if top_name else pd.DataFrame()
if not first_comp.empty:
    outer_comp = first_comp[first_comp["product_id"].astype("int64").isin(outer_ids)]
    if not outer_comp.empty:
        default_b = label_of.get(int(outer_comp.iloc[0]["product_id"]), default_b)
# Choose article A and article B
c1, c2 = st.columns(2, gap="large")
with c1:
    pa = pick("If the basket has (A)", "pair_a", default=top_name)
with c2:
    pb = pick("… how likely is (B)", "pair_b", default=default_b)
# Article ids of A and B
ida, idb = name_to_id[pa], name_to_id[pb]
if ida == idb:
    note("Choose two different articles.")
else:
    photos([ida, idb], {ida: f"A · {pa}", idb: f"B · {pb}"})
    # Chance of B with A, chance of B alone, and lift, for all customers
    overall = co.pair(ida, idb)
    kpis([("Chance of B when A is in the basket", pct(overall["p_b_given_a"]), "P(B | A), confidence", SERIES[0]),
          ("Chance of B in any basket", pct(overall["p_b"]), "P(B), how common B is", "#9a9a93"),
          ("Times more likely", f"×{overall['lift']:.2f}", "lift > 1: bought together more than by chance", SERIES[2]),
          ("Baskets with both", n(overall["n_ab"]), f"of {n(overall['n_a'])} baskets with A")])
    # Say in words if they are bought together more or less than by chance
    verdict = ("more often than by chance" if overall["lift"] > 1.05 else
               "less often than by chance" if overall["lift"] < 0.95 else "about as often as by chance")
    callout(f"Of every 100 baskets with <b>{pa}</b>, about <b>{100 * overall['p_b_given_a']:.1f}</b> also have "
            f"<b>{pb}</b>, against {100 * overall['p_b']:.2f} in an average basket: they are bought together "
            f"<b>{verdict}</b>. The other way round, {100 * overall['p_a_given_b']:.1f} of every 100 baskets with {pb} "
            f"have {pa}.", "info")
    # The same numbers inside every taste segment
    rows = [{"Customers": "All customers", **overall}]
    for sid, nm in SEG_NAMES.items():
        rows.append({"Customers": f"Taste {sid}: {nm}", **co.pair(ida, idb, sid)})
    by_seg = pd.DataFrame(rows)
    st.dataframe(by_seg.rename(columns={"p_b_given_a": "Chance of B with A", "p_b": "Chance of B in any basket",
                                        "lift": "Times more likely", "n_ab": "Baskets with both", "n_a": "Baskets with A"})
                 [["Customers", "Chance of B with A", "Chance of B in any basket", "Times more likely",
                   "Baskets with both", "Baskets with A"]],
                 hide_index=True, use_container_width=True, column_config={
                     "Chance of B with A": st.column_config.ProgressColumn(format="percent", min_value=0,
                                                                           max_value=float(max(by_seg["p_b_given_a"].max(), 1e-9))),
                     "Chance of B in any basket": st.column_config.NumberColumn(format="percent"),
                     "Times more likely": st.column_config.NumberColumn(format="×%.2f")})
    note("The same pair can be much more (or less) likely inside one taste segment: this is why the project mines "
         "rules per segment. Segments with few baskets with A give less reliable percentages.")

# Help box
how_to_read(
    "- **Basket** = everything one customer bought on one day. **Article** = one product in one colour.\n"
    "- **Chance (confidence)**: of the training baskets that contain A, the share that also contain B.\n"
    "- **Chance in any basket (support of B)**: how common B is in general.\n"
    "- **Times more likely (lift)**: chance with A ÷ chance in any basket. Above 1 = bought together more than by chance.\n"
    "- **Taste segment of a basket**: the K-Means segment whose centre (share of items per section) is closest to the "
    "basket. This is how new customers are served in the experiment.\n"
    "- Counts use the training baskets only (each customer's earlier baskets), never the test baskets."
)
