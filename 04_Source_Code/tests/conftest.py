"""Pytest fixtures: one shared SparkSession and a tiny synthetic H&M-style dataset with known answers."""

import sys
from pathlib import Path

import pandas as pd
import pytest

# Make the project modules importable from the tests
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.spark_session import get_spark_session

# Customer ids (hexadecimal, like H&M's) and article ids used in the test data
U1, U2, U3 = "aaaaaaa1", "bbbbbbb2", "ccccccc3"
TOP, SKIRT, TEE, SOCKS = "100", "200", "300", "400"
PRICE = {TOP: "0.02", SKIRT: "0.03", TEE: "0.015", SOCKS: "0.01"}


@pytest.fixture(scope="session")
def spark():
    """One Spark session shared by all tests (4 shuffle partitions: tiny data)."""
    # Start Spark once, give it to every test, then delete its temporary files
    session = get_spark_session(app_name="HM-Unit-Tests", shuffle_partitions=4, adaptive_enabled=True)
    yield session
    import shutil
    shutil.rmtree(Path.cwd() / "artifacts", ignore_errors=True)


@pytest.fixture
def synthetic_sources(spark):
    """
    Articles: 100 Strap top (Vest top, Ladieswear), 200 Denim skirt (Skirt, Ladieswear),
              300 Basic tee (T-shirt, Menswear), 400 Sport socks (Socks, Sport).

    Baskets = one customer's purchases on one day (training = earlier days, test = each customer's last day):
      u1: 2019-01-06 {100, 200}   2019-01-13 {100, 200, 300 x2}   2019-01-18 {300, 400}   2019-01-24 {100, 200} (test)
      u2: 2019-02-03 {100, 200}   2019-02-13 {100, 200}   2019-02-16 {100, 200} (test)          (online)
      u3: 2019-03-05 {400}        (one basket only: training data, no test basket)
    17 good rows (the second 300 on 2019-01-13 is a second piece: quantity 2) -> 16 order lines.
    7 bad rows, one per reject reason -> 24 raw rows. One customer row has an invalid id.
    """
    good = [
        (U1, "2019-01-06", TOP, "1"), (U1, "2019-01-06", SKIRT, "1"),
        (U1, "2019-01-13", TOP, "1"), (U1, "2019-01-13", SKIRT, "1"), (U1, "2019-01-13", TEE, "1"),
        (U1, "2019-01-13", TEE, "1"),                      # second piece of the same tee -> quantity 2
        (U1, "2019-01-18", TEE, "1"), (U1, "2019-01-18", SOCKS, "1"),
        (U1, "2019-01-24", TOP, "1"), (U1, "2019-01-24", SKIRT, "1"),
        (U2, "2019-02-03", TOP, "2"), (U2, "2019-02-03", SKIRT, "2"),
        (U2, "2019-02-13", TOP, "2"), (U2, "2019-02-13", SKIRT, "2"),
        (U2, "2019-02-16", TOP, "2"), (U2, "2019-02-16", SKIRT, "2"),
        (U3, "2019-03-05", SOCKS, "1"),
    ]
    tx = [(d, c, a, PRICE[a], ch) for c, d, a, ch in good] + [
        ("not a date", U1, TOP, "0.02", "1"),             # invalid_date
        ("2019-01-06", "XYZ!", TOP, "0.02", "1"),          # invalid_customer_id
        ("2019-01-06", U1, "abc", "0.02", "1"),            # invalid_article_id
        ("2019-01-07", U1, TOP, "0", "1"),                 # invalid_price
        ("2019-01-08", U1, TOP, "0.02", "3"),              # invalid_sales_channel
        ("2019-01-06", U1, "999", "0.02", "1"),            # unknown_article
        ("2019-01-06", "ddddddd4", TOP, "0.02", "1"),      # unknown_customer
    ]
    from src.data_preparation.read_raw_data import COLUMNS
    blank = [""] * 25

    def article(aid, name, ptype, group, colour, index, garment):
        """One articles.csv row with the columns the project uses filled in."""
        row = dict(zip(COLUMNS["articles"], blank))
        row.update(article_id=aid, prod_name=name, product_type_name=ptype, product_group_name=group,
                   colour_group_name=colour, index_name=index, index_group_name=index.split()[0],
                   garment_group_name=garment, section_name=index, detail_desc=f"{name} description")
        return row

    articles =[article(TOP, "Strap top", "Vest top", "Garment Upper body", "Black", "Ladieswear", "Jersey Basic"),
                article(SKIRT, "Denim skirt", "Skirt", "Garment Lower body", "Blue", "Ladieswear", "Skirts"),
                article(TEE, "Basic tee", "T-shirt", "Garment Upper body", "White", "Menswear", "Jersey Basic"),
                article(SOCKS, "Sport socks", "Socks", "Socks & Tights", "Grey", "Sport", "Socks and Tights")]
    customers = [(U1, "1.0", "1.0", "ACTIVE", "Regularly", "25", "p1"),
                 (U2, "", "", "ACTIVE", "NONE", "40", "p2"),
                 (U3, "", "", "PRE-CREATE", "None", "", "p3"),     # no age
                 ("not-hex", "", "", "ACTIVE", "NONE", "30", "p4")]  # invalid customer id

    def frame(rows, cols):
        """Build a Spark DataFrame from a list of rows (all values kept as text)."""
        df = pd.DataFrame(rows, columns=cols) if not isinstance(rows[0], dict) else pd.DataFrame(rows)[cols]
        return spark.createDataFrame(df.astype(object))

    # The three tables in the same shape as the real CSV files
    return {
        "transactions": frame(tx, COLUMNS["transactions"]),
        "articles": frame(articles, COLUMNS["articles"]),
        "customers": frame(customers, COLUMNS["customers"]),
    }


@pytest.fixture
def silver_data(spark, synthetic_sources):
    """(silver dict, quarantine, stats) for the synthetic data, without writing any table."""
    from src.data_preparation.bronze import ingest_raw_to_bronze
    from src.data_preparation.preprocessing import transform_bronze_to_silver

    # Run Bronze and Silver in memory
    bronze = ingest_raw_to_bronze(spark, sources=synthetic_sources, write_tables=False)
    return transform_bronze_to_silver(spark, bronze, write_tables=False)
