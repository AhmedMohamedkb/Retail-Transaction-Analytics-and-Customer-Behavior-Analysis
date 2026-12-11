# Big Data Analytics (CS455) – Project Guidelines and where we meet each one

Project title: **Retail Transaction Analytics and Customer Behavior Analysis**
Dataset: **Instacart Market Basket Analysis** (Kaggle, 3.4M orders, 33.8M order items, 206k customers)

> More guidelines may be published later. Add them here and re-check this table.

## Phase 2 (announced 26 Nov 2026) – deadline **17 December 2026**
Report must follow `BigData_Project_Report_Template.docx` (IEEE style, supervised by Dr. Rabab Nabawy).

| # | Phase 2 requirement | Status |
|---|---|---|
| 1 | Dataset collection and preparation: document source, size, features, preparation steps | Done: Bronze → Silver/Quarantine, audit, reconciliation |
| 2 | EDA: descriptive statistics and visualisations of patterns, trends, distributions, relationships | Done: Gold tables + charts, descriptive-statistics table, Pearson correlations (`eda_*`) |
| 3 | Big data processing (Pandas, PySpark or other frameworks) | Done: Spark 4 + Delta Lake on Kaggle, Spark SQL optimisation, scalability vs pandas |
| 4 | At least one working ML / statistical / graph model | Done: K-Means (2 segmentations) + FP-Growth rules + recommender |
| 5 | Evaluation metrics (accuracy, precision, recall, F1 or project-specific) | Done: Hit@1/3/5, precision/recall/F1@5, coverage, stability, Silhouette/DBI |
| 6 | Results and comparison: tables, charts, interpretation against the objectives | Done: global and popularity baselines vs taste and hybrid, margin of error, cost per method |
| 7 | Interactive dashboard (Streamlit, Tableau, Plotly ...) | Done: Streamlit + Plotly website incl. "Try the model" page |
| 8 | Final technical report: problem, objectives, dataset, preprocessing, methodology, implementation, results, evaluation, conclusions | Done: `05_Documentation/Report/Word_Version/Final_Report.docx` (template filled) |
| 9 | Presentation and live demo: data processing, model execution, results, dashboard | Done: `05_Documentation/Presentation/Project_Presentation.pptx` (speaker notes include the live-demo steps) |

Important reminders from the instructor's email:
- Work on the approved topic only.
- Every team member contributes to implementation, analysis, documentation and presentation.
- Real data analysis and a working analytical / ML solution, **not just a dashboard or user interface**.
- All results must be **genuine and supported by evidence**.
- Every visualisation needs an explanation and an interpretation.
- The report and presentation must follow the given guidelines and the template.

What the template asks for, and where it comes from:
- **Table III** baseline vs proposed with quality metrics, time (s) and memory: `rule_evaluation_report.json` → `cost`.
- **Table IV / Fig. 2 scalability** (25 / 50 / 100 % × 1 / 2 / 4 workers, speedup): `scalability_results.csv`.
- **Reproducibility checklist**: code + README, dataset link, **Spark UI screenshots** (jobs, stages, executors,
  from `07_Exports/instacart_spark_event_logs.zip`), execution logs (`03_Results/logs`), configuration
  (`pipeline_execution_manifest.json` → `environment`).
- **Team contributions** table (member, ID, responsibilities): filled by the team.

## 1. Team and registration
| Requirement | Status |
|---|---|
| One topic from the approved list | Retail Transaction Analytics and Customer Behavior Analysis |
| Registration form with the full title, names and student IDs | To do by the team (names/IDs also go in `04_Source_Code/config/settings.yaml` → `project.team`, so they appear in the report and slides) |
| All members contribute and present | Split the sections in the "Who presents what" table of `05_Documentation/Presentation/presentation_outline.md` |

## 2. Mandatory Big Data Analytics requirements
| # | Requirement | Where it is done |
|---|---|---|
| 1 | Suitable dataset from a reliable source | Instacart via Kaggle (`01_Dataset/README.md`) |
| 2 | Why the dataset fits the problem | Report §4 (real baskets = real orders, repeat customers, readable products, 33.8M rows) |
| 3 | Preprocessing: missing values, duplicates, inconsistent data | Audit + Silver + Quarantine (`src/data_engineering/`), report §5, website page "Data & Method" |
| 4 | At least one technique | K-Means clustering (2 segmentations) **and** FP-Growth association rules |
| 5 | Suitable tools | Apache Spark 4 (PySpark, Spark SQL, MLlib), Delta Lake, Python, Streamlit, Plotly |
| 6 | Experiments + metrics | K sweep (Silhouette, Davies–Bouldin, Calinski–Harabasz); rules (support, confidence, lift, leverage, Hit@K, coverage, stability); Spark timing |
| 7 | Visualise and interpret | 7-page website + figures in the report |
| 8 | Limitations and improvements | Report §IX, website |

## 3. Implementation and evaluation
| Requirement | Where |
|---|---|
| Recent research papers | `verified_references.md` (every DOI cited in the report checked on Crossref, 2026-12-01 and 2026-12-11), report §II |
| Problem, objectives, motivation | Report §I |
| Research gap | Report §II (last paragraph) |
| Baseline | Global FP-Growth rules (+ most-popular reference); pandas + scikit-learn for processing |
| Proposed improvement | Taste-segment rules (+ hybrid with global fallback), tuned on validation data only |
| Experiments, metrics, comparison with baseline | Report §VII–§VIII, Tables III–V, website page "Main Experiment" |
| Strengths and limitations | Report §VIII.D and §IX |

## 4. Final report (14 required parts)
`python -m src.reporting.build_report` (in `04_Source_Code`) fills the course template and writes
`05_Documentation/Report/Word_Version/Final_Report.docx` from the real results in `03_Results`. Where each part is:
1 Title and team: title block + Table VII · 2 Problem, objectives, motivation: §I · 3 Related work and gap: §II ·
4 Dataset: §III.A, Table I · 5 Preprocessing: §V · 6 Methodology: §VI · 7 Tools and implementation: §IV.B, Table II,
§VI.C · 8 Experimental setup and baseline: §VI.A, §VII · 9 Metrics and results: §VII, §VIII.A–B · 10 Visualisations
and interpretation: Figs. 1–7, §III.B, §VIII.C · 11 Comparison with the baseline: Tables III–V, Fig. 4 ·
12 Discussion, limitations, future work: §VIII.D, §IX · 13 References · 14 Repository and reproduction: Appendix
(reproducibility checklist with Spark UI screenshots).

## 5. Presentation
`05_Documentation/Presentation/Project_Presentation.pptx` (+ outline with speaker notes): problem, dataset and
preprocessing, techniques, live demo (website) or recorded Kaggle run, results and charts, baseline comparison,
findings, limitations, improvements. **Every member presents a part.**

---

## Original text (as given by the instructor)

**1. Team Formation** – Each team must consist of exactly 4 students. Each team must select ONE project topic from the
approved Big Data Analytics project list. All team members must contribute to data collection, preprocessing,
implementation, experimentation, documentation, and presentation.

**2. Project Registration** – Register the selected project using the Project Registration Form. Write the complete
project title clearly. Provide the names and student IDs of all four team members.

**3. Mandatory Big Data Analytics Requirements** – (1) Select a suitable dataset from a reliable source, such as Kaggle,
UCI Machine Learning Repository, or another approved data repository. (2) Explain why the selected dataset is
appropriate for the project's problem and objectives. (3) Perform data preprocessing, including handling missing
values, duplicates, inconsistent data, and other relevant data-quality issues. (4) Apply at least one appropriate Big
Data Analytics or data mining technique, such as clustering, classification, regression, association rule mining, or
another instructor-approved method. (5) Use suitable tools and programming languages, such as Python, R, Pandas,
Scikit-learn, or Apache Spark. (6) Conduct experiments and evaluate the results using appropriate metrics.
(7) Visualize and interpret the results to extract meaningful insights. (8) Explain the limitations of the selected
approach and suggest possible improvements.

**4. Project Implementation and Evaluation** – Review relevant and recent research papers; identify the problem
statement, research objectives, and motivation; identify a research gap or an opportunity for improvement; select and
describe an appropriate dataset; implement a suitable baseline or reference approach; apply an appropriate analytical
technique and propose a clear improvement where applicable; perform experiments; evaluate the results using suitable
metrics; compare the proposed approach with the baseline; interpret the findings and discuss strengths and
limitations. Example metrics – Classification: Accuracy, Precision, Recall, F1-score, Confusion Matrix. Regression:
MAE, MSE, RMSE, R². Clustering: Silhouette Score, Davies–Bouldin Index. Association Rule Mining: Support, Confidence,
Lift.

**5. Final Report Requirements** – (1) Project title and team members. (2) Problem statement, objectives, and
motivation. (3) Related work and research gap. (4) Dataset description, source, features, and size. (5) Data
preprocessing and preparation steps. (6) Methodology and the selected Big Data Analytics techniques. (7) Tools,
programming languages, libraries, and implementation details. (8) Experimental setup and baseline approach.
(9) Evaluation metrics and experimental results. (10) Visualizations and interpretation of findings. (11) Comparison
with the baseline or alternative approaches. (12) Discussion, limitations, and future work. (13) References.
(14) Repository or source-code link, with instructions to reproduce the experiments.

**6. Final Presentation and Demonstration** – The project problem and objectives; the dataset and preprocessing
steps; the selected analytical techniques; the implemented solution and a live demonstration or recorded execution;
experimental results, evaluation metrics, and visualizations; the comparison with the baseline; the key findings,
limitations, and proposed improvements. All team members must participate in the presentation and demonstrate their
understanding of the work.
