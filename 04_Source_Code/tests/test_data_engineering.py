"""Bronze, audit, Silver cleaning, Quarantine and reconciliation on the synthetic H&M data."""

from pyspark.sql import functions as F

from src.data_engineering.audit import run_dataset_audit
from src.data_engineering.bronze import ingest_raw_to_bronze
from src.data_engineering.quality import generate_data_quality_report
from tests.conftest import SKIRT, TEE, TOP, U1, U2, U3


def test_bronze_keeps_raw_text_and_adds_lineage(spark, synthetic_sources):
    """Bronze keeps the raw text and records the source file."""
    # Load the small test tables into Bronze (in memory)
    bronze = ingest_raw_to_bronze(spark, sources=synthetic_sources, write_tables=False)
    # Three tables, 24 purchase rows, lineage columns, ids still text
    assert set(bronze) == {"transactions", "articles", "customers"}
    tx = bronze["transactions"]
    assert tx.count() == 24
    for col in ["t_dat", "customer_id", "article_id", "price", "sales_channel_id", "_ingested_at", "_source_file",
                "_month"]:
        assert col in tx.columns
    assert dict(tx.dtypes)["article_id"] == "string"
    assert {r["_month"] for r in tx.select("_month").distinct().collect()} >= {"2019-01", "2019-02", "2019-03"}


def test_audit_counts_baskets_and_problems(spark, synthetic_sources):
    """The audit finds every problem planted in the synthetic data."""
    bronze = ingest_raw_to_bronze(spark, sources=synthetic_sources, write_tables=False)
    # Run the audit on Bronze
    rep = run_dataset_audit(spark, bronze, save_outputs=False)
    t = rep["transactions"]
    # Each planted problem is counted once
    assert t["rows"] == 24
    assert t["invalid_dates"] == 1 and t["invalid_customer_ids"] == 1 and t["invalid_article_ids"] == 1
    assert t["invalid_prices"] == 1 and t["invalid_sales_channels"] == 1
    assert t["repeated_rows_same_day_article"] == 1           # the second piece of the tee
    assert t["articles_not_in_catalog"] == 2                  # "999" and "abc"
    assert t["customers_not_in_customer_file"] == 2           # "ddddddd4" and "xyz!"
    assert t["first_day"] == "2019-01-06" and t["last_day"] == "2019-03-05"
    assert rep["customers"]["rows"] == 4 and rep["articles"]["rows"] == 4
    assert rep["missing_values"]["customers"]["age"] == 1


def test_silver_cleaning_enrichment_and_quarantine(silver_data):
    """Silver keeps clean rows (repeats become a quantity), Quarantine gets the bad ones."""
    # 24 raw rows = 17 kept (16 order lines, one with quantity 2) + 7 rejected
    silver, quarantine, stats = silver_data
    assert stats["bronze_row_count"] == 24
    assert stats["silver_clean_row_count"] == 17
    assert stats["silver_order_line_count"] == 16 and stats["rows_merged_into_quantity"] == 1
    assert stats["quarantine_rejected_row_count"] == 7
    assert stats["reconciled"] is True
    assert stats["customers_with_invalid_id"] == 1

    items = silver["order_items"]
    # the two tee pieces bought on 2019-01-13 are one line with quantity 2 and the summed spend
    tee = items.filter((F.col("customer_id") == U1) & (F.col("product_id") == int(TEE))
                       & (F.col("order_date") == "2019-01-13")).first()
    assert tee["quantity"] == 2 and abs(tee["spend"] - 0.03) < 1e-12
    # a clean line has the article, the section and the basket details joined to it
    s = items.filter((F.col("customer_id") == U1) & (F.col("product_id") == int(SKIRT))
                     & (F.col("order_date") == "2019-01-13")).first()
    assert s["product_name"] == "Denim skirt, blue" and s["aisle"] == "Skirt" and s["department"] == "Ladieswear"
    assert s["order_number"] == 2 and s["reordered"] == 1 and s["days_since_prior_order"] == 7.0
    assert s["customer_age"] == 25 and s["eval_set"] == "prior" and s["order_dow"] == 0   # 2019-01-13 = Sunday
    # each customer's last basket is the test basket; a one-basket customer has none
    sets = {(r["customer_id"], r["eval_set"]) for r in silver["orders"].collect()}
    assert (U1, "train") in sets and (U2, "train") in sets and (U3, "train") not in sets
    # 8 baskets, 4 articles, 3 valid customers
    assert silver["orders"].count() == 8 and silver["products"].count() == 4 and silver["customers"].count() == 3
    # positions inside a basket are 1, 2, 3, ... (fixed by a hash, the same every run)
    pos = sorted(r["add_to_cart_order"] for r in items.filter(
        (F.col("customer_id") == U1) & (F.col("order_date") == "2019-01-13")).collect())
    assert pos == [1, 2, 3]
    assert items.filter(F.col("product_id") == int(TOP)).count() == 6


def test_quality_report_lists_every_reject_reason(silver_data):
    """Every reject reason appears in the quality report."""
    silver, quarantine, stats = silver_data
    # Build the report from the cleaning results
    rep = generate_data_quality_report(silver, quarantine, stats, save_outputs=False)
    assert rep["reconciliation_passed"] is True
    # One rejected row per reason
    assert rep["rejection_reasons_breakdown"] == {
        "invalid_date": 1, "invalid_customer_id": 1, "invalid_article_id": 1, "invalid_price": 1,
        "invalid_sales_channel": 1, "unknown_article": 1, "unknown_customer": 1,
    }
    assert rep["silver_tables"]["baskets"] == 8 and rep["silver_tables"]["customers"] == 3
    assert rep["filled_values"]["customers_without_valid_age"] == 1
