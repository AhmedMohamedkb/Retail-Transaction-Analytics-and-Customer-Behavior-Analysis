"""Customers: the RFM and taste segments and how the number of segments was chosen."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from website.components.charts import color_for_segments, plot_kmeans_k_sweep, plot_segment_share, plot_taste_mix
from website.components.data_loader import metric, table
from website.components.icons import MONEY, TASTE
from website.components.ui import tabs, caption, chart, heading, n, page_title, pct, require, section_name, simple_table, terms, text

seg, rfm, taste = metric("segmentation_evaluation_report.json"), metric("rfm_feature_distributions.json"), metric("taste_segmentation_report.json")
profiles, sweep = table("cluster_profiles"), table("clustering_metrics")
taste_prof, taste_sweep = table("taste_cluster_profiles"), table("taste_clustering_metrics")

if not require(seg, profiles, taste, taste_prof):
    st.stop()

p = profiles.copy()
p["short_name"] = p["segment_name"].astype(str).str.split(": ", n=1).str[-1]
colors = color_for_segments(p["segment_name"])
total = p["total_segment_recorded_value"].sum() or 1
top = p.sort_values("total_segment_recorded_value", ascending=False).iloc[0]

page_title("Customer groups",
           f"<b>{top.customer_share_pct:.0f}% of customers spend {100 * top.total_segment_recorded_value / total:.0f}% of the money.</b> K-Means in Spark grouped the customers twice, by how much they buy and by what they like. Both times it used only the training baskets.")

value_tab, taste_tab, k_tab = tabs(["By value (RFM)", "By taste", "How many groups?"])

with value_tab:
    heading(f"{len(p)} groups by value", "Based on how recently they bought, how often, and how much they spent.", MONEY)
    chart(plot_segment_share(p, colors))
    order = p.sort_values("total_segment_recorded_value", ascending=False)
    simple_table(["Group", "Customers", "Share", "Last purchase", "Baskets", "Spent"],
                 [[f"<i class='key' style='background:{colors[r.segment_name]}'></i>{r.short_name}", n(r.customer_count),
                   pct(r.customer_share_pct, 0), f"{r.avg_recency:.0f} days before", f"{r.avg_frequency:.1f}", f"{r.avg_monetary:.2f}"]
                  for r in order.itertuples()])
    caption("Averages per customer. “Before” means before the last training day. Spending is in H&M's price units. The groups "
            "were named automatically from these averages.")

with taste_tab:
    tp = taste_prof.copy()
    tp["short_name"] = tp["segment_name"].astype(str).str.split(": ", n=1).str[-1].map(section_name)
    heading(f"{len(tp)} groups by taste", "Based on the share of each customer's pieces that comes from each H&M section.", TASTE)
    chart(plot_taste_mix(tp, taste.get("groups", [])))
    simple_table(["Group", "Customers", "Share of customers"],
                 [[r.short_name, n(r.customer_count), pct(r.customer_share_pct)]
                  for r in tp.sort_values("customer_count", ascending=False).itertuples()])
    text("New customers have no history, so they cannot get a value group. The pieces in their basket are enough to guess a taste group, so taste groups work for them too.")

with k_tab:
    a, b = seg.get("selected_k_metrics", {}), taste.get("selected_k_metrics", {})
    heading("The rule", "We tried 2 to 8 groups. From 3 groups up, and with at least 1.5% of customers in the smallest one, we kept the number with the highest Silhouette.")
    simple_table(["Grouping", "Groups chosen", "Silhouette", "Davies–Bouldin"],
                 [["By value (RFM)", seg.get("selected_k"), f"{a.get('silhouette_score', 0):.3f}", f"{a.get('davies_bouldin_index', 0):.3f}"],
                  ["By taste", taste.get("selected_k"), f"{b.get('silhouette_score', 0):.3f}", f"{b.get('davies_bouldin_index', 0):.3f}"]])
    caption("Silhouette goes from −1 to 1 and higher is better. For Davies–Bouldin, lower is better. There is no list of correct groups to compare with, so both check how compact and how separate the groups are.")
    which = st.segmented_control("Show", ["By value (RFM)", "By taste"], default="By value (RFM)") or "By value (RFM)"
    data, k = (sweep, seg.get("selected_k")) if which.startswith("By value") else (taste_sweep, taste.get("selected_k"))
    chart(plot_kmeans_k_sweep(data, selected_k=k))
    if data is not None and not data.empty:
        simple_table(["Groups", "Silhouette", "Davies–Bouldin", "Calinski–Harabasz", "Smallest group", "Largest group"],
                     [[int(r.k), f"{r.silhouette_score:.3f}", f"{r.davies_bouldin_index:.3f}", n(r.calinski_harabasz_index),
                       pct(r.min_cluster_share_pct), pct(r.max_cluster_share_pct)] for r in data.sort_values("k").itertuples()],
                     ours=[int(x) for x in data.sort_values("k")["k"]].index(int(k)))

terms(f"""
- **Recency (R)**: days from the customer's last training basket to the last training day ({rfm.get('reference_day', '')}).
- **Frequency (F)**: number of training baskets.
- **Monetary (M)**: money spent, in H&M's scaled price units.
- Before grouping, the three values were log-transformed and standardised so that none of them dominates. Spending was very
  uneven: its skewness went from {rfm.get('monetary_skewness', 0):.1f} to {rfm.get('monetary_log1p_skewness', 0):.1f}.
- **K-Means**: puts each customer in the group with the closest average customer.
""")
