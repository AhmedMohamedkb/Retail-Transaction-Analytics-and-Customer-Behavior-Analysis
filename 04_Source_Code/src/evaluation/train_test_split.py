"""Train / test split that follows time inside each customer's history.

Every customer's baskets (one per shopping day) are numbered 1, 2, 3, ... by date. So:
    training = every customer's earlier baskets (eval_set "prior")
    test     = every customer's LAST basket (eval_set "train"), which is always later than their training baskets.
               Only customers with 2 or more baskets have a test basket; one-time buyers are training data only.
A fixed share of customers (by hash of the customer id) is held out completely: none of their baskets is used for
training, so in the test they behave like NEW customers (cold start). A basket is never split in two.
"""

from typing import Any, Dict, Tuple

from pyspark.sql import DataFrame
from pyspark.sql import functions as F


def is_new_customer(pct: float) -> F.Column:
    """True for the pct % of customers that are held out as new customers (a hash gives the same answer every run)."""
    # Give each customer a fixed number from 0 to 99 and keep the small ones
    return F.pmod(F.xxhash64(F.col("customer_id")), F.lit(100)) < F.lit(int(pct or 0))


def split_by_customer_history(items: DataFrame, new_customer_pct: float = 10) -> Tuple[DataFrame, DataFrame, Dict[str, Any]]:
    """Return (training order items, test order items, numbers that describe the split)."""
    # Rule that marks the held-out (new) customers
    held_out = is_new_customer(new_customer_pct)
    train = items.filter((F.col("eval_set") == "prior") & ~held_out)        # earlier orders of known customers
    test = items.filter(F.col("eval_set") == "train").withColumn("is_new_customer", held_out)   # last orders

    # size of both parts (one pass each)
    t = train.agg(F.count("*").alias("items"), F.countDistinct("order_id").alias("orders"),
                  F.countDistinct("customer_id").alias("customers")).first()
    # Count the test baskets and the known and new customers
    s = test.agg(F.count("*").alias("items"), F.countDistinct("order_id").alias("orders"),
                 F.countDistinct(F.when(F.col("is_new_customer"), F.col("customer_id"))).alias("new"),
                 F.countDistinct(F.when(~F.col("is_new_customer"), F.col("customer_id"))).alias("returning")).first()
    # Numbers that describe the split (saved in the run summary)
    total = max(int(t["items"] or 0) + int(s["items"] or 0), 1)
    info = {
        "split_rule": "training = earlier baskets of each customer; test = each customer's last basket",
        "new_customer_pct": new_customer_pct,
        "train_items": int(t["items"] or 0),
        "train_orders": int(t["orders"] or 0),
        "train_customers": int(t["customers"] or 0),
        "test_items": int(s["items"] or 0),
        "test_orders": int(s["orders"] or 0),
        "test_returning_customers": int(s["returning"] or 0),
        "test_new_customers": int(s["new"] or 0),
        "train_share_pct": round(int(t["items"] or 0) * 100.0 / total, 2),
        "test_share_pct": round(int(s["items"] or 0) * 100.0 / total, 2),
    }
    # The flag was only needed for the counts above
    return train, test.drop("is_new_customer"), info
