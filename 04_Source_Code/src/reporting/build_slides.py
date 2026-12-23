"""Build the project presentation (PowerPoint) from the results in 03_Results.

The results are read from the Kaggle run, so the slides match the report and the website. The charts are normal
PowerPoint charts (right click -> Edit Data). The slides have no speaker notes.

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
from website.components.ui import is_outerwear
from website.components.data_loader import load_output_metric, load_output_table

# ---------------------------------------------------------------------------------------------------------------------
# Look: one theme for the whole deck (change a colour here and every slide follows)
# ---------------------------------------------------------------------------------------------------------------------
THEME = {"dk1": "16243F", "lt1": "FFFFFF", "dk2": "1D3559", "lt2": "EEF1F6", "accent1": "2F568F", "accent2": "D97B1C",
         "accent3": "4F9DA6", "accent4": "8A94A6", "accent5": "7391BD", "accent6": "E0A800",
         "hlink": "2F568F", "folHlink": "4F9DA6"}
HEAD_FONT, BODY_FONT = "Bahnschrift", "Calibri"
INK, WHITE, DARK, TINT = TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2
DENIM, ORANGE, TEAL, GREY, BLUE = TC.ACCENT_1, TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5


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
        va.major_gridlines.format.line.color.rgb = RGBColor(0xD5, 0xDA, 0xE3)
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
# The slides: the 19 parts the course asks for, in its order, and one backup slide
# ---------------------------------------------------------------------------------------------------------------------
def build() -> Path:
    """Build the presentation from the results and the settings, and return its path."""
    M = lambda name: load_output_metric(name) or {}
    T = load_output_table
    cfg = load_config()
    proj, team = cfg["project"], cfg["project"]["team"]
    results = resolve_path("03_Results")
    figs = results / "figures"

    man = M("pipeline_execution_manifest.json")
    audit, quality, kpi = M("dataset_audit_report.json"), M("data_quality_report.json"), M("retail_kpi_summary.json")
    img, behav = M("image_quality_report.json"), M("customer_behavior_summary.json")
    rfm, taste, opt = M("segmentation_evaluation_report.json"), M("taste_segmentation_report.json"), M("spark_optimization_report.json")
    rp, rc = findings.report(""), findings.report("_category")
    cp, cc = findings.comparison(""), findings.comparison("_category")
    tol_p, tol_c = findings.noise_margin(""), findings.noise_margin("_category")
    tol_new_c = findings.noise_margin("_category", "Hit@5, new customers (%)")
    H, HN = "Hit@5, returning (%)", "Hit@5, new customers (%)"
    pop = lambda r, who="returning_customers": r["popularity_baseline"][who]
    scal = T("scalability_results")
    sp = scal[scal["engine"] == "Spark"].set_index(["data_pct", "workers"])
    pdx = scal[scal["engine"] != "Spark"].set_index("data_pct")
    split, env, tim, cost = man["chronological_split"], man["environment"], opt["timings"], rp["cost"]
    tx, fv, silver = audit["transactions"], quality["filled_values"], quality["silver_tables"]
    hours = man["total_pipeline_runtime_sec"] / 3600
    ui = {}
    if (figs / "spark_ui" / "spark_ui_summary.json").exists():
        import json
        ui = json.loads((figs / "spark_ui" / "spark_ui_summary.json").read_text(encoding="utf-8"))
    n = lambda v: f"{v:,.0f}"
    order = ("global", "rfm", "taste", "hybrid")

    prs = Presentation()
    apply_theme(prs)
    dark, light = prepare_layouts(prs)
    # File properties: the title only, no personal or tool metadata
    prs.core_properties.title, prs.core_properties.author = proj["title"], ""
    prs.core_properties.last_modified_by = prs.core_properties.comments = ""

    def slide(title: str, layout=light):
        """Add a slide with a title."""
        s = prs.slides.add_slide(layout)
        s.shapes.title.text = title
        return s

    def stat_row(s, y, stats, w=2.3, h=1.45, big=32, fill=TINT, col=DENIM):
        """A row of big numbers with a short label under each."""
        gap = (12.1 - w * len(stats)) / max(len(stats) - 1, 1)
        for i, (value, label) in enumerate(stats):
            card(s, 0.6 + i * (w + gap), y, w, h, [(value, big, col, True), (label, 15, INK, False)], fill,
                 anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, gap=0, margin=0.1, name="Number")

    # 1 ------------------------------------------------------------------------------------------- title and team
    s = slide(proj["title"], dark)
    tf = s.placeholders[1].text_frame
    lines = [f"{m['name']} ({m['id']})" for m in team] + [proj["course"] + ", MSA University", "Supervised by Dr. Rabab Nabawy"]
    tf.text = lines[0]
    for ln in lines[1:]:
        tf.add_paragraph().text = ln

    # 2 ---------------------------------------------------------------------------- problem, objectives, motivation
    rules = T("global_association_rules")
    look = T("rule_item_lookup")
    code = {str(int(r.product_id)): (str(r.article_code), str(r.product_name)) for r in look.itertuples(index=False)}
    one = rules[rules["antecedent_str"].str.count(",") == 0].sort_values("cooccurrence_count", ascending=False)
    # Examples use outer clothes only (no underwear or swimwear photos)
    outer = {str(int(r.product_id)) for r in look.itertuples(index=False)
             if is_outerwear(r.product_group, r.aisle, r.department, r.product_name)}
    one = one[one["antecedent_str"].str.strip().isin(outer) & one["consequent_str"].str.strip().isin(outer)]
    # The same example as the website: a black blazer and the trousers that are most often bought with it
    pair = lambda r: (code[str(r.antecedent_str).strip()][1], code[str(r.consequent_str).strip()][1])
    top = next(r for r in one.itertuples(index=False) if pair(r) == ("Mariette Blazer, black", "Hayes slim trouser, black"))
    (ca, na), (cb, nb) = code[str(top.antecedent_str).strip()], code[str(top.consequent_str).strip()]
    s = slide("What should the shop suggest next?")
    for x, c, name in ((0.6, ca, na), (3.35, cb, nb)):
        p = results / "images_large" / f"{c}.jpg"
        p = p if p.exists() else results / "images" / f"{c}.jpg"
        if p.exists():
            picture(s, p, x, 1.6, 2.2, 2.3, name)
        text(s, x - 0.1, 3.95, 2.4, 0.7, name, 13, INK, align=PP_ALIGN.CENTER, name="Article name")
    arrow(s, 2.85, 2.55, 0.42, 0.34)
    text(s, 0.6, 4.75, 5.0, 1.8, [(f"{n(top.cooccurrence_count)} baskets had both", 17, DARK, True),
                                  (f"{top.confidence * 100:.0f}% of baskets with this blazer and at least one more article had these trousers, "
                                   f"{top.lift:.0f} times the share in an average basket.", 15, INK, False)], gap=4)
    for i, (head, body, fill, col) in enumerate((
            ("Problem", "A customer has a blazer in the basket. What should the shop show next, also when it has never "
                        "seen this customer before?", DARK, WHITE),
            ("Objectives", "Clean the H&M data with Spark, group the customers with K-Means, find rules with FP-Growth, "
                           "and test whether rules per group beat one set of rules for everyone.", DENIM, WHITE),
            ("Motivation", "A good suggestion helps the customer finish an outfit and sells one more piece. Rules are "
                           "also easy to explain to the shop.", TINT, INK))):
        card(s, 6.3, 1.6 + i * 1.72, 6.4, 1.55, [(head, 19, col, True), (body, 15, col, False)], fill, margin=0.25,
             anchor=MSO_ANCHOR.MIDDLE, gap=2, name=head)

    # 3 ------------------------------------------------------------------------------------------ related work and gap
    s = slide("Related work and the gap")
    work = [("Customer segmentation", "Syahra et al. 2025; Kumar et al. 2025", "K-Means gives clear customer groups. The "
             "studies do not test whether they help to guess later purchases."),
            ("Rules per segment", "Aulia et al. 2025; Kajornkasirat et al. 2025", "Closest to our work: RFM, K-Means and "
             "FP-Growth together. They report support and lift, not hits on later baskets."),
            ("Platforms", "Sewal & Singh 2024; Mozzillo et al. 2025", "Spark is faster than Hadoop on repeated work. pandas "
             "is best for small data, PySpark for data larger than memory.")]
    for i, (head, who, body) in enumerate(work):
        card(s, 0.6 + i * 4.1, 1.6, 3.85, 3.0, [(head, 19, DARK, True), (who, 14, DENIM, True), (body, 15, INK, False)],
             TINT, margin=0.25, gap=6, anchor=MSO_ANCHOR.MIDDLE, name=head)
    card(s, 0.6, 4.85, 12.1, 1.75, [("Gap", 19, WHITE, True),
                                    ("In the papers we read, nobody tested segment rules against global rules on customers' next "
                                     "baskets, compared value segments with taste segments, or covered new customers. We do all three.",
                                     16, WHITE, False)], DARK, margin=0.3, anchor=MSO_ANCHOR.MIDDLE, gap=2)

    # 4 -------------------------------------------------------------------------------------- dataset and its source
    s = slide("Dataset: H&M Personalized Fashion Recommendations")
    stat_row(s, 1.55, [("34.56 GB", "on Kaggle"), (f"{tx['rows'] / 1e6:.1f}M", "purchase rows"),
                       (f"{tx['customers'] / 1e6:.2f}M", "customers"), (f"{audit['articles']['rows'] / 1e3:.1f}K", "articles"),
                       (n(img["images_read"]), "product photos")], w=2.25, big=30)
    table(s, 0.6, 3.25, [2.6, 1.7, 1.2, 6.6], [
        ["File", "Records", "Features", "Main fields and types"],
        ["transactions_train.csv", n(tx["rows"]), "5", "date (date), customer (text id), article (int id), price (float), channel (int)"],
        ["articles.csv", n(audit["articles"]["rows"]), "25", "name, product type, section, colour, description (text and codes)"],
        ["customers.csv", n(audit["customers"]["rows"]), "7", "age (int), club status, news settings, postcode (text)"],
        ["images/", n(img["images_read"]), "JPEG", f"a photo of almost every article, typically {img['median_width_px']}×{img['median_height_px']} px"],
    ], 14, 0.5)
    text(s, 0.6, 5.95, 12.1, 0.6, f"Source: H&M Group, Kaggle competition (2022). Two years of real purchases: "
                                  f"{tx['first_day']} to {tx['last_day']}. H&M scaled the prices.", 15, INK)

    # 5 ------------------------------------------------------------------------------------------ why this dataset
    s = slide("Why this dataset?")
    why = [("Large", f"34.56 GB and {tx['rows'] / 1e6:.1f}M purchases. Finding rules in millions of baskets is heavy work, and "
                     "Spark has FP-Growth for it."),
           ("Varied", "Three tables and 105,100 photos, all read by the same Spark pipeline."),
           ("Real baskets", f"{kpi['multi_item_order_pct']:.0f}% of the {silver['baskets'] / 1e6:.2f}M baskets have two or more "
                            "articles. Rules need baskets like these."),
           ("A real question", "H&M published the data to get better product suggestions, which is what we study."),
           ("Needs cleaning", f"{tx['repeated_rows_same_day_article'] / 1e6:.1f}M repeated rows, and missing ages and "
                              "descriptions."),
           ("New customers", f"{n(behav['one_time_customers'])} customers bought on one day only, so the shop knows very "
                             "little about them.")]
    for i, (head, body) in enumerate(why):
        x, y = 0.6 + (i % 3) * 4.1, 1.6 + (i // 3) * 2.55
        card(s, x, y, 3.85, 2.3, [(head, 19, WHITE if i in (0, 2) else DARK, True),
                                  (body, 15, WHITE if i in (0, 2) else INK, False)],
             DENIM if i in (0, 2) else TINT, margin=0.25, anchor=MSO_ANCHOR.MIDDLE, gap=4, name=head)

    # 6 ----------------------------------------------------------------------------------------------------------- EDA
    bs = T("basket_size_distribution").sort_values("basket_size")
    bm = T("sales_by_month").sort_values("order_month")
    bs20 = bs[bs["basket_size"] <= 20]
    s = slide("Exploratory data analysis: small baskets, few repeats")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.6, 1.5, 5.95, 3.9, [str(v) for v in bs20["basket_size"]],
          [("Baskets (thousands)", bs20["orders"] / 1e3, DENIM)], "Baskets by number of articles (thousands)",
          labels=False, axis=True, gap=25, x_title="Articles in the basket (20 or fewer shown)")
    chart(s, XL_CHART_TYPE.LINE_MARKERS, 6.8, 1.5, 5.95, 3.9, list(bm["order_month"]),
          [("Baskets (thousands)", bm["baskets"] / 1e3, ORANGE)], "Baskets per month (thousands)",
          labels=False, axis=True, x_title="Month (Sep 2018 – Sep 2020)")
    facts = [(f"{kpi['avg_basket_items']:.2f}", "articles per basket"), (f"{kpi['online_basket_pct']:.0f}%", "of baskets online"),
             (f"{kpi['reorder_rate_pct']:.1f}%", "of articles bought again"),
             (f"{kpi['avg_days_between_orders']:.0f} days", "between baskets, on average")]
    for i, (big, small) in enumerate(facts):
        text(s, 0.6 + i * 3.1, 5.7, 2.95, 1.05, [(big, 26, DARK, True), (small, 15, INK, False)], gap=0, name="EDA fact")

    # 7 ----------------------------------------------------------------------------------------------- preprocessing
    s = slide("Preprocessing: before and after")
    table(s, 0.6, 1.55, [2.3, 5.1, 4.7], [
        ["Problem", "What we found (before)", "What we did (after)"],
        ["Missing values", f"No missing purchase fields; age missing {audit['missing_value_percentages']['customers.age']:.2f}%, "
                           f"description {audit['missing_value_percentages']['articles.detail_desc']:.2f}%",
         f"kept and marked as unknown ({n(fv['customers_without_valid_age'])} ages, {n(fv['products_without_description'])} descriptions)"],
        ["Duplicates", f"{n(tx['repeated_rows_same_day_article'])} identical rows (same customer, day, article)",
         "merged into one line with a quantity, because H&M writes one row per piece"],
        ["Inconsistent data", "no invalid dates, IDs, prices or channels, and no unknown articles or customers",
         f"every row checked; a bad row would go to Quarantine ({quality['rejected_quarantine_row_count']} did)"],
        ["Outliers", f"baskets of up to {kpi['max_basket_items']} articles; ages all inside 16–99",
         "kept, because they are real purchases; a rule needs 150+ baskets, so one basket cannot create it"],
        ["Photos", f"{n(img['images_read'])} photos read, {img['broken_images']} broken; "
                   f"{img['articles_without_photo']} articles have none", "size and format of each photo saved in a table"],
    ], 14, 0.66)
    stat_row(s, 5.75, [(n(quality["original_bronze_row_count"]), "rows before (Bronze)"),
                       (n(silver["order_lines"]), "order lines after (Silver)"),
                       (n(quality["rejected_quarantine_row_count"]), "rows rejected"),
                       (f"{silver['baskets'] / 1e6:.2f}M", "baskets built")], w=2.85, h=1.0, big=24)

    # 8 ---------------------------------------------------------------------------------------------------------- tools
    s = slide("Tools and how they fit together")
    steps = [("Bronze", "Exact copy of the files", "Delta Lake"), ("Silver", "Checked, merged, joined", "Spark DataFrames"),
             ("Gold", "Summary tables, EDA", "Spark SQL"), ("Models", "K-Means, FP-Growth", "Spark MLlib"),
             ("Test", "Unseen baskets", "Spark + Python"), ("Website", "See the results, try the model", "Streamlit")]
    for i, (head, body, tool) in enumerate(steps):
        x = 0.6 + i * 2.07
        card(s, x, 1.6, 1.72, 1.6, [(head, 19, WHITE, True), (body, 14, WHITE, False)], DARK if i < 3 else DENIM,
             margin=0.12, anchor=MSO_ANCHOR.MIDDLE, name=head)
        text(s, x, 3.3, 1.75, 0.4, tool, 14, DARK, True, PP_ALIGN.CENTER, name="Tool")
        if i < 5:
            arrow(s, x + 1.755, 2.25, 0.28, 0.26)
    table(s, 0.6, 3.95, [2.9, 3.4, 5.8], [
        ["Tool", "Version", "Why"],
        ["Python", env["python"], "one language for the pipeline, the models and the website"],
        ["Apache Spark + PySpark", env["spark_version"], "splits 31.8M rows into parts and works on them together; has K-Means and FP-Growth"],
        ["Delta Lake", env["delta_lake_version"], "refuses rows with wrong columns and can bring back an older version"],
        ["Kaggle notebook", f"{env['cpu_cores']} cores, {env['ram_gb']:.0f} GB RAM", "free, and the H&M data is already there"],
        ["pandas + scikit-learn", "one core", "show at which size Spark starts to pay off"],
        ["Streamlit + Plotly", "website", "turn the result files into pages and charts"],
    ], 13, 0.4)

    # 9 ---------------------------------------------------------------------------------------------------------- baseline
    s = slide("Baseline")
    for i, (head, body, fill, col) in enumerate((
            ("Global rules (main baseline)", "FP-Growth on all training baskets gives one rule set for everyone. We tuned it with the same search as the other methods.", DARK, WHITE),
            ("Most popular articles (reference)", "No rules at all: always suggest the articles found in the most baskets. "
                                                  "A rule method has to beat this.", TINT, INK),
            ("pandas + scikit-learn (speed)", "The same cleaning, summaries and K-Means on one core. scikit-learn has no "
                                              "FP-Growth, so the rules step runs only in Spark.", TINT, INK))):
        card(s, 0.6 + i * 4.1, 1.65, 3.85, 3.6, [(head, 19, col, True), (body, 16, col, False)], fill, margin=0.3,
             anchor=MSO_ANCHOR.MIDDLE, gap=6, name=head)
    text(s, 0.6, 5.65, 12.1, 1.0, [("One set of rules for everyone is the simplest thing a shop can do, so segments are worth "
                                   "the extra work only if they beat it.", 17, DARK, True)])

    # 10 -------------------------------------------------------------------------------------------- proposed approach
    s = slide("Proposed approach: taste rules first, then global rules")
    flow = [("1. Taste features", "share of each customer's pieces in the 10 H&M sections"),
            ("2. K-Means", f"{taste['selected_k']} taste segments (best Silhouette among 3–8)"),
            ("3. FP-Growth per segment", "a separate rule set for each taste segment"),
            ("4. Hybrid", "taste rules suggest first, global rules fill up to 5")]
    for i, (head, body) in enumerate(flow):
        x = 0.6 + i * 3.1
        card(s, x, 1.6, 2.75, 2.2, [(head, 18, WHITE, True), (body, 15, WHITE, False)], DENIM if i == 3 else DARK,
             margin=0.2, anchor=MSO_ANCHOR.MIDDLE, gap=4, name=head)
        if i < 3:
            arrow(s, x + 2.78, 2.55, 0.28, 0.26)
    card(s, 0.6, 4.15, 5.9, 2.4, [("New customers", 19, DARK, True),
                                  ("They have no history, so they cannot have an RFM segment. The pieces in the basket are "
                                   "enough to find their nearest taste segment.", 16, INK, False)], TINT, margin=0.3, gap=6, anchor=MSO_ANCHOR.MIDDLE)
    card(s, 6.8, 4.15, 5.9, 2.4, [("Compared with", 19, DARK, True),
                                  (f"{rfm['selected_k']} RFM segments: days since the last basket, number of baskets and money "
                                   "spent, with their own rules. We also tried shrinking small segments towards the global "
                                   "rules. It did not help on validation, so it is not used.", 16, INK, False)], TINT,
         margin=0.3, gap=6, anchor=MSO_ANCHOR.MIDDLE)

    # 11 ---------------------------------------------------------------------------------------------- experimental setup
    tune = rp["tuning"]
    tp = rp["test_population"]
    s = slide("Experimental setup")
    flow = [("Train", f"{split['train_orders'] / 1e6:.2f}M earlier baskets"),
            ("Validate", f"{tune['validation_baskets']:,} baskets to choose the settings"),
            ("Test once", f"{tp['evaluated_baskets']:,} last baskets, never seen ({tp['evaluated_new_customer_baskets']:,} "
                          "of new customers)")]
    for i, (head, body) in enumerate(flow):
        x = 0.6 + i * 4.2
        card(s, x, 1.6, 3.65, 1.6, [(head, 19, WHITE, True), (body, 15, WHITE, False)], DARK, margin=0.25,
             anchor=MSO_ANCHOR.MIDDLE, gap=2)
        if i < 2:
            arrow(s, x + 3.75, 2.25, 0.36, 0.3)
    card(s, 0.6, 3.5, 5.3, 3.05, [("How one test works", 19, DARK, True),
                                  ("Hide one article of the last basket.", 16, INK, False),
                                  ("Ask each method for 5 suggestions from the rest.", 16, INK, False),
                                  ("It is a hit when the hidden article is one of the 5.", 16, INK, False),
                                  (f"{split['new_customer_pct']}% of customers are kept out of training to act as new customers.", 16, INK, False)],
         TINT, margin=0.3, gap=6, anchor=MSO_ANCHOR.MIDDLE)
    table(s, 6.25, 3.5, [1.7, 4.75], [
        ["Experiment", "Setting"],
        ["A. Rules", "article level and product-type level"],
        ["B. Scalability", "25, 50, 100% of customers; 1, 2, 4 workers; pandas"],
        ["C. Spark SQL", "the same query in 4 ways, median of 3 runs"],
        ["Parameters", "articles: support 0.00005–0.0004, confidence 0.01–0.05, shrinkage m 0/10/50; K 2–8"],
        ["Machine", f"Kaggle, {env['cpu_cores']} cores, {env['ram_gb']:.0f} GB, seed {env['random_seed']}"],
    ], 13, 0.5)

    # 12 ------------------------------------------------------------------------------------------- metrics and results
    s = slide("Metrics and results")
    C, F5 = "Coverage, returning (%)", "F1@5, returning (%)"
    rows = [["Returning customers", "Hit@5 article", "Hit@5 type", "F1@5 article", "Coverage", "Mining time"],
            ["Most popular (reference)", f"{pop(rp)['hit_rate_at_5_pct']:.2f}%", f"{pop(rc)['hit_rate_at_5_pct']:.2f}%",
             f"{pop(rp)['f1_at_5_pct']:.2f}%", "100%", "–"]]
    for m, lab in zip(order, ("Global rules (baseline)", "RFM-segment rules", "Taste-segment rules", "Hybrid (proposed)")):
        rows.append([lab, f"{cp[H][m]:.2f}%", f"{cc[H][m]:.2f}%", f"{cp[F5][m]:.2f}%", f"{cp[C][m]:.1f}%",
                     f"{cost[m]['mining_sec'] / 60:.0f} min"])
    table(s, 0.6, 1.5, [3.6, 1.7, 1.7, 1.7, 1.7, 1.7], rows, 15, 0.5, highlight=5)
    why = [("Hit@5", "A shop page shows a few suggestions. Was the hidden piece one of the five?"),
           ("Precision, recall, F1", "The usual measures for a list. With one hidden piece, recall@5 is Hit@5."),
           ("Coverage", "How often a method could suggest anything at all."),
           ("Support, confidence, lift", "How common a rule is, how reliable, and how far above chance."),
           ("Silhouette, Davies–Bouldin", f"How separate the segments are. Silhouette: RFM {rfm['selected_k_metrics']['silhouette_score']:.2f}, "
                                          f"taste {taste['selected_k_metrics']['silhouette_score']:.2f}.")]
    for i, (head, body) in enumerate(why):
        card(s, 0.6 + i * 2.45, 4.75, 2.3, 1.85, [(head, 15, DARK, True), (body, 13, INK, False)], TINT, margin=0.16,
             anchor=MSO_ANCHOR.MIDDLE, gap=3, name=head)

    # 13 ---------------------------------------------------------------------------------------- comparison with baseline
    s = slide("Comparison with the baseline")
    cats = ["Most popular", "Global (baseline)", "RFM rules", "Taste rules", "Hybrid (proposed)"]
    colors = [GREY, GREY, ORANGE, TEAL, DENIM]
    vp = [pop(rp)["hit_rate_at_5_pct"]] + [cp[H][m] for m in order]
    vn = [pop(rc, "new_customers")["hit_rate_at_5_pct"], cc[HN]["global"], cc[HN]["taste"], cc[HN]["hybrid"]]
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, 0.6, 1.5, 6.0, 3.6, cats, [("Hit@5", vp, DENIM)],
          "Returning customers: exact article, Hit@5 (%)", "0.00", point_colors=colors,
          max_value=8).category_axis.reverse_order = True
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, 6.75, 1.5, 6.0, 3.6, ["Most popular", "Global (baseline)", "Taste rules",
                                                                 "Hybrid (proposed)"], [("Hit@5", vn, DENIM)],
          "New customers: product type, Hit@5 (%)", "0.00", point_colors=[GREY, GREY, TEAL, DENIM],
          max_value=60).category_axis.reverse_order = True
    for i, (big, small, fill) in enumerate((
            (f"{vp[1] / vp[0]:.0f}×", "as many hits as the most popular articles", DENIM),
            (f"{vp[4]:.2f}% ≈ {vp[1]:.2f}%", f"hybrid and baseline are about equal (margin ±{tol_p:.2f})", DARK),
            (f"+{vn[3] - vn[1]:.2f} pts", f"for new customers, product type only (margin ±{tol_new_c:.2f})", DENIM))):
        card(s, 0.6 + i * 4.1, 5.35, 3.85, 1.25, [(big, 26, WHITE, True), (small, 14, WHITE, False)], fill,
             anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER, gap=0, margin=0.1)

    # 14 ------------------------------------------------------------------------------------- visualisation and insights
    prof = sorted(taste["cluster_profiles"], key=lambda p: -p["customer_count"])
    secs = ["ladieswear", "divided", "lingeries_tights", "ladies_accessories", "menswear", "sport"]
    labels = ["Ladieswear", "Divided", "Innerwear", "Accessories", "Menswear", "Sport"]
    s = slide("Visualisation and insights")
    names = [f"{p['segment_name'].split(': ', 1)[-1].replace('Lingeries/Tights', 'Innerwear')} ({p['customer_share_pct']:.0f}%)" for p in prof]
    ser = [(lab, [100 * p.get("share_" + k, 0) for p in prof], c)
           for k, lab, c in zip(secs, labels, (DENIM, TC.ACCENT_6, TEAL, DARK, BLUE, ORANGE))]
    ser.append(("Other", [100 * (1 - sum(p.get("share_" + k, 0) for k in secs)) for p in prof], GREY))
    ch = chart(s, XL_CHART_TYPE.BAR_STACKED_100, 0.6, 1.5, 6.9, 5.1, names, ser,
               "What each taste segment buys (% of its pieces)", labels=False, legend=True, gap=45)
    ch.category_axis.reverse_order = True
    ch.plots[0].overlap = 100
    profiles = rfm["cluster_profiles"]
    big = max(profiles, key=lambda p: p["avg_monetary"])
    big_value = big["total_segment_recorded_value"] / sum(p["total_segment_recorded_value"] for p in profiles)
    lift = one[one["cooccurrence_count"] >= 1000].sort_values("lift", ascending=False).iloc[0]
    ins = [(f"{big['customer_share_pct']:.0f}% → {100 * big_value:.0f}%", f"{big['segment_name'].split(': ', 1)[-1]}: "
            f"{big['customer_share_pct']:.0f}% of customers bring {100 * big_value:.0f}% of the money"),
           (f"lift {lift.lift:,.0f}", f"{code[str(lift.antecedent_str).strip()][1]} → "
                                      f"{code[str(lift.consequent_str).strip()][1]}: two parts of one suit"),
           (f"{kpi['reorder_rate_pct']:.1f}%", "of articles are bought again, so the rules find pieces that match, not repeats")]
    for i, (b, t) in enumerate(ins):
        card(s, 7.8, 1.6 + i * 1.7, 4.9, 1.5, [(b, 24, DENIM, True), (t, 14, INK, False)], TINT, margin=0.22,
             anchor=MSO_ANCHOR.MIDDLE, gap=2)

    # 15 ----------------------------------------------------------------------------------------------------------- demo
    s = slide("Demo")
    for i, (head, body) in enumerate((("The Kaggle notebook", "The full run with its real output"),
                                      ("Choose a piece", "By type and colour, with the H&M photos"),
                                      ("See what goes with it", "And the five suggestions of the trained rules"),
                                      ("Check two pieces", "Are they bought together more than by chance?"),
                                      ("The results", "Every method on the same unseen baskets"))):
        y = 1.65 + i * 0.98
        card(s, 0.6, y, 0.62, 0.62, [(str(i + 1), 20, WHITE, True)], ORANGE, anchor=MSO_ANCHOR.MIDDLE,
             align=PP_ALIGN.CENTER, margin=0, gap=0, shape=MSO_SHAPE.OVAL, name="Step number")
        text(s, 1.45, y - 0.04, 4.6, 0.8, [(head, 18, DARK, True), (body, 15, INK, False)], gap=0, name=head)
    if (figs / "website_try_the_model.png").exists():
        picture(s, figs / "website_try_the_model.png", 6.4, 1.5, 6.35, 5.2,
                "The Try the model page of the website: a chosen piece and the clothes bought with it")

    # 16 ----------------------------------------------------------------------------------------------------- discussion
    w1, w4 = sp.loc[(100, 1)], sp.loc[(100, 4)]
    pcts = [25, 50, 100]
    s = slide("Discussion")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, 0.6, 1.5, 6.3, 4.0, [f"{p}% of customers" for p in pcts],
          [(f"{w} worker{'s' if w > 1 else ''}", [sp.loc[(p, w), "total_sec"] / 60 for p in pcts], c)
           for w, c in ((1, GREY), (2, ORANGE), (4, DENIM))], "Spark: whole workload (minutes)", "0", legend=True, gap=60)
    text(s, 0.6, 5.65, 6.3, 1.0, [(f"On all the data, 4 workers were {w4['speedup_vs_1_worker']:.2f}× faster than 1. Spark beat pandas "
                                   f"only there ({w4['spark_3_stage_sec']:.0f} s against {pdx.loc[100, 'total_sec']:.0f} s for "
                                   f"the shared steps).", 15, INK, False)])
    for i, (head, body, fill, col) in enumerate((
            ("Strengths", f"The rules get {vp[1] / vp[0]:.0f}× the hits of popular items, and taste segments help to guess the type "
                          f"for new customers ({cc[HN]['global']:.1f}% → {cc[HN]['hybrid']:.1f}%). One Spark SQL query became "
                          f"{tim['speedup_cold_vs_baseline']:.0f}× faster.", DENIM, WHITE),
            ("Limitations", "No rule fits almost two thirds of the baskets. The split is per customer, not by date, and popular "
                            "items count two years. One 4-core machine, not a cluster.", TINT, INK),
            ("Future work", "Split by date and learn each season separately, use the photos when no rule fits, and run on a "
                            "real cluster with live suggestions.", DARK, WHITE))):
        card(s, 7.2, 1.55 + i * 1.72, 5.5, 1.55, [(head, 18, col, True), (body, 14, col, False)], fill, margin=0.22,
             anchor=MSO_ANCHOR.MIDDLE, gap=2, name=head)

    # 17 ----------------------------------------------------------------------------------------------------- team roles
    s = slide("Team roles")
    for i, m in enumerate(team):
        card(s, 0.6 + i * 6.2, 1.7, 5.9, 4.2, [(m["name"], 24, WHITE if i == 0 else DARK, True),
                                               (f"ID {m['id']}", 16, WHITE if i == 0 else DENIM, True),
                                               (m.get("role", ""), 17, WHITE if i == 0 else INK, False)],
             DARK if i == 0 else TINT, margin=0.4, gap=10, anchor=MSO_ANCHOR.MIDDLE)

    # 18 ----------------------------------------------------------------------------------------------------- conclusion
    s = slide("Conclusion: one set of rules is enough, except for new customers", dark)
    place(s.shapes.title, 0.9, 0.9, 11.5, 1.7)
    sub = s.placeholders[1]
    sub._element.getparent().remove(sub._element)
    for i, (b, small) in enumerate(((f"{vp[1] / vp[0]:.0f}×", "the hits of the most popular articles"),
                                    (f"{cc[HN]['global']:.1f}% → {cc[HN]['hybrid']:.1f}%", "new customers, guessing the product type"),
                                    (f"{tx['rows'] / 1e6:.1f}M rows", f"cleaned, grouped and mined in {hours:.1f} hours with Spark"))):
        card(s, 0.9 + i * 3.95, 3.0, 3.6, 1.95, [(b, 28, WHITE, True), (small, 16, WHITE, False)], DENIM, margin=0.25,
             anchor=MSO_ANCHOR.MIDDLE, gap=2)
    text(s, 0.9, 5.4, 11.5, 1.2, [("For customers the shop knows, segments changed almost nothing. For new customers, taste "
                                   "segments help with the type of clothes but not with the exact piece.", 19, WHITE, False),
                                  ("Thank you. Any questions?", 20, WHITE, True)])

    # 19 ----------------------------------------------------------------------------------------------------- references
    from src.reporting.build_report import REFS
    s = slide("References")
    refs = sorted(re.sub(r"\*", "", r) for r in REFS.values())
    half = (len(refs) + 1) // 2
    for i, part in enumerate((refs[:half], refs[half:])):
        text(s, 0.6 + i * 6.15, 1.45, 5.95, 5.4, [(r, 10, INK, False) for r in part], gap=3, name="References")

    # 20 --------------------------------------------------------------------------------------------------------- backup
    s = slide("Backup: proof of the Spark run")
    if (figs / "spark_ui" / "spark_ui_executors.png").exists():
        picture(s, figs / "spark_ui" / "spark_ui_executors.png", 0.6, 1.5, 12.1, 4.6, "Spark UI executors page of the Kaggle run")
    if ui:
        text(s, 0.6, 6.3, 12.1, 0.5, f"Spark UI of the full Kaggle run: {n(ui['jobs'])} jobs, {n(ui['tasks'])} tasks, "
                                     f"{ui['failed_tasks']} failed, {ui['input_gib']:.0f} GiB read, {ui['cores']} cores, "
                                     f"{ui['duration_hours']:.1f} h.", 16, INK)

    out = resolve_path("05_Documentation/Presentation") / "Project_Presentation.pptx"
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return out


if __name__ == "__main__":
    print("Written:", build())
