"""Customer Segments: RFM + K-Means (Spark MLlib), learned on the training period only."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from website.components.charts import (
    CONFIG, color_for_segments, plot_kmeans_k_sweep, plot_segment_rfm, plot_segment_share, plot_taste_mix,
)
from website.components.data_loader import metric, table
from website.components.ui import cards, how_to_read, kpis, n, note, page_header, pct, periods, require, section, value

# Page title and short explanation
page_header(
    "Models",
    "Customer Segments",
    "Customers are grouped twice with K-Means from Spark MLlib, using their <b>training baskets only</b>: by "
    "<b>how recently, how often and how much</b> they buy (RFM, customer value), and by <b>what they buy</b> "
    "(taste). Both are then used to mine segment-specific rules.",
)

# Read the RFM segmentation results written by the pipeline
seg = metric("segmentation_evaluation_report.json")
rfm = metric("rfm_feature_distributions.json")
profiles = table("cluster_profiles")
sweep = table("clustering_metrics")

# Only draw this part when the results exist
if require(seg, profiles):
    k = seg.get("selected_k")
    sel = seg.get("selected_k_metrics", {})
    p = profiles.copy()
    # Short segment names without the 'Segment N:' prefix
    p["short_name"] = p["segment_name"].astype(str).str.split(": ", n=1).str[-1]
    # The same colour for a segment on every chart
    colors = color_for_segments(p["segment_name"])

    # Headline numbers of the chosen segmentation
    kpis([
        ("Customers segmented", n(seg.get("total_segmented_training_customers")), "customers with training baskets"),
        ("Segments (K)", str(k), "chosen by the rule below"),
        ("Silhouette", f"{sel.get('silhouette_score', 0):.3f}", "−1 to 1, higher = better separated"),
        ("Davies–Bouldin", f"{sel.get('davies_bouldin_index', 0):.3f}", "lower = more compact segments"),
    ])

    # ------------------------------------------------------------ the segments
    section(1, "RFM segments: who is in each segment",
            "Names are given automatically from the average R, F and M of each segment.")
    # One card per segment with its size and average R, F and M
    ordered = p.sort_values("segment_id")
    cards([
        (r.short_name,
         f"<b>{n(r.customer_count)}</b> customers ({pct(r.customer_share_pct)})<br>"
         f"Last purchase ≈ <b>{r.avg_recency:.0f} days</b> before the end<br>"
         f"<b>{r.avg_frequency:.1f}</b> baskets on average<br>"
         f"<b>{r.avg_monetary:.3f}</b> spent on average (H&M units)",
         colors[r.segment_name])
        for r in ordered.itertuples(index=False)
    ], cols=min(len(ordered), 4))

    st.write("")
    # Chart: share of customers and share of items per segment
    with st.container(border=True):
        st.plotly_chart(plot_segment_share(p, colors), use_container_width=True, config=CONFIG)
        # The segment that buys the most, written as a sentence
        top = p.sort_values("total_segment_recorded_value", ascending=False).iloc[0]
        total = p["total_segment_recorded_value"].sum() or 1
        st.caption(f"**{top.short_name}** are {pct(top.customer_share_pct, 0)} of customers but spend "
                   f"{pct(100 * top.total_segment_recorded_value / total, 0)} of all the money.")
    # Chart: average R, F and M per segment
    with st.container(border=True):
        st.plotly_chart(plot_segment_rfm(p, colors), use_container_width=True, config=CONFIG)
        st.caption("Average per segment. R: days since the last training basket (lower = more recent). F: number of "
                   "baskets. M: money spent (H&M's scaled prices).")

    # ------------------------------------------------------------ choosing K
    section(2, "How many segments? (choosing K)",
            "K-Means was trained for K = 2 to 8. The rule: among K ≥ 3 whose smallest segment has at least 1.5% of "
            "customers, take the highest Silhouette. K = 2 is excluded because two groups are too coarse for marketing.")
    # Chart: Silhouette and Davies-Bouldin for every K that was tried
    with st.container(border=True):
        st.plotly_chart(plot_kmeans_k_sweep(sweep, selected_k=k), use_container_width=True, config=CONFIG)
        st.caption(f"Orange dot = chosen K ({k}).")
    # The same numbers as a table
    if sweep is not None and not sweep.empty:
        st.dataframe(
            sweep.sort_values("k")[["k", "silhouette_score", "davies_bouldin_index", "calinski_harabasz_index",
                                    "min_cluster_share_pct", "max_cluster_share_pct"]],
            hide_index=True, use_container_width=True,
            column_config={
                "k": "K", "silhouette_score": st.column_config.NumberColumn("Silhouette ↑", format="%.3f"),
                "davies_bouldin_index": st.column_config.NumberColumn("Davies–Bouldin ↓", format="%.3f"),
                "calinski_harabasz_index": st.column_config.NumberColumn("Calinski–Harabasz ↑", format="%.0f"),
                "min_cluster_share_pct": st.column_config.NumberColumn("Smallest segment", format="%.1f%%"),
                "max_cluster_share_pct": st.column_config.NumberColumn("Largest segment", format="%.1f%%"),
            },
        )

# Read the taste segmentation results
taste = metric("taste_segmentation_report.json")
taste_prof = table("taste_cluster_profiles")
taste_sweep = table("taste_clustering_metrics")
# Only draw this part when the taste results exist
if taste and taste_prof is not None and not taste_prof.empty:
    section(3, "Taste segments: what customers buy",
            "RFM says how valuable a customer is, not what they like. For the “bought together” rules we also group "
            "customers by the <b>share of their items in each H&M section</b> (Ladieswear, Divided, Menswear, Sport, "
            "Baby, Children, ...). Same K-Means, same rule for choosing K.")
    # Headline numbers of the taste segments
    tsel = taste.get("selected_k_metrics", {})
    kpis([
        ("Taste segments (K)", str(taste.get("selected_k")), "chosen by the same rule as RFM"),
        ("Silhouette", f"{tsel.get('silhouette_score', 0):.3f}", "−1 to 1, higher = better separated"),
        ("Davies–Bouldin", f"{tsel.get('davies_bouldin_index', 0):.3f}", "lower = more compact segments"),
        ("Features", str(len(taste.get("features", []))), "one share per section"),
    ])
    # Short names for the taste segments
    tp = taste_prof.copy()
    tp["short_name"] = tp["segment_name"].astype(str).str.split(": ", n=1).str[-1]
    # Chart: share of each section in each taste segment
    with st.container(border=True):
        st.plotly_chart(plot_taste_mix(tp, taste.get("groups", [])), use_container_width=True, config=CONFIG)
    # Table: size of each taste segment
    show = tp.sort_values("customer_count", ascending=False)
    st.dataframe(
        show[["short_name", "customer_count", "customer_share_pct", "total_units"]],
        hide_index=True, use_container_width=True,
        column_config={"short_name": "Taste segment", "customer_count": st.column_config.NumberColumn("Customers", format="%d"),
                       "customer_share_pct": st.column_config.NumberColumn("Share of customers", format="%.1f%%"),
                       "total_units": st.column_config.NumberColumn("Order lines", format="localized")},
    )
    # How K was chosen for the taste segments (hidden until clicked)
    if taste_sweep is not None and not taste_sweep.empty:
        with st.expander("How K was chosen for the taste segments"):
            st.plotly_chart(plot_kmeans_k_sweep(taste_sweep, selected_k=taste.get("selected_k")),
                            use_container_width=True, config=CONFIG)
            st.caption(f"Orange dot = chosen K ({taste.get('selected_k')}). No scaling is needed: every feature is a "
                       "share between 0 and 1.")
    # Why taste segments can serve new customers
    note("New customers have no purchase history, so they have no RFM segment. A taste segment can still be guessed "
         "from the items in their basket, which is how taste-segment rules can serve them in the Main Experiment.")

# Help box: what R, F and M mean
if seg:
    how_to_read(
        f"- **R (recency)** = days from the customer's last training basket to the last training day "
        f"({rfm.get('reference_day', '')}). Lower = bought more recently.\n"
        "- **F (frequency)** = number of training baskets (shopping days).\n"
        "- **M (monetary)** = money spent. H&M publishes its prices scaled, so M is in H&M's own units.\n"
        f"- Before K-Means the values are log-transformed (money spent was very skewed: skewness "
        f"{rfm.get('monetary_skewness', 0):.1f} → {rfm.get('monetary_log1p_skewness', 0):.1f}) and standardised, "
        "so no single feature dominates.\n"
        "- **Taste segments** use what customers buy (the H&M sections), not how much.\n"
        "- Everything here uses the **training baskets only**. The test baskets are never seen by the model (no data leakage).",
        title="What R, F and M mean",
    )
