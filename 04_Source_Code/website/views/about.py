"""About the project: the idea, earlier research, the tools, the discussion and the references."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from website.components.data_loader import metric
from website.components.findings import comparison, popularity
from website.components.ui import tabs, heading, page_title, pct, require, rows, short, simple_table, text

audit, speed = metric("dataset_audit_report.json"), metric("spark_optimization_report.json")
scal, manifest = metric("scalability_report.json"), metric("pipeline_execution_manifest.json")
art, typ, pop = comparison(), comparison("_category"), popularity()

page_title("About the project", "What we wanted to find out, what others had done, and what we learned.")
if not require(audit, speed, art, typ, pop):
    st.stop()
hit, new_type = art["Hit@5, returning (%)"], typ["Hit@5, new customers (%)"]
new_art = art["Hit@5, new customers (%)"]
base = pop["returning_customers"]["hit_rate_at_5_pct"]

# (authors and year, title, where it was published, link), in the order of the report
REFERENCES = [
    ("Hashad et al., 2024", "Exploratory analysis with association rule mining algorithms in the retail industry", "Malaysian Journal of Computing", "https://doi.org/10.24191/mjoc.v9i1.21433"),
    ("Syahra et al., 2025", "Customer segmentation using RFM and K-Means clustering to support CRM in retail industry", "Sinkron", "https://doi.org/10.33395/sinkron.v9i3.14907"),
    ("Kumar et al., 2025", "Customer segmentation in e-commerce: K-means vs hierarchical clustering", "TELKOMNIKA", "https://doi.org/10.12928/TELKOMNIKA.v23i1.26384"),
    ("Apache Spark, 2025", "Frequent pattern mining", "Spark 4.0.0 documentation", "https://spark.apache.org/docs/4.0.0/ml-frequent-pattern-mining.html"),
    ("Moheimani et al., 2026", "From segmentation to targeting: a responsiveness-based allocation framework for digital banking", "Management Decision", "https://doi.org/10.1108/MD-02-2026-0741"),
    ("Chicco et al., 2025", "The Silhouette coefficient and the Davies-Bouldin index are more informative than Dunn index, Calinski-Harabasz index, Shannon entropy, and Gap statistic for unsupervised clustering internal evaluation of two convex clusters", "PeerJ Computer Science", "https://doi.org/10.7717/peerj-cs.3309"),
    ("Barkhan et al., 2025", "Distributed improved FP-Growth with level-wise and memory-aware pruning for scalable frequent itemset mining on Apache Spark", "Journal of Supercomputing", "https://doi.org/10.1007/s11227-025-08137-2"),
    ("Baishya et al., 2026", "IPFP: An improved parallel FP-Growth method for fast association rule mining", "Expert Systems with Applications", "https://doi.org/10.1016/j.eswa.2026.133321"),
    ("Aulia et al., 2025", "Optimization of customer segmentation with RFM, K-means, and FP-growth for marketing strategy", "SINTECH Journal", "https://doi.org/10.31598/sintechjournal.v8i2.1942"),
    ("Kajornkasirat et al., 2025", "Customer segmentation using association rule mining on retail transaction data", "IAES International Journal of Artificial Intelligence", "https://doi.org/10.11591/ijai.v14.i3.pp1919-1929"),
    ("Li et al., 2024", "Are we really achieving better beyond-accuracy performance in next basket recommendation?", "ACM SIGIR", "https://doi.org/10.1145/3626772.3657835"),
    ("Katz et al., 2024", "Personalized cadence awareness for next basket recommendation", "ACM Transactions on Recommender Systems", "https://doi.org/10.1145/3652863"),
    ("Mansouri et al., 2026", "Repeat-explore-aware grocery next-basket recommendation with time-decayed LightGCN", "Future Internet", "https://doi.org/10.3390/fi18070348"),
    ("Sewal and Singh, 2024", "Performance comparison of Apache Spark and Hadoop for machine learning based iterative GBTR on HIGGS and Covid-19 datasets", "Scalable Computing: Practice and Experience", "https://doi.org/10.12694/scpe.v25i3.2687"),
    ("Apache Spark, 2025", "Performance tuning", "Spark 4.0.0 documentation", "https://spark.apache.org/docs/4.0.0/sql-performance-tuning.html"),
    ("Schneider et al., 2024", "The lakehouse: state of the art on concepts and technologies", "SN Computer Science", "https://doi.org/10.1007/s42979-024-02737-0"),
    ("Salim, 2025", "A comparative study of Delta Lake as a preferred ETL and analytics database", "International Journal of Computer Trends and Technology", "https://doi.org/10.14445/22312803/ijctt-v73i1p108"),
    ("Mozzillo et al., 2025", "Evaluation of dataframe libraries for data preparation on a single machine", "EDBT", "https://doi.org/10.48786/edbt.2025.27"),
    ("García Ling et al., 2022", "H&amp;M personalized fashion recommendations", "Kaggle", "https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations"),
]

idea, work, tools, discussion, refs = tabs(["The idea", "Earlier research", "Tools", "What we learned", "References"])

with idea:
    heading("The problem")
    text("Someone has a blazer in the basket. What should the shop show next? A shop can use one list for everyone, or sort its customers into groups first. We tested whether the groups really give better suggestions.")
    heading("What we set out to do")
    rows([("Prepare the data", "Read 34.29 GB of H&amp;M files with Spark, clean them and store them in Delta Lake."),
          ("Group the customers", "Use K-Means twice: by value (how much they buy) and by taste (what they buy)."),
          ("Find the rules", "Use FP-Growth to learn which pieces are bought together, for everyone and inside each group."),
          ("Test them fairly", "Compare every method with the same baseline, on baskets none of them had seen."),
          ("Measure Spark", "See how it copes with more data and more workers, and compare it with pandas.")])
    heading("Why it is useful")
    text("A good suggestion helps a shopper finish an outfit and helps the shop sell one more piece. Association rules are also easy to explain, because the shop can see which piece led to a suggestion.")

with work:
    heading("What other studies did")
    simple_table(["Topic", "Studies", "What they found", "What was left open"], [
        ["Customer groups", "Syahra et al. 2025, Kumar et al. 2025", "K-Means gives clear customer groups, in retail and in e-commerce.",
         "They do not test whether the groups improve a later decision."],
        ["Rules per group", "Aulia et al. 2025, Kajornkasirat et al. 2025", "RFM, K-Means and FP-Growth can be combined to find rules for each group.",
         "They report support and lift, not how well the rules guess later purchases."],
        ["Next basket", "Li et al. 2024, Katz et al. 2024, Mansouri et al. 2026", "In groceries, repeat purchases bring most of the accuracy.",
         "Only 4.4% of fashion purchases here are repeats, so this effect is weak."],
        ["Tools", "Sewal and Singh 2024, Mozzillo et al. 2025", "Spark beats Hadoop on repeated work. pandas is best for small data, PySpark for data that does not fit in memory.",
         "We check the second point on our own data."]], left=True)
    heading("The gap")
    text("In the papers we read, nobody compared rules per group with one set of rules on customers' next baskets, compared value groups "
         "with taste groups for this, or covered new customers. This project does all three.")

with tools:
    heading("What we used, and why")
    env = speed.get("computing_environment", {})
    simple_table(["Tool", "Used for", "Why it fits"], [
        [f"Apache Spark {env.get('spark_version', '')}", "Cleaning, statistics, K-Means and FP-Growth",
         "It splits 31.8M purchases into parts and works on them at the same time. It also includes FP-Growth."],
        ["Delta Lake", "Storing the Bronze, Silver and Gold tables", "It refuses rows with wrong columns and can bring back an older version."],
        ["Python", "All the code", "One language for the pipeline, the models and this website."],
        ["pandas and scikit-learn", "The one-machine comparison", "They show at which size Spark starts to pay off."],
        ["Kaggle notebook", "Running everything", "A free computer with 4 cores that already holds the H&amp;M data."],
        ["Streamlit and Plotly", "This website", "They turn the result files into pages and charts."]], left=True)

with discussion:
    four = [r for r in scal.get("results", []) if r.get("engine") == "Spark" and r.get("data_pct") == 100 and r.get("workers") == 4]
    heading("The short answer")
    text(f"One set of rules is enough for customers the shop already knows. Adding taste groups changed almost nothing for them "
         f"({pct(hit['hybrid'], 2)} against {pct(hit['global'], 2)}). For new customers, taste groups help to guess the type of clothes "
         f"({pct(new_type['hybrid'], 2)} against {pct(new_type['global'], 2)}), but not the exact piece "
         f"({pct(new_art['hybrid'], 2)} against {pct(new_art['global'], 2)}).")
    heading("What worked well")
    rows([("Rules beat best sellers", f"They found the hidden piece in {pct(hit['global'], 2)} of baskets, against {pct(base, 2)} for best sellers."),
          ("New customers are covered", "The pieces in the basket are enough to find their taste group, so they need no history."),
          ("Spark became much faster", f"One query went from {speed['comparison_table'][0]['median_runtime_sec']:.0f} seconds to "
                                       f"{speed['comparison_table'][2]['median_runtime_sec']:.1f} with better storage and a better plan.")]
         + ([("More workers helped", f"On all the data, 4 workers were {four[0]['speedup_vs_1_worker']:.2f} times faster than 1.")] if four else []))
    heading("What did not")
    rows([("Value groups", "Their rules alone did worse on the exact piece and about the same on the type. A value group says how much someone buys, but not what."),
          ("Baskets without a suggestion", f"The rules could suggest something in only {pct(art['Coverage, returning (%)']['global'], 0) if 'Coverage, returning (%)' in art else 'about a third'} of the test baskets."),
          ("One computer", "The 4 workers shared one machine, so this does not show how a real cluster would behave."),
          ("No season", "The rules mix two years of purchases, and each customer's last basket is the test, so this is not a forecast of next season.")])
    heading("What we would do next")
    rows([("Use the photos", "Suggest pieces that look alike when no rule fits."),
          ("Add the season", "Learn summer and winter separately, and test on later dates."),
          ("Use a real cluster", "Run the same code on several computers."),
          ("Suggest live", "Send suggestions while people shop, with Spark streaming.")])

with refs:
    heading("References", "The 19 sources in the project report, in the same order.")
    simple_table(["", "Source", "Title", "Published in"],
                 [[i, who, f"<a href='{url}' target='_blank'>{title}</a>", where] for i, (who, title, where, url) in enumerate(REFERENCES, 1)], left=True)
