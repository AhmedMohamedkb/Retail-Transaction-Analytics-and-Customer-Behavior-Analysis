"""Plotly chart builders with one consistent, quiet style.

Rules: one color per series in a fixed order (never cycled), thin marks, hairline grid,
no dual axes (two measures -> two charts), a legend only when there are 2+ series.
The four rule methods always keep the same colors: global = blue, RFM = orange, taste = purple, hybrid = green.
"""

import math
import re
from typing import Dict, List, Optional, Sequence

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from website.components.ui import section_name

# Series colours in a fixed order
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
# The four methods always appear in this order and with these names
METHOD_ORDER = ("global", "rfm", "taste", "hybrid")
METHOD_NAMES = {"global": "Global (baseline)", "rfm": "RFM segments", "taste": "Taste segments (proposed)",
                "hybrid": "Hybrid: taste + global"}
# The six largest H&M sections on the taste groups chart (the rest = other): denim, yellow, teal, leather, light blue, rust
SITE_GROUPS = ["#274472", "#e0a800", "#4f9da6", "#a9672f", "#7391bd", "#c2502e"]
# Text colours, font, and no Plotly toolbar
INK, INK_2, MUTED, GRID, AXIS = "#16243f", "#56617a", "#7b8599", "#e6e9ef", "#c1c8d4"
FONT = "'Source Sans', 'Source Sans 3', system-ui, -apple-system, 'Segoe UI', sans-serif"
# Colours of the website: denim blue for our own result and single-series charts, grey for the baseline
ACCENT, BASELINE, POPULAR = "#274472", "#98a2b3", "#d3d8e0"
SITE_COLORS = {"global": BASELINE, "rfm": "#e08a2e", "taste": "#4f9da6", "hybrid": ACCENT}
SITE_NAMES = {"global": "One list for everyone", "rfm": "By value (RFM)", "taste": "By taste",
              "hybrid": "Taste, then everyone"}
SEQ_SITE = [[0, "#edf1f7"], [0.5, "#8aa3c8"], [1, "#1d3559"]]


def _style(fig: go.Figure, height: int = 340, title: Optional[str] = None, legend: bool = False) -> go.Figure:
    """Common look of every chart: fonts, margins, transparent background, light grid."""
    # Size, title, fonts, transparent background, legend at the top
    fig.update_layout(
        height=height,
        title=dict(text=title, font=dict(size=17, color=INK, family=FONT, weight=600), x=0, xanchor="left", y=0.97) if title else None,
        font=dict(family=FONT, size=14, color=INK_2),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=4, r=12, t=52 if title else 12, b=4),
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, title=None, font=dict(size=14)),
        hoverlabel=dict(bgcolor="white", bordercolor=AXIS, font=dict(family=FONT, color=INK)),
        bargap=0.32,
        bargroupgap=0.1,
    )
    # No vertical grid lines; light horizontal grid lines
    fig.update_xaxes(showgrid=False, linecolor=AXIS, ticks="", zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=GRID, gridwidth=1, showline=False, zeroline=False, automargin=True, ticklabelstandoff=8)
    return fig


def color_for_segments(names: Sequence[str]) -> Dict[str, str]:
    """Stable color per RFM segment (sorted by name), skipping the four method colors."""
    # Colours not used by the four methods
    palette = ["#98a2b3", "#4f9da6", "#e08a2e", ACCENT, "#8c6d46", "#c0428f", "#5b7fb0", "#d9a400"]
    return {name: palette[i % len(palette)] for i, name in enumerate(sorted(set(map(str, names))))}


# ---------------------------------------------------------------------------
# Generic
# ---------------------------------------------------------------------------
def ranked_bars(df: pd.DataFrame, label_col: str, value_col: str, title: Optional[str],
                value_format: str = ",.0f", top_n: int = 10, color: str = ACCENT,
                keep_order: bool = False) -> go.Figure:
    """Horizontal bars, biggest at the top (or in the given order if keep_order)."""
    # Keep the top N rows; reverse them so the biggest bar is at the top
    d = df if df.empty else (df.head(top_n) if keep_order else df.nlargest(top_n, value_col)).iloc[::-1]
    # Horizontal bars with a hover label
    fig = go.Figure(go.Bar(
        x=d[value_col], y=d[label_col].astype(str), orientation="h", marker=dict(color=color, cornerradius=2),
        hovertemplate="%{y}<br>%{x:" + value_format + "}<extra></extra>",
    ))
    # Height grows with the number of bars
    _style(fig, height=max(250, 32 * len(d) + 70), title=title)
    fig.update_xaxes(showgrid=True, gridcolor=GRID, tickformat=value_format)
    fig.update_yaxes(showgrid=False, automargin=True)
    return fig


def line_over_time(df: pd.DataFrame, x: str, y: str, title: Optional[str], y_format: str = ",.0f",
                   color: str = ACCENT) -> go.Figure:
    """Line chart of y over x."""
    # Line with a light fill under it
    fig = go.Figure(go.Scatter(
        x=df[x], y=df[y], mode="lines", line=dict(color=color, width=2),
        fill="tozeroy", fillcolor="rgba(39,68,114,0.10)",
        hovertemplate="%{x}<br>%{y:" + y_format + "}<extra></extra>",
    ))
    _style(fig, height=280, title=title)
    fig.update_yaxes(tickformat=y_format, rangemode="tozero")
    fig.update_layout(hovermode="x")
    return fig


def funnel(stages: List[str], values: List[float], title: Optional[str]) -> go.Figure:
    """Funnel chart: how many rows are left after each step."""
    # One bar per step, with the value written next to it
    fig = go.Figure(go.Bar(
        x=values, y=stages, orientation="h", marker=dict(color=ACCENT, cornerradius=2),
        text=[f"{v / 1e6:.2f}M" if v >= 1e6 else f"{v:,.0f}" for v in values], textposition="outside",
        cliponaxis=False, hovertemplate="%{y}: %{x:,.0f}<extra></extra>",
    ))
    _style(fig, height=220, title=title)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=True, gridcolor=GRID, tickformat=".2s", range=[0, max(values + [1]) * 1.25])
    return fig


# ---------------------------------------------------------------------------
# Segmentation
# ---------------------------------------------------------------------------
def plot_kmeans_k_sweep(metrics_df: Optional[pd.DataFrame], selected_k: Optional[int] = None) -> go.Figure:
    """Silhouette (higher = better) and Davies-Bouldin (lower = better) side by side; orange dot = chosen K."""
    # Two charts side by side
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12,
                        subplot_titles=("Silhouette (higher is better)", "Davies–Bouldin (lower is better)"))
    if metrics_df is None or metrics_df.empty:
        return _style(fig)
    # One line per score, plus a big orange dot on the chosen K
    d = metrics_df.sort_values("k")
    for col, name, c in (("silhouette_score", "Silhouette", 1), ("davies_bouldin_index", "Davies–Bouldin", 2)):
        fig.add_trace(go.Scatter(
            x=d["k"], y=d[col], mode="lines+markers", line=dict(color=ACCENT, width=2),
            marker=dict(size=8, color=ACCENT), showlegend=False,
            hovertemplate="K = %{x}<br>" + name + " = %{y:.3f}<extra></extra>",
        ), row=1, col=c)
        if selected_k is not None and selected_k in set(d["k"]):
            sel = d[d["k"] == selected_k]
            fig.add_trace(go.Scatter(
                x=sel["k"], y=sel[col], mode="markers", showlegend=False,
                marker=dict(size=15, color=SITE_COLORS["rfm"], line=dict(color="white", width=2)),
                hovertemplate="Chosen K = %{x}<extra></extra>",
            ), row=1, col=c)
    _style(fig, height=320)
    fig.update_layout(margin=dict(t=40))
    fig.update_xaxes(dtick=1, title_text="Number of segments (K)", title_font=dict(size=14))
    for ann in fig.layout.annotations:
        ann.font = dict(size=15, color=INK, family=FONT)
    return fig


def plot_segment_rfm(profiles: pd.DataFrame, colors: Dict[str, str]) -> go.Figure:
    """Small multiples: average Recency, Frequency, Monetary per segment."""
    # Three small bar charts: R, F and M
    p = profiles.sort_values("segment_id")
    fig = make_subplots(rows=1, cols=3, horizontal_spacing=0.07, subplot_titles=(
        "R: days since last basket", "F: baskets", "M: money spent"))
    for c, (col, fmt) in enumerate((("avg_recency", ".0f"), ("avg_frequency", ".2f"), ("avg_monetary", ".3f")), start=1):
        fig.add_trace(go.Bar(
            x=p["short_name"], y=p[col], marker=dict(color=[colors[s] for s in p["segment_name"]], cornerradius=2),
            text=[f"{v:{fmt}}" for v in p[col]], textposition="outside", cliponaxis=False, showlegend=False,
            hovertemplate="%{x}<br>%{y:" + fmt + "}<extra></extra>",
        ), row=1, col=c)
    _style(fig, height=270)
    fig.update_layout(margin=dict(t=40, b=8))
    fig.update_xaxes(showticklabels=False)  # colors match the segment cards and the legend above
    fig.update_yaxes(showticklabels=False, showgrid=False)
    for ann in fig.layout.annotations:
        ann.font = dict(size=15, color=INK, family=FONT)
    return fig


def plot_segment_share(profiles: pd.DataFrame, colors: Dict[str, str]) -> go.Figure:
    """Share of customers vs share of money spent per segment (one stacked bar each)."""
    # Total spend of all segments, to turn spend into shares
    p = profiles.sort_values("segment_id")
    total_value = p["total_segment_recorded_value"].sum() or 1
    fig = go.Figure()
    # One coloured piece per segment in both bars
    for r in p.itertuples(index=False):
        fig.add_trace(go.Bar(
            y=["Customers", "Money spent"], x=[r.customer_share_pct, 100 * r.total_segment_recorded_value / total_value],
            orientation="h", name=r.short_name, marker=dict(color=colors[r.segment_name], line=dict(color="white", width=2)),
            text=[f"{r.customer_share_pct:.0f}%", f"{100 * r.total_segment_recorded_value / total_value:.0f}%"],
            textposition="inside", insidetextanchor="middle", insidetextfont=dict(color="white"),
            hovertemplate=r.segment_name + "<br>%{y}: %{x:.1f}%<extra></extra>",
        ))
    _style(fig, height=200, legend=True)
    fig.update_layout(barmode="stack", legend=dict(orientation="h", traceorder="normal", y=1.05))
    fig.update_xaxes(ticksuffix="%", range=[0, 100], showgrid=False)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


# ---------------------------------------------------------------------------
# Association rules
# ---------------------------------------------------------------------------
def plot_rules_scatter(rules: pd.DataFrame) -> go.Figure:
    """Each dot = one rule. Right = more common, up = more reliable, bigger = stronger lift."""
    fig = go.Figure()
    if rules is None or rules.empty:
        return _style(fig)
    # Dot size grows with lift (between 8 and 28 pixels)
    size = (rules["lift"].clip(lower=1).pow(0.5) * 6).clip(8, 28)
    label = rules["rule_text"] if "rule_text" in rules.columns else rules["rule_key"]
    fig.add_trace(go.Scatter(
        x=rules["support"] * 100, y=rules["confidence"] * 100, mode="markers",
        marker=dict(size=size, color=ACCENT, opacity=0.7, line=dict(color="white", width=1.5)),
        text=label, customdata=rules["lift"],
        hovertemplate="%{text}<br>Support %{x:.3f}% · Confidence %{y:.1f}% · Lift %{customdata:.1f}×<extra></extra>",
    ))
    _style(fig, height=360, title="Each dot is a rule, bigger means higher lift")
    fig.update_xaxes(title_text="Support (% of baskets)", showgrid=True, gridcolor=GRID, type="log")
    fig.update_yaxes(title_text="Confidence (%)")
    return fig


def plot_rule_network_graph(rules: pd.DataFrame, top_n: int = 15) -> go.Figure:
    """Items as dots on a circle, one line per rule (top rules)."""
    fig = go.Figure()
    if rules is None or rules.empty:
        return _style(fig)
    # Use the readable names when they exist
    top = rules.head(top_n)
    a_col = "antecedent_text" if "antecedent_text" in top.columns else "antecedent_str"
    c_col = "consequent_text" if "consequent_text" in top.columns else "consequent_str"
    # Every item once, placed on a circle
    nodes = list(dict.fromkeys(list(top[a_col].astype(str)) + list(top[c_col].astype(str))))
    pos = {nd: (math.cos(2 * math.pi * i / len(nodes)), math.sin(2 * math.pi * i / len(nodes))) for i, nd in enumerate(nodes)}
    # One line per rule (None breaks the line between rules)
    ex, ey = [], []
    for r in top.itertuples(index=False):
        a, c = str(getattr(r, a_col)), str(getattr(r, c_col))
        ex += [pos[a][0], pos[c][0], None]
        ey += [pos[a][1], pos[c][1], None]
    # Draw the lines, then the dots on top
    fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", line=dict(color=AXIS, width=1.5), hoverinfo="skip"))
    fig.add_trace(go.Scatter(
        x=[pos[nd][0] for nd in nodes], y=[pos[nd][1] for nd in nodes], mode="markers",
        marker=dict(size=14, color=ACCENT, line=dict(color="white", width=2)),
        text=nodes, hovertemplate="%{text}<extra></extra>",
    ))
    _style(fig, height=360, title=f"The {len(top)} strongest links (hover a dot)")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False, scaleanchor="x")
    return fig


# ---------------------------------------------------------------------------
# Experiment
# ---------------------------------------------------------------------------
def plot_methods(labels: List[str], values: Dict[str, List[float]], title: Optional[str], suffix: str = "%",
                 height: int = 360) -> go.Figure:
    """Grouped bars, one color per method, same unit for every group."""
    fig = go.Figure()
    # One group of bars per measure, one bar per method
    for m in METHOD_ORDER:
        if m not in values:
            continue
        vals = values[m]
        fig.add_trace(go.Bar(
            x=labels, y=vals, name=SITE_NAMES[m], marker=dict(color=SITE_COLORS[m], cornerradius=2),
            text=[f"{v:.0f}" for v in vals], textposition="outside", cliponaxis=False,
            textfont=dict(size=11, color=INK_2),
            hovertemplate=SITE_NAMES[m] + "<br>%{x}: %{y:.2f}" + suffix + "<extra></extra>",
        ))
    _style(fig, height=height, title=title, legend=False)
    fig.update_layout(barmode="group", uniformtext=dict(minsize=10, mode="show"))
    # Leave room above the highest bar for its label
    top = max([max(v) for v in values.values() if v] + [1])
    fig.update_yaxes(ticksuffix=suffix, range=[0, top * 1.18])
    return fig


def plot_hits(popular: float, hits: Dict[str, float], skip: Sequence[str] = ()) -> go.Figure:
    """Hit@5 of the best-sellers reference and of each method, as labelled bars (our method in green)."""
    items = [("Best sellers", popular, POPULAR)] + [(SITE_NAMES[m], hits[m], SITE_COLORS[m]) for m in METHOD_ORDER if m not in skip]
    fig = go.Figure(go.Bar(
        x=[v for _, v, _ in items], y=[k for k, _, _ in items], orientation="h",
        marker=dict(color=[c for *_, c in items], cornerradius=2), text=[f"{v:.2f}%" for _, v, _ in items],
        textposition="outside", cliponaxis=False, textfont=dict(size=15, color=INK),
        hovertemplate="%{y}<br>%{x:.2f}%<extra></extra>",
    ))
    _style(fig, height=50 + 46 * len(items))
    fig.update_yaxes(autorange="reversed", showgrid=False, automargin=True, tickfont=dict(size=15, color=INK))
    fig.update_xaxes(visible=False, range=[0, max(v for _, v, _ in items) * 1.2])
    return fig


def plot_tuning(grid: pd.DataFrame, chosen: Dict[str, float], level_label: Optional[str]) -> go.Figure:
    """Validation Hit@5 (each customer's last training order) for each min_support; best confidence/shrinkage per point.
    Big dot = chosen."""
    fig = go.Figure()
    # Supports from high to low, shown as text on the x axis
    order = sorted(grid["min_support"].unique(), reverse=True)
    label = {s: f"{s:g}" for s in order}
    # One line per method: the best Hit@5 for each support value
    for m in ("global", "rfm", "taste"):
        d = grid[grid["method"] == m]
        if d.empty:
            continue
        best = d.sort_values("hit_rate_at_5_pct", ascending=False).groupby("min_support", as_index=False).first()
        best = best.sort_values("min_support", ascending=False)
        best["x"] = best["min_support"].map(label)
        extra = best["shrinkage_m"] if "shrinkage_m" in best.columns else 0
        fig.add_trace(go.Scatter(
            x=best["x"], y=best["hit_rate_at_5_pct"], mode="lines+markers", name=SITE_NAMES[m],
            line=dict(color=SITE_COLORS[m], width=2), marker=dict(size=8, color=SITE_COLORS[m]),
            customdata=best[["rules_count", "min_confidence"]].assign(m=extra),
            hovertemplate=SITE_NAMES[m] + "<br>min support %{x}<br>Hit@5 %{y:.2f}%<br>%{customdata[0]:,} rules, "
                          "min confidence %{customdata[1]}, shrinkage m = %{customdata[2]}<extra></extra>",
        ))
        # Big dot on the setting that was chosen
        if m in chosen:
            ch = best[best["min_support"] == chosen[m]]
            fig.add_trace(go.Scatter(
                x=ch["x"], y=ch["hit_rate_at_5_pct"], mode="markers", showlegend=False,
                marker=dict(size=16, color=SITE_COLORS[m], line=dict(color="white", width=3)),
                hovertemplate="chosen setting<extra></extra>",
            ))
    _style(fig, height=320, title=f"{level_label}: Hit@5 on the validation baskets" if level_label else None, legend=True)
    fig.update_layout(legend=dict(y=1.02), margin=dict(t=74))
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=[label[s] for s in order],
                     title_text="Minimum support (lower limits to the right)", title_font=dict(size=14))
    fig.update_yaxes(ticksuffix="%", rangemode="tozero")
    return fig


def share_col(group: str) -> str:
    """Column name of a section share, e.g. 'Baby Sizes 50-98' -> 'share_baby_sizes_50_98'."""
    return "share_" + re.sub(r"[^a-z0-9]+", "_", group.lower()).strip("_")   # same as src/models/taste_groups.py


def plot_taste_mix(profiles: pd.DataFrame, groups: Sequence[str], top: int = 6) -> go.Figure:
    """One bar per taste segment: share of its items from each of the top sections (the rest = other)."""
    # Largest segment at the top
    p = profiles.sort_values("customer_count", ascending=True).copy()
    # Departments ranked by their share over all customers
    cols = [g for g in groups if share_col(g) in p.columns]
    weight = p["customer_count"] / max(p["customer_count"].sum(), 1)
    ranked = sorted(cols, key=lambda g: -(p[share_col(g)] * weight).sum())
    shown = ranked[:top]
    # Everything outside the top departments becomes 'other'
    p["_other"] = p[[share_col(g) for g in ranked[top:]]].sum(axis=1) if len(ranked) > top else 0.0
    fig = go.Figure()
    # One coloured piece per department in every bar
    for i, g in enumerate(shown + ["other"]):
        vals = (p["_other"] if g == "other" else p[share_col(g)]) * 100
        fig.add_trace(go.Bar(
            y=p["short_name"], x=vals, orientation="h", name=section_name(g),
            marker=dict(color=POPULAR if g == "other" else SITE_GROUPS[i], line=dict(color="white", width=2)),
            text=[f"{v:.0f}%" if v >= 8 else "" for v in vals], textposition="inside",
            insidetextanchor="middle",
            hovertemplate="%{y}<br>" + section_name(g) + ": %{x:.1f}% of items<extra></extra>",
        ))
    _style(fig, height=120 + 44 * len(p), title=None,
           legend=True)
    fig.update_layout(barmode="stack", legend=dict(orientation="h", traceorder="normal", y=1.02), margin=dict(t=86))
    fig.update_xaxes(ticksuffix="%", range=[0, 100], showgrid=False)
    fig.update_yaxes(showgrid=False, automargin=True)
    return fig


def heatmap(df: pd.DataFrame, x: str, y: str, z: str, title: Optional[str], y_labels: Optional[Dict[int, str]] = None,
            x_title: str = "Month") -> go.Figure:
    """Sequential one-hue heatmap (e.g. baskets per day of week x month)."""
    # Turn the long table into a grid (rows = y, columns = x)
    pv = df.pivot_table(index=y, columns=x, values=z, aggfunc="sum").sort_index()
    fig = go.Figure(go.Heatmap(
        z=pv.values, x=[str(c) for c in pv.columns], y=[(y_labels or {}).get(i, str(i)) for i in pv.index],
        colorscale=SEQ_SITE, xgap=2, ygap=2, colorbar=dict(thickness=10, outlinewidth=0),
        hovertemplate="%{y}, %{x}<br>%{z:,} " + z + "<extra></extra>",
    ))
    _style(fig, height=320, title=title)
    fig.update_xaxes(title_text=x_title, showgrid=False, type="category")
    fig.update_yaxes(showgrid=False, autorange="reversed")
    return fig


def columns(df: pd.DataFrame, x: str, y: str, title: Optional[str], x_title: str = "", value_format: str = ",.0f",
            color: str = ACCENT, suffix: str = "") -> go.Figure:
    """Vertical bars in the order of x (for distributions)."""
    # Bars in the order of x
    d = df.sort_values(x)
    fig = go.Figure(go.Bar(
        x=d[x].astype(str), y=d[y], marker=dict(color=color, cornerradius=2),
        hovertemplate=f"{x_title or x} %{{x}}<br>%{{y:{value_format}}}{suffix}<extra></extra>",
    ))
    _style(fig, height=280, title=title)
    fig.update_layout(bargap=0.15)
    fig.update_xaxes(title_text=x_title, title_font=dict(size=14), type="category")
    fig.update_yaxes(tickformat=value_format, ticksuffix=suffix)
    return fig

def plot_runtime_bars(variants: List[str], seconds: List[float]) -> go.Figure:
    """Bar chart of the run time of each query version."""
    # The baseline is grey, the other versions blue
    colors = [BASELINE] + [ACCENT] * (len(variants) - 1)
    fig = go.Figure(go.Bar(
        x=seconds, y=variants, orientation="h", marker=dict(color=colors, cornerradius=2),
        text=[f"{s:.2f} s" for s in seconds], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}<br>%{x:.3f} seconds<extra></extra>",
    ))
    _style(fig, height=70 + 58 * len(variants), title=None)
    fig.update_yaxes(autorange="reversed", showgrid=False, automargin=True)
    fig.update_xaxes(showgrid=True, gridcolor=GRID, ticksuffix=" s", range=[0, max(seconds + [0.001]) * 1.18])
    return fig
