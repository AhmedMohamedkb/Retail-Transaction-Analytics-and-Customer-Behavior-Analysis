"""Try the model: build a cart and get suggestions from the trained rules, see what is bought with a product,
and check the chance of any two products in the same order."""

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
from website.components.ui import callout, how_to_read, kpis, n, note, page_header, section

# Page title and short explanation
page_header(
    "Try it",
    "Try the model",
    "Put products in a cart and see what the trained rules suggest next, or ask how likely two products are to be "
    "bought together. All numbers come from the training orders and the rules learned on Kaggle.",
)


@st.cache_resource(show_spinner="Loading the training orders ...")
def load_counts():
    """Load the training-order lists once (shared by all visitors)."""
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
    callout("This page needs the training-order lists. From <code>04_Source_Code</code> run "
            "<code>python -m tools.build_explorer_index</code> (it reads the CSV files in <code>01_Dataset/raw</code>).",
            "warn")
    st.stop()

# Lookup tables: taste segment names and product names
rules = load_rules()
products = co.products
SEG_NAMES = {int(p["segment_id"]): str(p["segment_name"]).split(": ", 1)[-1] for p in taste_rep["cluster_profiles"]}
label_of = dict(zip(products["product_id"].astype(int), products["product_name"].astype(str)))
# Only the 15,000 most-ordered products are offered in the lists
choices = products.head(15000)   # most-ordered products first (covers every product that has a rule)


def pick(label: str, key: str, default: str = "", multi: bool = False, defaults=()):
    """Product chooser (one product, or several with multi=True), most-ordered products first."""
    names = choices["product_name"].tolist()
    if multi:
        return st.multiselect(label, names, default=[d for d in defaults if d in names], key=key,
                              placeholder="Type to search a product ...")
    return st.selectbox(label, names, index=names.index(default) if default in names else 0, key=key)


# product name -> product id
name_to_id = dict(zip(choices["product_name"], choices["product_id"].astype(int)))
# Format a fraction as a percentage
pct = lambda x: f"{100 * x:.1f}%"

# =====================================================================================================================
section(1, "Your cart → what the model suggests next",
        "Choose a few products. The cart is placed in a taste segment from what is in it (like a new customer), "
        "then the rules learned on the training orders suggest the next product.")
# Left: the cart; right: which rules to use
c1, c2 = st.columns([2, 1], gap="large")
with c1:
    cart_names = pick("Products in the cart", "cart", multi=True,
                      defaults=["Organic Strawberries", "Organic Baby Spinach", "Organic Hass Avocado"])
with c2:
    method = st.radio("Rules to use", ["Hybrid (taste segment + all customers)", "Taste segment only",
                                       "All customers (global)"], index=0,
                      help="Hybrid had the highest Hit@5 in the main experiment (taste segments alone were about as good).")

# Turn the chosen names into product ids
cart_ids = [name_to_id[nm] for nm in cart_names]
if not cart_ids:
    note("Add at least one product to the cart.")
else:
    # Find the taste segment of the cart, like for a new customer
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
    kpis([("Taste segment of this cart", SEG_NAMES.get(seg, "–"), "from the departments and organic share of the cart",
           METHOD_COLORS["taste"]),
          ("Suggestions found", f"{len(rec)} of 5", "rules whose 'if' part is all in the cart")])
    if rec.empty:
        callout("No learned rule fits this cart. Rules need a product (or pair) bought together in at least "
                f"{co.info.get('min_orders_together', 150)} training orders; try more common products.", "info")
    else:
        # One table row per suggestion, with the rule behind it
        rows = []
        for i, r in enumerate(rec.itertuples(index=False), 1):
            because = " + ".join(label_of.get(int(x), x) for x in sorted(r.ant_set))
            rows.append({"#": i, "Suggested product": label_of.get(int(r.cons_item), r.cons_item),
                         "Chance": r.confidence, "Because the cart has": because,
                         "Times more likely than usual": r.lift, "Orders seen together": r.cooccurrence_count,
                         "Rule from": r.source})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True, column_config={
            "Chance": st.column_config.ProgressColumn("Chance", format="percent", min_value=0, max_value=1,
                                                      help="Of the training orders that had the 'because' products, "
                                                           "this share also had the suggested product (confidence)."),
            "Times more likely than usual": st.column_config.NumberColumn(format="×%.1f",
                                                                          help="Lift: chance with the cart ÷ chance in any order."),
            "Orders seen together": st.column_config.NumberColumn(format="%d"),
        })
        # Explain the first suggestion in plain words
        top = rec.iloc[0]
        callout(f"<b>Reading the first line:</b> in the training orders that had "
                f"{' + '.join(label_of.get(int(x), x) for x in sorted(top.ant_set))}, "
                f"<b>{100 * top.confidence:.0f} out of 100</b> also had "
                f"{label_of.get(int(top.cons_item), top.cons_item)}, which is <b>{top.lift:.1f} times</b> more often "
                "than in an average order.", "info")
    note(f"These are the same rules the experiment used on Kaggle ({n(len(rules['taste']))} taste-segment rules and "
         f"{n(len(rules['global']))} rules for all customers). Suggestions never repeat a product that is already in "
         "the cart.")

# =====================================================================================================================
section(2, "What is bought with …?",
        "Pick one product: the products that are most often in the same order, counted on every training order.")
# Choose a product, a customer group and the sort order
c1, c2, c3 = st.columns([2, 1.2, 1], gap="medium")
with c1:
    a_name = pick("Product", "comp_a", default="Organic Whole Milk")
with c2:
    seg_opt = st.selectbox("Customers", ["All customers"] + [f"Taste {k}: {v}" for k, v in SEG_NAMES.items()],
                           key="comp_seg")
with c3:
    sort_opt = st.radio("Order by", ["Chance", "Times more likely"], key="comp_sort")
# None = all customers, otherwise the taste segment number
seg_sel = None if seg_opt == "All customers" else int(seg_opt.split(":")[0].split()[1])
# Products most often in the same order as the chosen one
comp = co.companions(name_to_id[a_name], seg_sel, min_together=int(co.info.get("min_orders_together", 150)),
                     sort_by="p_b_given_a" if sort_opt == "Chance" else "lift")
# How many training orders have the chosen product
n_a = len(co.orders_of(name_to_id[a_name], seg_sel))
kpis([("Training orders with this product", n(n_a), seg_opt),
      ("Share of all orders", pct(n_a / max(co.total_orders(seg_sel), 1)), "how common the product is")])
if comp.empty:
    note("No product appears often enough together with this one.")
else:
    # Bar chart and table of the companion products
    comp["label"] = comp["product_name"]
    with st.container(border=True):
        value_col = "p_b_given_a" if sort_opt == "Chance" else "lift"
        fig = ranked_bars(comp, "label", value_col,
                          f"Orders with {a_name}: chance that they also have …" if sort_opt == "Chance"
                          else f"Products bought with {a_name} far more than usual",
                          value_format=".0%" if sort_opt == "Chance" else ".1f", keep_order=True,
                          color=SERIES[0] if sort_opt == "Chance" else SERIES[2])
        st.plotly_chart(fig, use_container_width=True, config=CONFIG)
    st.dataframe(comp.rename(columns={"product_name": "Product", "aisle": "Aisle", "p_b_given_a": "Chance with it",
                                      "p_b": "Chance in any order", "lift": "Times more likely",
                                      "n_ab": "Orders together"})
                 [["Product", "Aisle", "Chance with it", "Chance in any order", "Times more likely", "Orders together"]],
                 hide_index=True, use_container_width=True, column_config={
                     "Chance with it": st.column_config.NumberColumn(format="percent"),
                     "Chance in any order": st.column_config.NumberColumn(format="percent"),
                     "Times more likely": st.column_config.NumberColumn(format="×%.1f")})
    note(f"Only products bought together with it in at least {co.info.get('min_orders_together', 150)} orders "
         "(the same noise floor as the rules).")

# =====================================================================================================================
section(3, "How likely is B when A is in the cart?",
        "Pick any two products. The chance is measured on every training order, for all customers and inside each "
        "taste segment.")
# Choose product A and product B
c1, c2 = st.columns(2, gap="large")
with c1:
    pa = pick("If the cart has (A)", "pair_a", default="Organic Whole Milk")
with c2:
    pb = pick("… how likely is (B)", "pair_b", default="Banana")
# Product ids of A and B
ida, idb = name_to_id[pa], name_to_id[pb]
if ida == idb:
    note("Choose two different products.")
else:
    # Chance of B with A, chance of B alone, and lift, for all customers
    overall = co.pair(ida, idb)
    kpis([("Chance of B when A is in the cart", pct(overall["p_b_given_a"]), "P(B | A), confidence", SERIES[0]),
          ("Chance of B in any order", pct(overall["p_b"]), "P(B), how common B is", "#9a9a93"),
          ("Times more likely", f"×{overall['lift']:.2f}", "lift > 1: bought together more than by chance", SERIES[2]),
          ("Orders with both", n(overall["n_ab"]), f"of {n(overall['n_a'])} orders with A")])
    # Say in words if they are bought together more or less than by chance
    verdict = ("more often than by chance" if overall["lift"] > 1.05 else
               "less often than by chance" if overall["lift"] < 0.95 else "about as often as by chance")
    callout(f"Of every 100 orders with <b>{pa}</b>, about <b>{100 * overall['p_b_given_a']:.0f}</b> also have "
            f"<b>{pb}</b>, against {100 * overall['p_b']:.0f} in an average order: they are bought together "
            f"<b>{verdict}</b>. The other way round, {100 * overall['p_a_given_b']:.0f} of every 100 orders with {pb} "
            f"have {pa}.", "info")
    # The same numbers inside every taste segment
    rows = [{"Customers": "All customers", **overall}]
    for sid, nm in SEG_NAMES.items():
        rows.append({"Customers": f"Taste {sid}: {nm}", **co.pair(ida, idb, sid)})
    by_seg = pd.DataFrame(rows)
    st.dataframe(by_seg.rename(columns={"p_b_given_a": "Chance of B with A", "p_b": "Chance of B in any order",
                                        "lift": "Times more likely", "n_ab": "Orders with both", "n_a": "Orders with A"})
                 [["Customers", "Chance of B with A", "Chance of B in any order", "Times more likely",
                   "Orders with both", "Orders with A"]],
                 hide_index=True, use_container_width=True, column_config={
                     "Chance of B with A": st.column_config.ProgressColumn(format="percent", min_value=0,
                                                                           max_value=float(max(by_seg["p_b_given_a"].max(), 1e-9))),
                     "Chance of B in any order": st.column_config.NumberColumn(format="percent"),
                     "Times more likely": st.column_config.NumberColumn(format="×%.2f")})
    note("The same pair can be much more (or less) likely inside one taste segment: this is why the project mines "
         "rules per segment. Segments with few orders with A give less reliable percentages.")

# Help box
how_to_read(
    "- **Chance (confidence)**: of the training orders that contain A, the share that also contain B.\n"
    "- **Chance in any order (support of B)**: how common B is in general.\n"
    "- **Times more likely (lift)**: chance with A ÷ chance in any order. Above 1 = bought together more than by chance.\n"
    "- **Taste segment of a cart**: the K-Means segment whose centre (share of items per department + organic share) "
    "is closest to the cart. This is how new customers are served in the experiment.\n"
    "- Counts use the training orders only (each customer's earlier orders), never the test orders."
)
