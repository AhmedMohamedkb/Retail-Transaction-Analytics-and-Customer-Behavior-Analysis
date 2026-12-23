# Retail Transaction Analytics and Customer Behavior Analysis

**Big Data Analytics (CS455) — MSA University — Course Project**

An Apache Spark pipeline and Streamlit dashboard on the H&M Personalized Fashion Recommendations data
([Kaggle competition data](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data),
**34.56 GB**): 31.8 million real purchases (September 2018 – September 2020) of about 1.37 million customers,
105,542 articles and about 105,000 product photos.

**Research question:** Are association rules mined *inside customer segments* more useful on later baskets than
rules mined on *all customers together* (global FP-Growth)? Two kinds of segments are compared: RFM segments
(customer value) and taste segments (what customers buy). A basket = one customer's purchases on one day.

## Quick start on any Windows PC (nothing to install)

The folder `08_Python_Environment` contains everything the project needs: Python 3.13 with the packages, Java 17,
Spark 4.0 + Delta Lake, and the Hadoop helpers for Windows. No Internet connection is needed.

1. Unzip the project to a short path, e.g. `C:\CS455_Project` (Windows Explorer cannot unzip very long paths).
2. Double-click **`3_Open_Website.bat`**: the dashboard opens in the browser (http://localhost:8501).
3. Optional: double-click **`4_Run_Tests.bat`** to run the automated tests (Spark, Delta Lake, models, website).

The full pipeline runs on Kaggle, where the 34.56 GB of data is attached as notebook input: see "How to run" below.
Its results go to `03_Results`, and the Spark event logs of the run to `07_Exports/hm_spark_event_logs.zip`.

## Project structure

```text
1_Install_Requirements.bat    only for a PC WITHOUT 08_Python_Environment: installs packages, Java 17, winutils
2_Make_Kaggle_Code_Zip.bat    packs the code into 07_Exports/retail_project_code.zip
3_Open_Website.bat            opens the website (http://localhost:8501)
4_Run_Tests.bat               runs the automated tests

01_Dataset/          the Lakehouse tables are written here when the pipeline runs locally (the data itself stays on Kaggle)
02_Notebooks/        1_HM_Full_Pipeline_Kaggle.ipynb: runs everything on Kaggle
                     2_HM_Scalability_Kaggle.ipynb: data size x number of workers + pandas baseline
                     3_HM_Large_Photos_Kaggle.ipynb: larger product photos for the website (optional, no Spark)
03_Results/          tables/, metrics/, explorer/ (data of the "Check two pieces" tool) and images/ (product photos), written by
                     the pipeline (unzipped from 07_Exports/hm_results.zip)
04_Source_Code/
  config/settings.yaml   modes, Spark settings, tuning grids
  src/
    run_pipeline.py      command-line entry point (main run)
    run_scalability.py   command-line entry point (scalability experiment)
    pipeline.py          runs every step in order
    data_engineering/    sources, bronze, audit, silver, quality, images, gold, delta_reliability
    analytics/           retail and customer behaviour tables (Spark SQL), EDA statistics and correlations
    segmentation/        RFM segments and taste segments (K-Means)
    association_rules/   baskets and FP-Growth (global and per segment, mined once)
    evaluation/          train/test split, rule experiment + recommender, Spark optimization, scalability,
                         index of the "Check two pieces" tool
    reporting/           the final report (course template) and the presentation, built from 03_Results
    utils/               config, Spark session, Delta/Parquet table helpers, run environment
  website/             Streamlit website: app.py + views/ (9 pages, incl. "Try the model") + components/
  tests/               pytest tests on small synthetic data in the H&M format
  tools/               make_kaggle_zip.py, build_python_environment.py, make_submission.py
  requirements.txt     Spark 4.0 + Delta Lake 4.0 (versions must match)
05_Documentation/    Report/ (Word_Version and Overleaf_Version) and Presentation/ (PowerPoint), built from 03_Results by
                     python -m src.reporting.build_report / build_overleaf / build_slides (from 04_Source_Code)
                     (build_report needs the course template: set REPORT_TEMPLATE to the full path of the .docx)
06_Related_Work/     References_2024-2026.docx: the references of the report (papers from 2024-2026, DOI links)
07_Exports/          retail_project_code.zip (upload to Kaggle) + the Kaggle outputs: hm_results.zip,
                     hm_spark_event_logs.zip, hm_scalability_results.zip
08_Python_Environment/  Python 3.13 + packages, Java 17, Hadoop winutils, Delta Lake jars (made by
                     tools/build_python_environment.py; about 1.2 GB, so it is shared on Google Drive, not GitHub)
09_Website_Video/    Final_Website_Tour.mp4: a full video tour of the website (Google Drive)
```

## Method

1. **Bronze:** the three CSV files copied as text into **Delta Lake** tables (purchases split by month).
2. **Audit:** size, missing values, invalid values, repeated rows, basket sizes, returning customers.
3. **Silver + Quarantine:** typed and validated purchases; rejected rows go to Quarantine with a reason. H&M writes one
   row per piece, so identical rows (same customer, day and article) become one order line with a quantity; the
   reconciliation counts every raw row. Baskets = one customer's day. Every line is enriched with the article (name,
   product type, section, colour) and the customer's age. Order lines are partitioned by day of the week.
   Delta checks: schema enforcement, schema evolution, time travel and restore.
4. **Photos:** Spark reads every product photo (binaryFile for the sizes, the built-in image source to decode each
   JPEG): broken files, articles without a photo, sizes. Small thumbnails are saved for the website.
5. **Gold:** retail analytics with Spark SQL (sales by month and day, sections, product types, articles, basket sizes,
   store vs online, age groups, days between baskets).
6. **Split:** training = each customer's earlier baskets, test = each customer's last basket. 10% of customers are
   held out of training completely, so they are new customers in the test.
7. **Two customer segmentations** with Spark MLlib K-Means on the training baskets, K = 2..8 compared with
   Silhouette / Davies–Bouldin / Calinski–Harabasz:
   - **RFM segments**: days since the last basket, number of baskets, money spent.
   - **Taste segments**: share of items in each H&M section (Ladieswear, Divided, Menswear, Sport, ...).
8. **FP-Growth** on baskets at article level and product-type level, four methods: global rules (baseline),
   RFM-segment rules, taste-segment rules (proposed), hybrid (taste rules first, global rules fill the gaps).
   New customers have no RFM segment; they are placed in a taste segment from the items in their basket.
9. **Tuning on the training baskets only:** min support × min confidence (× shrinkage for segment rules) are scored on
   each customer's last training basket (validation); each method keeps its own best setting. FP-Growth is mined
   once at the lowest support, because every higher support is an exact subset of those rules.
10. **One final test on every test basket:** one article is hidden (chosen by a fixed hash: H&M does not record the
    order of pieces within a day) and must be guessed from the rest of the basket (Hit@1/3/5, precision / recall /
    F1 @5, coverage), plus rule stability and support / confidence / lift / leverage, and the time and memory each
    method needs. Reference point: the most popular items (no rules). Differences smaller than the margin of error
    (two standard errors) are reported as "about equal".
11. **Spark SQL optimization:** the same query on raw Bronze, on Silver without tuning, and optimized (partition and
    column pruning, broadcast join, AQE, cache), with `explain()` plans and a result-equivalence check.
12. **Scalability:** 25 / 50 / 100 % of the customers with 1 / 2 / 4 Spark workers, against a single-machine pandas +
    scikit-learn baseline (time per stage and peak memory).

## How to run

Data on Kaggle: https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data
(open the competition once and click **Join Competition** to accept its rules).

1. `1_Install_Requirements.bat` (only the first time).
2. `2_Make_Kaggle_Code_Zip.bat`, then on Kaggle: **Create → New Dataset** → upload
   `07_Exports/retail_project_code.zip` → name it `retail-project-code`
   (next times: open it → **New Version**). The Kaggle account must be phone-verified for Internet.
3. On Kaggle: **Create → New Notebook → File → Import Notebook** → `02_Notebooks/1_HM_Full_Pipeline_Kaggle.ipynb`.
   **Add Input**: the competition "H&M Personalized Fashion Recommendations" and `retail-project-code` (latest
   version). **Settings**: Internet **On**, Accelerator **None**. First set `MODE = 'sample'` (10 % of the customers)
   as a quick check, then `MODE = 'full'`. **Save Version → Save & Run All** (the browser can be closed).
4. When it finishes: **Output** → download `hm_results.zip` and `hm_spark_event_logs.zip` into `07_Exports`, and unzip
   `hm_results.zip` into `03_Results`. Also download the finished notebook (with its outputs) into `02_Notebooks`.
5. Same way, run `02_Notebooks/2_HM_Scalability_Kaggle.ipynb` (it can run at the same time in a second notebook).
   Download `hm_scalability_results.zip` into `07_Exports` and unzip it into `03_Results`.
6. `3_Open_Website.bat` opens the website.
7. Tests: from `04_Source_Code`, `python -m pytest tests/ -v`.

## Limitations

- Prices are scaled by H&M (not a real currency): spend and revenue are good for comparing, not as money amounts.
- Only the day of each purchase is known (no time of day), so a basket is one customer's day and the order of the
  pieces inside it is unknown.
- Few customer attributes (age, club status); new customers are simulated by holding 10% of customers out of training.
- Kaggle runs Spark on one machine (`local[*]`). Speed-ups come from pruning, joins and caching, not from more machines.
