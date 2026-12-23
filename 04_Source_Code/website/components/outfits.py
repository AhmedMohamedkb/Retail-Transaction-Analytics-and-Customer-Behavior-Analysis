"""What to wear with a piece: articles of a matching kind (a shirt with trousers, a blazer with a skirt) that were often in
the same training basket. Counted once from the basket index and saved as a small table, so the website stays fast.

Run (from 04_Source_Code):  python -m website.components.outfits
Reads:  03_Results/explorer and 03_Results/tables     Writes: 03_Results/tables/outfit_pairs.parquet
"""

import re
from typing import Optional

import pandas as pd

LOWER = ("Trousers", "Shorts", "Skirt", "Leggings/Tights")
UPPER = ("T-shirt", "Top", "Sweater", "Shirt", "Blouse", "Polo shirt", "Vest top")
LAYER = ("Blazer", "Cardigan", "Hoodie", "Jacket", "Coat")
FULL = ("Dress", "Jumpsuit/Playsuit")
EXTRA = ("Belt", "Bag", "Scarf", "Necklace", "Earring", "Sunglasses", "Hat/beanie", "Boots", "Sneakers", "Sandals", "Heeled sandals",
         "Ballerinas", "Pumps", "Flat shoe")
# Kinds that are worn together
WORN_TOGETHER = {frozenset(x) for x in (("lower", "upper"), ("lower", "layer"), ("upper", "layer"), ("full", "layer"),
                                        ("extra", "lower"), ("extra", "upper"), ("extra", "full"), ("extra", "layer"))}
MIN_BASKETS, MIN_LIFT, KEEP = 30, 3.0, 6          # enough baskets, clearly above chance, pieces kept per article


def kind_of(aisle: str) -> Optional[str]:
    """Where a type of clothes is worn: lower, upper, layer, full or extra (None = not part of an outfit)."""
    for kind, names in (("lower", LOWER), ("upper", UPPER), ("layer", LAYER), ("full", FULL), ("extra", EXTRA)):
        if aisle in names:
            return kind
    return None


def worn_together(a: str, b: str) -> bool:
    """True when two types of clothes make an outfit."""
    return frozenset((kind_of(a), kind_of(b))) in WORN_TOGETHER


def base_name(name: str) -> str:
    """The article name without its colour, so that two colours of one piece count as the same piece."""
    return re.sub(r"[^a-z ]", "", str(name).rsplit(",", 1)[0].lower()).strip()


def build_outfits(co, seeds: pd.DataFrame, allowed: pd.Series, hidden: pd.Series) -> pd.DataFrame:
    """For every seed article: up to KEEP pieces to wear with it. Everyday pieces first, then the hidden ones, each by the share
    of baskets; at most two pieces of one type and one colour per piece. `allowed` = has a photo, `hidden` = hidden at first."""
    out = []
    for r in seeds.itertuples():
        if kind_of(r.aisle) is None:
            continue
        c = co.companions(int(r.product_id), None, min_together=MIN_BASKETS, top=500)
        if c.empty:
            continue
        c = c[c["aisle"].map(lambda t: worn_together(r.aisle, t)) & (c["lift"] >= MIN_LIFT) & c["product_id"].map(allowed).fillna(False)]
        c = c.assign(late=c["product_id"].map(hidden).fillna(True).astype(bool), base=c["product_name"].map(base_name))
        c = c.sort_values(["late", "p_b_given_a"], ascending=[True, False]).drop_duplicates("base")
        c = c[c.groupby("aisle").cumcount() < 2].head(KEEP)
        out.append(c.assign(for_id=int(r.product_id), place=range(len(c))))
    cols = ["for_id", "place", "product_id", "product_name", "aisle", "article_code", "n_ab", "p_b_given_a", "lift"]
    return pd.concat(out, ignore_index=True)[cols] if out else pd.DataFrame(columns=cols)


if __name__ == "__main__":
    from src.utils.config import resolve_path
    from website.components.data_loader import _results_root, get_tables_dir
    from website.components.explorer import CoOccurrence
    from website.components.picks import articles
    from website.components.ui import hidden_reason, photo_path

    index = CoOccurrence.load(resolve_path(f"{_results_root()}/explorer"))
    if index is None:
        raise SystemExit("03_Results/explorer is missing: unzip hm_results.zip into 03_Results first.")
    p = index.products.set_index("product_id", drop=False)
    photo = p["article_code"].map(lambda c: photo_path(c) is not None)
    late = pd.Series([hidden_reason(*x) is not None for x in zip(p["product_group"], p["aisle"], p["department"], p["product_name"])],
                     index=p.index)
    pairs = build_outfits(index, articles(), photo, late)
    pairs.to_parquet(get_tables_dir() / "outfit_pairs.parquet", index=False)
    print(f"{len(pairs):,} pieces to wear with {pairs['for_id'].nunique():,} articles")
