"""Data behind the website's "Try the model" page, built at the end of the Kaggle run.

From the TRAINING baskets (each customer's earlier baskets, without the held-out new customers) and the taste
segment of every training customer, it stores two lookup lists:

    article -> the training baskets that contain it
    basket  -> the articles in it

With these lists the website can count, for ANY two articles, how many training baskets contain one, the other and
both, so it can show P(B | A) and lift instantly, for all customers or inside one taste segment.

Article ids go up to ~959 million, so every article gets a small index (0, 1, 2, ... = "pidx", saved in
products.parquet) and the lists use that index.

Output: 03_Results/explorer/ (numpy arrays + article table + info file).
"""

import json
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F


def csr(keys: np.ndarray, values: np.ndarray, n_keys: int):
    """Group values by key: returns (values sorted by key, offsets) so values of key k are vals[off[k]:off[k+1]]."""
    # Sort values by key, count values per key, and turn the counts into start positions
    order = np.argsort(keys, kind="stable")
    counts = np.bincount(keys, minlength=n_keys)
    offsets = np.zeros(n_keys + 1, dtype=np.int64)
    np.cumsum(counts, out=offsets[1:])
    return values[order], offsets


def build_explorer_index(
    spark: SparkSession,
    train_items: DataFrame,
    customer_taste: DataFrame,
    products: DataFrame,
    out_dir: Path,
    n_segments: int,
    min_together: int,
) -> Dict[str, Any]:
    """Write the lookup lists of the training baskets and return the info that is saved with them."""
    # one row per (basket, article) with the basket owner's taste segment; only numbers go to the driver
    pairs = (train_items.select("order_id", "product_id", "customer_id").distinct()
             .join(customer_taste.select("customer_id", "taste_id"), "customer_id", "left")
             .select("order_id", "product_id", F.coalesce("taste_id", F.lit(-1)).cast("int").alias("seg"))
             .toPandas())

    # dense indexes for baskets and articles
    order_ids, o_idx = np.unique(pairs["order_id"].to_numpy(), return_inverse=True)
    prod_ids, p_idx = np.unique(pairs["product_id"].to_numpy(), return_inverse=True)
    o_idx, p_idx = o_idx.astype(np.int32), p_idx.astype(np.int32)
    po_orders, po_off = csr(p_idx, o_idx, len(prod_ids))        # article -> baskets
    op_products, op_off = csr(o_idx, p_idx, len(order_ids))     # basket -> articles
    # taste segment of every basket = segment of its customer (all rows of a basket share it)
    order_seg = np.full(len(order_ids), -1, dtype=np.int8)
    order_seg[o_idx] = pairs["seg"].to_numpy().astype(np.int8)

    # article table with its index and the number of training baskets that contain it
    table = (products.select("product_id", "product_name", "aisle", "department", "product_group", "colour",
                             "article_code")
             .toPandas().set_index("product_id").reindex(prod_ids).reset_index())
    table["pidx"] = np.arange(len(prod_ids), dtype=np.int32)
    table["training_orders"] = np.diff(po_off)
    table = table.sort_values("training_orders", ascending=False)

    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(out_dir / "product_orders.npy", po_orders)
    np.save(out_dir / "product_offsets.npy", po_off)
    np.save(out_dir / "order_products.npy", op_products)
    np.save(out_dir / "order_offsets.npy", op_off)
    np.save(out_dir / "order_taste_segment.npy", order_seg)
    table.to_parquet(out_dir / "products.parquet", index=False)
    seg_orders = np.bincount(order_seg[order_seg >= 0], minlength=n_segments)
    info = {
        "source": "training baskets of the Kaggle run (src/evaluation/explorer_index.py)",
        "training_orders": int(len(order_ids)),
        "training_customers": int(train_items.select("customer_id").distinct().count()),
        "training_lines": int(len(pairs)),
        "articles": int(len(prod_ids)),
        "segment_orders": {str(i): int(n) for i, n in enumerate(seg_orders)},
        "min_orders_together": int(min_together),
    }
    (out_dir / "explorer_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    return info
