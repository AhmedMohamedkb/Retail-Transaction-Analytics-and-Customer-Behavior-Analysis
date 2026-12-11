"""Retail analytics with Spark SQL on the Silver order items (Gold tables for the website and report).

Unit of measure: one order item = one product in one order (Instacart has no quantity and no prices).
Basket = one order.
"""

from typing import Any, Dict

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from src.utils.io_helpers import export_gold_dataframe, save_json_metrics

VIEW = "silver_order_items"   # name of the SQL view of the clean order items


def run_retail_analytics(
    spark: SparkSession,
    silver: Dict[str, DataFrame],
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Build the retail Gold tables and the headline numbers (KPIs) with Spark SQL."""
    # make the Silver tables available to SQL queries
    silver["order_items"].createOrReplaceTempView(VIEW)
    silver["orders"].createOrReplaceTempView("silver_orders")
    sql = spark.sql

    # When do people order? orders and items per day of week and hour
    dow_hour = sql(f"""
        SELECT order_dow, order_hour_of_day, COUNT(DISTINCT order_id) AS orders, COUNT(*) AS items
        FROM {VIEW} GROUP BY order_dow, order_hour_of_day ORDER BY order_dow, order_hour_of_day
    """)

    # What do they buy? one row per department (items, orders, customers, reorder rate, organic share)
    departments = sql(f"""
        SELECT department, COUNT(*) AS items, COUNT(DISTINCT order_id) AS orders,
               COUNT(DISTINCT customer_id) AS customers, COUNT(DISTINCT product_id) AS products,
               ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct,
               ROUND(AVG(CASE WHEN is_organic THEN 1.0 ELSE 0.0 END) * 100, 2) AS organic_share_pct
        FROM {VIEW} GROUP BY department ORDER BY items DESC
    """)

    # the same per aisle
    aisles = sql(f"""
        SELECT aisle, FIRST(department) AS department, COUNT(*) AS items, COUNT(DISTINCT order_id) AS orders,
               COUNT(DISTINCT product_id) AS products, COUNT(DISTINCT customer_id) AS customers,
               ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct
        FROM {VIEW} GROUP BY aisle ORDER BY items DESC
    """)

    # the 500 best-selling products, with their average position in the cart
    products = sql(f"""
        SELECT product_id, FIRST(product_name) AS product_name, FIRST(aisle) AS aisle,
               FIRST(department) AS department, FIRST(is_organic) AS is_organic,
               COUNT(*) AS items, COUNT(DISTINCT customer_id) AS customers,
               ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct,
               ROUND(AVG(add_to_cart_order), 2) AS avg_cart_position
        FROM {VIEW} GROUP BY product_id ORDER BY items DESC LIMIT 500
    """)

    # one row per order (basket): its size, share of reordered and organic items
    baskets = sql(f"""
        SELECT order_id, FIRST(customer_id) AS customer_id, COUNT(*) AS basket_size,
               AVG(reordered) AS reorder_share, AVG(CASE WHEN is_organic THEN 1.0 ELSE 0.0 END) AS organic_share
        FROM {VIEW} GROUP BY order_id
    """)
    baskets.createOrReplaceTempView("silver_baskets")
    # how many orders have 1, 2, 3, ... items (50+ grouped together)
    basket_sizes = sql("""
        SELECT LEAST(basket_size, 50) AS basket_size, COUNT(*) AS orders
        FROM silver_baskets GROUP BY LEAST(basket_size, 50) ORDER BY basket_size
    """)

    # is a product added early in the cart more often a reorder? (positions 30+ grouped together)
    cart_position = sql(f"""
        SELECT LEAST(add_to_cart_order, 30) AS cart_position, COUNT(*) AS items,
               ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct
        FROM {VIEW} GROUP BY LEAST(add_to_cart_order, 30) ORDER BY cart_position
    """)

    # how many days customers wait between two orders (first orders have no value and are left out)
    days_between = sql("""
        SELECT CAST(days_since_prior_order AS INT) AS days_since_prior_order, COUNT(*) AS orders
        FROM silver_orders WHERE days_since_prior_order IS NOT NULL
        GROUP BY CAST(days_since_prior_order AS INT) ORDER BY days_since_prior_order
    """)

    # --- headline numbers (each query returns one row)
    k = sql(f"""
        SELECT COUNT(*) AS items, COUNT(DISTINCT order_id) AS orders, COUNT(DISTINCT customer_id) AS customers,
               COUNT(DISTINCT product_id) AS products_sold, COUNT(DISTINCT aisle) AS aisles,
               COUNT(DISTINCT department) AS departments, ROUND(AVG(reordered) * 100, 2) AS reorder_rate_pct,
               ROUND(AVG(CASE WHEN is_organic THEN 1.0 ELSE 0.0 END) * 100, 2) AS organic_share_pct
        FROM {VIEW}
    """).first().asDict()
    kb = sql("""
        SELECT ROUND(AVG(basket_size), 3) AS avg_basket, PERCENTILE_APPROX(basket_size, 0.5) AS median_basket,
               ROUND(AVG(CASE WHEN basket_size >= 2 THEN 1.0 ELSE 0.0 END) * 100, 2) AS multi_item_order_pct,
               MAX(basket_size) AS max_basket
        FROM silver_baskets
    """).first().asDict()
    ko = sql("""
        SELECT ROUND(AVG(days_since_prior_order), 2) AS avg_days, COUNT(*) AS orders_total,
               COUNT(DISTINCT user_id) AS customers_total
        FROM silver_orders
    """).first().asDict()
    top_product = products.first()                            # best-selling product (tables are sorted)
    top_dept = departments.first()                            # biggest department

    kpi = {
        "total_items": int(k["items"] or 0),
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
        "organic_items_share_pct": float(k["organic_share_pct"] or 0),
        "avg_days_between_orders": float(ko["avg_days"] or 0),
        "top_product": top_product["product_name"] if top_product else None,
        "top_department": top_dept["department"] if top_dept else None,
        "value_note": "Instacart has no prices: volumes are counted in items (one product in one order).",
    }

    if save_outputs:                                          # small result tables for the website and report
        export_gold_dataframe(dow_hour, "orders_by_dow_hour")
        export_gold_dataframe(departments, "department_performance")
        export_gold_dataframe(aisles, "aisle_performance", max_export_rows=200)
        export_gold_dataframe(products, "product_performance", max_export_rows=500)
        export_gold_dataframe(basket_sizes, "basket_size_distribution")
        export_gold_dataframe(cart_position, "cart_position_reorder")
        export_gold_dataframe(days_between, "days_between_orders")
        save_json_metrics(kpi, "retail_kpi_summary.json")

    return {"kpi_summary": kpi, "department_performance": departments, "product_performance": products}
