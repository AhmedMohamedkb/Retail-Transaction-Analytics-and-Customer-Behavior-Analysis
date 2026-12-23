"""Spark speed: the same query four ways, and scalability with more data and more workers."""

import sys
from pathlib import Path
# Make the project modules importable when Streamlit runs this file
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from website.components.charts import ACCENT, SITE_COLORS, _style, plot_runtime_bars
from website.components.data_loader import metric
from website.components.ui import (tabs, answer, caption, chart, heading, n, notice, page_title, require, rows, simple_table,
                                   terms, text)

rep, scal = metric("spark_optimization_report.json"), metric("scalability_report.json")
if not require(rep, scal):
    st.stop()
t, env, size = rep.get("timings", {}), rep.get("computing_environment", {}), rep.get("dataset_scale", {})
page_title("Spark speed",
           f"<b>The same question, answered {t.get('speedup_cold_vs_baseline', 0):.0f} times faster.</b> How Spark got one query to run this fast, and what changes with more data and more workers.")

tune, scale = tabs(["A faster query", "More data, more workers"])

with tune:
    variants = rep.get("comparison_table", [])
    labels = ["Raw files", "Clean tables", "Optimised", "Optimised, in memory"]
    heading("One query, four ways", "Pieces and money per section for Sunday and Monday. Median of three runs.")
    if variants:
        chart(plot_runtime_bars(labels[:len(variants)], [float(v["median_runtime_sec"]) for v in variants]))
        check = rep.get("result_correctness", {})
        if check.get("exact_equivalence_verified"):
            caption(f"All four versions return the same {n(check.get('output_row_count'))} result rows.")
        else:
            notice("The versions did not return the same result.")
    heading("What made it faster")
    rows([("Clean tables", f"Reading typed Silver tables instead of raw text: {t.get('speedup_lakehouse_storage_only', 0):.1f} times faster."),
          ("Fewer folders", f"Data is stored by day of the week, so Spark opens 2 of 7 folders and reads {n(size.get('rows_in_window'))} lines "
                            f"instead of {n(size.get('bronze_rows'))} (partition pruning)."),
          ("Fewer columns", "Only the four columns the query needs are read (column pruning)."),
          ("A smarter join", "The small article table is sent to every worker, so the join does not move the large one (broadcast join)."),
          ("Plans that adapt", "Spark adjusts its plan while the query runs (adaptive query execution).")])

    def facts(plan: str) -> list:
        """The main steps of a physical plan, counted from its explain() text."""
        lines = plan.splitlines()
        return ["Raw text" if "/bronze/" in plan else "Clean tables" if "/silver/" in plan else "–",
                "Broadcast" if "BroadcastHashJoin" in plan else "Sort-merge" if "SortMergeJoin" in plan else "–",
                sum("Exchange " in ln and "BroadcastExchange" not in ln for ln in lines),
                sum(bool(re.search(r"\bSort \[", ln)) for ln in lines),
                "Yes" if any(re.search(r"PartitionFilters: \[[^\]]+\]", ln) for ln in lines) else "No",
                "On" if "AdaptiveSparkPlan" in plan else "Off"]

    plans = rep.get("physical_plans", {})
    keys = ["baseline_physical_plan", "silver_unoptimized_physical_plan", "optimized_physical_plan"]
    if all(plans.get(k) for k in keys):
        cols = [facts(plans[k]) for k in keys]
        heading("What Spark really did", "Counted from the query plans that Spark printed.")
        simple_table(["", *labels[:3]], [[name, *[c[i] for c in cols]] for i, name in enumerate(
            ["Reads", "Join", "Times data moves between workers", "Sorts", "Skips folders", "Adaptive plan"])])
    caption(f"Spark {env.get('spark_version', '–')} on one machine with {env.get('default_parallelism', '–')} cores.")

with scale:
    df = pd.DataFrame(scal.get("results", []))
    spark, pand = df[df["engine"] == "Spark"], df[df["engine"] != "Spark"].sort_values("data_pct")
    full = spark[spark["data_pct"] == spark["data_pct"].max()].sort_values("workers")
    one, best = full.iloc[0], full.iloc[-1]
    lines = [f"With {int(best.workers)} workers instead of 1, the whole job on all customers took <b>{best.total_sec / 60:.0f} minutes "
             f"instead of {one.total_sec / 60:.0f}</b>."]
    if not pand.empty:
        said = []
        for r in pand.itertuples():
            s = spark[(spark["data_pct"] == r.data_pct)].sort_values("workers").iloc[-1].spark_3_stage_sec
            said.append((r.data_pct, "Spark" if s < r.total_sec else "pandas", s, r.total_sec))
        small, large = said[0], said[-1]
        lines.append(f"On {small[0]}% of the data {small[1]} was faster ({small[3]:.0f} s for pandas, {small[2]:.0f} s for Spark). "
                     f"On all of it {large[1]} was faster ({large[3]:.0f} s for pandas, {large[2]:.0f} s for Spark).")
    answer(lines)

    view = st.segmented_control("Show", ["Spark, whole job", "Spark and pandas, shared steps"], default="Spark, whole job") or "Spark, whole job"
    shared = view != "Spark, whole job"
    heading("Time as the data grows", "Cleaning, summarising and K-Means: the steps both can run." if shared
            else "Cleaning, summarising, K-Means and FP-Growth.")
    fig = go.Figure()
    for w, color in zip(sorted(spark["workers"].unique()), ("#b4c3da", "#7391bd", ACCENT)):
        d = spark[spark["workers"] == w].sort_values("data_pct")
        fig.add_trace(go.Scatter(x=d["data_pct"], y=d["spark_3_stage_sec" if shared else "total_sec"], mode="lines+markers",
                                 name=f"Spark, {w} worker{'s' if w > 1 else ''}", line=dict(color=color, width=2.5), marker=dict(size=9),
                                 hovertemplate="%{x}% of customers<br>%{y:.0f} seconds<extra>%{fullData.name}</extra>"))
    if shared:
        fig.add_trace(go.Scatter(x=pand["data_pct"], y=pand["total_sec"], mode="lines+markers", name="pandas, 1 core",
                                 line=dict(color=SITE_COLORS["rfm"], width=2.5, dash="dash"), marker=dict(size=9),
                                 hovertemplate="%{x}% of customers<br>%{y:.0f} seconds<extra>pandas</extra>"))
    _style(fig, height=400, legend=True)
    fig.update_xaxes(tickvals=sorted(df["data_pct"].unique()), ticktext=[f"{v}%" for v in sorted(df["data_pct"].unique())], title_text="Share of customers")
    fig.update_yaxes(rangemode="tozero", ticksuffix=" s")
    fig.update_layout(margin=dict(t=50))
    chart(fig)
    text("Four workers are not four times faster, probably because they share the machine's 4 cores with everything else that runs. pandas and scikit-learn have no FP-Growth, so the rules step needed Spark. The same code could use more machines, but we did not test that.")
    heading("Every run")
    f = lambda v: "–" if pd.isna(v) else f"{v:,.0f}"
    simple_table(["Engine", "Data", "Workers", "Clean", "Summarise", "K-Means", "FP-Growth", "Total", "Speed-up", "Peak memory"],
                 [[r.engine.split(" (")[0], f"{r.data_pct}%", r.workers, f(r.clean_sec), f(r.analyse_sec), f(r.cluster_sec), f(r.rules_sec),
                   f(r.total_sec), "–" if pd.isna(r.speedup_vs_1_worker) else f"{r.speedup_vs_1_worker:.2f}×", f"{r.peak_memory_gb:.1f} GB"]
                  for r in df.itertuples()])
    caption("Times in seconds. Speed-up compares with one Spark worker on the same data. Each setting was run once.")

terms("""
- **Worker**: one Spark thread. All workers here share one computer.
- **Median**: the middle one of the three run times.
- **Join**: matching purchases with article details. A sort-merge join moves both tables; a broadcast join copies only the small one.
""")
