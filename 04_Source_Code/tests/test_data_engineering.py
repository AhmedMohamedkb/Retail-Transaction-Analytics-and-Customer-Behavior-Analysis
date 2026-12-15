"""Bronze, audit, Silver cleaning, Quarantine and reconciliation on the synthetic Instacart data."""

from pyspark.sql import functions as F

from src.data_engineering.audit import run_dataset_audit
from src.data_engineering.bronze import ingest_raw_to_bronze
from src.data_engineering.quality import generate_data_quality_report


def test_bronze_keeps_raw_text_and_adds_lineage(spark, synthetic_sources):
    """Bronze keeps the raw text and records the source file."""
    # Load the small test CSV files into Bronze (in memory)
    bronze = ingest_raw_to_bronze(spark, sources=synthetic_sources, write_tables=False)
    # Five tables, 22 order items, lineage columns, ids still text
    assert set(bronze) == {"orders", "order_products", "products", "aisles", "departments"}
    items = bronze["order_products"]
    assert items.count() == 22
    for col in ["order_id", "product_id", "add_to_cart_order", "reordered", "source_set", "_ingested_at", "_source_file"]:
        assert col in items.columns
    assert dict(items.dtypes)["product_id"] == "string"


def test_audit_counts_baskets_and_problems(spark, synthetic_sources):
    """The audit finds every problem planted in the synthetic data."""
    bronze = ingest_raw_to_bronze(spark, sources=synthetic_sources, write_tables=False)
    # Run the audit on Bronze
    rep = run_dataset_audit(spark, bronze, save_outputs=False)
    # Each planted problem is counted once
    assert rep["order_items"]["rows"] == 22
    assert rep["order_items"]["invalid_ids"] == 1
    assert rep["order_items"]["duplicate_product_in_same_order"] == 1
    assert rep["order_items"]["products_not_in_catalog"] == 1
    assert rep["orders"]["invalid_day_of_week"] == 1
    assert rep["orders"]["missing_days_since_prior"] == 3          # the three first orders
    assert rep["orders"]["eval_sets"] == {"prior": 7, "train": 2, "test": 1}


def test_silver_cleaning_enrichment_and_quarantine(silver_data):
    """Silver keeps clean rows, Quarantine gets the bad ones."""
    # 22 raw rows = 16 clean + 6 rejected
    silver, quarantine, stats = silver_data
    assert stats["bronze_row_count"] == 22
    assert stats["silver_clean_row_count"] == 16
    assert stats["quarantine_rejected_row_count"] == 6
    assert stats["reconciled"] is True
    assert stats["orders_rejected_count"] == 1                     # order 10: day of week 9

    # A clean row has the product, aisle, department and order details joined to it
    items = silver["order_items"]
    s = items.filter((F.col("order_id") == 2) & (F.col("product_id") == 2)).first()
    assert s["product_name"] == "Organic Strawberries" and s["is_organic"] is True
    assert s["aisle"] == "fresh fruits" and s["department"] == "produce"
    assert s["customer_id"] == "1" and s["basket_id"] == "2" and s["order_number"] == 2 and s["reordered"] == 1
    # the duplicate Banana in order 1 was removed, the first one (cart position 1) kept
    assert items.filter((F.col("order_id") == 1) & (F.col("product_id") == 1)).first()["add_to_cart_order"] == 1
    # 9 valid orders and 4 products remain
    assert silver["orders"].count() == 9 and silver["products"].count() == 4


def test_quality_report_lists_every_reject_reason(silver_data):
    """Every reject reason appears in the quality report."""
    silver, quarantine, stats = silver_data
    # Build the report from the cleaning results
    rep = generate_data_quality_report(silver, quarantine, stats, save_outputs=False)
    assert rep["reconciliation_passed"] is True
    # One rejected row per reason
    assert rep["rejection_reasons_breakdown"] == {
        "invalid_id": 1, "invalid_cart_position": 1, "invalid_reordered_flag": 1,
        "unknown_order": 1, "unknown_product": 1, "duplicate_item": 1,
    }
    assert rep["silver_tables"]["baskets"] == 8 and rep["silver_tables"]["customers"] == 3
