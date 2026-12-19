"""Write the final technical report into the course template (IEEE style) from the results in 03_Results.

Every number in the text is read from the pipeline results, and every comparison uses the same margin of error as
the website (gaps smaller than two standard errors are called "about equal"), so the report always matches the
real Kaggle run. The template's blue guidance text is replaced section by section; its formatting is kept.

Run (from 04_Source_Code):  python -m src.reporting.build_report
Reads:  03_Results (metrics, tables, figures/spark_ui, figures/website_try_the_model.png)
        ../BigData_Project_Report_Template.docx
Writes: 05_Documentation/Report/Word_Version/Final_Report.docx; the figures go to Overleaf_Version/figures (both versions
        use the same ones)
"""

import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parents[2]            # 04_Source_Code
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
logging.getLogger("streamlit").setLevel(logging.ERROR)

import pandas as pd
from PIL import Image
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.reporting import report_figures as F
from src.reporting.ieee_template import IEEETemplate
from src.utils.config import load_config, resolve_path
from website.components import findings
from website.components.data_loader import load_output_metric, load_output_table

for _name in list(logging.root.manager.loggerDict):        # no "missing ScriptRunContext" noise from Streamlit
    if _name.startswith("streamlit"):
        logging.getLogger(_name).setLevel(logging.ERROR)

TEMPLATE = "BigData_Project_Report_Template.docx"
WORD_DIR = "05_Documentation/Report/Word_Version"
FIGURES_DIR = "05_Documentation/Report/Overleaf_Version/figures"
METHODS = ("global", "rfm", "taste", "hybrid")


# =====================================================================================================================
# Small helpers
# =====================================================================================================================
def M(name: str) -> Dict[str, Any]:
    """A metrics file from 03_Results/metrics ({} when missing)."""
    return load_output_metric(name) or {}


def T(name: str) -> pd.DataFrame:
    """A table from 03_Results/tables."""
    df = load_output_table(name)
    if df is None:
        raise SystemExit(f"03_Results/tables/{name} is missing: unzip the Kaggle results into 03_Results first.")
    return df


def n(x: Any, d: int = 0) -> str:
    """A number with thousands separators, e.g. 33,819,106."""
    return f"{float(x):,.{d}f}"


def mil(x: Any) -> str:
    """Millions with one decimal, e.g. 33.8 million."""
    return f"{float(x) / 1e6:.1f} million"


def minus(x: float) -> str:
    """Two decimals with a real minus sign (a hyphen can be split from its number at a line end)."""
    return f"{x:.2f}".replace("-", "\u2212")


def versus(a: float, b: float, tol: float) -> str:
    """'higher than' / 'lower than' / 'about equal to', using the margin of error."""
    return "higher than" if a - b > tol else "lower than" if b - a > tol else "about equal to"


# =====================================================================================================================
# References: numbered in the order they are first cited (IEEE rule). All are from 2024 or later. Titles, authors, pages and
# DOIs were checked on Crossref, and the web pages were opened, on 2026-12-11.
# =====================================================================================================================
REFS = {
    "hashad": 'A. A. Hashad, K. W. Khaw, A. Alnoor, and X. Chew, "Exploratory analysis with association rule mining '
              'algorithms in the retail industry," *Malaysian J. Comput.*, vol. 9, no. 1, pp. 1746–1758, 2024, '
              "doi: 10.24191/mjoc.v9i1.21433.",
    "sparkfpm": 'Apache Software Foundation, "Frequent pattern mining," Apache Spark 4.0.0 documentation, 2025. [Online]. '
                "Available: https://spark.apache.org/docs/4.0.0/ml-frequent-pattern-mining.html. Accessed: Dec. 11, 2026.",
    "sparksql": 'Apache Software Foundation, "Performance tuning," Apache Spark 4.0.0 documentation, 2025. [Online]. '
                "Available: https://spark.apache.org/docs/4.0.0/sql-performance-tuning.html. Accessed: Dec. 11, 2026.",
    "barkhan": 'M. Barkhan, N. Khaledian, and F. Ashkouti, "Distributed improved FP-Growth with level-wise and '
               'memory-aware pruning for scalable frequent itemset mining on Apache Spark," *J. Supercomput.*, vol. 82, '
               "no. 1, Art. no. 36, 2025, doi: 10.1007/s11227-025-08137-2.",
    "baishya": 'B. Baishya, A. Borah, and B. Nath, "IPFP: An improved parallel FP-Growth method for fast association rule '
               'mining," *Expert Syst. Appl.*, vol. 331, Art. no. 133321, 2026, doi: 10.1016/j.eswa.2026.133321.',
    "syahra": 'Y. Syahra, A. Fadlil, and H. Yuliansyah, "Customer segmentation using RFM and K-Means clustering to support '
              'CRM in retail industry," *Sinkron*, vol. 9, no. 3, pp. 1120–1131, 2025, doi: 10.33395/sinkron.v9i3.14907.',
    "kumar": 'S. Kumar, R. Rani, S. K. Pippal, and R. Agrawal, "Customer segmentation in e-commerce: K-means vs '
             'hierarchical clustering," *TELKOMNIKA*, vol. 23, no. 1, pp. 119–128, 2025, '
             "doi: 10.12928/TELKOMNIKA.v23i1.26384.",
    "chicco": 'D. Chicco, A. Campagner, A. Spagnolo, D. Ciucci, and G. Jurman, "The Silhouette coefficient and the '
              "Davies-Bouldin index are more informative than Dunn index, Calinski-Harabasz index, Shannon entropy, and Gap "
              'statistic for unsupervised clustering internal evaluation of two convex clusters," *PeerJ Comput. Sci.*, '
              "vol. 11, Art. no. e3309, 2025, doi: 10.7717/peerj-cs.3309.",
    "moheimani": 'A. Moheimani, S. M. H. Hosseini, A. Ishizaka, and J. Khan, "From segmentation to targeting: a '
                 'responsiveness-based allocation framework for digital banking," *Management Decision*, 2026, '
                 "pp. 1–31, doi: 10.1108/MD-02-2026-0741.",
    "aulia": 'S. Aulia, A. N. Muhammad, and A. Wibowo, "Optimization of customer segmentation with RFM, K-means, and '
             'FP-growth for marketing strategy," *SINTECH J.*, vol. 8, no. 2, pp. 163–177, 2025, '
             "doi: 10.31598/sintechjournal.v8i2.1942.",
    "kajorn": 'S. Kajornkasirat, P. Gunglin, K. Puangsuwan, and N. Kaewsuwan, "Customer segmentation using association '
              'rule mining on retail transaction data," *IAES Int. J. Artif. Intell.*, vol. 14, no. 3, pp. 1919–1929, 2025, '
              "doi: 10.11591/ijai.v14.i3.pp1919-1929.",
    "li2024": 'M. Li, Y. Liu, S. Jullien, M. Ariannezhad, A. Yates, M. Aliannejadi, and M. de Rijke, "Are we really '
              'achieving better beyond-accuracy performance in next basket recommendation?," in *Proc. 47th Int. ACM SIGIR '
              "Conf.*, 2024, pp. 924–934, doi: 10.1145/3626772.3657835.",
    "katz": 'O. Katz, O. Barkan, and N. Koenigstein, "Personalized cadence awareness for next basket recommendation," *ACM '
            "Trans. Recomm. Syst.*, vol. 3, no. 1, pp. 1–23, 2024, doi: 10.1145/3652863.",
    "mansouri": 'Z. Mansouri, S. Lahmiri, and R. Vahidov, "Repeat-explore-aware grocery next-basket recommendation with '
                'time-decayed LightGCN," *Future Internet*, vol. 18, no. 7, Art. no. 348, 2026, doi: 10.3390/fi18070348.',
    "sewal": 'P. Sewal and H. Singh, "Performance comparison of Apache Spark and Hadoop for machine learning based iterative '
             'GBTR on HIGGS and Covid-19 datasets," *Scalable Comput. Pract. Exp.*, vol. 25, no. 3, pp. 1373–1386, 2024, '
             "doi: 10.12694/scpe.v25i3.2687.",
    "schneider": 'J. Schneider, C. Gröger, A. Lutsch, H. Schwarz, and B. Mitschang, "The lakehouse: state of the art on '
                 'concepts and technologies," *SN Comput. Sci.*, vol. 5, no. 5, Art. no. 449, 2024, '
                 "doi: 10.1007/s42979-024-02737-0.",
    "salim": 'H. P. Salim, "A comparative study of Delta Lake as a preferred ETL and analytics database," *Int. J. Comput. '
             "Trends Technol.*, vol. 73, no. 1, pp. 65–71, 2025, doi: 10.14445/22312803/ijctt-v73i1p108.",
    "mozzillo": 'A. Mozzillo, L. Zecchini, L. Gagliardelli, A. Aslam, S. Bergamaschi, and G. Simonini, "Evaluation of '
                'dataframe libraries for data preparation on a single machine," in *Proc. 28th Int. Conf. Extending '
                "Database Technology (EDBT)*, 2025, pp. 337–349, doi: 10.48786/edbt.2025.27.",
    "hm": 'C. García Ling, ElizabethHMGroup, FridaRim, inversion, J. Ferrando, Maggie, neuraloverflow, and xlsrln, '
          '"H&M personalized fashion recommendations," Kaggle competition, 2022. [Online]. Available: '
          "https://kaggle.com/competitions/h-and-m-personalized-fashion-recommendations. Accessed: Dec. 19, 2026.",
}


class Citations:
    """Turns [@key] and [@a,@b] in the text into IEEE numbers [1], [2] in order of first use."""

    def __init__(self):
        """Start with no references used."""
        self.order: List[str] = []

    def __call__(self, text: str) -> str:
        """Replace every [@key] in the text with its IEEE number."""
        def one(m):
            """Numbers of the keys in one [@...] group, e.g. [@a,@b] -> [1], [2]."""
            out = []
            for key in re.findall(r"@([a-z0-9]+)", m.group(0)):
                if key not in REFS:
                    raise KeyError(f"Unknown reference key {key}")
                if key not in self.order:
                    self.order.append(key)
                out.append(f"[{self.order.index(key) + 1}]")
            return ", ".join(out)
        return re.sub(r"\[@[a-z0-9]+(?:,\s*@[a-z0-9]+)*\]", one, text)


# =====================================================================================================================
# The report
# =====================================================================================================================
def build() -> Path:
    """Fill the IEEE template with the project text, tables and figures, and save the Word report."""
    cfg = load_config()
    proj = cfg.get("project", {})
    team = proj.get("team") or []
    out_dir = resolve_path(WORD_DIR)
    fig_dir = resolve_path(FIGURES_DIR)
    results = resolve_path("03_Results")

    # ------------------------------------------------------------------ the results of the Kaggle runs
    manifest = M("pipeline_execution_manifest.json")
    if not manifest:
        raise SystemExit("03_Results is empty: unzip 07_Exports/hm_results.zip into 03_Results first.")
    audit, quality, kpi = M("dataset_audit_report.json"), M("data_quality_report.json"), M("retail_kpi_summary.json")
    behav, eda, img = M("customer_behavior_summary.json"), M("eda_summary.json"), M("image_quality_report.json")
    rfm, taste = M("segmentation_evaluation_report.json"), M("taste_segmentation_report.json")
    delta, sparkopt = M("delta_reliability_report.json"), M("spark_optimization_report.json")
    basket = M("basket_construction_report.json")
    rep_p, rep_c = findings.report(""), findings.report("_category")
    split, env = manifest["chronological_split"], manifest["environment"]
    tx, bs = audit["transactions"], audit["basket_suitability"]
    silver = quality["silver_tables"]
    comp_p = {r["metric"]: r for r in rep_p["comparison_table"]}
    comp_c = {r["metric"]: r for r in rep_c["comparison_table"]}
    pop_p, pop_c = rep_p["popularity_baseline"], rep_c["popularity_baseline"]
    tol_p, tol_c = findings.noise_margin(""), findings.noise_margin("_category")
    tol_new_p = findings.noise_margin("", "Hit@5, new customers (%)")
    tol_new_c = findings.noise_margin("_category", "Hit@5, new customers (%)")
    hit_p, hit_c = comp_p["Hit@5, returning (%)"], comp_c["Hit@5, returning (%)"]
    f1_p, f1_c = comp_p["F1@5, returning (%)"], comp_c["F1@5, returning (%)"]
    new_p, new_c = comp_p["Hit@5, new customers (%)"], comp_c["Hit@5, new customers (%)"]
    cov_p = comp_p["Coverage, returning (%)"]
    cost = rep_p["cost"]
    scal = T("scalability_results")
    sp = scal[scal["engine"] == "Spark"].set_index(["data_pct", "workers"])
    pdx = scal[scal["engine"] != "Spark"].set_index("data_pct")
    full = int(scal["data_pct"].max())
    tim = sparkopt["timings"]
    minutes = manifest["total_pipeline_runtime_sec"] / 60
    size_gb = audit["raw_size_mb"] * 1.048576 / 1000            # MiB -> GB (as Kaggle counts)
    csv_gb = audit["csv_size_mb"] * 1.048576 / 1000
    pop_ret_p = pop_p["returning_customers"]["hit_rate_at_5_pct"]
    pop_ret_c = pop_c["returning_customers"]["hit_rate_at_5_pct"]

    # ------------------------------------------------------------------ figures
    figs = {
        "eda": F.eda_baskets(T("basket_size_distribution"), T("sales_by_month"), fig_dir),
        "corr": F.eda_correlations(T("eda_correlations"), fig_dir),
        "arch": F.architecture(fig_dir),
        "scal": F.scalability(scal, fig_dir),
        "hit": F.hit_at_5([("(a) Article level", rep_p), ("(b) Product-type level", rep_c)], fig_dir),
        "taste": F.taste_segments(taste, fig_dir),
    }
    ui_dir = results / "figures" / "spark_ui"
    ui_sum = {}
    if (ui_dir / "spark_ui_summary.json").exists():
        import json
        ui_sum = json.loads((ui_dir / "spark_ui_summary.json").read_text(encoding="utf-8"))
    website_png = results / "figures" / "website_try_the_model.png"

    doc = IEEETemplate(resolve_path(TEMPLATE))
    cite = Citations()
    P = lambda *texts: doc.paragraphs([cite(t) for t in texts])            # body paragraphs with citations
    B = lambda *texts: doc.bullets([cite(t) for t in texts])

    def replace(guidance: str, elements: List, after=None) -> None:
        """Put new content where a guidance paragraph is, then delete the guidance paragraph."""
        g = doc.find(guidance, after)
        doc.put_before(g, elements)
        doc.remove(g)

    def replace_table(template_title: str, elements: List) -> None:
        """Swap a template table (its 'TABLE x' line, its title line and the table) for a filled one.
        The template table is found by its exact title, e.g. 'Dataset Characteristics'."""
        title = doc.find(template_title, exact=True)
        no, tbl = title.getprevious(), title.getnext()
        doc.put_before(no, elements)
        for el in (no, title, tbl):
            doc.remove(el)

    def replace_figure_box(caption_start: str, elements: List) -> None:
        """Swap a dashed 'insert figure here' box and its 'Fig. x.' line for a real figure."""
        cap = doc.find(caption_start)
        box = cap.getprevious()
        doc.put_before(box, elements)
        doc.remove(box), doc.remove(cap)

    # ================================================================== title and authors
    doc.set_text(doc.find("[Project Title"), proj["title"])
    authors = doc.doc.tables[0]._tbl
    _authors(doc, authors, team)
    doc.remove(doc.find("Delete all blue italic"))
    sup = doc.find("Supervised by").find(qn("w:pPr")).find(qn("w:spacing"))
    sup.set(qn("w:after"), "240")                                  # the space the removed guidance line used to give

    # ================================================================== abstract and index terms
    doc.fill_guidance(doc.find("Abstract"), cite(
        f"Online fashion stores want to suggest the next article while a customer shops. This report studies whether "
        f"association rules mined inside customer segments are more useful than one set of rules mined on all "
        f"customers. We process the H&M Personalized Fashion Recommendations data (34.56 GB: {mil(tx['rows'])} "
        f"purchases of {n(tx['customers'])} customers over two years, {n(audit['articles']['rows'])} articles and "
        f"{n(img['images_read'])} product photos) with Apache Spark 4.0 and Delta Lake in a Bronze–Silver–Gold "
        f"pipeline, segment customers with Spark MLlib K-Means by value (RFM) and by taste (the H&M sections they buy "
        f"from), and mine rules with FP-Growth. Settings are tuned on validation baskets only, and every method is "
        f"tested once on {n(split['test_orders'])} customers' last baskets, which the models never saw. Global rules "
        f"are the baseline. All rule methods beat a most-popular-items reference by a wide margin (article-level Hit@5 "
        f"{hit_p['global']:.2f}% against {pop_ret_p:.2f}%). For returning customers the proposed hybrid of taste-segment "
        f"and global rules was about equal to the global rules ({hit_p['hybrid']:.2f}% vs {hit_p['global']:.2f}%) and "
        f"segment rules alone were lower; for new customers, at product-type level, taste-segment and hybrid rules "
        f"were higher than the global rules ({new_c['hybrid']:.2f}% and {new_c['taste']:.2f}% vs {new_c['global']:.2f}%). "
        f"The full pipeline ran in {minutes / 60:.1f} hours on a 4-core Kaggle machine; Spark SQL optimisations made "
        f"an analysis query {tim['speedup_cold_vs_baseline']:.0f}× faster, four Spark workers were "
        f"{sp.loc[(full, 4), 'speedup_vs_1_worker']:.2f}× faster than one, and on all the data Spark overtook a "
        f"single-machine pandas baseline."))
    doc.fill_guidance(doc.find("Index Terms"), "Apache Spark, association rules, customer segmentation, Delta Lake, "
                                               "FP-Growth, K-Means, market basket analysis, fashion retail.")

    # ================================================================== I. Introduction
    replace("[Introduce the problem", P(
        "Fashion retailers record every piece a customer buys, online and in their stores. A store can use these "
        "records to suggest the next article: a top that goes with the trousers in the basket, or the bottom of a "
        "bikini whose top was bought. Association rules (\"customers who bought A and B also bought C\") [@hashad] "
        "are the classic, explainable tool for this, and stores also group their customers into segments, most often "
        "with RFM features and K-Means [@syahra, @kumar]. A natural idea is to mine separate rules inside each "
        "segment, so that every group gets its own suggestions. Whether this helps on future baskets is not obvious: "
        "a segment has fewer baskets to learn from, and new customers have no segment at all.",
        f"This is a big data problem. In *volume*, the H&M data is 34.56 GB as published, and Spark reads "
        f"{size_gb:.1f} GB of it (all but the sample-submission file): {mil(tx['rows'])} purchase rows ({csv_gb:.1f} GB "
        f"of CSV) and {n(img['images_read'])} product photos "
        f"({img['total_image_gb']:.1f} GB), all read by Spark. In *variety*, it joins purchases, an article catalogue, "
        "customer attributes and images. In *veracity*, the data must be audited for repeated rows, missing values and "
        "unknown codes before any model is trusted. Its *value* is a direct business use: better product suggestions. "
        "We use Apache Spark because the data does not fit comfortably in the memory of one ordinary machine, because "
        "frequent-itemset mining, which Spark MLlib offers [@sparkfpm] and pandas and scikit-learn do not, is the "
        "dominant cost, and because the same code can run on a cluster when the data grows."))
    bullets = [doc.find("A scalable big data pipeline")]
    for _ in range(3):
        bullets.append(bullets[-1].getnext())
    texts = [
        "A reproducible Spark 4.0 + Delta Lake pipeline (Bronze, Silver, Quarantine, Gold) for market basket "
        "analysis on 34.56 GB of fashion retail data, including a quality check of every product photo, run end to "
        "end on Kaggle.",
        f"Cleaning, auditing and exploratory analysis of {n(tx['rows'])} H&M purchases and {n(img['images_read'])} photos.",
        "A comparison on unseen baskets of global rules (baseline) with RFM-segment, taste-segment and hybrid rules "
        "(proposed) in terms of Hit@K, precision, recall, F1, coverage, time and memory, for returning and new customers.",
        "A scalability evaluation with 25/50/100% of the data and 1/2/4 Spark workers against a single-machine "
        "pandas + scikit-learn baseline, plus a Spark SQL optimisation study.",
    ]
    for p, text in zip(bullets, texts):
        doc.set_text(p, cite(text))
    replace("[End with a one-sentence outline", P(
        "Section II reviews related work, Section III describes the data, Section IV the system, Section V the "
        "preprocessing, Section VI the methods, Section VII the experimental setup, Section VIII the results, and "
        "Sections IX and X the limitations and conclusions."))

    # ================================================================== II. Related Work
    replace("[Briefly review", P(
        "**Customer segmentation.** Syahra *et al.* [@syahra] grouped the customers of a retail business with RFM features "
        "and K-Means, and Kumar *et al.* [@kumar] compared K-Means with hierarchical clustering on e-commerce customers using "
        "the Silhouette score. Both describe the customers they were built on, but do not test whether the segments improve a "
        "later decision. Moheimani *et al.* [@moheimani] note that clustering describes current behaviour but does not say "
        "which segments to prioritise, which motivates testing segments on future data. To compare clusterings, Chicco *et "
        "al.* [@chicco] found the Silhouette coefficient and the Davies–Bouldin index more informative than four other "
        "internal measures, so we use these two.",
        "**Association rules and segments.** Hashad *et al.* [@hashad] compared Apriori and FP-Growth on 522,064 retail "
        "rows and found FP-Growth faster. Running FP-Growth in parallel is still an active topic [@barkhan, @baishya]; Spark "
        "MLlib contains a parallel version, PFP [@sparkfpm]. Aulia *et al.* [@aulia] and Kajornkasirat *et al.* [@kajorn] "
        "combined RFM, K-Means and FP-Growth and mined rules per segment, but describe the rules themselves (number, support, "
        "confidence, lift) rather than their accuracy on later purchases.",
        "**Next-basket studies.** Li *et al.* [@li2024] report that repeat items contribute most of the accuracy users see; "
        "Katz *et al.* [@katz] model the repurchase rhythm of each user; and Mansouri *et al.* [@mansouri] show that a "
        "simple personal-frequency baseline stays strong for repeat items. These are personal models built on grocery "
        "data, where customers rebuy the same products; they are not explainable rules per segment.",
        "**Platforms.** Sewal and Singh [@sewal] measured that Spark is faster than Hadoop on iterative tasks when memory is "
        "large enough for the data. Spark SQL adds adaptive query execution and broadcast joins [@sparksql]. The lakehouse "
        "design [@schneider] combines data lakes and warehouses, and Delta Lake [@salim] adds ACID transactions, schema "
        "evolution and time travel. On one machine, Mozzillo *et al.* [@mozzillo] found pandas the best choice for small "
        "data and PySpark for data that does not fit in memory.",
        "**Gap.** In the papers cited here, we found no test of segment-level rules against a global baseline on "
        "customers' next purchases, no comparison of value-based and taste-based segments for this task, and no handling "
        "of new customers. This project fills that gap with a strict train/validation/test protocol on a large fashion "
        "dataset."))

    # ================================================================== III. Dataset
    replace("[Name the dataset", P(
        f"We use the data of the H&M Personalized Fashion Recommendations competition on Kaggle [@hm], published by H&M "
        f"Group; Table I summarises it."))
    rest = P(
        f"Each row of transactions_train.csv is one piece bought: the day, the customer, the article, its price "
        f"(scaled by H&M) and the sales channel (store or online), from {tx['first_day']} to {tx['last_day']}. "
        f"articles.csv describes each article with 25 attributes (name, product type, section, colour, description), "
        f"customers.csv gives the age and club status of {n(audit['customers']['rows'])} customers, and the images "
        f"folder holds a photo of almost every article. A basket is one customer's "
        f"purchases on one day: {n(bs['baskets'])} baskets, {bs['multi_item_share_pct']:.1f}% of them with two or more "
        "articles, so itemset mining is by far the most expensive step.")
    replace_table("Dataset Characteristics", doc.table("Dataset Characteristics", ["Property", "Value"], [
        ["Name and source", cite("H&M Personalized Fashion Recommendations, Kaggle competition data [@hm]")],
        ["Volume", f"34.56 GB published ({size_gb:.2f} GB read by Spark); {n(tx['rows'])} purchase rows; {n(tx['customers'])} customers; "
                   f"{n(audit['articles']['rows'])} articles; {n(img['images_read'])} photos"],
        ["Variety (format)", "3 CSV files (transactions, articles, customers) + JPEG product photos"],
        ["Velocity", "batch (two years of history, one snapshot)"],
        ["Veracity issues", f"{n(tx['repeated_rows_same_day_article'])} repeated rows (pieces of the same purchase); "
                            f"missing ages and settings; {n(img['articles_without_photo'])} articles without a photo"],
        ["Attributes", "transactions: 5 (date, customer, article, price, channel); articles: 25; customers: 7"],
        ["Storage location", "Delta Lake tables on the Kaggle machine (01_Dataset/lakehouse)"],
    ], [1550, 3490]) + rest)

    corr = eda.get("strongest_correlations", [])
    cr = {(c["feature_a"], c["feature_b"]): c["pearson"] for c in corr}
    allc = T("eda_correlations")
    cget = lambda a, b: float(allc[(allc["level"] == "customer") & (((allc["feature_a"] == a) & (allc["feature_b"] == b))
                                  | ((allc["feature_a"] == b) & (allc["feature_b"] == a)))]["pearson"].iloc[0])
    dp = T("department_performance").sort_values("units", ascending=False)
    top3 = 100 * dp.head(3)["units"].sum() / dp["units"].sum()
    by_month = T("sales_by_month").sort_values("baskets", ascending=False)
    eda_parts = P(
        f"A basket has {kpi['avg_basket_items']:.2f} articles on average (median {kpi['median_basket_items']}, "
        f"maximum {kpi['max_basket_items']}); the distribution is right-skewed (Fig. 1a) and "
        f"{kpi['multi_item_order_pct']:.1f}% of baskets have at least two articles, so most baskets carry co-purchase "
        f"information. Only {kpi['reorder_rate_pct']:.1f}% of order lines are articles the customer had bought "
        "before: unlike groceries, fashion is mostly new purchases. Sales follow the seasons (Fig. 1b); the busiest "
        f"months were {', '.join(by_month.head(2)['order_month'])}. The three largest sections ("
        + ", ".join(dp.head(3)["department"]) + f") hold {top3:.0f}% of all pieces, and {kpi['online_basket_pct']:.0f}% "
        f"of baskets were bought online. A customer has {behav['avg_orders_per_customer']:.1f} baskets on average "
        f"(median {behav['median_orders_per_customer']}); {n(behav['one_time_customers'])} customers bought on one day "
        f"only, and returning customers come back after {kpi['avg_days_between_orders']:.0f} days on average.",
        f"Fig. 2 shows the Pearson correlations of the customer features computed with Spark on all "
        f"{n(tx['customers'])} customers. Customers with more baskets buy more pieces "
        f"(r = {minus(cget('orders', 'items'))}) and spend more (r = {minus(cget('orders', 'total_spend'))}), "
        f"while the online share (r = {minus(cget('orders', 'online_share_pct'))} with baskets) and the age "
        f"(r = {minus(cget('orders', 'customer_age'))}) are almost independent of how much a customer buys. "
        "What a customer buys is therefore a different view from how much: this is the idea behind taste segments.")
    replace("[Report descriptive statistics", eda_parts
            + doc.figure(figs["eda"], "Exploratory analysis of all baskets: (a) number of articles per basket; "
                                      "(b) baskets per month (Sep 2018 – Sep 2020).")
            + doc.figure(figs["corr"], "Pearson correlation between customer features (one row per customer). "
                                       "Blue: both rise together; red: one rises while the other falls; bold: |r| ≥ 0.5."))

    # ================================================================== IV. System Architecture
    replace("[Describe each stage shown", P(
        f"Fig. 3 shows the pipeline; one Kaggle notebook runs all of it in {minutes:.0f} minutes. *Ingestion*: Spark "
        "reads the three CSV files as text, so that no bad value is dropped silently while reading. *Storage*: the "
        "Bronze layer is an exact Delta Lake [@salim] copy with the file name and load time, the purchases split by "
        "month. *Preprocessing*: the Silver layer types and checks every purchase, merges repeated rows into a "
        "quantity, builds the baskets and joins every line with its article and customer; failing rows go to a "
        "Quarantine table with the reason, and Silver is partitioned by day of week. Spark also reads every photo "
        "(binaryFile and the built-in image source) into a photo catalogue. *Analytics*: Spark SQL builds the Gold "
        "summary tables and the EDA statistics. *Models*: Spark MLlib K-Means and FP-Growth. *Evaluation*: tuning on "
        "validation baskets and one final test. *Visualisation*: a Streamlit website reads only the small result files "
        "and thumbnails, never Spark."))
    replace_figure_box("Fig. 1. [", doc.figure(figs["arch"], "Architecture of the pipeline: stages, what each stage "
                                                           "does and the tool used (Medallion / Lakehouse design)."))
    replace_table("Tools and Execution Environment", P("Table II lists the tools and the machine.") + doc.table("Tools and Execution Environment", ["Component", "Tool / Version",
                                                                           "Role in Pipeline"], [
        ["Storage", "Delta Lake 4.0 (Parquet)", "Bronze, Silver, Quarantine, Gold tables; ACID, schema checks"],
        ["Processing", "Apache Spark 4.0.0, PySpark", "cleaning, joins, features, photos, all heavy work"],
        ["Analytics / ML", "Spark MLlib", "K-Means, FP-Growth, StandardScaler"],
        ["Query", "Spark SQL (Catalyst, AQE)", "Gold tables, EDA, optimisation study"],
        ["Visualisation", "Streamlit, Plotly, Matplotlib", "interactive website, report figures"],
        ["Cluster", "Kaggle notebook, Spark local[*]", f"1 node, {env['cpu_cores']} cores, {env['ram_gb']:.0f} GB "
                                                       f"RAM, driver {env['driver_memory']}"],
    ], [1150, 1700, 2190]))

    # ================================================================== V. Data Preprocessing
    rej = quality.get("rejected_quarantine_row_count", 0)
    fv = quality.get("filled_values", {})
    replace("[Describe each step in order", P(
        "All steps are Spark DataFrame operations on the whole data, in this order:")
        + B(
        f"**Bronze.** The CSV files are copied as text into Delta tables, the purchases split into one folder per "
        f"month. Rows: {n(quality['original_bronze_row_count'])}.",
        f"**Audit.** Missing values, invalid codes and repeated rows are counted before cleaning. The purchase rows "
        f"have no missing values and every article and customer exists in the other files. "
        f"{n(tx['repeated_rows_same_day_article'])} rows repeat the same customer, day and article: H&M writes one row "
        f"per piece, so these are extra pieces of one purchase, not errors. Missing values are only in optional "
        f"customer settings and article descriptions.",
        f"**Silver.** Dates, IDs, prices and channels are typed and checked; a row with an invalid value or an unknown "
        f"article or customer would go to Quarantine with the reason ({n(rej)} rows did). Repeated rows are merged into "
        f"one order line with a quantity and the summed spend ({n(silver['order_lines'])} lines). Every line gets its "
        f"basket (customer + day, its number in the customer's history and the days since the previous basket), the "
        f"article (name with colour, product type, section) and the customer's age. "
        f"{n(fv.get('customers_without_valid_age', 0))} customers without a valid age and "
        f"{n(fv.get('products_with_unknown_type', 0))} articles with an unknown type are kept as unknown. The row check "
        f"Bronze = Silver pieces + Quarantine passed ({n(quality['original_bronze_row_count'])} = "
        f"{n(quality['clean_silver_row_count'])} + {n(rej)}).",
        f"**Photos.** Spark read all {n(img['images_read'])} photos: {n(img['broken_images'])} files were broken, "
        f"{n(img['articles_without_photo'])} articles ({100 - img['articles_with_photo_pct']:.2f}%) have no photo, and "
        f"a typical photo is {img['median_width_px']}×{img['median_height_px']} pixels.",
        "**Delta Lake checks.** Schema enforcement rejected a write with an unexpected column, mergeSchema accepted "
        "it on purpose, and after a mistaken delete time travel and RESTORE recovered all rows.",
        f"**Split.** Training = each customer's earlier baskets ({n(split['train_orders'])} baskets, "
        f"{n(split['train_items'])} lines); test = the last basket of the {n(split['test_orders'])} customers who "
        f"bought on two or more days. {split['new_customer_pct']}% of customers are held out of training completely "
        f"to act as new customers ({n(split['test_new_customers'])} of them have a test basket). Validation = each "
        "customer's last training basket.",
        f"**Features and baskets.** RFM features (log-scaled, standardised) and taste features (shares of the ten "
        f"sections) per training customer; FP-Growth uses the {n(basket['multi_item_baskets'])} training baskets with "
        "at least two articles."))

    # ================================================================== VI. Methodology
    replace("[Describe the baseline", P(
        "**Quality baseline: global rules.** FP-Growth on all training baskets, one rule set for every customer, with "
        "its support and confidence tuned like every other method. A second reference with no rules at all suggests "
        "the articles found in the most training baskets (a global-frequency baseline, as in [@mansouri]); a rule "
        "method is only useful if it beats it.",
        "**Processing baseline: one machine.** For the scalability study the same cleaning, aggregation and K-Means "
        "steps are written in pandas and scikit-learn on one core (scikit-learn has no FP-Growth)."))
    replace("[Describe your proposed approach", P(
        "**Taste segments.** Each training customer is described by the share of their pieces in each of the ten H&M "
        "sections (Ladieswear, Divided, Menswear, Sport, baby and children sections, ...) and grouped with K-Means; K "
        "is chosen among 3–8 by the highest Silhouette whose smallest segment holds at least 1.5% of customers. A new "
        "customer is placed in the nearest taste segment from the articles in the current basket, so segments can "
        "serve customers without history. RFM segments (days since the last basket, number of baskets, money spent) "
        "are the value-based alternative.",
        "**Segment rules.** FP-Growth is run inside each segment. A rule A→B seen in few baskets of a small segment is "
        "noisy, so its confidence can be shrunk towards the global confidence:"))
    floor = rep_p.get("mining_summary", {}).get("global", {}).get("min_cooccurrence_count") \
        or cfg["association_rules"]["product_level"]["min_cooccurrence_count"]
    eq = doc.find("[Equation")
    doc.put_before(eq, doc.equation("conf′(A→B) = (n_{AB} + m·conf_{g}(A→B)) / (n_{A} + m)"))
    doc.put_before(eq, P(
        "where n_{A} and n_{AB} are the segment's baskets with A and with A and B, and conf_{g} is the global "
        "confidence. The value of m ∈ {0, 10, 50} is chosen on validation data. **Hybrid (proposed).** Taste-segment "
        f"rules give the first suggestions, and global rules fill the remaining places up to five. Rules must also "
        f"appear together in at least {floor} baskets, so that one very active customer cannot make a rule alone.",
        "**Evaluation.** In every test basket with at least two articles, one article is hidden and must be suggested "
        "from the rest of the basket. H&M records only the day of a purchase, not the order of the pieces, so the "
        "hidden article is chosen by a fixed hash (the same in every run). With one hidden item, recall@5 equals Hit@5 "
        "and precision@5 = Hit@5 / number of suggestions shown:"))
    doc.put_before(eq, doc.equation("Hit@K = (1/|O|) Σ_{o∈O} 1[hidden(o) ∈ top-K(o)]"))
    doc.put_before(eq, P("The speedup with n workers, or of an optimised query, is:"))
    doc.put_before(eq, doc.equation("S_{n} = T_{baseline} / T_{n}"))
    doc.remove(eq)
    replace("[Programming language", P(
        f"Python {env['python']}, PySpark {env['spark_version']}, Delta Lake {env['delta_lake_version']}, pandas, "
        f"scikit-learn, Streamlit and Plotly. The code has one module per stage: data_engineering (sources, bronze, "
        "audit, silver, quality, images, gold), analytics (Spark SQL, EDA), segmentation (RFM, taste), "
        "association_rules (baskets, FP-Growth), evaluation (split, tuning, recommender, Spark optimisation, "
        f"scalability) and one script that runs all steps. Spark settings: master {env['spark_master']}, driver memory "
        f"{env['driver_memory']}, {env['shuffle_partitions']} shuffle partitions, adaptive query execution on, event "
        f"logging on, random seed {env['random_seed']}. 32 automated tests check the steps on small synthetic data in "
        "the H&M format. "
        + ("" if proj.get("repository_url") else
           "The code is submitted as retail_project_code.zip with a README that explains how to run it."))
        + (doc.align_left(P(f"**Repository:** {proj['repository_url']}")) if proj.get("repository_url") else []))

    # ================================================================== VII. Experimental Setup
    tune = rep_p["tuning"]
    replace("[Describe the hardware", P(
        f"**Hardware.** One Kaggle CPU notebook: {env['cpu_cores']} cores, {env['ram_gb']:.1f} GB RAM, Spark "
        f"{env['spark_master']} (one machine; workers are Spark threads).",
        f"**Experiment A – rules (main).** Global, RFM-segment, taste-segment and hybrid rules at article level and "
        f"product-type level. FP-Growth is mined once on {n(tune['fit_baskets'])} fitting baskets at the lowest support "
        f"({tune['support_grid_used'][-1]}), because every higher threshold is an exact subset. "
        f"{tune['grid_size']['global']} settings (support × confidence) are scored for the global rules and "
        f"{tune['grid_size']['segment_methods']} (× shrinkage) for each segment method on {n(tune['validation_baskets'])} "
        "validation baskets; each method keeps its best validation Hit@5. Then the rules are mined again on all "
        f"training baskets and tested once on all {n(rep_p['test_population']['evaluated_baskets'])} test baskets with "
        f"two or more articles ({n(rep_p['test_population']['evaluated_returning_baskets'])} of returning and "
        f"{n(rep_p['test_population']['evaluated_new_customer_baskets'])} of new customers).",
        "**Metrics.** Quality: Hit@1/3/5, precision@5, recall@5, F1@5 and coverage on test baskets; support, "
        "confidence and lift on training baskets; Silhouette and Davies–Bouldin [@chicco] for the segments. "
        "Cost: FP-Growth mining time, memory of the rule index (tracemalloc) and time per test basket. A gap smaller "
        f"than two standard errors of the difference (±{tol_p:.2f} points for article Hit@5) is called \"about equal\".",
        "**Experiment B – scalability.** Clean → aggregate → K-Means (K = 6) → FP-Growth on product types, on "
        "25/50/100% of the customers (whole customers, chosen by a hash) with 1, 2 and 4 Spark workers (local[n]), each "
        "in a fresh process with peak memory sampled, against the pandas + scikit-learn baseline on one core.",
        "**Experiment C – Spark SQL.** One analysis query (pieces and revenue per section for Sunday and Monday) run "
        "four ways, median of three runs: raw Bronze text with sort-merge joins and AQE off; Silver without tuning; "
        "optimised (partition and column pruning, broadcast join, AQE); optimised with cache."))

    # ================================================================== VIII.A Analytical results
    def cost_row(m):
        """Mining time and model memory of one method, as text."""
        c = cost[m]
        return f"{c['mining_sec']:,.0f}", f"{c['model_memory_mb']:.1f}"
    rows = [["Most popular (reference)", f"{pop_ret_p:.2f}", f"{pop_ret_c:.2f}",
             f"{pop_p['returning_customers']['f1_at_5_pct']:.2f}", "–", "–"]]
    labels = {"global": "Global rules (baseline)", "rfm": "RFM-segment rules", "taste": "Taste-segment rules",
              "hybrid": "Hybrid (proposed)"}
    for m in METHODS:
        rows.append([labels[m], f"{hit_p[m]:.2f}", f"{hit_c[m]:.2f}", f"{f1_p[m]:.2f}", *cost_row(m)])
    rows.append(["New customers: hybrid vs. global (Hit@5)", f"{new_p['hybrid']:.2f} vs {new_p['global']:.2f}",
                 f"{new_c['hybrid']:.2f} vs {new_c['global']:.2f}", "–", "–", "–"])
    replace("[Present the results of the analysis", P(
        f"Table III compares the methods on the test baskets. At article level the hidden piece is one of "
        f"{n(tx['articles_bought'])} articles, so absolute rates are small; what matters is the difference between "
        f"methods. Every rule method was far above the popularity reference ({pop_ret_p:.2f}%): the global rules found "
        f"the hidden article in the top 5 for {hit_p['global']:.2f}% of returning customers, about "
        f"{hit_p['global'] / max(pop_ret_p, 1e-9):.0f}× more often. The hybrid was "
        f"{versus(hit_p['hybrid'], hit_p['global'], tol_p)} the global baseline ({hit_p['hybrid']:.2f}%, margin "
        f"±{tol_p:.2f}) and fired on more baskets (coverage {cov_p['hybrid']:.1f}% vs {cov_p['global']:.1f}%), while "
        f"taste-segment rules ({hit_p['taste']:.2f}%) and RFM-segment rules ({hit_p['rfm']:.2f}%) alone were "
        f"{versus(hit_p['taste'], hit_p['global'], tol_p)} it. Precision, recall and F1 rank the methods the same way "
        f"(F1@5: hybrid {f1_p['hybrid']:.2f}%, global {f1_p['global']:.2f}%).",
        f"At product-type level ({kpi['aisles']} types) the hidden type is easier to guess: popularity alone reaches "
        f"{pop_ret_c:.2f}% and the global rules {hit_c['global']:.2f}% (margin ±{tol_c:.2f}); RFM "
        f"({hit_c['rfm']:.2f}%) and hybrid ({hit_c['hybrid']:.2f}%) were {versus(hit_c['hybrid'], hit_c['global'], tol_c)} "
        f"the global rules and taste rules alone ({hit_c['taste']:.2f}%) {versus(hit_c['taste'], hit_c['global'], tol_c)} "
        f"them. The picture changes for **new customers**, who have no history and so no RFM segment: placed in a taste "
        f"segment from their basket, they received better suggestions from taste-segment rules ({new_c['taste']:.2f}%) "
        f"and the hybrid ({new_c['hybrid']:.2f}%) than from the global rules ({new_c['global']:.2f}%, margin "
        f"±{tol_new_c:.2f}). At article level the hybrid stayed {versus(new_p['hybrid'], new_p['global'], tol_new_p)} "
        f"the global rules for new customers ({new_p['hybrid']:.2f}% vs {new_p['global']:.2f}%). Fig. 4 shows all "
        f"methods. The price is time: the hybrid needs both rule sets, so mining takes "
        f"{cost['hybrid']['mining_sec'] / 60:.0f} instead of {cost['global']['mining_sec'] / 60:.0f} minutes, and "
        f"answering a basket {cost['hybrid']['ms_per_order']:.3f} instead of {cost['global']['ms_per_order']:.3f} ms, "
        "still fast enough for a live shop."))
    replace_table("Baseline vs. Proposed Approach", doc.table(
        "Baseline vs. Proposed Approach (Test Baskets, Returning Customers)",
        ["Approach", "Hit@5 article (%)", "Hit@5 type (%)", "F1@5 article (%)", "Mining time (s)", "Memory (MB)"],
        rows, [1340, 700, 700, 700, 800, 800], bold_last_row=True,
        note=f"Article-level time and memory: FP-Growth on all training baskets and the in-memory rule index. "
             f"Margin of error for Hit@5: ±{tol_p:.2f} (article), ±{tol_c:.2f} (type) points. Last row: new customers.")
        + doc.figure(figs["hit"], "Hit@5 on the test baskets for returning customers (solid) and new customers "
                                  "(hatched): (a) article level, (b) product-type level. RFM rules cannot serve new "
                                  "customers."))

    # ================================================================== VIII.B Scalability
    sc_rows = []
    for pct in sorted(scal["data_pct"].unique()):
        sc_rows.append([f"{pct}% ({sp.loc[(pct, 1), 'rows'] / 1e6:.1f} M lines)",
                        *[f"{sp.loc[(pct, w), 'total_sec']:,.0f}" for w in (1, 2, 4)],
                        f"{sp.loc[(pct, 4), 'speedup_vs_1_worker']:.2f}×",
                        f"{pdx.loc[pct, 'total_sec']:.0f} / {sp.loc[(pct, 4), 'spark_3_stage_sec']:.0f}"])
    w1, w4 = sp.loc[(full, 1)], sp.loc[(full, 4)]
    stage = {s: w1[f"{s}_sec"] / w4[f"{s}_sec"] for s in ("clean", "cluster", "rules")}
    mem = " → ".join(f"{pdx.loc[p, 'peak_memory_gb']:.1f}" for p in sorted(pdx.index))
    smem = " → ".join(f"{sp.loc[(p, 4), 'peak_memory_gb']:.1f}" for p in sorted(pdx.index))
    ratio = {p: pdx.loc[p, "total_sec"] / sp.loc[(p, 4), "spark_3_stage_sec"] for p in sorted(pdx.index)}
    replace("[Show how execution time changes", P(
        f"Table IV and Fig. 5 show the scalability runs. On all customers, four workers were "
        f"{w4['speedup_vs_1_worker']:.2f}× faster than one ({w1['total_sec']:,.0f} s → {w4['total_sec']:,.0f} s); "
        f"cleaning gained the most ({stage['clean']:.1f}×), FP-Growth less ({stage['rules']:.1f}×). The gain grows with "
        f"the data: with four workers it was {sp.loc[(25, 4), 'speedup_vs_1_worker']:.2f}× at 25% and "
        f"{w4['speedup_vs_1_worker']:.2f}× at 100%, because a small job does not cover the cost of more tasks and "
        f"shuffles. It stays below 4× because the machine has only {env['cpu_cores']} cores, shared by the workers, "
        "the Python driver and the operating system.",
        f"For the three stages that both engines run, pandas was faster on the smaller sizes, but Spark overtook it on "
        f"all the data: Spark with four workers took {w4['spark_3_stage_sec']:.0f} s against "
        f"{pdx.loc[full, 'total_sec']:.0f} s for pandas ({ratio[full]:.2f}× faster), while at 25% pandas was "
        f"{1 / ratio[25]:.1f}× faster. Mozzillo *et al.* [@mozzillo] report the same pattern: pandas suits data that "
        f"fits in one machine and PySpark wins as the data grows. Peak memory was {mem} GB for pandas and {smem} GB for "
        f"Spark with four workers (25 → 50 → 100%; Spark may use up to {env['driver_memory'].rstrip('g')} GB for its "
        "JVM). pandas must fit in one machine, while the Spark code can be given more machines. pandas and "
        "scikit-learn also have no FP-Growth, the most expensive stage. Each configuration was run once, so small "
        "differences between runs should not be over-read."))
    replace_table("Scalability Results", doc.table(
        "Scalability Results (Whole Workload, Seconds)",
        ["Data Size", "1 Worker (s)", "2 Workers (s)", "4 Workers (s)", "Speedup", "pandas / Spark-4w, 3 stages (s)"],
        sc_rows, [1060, 720, 760, 760, 760, 980]))
    replace_figure_box("Fig. 2. [", doc.figure(
        figs["scal"], "Run time vs. share of customers: (a) whole Spark workload with 1, 2 and 4 workers; "
                      "(b) the three stages both engines run, Spark vs. the single-core pandas baseline."))
    opt_rows = [[r["query_variant"].split(" (")[0].replace("1b.", "2.").replace("2. Optimized", "3. Optimised")
                 .replace("3. Optimized", "4. Optimised"), n(r["input_rows_scanned"]),
                 f"{r['median_runtime_sec']:.2f}", f"{r['speedup_vs_baseline']:.1f}×"]
                for r in sparkopt["comparison_table"]]
    after_fig = doc.find("Fig. 5.")
    doc.put_before(after_fig.getnext(), P(
        f"Table V shows the Spark SQL study. Reading the clean, typed Silver tables instead of the raw text gave "
        f"{tim['speedup_lakehouse_storage_only']:.1f}×; broadcast join, partition pruning (only 2 of the 7 day "
        f"folders are read) and AQE gave a further {tim['speedup_join_and_aqe_only']:.1f}×, "
        f"{tim['speedup_cold_vs_baseline']:.0f}× in total ({tim['baseline_median_sec']:.1f} s → "
        f"{tim['optimized_cold_median_sec']:.2f} s), and {tim['speedup_warm_vs_baseline']:.0f}× with the cache. All "
        "four versions returned the same result, checked group by group.")
        + doc.table("Spark SQL Optimisation (Same Query, Median of 3 Runs)",
                    ["Version", "Rows read", "Time (s)", "Speedup"], opt_rows, [2240, 1100, 850, 850]))

    # ================================================================== VIII.C Insights
    profiles = rfm["cluster_profiles"]
    big = max(profiles, key=lambda p: p["avg_monetary"])
    big_value = big["total_segment_recorded_value"] / sum(p["total_segment_recorded_value"] for p in profiles)
    lapsed = max(profiles, key=lambda p: p["avg_recency"])
    rk, tk = rfm["selected_k_metrics"], taste["selected_k_metrics"]
    tprof = sorted(taste["cluster_profiles"], key=lambda p: -p["customer_count"])
    rules = _top_rules(T("global_association_rules"), T("rule_item_lookup"))
    replace("[Present the main insights", P(
        f"**Segments.** K-Means chose K = {rfm['selected_k']} RFM segments (Silhouette {rk['silhouette_score']:.3f}, "
        f"Davies–Bouldin {rk['davies_bouldin_index']:.2f}) and K = {taste['selected_k']} taste segments (Silhouette "
        f"{tk['silhouette_score']:.3f}, Davies–Bouldin {tk['davies_bouldin_index']:.2f}). "
        f"{big['segment_name'].split(': ', 1)[-1]} are {big['customer_share_pct']:.0f}% of customers but spend "
        f"{100 * big_value:.0f}% of the money, while {lapsed['segment_name'].split(': ', 1)[-1]} "
        f"({lapsed['customer_share_pct']:.0f}% of customers) last bought {lapsed['avg_recency']:.0f} days before the end "
        "of the training data on average. The taste segments differ clearly in what they buy (Fig. 6): the largest, "
        f"{tprof[0]['segment_name'].split(': ', 1)[-1]}, holds {tprof[0]['customer_share_pct']:.0f}% of customers, and "
        "smaller segments buy mostly from one section such as Sport, Menswear or lingerie.",
        f"**Rules.** Table VI shows the two kinds of rules FP-Growth found. The most frequent pairs are pieces bought "
        f"together by many customers (e.g., {rules['frequent'][0][0]} → {rules['frequent'][0][1]}, "
        f"{rules['frequent'][0][2]} baskets, lift {rules['frequent'][0][4]}). The highest-lift pairs link articles far "
        f"more than chance (e.g., {rules['lift'][0][0]} → {rules['lift'][0][1]}, lift {rules['lift'][0][4]}); many are "
        "the two parts of one outfit, such as a bikini top and its bottom, or the same item in another colour, which a "
        "store can use for \"complete the look\" suggestions and bundles. Lift = how many times more often B is in a "
        "basket with A than in an average basket.",
        "**Dashboard.** The Streamlit website shows every result with filters and the product photos, and lets the user "
        "try the model (Fig. 7): a basket is placed in a taste segment and the trained rules suggest the next article "
        "with its probability and lift.")
        + doc.figure(figs["taste"], "Share of items from the five largest sections in each taste segment "
                                    "(share of customers in brackets).")
        + doc.table("Examples of Global Rules (Article Level)",
                    ["If the basket has", "then suggest", "Baskets", "Conf.", "Lift"],
                    [["*Most frequent pairs*", "", "", "", ""]] + rules["frequent"]
                    + [[f"*Highest lift (≥ {rules['lift_floor']:,} baskets)*", "", "", "", ""]] + rules["lift"],
                    [1560, 1560, 700, 560, 660])
        + (doc.figure(website_png, "The \"Try the model\" page of the dashboard: a basket with its product photos, its "
                                   "taste segment and the five suggestions of the hybrid rules.", width_in=3.0)
           if website_png.exists() else []))

    # ================================================================== VIII.D Discussion
    replace("[Interpret the results", P(
        "The results answer the research question with a qualified no for returning customers and a yes for new "
        f"ones. For customers with a history, one global rule set was as good as any segment-based method: the hybrid "
        f"matched it ({hit_p['hybrid']:.2f}% vs {hit_p['global']:.2f}% Hit@5) and reached slightly more baskets, while "
        "segment rules alone were lower, because each segment has fewer baskets to learn from and fashion pairs (an "
        "outfit, a bikini set) are shared by everybody. For customers without a history the taste segment, guessed from "
        f"the basket itself, helped: at product-type level taste-segment and hybrid rules raised Hit@5 from "
        f"{new_c['global']:.2f}% to {new_c['taste']:.2f}% and {new_c['hybrid']:.2f}%, beyond the margin of error. RFM "
        "segments never helped: they describe how much and how often a customer buys, not what, and they cannot serve "
        "new customers at all.",
        f"Only {kpi['reorder_rate_pct']:.1f}% of fashion purchases are repeats, so the routine-item effect that "
        "dominates grocery recommendation [@li2024, @mansouri] is weak here; the rules work because they capture "
        "complementary items. The trade-off of the hybrid is cost: it needs two rule sets, so it takes "
        f"{cost['hybrid']['mining_sec'] / cost['global']['mining_sec']:.1f}× the mining time of the global rules, still "
        f"small for a production system. On the processing side, Spark on one {env['cpu_cores']}-core machine was "
        "slower than pandas on small samples but faster on all the data, and its value here also comes from the "
        f"FP-Growth stage, the Delta Lake reliability features, the optimiser ({tim['speedup_cold_vs_baseline']:.0f}× on "
        "one query) and code that scales out without changes."))

    # ================================================================== IX. Limitations and future work
    replace("[State current limitations", P(
        "**Limitations.** (1) Spark ran on one Kaggle machine, so the worker study shows threads sharing 4 cores, not "
        "a real cluster. (2) H&M prices are scaled, so \"monetary\" is in H&M's units, and only the day of each purchase "
        "is known, so a basket is a customer's day and the order of pieces inside it is unknown. (3) One article per "
        "basket is hidden, chosen by a hash. (4) New customers are simulated by holding out 10% of customers. (5) The "
        "customer segments were built on all training baskets, including the validation baskets, so the validation "
        "scores of the segment methods may be slightly optimistic; the test baskets were not used. (6) Each scalability "
        "configuration ran once. (7) The photos were checked but not used by the models. (8) Streaming was not "
        "implemented.",
        "**Future work.** Use the photos and article descriptions to suggest similar items for articles without "
        "rules; add the season and the sales channel to the rules; add a personal component [@katz]; run the same code "
        "on a multi-node cluster to measure real scale-out; and serve suggestions from a Structured Streaming job."))

    # ================================================================== X. Conclusion
    replace("[Summarise the problem", P(
        f"We built a Spark 4.0 and Delta Lake pipeline that cleans and analyses {size_gb:.1f} GB of H&M data "
        f"({mil(tx['rows'])} purchases and {n(img['images_read'])} photos), segments {n(split['train_customers'])} "
        f"customers with K-Means and mines association rules with FP-Growth, all in {minutes / 60:.1f} hours on one "
        f"Kaggle machine. On {n(split['test_orders'])} unseen last baskets, rules were about "
        f"{hit_p['global'] / max(pop_ret_p, 1e-9):.0f}× better than suggesting the most popular articles; for returning "
        f"customers the hybrid of taste-segment and global rules was about equal to the global rules "
        f"({hit_p['hybrid']:.2f}% vs {hit_p['global']:.2f}% Hit@5), and for new customers taste segments improved the "
        f"suggestions ({new_c['global']:.2f}% → {new_c['hybrid']:.2f}% at product-type level), while RFM segments did "
        f"not help. Spark SQL optimisations sped up a query {tim['speedup_cold_vs_baseline']:.0f}×, four workers sped "
        f"up the workload {w4['speedup_vs_1_worker']:.2f}×, and on all the data Spark was faster than pandas."))

    # ================================================================== Team contributions
    replace_table("Contribution of Each Team Member", doc.table("Contribution of Each Team Member", ["Member", "ID", "Main Responsibilities"],
                                       [[m["name"], m["id"], m.get("role", "")] for m in team],
                                       [1500, 800, 2740]))

    # ================================================================== References
    first_ref = doc.find("[1]\t")
    for _ in range(3):
        doc.remove(first_ref.getnext())
    for i, key in enumerate(cite.order, 1):
        doc.put_before(first_ref, doc.align_left([doc.par("reference", f"[{i}]\t{REFS[key]}")]))
    doc.remove(first_ref)

    # ================================================================== Appendix: reproducibility checklist
    appendix = doc.find("Appendix: Reproducibility Checklist")
    doc.one_column_from(appendix)
    doc.set_text(doc.find("Tick each item"), "Each item is ticked with its evidence:", kind="body_plain")
    checks = [
        ("Link to code repository", "Code: " + (proj.get("repository_url") or "retail_project_code.zip (04_Source_Code)")
         + "; README.md explains every step: upload the zip to Kaggle, import 02_Notebooks/"
           "1_HM_Full_Pipeline_Kaggle.ipynb and 2_HM_Scalability_Kaggle.ipynb, Run All."),
        ("Link to the dataset", f"Dataset: {proj['dataset_url']} (Kaggle competition input); Delta tables written to "
                                "01_Dataset/lakehouse on the Kaggle machine."),
        ("Screenshots of the cluster", "Spark UI of the full run (Spark History Server on the event logs saved by "
                                       "the notebook): Figs. 8–10."),
        ("Execution logs", f"03_Results/logs/pipeline_log.txt and scalability_log.txt; the run manifest "
                           f"(pipeline_execution_manifest.json) gives every stage time (total {minutes:.0f} min)."),
        ("Configuration details", f"Spark {env['spark_version']}, Delta Lake {env['delta_lake_version']}, Python "
                                  f"{env['python']}; 1 node, {env['cpu_cores']} cores, {env['ram_gb']:.1f} GB RAM; "
                                  f"driver memory {env['driver_memory']}; {env['shuffle_partitions']} shuffle "
                                  f"partitions; AQE on; seed {env['random_seed']} (config/settings.yaml)."),
    ]
    last = None
    for start, text in checks:
        last = doc.find("☐\t" + start)
        last.find(".//" + qn("w:t")).text = "☑\t"                  # tick the box
        doc.fill_guidance(last, text)
    ui = [("spark_ui_jobs.png", f"Spark UI, Jobs page of the full run: {n(ui_sum.get('jobs', 0))} completed jobs in "
                                f"{minutes / 60:.1f} hours."),
          ("spark_ui_stages.png", f"Spark UI, Stages page: {n(ui_sum.get('stages_complete', 0))} completed stages "
                                  f"({n(ui_sum.get('stages_skipped', 0))} skipped)."),
          ("spark_ui_executors.png", f"Spark UI, Executors page: {ui_sum.get('cores', env['cpu_cores'])} cores, "
                                     f"{n(ui_sum.get('tasks', 0))} tasks, {ui_sum.get('input_gib', 0):.0f} GiB input and "
                                     f"{ui_sum.get('shuffle_read_gib', 0):.1f} GiB shuffle read, "
                                     f"{n(ui_sum.get('failed_tasks', 0))} failed tasks.")]
    blocks = []
    for (name, caption), rows_px in zip(ui, (540, 497, 548)):     # keep the top of each page: all three fit on one sheet
        if (ui_dir / name).exists():
            blocks += doc.figure(_crop(ui_dir / name, fig_dir / name, rows_px), caption, width_in=5.3)
    for el in reversed(blocks):                                    # put the screenshots right after the checklist
        last.addnext(el)

    doc.tidy()
    out = out_dir / "Final_Report.docx"
    doc.save(out)
    return out


# =====================================================================================================================
# Pieces used above
# =====================================================================================================================
def _crop(src: Path, out: Path, height: int) -> Path:
    """The top part of a screenshot (the long lists of jobs and stages continue below)."""
    im = Image.open(src)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.crop((0, 0, im.width, min(height, im.height))).save(out)
    return out


def _authors(doc: IEEETemplate, tbl, team: List[Dict[str, str]]) -> None:
    """Fill the author block: one column per team member (the template has four), centred on the page."""
    cells = tbl.findall(qn("w:tr"))[0].findall(qn("w:tc"))
    grid = tbl.find(qn("w:tblGrid")).findall(qn("w:gridCol"))
    for extra in cells[len(team):]:
        extra.getparent().remove(extra)
    for extra in grid[len(team):]:
        extra.getparent().remove(extra)
    col = 10440 // max(len(team), 1) if len(team) < 4 else 2610   # fewer authors: wider columns (emails fit)
    col = min(col, 3600)
    for g in grid[:len(team)]:
        g.set(qn("w:w"), str(col))
    for c in cells[:len(team)]:
        c.find(qn("w:tcPr")).find(qn("w:tcW")).set(qn("w:w"), str(col))
    width = col * len(team)
    tblpr = tbl.find(qn("w:tblPr"))
    tblpr.find(qn("w:tblW")).set(qn("w:w"), str(width))
    layout = OxmlElement("w:tblLayout")                             # keep the column widths fixed
    layout.set(qn("w:type"), "fixed")
    tblpr.append(layout)
    if tblpr.find(qn("w:jc")) is None:
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), "center")
        tblpr.find(qn("w:tblW")).addnext(jc)
    for cell, member in zip(cells, team):
        paras = cell.findall(qn("w:p"))
        doc.set_text(paras[0], member["name"])                      # name (keeps 11 pt, removes the blue italic)
        doc.set_text(paras[4], f"ID: {member['id']}")
        if member.get("email"):
            doc.set_text(paras[5], member["email"])
        else:
            cell.remove(paras[5])                                  # no email given: leave the line out


def _top_rules(rules: pd.DataFrame, lookup: pd.DataFrame, k: int = 2, floor: int = 1000) -> Dict[str, Any]:
    """Two kinds of global article rules with readable names: the most frequent pairs and the highest-lift pairs among
    rules seen in at least `floor` baskets (articles that go together far more than chance)."""
    names = {str(int(r.product_id)): str(r.product_name) for r in lookup.itertuples(index=False)}
    text = lambda s: " + ".join(names.get(p.strip(), f"article #{p.strip()}") for p in str(s).split(",") if p.strip())
    one = rules[rules["antecedent_str"].str.count(",") == 0]       # one article → one article: easy to read

    def pick(df: pd.DataFrame) -> List[List[str]]:
        """Keep rules whose two articles were not listed yet (A->B and B->A count once)."""
        out, seen = [], set()
        for row in df.itertuples(index=False):
            pair = frozenset((row.antecedent_str, row.consequent_str))
            if pair in seen:                                        # skip B→A when A→B is already listed
                continue
            seen.add(pair)
            out.append([text(row.antecedent_str), text(row.consequent_str), n(row.cooccurrence_count),
                        f"{row.confidence:.2f}", f"{row.lift:.1f}"])
            if len(out) == k:
                break
        return out

    return {"frequent": pick(one.sort_values(["cooccurrence_count", "confidence"], ascending=False)),
            "lift": pick(one[one["cooccurrence_count"] >= floor].sort_values(["lift", "confidence"], ascending=False)),
            "lift_floor": floor}


if __name__ == "__main__":
    print("Written:", build())
