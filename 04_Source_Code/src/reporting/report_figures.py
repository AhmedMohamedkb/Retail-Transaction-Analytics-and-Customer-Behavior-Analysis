"""Figures for the IEEE report, drawn from the results in 03_Results.

Every figure is sized for one column of the paper (3.4 inches wide) and saved at 300 dpi, so the text in it stays
readable when printed. The colours of the methods are the same as on the website.
"""

from pathlib import Path
from typing import Dict, List, Optional

import matplotlib
matplotlib.use("Agg")                     # draw to files, no window
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from matplotlib.patches import FancyBboxPatch
import numpy as np
import pandas as pd

from website.components.charts import ACCENT, METHOD_NAMES, METHOD_ORDER, POPULAR, SITE_COLORS, SITE_GROUPS

INK, INK_2, GRID, AXIS = "#0b0b0b", "#4a4a46", "#ebebe6", "#c9c8bf"
ORANGE = SITE_COLORS["rfm"]
# The six sections keep their colour from the website
SECTIONS = dict(zip(("Ladieswear", "Divided", "Lingeries/Tights", "Menswear", "Ladies Accessories", "Sport"), SITE_GROUPS))
WIDTH = 3.4                               # inches: one column of the IEEE layout
plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 7,
    "axes.titlesize": 7.5, "axes.labelsize": 7, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
    "legend.fontsize": 6.5, "axes.edgecolor": AXIS, "axes.labelcolor": INK_2, "xtick.color": INK_2,
    "ytick.color": INK_2, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True, "axes.titleweight": "bold",
    "lines.linewidth": 1.4, "savefig.dpi": 300,
})


def _save(fig, path: Path) -> Path:
    """Save a figure tightly cropped (legends outside the axes are kept) and close it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------------------------------------------------
# EDA
# ---------------------------------------------------------------------------------------------------------------------
def eda_baskets(baskets: pd.DataFrame, by_month: pd.DataFrame, out: Path) -> Path:
    """Two panels: how many articles a basket has, and how many baskets were bought each month."""
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(WIDTH, 3.0))
    b = baskets.sort_values("basket_size")
    total = b["orders"].sum()
    a1.bar(b["basket_size"], b["orders"] / 1e6, color=ACCENT, width=0.8)
    a1.set_xlabel("Articles in the basket (30 = 30 or more)")
    a1.set_ylabel("Baskets (millions)")
    a1.set_title(f"(a) Basket size distribution (all {total / 1e6:.2f} M baskets)")
    a1.grid(axis="x", visible=False)
    m = by_month.sort_values("order_month")
    a2.plot(range(len(m)), m["baskets"] / 1e3, color=ORANGE, marker="o", ms=2)
    ticks = list(range(0, len(m), 3))
    a2.set_xticks(ticks, [m["order_month"].iloc[i] for i in ticks], rotation=45, ha="right")
    a2.set_ylabel("Baskets (thousands)")
    a2.set_title("(b) Baskets per month (seasons and sales periods)")
    fig.tight_layout(h_pad=1.2)
    return _save(fig, out / "fig_eda_baskets.png")


NICE = {"orders": "Baskets", "items": "Pieces bought", "avg_basket_items": "Avg basket size",
        "distinct_products": "Different articles", "reorder_rate_pct": "Bought-again rate",
        "online_share_pct": "Online share", "total_spend": "Money spent",
        "avg_days_between_orders": "Days between baskets", "customer_age": "Age"}


def eda_correlations(corr: pd.DataFrame, out: Path) -> Path:
    """Pearson correlations between the customer features: each pair once, strong colour = strong relation."""
    c = corr[corr["level"] == "customer"]
    feats = list(dict.fromkeys(list(c["feature_a"]) + list(c["feature_b"])))
    k = len(feats)
    m = np.full((k, k), np.nan)
    for r in c.itertuples(index=False):
        i, j = feats.index(r.feature_a), feats.index(r.feature_b)
        m[max(i, j), min(i, j)] = r.pearson                  # lower triangle only, without the diagonal of ones
    fig, ax = plt.subplots(figsize=(WIDTH, 3.1))
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("div", [ORANGE, "#f4f5f8", ACCENT])
    grid = np.ma.masked_invalid(m[1:, :-1])                  # rows 2..k against columns 1..k-1
    im = ax.imshow(grid, cmap=cmap, vmin=-1, vmax=1, aspect="auto")
    for i in range(k - 1):
        for j in range(i + 1):
            v = grid[i, j]
            ax.text(j, i, f"{v:.2f}".replace("-", "\u2212"), ha="center", va="center", fontsize=5.6,
                    fontweight="bold" if abs(v) >= 0.5 else "normal", color="white" if abs(v) >= 0.75 else INK)
    ax.set_xticks(np.arange(-0.5, k - 1), minor=True)        # white lines between the cells
    ax.set_yticks(np.arange(-0.5, k - 1), minor=True)
    ax.grid(False)
    ax.grid(which="minor", color="white", linewidth=1.6)
    names = [NICE.get(f, f) for f in feats]
    ax.set_xticks(range(k - 1), names[:-1], rotation=40, ha="right", rotation_mode="anchor")
    ax.set_yticks(range(k - 1), names[1:])
    ax.tick_params(which="both", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    box = ax.inset_axes([0.56, 0.90, 0.42, 0.045])           # small colour key in the empty corner
    cb = fig.colorbar(im, cax=box, orientation="horizontal", ticks=[-1, 0, 1])
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=6.5, length=0, pad=2)
    cb.ax.set_xticklabels(["\u22121", "0", "+1"])
    cb.ax.set_title("Pearson correlation (r)", fontsize=6.5, fontweight="normal", color=INK_2, pad=3)
    return _save(fig, out / "fig_eda_correlations.png")


# ---------------------------------------------------------------------------------------------------------------------
# Architecture
# ---------------------------------------------------------------------------------------------------------------------
def architecture(out: Path) -> Path:
    """The pipeline from the raw files to the website, top to bottom, with the tool used at each stage."""
    steps = [   # (stage, what happens, tool, box colour)
        ("1. Ingestion", "3 CSV files + 105,100 photos from the Kaggle input (34.29 GB)", "Spark CSV / image",
         "#edf1f7"),
        ("2. Storage: Bronze", "an exact text copy of every row", "Delta Lake", "#edf1f7"),
        ("3. Preprocessing: Silver", "typed, checked, merged, joined; photos checked", "Spark DataFrames",
         "#edf1f7"),
        ("4. Analytics: Gold", "EDA statistics and retail summary tables", "Spark SQL", "#edf1f7"),
        ("5. Models", "K-Means segments (RFM, taste); FP-Growth rules", "Spark MLlib", "#edf1f7"),
        ("6. Evaluation", "tune on validation baskets, test once on last baskets", "Spark + Python", "#edf1f7"),
        ("7. Visualisation", "website and this report", "Streamlit, Plotly", "#edf1f7"),
    ]
    h, gap = 0.78, 0.32                                   # box height and space for the arrow between boxes
    step = h + gap
    fig, ax = plt.subplots(figsize=(WIDTH, 3.05))
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.05, len(steps) * step - gap + 0.05)
    ax.axis("off")
    for i, (stage, what, tool, color) in enumerate(steps):
        y = (len(steps) - 1 - i) * step                   # first step at the top
        ax.add_patch(FancyBboxPatch((0.1, y), 9.8, h, boxstyle="round,pad=0.0,rounding_size=0.12",
                                    fc=color, ec="#8a8a85", lw=0.7))
        ax.text(0.35, y + h * 0.68, stage, ha="left", va="center", fontsize=7, fontweight="bold", color=INK)
        ax.text(9.65, y + h * 0.68, tool, ha="right", va="center", fontsize=6.6, color=INK, style="italic")
        ax.text(0.35, y + h * 0.27, what, ha="left", va="center", fontsize=6.4, color=INK_2)
        if i < len(steps) - 1:                            # arrow down to the next stage
            ax.annotate("", xy=(5.0, y - gap + 0.02), xytext=(5.0, y - 0.02),
                        arrowprops=dict(arrowstyle="-|>", color="#6b6b66", lw=0.8, mutation_scale=7))
    return _save(fig, out / "fig_architecture.png")


# ---------------------------------------------------------------------------------------------------------------------
# Scalability
# ---------------------------------------------------------------------------------------------------------------------
def scalability(df: pd.DataFrame, out: Path) -> Path:
    """Time vs data size: (a) the whole Spark workload by workers; (b) the 3 shared stages, Spark vs pandas."""
    spark = df[df["engine"] == "Spark"]
    pand = df[df["engine"] != "Spark"].sort_values("data_pct")
    colors = {1: "#b4c3da", 2: "#7391bd", 4: ACCENT}
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(WIDTH, 3.9))
    for w, d in spark.groupby("workers"):
        d = d.sort_values("data_pct")
        a1.plot(d["data_pct"], d["total_sec"] / 60, marker="o", ms=3, color=colors.get(w), label=f"Spark, {w} worker{'s' if w > 1 else ''}")
        a2.plot(d["data_pct"], d["spark_3_stage_sec"], marker="o", ms=3, color=colors.get(w),
                label=f"Spark, {w} worker{'s' if w > 1 else ''}")
    a2.plot(pand["data_pct"], pand["total_sec"], marker="s", ms=3, color=ORANGE, ls="--",
            label="pandas + scikit-learn (1 core)")
    a1.set_title("(a) Whole workload: clean, aggregate, K-Means, FP-Growth")
    a1.set_ylabel("Time (minutes)")
    a2.set_title("(b) First three stages only (like for like with pandas)")
    a2.set_ylabel("Time (seconds)")
    full_rows = df.loc[df["data_pct"] == df["data_pct"].max(), "rows"].max()
    for ax in (a1, a2):
        ax.set_xticks([25, 50, 100], ["25%", "50%", "100%"])
        ax.set_xlabel(f"Share of customers (100% = {full_rows / 1e6:.1f} M order lines)")
        ax.set_ylim(0, ax.get_ylim()[1] * 1.28)               # room above the lines for the legend
        ax.legend(frameon=False, loc="upper left", ncol=2)
    fig.tight_layout(h_pad=1.2)
    return _save(fig, out / "fig_scalability.png")


# ---------------------------------------------------------------------------------------------------------------------
# Main experiment
# ---------------------------------------------------------------------------------------------------------------------
def hit_at_5(levels: List, out: Path) -> Path:
    """Hit@5 of the popularity reference and the four rule methods, returning and new customers, per item level."""
    fig, axes = plt.subplots(len(levels), 1, figsize=(WIDTH, 1.75 * len(levels) + 0.45), squeeze=False)
    for ax, (title, rep) in zip(axes[:, 0], levels):
        comp = {row["metric"]: row for row in rep.get("comparison_table", [])}
        pb = rep.get("popularity_baseline", {})
        names = ["Most popular\n(reference)"] + [METHOD_NAMES[m].replace(" (proposed)", "").replace(" (baseline)", "")
                                                 .replace(": ", ":\n").replace(" segments", "\nsegments")
                                                 for m in METHOD_ORDER]
        ret = [pb.get("returning_customers", {}).get("hit_rate_at_5_pct", 0)] + \
              [comp["Hit@5, returning (%)"][m] for m in METHOD_ORDER]
        new = [pb.get("new_customers", {}).get("hit_rate_at_5_pct", 0)] + \
              [comp["Hit@5, new customers (%)"][m] for m in METHOD_ORDER]
        x = np.arange(len(names))
        cols = [POPULAR] + [SITE_COLORS[m] for m in METHOD_ORDER]
        b1 = ax.bar(x - 0.2, ret, width=0.38, color=cols, edgecolor="white", linewidth=0.6, label="Returning customers")
        b2 = ax.bar(x + 0.2, new, width=0.38, color=cols, alpha=0.45, edgecolor="white", linewidth=0.6,
                    label="New customers", hatch="////")
        top = max(ret + new)
        for bars in (b1, b2):
            for b in bars:
                ax.text(b.get_x() + b.get_width() / 2, b.get_height() + top * 0.02, f"{b.get_height():.1f}",
                        ha="center", va="bottom", fontsize=5.5, color=INK_2)
        ax.set_xticks(x, names, fontsize=6)
        ax.set_ylim(0, top * 1.22)
        ax.set_ylabel("Hit@5 (%)")
        ax.set_title(title)
        ax.grid(axis="x", visible=False)
    handles = [matplotlib.patches.Patch(fc="#8b8f98", label="Returning customers"),
               matplotlib.patches.Patch(fc="#8b8f98", alpha=0.45, hatch="////", label="New customers (hatched)")]
    fig.legend(handles=handles, frameon=False, loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.04, 1, 1), h_pad=1.0)
    return _save(fig, out / "fig_hit_at_5.png")


# ---------------------------------------------------------------------------------------------------------------------
# Segments
# ---------------------------------------------------------------------------------------------------------------------
def taste_segments(taste: Dict, out: Path) -> Optional[Path]:
    """What each taste segment buys: share of items from the main sections (stacked bars)."""
    import re
    profiles, groups = taste.get("cluster_profiles", []), taste.get("groups", [])
    if not profiles or not groups:
        return None
    top = groups[:5]
    col = lambda g: "share_" + re.sub(r"[^a-z0-9]+", "_", g.lower()).strip("_")
    names = [f"{p['segment_name'].split(': ', 1)[-1]} ({100 * p['customer_count'] / sum(q['customer_count'] for q in profiles):.0f}%)"
             for p in profiles]
    fig, ax = plt.subplots(figsize=(WIDTH, 2.5))
    left = np.zeros(len(profiles))
    for g in top + ["other"]:
        vals = (np.array([max(0.0, 1 - sum(p.get(col(x), 0) for x in top)) for p in profiles]) if g == "other"
                else np.array([p.get(col(g), 0) for p in profiles]))
        ax.barh(names, vals, left=left, color=SECTIONS.get(g, POPULAR),
                height=0.62, label=g, edgecolor="white", linewidth=0.8)
        left += vals
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(mticker.PercentFormatter(1.0))
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Share of the segment's items")
    ax.legend(ncol=3, frameon=False, bbox_to_anchor=(0.5, -0.22), loc="upper center")
    return _save(fig, out / "fig_taste_segments.png")
