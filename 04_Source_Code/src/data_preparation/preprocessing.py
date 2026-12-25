"""Silver layer: typed, validated and enriched data. Rejected purchase rows go to Quarantine with a reason.

Rules for purchase rows (each failing row gets exactly one reject_reason):
    invalid_date             t_dat is not a real date (yyyy-mm-dd)
    invalid_customer_id      customer_id is empty or not a hexadecimal id
    invalid_article_id       article_id is empty or not a whole number
    invalid_price            price is not a positive number
    invalid_sales_channel    sales_channel_id is not 1 (store) or 2 (online)
    unknown_article          the article is not in articles.csv
    unknown_customer         the customer is not in customers.csv

H&M writes one row per piece bought, so the same article bought twice on the same day is two identical rows. That
is a real purchase, not an error: the rows are merged into one order line with quantity = 2 (and the spend added
up), and the reconciliation counts every raw row (Bronze rows = units in Silver + rows in Quarantine).

Basket (= order) = everything one customer bought on one day. For every basket: order number in the customer's
history, day of week, days since the customer's previous basket. eval_set marks each customer's LAST basket as
"train" (the test basket, Instacart-style naming) when the customer has 2 or more baskets; all earlier baskets are
"prior". Every line is enriched with the article (name, product type, section, colour, ...) and the customer's age.
"""

from typing import Any, Dict, Optional, Tuple

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from src.utils.config import load_config
from src.utils.io_helpers import ensure_dir
from src.utils.table_io import read_table, write_table

# Hexadecimal customer ids (H&M uses 64 characters; shorter ones are accepted for the test data)
CUSTOMER_ID = r"^[0-9a-f]{8,64}$"


def _int(c: str) -> F.Column:
    """'12' or ' 12 ' -> 12; anything that is not a whole number -> NULL (so it can be caught later)."""
    # Keep the value only if it has digits only
    return F.when(F.trim(F.col(c)).rlike(r"^\d+$"), F.trim(F.col(c)).cast("long"))


def _num(c: str) -> F.Column:
    """'0.0508' -> 0.0508; anything that is not a decimal number -> NULL."""
    # Keep the value only if it looks like a decimal number
    return F.when(F.trim(F.col(c)).rlike(r"^\d+(\.\d+)?([eE]-?\d+)?$"), F.trim(F.col(c)).cast("double"))


def _txt(c: str, default: str = "Unknown") -> F.Column:
    """Trimmed text; an empty value becomes `default`."""
    # Remove spaces, and write the default word if the value is empty
    return F.coalesce(F.nullif(F.trim(F.col(c)), F.lit("")), F.lit(default))


def order_key(customer: F.Column, day: F.Column) -> F.Column:
    """Whole-number id of a basket (one customer, one day), the same in every run."""
    # Mix the customer and the day into one fixed number
    return F.pmod(F.xxhash64(customer, day.cast("string")), F.lit(2 ** 62))


def clean_products(articles: DataFrame) -> DataFrame:
    """One row per article with readable names. aisle = product type, department = section (index)."""
    return (
        articles
        .select(
            _int("article_id").alias("product_id"),
            # 10-digit code with the leading zero, as in the image file names (0108775015.jpg)
            F.lpad(F.trim(F.col("article_id")), 10, "0").alias("article_code"),
            _txt("prod_name").alias("base_name"),
            _txt("colour_group_name").alias("colour"),
            _txt("product_type_name").alias("aisle"),           # e.g. Trousers, Sweater, Dress
            _txt("index_name").alias("department"),             # e.g. Ladieswear, Menswear, Divided, Sport
            _txt("product_group_name").alias("product_group"),  # e.g. Garment Upper body, Shoes, Accessories
            _txt("garment_group_name").alias("garment_group"),
            _txt("index_group_name").alias("index_group"),
            _txt("section_name").alias("section"),
            _txt("detail_desc", "").alias("description"),
        )
        .filter(F.col("product_id").isNotNull())             # an article without a valid id cannot be used
        .dropDuplicates(["product_id"])                       # one row per article
        # the same name exists in many colours, so the colour is part of the readable name
        .withColumn("product_name", F.concat_ws(", ", "base_name", F.lower("colour")))
        .drop("base_name")
    )


def clean_customers(customers: DataFrame) -> Tuple[DataFrame, int]:
    """One row per valid customer (age kept only when it is a plausible 16-99). Returns (customers, invalid ids)."""
    typed = customers.select(
        F.lower(F.trim(F.col("customer_id"))).alias("customer_id"),
        F.when(_int("age").between(16, 99), _int("age")).alias("age"),
        _txt("club_member_status").alias("club_member_status"),
        # H&M writes both "NONE" and "None"
        F.initcap(_txt("fashion_news_frequency", "None")).alias("fashion_news_frequency"),
        (F.trim(F.col("FN")) == "1.0").alias("gets_fashion_news"),
        (F.trim(F.col("Active")) == "1.0").alias("is_active"),
    )
    # Keep customers with a correct ID, one row each
    valid = typed.filter(F.col("customer_id").rlike(CUSTOMER_ID)).dropDuplicates(["customer_id"])
    # Count the customers with a wrong ID
    invalid = int(typed.filter(~F.col("customer_id").rlike(CUSTOMER_ID) | F.col("customer_id").isNull()).count())
    # Give back the good customers and the number of wrong ones
    return valid, invalid


def transform_bronze_to_silver(
    spark: SparkSession,
    bronze: Dict[str, DataFrame],
    cfg: Optional[Dict[str, Any]] = None,
    write_tables: bool = True,
) -> Tuple[Dict[str, DataFrame], DataFrame, Dict[str, Any]]:
    """Return ({order_items, orders, products, customers} Silver DataFrames, quarantine DataFrame, stats)."""
    # Read the settings if they were not given
    cfg = cfg or load_config()
    # Clean the articles
    products = clean_products(bronze["articles"])
    # Clean the customers
    customers, invalid_customers = clean_customers(bronze["customers"])

    # The raw purchases
    tx = bronze["transactions"]
    bronze_count = int(tx.count())                            # rows before cleaning (for the reconciliation)
    # Remove the spaces around the date
    day_text = F.trim(F.col("t_dat"))
    # Give every column its correct type (a wrong value becomes NULL)
    typed = (
        tx
        .withColumn("_day", F.when(day_text.rlike(r"^\d{4}-\d{2}-\d{2}$"), F.to_date(day_text, "yyyy-MM-dd")))
        .withColumn("_customer", F.lower(F.trim(F.col("customer_id"))))
        .withColumn("_product_id", _int("article_id"))
        .withColumn("_price", _num("price"))
        .withColumn("_channel", _int("sales_channel_id"))
        # _known_product is NULL when the article is not in the catalog (catalog is small: broadcast)
        .join(F.broadcast(products.select(F.col("product_id").alias("_known_product"))),
              F.col("_product_id") == F.col("_known_product"), "left")
        # _known_customer is NULL when the customer is not in customers.csv
        .join(customers.select(F.col("customer_id").alias("_known_customer")),
              F.col("_customer") == F.col("_known_customer"), "left")
    )
    # the first rule that fails gives the reason (NULL reason = clean row)
    checked = typed.withColumn(
        "reject_reason",
        F.when(F.col("_day").isNull(), F.lit("invalid_date"))
         .when(F.col("_customer").isNull() | ~F.col("_customer").rlike(CUSTOMER_ID), F.lit("invalid_customer_id"))
         .when(F.col("_product_id").isNull(), F.lit("invalid_article_id"))
         .when(F.col("_price").isNull() | (F.col("_price") <= 0), F.lit("invalid_price"))
         .when(~F.col("_channel").isin(1, 2) | F.col("_channel").isNull(), F.lit("invalid_sales_channel"))
         .when(F.col("_known_product").isNull(), F.lit("unknown_article"))
         .when(F.col("_known_customer").isNull(), F.lit("unknown_customer"))
    )

    # rejected rows keep their original values + the reason
    quarantine = checked.filter(F.col("reject_reason").isNotNull()).select(
        "t_dat", "customer_id", "article_id", "price", "sales_channel_id", "_source_file", "_ingested_at",
        "reject_reason")

    # clean rows -> one line per customer, day and article (identical rows = quantity)
    lines = (
        checked.filter(F.col("reject_reason").isNull())
        .groupBy(F.col("_customer").alias("customer_id"), F.col("_day").alias("order_date"),
                 F.col("_product_id").alias("product_id"))
        .agg(F.count("*").alias("quantity"),
             F.sum("_price").alias("spend"),                 # not rounded: totals must match the raw data exactly
             F.avg("_price").alias("price"),
             F.max("_channel").alias("sales_channel_id"),    # 2 = online (if any piece was bought online)
             F.first("_source_file").alias("_source_file"),
             F.max("_ingested_at").alias("_ingested_at"))
    )

    # one row per basket (customer + day): its place in the customer's history
    by_customer = Window.partitionBy("customer_id").orderBy("order_date")
    orders = (
        lines.groupBy("customer_id", "order_date")
        .agg(F.sum("quantity").alias("basket_units"), F.sum("spend").alias("basket_spend"),
             F.max("sales_channel_id").alias("sales_channel_id"))
        .withColumn("order_id", order_key(F.col("customer_id"), F.col("order_date")))
        .withColumn("order_number", F.row_number().over(by_customer))
        .withColumn("days_since_prior_order",
                    F.datediff("order_date", F.lag("order_date").over(by_customer)).cast("double"))
        .withColumn("_n_orders", F.count("*").over(Window.partitionBy("customer_id")))
        # the customer's last basket is the test basket, but only if there is an earlier one to learn from
        .withColumn("eval_set", F.when((F.col("_n_orders") >= 2) & (F.col("order_number") == F.col("_n_orders")),
                                       F.lit("train")).otherwise(F.lit("prior")))
        .withColumn("order_dow", (F.dayofweek("order_date") - 1).cast("int"))    # 0 = Sunday ... 6 = Saturday
        .withColumn("order_hour_of_day", F.lit(None).cast("int"))               # H&M has no time of day
        .withColumn("order_month", F.date_format("order_date", "yyyy-MM"))
        .drop("_n_orders")
    )

    # first day each customer bought each article: a later purchase of it is a re-purchase
    first_buy = F.min("order_date").over(Window.partitionBy("customer_id", "product_id"))
    silver_items = (
        lines
        .join(orders.select("customer_id", "order_date", "order_id", "eval_set", "order_number", "order_dow",
                            "order_hour_of_day", "order_month", "days_since_prior_order"),
              ["customer_id", "order_date"], "inner")
        .withColumn("reordered", (F.col("order_date") > first_buy).cast("int"))
        # H&M does not record the order of the pieces inside a day, so the position in the basket is fixed by a
        # hash (the same in every run): the test hides the last one, which is then an item chosen at random
        .withColumn("add_to_cart_order", F.row_number().over(
            Window.partitionBy("order_id").orderBy(F.xxhash64("product_id", "order_id"), "product_id")))
        .withColumn("basket_id", F.col("order_id").cast("string"))
        .join(F.broadcast(products.select("product_id", "product_name", "aisle", "department", "product_group",
                                          "colour", "index_group")), "product_id", "inner")
        .join(customers.select("customer_id", F.col("age").alias("customer_age")), "customer_id", "left")
        .select("order_id", "basket_id", "customer_id", "eval_set", "order_number", "order_date", "order_month",
                "order_dow", "order_hour_of_day", "days_since_prior_order", "product_id", "add_to_cart_order",
                "reordered", "quantity", "price", "spend", "sales_channel_id", "product_name", "aisle",
                "department", "product_group", "colour", "index_group", "customer_age", "_source_file",
                "_ingested_at")
    )

    if write_tables:                                          # store the Silver and Quarantine tables
        paths = cfg.get("paths", {})
        # The folder of the Silver layer
        base = paths.get("silver_dir", "01_Dataset/lakehouse/silver")
        # One folder for each table
        it_path, ord_path, prod_path, cust_path = (ensure_dir(f"{base}/{n}")
                                                   for n in ("order_items", "orders", "products", "customers"))
        # A separate folder for the wrong rows
        q_path = ensure_dir(paths.get("quarantine_dir", "01_Dataset/lakehouse/quarantine/transactions_rejected"))
        # Save the clean articles
        write_table(products, prod_path)
        # Save the clean customers
        write_table(customers, cust_path)
        # Save the baskets
        write_table(orders, ord_path)
        # one folder per day of the week: a query about some days reads only those folders (partition pruning)
        write_table(silver_items, it_path, partition_by=["order_dow"])
        # Save the wrong rows with their reason
        write_table(quarantine, q_path)
        # read the stored tables back, so later steps start from the saved data
        products, customers = read_table(spark, prod_path), read_table(spark, cust_path)
        orders, silver_items, quarantine = read_table(spark, ord_path), read_table(spark, it_path), read_table(spark, q_path)

    # Count the lines and the pieces
    s = silver_items.agg(F.count("*").alias("lines"), F.sum("quantity").alias("units")).first()
    # Turn the counts into whole numbers
    silver_lines, silver_units = int(s["lines"] or 0), int(s["units"] or 0)
    # Count the wrong rows
    quarantine_count = int(quarantine.count())
    # Numbers before and after cleaning
    stats = {
        "bronze_row_count": bronze_count,
        # every raw row kept is one unit of some order line
        "silver_clean_row_count": silver_units,
        "silver_order_line_count": silver_lines,
        "rows_merged_into_quantity": silver_units - silver_lines,
        "quarantine_rejected_row_count": quarantine_count,
        "silver_product_count": int(products.count()),
        "silver_customer_count": int(customers.count()),
        "customers_with_invalid_id": invalid_customers,
        "silver_order_count": int(orders.count()),
        "orders_rejected_count": 0,
        "orders_rejection_reasons": {},
        # every Bronze row must end up either in Silver (as a unit) or in Quarantine
        "reconciled": bronze_count == silver_units + quarantine_count,
    }
    # Give back the clean tables, the wrong rows and the numbers
    return ({"order_items": silver_items, "orders": orders, "products": products, "customers": customers},
            quarantine, stats)
