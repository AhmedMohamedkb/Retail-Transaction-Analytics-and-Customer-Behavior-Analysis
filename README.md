# Retail Transaction Analytics and Customer Behavior Analysis

**Big Data Analytics (CS455) — MSA University — Course Project**

An Apache Spark pipeline and Streamlit dashboard on the Instacart Market Basket Analysis data
([Kaggle dataset](https://www.kaggle.com/datasets/psparks/instacart-market-basket-analysis), the original
competition files, CC0):
about 3.4 million real online grocery orders (33.8 million order items) from about 200 thousand customers.

**Research question:** Are association rules mined *inside customer segments* more useful on later orders than
rules mined on *all customers together* (global FP-Growth)? Two kinds of segments are compared: RFM-style segments
(customer value) and taste segments (what customers buy).

## Quick start on any Windows PC (nothing to install)

The folder `08_Python_Environment` contains everything the project needs: Python 3.13 with the packages, Java 17,
Spark 4.0 + Delta Lake, and the Hadoop helpers for Windows. No Internet connection is needed.

1. Unzip the project to a short path, e.g. `C:\CS455_Project` (Windows Explorer cannot unzip very long paths).
2. Double-click **`3_Open_Website.bat`**: the dashboard opens in the browser (http://localhost:8501).
3. Optional: double-click **`4_Run_Tests.bat`** to run the 32 automated tests (Spark, Delta Lake, models, website).

The full pipeline itself runs on Kaggle (8.4 hours on all data): see "How to run" below. Its results are already in
`03_Results`, and the Spark event logs of that run are in `07_Exports/instacart_spark_event_logs.zip`.

## Project structure

```text
1_Install_Requirements.bat    only for a PC WITHOUT 08_Python_Environment: installs packages, Java 17, winutils
2_Make_Kaggle_Code_Zip.bat    packs the code into 07_Exports/retail_project_code.zip
3_Open_Website.bat            opens the website (http://localhost:8501)
4_Run_Tests.bat               runs the 32 automated tests

01_Dataset/          local copy of the dataset (instacart_dataset_kaggle.zip, raw/ CSV files)
02_Notebooks/        1_Instacart_Full_Pipeline_Kaggle.ipynb: runs everything on Kaggle (with the outputs of our run)
                     2_Instacart_Scalability_Kaggle.ipynb: data size x number of workers + pandas baseline
03_Results/          tables/, metrics/ written by the pipeline (unzipped from 07_Exports/instacart_results.zip)
                     + explorer/ (training-order lists for the website's "Try the model" page)
04_Source_Code/
  config/settings.yaml   modes, Spark settings, tuning grids
  src/
    run_pipeline.py      command-line entry point (main run)
    run_scalability.py   command-line entry point (scalability experiment)
    pipeline.py          runs every step in order
    data_engineering/    sources, bronze, audit, silver, quality, gold, delta_reliability
    analytics/           retail and customer behaviour tables (Spark SQL), EDA statistics and correlations
    segmentation/        RFM-style segments and taste segments (K-Means)
    association_rules/   baskets and FP-Growth (global and per segment, cached, mined once)
    evaluation/          train/test split, rule experiment + recommender, Spark optimization, scalability
    reporting/           the final report (course template) and the presentation, built from 03_Results
    utils/               config, Spark session, Delta/Parquet table helpers, run environment
  website/             Streamlit website: app.py + views/ (8 pages, incl. "Try the model") + components/
  tests/               pytest tests on small synthetic data
  tools/               make_kaggle_zip.py, build_explorer_index.py, build_python_environment.py,
                       make_submission.py
  requirements.txt     Spark 4.0 + Delta Lake 4.0 (versions must match)
05_Documentation/    Report/ (Word_Version and Overleaf_Version) and Presentation/ (PowerPoint), built from 03_Results by
                     python -m src.reporting.build_report / build_overleaf / build_slides (from 04_Source_Code)
06_Related_Work/     References_2024-2026.docx: the 19 references of the report (papers from 2024-2026, DOI links)
07_Exports/          retail_project_code.zip (upload to Kaggle) + the Kaggle outputs: instacart_results.zip,
                     instacart_spark_event_logs.zip, instacart_scalability_results.zip
08_Python_Environment/  Python 3.13 + packages, Java 17, Hadoop winutils, Delta Lake jars (made by
                     tools/build_python_environment.py; about 1.2 GB, so it is shared on Google Drive, not GitHub)
09_Website_Video/    Final_Website_Tour.mp4: a full video tour of the website, every page and control (Google Drive)
```

## Method

1. **Bronze:** the CSV files copied as text into **Delta Lake** tables (the two order-product files become one table).
2. **Audit:** size, missing values, invalid values, duplicates, basket sizes.
3. **Silver + Quarantine:** typed and validated order items enriched with order (customer, order number, day, hour) and
   product (name, aisle, department, organic flag); rejected rows go to Quarantine with a reason; row counts are
   reconciled. Silver order items are partitioned by day of the week. Delta checks: schema enforcement, schema
   evolution, time travel and restore.
4. **Gold:** retail analytics with Spark SQL (orders by day and hour, departments, aisles, products, basket sizes,
   reorders, days between orders).
5. **Split:** training = each customer's earlier orders, test = each customer's last order (Instacart's own split).
   10% of customers are held out of training completely, so they are new customers in the test.
6. **Two customer segmentations** with Spark MLlib K-Means on the training orders, K = 2..8 compared with
   Silhouette / Davies–Bouldin / Calinski–Harabasz:
   - **RFM-style segments**: days between orders, number of orders, number of items (no prices in Instacart).
   - **Taste segments**: share of items per department + share of organic items.
7. **FP-Growth** on orders at product level and aisle level, four methods: global rules (baseline),
   RFM-segment rules, taste-segment rules (proposed), hybrid (taste rules first, global rules fill the gaps).
   New customers have no RFM segment; they are placed in a taste segment from the items in their basket.
8. **Tuning on the training orders only:** min support × min confidence (× shrinkage for segment rules) are scored on
   each customer's last training order (validation); each method keeps its own best setting. FP-Growth is mined
   once at the lowest support, because every higher support is an exact subset of those rules.
9. **One final test on every test order:** the product added to the cart last is hidden and must be guessed from the
   rest of the cart (Hit@1/3/5, precision / recall / F1 @5, coverage), plus rule stability and support / confidence /
   lift / leverage, and the time and memory each method needs. Reference point: the most popular items (no rules).
   Differences smaller than the margin of error (two standard errors) are reported as "about equal".
10. **Spark SQL optimization:** the same query on raw Bronze, on Silver without tuning, and optimized (partition and
    column pruning, broadcast join, AQE, cache), with `explain()` plans and a result-equivalence check.
11. **Scalability:** 25 / 50 / 100 % of the customers with 1 / 2 / 4 Spark workers, against a single-machine pandas +
    scikit-learn baseline (time per stage and peak memory).

## How to run

Dataset on Kaggle: https://www.kaggle.com/datasets/psparks/instacart-market-basket-analysis

1. `1_Install_Requirements.bat` (only the first time).
2. `2_Make_Kaggle_Code_Zip.bat`, then on Kaggle: **Create → New Dataset** → upload
   `07_Exports/retail_project_code.zip` → name it `retail-project-code`
   (next times: open it → **New Version**). The Kaggle account must be phone-verified for Internet.
3. On Kaggle: **Create → New Notebook → File → Import Notebook** → `02_Notebooks/1_Instacart_Full_Pipeline_Kaggle.ipynb`.
   **Add Input**: the dataset above and `retail-project-code` (use its latest version).
   **Settings**: Internet **On**, Accelerator **None**. Then **Save Version → Save & Run All**
   (about 8–9 hours; the browser can be closed).
4. When it finishes: **Output** → download `instacart_results.zip` and `instacart_spark_event_logs.zip` into `07_Exports`,
   and unzip `instacart_results.zip` into `03_Results`. Also download the finished notebook (with its outputs) into
   `02_Notebooks`.
5. Same way, run `02_Notebooks/2_Instacart_Scalability_Kaggle.ipynb` (about 2 hours; it can run at the same time as
   step 3 in a second notebook). Download `instacart_scalability_results.zip` into `07_Exports` and unzip it into
   `03_Results`.
6. For the website's **Try the model** page, the six CSV files must be in `01_Dataset/raw`
   (unzip `01_Dataset/instacart_dataset_kaggle.zip` there), then from `04_Source_Code`:
   `python -m tools.build_explorer_index` (a few minutes; it checks that it rebuilds exactly the Kaggle run's
   training orders and taste segments, and writes `03_Results/explorer`).
7. `3_Open_Website.bat` opens the website.
8. Tests: from `04_Source_Code`, `python -m pytest tests/ -v`.

## Limitations

- No prices: customer value is measured in items, not money.
- No calendar dates: only the order of each customer's orders, day of week (0-6, names not published) and the gap in
  days (capped at 30). The test is each customer's last order.
- No customer attributes (age, location); new customers are simulated by holding 10% of customers out of training.
- Kaggle runs Spark on one machine (`local[*]`). Speed-ups come from pruning, joins and caching, not from more machines.
