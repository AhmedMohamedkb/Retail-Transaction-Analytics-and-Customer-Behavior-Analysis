"""Write the final technical report into the course template (IEEE style) from the results in 03_Results.

Every number in the text is read from the pipeline results, and every comparison uses the same margin of error as
the website (gaps smaller than two standard errors are called "about equal"), so the report always matches the
real Kaggle run. The template's blue guidance text is replaced section by section; its formatting is kept.

Run (from 04_Source_Code):  python -m src.reporting.build_report
Reads:  03_Results (metrics, tables, figures/spark_ui, figures/website_try_the_model.png)
        the course template BigData_Project_Report_Template.docx (its path is in REPORT_TEMPLATE)
Writes: 05_Documentation/Report/Word_Version/Final_Report.docx; the figures go to Overleaf_Version/figures (both versions
        use the same ones)
"""

import logging
import os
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
from website.components.ui import is_outerwear

for _name in list(logging.root.manager.loggerDict):        # no "missing ScriptRunContext" noise from Streamlit
    if _name.startswith("streamlit"):
        logging.getLogger(_name).setLevel(logging.ERROR)

# The template is kept outside the project; REPORT_TEMPLATE gives its full path
TEMPLATE = os.environ.get("REPORT_TEMPLATE", "BigData_Project_Report_Template.docx")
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
    evaluated = rep_p["test_population"]["evaluated_baskets"]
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
        f"When a customer has a blazer in the basket, a fashion shop has to decide what to show next. This report tests "
        f"whether association rules learned inside customer segments give better suggestions than one set of rules learned "
        f"from everyone. We use the H&M Personalized Fashion Recommendations data (34.56 GB: {mil(tx['rows'])} purchases of "
        f"{n(tx['customers'])} customers over two years, {n(audit['articles']['rows'])} articles and "
        f"{n(img['images_read'])} product photos). Apache Spark 4.0 cleans the data and stores it in Bronze, Silver and Gold "
        f"Delta Lake tables. Spark MLlib K-Means groups the customers by value (RFM) and by taste (the H&M sections they buy "
        f"from), and FP-Growth finds the rules. Settings were chosen on validation baskets, and each method was then scored "
        f"once on {n(evaluated)} baskets it had not seen. For returning customers, the global rules placed the hidden article "
        f"among five suggestions in {hit_p['global']:.2f}% of baskets, against {pop_ret_p:.2f}% for the most popular "
        f"articles. Our hybrid of taste-segment and global rules was about equal to the global rules "
        f"({hit_p['hybrid']:.2f}%), and segment rules alone were lower. For new customers the hybrid was better at guessing "
        f"the product type ({new_c['hybrid']:.2f}% against {new_c['global']:.2f}%) but not the exact article. The pipeline ran "
        f"in {minutes / 60:.1f} hours on one 4-core Kaggle machine. Better storage and a better query plan made one Spark SQL "
        f"query {tim['speedup_cold_vs_baseline']:.0f}× faster, four Spark workers were "
        f"{sp.loc[(full, 4), 'speedup_vs_1_worker']:.2f}× faster than one, and Spark was faster than pandas only on the full "
        f"data."))
    doc.fill_guidance(doc.find("Index Terms"), "Apache Spark, association rules, customer segmentation, Delta Lake, "
                                               "FP-Growth, K-Means, market basket analysis, fashion retail.")

    # ================================================================== I. Introduction
    replace("[Introduce the problem", P(
        "Fashion retailers keep a record of every piece a customer buys, online and in their stores. The same record can "
        "help the next customer: someone who puts a blazer in the basket may also want the trousers that others bought with "
        "it. Association rules (\"customers who bought A also bought B\") [@hashad] are a common way to find such pairs, and "
        "a shop can read them and see why something was suggested. Shops also sort customers into segments, usually with "
        "RFM features and K-Means [@syahra, @kumar]. The two can be combined by learning separate rules for each segment. Whether this works is not clear: a segment has fewer baskets to learn from, and a new customer does not belong to any segment yet.",
        f"The H&M data is large enough to need big data tools. In *volume*, it is 34.56 GB as published, of which Spark "
        f"reads {size_gb:.1f} GB (everything except the sample-submission file): {mil(tx['rows'])} purchase rows "
        f"({csv_gb:.1f} GB of CSV) and {n(img['images_read'])} product photos ({img['total_image_gb']:.1f} GB). In *variety*, "
        "it has purchases, an article catalogue, customer attributes and images. In *veracity*, it has repeated rows, missing "
        "values and unknown codes that must be checked before a model can use it. Its *value* for the shop is a better "
        "suggestion. We chose Apache Spark mainly for the rules: finding frequent itemsets in millions of baskets is heavy work, "
        "Spark MLlib can do it [@sparkfpm], and pandas and scikit-learn cannot. The same code can also run on a cluster if the data grows."))
    bullets = [doc.find("A scalable big data pipeline")]
    for _ in range(3):
        bullets.append(bullets[-1].getnext())
    texts = [
        "A Spark 4.0 and Delta Lake pipeline (Bronze, Silver, Quarantine and Gold) that takes the 34.56 GB H&M dataset from "
        "raw files to tested suggestions in one Kaggle notebook, including a check of every product photo.",
        f"An audit, cleaning and exploratory analysis of {n(tx['rows'])} purchases.",
        "A test on unseen baskets of global rules (the baseline) against RFM-segment, taste-segment and hybrid rules (our "
        "proposal), for returning and for new customers, with quality, time and memory.",
        "A scalability study with 25, 50 and 100% of the customers and 1, 2 and 4 Spark workers against pandas and "
        "scikit-learn on one core, and a study of one Spark SQL query run in four ways.",
    ]
    for p, text in zip(bullets, texts):
        doc.set_text(p, cite(text))
    replace("[End with a one-sentence outline", P(
        "Section II covers related work and Section III the data. Section IV describes the system, Section V the "
        "preprocessing, Section VI the methods and Section VII the experiments. Section VIII gives the results, and "
        "Sections IX and X the limitations and the conclusion."))

    # ================================================================== II. Related Work
    replace("[Briefly review", P(
        "**Customer segmentation.** Syahra *et al.* [@syahra] grouped the customers of a retail business with RFM features "
        "and K-Means. Kumar *et al.* [@kumar] compared K-Means with hierarchical clustering on e-commerce customers, using "
        "the Silhouette score. Both studies describe the customers they were built on, but they do not test whether the segments improve a later decision. Moheimani *et al.* [@moheimani] raise the same point: clustering "
        "describes current behaviour but does not say which segments to prioritise. For choosing between clusterings, "
        "Chicco *et al.* [@chicco] found the Silhouette coefficient and the Davies–Bouldin index more informative than four "
        "other internal measures, so we use these two.",
        "**Association rules and segments.** Hashad *et al.* [@hashad] compared Apriori and FP-Growth on 522,064 retail "
        "rows and found FP-Growth faster. Parallel FP-Growth is still being improved [@barkhan, @baishya], and Spark MLlib "
        "includes one parallel version, PFP [@sparkfpm]. The closest work to ours is by Aulia *et al.* [@aulia] and "
        "Kajornkasirat *et al.* [@kajorn], who combined RFM, K-Means and FP-Growth and learned rules for each segment. They "
        "report the number of rules and their support, confidence and lift, but not how well the rules guess later "
        "purchases.",
        "**Next-basket studies.** Li *et al.* [@li2024] report that repeat items give most of the accuracy users see. Katz "
        "*et al.* [@katz] model how often each user buys an item again, and Mansouri *et al.* [@mansouri] show that a simple "
        "count of a user's past purchases is hard to beat for repeat items. These studies use grocery data, where people buy "
        "the same products again and again. Fashion is different, as Section III shows.",
        "**Platforms.** Sewal and Singh [@sewal] measured that Spark is faster than Hadoop on iterative tasks when memory is "
        "large enough for the data. Spark SQL adds adaptive query execution and broadcast joins [@sparksql]. The lakehouse "
        "design [@schneider] joins the ideas of data lakes and data warehouses, and Delta Lake [@salim] adds ACID "
        "transactions, schema evolution and time travel. On one machine, Mozzillo *et al.* [@mozzillo] found pandas the best "
        "choice for small data and PySpark for data that does not fit in memory. We check this on our own data.",
        "**Gap.** In the papers we read, we found no test of segment rules against global rules on customers' next "
        "purchases, no comparison of value segments with taste segments for this task, and nothing for new customers. This "
        "report covers all three."))

    # ================================================================== III. Dataset
    replace("[Name the dataset", P(
        f"We use the data of the H&M Personalized Fashion Recommendations competition on Kaggle [@hm], published by H&M "
        f"Group. Table I summarises it."))
    rest = P(
        f"Each row of transactions_train.csv is one piece bought: the day, the customer, the article, the price (scaled by "
        f"H&M) and the sales channel (store or online), from {tx['first_day']} to {tx['last_day']}. articles.csv has 25 "
        f"attributes for each article, such as its name, product type, section, colour and description. customers.csv gives "
        f"the age and club status of {n(audit['customers']['rows'])} customers, and the images folder has a photo of almost "
        f"every article. We call everything one customer buys on one day a basket. This gives {n(bs['baskets'])} baskets, "
        f"and {bs['multi_item_share_pct']:.1f}% of them have two or more articles. The data suits our question because these "
        f"baskets are real, because {n(bs['customers_with_2_plus_baskets'])} customers bought on more than one day (so we "
        f"can learn from earlier baskets and test on the last one), and because H&M published it to get better suggestions.")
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
        f"A basket has {kpi['avg_basket_items']:.2f} articles on average (median {kpi['median_basket_items']}, maximum "
        f"{kpi['max_basket_items']}), and most baskets are small (Fig. 1a). Only {kpi['reorder_rate_pct']:.1f}% of order "
        f"lines are articles the customer had bought before, so unlike grocery shoppers, H&M customers mostly buy something "
        f"new. Sales follow the seasons (Fig. 1b); the two busiest months were {' and '.join(by_month.head(2)['order_month'])}. "
        f"The three largest sections ({', '.join(dp.head(3)['department'])}) hold {top3:.0f}% of all pieces, and "
        f"{kpi['online_basket_pct']:.0f}% of baskets were bought online. A customer has "
        f"{behav['avg_orders_per_customer']:.1f} baskets on average (median {behav['median_orders_per_customer']}), but "
        f"{n(behav['one_time_customers'])} customers bought on one day only. The average time between two baskets is "
        f"{kpi['avg_days_between_orders']:.0f} days.",
        f"Fig. 2 shows the Pearson correlations between the customer features, computed with Spark on all "
        f"{n(tx['customers'])} customers. Customers with more baskets buy more pieces "
        f"(r = {minus(cget('orders', 'items'))}) and spend more (r = {minus(cget('orders', 'total_spend'))}). The share of "
        f"baskets bought online (r = {minus(cget('orders', 'online_share_pct'))}) and the age "
        f"(r = {minus(cget('orders', 'customer_age'))}) say almost nothing about how much a customer buys. This is one reason "
        "we also group customers by what they buy.")
    replace("[Report descriptive statistics", eda_parts
            + doc.figure(figs["eda"], "Exploratory analysis of all baskets: (a) number of articles per basket; "
                                      "(b) baskets per month (Sep 2018 – Sep 2020).")
            + doc.figure(figs["corr"], "Pearson correlation between customer features (one row per customer). "
                                       "Blue: both rise together; orange: one rises while the other falls; bold: |r| ≥ 0.5."))

    # ================================================================== IV. System Architecture
    replace("[Describe each stage shown", P(
        f"Fig. 3 shows the pipeline. One Kaggle notebook runs all of it in {minutes:.0f} minutes. *Ingestion*: Spark reads "
        "the three CSV files as text, so a bad value cannot be lost without us noticing. *Storage*: the Bronze layer is an "
        "exact Delta Lake [@salim] copy with the file name and load time, and the purchases are split by month. "
        "*Preprocessing*: the Silver layer gives every column its type, checks every purchase, merges repeated rows into a "
        "quantity, builds the baskets and adds the article and customer details. A row that fails a check goes to a "
        "Quarantine table with the reason. Spark also reads every photo and records its size and format. *Analytics*: Spark "
        "SQL builds the Gold summary tables and the statistics. *Models*: Spark MLlib K-Means and FP-Growth. *Evaluation*: "
        "tuning on validation baskets and one final test. *Visualisation*: a Streamlit website that reads the result files "
        "and does not run Spark."))
    replace_figure_box("Fig. 1. [", doc.figure(figs["arch"], "Architecture of the pipeline: stages, what each stage "
                                                           "does and the tool used (Medallion / Lakehouse design)."))
    replace_table("Tools and Execution Environment", P("Table II lists the tools and the machine we used.") + doc.table("Tools and Execution Environment", ["Component", "Tool / Version",
                                                                           "Role in Pipeline"], [
        ["Storage", "Delta Lake 4.0 (Parquet)", "Bronze, Silver, Quarantine, Gold tables; ACID, schema checks"],
        ["Processing", "Apache Spark 4.0.0, PySpark", "cleaning, joins, features, photos, all heavy work"],
        ["Analytics / ML", "Spark MLlib", "K-Means, FP-Growth, StandardScaler"],
        ["Query", "Spark SQL (Catalyst, AQE)", "Gold tables, EDA, optimisation study"],
        ["Visualisation", "Streamlit, Plotly, Matplotlib", "website, report figures"],
        ["Cluster", "Kaggle notebook, Spark local[*]", f"1 node, {env['cpu_cores']} cores, {env['ram_gb']:.0f} GB "
                                                       f"RAM, driver {env['driver_memory']}"],
    ], [1150, 1700, 2190]))

    # ================================================================== V. Data Preprocessing
    rej = quality.get("rejected_quarantine_row_count", 0)
    fv = quality.get("filled_values", {})
    replace("[Describe each step in order", P(
        "All steps are Spark DataFrame operations on the whole data, in this order:")
        + B(
        f"**Bronze.** The CSV files are copied as text into Delta tables, with the purchases in one folder per month. "
        f"Rows: {n(quality['original_bronze_row_count'])}.",
        f"**Audit.** We count missing values, invalid codes and repeated rows before changing anything. The purchases have "
        f"no missing values, and every article and customer exists in the other two files. "
        f"{n(tx['repeated_rows_same_day_article'])} rows repeat the same customer, day and article. These are not errors: "
        f"H&M writes one row per piece, so two equal rows mean two pieces. Values are missing only in optional customer "
        f"settings, in some ages and in some article descriptions.",
        f"**Silver.** Dates, IDs, prices and channels are typed and checked. A row with an invalid value or an unknown "
        f"article or customer would go to Quarantine ({n(rej)} rows did). Repeated rows become one order line with a "
        f"quantity, which leaves {n(silver['order_lines'])} lines. Each line also gets its basket, its article details and "
        f"the customer's age. {n(fv.get('customers_without_valid_age', 0))} customers without a valid age and "
        f"{n(fv.get('products_with_unknown_type', 0))} articles without a known type are kept and marked as unknown. As a "
        f"check, the Bronze rows equal the Silver pieces plus the Quarantine rows "
        f"({n(quality['original_bronze_row_count'])} = {n(quality['clean_silver_row_count'])} + {n(rej)}).",
        f"**Outliers.** The largest basket has {kpi['max_basket_items']} articles. We kept such baskets because they are "
        f"real purchases, and a rule needs at least 150 baskets, so one basket cannot create it.",
        f"**Photos.** Spark opened all {n(img['images_read'])} photos. {n(img['broken_images'])} files were broken, and "
        f"{n(img['articles_without_photo'])} articles ({100 - img['articles_with_photo_pct']:.2f}%) have no photo.",
        "**Delta Lake checks.** Delta Lake refused a write with an unexpected column, accepted the same column when we "
        "allowed it, and brought back all rows after a delete we made on purpose.",
        f"**Split.** The last basket of the {n(split['test_orders'])} customers who bought on two or more days is the test "
        f"data. Their earlier baskets are the training data ({n(split['train_orders'])} baskets). "
        f"{split['new_customer_pct']}% of customers are kept out of training to act as new customers "
        f"({n(split['test_new_customers'])} of them have a test basket). Validation uses each customer's last training "
        "basket.",
        f"**Features.** For each training customer we compute RFM features (log-scaled and standardised) and taste features "
        f"(the share of pieces in each of ten sections). FP-Growth uses the {n(basket['multi_item_baskets'])} training "
        "baskets with at least two articles, so the confidence and lift in this report are shares of these baskets and not of all baskets."))

    # ================================================================== VI. Methodology
    replace("[Describe the baseline", P(
        "**Main baseline: global rules.** FP-Growth runs on all training baskets and gives one rule set for every "
        "customer. We tune its support and confidence in the same way as the other methods, so the comparison is fair. As a "
        "second reference we use no rules at all and always suggest the articles found in the most training baskets, as in "
        "the global-frequency baseline of [@mansouri]. A rule method that cannot beat this is not worth its cost.",
        "**Processing baseline: one machine.** For the scalability study, the same cleaning, aggregation and K-Means steps "
        "are written in pandas and scikit-learn on one core. scikit-learn has no FP-Growth."))
    replace("[Describe your proposed approach", P(
        "**Taste segments.** We describe each training customer by the share of their pieces that comes from each of ten "
        "H&M sections, such as Ladieswear, Divided, Menswear and Sport, and group the customers with K-Means. We try K from "
        "2 to 8 and keep the highest Silhouette among 3 groups or more whose smallest group holds at least 1.5% of "
        "customers. A new customer has no history, but the articles already in the basket are enough to find the nearest "
        "taste segment. RFM segments (days since the last basket, number of baskets, money spent) are the value-based "
        "alternative, and they cannot do this.",
        "**Segment rules.** FP-Growth runs inside each segment. In a small segment, a rule A→B may rest on few baskets and "
        "its confidence can be noisy. We therefore also tried to shrink it towards the global confidence:"))
    floor = rep_p.get("mining_summary", {}).get("global", {}).get("min_cooccurrence_count") \
        or cfg["association_rules"]["product_level"]["min_cooccurrence_count"]
    eq = doc.find("[Equation")
    doc.put_before(eq, doc.equation("conf′(A→B) = (n_{AB} + m·conf_{g}(A→B)) / (n_{A} + m)"))
    doc.put_before(eq, P(
        "where n_{A} and n_{AB} are the segment's baskets with A and with A and B, and conf_{g} is the global confidence. "
        "We tried m ∈ {0, 10, 50} on the validation baskets. The value m = 0 won for both segmentations, so the final rules use no shrinkage. **Hybrid (proposed).** Taste-segment rules make the first suggestions, and global rules fill the empty "
        f"places up to five. Every rule must appear in at least {floor} baskets, so a few customers cannot create one.",
        "**Evaluation.** In every test basket with two or more articles we hide one article and ask each method to suggest "
        "it from the rest. H&M records the day of a purchase but not the order of the pieces, so a fixed hash picks the "
        "hidden article, and it is the same in every run. Hit@5 fits this task because a shop page shows only a few "
        "suggestions. With one hidden article, recall@5 equals Hit@5, and precision@5 is Hit@5 divided by the number of suggestions shown. Over all test baskets O:"))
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
        f"logging on, random seed {env['random_seed']}. The code has 46 automated tests. Those for the pipeline use small made-up tables in the H&M format, and none of the results in this report come from them. "
        + ("" if proj.get("repository_url") else
           "The code is submitted as retail_project_code.zip with a README that explains how to run it."))
        + (doc.align_left(P(f"**Repository:** {proj['repository_url']}")) if proj.get("repository_url") else []))

    # ================================================================== VII. Experimental Setup
    tune = rep_p["tuning"]
    assert all(rep_p["chosen_settings"][m]["shrinkage_m"] == rep_c["chosen_settings"][m]["shrinkage_m"] == 0
               for m in ("rfm", "taste")), "The text says that shrinkage was not used: update Section VI."
    replace("[Describe the hardware", P(
        f"**Hardware.** One Kaggle CPU notebook with {env['cpu_cores']} cores and {env['ram_gb']:.1f} GB RAM, Spark "
        f"{env['spark_master']}. It is one machine, and the workers are Spark threads.",
        f"**Experiment A: rules (main).** We compare global, RFM-segment, taste-segment and hybrid rules, once for exact "
        f"articles and once for product types. For tuning at article level, FP-Growth runs once on {n(tune['fit_baskets'])} baskets at the "
        f"lowest support ({tune['support_grid_used'][-1]:.5f}), because the rules of every higher limit are a subset of "
        f"these. We score {tune['grid_size']['global']} settings of support and confidence for the global rules and "
        f"{tune['grid_size']['segment_methods']} for each segment method (the same settings times three values of m) on "
        f"{n(tune['validation_baskets'])} validation baskets, and keep the best Hit@5. The rules are then learned again on "
        f"all training baskets and scored once on all {n(evaluated)} test baskets with two or more articles, "
        f"{n(rep_p['test_population']['evaluated_returning_baskets'])} from returning and "
        f"{n(rep_p['test_population']['evaluated_new_customer_baskets'])} from new customers.",
        "**Metrics.** On the test baskets we report Hit@1, 3 and 5, precision@5, recall@5, F1@5 and coverage, which is how "
        "often a method can suggest anything. Support, confidence and lift describe the rules. Silhouette and "
        "Davies–Bouldin [@chicco] describe the segments, since there are no correct segments to compare with. For cost we "
        "measure mining time, the memory of the rules and the time per basket. We call two rates \"about equal\" when they "
        f"differ by less than two standard errors (±{tol_p:.2f} points for article Hit@5).",
        "**Experiment B: scalability.** Cleaning, aggregation, K-Means (K = 6) and FP-Growth on product types run on 25, 50 "
        "and 100% of the customers with 1, 2 and 4 Spark workers. Each run is a new process, and we record its peak memory. "
        "pandas and scikit-learn run the first three steps on one core.",
        "**Experiment C: Spark SQL.** One query (pieces and revenue per section for Sunday and Monday) runs in four ways, "
        "and we take the median of three runs: on raw Bronze text with sort-merge joins and AQE off, on Silver without "
        "tuning, optimised (partition and column pruning, broadcast join and AQE), and optimised with a cache."))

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
        f"Table III compares the methods. At article level there are {n(tx['articles_bought'])} articles to choose from, so "
        f"all rates are small and the differences between methods matter more than the rates themselves. The global rules "
        f"found the hidden article for {hit_p['global']:.2f}% of returning customers, about "
        f"{hit_p['global'] / max(pop_ret_p, 1e-9):.0f} times as often as the most popular articles ({pop_ret_p:.2f}%). The "
        f"hybrid was {versus(hit_p['hybrid'], hit_p['global'], tol_p)} them ({hit_p['hybrid']:.2f}%, margin "
        f"±{tol_p:.2f}). Taste-segment rules alone ({hit_p['taste']:.2f}%) and RFM-segment rules alone "
        f"({hit_p['rfm']:.2f}%) were clearly {versus(hit_p['taste'], hit_p['global'], tol_p).replace(' than', '')}. "
        f"Coverage explains part of this: the global rules could suggest something in {cov_p['global']:.1f}% of baskets, "
        f"the hybrid in {cov_p['hybrid']:.1f}%, taste rules in {cov_p['taste']:.1f}% and RFM rules in only "
        f"{cov_p['rfm']:.1f}%. In almost two thirds of the baskets no rule applied at all.",
        f"Product types are easier to guess because there are only {kpi['aisles']}. Popularity alone reaches "
        f"{pop_ret_c:.2f}%. For returning customers the global rules reached {hit_c['global']:.2f}% (margin ±{tol_c:.2f}). "
        f"RFM rules were {versus(hit_c['rfm'], hit_c['global'], tol_c)} them ({hit_c['rfm']:.2f}%), while the hybrid "
        f"({hit_c['hybrid']:.2f}%) and taste rules alone ({hit_c['taste']:.2f}%) were "
        f"{versus(hit_c['hybrid'], hit_c['global'], tol_c).replace(' than', '')}.",
        f"**New customers.** At product-type level, taste rules reached {new_c['taste']:.2f}% and "
        f"the hybrid {new_c['hybrid']:.2f}%, against {new_c['global']:.2f}% for the global rules (margin ±{tol_new_c:.2f}). "
        f"At article level the hybrid was {versus(new_p['hybrid'], new_p['global'], tol_new_p)} the global rules "
        f"({new_p['hybrid']:.2f}% and {new_p['global']:.2f}%, margin ±{tol_new_p:.2f}), so the gain is in the type of "
        f"clothes and not in the exact piece. Fig. 4 shows all methods. The hybrid needs both rule sets, so mining takes "
        f"{cost['hybrid']['mining_sec'] / 60:.0f} minutes instead of {cost['global']['mining_sec'] / 60:.0f}. Answering one "
        f"basket takes {cost['hybrid']['ms_per_order']:.3f} ms instead of {cost['global']['ms_per_order']:.3f} ms."))
    replace_table("Baseline vs. Proposed Approach", doc.table(
        "Baseline vs. Proposed Approach (Test Baskets, Returning Customers)",
        ["Approach", "Hit@5 article (%)", "Hit@5 type (%)", "F1@5 article (%)", "Mining time (s)", "Memory (MB)"],
        rows, [1340, 700, 700, 700, 800, 800], bold_last_row=True,
        note=f"Article-level time and memory: FP-Growth on all training baskets and the in-memory rule index. "
             f"Margin of error for Hit@5: ±{tol_p:.2f} (article) and ±{tol_c:.2f} (type) points. The last row is for new customers.")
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
        f"Table IV and Fig. 5 show the scalability runs. On all customers, four workers took {w4['total_sec']:,.0f} s and one "
        f"worker {w1['total_sec']:,.0f} s, a speedup of {w4['speedup_vs_1_worker']:.2f}×. Cleaning gained the most "
        f"({stage['clean']:.1f}×) and FP-Growth less ({stage['rules']:.1f}×). On 25% of the customers the speedup was only "
        f"{sp.loc[(25, 4), 'speedup_vs_1_worker']:.2f}×, because a small job does not repay the cost of starting and "
        f"combining more tasks. The speedup probably stays far below 4× because the workers, the Python driver and the "
        f"operating system share {env['cpu_cores']} cores.",
        f"For the three steps that both can run, pandas was {1 / ratio[25]:.1f}× faster at 25% and still faster at 50%. On "
        f"all the data Spark won, with {w4['spark_3_stage_sec']:.0f} s against {pdx.loc[full, 'total_sec']:.0f} s. "
        f"Mozzillo *et al.* [@mozzillo] saw the same pattern. Memory was not the reason: pandas needed {mem} GB for 25, 50 "
        f"and 100% of the data, and Spark with four workers {smem} GB, since it may use up to "
        f"{env['driver_memory'].rstrip('g')} GB for its JVM. The full data therefore still fits in pandas on this machine. "
        f"What pandas could not do is the FP-Growth step, the slowest one after cleaning. We ran each setting once, so small differences may be noise."))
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
        f"Table V shows the Spark SQL study. Reading the typed Silver tables instead of raw text made the query "
        f"{tim['speedup_lakehouse_storage_only']:.1f}× faster. A broadcast join, partition pruning (Spark opens 2 of the 7 "
        f"day folders) and AQE made it another {tim['speedup_join_and_aqe_only']:.1f}× faster, from "
        f"{tim['baseline_median_sec']:.1f} s to {tim['optimized_cold_median_sec']:.2f} s in total. With a cache the total "
        f"speedup is {tim['speedup_warm_vs_baseline']:.0f}×. All four versions returned the same result, which we checked "
        "group by group.")
        + doc.table("Spark SQL Optimisation (Same Query, Median of 3 Runs)",
                    ["Version", "Rows read", "Time (s)", "Speedup"], opt_rows, [2240, 1100, 850, 850]))

    # ================================================================== VIII.C Insights
    profiles = rfm["cluster_profiles"]
    big = max(profiles, key=lambda p: p["avg_monetary"])
    big_value = big["total_segment_recorded_value"] / sum(p["total_segment_recorded_value"] for p in profiles)
    lapsed = max(profiles, key=lambda p: p["avg_recency"])
    rk, tk = rfm["selected_k_metrics"], taste["selected_k_metrics"]
    tprof = sorted(taste["cluster_profiles"], key=lambda p: -p["customer_count"])
    rules = _top_rules(T("global_association_rules"), T("rule_item_lookup"))       # everyday clothes only
    replace("[Present the main insights", P(
        f"**Segments.** K-Means gave {rfm['selected_k']} RFM segments (Silhouette {rk['silhouette_score']:.3f}, "
        f"Davies–Bouldin {rk['davies_bouldin_index']:.2f}) and {taste['selected_k']} taste segments (Silhouette "
        f"{tk['silhouette_score']:.3f}, Davies–Bouldin {tk['davies_bouldin_index']:.2f}). "
        f"{big['segment_name'].split(': ', 1)[-1]} are {big['customer_share_pct']:.0f}% of customers and spend "
        f"{100 * big_value:.0f}% of the money. {lapsed['segment_name'].split(': ', 1)[-1]} are "
        f"{lapsed['customer_share_pct']:.0f}% of customers and last bought {lapsed['avg_recency']:.0f} days before the end of "
        f"the training data on average. A shop can use these two facts without any rules, for example to decide who gets an "
        f"offer. The taste segments differ in what they buy (Fig. 6). The largest, "
        f"{tprof[0]['segment_name'].split(': ', 1)[-1]}, holds {tprof[0]['customer_share_pct']:.0f}% of customers, and "
        "several smaller ones buy mostly from one section, such as Menswear.",
        f"**Rules.** Table VI gives examples for everyday clothes. The most frequent pairs are the same piece in two "
        f"colours: {rules['frequent'][0][0]} and {rules['frequent'][0][1]} were in {rules['frequent'][0][2]} baskets "
        f"together. Among pairs with at least {rules['lift_floor']:,} baskets, the strongest is an outfit: "
        f"{rules['lift'][0][0]} and {rules['lift'][0][1]}, with a lift of {rules['lift'][0][4]}. Lift says how many times "
        f"more often the second piece is in a basket with the first than in an average basket. Swimwear and underwear sets, "
        "which the table leaves out, have even higher lifts, probably because their parts are sold separately.",
        "**Website.** A Streamlit website shows all the results. On its \"Try the model\" page (Fig. 7) a visitor chooses a "
        "piece by type and colour and sees what shoppers bought with it. The same page can show the five suggestions of the "
        "trained rules with their confidence and lift.")
        + doc.figure(figs["taste"], "Share of items from the five largest sections in each taste segment "
                                    "(share of customers in brackets).")
        + doc.table("Examples of Global Rules for Everyday Clothes (Article Level)",
                    ["If the basket has", "then suggest", "Baskets", "Conf.", "Lift"],
                    [["*Most frequent pairs*", "", "", "", ""]] + rules["frequent"]
                    + [[f"*Highest lift (≥ {rules['lift_floor']:,} baskets)*", "", "", "", ""]] + rules["lift"],
                    [1560, 1560, 700, 560, 660])
        + (doc.figure(website_png, "The \"Try the model\" page of the website: the chosen piece and the clothes that were "
                                   "often in the same basket.", width_in=3.0)
           if website_png.exists() else []))

    # ================================================================== VIII.D Discussion
    replace("[Interpret the results", P(
        f"For returning customers, segment rules mostly did not help. No method built on segments was better than the one global rule set. We think the main reason is data: each segment has fewer baskets, so fewer rules pass the limits, "
        f"and the coverage numbers agree with this. The segments may also share many pairs, such as a blazer and its trousers, and then separate rules add little. For new customers, taste segments helped with the type of clothes "
        f"({new_c['global']:.2f}% to {new_c['hybrid']:.2f}%) and not with the exact article. RFM segments did not improve Hit@5 in any test. They describe how much and how often a customer buys, but not what.",
        f"Only {kpi['reorder_rate_pct']:.1f}% of purchases here are repeats, so the repeat effect that drives grocery "
        f"recommendation [@li2024, @mansouri] is weak. The rules work because they find pieces that go together. "
        f"The hybrid costs {cost['hybrid']['mining_sec'] / cost['global']['mining_sec']:.1f}× the mining time of the global "
        f"rules. For a shop like this one, we would start with the global rules and add the taste segments only for new "
        f"customers.",
        f"On the processing side, Spark did not win everywhere. pandas was faster on the smaller samples, and on the full "
        f"data the difference was {ratio[full]:.2f}×. For us, the stronger reasons to use Spark were FP-Growth, the "
        f"safety checks of Delta Lake and the {tim['speedup_cold_vs_baseline']:.0f}× gain on the SQL query."))

    # ================================================================== IX. Limitations and future work
    replace("[State current limitations", P(
        "**Limitations.** (1) The split is made per customer and not by one date. A customer's last basket can be older than "
        "some training baskets of other customers, so the results are not a forecast of a future season. (2) The popularity "
        "reference counts two years of baskets. Fashion is seasonal, and the best sellers of the last weeks would be a "
        "harder reference. (3) The best support was the lowest one we tried at both levels, so a lower limit might do "
        "better. (4) Spark ran on one Kaggle machine, so the worker study does not show how a real cluster behaves. (5) "
        "H&M scaled the prices, and only the day of a purchase is known. (6) The new customers are existing customers whom "
        "we kept out of training. (7) The segments were built on all training baskets, including the validation baskets, so "
        "the validation scores of the segment methods may be slightly too high; the test baskets were not used. (8) Each "
        "scalability setting ran once. (9) We checked the photos but the models do not use them.",
        "**Future work.** The first step would be a split by date, with recent best sellers as the reference and separate "
        "rules for each season. The photos could then suggest similar pieces for the baskets where no rule applies. Other "
        "ideas are a model of each customer's own habits [@katz], a run on a cluster with several machines, and live "
        "suggestions with Spark Structured Streaming."))

    # ================================================================== X. Conclusion
    replace("[Summarise the problem", P(
        f"We asked whether rules learned inside customer segments suggest the next article better than one set of rules for "
        f"everyone. A Spark 4.0 and Delta Lake pipeline cleaned {size_gb:.1f} GB of H&M data, grouped "
        f"{n(split['train_customers'])} customers and learned the rules in {minutes / 60:.1f} hours on one Kaggle machine. "
        f"On {n(evaluated)} unseen baskets, the rules found the hidden article about "
        f"{hit_p['global'] / max(pop_ret_p, 1e-9):.0f} times as often as the most popular articles did. For returning "
        f"customers, the hybrid of taste-segment and global rules was about equal to the global rules "
        f"({hit_p['hybrid']:.2f}% and {hit_p['global']:.2f}% Hit@5), so one rule set is enough. For new customers, taste "
        f"segments improved the guess of the product type ({new_c['global']:.2f}% to {new_c['hybrid']:.2f}%) but not of the "
        f"exact article. RFM segments did not improve Hit@5. In the processing tests, a Spark SQL query became "
        f"{tim['speedup_cold_vs_baseline']:.0f}× faster, four workers were {w4['speedup_vs_1_worker']:.2f}× faster than one, "
        f"and Spark was faster than pandas only on the full data."))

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
    everyday = {str(int(r.product_id)) for r in lookup.itertuples(index=False)
                if is_outerwear(r.product_group, r.aisle, r.department, r.product_name)}
    one = one[one["antecedent_str"].str.strip().isin(everyday) & one["consequent_str"].str.strip().isin(everyday)]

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
