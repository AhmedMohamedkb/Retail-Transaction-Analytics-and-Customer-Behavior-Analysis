"""Fill the course's IEEE report template (BigData_Project_Report_Template.docx) without changing its look.

The template already has the title block, the section headings I-X, the tables and the reference list, all with
blue italic guidance text in [brackets]. This module copies the formatting of the template's own paragraphs and
tables (font, size, spacing, borders) for every new paragraph, table and figure, and removes the guidance text.
"""

import copy
import re
from pathlib import Path
from typing import List, Optional, Sequence

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from docx.text.paragraph import Paragraph

GUIDANCE_COLOR = "1F4E79"          # the blue colour of the template's guidance text
COLUMN_WIDTH_IN = 3.4              # one of the two text columns is 3.5 inches wide
ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV"]


def _text(p) -> str:
    """All the text of a <w:p> element."""
    return "".join(t.text or "" for t in p.iter(qn("w:t")))


def _clean_rpr(rpr):
    """A copy of a run's formatting without the guidance look (italic + blue)."""
    rpr = copy.deepcopy(rpr) if rpr is not None else OxmlElement("w:rPr")
    for tag in ("w:i", "w:iCs", "w:color"):
        for el in rpr.findall(qn(tag)):
            rpr.remove(el)
    return rpr


def _set(rpr, tag: str, on: bool = True, val: Optional[str] = None):
    """Switch a run property (bold, italic, smallCaps, size ...) on, off, or to a value."""
    for el in rpr.findall(qn(tag)):
        rpr.remove(el)
    if on:
        el = OxmlElement(tag)
        if val is not None:
            el.set(qn("w:val"), val)
        # rPr children have a fixed order in the Word schema; size/position elements go last, the rest first
        if tag in ("w:sz", "w:szCs", "w:vertAlign"):
            rpr.append(el)
        else:
            fonts = rpr.find(qn("w:rFonts"))
            if fonts is not None:
                fonts.addnext(el)
            else:
                rpr.insert(0, el)
    return rpr


def _order_rpr(rpr):
    """Put the run properties in the order Word expects (fonts, bold, italic, caps, colour, size, superscript)."""
    order = ["w:rFonts", "w:b", "w:bCs", "w:i", "w:iCs", "w:caps", "w:smallCaps", "w:color", "w:sz", "w:szCs",
             "w:vertAlign"]
    rank = {qn(t): i for i, t in enumerate(order)}
    kids = sorted(list(rpr), key=lambda e: rank.get(e.tag, 99))
    for k in list(rpr):
        rpr.remove(k)
    for k in kids:
        rpr.append(k)
    return rpr


class IEEETemplate:
    """The template document plus helpers to write into it in the template's own style."""

    def __init__(self, template_path: Path):
        """Open the template and start the table and figure counters at zero."""
        self.doc = Document(str(template_path))
        self.body = self.doc.element.body
        self.table_no = 0          # tables and figures are numbered in order of appearance (IEEE rule)
        self.fig_no = 0
        self.eq_no = 0
        # Keep a copy of one template paragraph of each kind; new paragraphs copy their formatting
        self.proto = {
            "body": self._copy("[Introduce the problem"),
            "body_plain": self._copy("The main contributions"),
            "bullet": self._copy("A scalable big data pipeline"),
            "table_no": self._copy("TABLE I"),
            "table_title": self._copy("Dataset Characteristics"),
            "fig_caption": self._copy("Fig. 1."),
            "equation": self._copy("[Equation"),
            "reference": self._copy("[1]"),
            "check": self._copy("☐\tLink to code repository"),
            "small_center": self._copy("Supervised by"),
        }
        tables = self.doc.tables
        self.proto_table = copy.deepcopy(tables[1]._tbl)       # Table I: bordered, grey header row
        self.proto_figure_box = tables[2]._tbl                 # the dashed "insert diagram" box (Fig. 1)

    # ----------------------------------------------------------------------------------------------- finding
    def find(self, starts_with: str, after=None, exact: bool = False):
        """The first paragraph whose text starts with (or, with exact=True, equals) the given words."""
        seen = after is None
        for el in self.body.iterchildren():
            if not seen:
                seen = el is after
                continue
            if el.tag != qn("w:p"):
                continue
            text = _text(el).strip()
            if (text == starts_with) if exact else text.startswith(starts_with):
                return el
        raise KeyError(f"Template paragraph not found: {starts_with!r}")

    def _copy(self, starts_with: str):
        """A copy of a template paragraph, used as a model for a new one."""
        return copy.deepcopy(self.find(starts_with))

    def tables_after(self, el) -> List:
        """All tables that come after an element, in order."""
        out, seen = [], False
        for child in self.body.iterchildren():
            if child is el:
                seen = True
            elif seen and child.tag == qn("w:tbl"):
                out.append(child)
        return out

    @staticmethod
    def remove(el) -> None:
        """Delete an element from the document."""
        el.getparent().remove(el)

    # ----------------------------------------------------------------------------------------------- runs
    def _runs(self, proto_p, text: str, size: Optional[int] = None, italic=False, bold=False, smallcaps=False):
        """Runs for a text in the style of a template paragraph. **bold**, *italic* and x^{sup} are supported."""
        first = proto_p.find(".//" + qn("w:r"))
        base = _clean_rpr(first.find(qn("w:rPr")) if first is not None else None)
        if size is not None:
            _set(base, "w:sz", True, str(size))
            _set(base, "w:szCs", True, str(size))
        for flag, tags in ((italic, ("w:i", "w:iCs")), (bold, ("w:b", "w:bCs")), (smallcaps, ("w:smallCaps",))):
            for t in tags:
                _set(base, t, flag)
        runs = []
        for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*|\^\{[^}]+\}|_\{[^}]+\})", text):
            if not part:
                continue
            rpr = copy.deepcopy(base)
            if part.startswith("**"):
                part = part[2:-2]
                _set(rpr, "w:b"), _set(rpr, "w:bCs")
            elif part.startswith("*"):
                part = part[1:-1]
                _set(rpr, "w:i"), _set(rpr, "w:iCs")
            elif part.startswith("^{") or part.startswith("_{"):
                _set(rpr, "w:vertAlign", True, "superscript" if part[0] == "^" else "subscript")
                part = part[2:-1]
            r = OxmlElement("w:r")
            r.append(_order_rpr(rpr))
            for i, chunk in enumerate(part.split("\t")):     # tabs become real tab stops
                if i:
                    r.append(OxmlElement("w:tab"))
                t = OxmlElement("w:t")
                t.set(qn("xml:space"), "preserve")
                t.text = chunk
                r.append(t)
            runs.append(r)
        return runs

    def par(self, kind: str, text: str = "", **fmt):
        """A new paragraph that looks like the template paragraph of this kind."""
        proto = self.proto[kind]
        p = OxmlElement("w:p")
        ppr = proto.find(qn("w:pPr"))
        if ppr is not None:
            p.append(copy.deepcopy(ppr))
        for r in self._runs(proto, text, **fmt):
            p.append(r)
        return p

    def set_text(self, p, text: str, kind: Optional[str] = None, **fmt) -> None:
        """Replace the text of an existing template paragraph, keeping its paragraph settings."""
        proto = self.proto[kind] if kind else copy.deepcopy(p)
        for r in p.findall(qn("w:r")):
            p.remove(r)
        for r in self._runs(proto, text, **fmt):
            p.append(r)

    def fill_guidance(self, p, text: str, keep_bold: bool = False) -> None:
        """Replace only the blue guidance runs of a paragraph (e.g. after 'Abstract—' or '☐') with real text."""
        guide = [r for r in p.findall(qn("w:r"))
                 if (c := r.find(qn("w:rPr") + "/" + qn("w:color"))) is not None and c.get(qn("w:val")) == GUIDANCE_COLOR]
        if not guide:
            return
        fake = OxmlElement("w:p")                             # a one-run paragraph that carries the guidance format
        fake.append(copy.deepcopy(guide[0]))
        for r in guide:
            p.remove(r)
        for r in self._runs(fake, text, bold=keep_bold):
            p.append(r)

    # ----------------------------------------------------------------------------------------------- blocks
    @staticmethod
    def put_before(anchor, elements: Sequence) -> None:
        """Insert elements, in order, just before an anchor element."""
        for el in elements:
            anchor.addprevious(el)

    def paragraphs(self, texts: Sequence[str], kind: str = "body") -> List:
        """Add several paragraphs of the same kind (empty ones are skipped)."""
        return [self.par(kind, t) for t in texts if t]

    def bullets(self, texts: Sequence[str]) -> List:
        """Add a bullet list (empty items are skipped)."""
        return [self.par("bullet", t) for t in texts if t]

    def equation(self, formula: str) -> List:
        """An equation centred in the column with its number at the right edge, e.g. 'S = T1 / Tn    (1)'."""
        self.eq_no += 1
        p = self.par("equation", f"\t{formula}\t({self.eq_no})", size=20, italic=False)
        ppr = p.find(qn("w:pPr"))
        tabs = ppr.find(qn("w:tabs"))
        for t in list(tabs):
            tabs.remove(t)
        for kind, pos in (("center", "2520"), ("right", "5040")):   # middle and right edge of the 3.5-inch column
            t = OxmlElement("w:tab")
            t.set(qn("w:val"), kind)
            t.set(qn("w:pos"), pos)
            tabs.append(t)
        ppr.find(qn("w:jc")).set(qn("w:val"), "left")
        return [p]

    def table(self, title: str, header: Sequence[str], rows: Sequence[Sequence], widths: Sequence[int],
              total_width: int = 5040, align_first_left: bool = True, bold_last_row: bool = False,
              note: str = "") -> List:
        """TABLE N + title + a bordered table in the template's table style (widths in twips, 1440 = 1 inch)."""
        self.table_no += 1
        no = self.par("table_no", f"TABLE {ROMAN[self.table_no]}")
        ttl = self.par("table_title", title)
        tbl = copy.deepcopy(self.proto_table)
        tbl.find(qn("w:tblPr")).find(qn("w:tblW")).set(qn("w:w"), str(total_width))
        grid = tbl.find(qn("w:tblGrid"))
        for g in list(grid):
            grid.remove(g)
        for w in widths:
            g = OxmlElement("w:gridCol")
            g.set(qn("w:w"), str(w))
            grid.append(g)
        trs = tbl.findall(qn("w:tr"))
        head_proto, body_proto = trs[0], trs[1]
        for tr in trs:
            tbl.remove(tr)
        tbl.append(self._row(head_proto, header, widths, True, align_first_left=False))
        for i, row in enumerate(rows):
            bold = bold_last_row and i == len(rows) - 1
            tbl.append(self._row(body_proto, row, widths, False, align_first_left, bold))
        # Keep the whole table in one place: rows never split, and every row stays with the next one
        trs = tbl.findall(qn("w:tr"))
        for k, tr in enumerate(trs):
            trpr = tr.find(qn("w:trPr"))
            if trpr is None:
                trpr = OxmlElement("w:trPr")
                tr.insert(0, trpr)
            trpr.insert(0, OxmlElement("w:cantSplit"))
            if k < len(trs) - 1 or note:                        # the last row stays with the note under the table
                for p in tr.iter(qn("w:p")):
                    ppr = p.find(qn("w:pPr"))
                    ppr.insert(0, OxmlElement("w:keepNext"))
        out = [no, ttl, tbl]
        if note:
            out.append(self.par("fig_caption", note, size=14))
        return out

    def _row(self, proto_tr, values, widths, header: bool, align_first_left: bool, bold: bool = False):
        """One table row built from a template row (keeps borders, shading and cell margins)."""
        tr = copy.deepcopy(proto_tr)
        cells = tr.findall(qn("w:tc"))
        proto_tc = cells[0] if header else cells[1]
        for tc in cells:
            tr.remove(tc)
        if not header and len(values) > 1 and not any(str(v) for v in values[1:]):
            tc = copy.deepcopy(proto_tc)                         # a sub-heading row: one cell across the table
            pr = tc.find(qn("w:tcPr"))
            pr.find(qn("w:tcW")).set(qn("w:w"), str(sum(widths)))
            span = OxmlElement("w:gridSpan")
            span.set(qn("w:val"), str(len(widths)))
            pr.find(qn("w:tcW")).addnext(span)
            p = tc.find(qn("w:p"))
            p.find(qn("w:pPr")).find(qn("w:jc")).set(qn("w:val"), "left")
            run_proto = copy.deepcopy(p)
            for r in p.findall(qn("w:r")):
                p.remove(r)
            for r in self._runs(run_proto, str(values[0])):
                p.append(r)
            tr.append(tc)
            return tr
        for j, (val, w) in enumerate(zip(values, widths)):
            tc = copy.deepcopy(proto_tc)
            tc.find(qn("w:tcPr")).find(qn("w:tcW")).set(qn("w:w"), str(w))
            p = tc.find(qn("w:p"))
            jc = p.find(qn("w:pPr")).find(qn("w:jc"))
            jc.set(qn("w:val"), "left" if (j == 0 and align_first_left and not header) else "center")
            run_proto = copy.deepcopy(p)
            for r in p.findall(qn("w:r")):
                p.remove(r)
            for r in self._runs(run_proto, str(val), bold=bold or header):
                p.append(r)
            tr.append(tc)
        return tr

    def figure(self, image: Path, caption: str, width_in: float = COLUMN_WIDTH_IN) -> List:
        """A centred picture and its caption 'Fig. N. ...' under it."""
        self.fig_no += 1
        holder = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        keep = OxmlElement("w:keepNext")                      # keep the picture on the same page as its caption
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:before"), "120")
        spacing.set(qn("w:after"), "0")
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), "center")
        ppr.append(keep), ppr.append(spacing), ppr.append(jc)
        holder.append(ppr)
        Paragraph(holder, self.doc._body).add_run().add_picture(str(image), width=Inches(width_in))
        cap = self.par("fig_caption", f"Fig. {self.fig_no}. {caption}")
        return [holder, cap]

    # ----------------------------------------------------------------------------------------------- page layout
    def one_column_from(self, anchor) -> None:
        """End the two-column part just before an anchor and continue on a new page in one column."""
        last = self.body.find(qn("w:sectPr"))                  # settings of the last section (two columns)
        two_col = copy.deepcopy(last)
        holder = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        ppr.append(two_col)
        holder.append(ppr)
        anchor.addprevious(holder)                            # the text before the anchor stays in two columns
        cols = last.find(qn("w:cols"))
        cols.set(qn("w:num"), "1")
        typ = last.find(qn("w:type"))
        typ.set(qn("w:val"), "continuous")                    # lets Word balance the two columns before it
        ppr_a = anchor.find(qn("w:pPr"))
        ppr_a.insert(1 if ppr_a.find(qn("w:keepNext")) is not None else 0, OxmlElement("w:pageBreakBefore"))

    def tidy(self) -> None:
        """Clean spacing: small gaps instead of the template's empty lines, and hyphenation so that justified
        lines in the narrow columns are not stretched."""
        for p in self.body.findall(qn("w:p")):
            if _text(p).strip() or p.find(".//" + qn("w:drawing")) is not None or p.find(".//" + qn("w:sectPr")) is not None:
                continue
            for child in list(p):                               # an empty line becomes a 6-point gap
                p.remove(child)
            ppr = OxmlElement("w:pPr")
            sp = OxmlElement("w:spacing")
            for k, v in (("before", "0"), ("after", "0"), ("line", "120"), ("lineRule", "exact")):
                sp.set(qn("w:" + k), v)
            ppr.append(sp)
            p.append(ppr)
        # No automatic hyphens inside tables, or in paragraphs with links (a hyphen would change the link)
        whole = [p for t in self.body.iter(qn("w:tbl")) for p in t.iter(qn("w:p"))]
        whole += [p for p in self.body.findall(qn("w:p")) if "http" in _text(p) or re.match(r"\[\d+\]", _text(p))]
        for p in whole:
            ppr = p.find(qn("w:pPr"))
            el = OxmlElement("w:suppressAutoHyphens")
            before = next((c for c in ppr if c.tag in {qn(t) for t in ("w:spacing", "w:ind", "w:jc", "w:rPr")}), None)
            before.addprevious(el) if before is not None else ppr.append(el)
        for p in self.body.findall(qn("w:p")):                  # slightly tighter reference list
            if re.match(r"\[\d+\]", _text(p)):
                p.find(qn("w:pPr")).find(qn("w:spacing")).set(qn("w:after"), "20")
        settings = self.doc.settings.element
        for tag, val in (("w:autoHyphenation", "true"), ("w:consecutiveHyphenLimit", "2"), ("w:doNotHyphenateCaps", "true")):
            for old in settings.findall(qn(tag)):
                settings.remove(old)
        tab = settings.find(qn("w:defaultTabStop"))
        new = []
        for tag, val in (("w:autoHyphenation", "true"), ("w:consecutiveHyphenLimit", "2"), ("w:doNotHyphenateCaps", "true")):
            el = OxmlElement(tag)
            el.set(qn("w:val"), val)
            new.append(el)
        if tab is not None:
            for el in reversed(new):
                tab.addnext(el)
        else:                                                   # these settings come right before the compatibility block
            anchor = settings.find(qn("w:compat"))
            for el in new:
                anchor.addprevious(el) if anchor is not None else settings.append(el)
        # Hyphenation works only when the text language is known
        for rpr in self.doc.styles.element.iter(qn("w:rPrDefault")):
            r = rpr.find(qn("w:rPr"))
            if r is not None and r.find(qn("w:lang")) is None:
                lang = OxmlElement("w:lang")
                lang.set(qn("w:val"), "en-GB")
                r.append(lang)

    @staticmethod
    def align_left(elements) -> List:
        """Left-align paragraphs that hold long links, so that Word does not stretch the line before the link."""
        for p in elements:
            p.find(qn("w:pPr")).find(qn("w:jc")).set(qn("w:val"), "left")
        return elements

    def save(self, path: Path) -> None:
        """Clear the personal metadata, tidy the layout and save the file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.core_properties.author = ""                  # no personal metadata in the file
        self.doc.core_properties.last_modified_by = ""
        self.doc.core_properties.comments = ""
        self.doc.save(str(path))
