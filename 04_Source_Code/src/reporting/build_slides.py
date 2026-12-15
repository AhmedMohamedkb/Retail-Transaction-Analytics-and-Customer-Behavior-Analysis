"""Build the project presentation (PowerPoint) from the results in 03_Results.

The results are read from the Kaggle run, so the slides match the report and the website. The charts are normal
PowerPoint charts (right click -> Edit Data). Each slide has speaker notes: who presents it and what to say.

Run (from 04_Source_Code):  python -m src.reporting.build_slides
Writes: 05_Documentation/Presentation/Project_Presentation.pptx
"""

import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

ROOT_DIR = Path(__file__).resolve().parents[2]            # 04_Source_Code
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
logging.getLogger("streamlit").setLevel(logging.ERROR)

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_LINE, MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from src.utils.config import load_config, resolve_path
from website.components import findings
from website.components.data_loader import load_output_metric, load_output_table

# ---------------------------------------------------------------------------------------------------------------------
# Look: one theme for the whole deck (change a colour here and every slide follows)
# ---------------------------------------------------------------------------------------------------------------------
THEME = {"dk1": "22302A", "lt1": "FFFFFF", "dk2": "17402F", "lt2": "EAF3EC", "accent1": "2E7D53", "accent2": "E2701E",
         "accent3": "6250D6", "accent4": "8A958F", "accent5": "2A78D6", "accent6": "D9A400",
         "hlink": "2A78D6", "folHlink": "6250D6"}
HEAD_FONT, BODY_FONT = "Cambria", "Calibri"
INK, WHITE, DARK, TINT = TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2
GREEN, ORANGE, PURPLE, GREY, BLUE = TC.ACCENT_1, TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5


def apply_theme(prs) -> None:
    """Write our colours and fonts into the presentation theme."""
    part = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(part.blob)
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    scheme = root.find(f".//{a}clrScheme")
    for name, value in THEME.items():
        el = scheme.find(a + name)
        for child in list(el):
            el.remove(child)
        etree.SubElement(el, a + "srgbClr").set("val", value)
    fonts = root.find(f".//{a}fontScheme")
    fonts.find(f"{a}majorFont/{a}latin").set("typeface", HEAD_FONT)
    fonts.find(f"{a}minorFont/{a}latin").set("typeface", BODY_FONT)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def prepare_layouts(prs):
    """Keep two layouts: a dark one (title and conclusion) and a light one (title at the top + slide number)."""
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    layouts = list(prs.slide_layouts)
    dark, light = layouts[0], layouts[5]
    for lay in layouts:
        if lay not in (dark, light):
            prs.slide_layouts.remove(lay)
    for master_shape in prs.slide_master.placeholders:              # the master uses the same title position
        if master_shape.placeholder_format.type == 1:
            place(master_shape, 0.6, 0.42, 12.1, 0.95)
    for lay in (dark, light):                                       # date / footer placeholders are not used
        for ph in list(lay.placeholders):
            if ph.placeholder_format.idx in (10, 11, 12):
                ph._element.getparent().remove(ph._element)

    dark.name, light.name = "Dark - title and conclusion", "Light - title only"
    dark.background.fill.solid()
    dark.background.fill.fore_color.theme_color = DARK
    title, sub = dark.placeholders[0], dark.placeholders[1]
    place(title, 0.9, 1.5, 11.5, 2.1), place(sub, 0.9, 3.8, 11.5, 2.2)
    default_text(title, 44, True, "bg1", "b"), default_text(sub, 20, False, "bg2", "t")
    t = light.placeholders[0]
    place(t, 0.6, 0.42, 12.1, 0.95)
    default_text(t, 34, True, "tx2", "ctr")

    # Slide number on the light layout (a field, so PowerPoint updates it)
    xml = ('<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
           'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:nvSpPr><p:cNvPr id="90" '
           'name="Slide number"/><p:cNvSpPr txBox="1"/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr><a:xfrm>'
           f'<a:off x="{Inches(12.1)}" y="{Inches(6.98)}"/><a:ext cx="{Inches(0.65)}" cy="{Inches(0.3)}"/></a:xfrm>'
           '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr lIns="0" rIns="0" tIns="0" '
           'bIns="0"/><a:p><a:pPr algn="r"/><a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum">'
           '<a:rPr lang="en-US" sz="1100"><a:solidFill><a:schemeClr val="accent4"/></a:solidFill></a:rPr>'
           '<a:t>#</a:t></a:fld></a:p></p:txBody></p:sp>')
    light.shapes._spTree.append(etree.fromstring(xml))
    return dark, light


def place(shape, x, y, w, h) -> None:
    """Set the position and size of a shape, in inches."""
    shape.left, shape.top, shape.width, shape.height = Inches(x), Inches(y), Inches(w), Inches(h)


def default_text(ph, size: int, bold: bool, color: str, anchor: str) -> None:
    """Set the default text format of a layout placeholder (slides inherit it)."""
    body = ph._element.find(qn("p:txBody"))
    bp = body.find(qn("a:bodyPr"))
    for child in list(bp):
        bp.remove(child)
    for k, v in {"anchor": anchor, "lIns": "0", "rIns": "0", "tIns": "0", "bIns": "0"}.items():
        bp.set(k, v)
    ls = body.find(qn("a:lstStyle"))
    for child in list(ls):
        ls.remove(child)
    lvl = etree.SubElement(ls, qn("a:lvl1pPr"))
    lvl.set("marL", "0"), lvl.set("indent", "0"), lvl.set("algn", "l")
    etree.SubElement(lvl, qn("a:buNone"))
    d = etree.SubElement(lvl, qn("a:defRPr"))
    d.set("sz", str(size * 100)), d.set("b", "1" if bold else "0")
    etree.SubElement(etree.SubElement(d, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)


# ---------------------------------------------------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------------------------------------------------
def text(slide, x, y, w, h, paras: Sequence, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, gap=6, name="Text"):
    """A text box. Each paragraph is a string; **bold** works inside it. (text, size, colour, bold) overrides."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.name = name
    fill_text(box.text_frame, paras, size, color, bold, align, anchor, gap)
    return box


def fill_text(tf, paras, size, color, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, gap=6, margin=0.0):
    """Write one or more paragraphs into a text frame with the given size, colour and alignment."""
    tf.word_wrap, tf.vertical_anchor = True, anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(margin / 2)
    for i, para in enumerate([paras] if isinstance(paras, (str, tuple)) else paras):
        txt, sz, col, b = para if isinstance(para, tuple) else (para, size, color, bold)
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment, p.space_after = align, Pt(gap)
        for part in re.split(r"(\*\*[^*]+\*\*)", txt):
            if part:
                r = p.add_run()
                r.text = part.strip("*") if part.startswith("**") else part
                r.font.size, r.font.bold = Pt(sz), b or part.startswith("**")
                r.font.color.theme_color = col


def card(slide, x, y, w, h, paras, fill=TINT, size=16, color=INK, anchor=MSO_ANCHOR.TOP, align=PP_ALIGN.LEFT, gap=5,
         margin=0.22, shape=MSO_SHAPE.ROUNDED_RECTANGLE, name="Card"):
    """A filled box with text inside it."""
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.name = name
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = min(0.12 / min(w, h), 0.5)               # the same corner radius on every card
    s.fill.solid()
    s.fill.fore_color.theme_color = fill
    s.line.fill.background()
    s.shadow.inherit = False
    fill_text(s.text_frame, paras, size, color, False, align, anchor, gap, margin)
    return s


def arrow(slide, x, y, w=0.36, h=0.3, color=ORANGE):
    """Draw a small orange arrow (used between the steps of a flow)."""
    s = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    s.name = "Arrow"
    s.fill.solid()
    s.fill.fore_color.theme_color = color
    s.line.fill.background()
    s.shadow.inherit = False


def picture(slide, path: Path, x, y, w, h, alt: str):
    """A picture fitted inside a box without changing its proportions."""
    iw, ih = Image.open(path).size
    k = min(w / iw, h / ih)
    pw, ph = iw * k, ih * k
    pic = slide.shapes.add_picture(str(path), Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2), Inches(pw), Inches(ph))
    pic.name = alt[:40]
    pic._element.nvPicPr.cNvPr.set("descr", alt)
    pic.line.color.theme_color, pic.line.width = TC.ACCENT_4, Pt(0.75)
    return pic


def chart(slide, kind, x, y, w, h, cats, series: Sequence[Tuple[str, Sequence, int]], title: str, fmt="0.0",
          labels=True, legend=False, point_colors=None, max_value=None, gap=55, axis=False, x_title="", y_title="",
          alt=""):
    """A native PowerPoint chart with the same quiet style on every slide."""
    data = CategoryChartData()
    data.categories = cats
    for name, vals, _ in series:
        data.add_series(name, [None if v is None else float(v) for v in vals])
    gf = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data)
    gf.name = title[:40]
    gf._element.nvGraphicFramePr.cNvPr.set("descr", alt or title)
    ch = gf.chart
    ch.font.size = Pt(13)
    ch.font.color.theme_color = INK
    ch.has_title = True
    ch.chart_title.include_in_layout = False
    fill_text(ch.chart_title.text_frame, title, 15, INK, True)
    ch.has_legend = legend
    if legend:
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    va, ca = ch.value_axis, ch.category_axis
    va.minimum_scale = 0
    if max_value:
        va.maximum_scale = max_value
    va.visible, va.has_major_gridlines = axis, axis
    if axis:
        va.major_gridlines.format.line.color.rgb = RGBColor(0xDD, 0xE4, 0xDF)
        va.format.line.fill.background()
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "#,##0", False
    ca.format.line.color.theme_color = GREY
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    for ax, t in ((ca, x_title), (va, y_title)):
        if t:
            ax.has_title = True
            fill_text(ax.axis_title.text_frame, t, 12, INK)
    plot = ch.plots[0]
    line_chart = kind in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.LINE)
    if not line_chart:
        plot.gap_width = gap
    for s, (_, _, col) in zip(plot.series, series):
        if line_chart:
            s.smooth = False
            s.format.line.color.theme_color, s.format.line.width = col, Pt(2.75)
            s.marker.style, s.marker.size = XL_MARKER_STYLE.CIRCLE, 7
            s.marker.format.fill.solid()
            s.marker.format.fill.fore_color.theme_color = col
            s.marker.format.line.color.theme_color = col
        else:
            s.format.fill.solid()
            s.format.fill.fore_color.theme_color = col
            s.invert_if_negative = False
    for i, col in enumerate(point_colors or []):
        f = plot.series[0].points[i].format.fill
        f.solid()
        f.fore_color.theme_color = col
    if labels:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format, dl.number_format_is_linked, dl.show_value = fmt, False, True
        dl.font.size = Pt(13)
        if not line_chart:
            dl.position = XL_LABEL_POSITION.OUTSIDE_END
    return ch


def table(slide, x, y, widths, rows: List[List[str]], size=15, row_h=0.46, highlight: int = -1):
    """A native table: dark header, light rows, optional highlighted row."""
    gf = slide.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(sum(widths)),
                                Inches(row_h * len(rows)))
    gf.name = "Table"
    t = gf.table
    t.horz_banding = False
    for j, w in enumerate(widths):
        t.columns[j].width = Inches(w)
    for i, row in enumerate(rows):
        t.rows[i].height = Inches(row_h)
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.fill.solid()
            c.fill.fore_color.theme_color = DARK if i == 0 else TINT if i == highlight else WHITE
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.margin_left = c.margin_right = Inches(0.1)
            c.margin_top = c.margin_bottom = Inches(0.03)
            fill = WHITE if i == 0 else INK
            tf = c.text_frame
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = str(val)
            r.font.size, r.font.bold = Pt(size), i in (0, highlight)
            r.font.color.theme_color = fill


# ---------------------------------------------------------------------------------------------------------------------
# The slides
# ---------------------------------------------------------------------------------------------------------------------
def build() -> Path:
    """Build the presentation from the results and the settings, and return its path."""
    M = lambda name: load_output_metric(name) or {}
    T = load_output_table
    cfg = load_config()
    proj, team = cfg["project"], cfg["project"]["team"]
    a, b = team[0]["name"].split()[0], team[1]["name"].split()[0]   # first names, used in the speaker notes
    figs = resolve_path("03_Results") / "figures"

    man = M("pipeline_execution_manifest.json")
    audit, quality, kpi = M("dataset_audit_report.json"), M("data_quality_report.json"), M("retail_kpi_summary.json")
    rfm, taste, opt = M("segmentation_evaluation_report.json"), M("taste_segmentation_report.json"), M("spark_optimization_report.json")
    rp, rc = findings.report(""), findings.report("_category")
    cp, cc = findings.comparison(""), findings.comparison("_category")
    tol_p, tol_c = findings.noise_margin(""), findings.noise_margin("_category")
    H = "Hit@5, returning (%)"
    pop = lambda r: r["popularity_baseline"]["returning_customers"]
    scal = T("scalability_results")
    sp = scal[scal["engine"] == "Spark"].set_index(["data_pct", "workers"])
    pdx = scal[scal["engine"] != "Spark"].set_index("data_pct")
    split, env, tim, cost = man["chronological_split"], man["environment"], opt["timings"], rp["cost"]
    oi, od = audit["order_items"], audit["orders"]
    hours = man["total_pipeline_runtime_sec"] / 3600

    prs = Presentation()
    apply_theme(prs)
    dark, light = prepare_layouts(prs)
    # File properties: the title only, no personal or tool metadata
    prs.core_properties.title, prs.core_properties.author = proj["title"], ""
    prs.core_properties.last_modified_by = prs.core_properties.comments = ""

    def slide(title: str, notes: str, layout=light):
        """Add a slide with a title and speaker notes."""
        s = prs.slides.add_slide(layout)
        s.shapes.title.text = title
        s.notes_slide.notes_text_frame.text = notes
        return s

    # 1 -------------------------------------------------------------------------------------------------------- title
    s = slide(proj["title"], f"[{a}] Good morning. We are {a} and {b}. Our project uses Apache Spark to study real online "
              "grocery orders, and to suggest the next product while the customer is filling the cart.", dark)
    tf = s.placeholders[1].text_frame
    lines = [f"{m['name']} ({m['id']})" for m in team] + [proj["course"] + ", MSA University", "Supervised by Dr. Rabab Nabawy"]
    tf.text = lines[0]
    for ln in lines[1:]:
        tf.add_paragraph().text = ln

    # 2 ------------------------------------------------------------------------------------------------------ problem
    s = slide("What should the store suggest next?",
              f"[{a}] Imagine a customer with strawberries, spinach and avocado in the cart. What should the store suggest?\n"
              "The classic answer is association rules: customers who bought A also bought B.\n"
              "The usual way is one set of rules for everybody. But people shop differently. So our question is: if we learn "
              "separate rules for each group of customers, do we get better suggestions on their next orders?\n"
              "It is not obvious. A group has fewer orders to learn from, and a new customer has no group.")
    for i, item in enumerate(("Organic\nstrawberries", "Organic baby\nspinach", "Organic Hass\navocado")):
        card(s, 0.6 + i * 2.5, 1.75, 2.2, 1.25, [item.replace("\n", " ")], WHITE if False else TINT, 18, DARK,
             MSO_ANCHOR.MIDDLE, PP_ALIGN.CENTER, name="Cart item")
    arrow(s, 8.25, 2.2, 0.7, 0.36)
    card(s, 9.3, 1.75, 3.4, 1.25, [("?", 44, WHITE, True)], ORANGE, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER,
         name="Next product")
    text(s, 0.6, 3.45, 12.1, 0.5, "Our question: do rules learned inside customer groups work better on future orders?",
         20, DARK, True)
    for x, head, body, col in (
            (0.6, "Baseline: one set of rules", "Learned from all customers together. Everyone gets the same suggestions.", GREY),
            (6.8, "Proposed: rules per customer group", "Learned inside each group. The hybrid version fills the gaps with the general rules.", GREEN)):
        card(s, x, 4.3, 5.9, 1.85, [(head, 20, WHITE, True), (body, 17, WHITE, False)], DARK if col == GREY else GREEN,
             margin=0.3, anchor=MSO_ANCHOR.MIDDLE)

    # 3 ------------------------------------------------------------------------------------------------------ dataset
    s = slide(f"The data: {oi['rows'] / 1e6:.1f} million real order items",
              f"[{a}] We use the Instacart dataset from Kaggle. It has 3.4 million orders from about 206 thousand customers.\n"
              "It is six CSV files, about 680 megabytes. One row means one product in one order.\n"
              "Why this dataset? Every order is a real basket, and the orders of each customer are numbered, so we can learn "
              "from old orders and test on the last one.\n"
              "It has limits: no prices and no calendar dates.")
    stats = [(f"{oi['rows'] / 1e6:.1f}M", "order items"), (f"{od['rows'] / 1e6:.2f}M", "orders"),
             (f"{od['customers'] / 1e3:.0f}K", "customers"), (f"{kpi['catalog_products'] / 1e3:.1f}K", "products")]
    for i, (big, small) in enumerate(stats):
        card(s, 0.6 + i * 3.1, 1.65, 2.8, 1.75, [(big, 44, GREEN, True), (small, 17, INK, False)], TINT,
             anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, gap=0)
    cols = [("Source", f"Instacart 2017, public Kaggle copy. Six CSV files, {audit['raw_size_mb']:.0f} MB."),
            ("Features", "Customer, order number, day and hour, days since last order, product, aisle, department, cart position, reordered or not."),
            ("Limits", "No prices, no calendar dates, no age or location. So customer value is counted in items, not money.")]
    for i, (head, body) in enumerate(cols):
        text(s, 0.6 + i * 4.15, 3.95, 3.75, 2.5, [(head, 20, DARK, True), (body, 17, INK, False)], name=head)

    # 4 ----------------------------------------------------------------------------------------------------- pipeline
    s = slide("One Spark pipeline runs everything",
              f"[{b}] This is our pipeline. Everything heavy runs on Apache Spark.\n"
              "Bronze is an exact copy of the raw files. Silver is the clean data. Gold is the summary tables. They are stored "
              "with Delta Lake.\nThen Spark MLlib trains the models: K-Means and FP-Growth. At the end we test, and the website "
              f"shows the results.\nThe full run took {hours:.1f} hours on Kaggle. To be clear: it is one machine with "
              f"{env['cpu_cores']} cores, not a cluster. The same code can run on a cluster.\n"
              "If asked 'why not Hadoop MapReduce?': K-Means passes over the same data many times. MapReduce writes to disk "
              "after every step; Spark can keep the data in memory.")
    steps = [("Bronze", "Exact copy of the raw files", "Delta Lake"), ("Silver", "Checked, typed and joined", "Spark DataFrames"),
             ("Gold", "Summary tables and EDA", "Spark SQL"), ("Models", "K-Means and FP-Growth", "Spark MLlib"),
             ("Test", "Suggestions on unseen orders", "Spark + Python"), ("Website", "Explore and try the model", "Streamlit")]
    for i, (head, body, tool) in enumerate(steps):
        x = 0.6 + i * 2.07
        card(s, x, 1.75, 1.72, 1.75, [(head, 20, WHITE, True), (body, 15, WHITE, False)], DARK if i < 3 else GREEN,
             margin=0.14, anchor=MSO_ANCHOR.MIDDLE, name=head)
        text(s, x, 3.65, 1.75, 0.4, tool, 14, DARK, True, PP_ALIGN.CENTER, name="Tool")
        if i < 5:
            arrow(s, x + 1.755, 2.5, 0.28, 0.26)
    ev = [("2,069", "Spark jobs"), ("428,211", "tasks"), (f"{hours:.1f} h", "full run on Kaggle"),
          (f"{env['cpu_cores']} cores", "one machine, not a cluster")]
    for i, (big, small) in enumerate(ev):
        text(s, 0.6 + i * 3.1, 4.95, 2.9, 1.3, [(big, 36, DARK, True), (small, 16, INK, False)], gap=0, name="Run fact")

    # 5 ----------------------------------------------------------------------------------------------------- cleaning
    n = lambda v: f"{v:,.0f}"
    s = slide("Cleaning: every row is accounted for",
              f"[{a}] We check every row: is the ID valid, does the product exist, is it repeated in the same order?\n"
              "A bad row is not deleted. It goes to a Quarantine table with the reason.\n"
              f"The result: {n(quality['original_bronze_row_count'])} rows in, and the same number out. Nothing was rejected, "
              "because this public dataset is already clean. The checks still run every time.\n"
              "The only missing value is 'days since the last order', and it is missing exactly for first orders. So we keep "
              "it empty. We do not invent a value.")
    card(s, 0.6, 1.75, 3.5, 1.6, [(n(quality["original_bronze_row_count"]), 30, WHITE, True), ("raw rows (Bronze)", 16, WHITE, False)],
         DARK, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, gap=0)
    arrow(s, 4.25, 2.35, 0.45, 0.36)
    card(s, 4.85, 1.75, 3.5, 1.6, [(n(quality["clean_silver_row_count"]), 30, WHITE, True), ("clean rows (Silver)", 16, WHITE, False)],
         GREEN, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, gap=0)
    text(s, 8.55, 2.2, 0.4, 0.6, "+", 30, DARK, True, PP_ALIGN.CENTER)
    card(s, 9.2, 1.75, 3.5, 1.6, [(n(quality["rejected_quarantine_row_count"]), 30, DARK, True), ("rejected rows (Quarantine)", 16, INK, False)],
         TINT, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, gap=0)
    checks = [("What we check", ["Invalid IDs, days and hours", "Products that do not exist", "The same product twice in one order"]),
              ("What we found", [f"{n(od['missing_days_since_prior'])} empty values: first orders only", "No duplicates, no invalid codes",
                                 "Quotes inside some product names"]),
              ("Delta Lake tests", ["Rejects a wrong table structure", "Goes back to an older version", "Recovers rows deleted by mistake"])]
    for i, (head, items) in enumerate(checks):
        text(s, 0.6 + i * 4.3, 3.95, 3.9, 2.5, [(head, 20, DARK, True)] + [(t, 17, INK, False) for t in items], gap=7, name=head)

    # 6 ---------------------------------------------------------------------------------------------------------- EDA
    bs = T("basket_size_distribution").sort_values("basket_size")
    cr = T("cart_position_reorder").sort_values("cart_position")
    bs30, cr15 = bs[bs["basket_size"] <= 30], cr[cr["cart_position"] <= 15]
    s = slide("Customers start with their routine products",
              f"[{a}] On the left: how many products are in an order. The average is {kpi['avg_basket_items']:.0f}, and "
              f"{kpi['multi_item_order_pct']:.0f} percent of orders have two products or more. This is good for us, because "
              "rules need products bought together.\n"
              f"On the right: products added first are repeated purchases {cr['reorder_rate_pct'].iloc[0]:.0f} percent of the "
              "time. This goes down for later products. So people start with their usual products, then add new things.")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.6, 1.55, 5.95, 3.95, [str(v) for v in bs30["basket_size"]],
          [("Orders (thousands)", bs30["orders"] / 1e3, GREEN)], "Orders by number of products (thousands)", labels=False,
          axis=True, gap=25, x_title="Products in the order (30 or fewer shown)")
    ch = chart(s, XL_CHART_TYPE.LINE_MARKERS, 6.8, 1.55, 5.95, 3.95, [str(v) for v in cr15["cart_position"]],
               [("Reordered (%)", cr15["reorder_rate_pct"], ORANGE)], "Items bought before, by position in the cart (%)",
               labels=False, axis=True, max_value=80, x_title="Position in the cart (first 15)")
    facts = [(f"{kpi['avg_basket_items']:.1f}", "products per order"), (f"{kpi['multi_item_order_pct']:.0f}%", "of orders have 2+ products"),
             (f"{kpi['reorder_rate_pct']:.0f}%", "of items are repeat purchases"), (kpi["top_product"], "most ordered product")]
    for i, (big, small) in enumerate(facts):
        text(s, 0.6 + i * 3.1, 5.75, 2.95, 1.05, [(big, 26, DARK, True), (small, 15, INK, False)], gap=0, name="EDA fact")

    # 7 ----------------------------------------------------------------------------------------------------- segments
    prof = taste["cluster_profiles"]
    key = lambda g: "share_" + re.sub(r"[^a-z0-9]+", "_", g.lower()).strip("_")
    show = ["produce", "dairy eggs", "snacks", "beverages"]
    s = slide("Two ways to group customers with K-Means",
              f"[{b}] We grouped customers in two ways with K-Means.\n"
              "The first is RFM: how often they buy and how much. It tells us who is valuable.\n"
              "The second is taste: what they buy. For each customer we take the share of every department, plus organic products.\n"
              f"K-Means gave {rfm['selected_k']} RFM groups and {taste['selected_k']} taste groups. We chose K with the Silhouette score.\n"
              "Taste has one more advantage: a new customer has no history, but we can guess their taste group from the cart.\n"
              "To be honest: the Silhouette of taste is lower, so these groups overlap more.")
    for y, head, body, col in (
            (1.65, "RFM: how much they buy",
             f"{rfm['selected_k']} groups. Days between orders, number of orders, number of items. Silhouette {rfm['selected_k_metrics']['silhouette_score']:.2f}. "
             "Cannot place a new customer.", DARK),
            (4.1, "Taste: what they buy",
             f"{taste['selected_k']} groups. Share of each department and of organic items. Silhouette {taste['selected_k_metrics']['silhouette_score']:.2f}. "
             "Can place a new customer from the cart.", GREEN)):
        card(s, 0.6, y, 4.7, 2.15, [(head, 20, WHITE, True), (body, 16, WHITE, False)], col, margin=0.28, anchor=MSO_ANCHOR.MIDDLE)
    names = [p["segment_name"].split(": ", 1)[-1] for p in prof]
    ser = [(g.title(), [100 * p.get(key(g), 0) for p in prof], c) for g, c in zip(show, (GREEN, TC.ACCENT_6, PURPLE, BLUE))]
    ser.append(("Other", [100 * (1 - sum(p.get(key(g), 0) for g in show)) for p in prof], GREY))
    ch = chart(s, XL_CHART_TYPE.BAR_STACKED_100, 5.6, 1.55, 7.15, 5.0, names, ser, "What each taste group buys (% of its items)",
               labels=False, legend=True, gap=45)
    ch.category_axis.reverse_order = True
    ch.plots[0].overlap = 100

    # 8 ------------------------------------------------------------------------------------------------------- method
    s = slide("Learn on old orders, test on the last one",
              f"[{b}] This is how we made the test fair.\n"
              "We mine the rules with FP-Growth from the old orders. We choose the settings, like minimum support and confidence, "
              "on validation orders. Then we test one time only on the last order.\n"
              "In the test we hide the last product the customer added, and ask the rules to guess it with five suggestions. If the "
              "hidden product is one of the five, it is a hit. This is Hit at 5.\n"
              f"We compare four methods, and also a very simple one: always suggest the most popular products.\n"
              "To be honest: the groups were built on all training orders, including the validation ones. The test orders were "
              "never used.")
    flow = [("1. Train", f"{split['train_orders'] / 1e6:.2f}M earlier orders. FP-Growth finds the rules."),
            ("2. Validate", f"{rp['tuning']['validation_baskets']:,} orders. Choose support and confidence."),
            ("3. Test once", f"{rp['test_population']['evaluated_baskets']:,} last orders, never seen before.")]
    for i, (head, body) in enumerate(flow):
        x = 0.6 + i * 4.2
        card(s, x, 1.65, 3.65, 1.6, [(head, 20, WHITE, True), (body, 16, WHITE, False)], DARK, margin=0.25, anchor=MSO_ANCHOR.MIDDLE)
        if i < 2:
            arrow(s, x + 3.75, 2.3, 0.36, 0.3)
    card(s, 0.6, 3.65, 5.3, 2.85, [("How one test works", 20, DARK, True), ("Hide the last product added to the cart.", 17, INK, False),
                                   ("Ask the rules for 5 suggestions.", 17, INK, False),
                                   ("**Hit@5** = % of orders where the hidden product is one of the 5.", 17, INK, False)],
         TINT, margin=0.3, gap=8, anchor=MSO_ANCHOR.MIDDLE)
    table(s, 6.25, 3.65, [2.35, 4.1], [["Method", "Where the rules come from"], ["Global (baseline)", "All customers together"],
                                      ["RFM rules", "Each RFM group"], ["Taste rules", "Each taste group"],
                                      ["Hybrid (proposed)", "Taste rules, then global"], ["Most popular", "No rules, reference only"]],
          15, 0.475, highlight=4)

    # 9 ------------------------------------------------------------------------------------------------------ results
    order = ("global", "rfm", "taste", "hybrid")
    cats = ["Most popular", "Global (baseline)", "RFM rules", "Taste rules", "Hybrid (proposed)"]
    colors = [GREY, GREY, ORANGE, PURPLE, GREEN]
    vp = [pop(rp)["hit_rate_at_5_pct"]] + [cp[H][m] for m in order]
    vc = [pop(rc)["hit_rate_at_5_pct"]] + [cc[H][m] for m in order]
    s = slide("Grouping by taste helps, grouping by RFM does not",
              f"[{b}] This is our main result, for returning customers.\n"
              f"On products: the baseline is {vp[1]:.2f} percent. Taste rules reach {vp[3]:.2f}, and the hybrid {vp[4]:.2f}. "
              f"That is {100 * (vp[4] / vp[1] - 1):.0f} percent better than the baseline.\n"
              f"RFM is lower on products, and about equal on aisles.\n"
              "The numbers look small because we guess one exact product out of about 50 thousand, with five tries. Random guessing "
              "would be about 0.01 percent.\n"
              f"The margin of error is {tol_p:.2f} points on products and {tol_c:.2f} on aisles. So the hybrid is clearly better than "
              "the baseline, but the hybrid and taste alone are about equal.\n"
              "For new customers, no method was clearly better than the baseline.")
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, 0.6, 1.55, 6.0, 3.75, cats, [("Hit@5", vp, GREEN)], "Guess the exact product: Hit@5 (%)",
          "0.00", point_colors=colors, max_value=6).category_axis.reverse_order = True
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, 6.75, 1.55, 6.0, 3.75, cats, [("Hit@5", vc, GREEN)], "Guess the aisle: Hit@5 (%)",
          "0.00", point_colors=colors, max_value=42).category_axis.reverse_order = True
    card(s, 0.6, 5.5, 3.2, 1.2, [(f"+{100 * (vp[4] / vp[1] - 1):.0f}%", 34, WHITE, True), ("hybrid vs baseline, products", 14, WHITE, False)],
         GREEN, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, gap=0, margin=0.1)
    text(s, 4.1, 5.5, 8.6, 1.2, [f"Returning customers. Margin of error: ±{tol_p:.2f} points (products), ±{tol_c:.2f} (aisles).",
                                 "Hybrid and taste are about equal. For new customers, no method clearly beats the baseline."],
         16, INK, anchor=MSO_ANCHOR.MIDDLE)

    # 10 --------------------------------------------------------------------------------------------- metrics + cost
    s = slide("Better suggestions cost more time and memory",
              f"[{b}] Here are precision, recall and F1. There is one hidden product, so recall is the same as Hit at 5. Precision is "
              "low by design: at most one of the five suggestions can be right.\n"
              f"The hybrid needs two sets of rules. So mining takes {cost['hybrid']['mining_sec'] / 60:.0f} minutes instead of "
              f"{cost['global']['mining_sec'] / 60:.0f}, and memory goes from {cost['global']['model_memory_mb']:.0f} to "
              f"{cost['hybrid']['model_memory_mb']:.0f} megabytes. This is still small, and one cart is answered in less than two "
              "milliseconds.")
    P5, R5, F5 = "Precision@5, returning (%)", "Recall@5, returning (%)", "F1@5, returning (%)"
    rows = [["Product level, returning customers", "Precision@5", "Recall@5", "F1@5", "Mining time", "Memory"],
            ["Most popular (reference)", f"{pop(rp)['precision_at_5_pct']:.2f}%", f"{pop(rp)['recall_at_5_pct']:.2f}%",
             f"{pop(rp)['f1_at_5_pct']:.2f}%", "–", "–"]]
    for m, lab in zip(order, ("Global rules (baseline)", "RFM rules", "Taste rules", "Hybrid (proposed)")):
        rows.append([lab, f"{cp[P5][m]:.2f}%", f"{cp[R5][m]:.2f}%", f"{cp[F5][m]:.2f}%", f"{cost[m]['mining_sec'] / 60:.0f} min",
                     f"{cost[m]['model_memory_mb']:.1f} MB"])
    table(s, 0.6, 1.65, [4.1, 1.6, 1.6, 1.6, 1.6, 1.6], rows, 17, 0.55, highlight=5)
    for i, (head, body) in enumerate((
            ("Quality", f"F1 goes from {cp[F5]['global']:.2f}% to {cp[F5]['hybrid']:.2f}%. The ranking is the same for all three metrics."),
            ("Cost", f"{cost['hybrid']['mining_sec'] / cost['global']['mining_sec']:.1f}× the mining time, because it needs two sets of rules."),
            ("Speed", f"{cost['hybrid']['ms_per_order']:.1f} ms to answer one cart. Fast enough for a live store."))):
        text(s, 0.6 + i * 4.15, 5.3, 3.8, 1.4, [(head, 20, DARK, True), (body, 16, INK, False)], name=head)

    # 11 ------------------------------------------------------------------------------------------------- scalability
    w1, w4 = sp.loc[(100, 1)], sp.loc[(100, 4)]
    pcts = [25, 50, 100]
    s = slide("More workers help, but one machine has limits",
              f"[{b}] We ran the same work on 25, 50 and 100 percent of the customers, with one, two and four workers.\n"
              f"On all the data, four workers are {w4['speedup_vs_1_worker']:.2f} times faster than one, not four times. A likely reason "
              f"is that the machine has only {env['cpu_cores']} cores, shared with other processes.\n"
              f"We also compared with pandas. For the steps that both can do, pandas was faster: {pdx.loc[100, 'total_sec']:.0f} seconds "
              f"against {w4['spark_3_stage_sec']:.0f}. Our data still fits in the memory of one machine, and Spark has extra overhead.\n"
              "So why Spark? Pandas and scikit-learn have no FP-Growth, which is our longest step, and the same Spark code can run on "
              "many machines. We did not test a real cluster.\nEach setting was run once.")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.6, 1.55, 7.4, 4.9, [f"{p}% of customers" for p in pcts],
          [(f"{w} worker{'s' if w > 1 else ''}", [sp.loc[(p, w), "total_sec"] / 60 for p in pcts], c)
           for w, c in ((1, GREY), (2, ORANGE), (4, GREEN))], "Spark: time for the whole work (minutes)", "0.0", legend=True, gap=60)
    card(s, 8.35, 1.65, 4.35, 2.15, [(f"{w4['speedup_vs_1_worker']:.2f}×", 40, WHITE, True),
                                     ("faster with 4 workers than with 1, on all the data", 16, WHITE, False)], GREEN, margin=0.3,
         anchor=MSO_ANCHOR.MIDDLE, gap=0)
    card(s, 8.35, 4.1, 4.35, 2.35, [("pandas was faster here", 20, DARK, True),
                                    (f"{pdx.loc[100, 'total_sec']:.0f} s against {w4['spark_3_stage_sec']:.0f} s for the steps both can do. "
                                     "The data still fits in one machine, and pandas has no FP-Growth.", 16, INK, False)], TINT,
         margin=0.3, anchor=MSO_ANCHOR.MIDDLE)

    # 12 --------------------------------------------------------------------------------------------------- spark SQL
    q = opt["comparison_table"]
    s = slide(f"The same Spark query, {tim['speedup_cold_vs_baseline']:.0f} times faster",
              f"[{b}] This is one analysis query, written four ways. All four give exactly the same answer.\n"
              f"On the raw files it takes {q[0]['median_runtime_sec']:.0f} seconds. On the clean Silver tables, {q[1]['median_runtime_sec']:.0f}.\n"
              f"After optimisation, {q[2]['median_runtime_sec']:.1f} seconds. Three ideas made the difference: read only the days we need, "
              "read only the columns we need, and send the small table to every worker instead of moving the big one.\n"
              "Each number is the median of three runs.")
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, 0.6, 1.55, 6.9, 4.9, ["Raw files", "Clean tables", "Optimised", "Optimised + cache"],
          [("Seconds", [r["median_runtime_sec"] for r in q], GREEN)], "Time of the same query (seconds, median of 3 runs)", "0.0",
          point_colors=[GREY, GREY, GREEN, GREEN], max_value=110, gap=50).category_axis.reverse_order = True
    ideas = [("Partition pruning", "Open only 2 of the 7 day folders."), ("Column pruning", "Read only the columns the query needs."),
             ("Broadcast join", "Send the small product table to every worker."), ("Adaptive execution", "Spark adjusts the plan while it runs.")]
    for i, (head, body) in enumerate(ideas):
        card(s, 7.85, 1.65 + i * 1.23, 4.85, 1.05, [(head, 18, DARK, True), (body, 15, INK, False)], TINT, margin=0.25,
             anchor=MSO_ANCHOR.MIDDLE, gap=1)

    # 13 -------------------------------------------------------------------------------------------------------- demo
    s = slide("Live demo: the run and the model",
              f"[{a}] Now the live demo. Open the notebook and the website before the presentation.\n"
              "1. Notebook: show the Kaggle notebook with its outputs: the stages and the final summary. This is the real run. We do "
              f"not run it now, because it takes {hours:.1f} hours.\n"
              "2. Website, Try the model: the cart has strawberries, spinach and avocado. Show the taste group and the five suggestions.\n"
              "3. Change 'Rules to use' from Hybrid to All customers. The chance of the first suggestion goes from 46 to 41 percent.\n"
              "4. Scroll down to 'How likely is B when A is in the cart?': whole milk and banana. 23 percent, against 15 in any order.\n"
              "5. Main Experiment: show the final comparison.\n"
              "If the website does not open, use the picture on this slide and explain the same steps.")
    for i, (head, body) in enumerate((("Show the Kaggle run", "The notebook with its real output"), ("Fill a cart", "See its taste group and five suggestions"),
                                      ("Change the rules", "Compare hybrid with all customers"), ("Pick two products", "How likely are they together?"),
                                      ("Show the test", "The final comparison of the methods"))):
        y = 1.7 + i * 0.98
        card(s, 0.6, y, 0.62, 0.62, [(str(i + 1), 20, WHITE, True)], ORANGE, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, margin=0,
             gap=0, shape=MSO_SHAPE.OVAL, name="Step number")
        text(s, 1.45, y - 0.04, 4.6, 0.8, [(head, 19, DARK, True), (body, 16, INK, False)], gap=0, name=head)
    picture(s, figs / "website_try_the_model.png", 6.6, 1.55, 6.15, 5.2, "The Try the model page of the website with a cart and five suggestions")

    # 14 ------------------------------------------------------------------------------------------------- limitations
    s = slide("What we did not cover, and what comes next",
              f"[{a}] We want to be clear about the limits.\n"
              "Spark ran on one machine, not a cluster. The data has no prices and no dates. We hide only the last product in each "
              "order. And new customers are simulated: we hid ten percent of the customers from training.\n"
              "Next, we would add each customer's own repeat purchases, because 59 percent of items are repeats. We would also run on a "
              "real cluster, and give suggestions live with streaming.")
    for x, head, items, fill, col in (
            (0.6, "Limits", ["One machine with 4 cores, not a real cluster", "No prices and no calendar dates", "Only the last product of an order is hidden",
                             "New customers are simulated (10% held out)", "Each scalability setting was run once"], TINT, INK),
            (6.8, "Next steps", ["Add each customer's own repeat purchases", "Use the order of products in the cart", "Run the same code on a cluster",
                                 "Give suggestions live with Spark streaming"], DARK, WHITE)):
        card(s, x, 1.7, 5.9, 3.95, [(head, 24, DARK if col == INK else WHITE, True)] + [(t, 18, col, False) for t in items], fill, margin=0.4, gap=12)

    # 15 -------------------------------------------------------------------------------------------------- conclusion
    s = slide("Group customers by what they buy, not only by how much",
              f"[{a}] To conclude. Rules learned inside taste groups, together with the general rules, gave better suggestions on orders "
              f"the model had never seen: {vp[4]:.2f} percent against {vp[1]:.2f}. Grouping by RFM did not help.\n"
              "The whole work runs on Spark and Delta Lake, and every number can be reproduced from the notebooks.\n"
              "Thank you. We are happy to take your questions.", dark)
    place(s.shapes.title, 0.9, 0.9, 11.5, 1.7)
    sub = s.placeholders[1]
    sub._element.getparent().remove(sub._element)
    for i, (big, small) in enumerate(((f"{vp[1]:.2f}% → {vp[4]:.2f}%", "Hit@5 on unseen orders, baseline to hybrid"),
                                      (f"{oi['rows'] / 1e6:.1f}M rows", "processed with Spark and Delta Lake"),
                                      (f"{tim['speedup_cold_vs_baseline']:.0f}× faster", "the same query after Spark optimisation"))):
        card(s, 0.9 + i * 3.95, 3.2, 3.6, 1.95, [(big, 28, WHITE, True), (small, 16, WHITE, False)], GREEN, margin=0.25, anchor=MSO_ANCHOR.MIDDLE, gap=2)
    text(s, 0.9, 5.75, 11.5, 0.6, "Thank you. Questions?", 24, WHITE, True)

    # 16 ------------------------------------------------------------------------------------------------------ backup
    s = slide("Backup: proof of the Spark run",
              "Backup slide, only if asked for evidence. This is the Spark UI of our Kaggle run, opened from the saved event logs: "
              "2,069 jobs, 2,784 stages and 428,211 tasks, with no failed tasks.")
    picture(s, figs / "spark_ui" / "spark_ui_executors.png", 0.6, 1.55, 12.1, 4.55, "Spark UI executors page of the Kaggle run")
    text(s, 0.6, 6.3, 11.2, 0.5, "Spark UI of the full Kaggle run: 428,211 tasks, 0 failed, 192 GiB read, 4 cores.", 16, INK)

    out = resolve_path("05_Documentation/Presentation") / "Project_Presentation.pptx"
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return out


if __name__ == "__main__":
    print("Written:", build())
