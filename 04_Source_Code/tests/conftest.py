"""Pytest fixtures: one shared SparkSession and a tiny synthetic Instacart-style dataset with known answers."""

import sys
from pathlib import Path

import pandas as pd
import pytest

# Make the project modules importable from the tests
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.utils.spark_session import get_spark_session

# Product ids used in the test data
BANANA, STRAWBERRIES, MILK, CHIPS = "1", "2", "3", "4"


@pytest.fixture(scope="session")
def spark():
    """One Spark session shared by all tests (4 shuffle partitions: tiny data)."""
    # Start Spark once, give it to every test, then delete its temporary files
    session = get_spark_session(app_name="Instacart-Unit-Tests", shuffle_partitions=4, adaptive_enabled=True)
    yield session
    import shutil
    shutil.rmtree(Path.cwd() / "artifacts", ignore_errors=True)


@pytest.fixture
def synthetic_sources(spark):
    """
    Products: 1 Banana (produce), 2 Organic Strawberries (produce, organic), 3 Milk (dairy eggs), 4 Chips (snacks).

    Orders (customer: order number -> items; prior = training, train = each customer's last order = test):
      u1: #1 o1 {1, 2}   #2 o2 {1, 2, 3}   #3 o3 {3, 4}   #4 o4 {1, 2}  (test, Strawberries added last)
      u2: #1 o5 {1, 2}   #2 o6 {1, 2}      #3 o7 {1, 2}   (test)
      u3: #1 o8 {4}      #2 o9 (Kaggle "test" order: no items)
      o10 has day of week 9 -> invalid order (no items)
    22 order-item rows -> 16 clean (Silver) + 6 rejected (Quarantine, one per reason).
    """
    # orders: order_id, user_id, eval_set, order_number, day of week, hour, days since prior order
    orders = [
        ("1", "1", "prior", "1", "0", "10", ""), ("2", "1", "prior", "2", "1", "11", "7.0"),
        ("3", "1", "prior", "3", "2", "9", "5.0"), ("4", "1", "train", "4", "0", "10", "6.0"),
        ("5", "2", "prior", "1", "3", "15", ""), ("6", "2", "prior", "2", "3", "16", "10.0"),
        ("7", "2", "train", "3", "4", "8", "3.0"),
        ("8", "3", "prior", "1", "5", "12", ""), ("9", "3", "test", "2", "6", "13", "30.0"),
        ("10", "3", "prior", "3", "9", "13", "2.0"),          # invalid day of week
    ]
    # order items: order_id, product_id, cart position, reordered, source file
    items = [
        ("1", "1", "1", "0", "prior"), ("1", "2", "2", "0", "prior"),
        ("2", "1", "1", "1", "prior"), ("2", "2", "2", "1", "prior"), ("2", "3", "3", "0", "prior"),
        ("3", "3", "1", "1", "prior"), ("3", "4", "2", "0", "prior"),
        ("4", "1", "1", "1", "train"), ("4", "2", "2", "1", "train"),
        ("5", "1", "1", "0", "prior"), ("5", "2", "2", "0", "prior"),
        ("6", "1", "1", "1", "prior"), ("6", "2", "2", "1", "prior"),
        ("7", "1", "1", "1", "train"), ("7", "2", "2", "0", "train"),
        ("8", "4", "1", "0", "prior"),
        # one rejected row per reason
        ("abc", "1", "1", "0", "prior"),     # invalid_id
        ("1", "3", "0", "0", "prior"),       # invalid_cart_position
        ("1", "4", "3", "2", "prior"),       # invalid_reordered_flag
        ("999", "1", "1", "0", "prior"),     # unknown_order
        ("1", "999", "3", "0", "prior"),     # unknown_product
        ("1", "1", "5", "0", "prior"),       # duplicate_item (Banana is already in order 1)
    ]
    # products, aisles and departments
    products = [("1", "Banana", "24", "4"), ("2", "Organic Strawberries", "24", "4"),
                ("3", "Whole Milk", "84", "16"), ("4", "Potato Chips", "107", "19")]
    aisles = [("24", "fresh fruits"), ("84", "milk"), ("107", "chips pretzels")]
    departments = [("4", "produce"), ("16", "dairy eggs"), ("19", "snacks")]
    from src.data_engineering.sources import COLUMNS

    def frame(rows, cols):
        """Build a Spark DataFrame from a list of rows (all values kept as text)."""
        return spark.createDataFrame(pd.DataFrame(rows, columns=cols).astype(object))

    # The five tables in the same shape as the real CSV files
    return {
        "orders": frame(orders, COLUMNS["orders"]),
        "order_products": frame(items, COLUMNS["order_products"] + ["source_set"]),
        "products": frame(products, COLUMNS["products"]),
        "aisles": frame(aisles, COLUMNS["aisles"]),
        "departments": frame(departments, COLUMNS["departments"]),
    }


@pytest.fixture
def silver_data(spark, synthetic_sources):
    """(silver dict, quarantine, stats) for the synthetic data, without writing any table."""
    from src.data_engineering.bronze import ingest_raw_to_bronze
    from src.data_engineering.silver import transform_bronze_to_silver

    # Run Bronze and Silver in memory
    bronze = ingest_raw_to_bronze(spark, sources=synthetic_sources, write_tables=False)
    return transform_bronze_to_silver(spark, bronze, write_tables=False)
