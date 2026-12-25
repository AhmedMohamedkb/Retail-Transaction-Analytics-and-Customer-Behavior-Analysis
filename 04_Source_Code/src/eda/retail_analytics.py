"""Retail analytics with Spark SQL on the Silver order lines (Gold tables for the website and report).

Units: an order line = one article in one basket, with its quantity (pieces) and spend. Basket = one customer's
purchases on one day. H&M prices are scaled by H&M (not a real currency), so revenue is in H&M's units.
"""

from typing import Any, Dict

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics

VIEW = "silver_order_items"   # name of the SQL view of the clean order lines


def run_retail_analytics(
    spark: SparkSession,
    silver: Dict[str, DataFrame],
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Build the retail Gold tables and the headline numbers (KPIs) with Spark SQL."""
    # make the Silver tables available to SQL queries
    silver["order_items"].createOrReplaceTempView(VIEW)
    # Give the baskets a name, so SQL can use them
    silver["orders"].createOrReplaceTempView("silver_orders")
    # A short name for the SQL command
    sql = spark.sql

    # When do people buy? baskets, pieces, revenue and online share per month (seasons and sales periods)
    by_month = sql("""
        SELECT order_month, COUNT(*) AS baskets, COUNT(DISTINCT customer_id) AS customers,
               SUM(basket_units) AS units, ROUND(SUM(basket_spend), 2) AS revenue,
               ROUND(AVG(CASE WHEN sales_channel_id = 2 THEN 1.0 ELSE 0.0 END) * 100, 2) AS online_share_pct
        FROM silver_orders GROUP BY order_month ORDER BY order_month
    """)
    # baskets per day of week and month (heatmap)
    dow_month = sql("""
        SELECT order_month, order_dow, COUNT(*) AS baskets, SUM(basket_units) AS units
        FROM silver_orders GROUP BY order_month, order_dow ORDER BY order_month, order_dow
    """)

    # What do they buy? one row per section (index)
    departments = sql(f"""
        SELECT department, SUM(quantity) AS units, COUNT(*) AS lines, COUNT(DISTINCT order_id) AS orders,
               COUNT(DISTINCT customer_id) AS customers, COUNT(DISTINCT product_id) AS products,
               ROUND(SUM(spend), 2) AS revenue, ROUND(SUM(spend) / SUM(quantity), 5) AS avg_price,
               ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct,
               ROUND(AVG(CASE WHEN sales_channel_id = 2 THEN 1.0 ELSE 0.0 END) * 100, 2) AS online_share_pct
        FROM {VIEW} GROUP BY department ORDER BY units DESC
    """)

    # the same per product type
    aisles = sql(f"""
        SELECT aisle, FIRST(product_group) AS product_group, SUM(quantity) AS units, COUNT(*) AS lines,
               COUNT(DISTINCT order_id) AS orders, COUNT(DISTINCT product_id) AS products,
               COUNT(DISTINCT customer_id) AS customers, ROUND(SUM(spend), 2) AS revenue,
               ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct
        FROM {VIEW} GROUP BY aisle ORDER BY units DESC
    """)

    # the 500 best-selling articles
    products = sql(f"""
        SELECT product_id, FIRST(product_name) AS product_name, FIRST(aisle) AS aisle,
               FIRST(department) AS department, FIRST(product_group) AS product_group, FIRST(colour) AS colour,
               SUM(quantity) AS units, COUNT(DISTINCT customer_id) AS customers, ROUND(SUM(spend), 3) AS revenue,
               ROUND(SUM(spend) / SUM(quantity), 5) AS avg_price, ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct
        FROM {VIEW} GROUP BY product_id ORDER BY units DESC LIMIT 500
    """)
    # the 10-digit article code is the name of the article's photo
    products = (products.join(silver["products"].select("product_id", "article_code"), "product_id", "left")
                .orderBy(F.col("units").desc(), "product_id"))

    # one row per basket: distinct articles, pieces, spend, re-purchased share
    baskets = sql(f"""
        SELECT order_id, FIRST(customer_id) AS customer_id, COUNT(*) AS basket_size, SUM(quantity) AS units,
               SUM(spend) AS spend, AVG(reordered) AS reorder_share, MAX(sales_channel_id) AS channel
        FROM {VIEW} GROUP BY order_id
    """)
    # Give this table a name, so SQL can use it
    baskets.createOrReplaceTempView("silver_baskets")
    # how many baskets have 1, 2, 3, ... articles (30+ grouped together)
    basket_sizes = sql("""
        SELECT LEAST(basket_size, 30) AS basket_size, COUNT(*) AS orders
        FROM silver_baskets GROUP BY LEAST(basket_size, 30) ORDER BY basket_size
    """)
    # store vs online baskets
    channels = sql("""
        SELECT CASE WHEN channel = 2 THEN 'Online' ELSE 'Store' END AS channel, COUNT(*) AS baskets,
               ROUND(AVG(basket_size), 3) AS avg_articles, ROUND(AVG(spend), 5) AS avg_spend,
               ROUND(AVG(reorder_share) * 100, 2) AS reorder_rate_pct
        FROM silver_baskets GROUP BY CASE WHEN channel = 2 THEN 'Online' ELSE 'Store' END ORDER BY channel
    """)

    # how many days customers wait between two baskets (120+ grouped; first baskets have no value)
    days_between = sql("""
        SELECT LEAST(CAST(days_since_prior_order AS INT), 120) AS days_since_prior_order, COUNT(*) AS orders
        FROM silver_orders WHERE days_since_prior_order IS NOT NULL
        GROUP BY LEAST(CAST(days_since_prior_order AS INT), 120) ORDER BY days_since_prior_order
    """)

    # who buys? age groups (customers without a valid age are left out)
    ages = sql(f"""
        SELECT CASE WHEN customer_age < 25 THEN '16-24' WHEN customer_age < 35 THEN '25-34'
                    WHEN customer_age < 45 THEN '35-44' WHEN customer_age < 55 THEN '45-54'
                    WHEN customer_age < 65 THEN '55-64' ELSE '65+' END AS age_group,
               COUNT(DISTINCT customer_id) AS customers, SUM(quantity) AS units, ROUND(SUM(spend), 2) AS revenue,
               ROUND(SUM(spend) / COUNT(DISTINCT order_id), 5) AS spend_per_basket
        FROM {VIEW} WHERE customer_age IS NOT NULL GROUP BY 1 ORDER BY 1
    """)
    # which sections each age group buys (share of its pieces)
    age_sections = sql(f"""
        SELECT CASE WHEN customer_age < 25 THEN '16-24' WHEN customer_age < 35 THEN '25-34'
                    WHEN customer_age < 45 THEN '35-44' WHEN customer_age < 55 THEN '45-54'
                    WHEN customer_age < 65 THEN '55-64' ELSE '65+' END AS age_group,
               department, SUM(quantity) AS units
        FROM {VIEW} WHERE customer_age IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 3 DESC
    """)

    # --- headline numbers (each query returns one row)
    k = sql(f"""
        SELECT SUM(quantity) AS units, COUNT(*) AS lines, COUNT(DISTINCT order_id) AS orders,
               COUNT(DISTINCT customer_id) AS customers, COUNT(DISTINCT product_id) AS products_sold,
               COUNT(DISTINCT aisle) AS aisles, COUNT(DISTINCT department) AS departments,
               ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct, ROUND(SUM(spend), 4) AS revenue,
               MIN(order_date) AS first_day, MAX(order_date) AS last_day
        FROM {VIEW}
    """).first().asDict()
    # Main numbers of the baskets
    kb = sql("""
        SELECT ROUND(AVG(basket_size), 3) AS avg_basket, PERCENTILE_APPROX(basket_size, 0.5) AS median_basket,
               ROUND(AVG(CASE WHEN basket_size >= 2 THEN 1.0 ELSE 0.0 END) * 100, 2) AS multi_item_order_pct,
               MAX(basket_size) AS max_basket, ROUND(AVG(spend), 5) AS avg_basket_spend,
               ROUND(AVG(CASE WHEN channel = 2 THEN 1.0 ELSE 0.0 END) * 100, 2) AS online_basket_pct
        FROM silver_baskets
    """).first().asDict()
    # Main numbers of the customers
    ko = sql("""
        SELECT ROUND(AVG(days_since_prior_order), 2) AS avg_days, COUNT(*) AS orders_total,
               COUNT(DISTINCT customer_id) AS customers_total,
               SUM(CASE WHEN order_number >= 2 THEN 1 ELSE 0 END) AS repeat_baskets
        FROM silver_orders
    """).first().asDict()
    top_product = products.first()                            # best-selling article (tables are sorted)
    top_dept = departments.first()                            # biggest section

    # Put the main numbers together
    kpi = {
        "total_items": int(k["units"] or 0),
        "total_order_lines": int(k["lines"] or 0),
        "total_orders": int(k["orders"] or 0),
        "orders_in_catalog": int(ko["orders_total"] or 0),
        "active_customers": int(k["customers"] or 0),
        "products_sold": int(k["products_sold"] or 0),
        "catalog_products": int(silver["products"].count()),
        "aisles": int(k["aisles"] or 0),
        "departments": int(k["departments"] or 0),
        "avg_basket_items": float(kb["avg_basket"] or 0),
        "median_basket_items": int(kb["median_basket"] or 0),
        "max_basket_items": int(kb["max_basket"] or 0),
        "multi_item_order_pct": float(kb["multi_item_order_pct"] or 0),
        "reorder_rate_pct": float(k["reorder_rate_pct"] or 0),
        "online_basket_pct": float(kb["online_basket_pct"] or 0),
        "total_revenue": float(k["revenue"] or 0),
        "avg_basket_spend": float(kb["avg_basket_spend"] or 0),
        "avg_days_between_orders": float(ko["avg_days"] or 0),
        "first_day": str(k["first_day"]), "last_day": str(k["last_day"]),
        "top_product": top_product["product_name"] if top_product else None,
        "top_department": top_dept["department"] if top_dept else None,
        "value_note": "H&M publishes prices scaled (not a real currency): revenue and spend are in H&M's units. "
                      "Items = pieces bought (quantity).",
    }

    if save_outputs:                                          # small result tables for the website and report
        export_gold_dataframe(by_month, "sales_by_month")
        # Save all the tables for the website
        export_gold_dataframe(dow_month, "orders_by_dow_month")
        export_gold_dataframe(departments, "department_performance")
        export_gold_dataframe(aisles, "aisle_performance", max_export_rows=300)
        export_gold_dataframe(products, "product_performance", max_export_rows=500)
        export_gold_dataframe(basket_sizes, "basket_size_distribution")
        export_gold_dataframe(channels, "channel_comparison")
        export_gold_dataframe(days_between, "days_between_orders")
        export_gold_dataframe(ages, "age_group_performance")
        export_gold_dataframe(age_sections, "age_group_sections")
        # Save the main numbers
        save_json_metrics(kpi, "retail_kpi_summary.json")

    # Give back the results
    return {"kpi_summary": kpi, "department_performance": departments, "product_performance": products}
