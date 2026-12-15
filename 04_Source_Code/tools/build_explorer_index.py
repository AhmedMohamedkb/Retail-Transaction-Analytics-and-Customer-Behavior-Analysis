"""Builds the data behind the website's "Try the model" page.

From the six raw CSV files in 01_Dataset/raw it rebuilds the TRAINING orders exactly as the pipeline does (each
customer's earlier orders, without the 10% held-out new customers), places every training customer in their taste
segment with the K-Means centroids saved by the Kaggle run, and stores two lookup lists:

    product -> the training orders that contain it
    order   -> the products in it

With these lists the website can count, for ANY two products, how many training orders contain one, the other and
both, so it can show P(B | A) and lift instantly, for all customers or inside one taste segment.

Checks before anything is written (the run stops if one fails):
    - number of training customers and orders = the Kaggle run manifest
    - size of every taste segment = the Kaggle taste report (customers assigned by nearest centroid)

Run from 04_Source_Code:  python -m tools.build_explorer_index
Output: 03_Results/explorer/  (about 250 MB, numpy arrays + product table)
"""

import json
import sys
from pathlib import Path

# Make the project modules importable when this file is run directly
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.utils.config import get_active_mode_config, load_config, resolve_path  # noqa: E402


def held_out_users(raw: Path, pct: int) -> set:
    """Customers held out as 'new' by the pipeline (same Spark hash: pmod(xxhash64(customer_id), 100) < pct)."""
    from pyspark.sql import functions as F
    from src.evaluation.temporal_eval import is_new_customer
    from src.utils.spark_session import get_spark_session

    # Apply the same hash rule as the pipeline to every customer id
    spark = get_spark_session()
    users = (spark.read.csv(str(raw / "orders.csv"), header=True).select(
        F.trim("user_id").cast("long").cast("string").alias("customer_id")).distinct()
        .filter(is_new_customer(pct)))
    # Collect the ids as Python numbers
    out = set(int(x) for x in users.toPandas()["customer_id"])
    spark.stop()
    return out


def csr(keys: np.ndarray, values: np.ndarray, n_keys: int):
    """Group values by key: returns (values sorted by key, offsets) so values of key k are vals[off[k]:off[k+1]]."""
    # Sort values by key, count values per key, and turn the counts into start positions
    order = np.argsort(keys, kind="stable")
    counts = np.bincount(keys, minlength=n_keys)
    offsets = np.zeros(n_keys + 1, dtype=np.int64)
    np.cumsum(counts, out=offsets[1:])
    return values[order], offsets


def main() -> None:
    """Rebuild the training orders, check them against the Kaggle run and write the lookup lists."""
    # Folders and the two Kaggle reports used for the checks
    cfg = load_config()
    raw = resolve_path(cfg["paths"]["local_raw_dir"])
    metrics = resolve_path(cfg["paths"]["outputs_metrics_dir"])
    out_dir = metrics.parent / "explorer"
    manifest = json.loads((metrics / "pipeline_execution_manifest.json").read_text(encoding="utf-8"))
    taste = json.loads((metrics / "taste_segmentation_report.json").read_text(encoding="utf-8"))
    # Share of customers held out as new
    pct = int(get_active_mode_config(cfg, "full").get("new_customer_pct", 10))

    print("Held-out (new) customers ...", flush=True)
    new_users = held_out_users(raw, pct)

    print("Reading orders and products ...", flush=True)
    # Training orders = earlier ('prior') orders of customers who are not held out
    orders = pd.read_csv(raw / "orders.csv", usecols=["order_id", "user_id", "eval_set"])
    train_orders = orders[(orders["eval_set"] == "prior") & ~orders["user_id"].isin(new_users)]
    # Products with aisle, department and organic flag
    products = pd.read_csv(raw / "products.csv")
    aisles = pd.read_csv(raw / "aisles.csv")
    departments = pd.read_csv(raw / "departments.csv")
    products = products.merge(aisles, on="aisle_id", how="left").merge(departments, on="department_id", how="left")
    products["aisle"] = products["aisle"].fillna("missing")
    products["department"] = products["department"].fillna("missing")
    products["is_organic"] = products["product_name"].str.lower().str.contains("organic", regex=False)

    # Products of the training orders, each product once per order
    items = pd.read_csv(raw / "order_products__prior.csv", usecols=["order_id", "product_id"],
                        dtype={"order_id": np.int32, "product_id": np.int32})
    items = items.merge(train_orders[["order_id", "user_id"]], on="order_id", how="inner")
    items = items.drop_duplicates(["order_id", "product_id"])

    # Stop if the counts differ from the Kaggle run
    split = manifest["chronological_split"]
    n_cust, n_ord = items["user_id"].nunique(), items["order_id"].nunique()
    if (n_cust, n_ord) != (split["train_customers"], split["train_orders"]):
        sys.exit(f"Training data does not match the Kaggle run: {n_cust:,} customers / {n_ord:,} orders vs "
                 f"{split['train_customers']:,} / {split['train_orders']:,}. Nothing written.")
    print(f"Training orders match the Kaggle run: {n_ord:,} orders, {n_cust:,} customers, {len(items):,} items",
          flush=True)

    # ---- taste segment of every training customer (nearest saved centroid, same features as the pipeline)
    groups = taste["groups"]
    meta = products.set_index("product_id")
    # Department and organic flag of every item
    dept = meta["department"].reindex(items["product_id"]).to_numpy()
    org = meta["is_organic"].reindex(items["product_id"]).to_numpy().astype(float)
    feats = pd.DataFrame({"user_id": items["user_id"].to_numpy(), "organic_share": org})
    for g in groups:
        feats[g] = (dept == g).astype(float)
    # Per customer: share of items per department + organic share
    per_user = feats.groupby("user_id").mean()
    X = per_user[groups + ["organic_share"]].to_numpy()
    # Nearest centroid = the customer's taste segment
    C = np.asarray(taste["centroids"], dtype=float)
    user_seg = pd.Series(((X[:, None, :] - C[None, :, :]) ** 2).sum(axis=2).argmin(axis=1), index=per_user.index)
    # Stop if the segment sizes differ from the Kaggle run
    sizes = user_seg.value_counts().sort_index()
    expected = {int(p["segment_id"]): int(p["customer_count"]) for p in taste["cluster_profiles"]}
    diff = {sid: int(sizes.get(sid, 0)) - n for sid, n in expected.items()}
    if sum(abs(v) for v in diff.values()) > 0.001 * n_cust:   # allow float rounding at the exact borders
        sys.exit(f"Taste segment sizes do not match the Kaggle run (differences {diff}). Nothing written.")
    print(f"Taste segment sizes match the Kaggle run (differences per segment: {diff})", flush=True)

    # ---- lookup lists
    # Number the orders 0, 1, 2, ... and build both lookup lists
    order_ids = np.sort(items["order_id"].unique())
    o_idx = np.searchsorted(order_ids, items["order_id"].to_numpy()).astype(np.int32)
    p_ids = items["product_id"].to_numpy().astype(np.int32)
    n_prod = int(products["product_id"].max()) + 1
    po_orders, po_off = csr(p_ids, o_idx, n_prod)            # product -> orders
    op_products, op_off = csr(o_idx, p_ids, len(order_ids))   # order -> products
    # Taste segment of every order = segment of its customer
    first_user = items.drop_duplicates("order_id").set_index("order_id")["user_id"]
    order_seg = user_seg.reindex(first_user.reindex(order_ids).to_numpy()).to_numpy().astype(np.int8)

    # Product table with the number of training orders of each product
    counts = np.diff(po_off)
    prod_table = products[["product_id", "product_name", "aisle", "department", "is_organic"]].copy()
    prod_table["training_orders"] = counts[prod_table["product_id"].to_numpy()]
    prod_table = prod_table[prod_table["training_orders"] > 0].sort_values("training_orders", ascending=False)

    # Save the arrays, the product table and a small info file
    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(out_dir / "product_orders.npy", po_orders)
    np.save(out_dir / "product_offsets.npy", po_off)
    np.save(out_dir / "order_products.npy", op_products)
    np.save(out_dir / "order_offsets.npy", op_off)
    np.save(out_dir / "order_taste_segment.npy", order_seg)
    prod_table.to_parquet(out_dir / "products.parquet", index=False)
    seg_orders = np.bincount(order_seg, minlength=len(C))
    (out_dir / "explorer_info.json").write_text(json.dumps({
        "source": "01_Dataset/raw, rebuilt with tools/build_explorer_index.py",
        "training_orders": int(len(order_ids)),
        "training_customers": int(n_cust),
        "training_items": int(len(items)),
        "segment_orders": {str(i): int(n) for i, n in enumerate(seg_orders)},
        "segment_size_check": {str(k): v for k, v in diff.items()},
        "min_orders_together": int(cfg["association_rules"]["product_level"]["min_cooccurrence_count"]),
    }, indent=2), encoding="utf-8")
    print(f"Written to {out_dir}", flush=True)


if __name__ == "__main__":
    main()
