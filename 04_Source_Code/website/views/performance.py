"""Spark Performance: the same analysis query before and after Spark SQL optimization."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from website.components.charts import CONFIG, plot_runtime_bars
from website.components.data_loader import metric
from website.components.ui import callout, cards, how_to_read, kpis, n, page_header, require, section

# Page title and short explanation
page_header(
    "Results",
    "Spark Performance",
    "One real analysis query, written four ways. All four return exactly the same answer; only how Spark computes it changes.",
)

# Read the optimization report
rep = metric("spark_optimization_report.json")
if require(rep):
    # Timings and machine details
    t, env = rep.get("timings", {}), rep.get("computing_environment", {})
    callout("<b>The query:</b> pieces sold and revenue per section and day of the week, for baskets bought on "
            f"Sunday and Monday ({n(rep.get('dataset_scale', {}).get('rows_in_window'))} order lines in those days; "
            f"the baseline reads all {n(rep.get('dataset_scale', {}).get('bronze_rows'))} raw purchase rows).", "info")

    # Speed-ups: total, from storage, from join + AQE, with cache
    kpis([
        ("Total speed-up", f"{t.get('speedup_cold_vs_baseline', 0):.0f}×", "baseline ÷ optimized (no cache)"),
        ("From the Lakehouse", f"{t.get('speedup_lakehouse_storage_only', 0):.1f}×",
         "clean, typed Silver tables instead of raw text"),
        ("From join + AQE", f"{t.get('speedup_join_and_aqe_only', 0):.1f}×", "same input, broadcast join and AQE"),
        ("With cache", f"{t.get('speedup_warm_vs_baseline', 0):.0f}×",
         f"after {t.get('cache_materialization_sec', 0):.1f} s to fill the cache"),
    ])

    section(1, "Query time for each version")
    # Bar chart of the median time of each query version
    variants = rep.get("comparison_table", [])
    if variants:
        # Short names for the four versions
        short_names = {"1.": "1 · Baseline (raw Bronze)", "1b.": "2 · Silver table, no tuning",
                       "2.": "3 · Optimized", "3.": "4 · Optimized + cache"}
        names = [next((lbl for pre, lbl in short_names.items() if v["query_variant"].startswith(pre + " ")),
                      v["query_variant"]) for v in variants]
        secs = [float(v["median_runtime_sec"]) for v in variants]
        with st.container(border=True):
            st.plotly_chart(plot_runtime_bars(names, secs), use_container_width=True, config=CONFIG)

        # All versions must return the same rows
        ok = rep.get("result_correctness", {}).get("exact_equivalence_verified")
        callout(f"{'✔' if ok else '✖'} <b>All versions return identical results</b> "
                f"({n(rep.get('result_correctness', {}).get('output_row_count'))} result rows compared).",
                "good" if ok else "warn")

        # Table with the details of each version
        st.dataframe(
            pd.DataFrame(variants).reindex(columns=["query_variant", "input_rows_scanned", "median_runtime_sec",
                                                    "join_strategy", "partition_pruning", "column_pruning",
                                                    "aqe_enabled", "cache_state"]),
            hide_index=True, use_container_width=True,
            column_config={"query_variant": "Version", "input_rows_scanned": st.column_config.NumberColumn("Rows read", format="%d"),
                           "median_runtime_sec": st.column_config.NumberColumn("Median time", format="%.3f s"),
                           "join_strategy": "Join", "partition_pruning": "Partition pruning",
                           "column_pruning": "Column pruning", "aqe_enabled": "AQE", "cache_state": "Cache"},
        )

    section(2, "What each optimization does")
    # One card per optimization
    cards([
        ("Partition pruning", "The Silver order lines are stored in one folder per day of the week, so a query about "
         "Sunday and Monday only opens 2 of the 7 folders."),
        ("Column pruning", "Columnar files let Spark read only the 4 columns the query needs."),
        ("Broadcast join", "The small article table is copied to every worker, so the big order-lines table is never shuffled."),
        ("AQE + cache", "Adaptive Query Execution adjusts the plan while running; cache keeps the filtered data in memory."),
    ], cols=4)

    # What Spark's physical plans (explain()) contain, read from the plan text and shown as a simple table
    plans = rep.get("physical_plans", {})

    def plan_facts(text: str) -> dict:
        """The main steps of one physical plan, counted from the explain() text."""
        import re as _re
        lines = text.splitlines()
        shuffles = sum(1 for ln in lines if "Exchange " in ln and "BroadcastExchange" not in ln)
        pruned = any(_re.search(r"PartitionFilters: \[[^\]]+\]", ln) for ln in lines)
        fmt = ("Bronze: raw text columns" if "/bronze/" in text else
               "Silver: clean typed columns" if "/silver/" in text else "–")
        return {"Reads": fmt,
                "Join type": "Broadcast join" if "BroadcastHashJoin" in text else
                             "Sort-merge join" if "SortMergeJoin" in text else "–",
                "Shuffles (data sent between workers)": str(shuffles),
                "Sorts": str(sum(1 for ln in lines if _re.search(r"\bSort \[", ln))),
                "Day folders skipped (partition pruning)": "yes" if pruned else "no",
                "Adaptive execution (AQE)": "on" if "AdaptiveSparkPlan" in text else "off"}

    names = {"baseline_physical_plan": "1. Baseline (raw Bronze)",
             "silver_unoptimized_physical_plan": "2. Silver, no tuning",
             "optimized_physical_plan": "3. Optimized"}
    facts = {label: plan_facts(plans.get(key, "")) for key, label in names.items() if plans.get(key)}
    if facts:
        st.markdown("**What Spark's query plan does in each version** (read from `explain()`)")
        plan_df = pd.DataFrame(facts)
        plan_df.index.name = "Step in the plan"
        st.dataframe(plan_df, use_container_width=True)

    st.caption(f"Environment: Spark {env.get('spark_version', '–')}, master `{env.get('master', '–')}`, "
               f"{env.get('default_parallelism', '–')} cores, median of {t.get('n_repeats', '–')} runs. One machine, so "
               "the speed-up comes from reading less data and avoiding shuffles, not from adding computers.")

# Read the scalability report
scal = metric("scalability_report.json")
section(3, "Scalability: more data, more workers",
        "The same workload (clean → aggregate → K-Means → FP-Growth) on 25 %, 50 % and 100 % of the customers with "
        "1, 2 and 4 Spark workers, and a single-machine pandas + scikit-learn version as the baseline.")
if require(scal):
    # All runs, and only the Spark runs
    sdf = pd.DataFrame(scal.get("results", []))
    spark_df = sdf[sdf["engine"] == "Spark"].copy()
    # The visitor chooses the data size
    pick_pct = st.segmented_control("Data size", sorted(sdf["data_pct"].unique()), default=int(sdf["data_pct"].max()),
                                    format_func=lambda p: f"{p} % of customers")
    pick_pct = pick_pct or int(sdf["data_pct"].max())
    # Spark runs and the pandas run for the chosen data size
    one = spark_df[spark_df["data_pct"] == pick_pct].sort_values("workers")
    pandas_row = sdf[(sdf["engine"] != "Spark") & (sdf["data_pct"] == pick_pct)]
    # Headline numbers for the chosen data size
    if not one.empty:
        first, best = one.iloc[0], one.iloc[-1]          # fewest and most workers for this data size
        cards_ = [("Rows processed", n(best["rows"]), f"{pick_pct} % of customers"),
                  (f"Spark, {int(first['workers'])} → {int(best['workers'])} workers",
                   f"{first['total_sec']:.0f} s → {best['total_sec']:.0f} s",
                   f"×{best['speedup_vs_1_worker']:.2f} faster, whole workload"),
                  ("Peak memory (Spark)", f"{best['peak_memory_gb']:.1f} GB",
                   f"{int(best['workers'])} workers, Python + Java process")]
        if not pandas_row.empty:
            pr = pandas_row.iloc[0]
            faster = best["spark_3_stage_sec"] / pr["total_sec"] if pr["total_sec"] else float("nan")
            cards_.append(("pandas, same first 3 stages", f"{pr['total_sec']:.0f} s",
                           f"Spark {int(best['workers'])} workers: {best['spark_3_stage_sec']:.0f} s "
                           f"(pandas ×{faster:.1f} faster) · {pr['peak_memory_gb']:.1f} GB", "#9a9a93"))
        kpis(cards_)

    # Chart: the whole workload (Spark only) or the 3 stages both engines run (like-for-like with pandas)
    view = st.radio("Chart", ["Whole workload (Spark only, with FP-Growth)",
                              "First 3 stages: Spark vs pandas (like for like)"], horizontal=True, key="scal_view")
    like_for_like = view.startswith("First")
    import plotly.graph_objects as go
    from website.components.charts import SERIES, _style
    # One line per number of workers
    fig = go.Figure()
    y_col = "spark_3_stage_sec" if like_for_like else "total_sec"
    for i, w in enumerate(sorted(spark_df["workers"].unique())):
        d = spark_df[spark_df["workers"] == w].sort_values("data_pct")
        fig.add_trace(go.Scatter(x=d["data_pct"], y=d[y_col], mode="lines+markers", name=f"Spark, {w} worker(s)",
                                 line=dict(color=SERIES[[0, 2, 6][i % 3]], width=2), marker=dict(size=9)))
    # Dashed pandas line (only in the like-for-like view)
    pdf = sdf[sdf["engine"] != "Spark"].sort_values("data_pct")
    if like_for_like and not pdf.empty:
        fig.add_trace(go.Scatter(x=pdf["data_pct"], y=pdf["total_sec"], mode="lines+markers",
                                 name="pandas + scikit-learn (1 core)", line=dict(color="#9a9a93", width=2, dash="dash"),
                                 marker=dict(size=9)))
    _style(fig, height=360, legend=True,
           title="Clean + aggregate + K-Means: time vs data size" if like_for_like
           else "Whole workload (clean, aggregate, K-Means, FP-Growth): time vs data size")
    # legend under the chart, so it never covers the title on a narrow screen
    fig.update_layout(height=420, legend=dict(orientation="h", x=0, xanchor="left", y=-0.25, yanchor="top"),
                      margin=dict(b=110))
    fig.update_xaxes(title="% of customers", ticksuffix=" %")
    fig.update_yaxes(title="seconds", rangemode="tozero")   # start at 0 so the gaps are not exaggerated
    with st.container(border=True):
        st.plotly_chart(fig, use_container_width=True, config=CONFIG)

    # What the numbers say, written from the results (largest data size, 1 vs most workers)
    # 1 worker vs most workers on all customers
    full = spark_df[spark_df["data_pct"] == spark_df["data_pct"].max()].sort_values("workers")
    pand = pdf.set_index("data_pct")
    if len(full) >= 2 and not pand.empty:
        w1, wn = full.iloc[0], full.iloc[-1]
        # Speed-up of each stage
        stage_gain = {s: w1[f"{s}_sec"] / wn[f"{s}_sec"] for s in ("clean", "cluster", "rules") if wn[f"{s}_sec"]}
        # pandas peak memory for 25, 50 and 100 %
        mem = " → ".join(f"{g:.1f}" for g in pand["peak_memory_gb"])
        callout(
            f"<b>What this shows.</b> With {int(wn['workers'])} workers instead of 1, the whole workload on all "
            f"customers was ×{wn['speedup_vs_1_worker']:.2f} faster; cleaning gained the most "
            f"(×{stage_gain.get('clean', float('nan')):.1f}), FP-Growth less (×{stage_gain.get('rules', float('nan')):.1f}). "
            "The gain is far from ×4; a likely reason is that the Kaggle machine has only 4 cores, which the workers share with the "
            "Python driver and the operating system. "
            f"On this data pandas was faster for the stages it can run: the data still fits in the memory of one "
            f"machine, and Spark pays for planning, shuffles and moving data between Python and Java. Spark did not "
            f"use less memory either (peak {wn['peak_memory_gb']:.1f} GB with {int(wn['workers'])} workers; pandas {mem} GB for "
            "25 → 50 → 100 %). The difference is that pandas must fit in one machine, while the same Spark code can be "
            "given more machines (not tested here). Each configuration was run once. pandas and scikit-learn "
            "also have no FP-Growth: the rules stage needed Spark MLlib.", "info")

    # Table of every run
    show = sdf[["engine", "data_pct", "workers", "rows", "clean_sec", "analyse_sec", "cluster_sec", "rules_sec",
                "total_sec", "speedup_vs_1_worker", "peak_memory_gb"]]
    st.dataframe(show, hide_index=True, use_container_width=True, column_config={
        "engine": "Engine", "data_pct": st.column_config.NumberColumn("Data", format="%d %%"), "workers": "Workers",
        "rows": st.column_config.NumberColumn("Rows", format="%d"),
        "clean_sec": st.column_config.NumberColumn("Clean (s)", format="%.1f"),
        "analyse_sec": st.column_config.NumberColumn("Aggregate (s)", format="%.1f"),
        "cluster_sec": st.column_config.NumberColumn("K-Means (s)", format="%.1f"),
        "rules_sec": st.column_config.NumberColumn("FP-Growth (s)", format="%.1f"),
        "total_sec": st.column_config.NumberColumn("Total (s)", format="%.1f"),
        "speedup_vs_1_worker": st.column_config.NumberColumn("Speed-up vs 1 worker", format="×%.2f"),
        "peak_memory_gb": st.column_config.NumberColumn("Peak memory", format="%.2f GB")})
    st.caption(scal.get("note", ""))

# Help box
how_to_read(
    "- **Speed-up** = baseline time ÷ new time. 10× means ten times faster.\n"
    "- **Scalability**: with more workers the same data should take less time; the gain stops growing when the "
    "machine runs out of cores or when reading the files (not computing) becomes the slowest part.\n"
    "- **SortMergeJoin** shuffles both tables across the network; **BroadcastHashJoin** sends only the small one.\n"
    "- The middle version (Silver table, no tuning) separates the gain from better storage from the gain from the "
    "join strategy and AQE."
)
