"""Spark MLlib FP-Growth: global rules (all customers) and segment rules (inside each customer segment).

A rule "A -> B" means: baskets that contain A often also contain B.
    support    = share of baskets that contain A and B
    confidence = P(B | A) = support(A and B) / support(A)
    lift       = confidence / support(B)          (> 1: bought together more than by chance)
    leverage   = support(A and B) - support(A) * support(B)

Performance notes (important on millions of baskets):
- The input baskets and the frequent itemsets are cached. Without this, every count() / collect() on the rules
  re-runs the whole FP-Growth mining.
- Rules mined at a LOW min_support contain every rule of a higher min_support (same counts, same confidence),
  so threshold tuning mines once at the lowest support and filters (see filter_rules_df).
"""

from typing import Any, Dict, List, Optional, Tuple

from pyspark.ml.fpm import FPGrowth
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    ArrayType,
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)


# The columns of every rules table (global and segment rules use the same layout)
RULES_SCHEMA = StructType([
    StructField("segment_id", IntegerType(), True),           # -1 for global rules
    StructField("segment_name", StringType(), True),
    StructField("antecedent", ArrayType(StringType()), True),  # the "if" items (A)
    StructField("consequent", ArrayType(StringType()), True),  # the "then" item (B)
    StructField("antecedent_str", StringType(), True),
    StructField("consequent_str", StringType(), True),
    StructField("rule_key", StringType(), True),              # "A1, A2 -> B": identifies the same rule everywhere
    StructField("cooccurrence_count", IntegerType(), True),   # orders with A and B
    StructField("antecedent_count", IntegerType(), True),     # orders with A
    StructField("basket_population", IntegerType(), True),    # orders the rule was mined on
    StructField("support", DoubleType(), True),
    StructField("antecedent_support", DoubleType(), True),
    StructField("consequent_support", DoubleType(), True),
    StructField("confidence", DoubleType(), True),
    StructField("lift", DoubleType(), True),
    StructField("leverage", DoubleType(), True),
    StructField("rule_score", DoubleType(), True),            # one number that balances confidence, lift, support
])
# The names of the columns
RULE_COLUMNS = [f.name for f in RULES_SCHEMA.fields]


def empty_rules(spark: SparkSession) -> DataFrame:
    """An empty rules table built inside Spark (no Python data, so no Python worker is ever needed to read it)."""
    # Make a table with the right columns and no rows
    return spark.range(0).select(*[F.lit(None).cast(f.dataType).alias(f.name) for f in RULES_SCHEMA.fields])


def compute_exact_association_metrics(support_ab: float, support_a: float, support_b: float) -> Dict[str, float]:
    """Support(A U B), Confidence = Support(A U B) / Support(A), Lift = Confidence / Support(B),
    Leverage = Support(A U B) - Support(A) * Support(B)."""
    # Avoid dividing by zero
    if support_a <= 0 or support_b <= 0:
        return {"support": 0.0, "confidence": 0.0, "lift": 0.0, "leverage": 0.0}
    # Confidence: of the baskets with A, how many also have B
    conf = support_ab / support_a
    # Lift: confidence compared with how common B is
    lift = conf / support_b
    # Leverage: how far the pair is above chance
    leverage = support_ab - (support_a * support_b)
    # Give back the four numbers
    return {
        "support": round(float(support_ab), 6),
        "confidence": round(float(conf), 6),
        "lift": round(float(lift), 6),
        "leverage": round(float(leverage), 6),
    }


def filter_rules_df(rules_df: DataFrame, min_support: float, min_confidence: float) -> DataFrame:
    """Keep the rules a higher threshold would have produced: count(A and B) >= ceil(min_support * baskets)."""
    # The lowest number of baskets that is allowed
    min_count = F.ceil(F.lit(float(min_support)) * F.col("basket_population") - F.lit(1e-9))
    # Keep only the rules above both limits
    return rules_df.filter((F.col("cooccurrence_count") >= min_count) & (F.col("confidence") >= float(min_confidence)))


def mine_fpgrowth_rules(
    spark: SparkSession,
    baskets_df: DataFrame,
    min_support: float = 0.001,
    min_confidence: float = 0.05,
    min_cooccurrence_count: int = 5,
    segment_id: Optional[int] = None,
    segment_name: str = "Global Baseline",
    keep_itemsets: bool = False,
) -> Tuple[Optional[DataFrame], DataFrame, Dict[str, Any]]:
    """FP-Growth on baskets (column `items`). Returns (frequent itemsets or None, cached rules, summary).

    With keep_itemsets=True the itemsets stay cached and the caller must unpersist them.
    """
    items_df = baskets_df.select("items").persist()           # FP-Growth reads the baskets several times
    total_baskets = int(items_df.count())
    # An empty table, used when there are no rules
    empty = empty_rules(spark)
    # The facts about this run
    base_summary = {
        "segment_id": -1 if segment_id is None else int(segment_id),
        "segment_name": segment_name,
        "total_baskets": total_baskets,
        "min_confidence": float(min_confidence),
        "min_cooccurrence_count": int(min_cooccurrence_count),
    }
    if total_baskets == 0:                                    # nothing to mine
        items_df.unpersist()
        return None, empty, {**base_summary, "effective_min_support": float(min_support),
                             "frequent_itemsets_count": 0, "rules_count": 0}

    # Noise floor: an itemset must appear in at least min_cooccurrence_count baskets
    effective_min_support = min(max(float(min_support), float(min_cooccurrence_count) / float(total_baskets)), 1.0)

    # mine frequent itemsets and rules (Spark MLlib, parallel FP-Growth)
    model = FPGrowth(itemsCol="items", minSupport=effective_min_support, minConfidence=float(min_confidence)).fit(items_df)
    freq = model.freqItemsets.persist()                       # itemsets are reused for the rules below
    n_itemsets = int(freq.count())
    # Free the memory
    items_df.unpersist()

    # Number of baskets as a decimal number
    n = float(total_baskets)
    # support of every single item (needed for the support of the "then" side of each rule)
    cons_support = freq.filter(F.size("items") == 1).select(
        F.col("items").getItem(0).alias("_cons_item"), (F.col("freq") / F.lit(n)).alias("consequent_support"))

    # Make the final table of rules
    rules = (
        model.associationRules  # columns: antecedent, consequent, confidence, lift, support (exact, not rounded)
        .withColumn("_cons_item", F.col("consequent").getItem(0))
        .join(F.broadcast(cons_support), "_cons_item", "left")
        .withColumn("antecedent", F.sort_array("antecedent"))  # same order every time, so rule_key is stable
        .withColumn("segment_id", F.lit(-1 if segment_id is None else int(segment_id)))
        .withColumn("segment_name", F.lit(segment_name))
        .withColumn("antecedent_str", F.concat_ws(", ", "antecedent"))
        .withColumn("consequent_str", F.concat_ws(", ", "consequent"))
        .withColumn("rule_key", F.concat(F.col("antecedent_str"), F.lit(" -> "), F.col("consequent_str")))
        .withColumn("basket_population", F.lit(total_baskets))
        # counts are recovered from the supports: count = support x number of baskets
        .withColumn("cooccurrence_count", F.round(F.col("support") * F.lit(n)).cast("int"))
        .withColumn("antecedent_count", F.round(F.col("support") / F.col("confidence") * F.lit(n)).cast("int"))
        .withColumn("antecedent_support", F.round(F.col("support") / F.col("confidence"), 8))
        .withColumn("consequent_support", F.coalesce(F.col("consequent_support"), F.col("confidence") / F.col("lift")))
        .withColumn("leverage", F.round(F.col("support") - F.col("antecedent_support") * F.col("consequent_support"), 8))
        .withColumn("rule_score", F.round(F.col("confidence") * F.log1p(F.col("lift")) * F.sqrt(F.col("support")), 8))
        .withColumn("support", F.round("support", 8))
        .withColumn("consequent_support", F.round("consequent_support", 8))
        .withColumn("confidence", F.round("confidence", 6))
        .withColumn("lift", F.round("lift", 4))
        .filter(F.col("cooccurrence_count") >= int(min_cooccurrence_count))   # noise floor
        .select(*RULE_COLUMNS)
        .persist()                                            # rules are counted and collected later
    )
    # Count the rules
    rules_count = int(rules.count())
    # The itemsets are kept only if someone needs them
    itemsets = None
    if keep_itemsets:                                         # the caller wants the itemsets too (for export)
        itemsets = (freq.withColumn("itemset_size", F.size("items"))
                    .withColumn("support", F.round(F.col("freq") / F.lit(n), 8))
                    .withColumn("itemset_str", F.concat_ws(", ", F.sort_array("items")))
                    .persist())
        itemsets.count()
    # Free the memory
    freq.unpersist()

    # Add the counts to the summary
    summary = {**base_summary, "effective_min_support": round(effective_min_support, 8),
               "frequent_itemsets_count": n_itemsets, "rules_count": rules_count}
    # Give back the itemsets, the rules and the summary
    return itemsets, rules, summary


def mine_segment_rules(
    spark: SparkSession,
    baskets_df: DataFrame,
    segment_lookup_df: DataFrame,
    min_support: float,
    min_confidence: float,
    min_cooccurrence_count: int,
    min_segment_baskets: int,
) -> Tuple[DataFrame, List[Dict[str, Any]]]:
    """FP-Growth separately inside every segment. segment_lookup_df: customer_id, segment_id, segment_name.
    Support is relative to the segment's own baskets. Returns (all segment rules, one summary per segment)."""
    # The group of every customer, one row each
    lookup = segment_lookup_df.select("customer_id", "segment_id", "segment_name").dropDuplicates(["customer_id"])
    # every basket gets the segment of its customer
    seg_baskets = baskets_df.join(lookup, on="customer_id", how="inner").select("segment_id", "segment_name", "items").persist()
    # Count the baskets of each group
    counts = seg_baskets.groupBy("segment_id", "segment_name").count().orderBy("segment_id").collect()

    # The rules of each group will be stored here
    parts: List[DataFrame] = []
    # The summary of each group will be stored here
    summaries: List[Dict[str, Any]] = []
    for row in counts:                                        # one FP-Growth run per segment
        sid, sname, bcount = int(row["segment_id"]), str(row["segment_name"]), int(row["count"])
        if bcount < int(min_segment_baskets):                 # too few orders for reliable rules: skip
            summaries.append({"segment_id": sid, "segment_name": sname, "total_baskets": bcount, "rules_count": 0,
                              "status": f"skipped ({bcount} < {min_segment_baskets} baskets)"})
            continue
        # Run FP-Growth on the baskets of this group only
        _, rules, summ = mine_fpgrowth_rules(
            spark, seg_baskets.filter(F.col("segment_id") == sid), min_support=min_support,
            min_confidence=min_confidence, min_cooccurrence_count=min_cooccurrence_count,
            segment_id=sid, segment_name=sname)
        # Mark this group as done
        summ["status"] = "mined"
        # Save its summary
        summaries.append(summ)
        # Keep its rules if there are any
        if summ["rules_count"] > 0:
            parts.append(rules)
    # Free the memory
    seg_baskets.unpersist()

    if not parts:                                             # no segment produced rules
        return empty_rules(spark), summaries
    combined = parts[0]                                       # stack the rules of all segments in one table
    for p in parts[1:]:
        combined = combined.unionByName(p)
    # Give back the rules of all groups
    return combined, summaries
