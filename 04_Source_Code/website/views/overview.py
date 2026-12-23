"""Home: what the project does, one example, who it helps, the answer and how it works."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from urllib.parse import quote

from website.components.charts import plot_hits
from website.components.data_loader import metric, table
from website.components.findings import comparison, popularity
from website.components.outfits import kind_of
from website.components.picks import catalogue, main_types, wear_with
from website.components.icons import BASKET, BEST, BOUGHT, DATA
from website.components.ui import (chart, heading, hero, looks, notice, pct, photo_path, plain_name, plain_type, rows, shop_links, short, numbers, steps,
                                   text, tile_html)

kpi = metric("retail_kpi_summary.json")
cat = catalogue()


def outfit_of(pid: int, used: set) -> list:
    """Two everyday pieces of two different kinds to wear with an article, with a photo and not shown before."""
    w = wear_with(pid, 6)
    w = w[w["hidden"].isna() & w["article_code"].map(lambda c: photo_path(c) is not None) & ~w["product_id"].isin(used)]
    first = w.head(1)
    other = w[w["aisle"].map(kind_of) != kind_of(first.iloc[0].aisle)].head(1) if len(first) else first
    return list(first.itertuples()) + list(other.itertuples())


# ---------------------------------------------------------------- the first screen: one real outfit
if cat.empty:
    notice("The results are not in 03_Results yet. Run the Kaggle notebook and unzip hm_results.zip into 03_Results.")
    st.stop()
star = cat[cat["aisle"] == "Blazer"].iloc[0]
with_it = [r for r in wear_with(star.product_id, 6).itertuples() if not isinstance(r.hidden, str)]
with_it = with_it[:1] + [r for r in with_it[1:] if kind_of(r.aisle) != kind_of(with_it[0].aisle)][:1]
comp, comp_type, pop = comparison(), comparison("_category"), popularity()
hit = comp.get("Hit@5, returning (%)")
base = pop["returning_customers"]["hit_rate_at_5_pct"] if pop else None
hero("Bought a blazer? This goes with it.",
     f"Learned from {short(metric('pipeline_execution_manifest.json').get('chronological_split', {}).get('train_orders'))} real H&M shopping baskets.",
     "try_model", "Choose your piece",
     [tile_html(star.article_code, star.product_name, "You choose this", star.aisle)]
     + [tile_html(r.article_code, r.product_name, f"{int(r.n_ab):,} baskets had both", r.aisle) for r in with_it])
numbers([(short(kpi.get("total_items")), "pieces bought", BOUGHT), (short(kpi.get("total_orders")), "shopping baskets", BASKET),
         ("34.56 GB", "of H&M data", DATA)]
        + ([(f"{hit['global'] / base:.0f} times", "as many hits as best sellers", BEST)] if hit and base else []))

heading("Start with a type")
shop_links([(f"try_model?type={quote(k)}", code, plain_type(k)[:1].upper() + plain_type(k)[1:]) for k, code in main_types()[:8]])

# ---------------------------------------------------------------- more outfits
used, shown = {int(star.product_id)} | {int(r.product_id) for r in with_it}, []
for kind in ("Trousers", "Skirt", "Shorts", "Sweater", "Cardigan", "Blouse", "Shirt", "T-shirt", "Top", "Leggings/Tights"):
    for r in cat[(cat["aisle"] == kind) & (cat["place"] == 0)].head(40).itertuples():
        two = outfit_of(r.product_id, used)
        colours = {str(x.product_name).rsplit(" ", 1)[-1] for x in (r, *two)}          # black alone looks dull
        if len(two) == 2 and len(colours) >= 2 and photo_path(r.article_code):
            used |= {int(r.product_id), *[int(x.product_id) for x in two]}
            shown.append(([r.article_code, *[x.article_code for x in two]],
                          f"<b>{plain_name(r.product_name, r.aisle)}</b> with {plain_name(two[0].product_name, two[0].aisle, inside=True)} "
                          f"and {plain_name(two[1].product_name, two[1].aisle, inside=True)}"))
            break
    if len(shown) == 3:
        break
if len(shown) == 3:
    heading("Outfits shoppers put together", "The first piece, with two that shoppers often bought with it.")
    looks(shown)

# ---------------------------------------------------------------- the research question and the answer
if hit and base and comp_type:
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        heading("Do the suggestions work?")
        text("We took customers' last baskets, hid one piece from each and let the system guess it. It had never seen those baskets.")
        text(f"The learned rules found it in <b>{pct(hit['global'], 1)}</b> of baskets, and showing best sellers found it in {pct(base, 1)}.")
        st.page_link("views/experiment.py", label="See the full results", icon=":material/arrow_forward:")
    with right:
        chart(plot_hits(base, hit))
    new, prof = comp_type["Hit@5, new customers (%)"], table("cluster_profiles")
    heading("Should each group of customers get its own suggestions?")
    lines = [("Customers we know", f"No need. Separate suggestions change almost nothing ({pct(hit['hybrid'], 1)} against {pct(hit['global'], 1)})."),
             ("New customers", f"It helps to find the right type of clothes ({pct(new['hybrid'], 1)} against {pct(new['global'], 1)}), but not the exact piece.")]
    if prof is not None:
        top = prof.sort_values("total_segment_recorded_value", ascending=False).iloc[0]
        money = 100 * top.total_segment_recorded_value / prof["total_segment_recorded_value"].sum()
        lines.append(("Marketing", f"The groups are useful on their own: {top.customer_share_pct:.0f}% of customers bring {money:.0f}% of the money."))
    rows(lines)

# ---------------------------------------------------------------- the pipeline
heading("How it works")
steps([("cleaning_services", "Collect and clean", "Spark reads the H&M files and 105,100 photos, checks every row and builds the baskets."),
       ("groups", "Group customers", "K-Means puts similar shoppers together by how much they buy, and again by what they like."),
       ("shopping_basket", "Find what goes together", "FP-Growth finds the clothes that are often bought on the same day."),
       ("fact_check", "Test", "Each method guesses one hidden piece in baskets it has never seen.")])
