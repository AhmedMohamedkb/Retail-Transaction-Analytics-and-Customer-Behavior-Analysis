# 01_Dataset

The full run reads the data directly on Kaggle. A local copy is kept here as well:

- `instacart_dataset_kaggle.zip`: the dataset as downloaded from the Kaggle link below
- `raw/`: the six CSV files unzipped (used by `04_Source_Code/tools/build_explorer_index.py` for the website)

| | |
|---|---|
| Name | Instacart Market Basket Analysis |
| Link | https://www.kaggle.com/datasets/psparks/instacart-market-basket-analysis (public copy of the original Kaggle competition files; the competition page is no longer online) |
| Licence | CC0: Public Domain |
| Files used | `orders.csv`, `order_products__prior.csv`, `order_products__train.csv`, `products.csv`, `aisles.csv`, `departments.csv` (713 MB; zipped copies are also accepted, the pipeline unzips them) |
| Size | about 3.4 million orders, 33.8 million order items, 206 thousand customers, 50 thousand products |
| One row = | one product in one order (order_products) |

## Columns used

**orders.csv**
| Column | Meaning |
|---|---|
| order_id | Order = one real basket |
| user_id | Customer |
| eval_set | prior (earlier orders), train (the customer's last order), test (Kaggle's hidden orders, no products) |
| order_number | 1st, 2nd, 3rd ... order of the customer (time order) |
| order_dow, order_hour_of_day | Day of the week (0-6) and hour (0-23) |
| days_since_prior_order | Days since the previous order (empty for the first order; capped at 30) |

**order_products__prior.csv / order_products__train.csv**: `order_id`, `product_id`, `add_to_cart_order` (position in the
cart), `reordered` (1 = bought before by the same customer).

**products.csv, aisles.csv, departments.csv**: `product_name`, `aisle` (134 aisles), `department` (21 departments).

## Definitions
- **Basket** = one order.
- **Training** = each customer's earlier orders, **test** = each customer's last order (see `config/settings.yaml`).
- **New customers** = 10% of customers held out of training completely (cold-start test).

## What the pipeline creates (on Kaggle, during the run)
```
01_Dataset/lakehouse/bronze/{orders,order_products,products,aisles,departments}   raw copy (Delta tables)
01_Dataset/lakehouse/silver/{order_items,orders,products}                          clean, typed, enriched (Delta tables)
01_Dataset/lakehouse/quarantine/order_items_rejected                               rejected rows with the reason
01_Dataset/lakehouse/gold                                                          summary tables
```
