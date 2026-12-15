"""Write the Overleaf (LaTeX, IEEEtran conference) version of the report from the Word report.

The text, tables and references are read from Final_Report.docx, so both versions always say the same thing.
Figures, tables, sections and references use LaTeX labels, so Overleaf numbers them by itself.

Run (from 04_Source_Code, after build_report):  python -m src.reporting.build_overleaf
Writes: 05_Documentation/Report/Overleaf_Version (main.tex, figures and overleaf_report.zip to upload)
"""

import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Dict, List

ROOT_DIR = Path(__file__).resolve().parents[2]            # 04_Source_Code
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from docx import Document
from docx.oxml.ns import qn

from src.reporting.build_report import FIGURES_DIR, REFS, WORD_DIR
from src.utils.config import load_config, resolve_path

OVERLEAF_DIR = "05_Documentation/Report/Overleaf_Version"

# The image of each figure, in the order of the report
IMAGES = ["fig_eda_baskets", "fig_eda_correlations", "fig_architecture", "fig_hit_at_5", "fig_scalability",
          "fig_taste_segments", "website_try_the_model", "spark_ui_jobs", "spark_ui_stages", "spark_ui_executors"]

# The three equations of Section VI, typeset as real LaTeX maths
EQUATIONS = [
    r"\mathrm{conf}'(A \rightarrow B) = \frac{n_{AB} + m \cdot \mathrm{conf}_{g}(A \rightarrow B)}{n_{A} + m}",
    r"\mathrm{Hit@}K = \frac{1}{|O|} \sum_{o \in O} \mathbf{1}\left[\mathrm{hidden}(o) \in \text{top-}K(o)\right]",
    r"S_{n} = \frac{T_{\mathrm{baseline}}}{T_{n}}",
]

PREAMBLE = r"""% Project report, IEEE conference format. Open in Overleaf and press Recompile (pdfLaTeX).
% Figures are in the folder figures/. Numbers of figures, tables, sections and references are automatic.
\documentclass[conference]{IEEEtran}
\IEEEoverridecommandlockouts
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{microtype}          % more even spaces between words
\usepackage{cite}
\usepackage{amsmath,amssymb,amsfonts}
\usepackage{graphicx}
\usepackage{textcomp}
\usepackage{xcolor}
\usepackage{array}
\usepackage[hyphens]{url}
\urlstyle{same}
\DeclareUrlCommand\path{\urlstyle{same}}
\graphicspath{{figures/}}
% Do not stretch the space between paragraphs to fill a column
\raggedbottom
% Less empty space around figures and tables
\setlength{\textfloatsep}{10pt plus 2pt minus 3pt}
\setlength{\floatsep}{8pt plus 2pt minus 2pt}
\setlength{\dbltextfloatsep}{10pt plus 2pt minus 3pt}
% At most two figures or tables at the top of a column, and always some text under them
\setcounter{topnumber}{2}
\renewcommand{\topfraction}{0.75}
\renewcommand{\textfraction}{0.2}
% A ticked box for the checklist
\newcommand{\tickedbox}{\makebox[1em][l]{\rlap{$\checkmark$}$\square$}}
% Table columns: L = left, C = centred, both with a fixed width (a fraction of the column); words are never split
\newcommand{\nosplit}{\hyphenpenalty=10000\exhyphenpenalty=10000}
\newcolumntype{L}[1]{>{\raggedright\nosplit\arraybackslash}m{\dimexpr #1\columnwidth-2\tabcolsep-1.5\arrayrulewidth\relax}}
\newcolumntype{C}[1]{>{\centering\nosplit\arraybackslash}m{\dimexpr #1\columnwidth-2\tabcolsep-1.5\arrayrulewidth\relax}}
\setlength{\tabcolsep}{3pt}
\renewcommand{\arraystretch}{1.15}
"""

CHARS = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
         "^": r"\textasciicircum{}", "\\": r"\textbackslash{}", "<": "$<$", ">": "$>$",
         "×": r"$\times$", "→": r"$\rightarrow$", "±": r"$\pm$", "≥": r"$\geq$", "≤": r"$\leq$", "∈": r"$\in$",
         "−": "$-$", "·": r"$\cdot$", "–": "--", "—": "---", " ": "~", "′": "$'$", "“": "``", "”": "''", "’": "'"}

# Things in the text that become LaTeX commands: links, file names, citations, and references to figures, tables, sections
TOKEN = re.compile(
    r"(?P<url>https?://[^\s;]+[^\s;.,)])"
    r"|(?P<doi>(?<=doi: )10\.\S+[^\s.])"
    r"|(?P<path>[\w./]*\w_[\w./]*\w|config/settings\.yaml|/kaggle/input/\.\.\.)"
    r"|(?P<cite>\[\d+\](?:, \[\d+\])*)"
    r"|(?P<figs>Figs\. (?P<f1>\d+)[–-](?P<f2>\d+))"
    r"|(?P<fig>Fig\. (?P<fn>\d+)(?P<fp>[ab]?))"
    r"|(?P<tab>Table (?P<tn>[IVX]+)\b)"
    r"|(?P<sec2>Sections (?P<s1>[IVX]+) and (?P<s2>[IVX]+)\b)"
    r"|(?P<sec>Section (?P<sn>[IVX]+)\b)")


class Tex:
    """Turns Word paragraphs into LaTeX."""

    def __init__(self, keys: List[str]):
        """keys: the citation keys in the order of the reference numbers."""
        self.keys = keys                                   # reference number -> citation key
        self.open_quote = False

    def plain(self, s: str) -> str:
        """Escape special characters; straight quotes become ``opening'' and closing quotes."""
        out = []
        for ch in s:
            if ch == '"':
                out.append("''" if self.open_quote else "``")
                self.open_quote = not self.open_quote
            else:
                out.append(CHARS.get(ch, ch))
        return "".join(out)

    def text(self, s: str) -> str:
        """Convert one Word paragraph to LaTeX: plain text, bold/italic parts and citations."""
        out, pos = [], 0
        for m in TOKEN.finditer(s):
            out.append(self.plain(s[pos:m.start()]))
            g = m.groupdict()
            if g["url"]:
                out.append(rf"\url{{{g['url']}}}")
            elif g["doi"] or g["path"]:
                out.append(rf"\path{{{g['doi'] or g['path']}}}")
            elif g["cite"]:
                out.append(r"\cite{" + ",".join(self.keys[int(n) - 1] for n in re.findall(r"\d+", g["cite"])) + "}")
            elif g["figs"]:
                out.append(rf"Figs.~\ref{{fig:{g['f1']}}}--\ref{{fig:{g['f2']}}}")
            elif g["fig"]:
                out.append(rf"Fig.~\ref{{fig:{g['fn']}}}{g['fp']}")
            elif g["tab"]:
                out.append(rf"Table~\ref{{tab:{g['tn']}}}")
            elif g["sec2"]:
                out.append(rf"Sections~\ref{{sec:{g['s1']}}} and~\ref{{sec:{g['s2']}}}")
            elif g["sec"]:
                out.append(rf"Section~\ref{{sec:{g['sn']}}}")
            pos = m.end()
        out.append(self.plain(s[pos:]))
        return "".join(out)

    def par(self, p, skip: int = 0, header: bool = False) -> str:
        """A paragraph with its bold, italic and subscript parts. skip = characters to leave out at the start."""
        self.open_quote = False
        parts = []                                         # neighbouring runs with the same look are joined first
        for r in p.findall(qn("w:r")):
            s = "".join("\t" if e.tag == qn("w:tab") else (e.text or "") for e in r if e.tag in (qn("w:t"), qn("w:tab")))
            if skip:
                s, skip = s[skip:], max(0, skip - len(s))
            pr = r.find(qn("w:rPr"))
            has = lambda t: pr is not None and pr.find(qn(t)) is not None
            va = pr.find(qn("w:vertAlign")) if pr is not None else None
            look = (has("w:b") and not header, has("w:i"), va is not None)
            if s:
                if parts and parts[-1][0] == look:
                    parts[-1][1] += s
                else:
                    parts.append([look, s])
        out = []
        for (bold, italic, sub), s in parts:
            lead, core, tail = re.match(r"(\s*)(.*?)(\s*)$", s, re.S).groups()
            t = f"$_{{{core}}}$" if sub else self.text(core)
            if bold and core:
                t = rf"\textbf{{{t}}}"
            if italic and core:
                t = rf"\textit{{{t}}}"
            out.append(lead + t + tail)
        t = re.sub(r"[ \t]+", " ", "".join(out)).strip()
        t = re.sub(r"\bconf\$_\{(\w+)\}\$", r"$\\mathrm{conf}_{\1}$", t)      # symbols with an index become real maths
        t = re.sub(r"\b([A-Za-z])\$_\{(\w+)\}\$", r"$\1_{\2}$", t)
        return re.sub(r"(^|[\s(])'(?=\w)", r"\1`", t)                          # opening single quote


def words(p) -> str:
    """The plain text of a paragraph."""
    return "".join(t.text or "" for t in p.iter(qn("w:t")))


def table(tex: Tex, tbl, number: str, title: str, note: str) -> List[str]:
    """A Word table as a LaTeX table with the same columns."""
    grid = [int(g.get(qn("w:w"))) for g in tbl.find(qn("w:tblGrid"))]
    total = sum(grid)
    first = "L"
    spec = "|" + "|".join(f"{first if i == 0 else 'C'}{{{w / total:.3f}}}" for i, w in enumerate(grid)) + "|"
    out = [r"\begin{table}[t]", rf"\caption{{{tex.text(title)}}}", rf"\label{{tab:{number}}}", r"\centering",
           r"\footnotesize", rf"\begin{{tabular}}{{{spec}}}", r"\hline"]
    for i, tr in enumerate(tbl.findall(qn("w:tr"))):
        cells = [tex.par(tc.find(qn("w:p")), header=i == 0) for tc in tr.findall(qn("w:tc"))]
        if i == 0:
            cells = [rf"\multicolumn{{1}}{{{'|' if j == 0 else ''}C{{{w / total:.3f}}}|}}{{\textbf{{{c}}}}}"
                     for j, (c, w) in enumerate(zip(cells, grid))]
        if len(cells) == 1:                                # a sub-heading row across the table
            cells = [rf"\multicolumn{{{len(grid)}}}{{|l|}}{{{cells[0]}}}"]
        out += [" & ".join(cells) + r" \\", r"\hline"]
    out.append(r"\end{tabular}")
    if note:
        out += [r"\par\vspace{2pt}", rf"\parbox{{\columnwidth}}{{\scriptsize {note}}}"]
    return out + [r"\end{table}", ""]


def build() -> Path:
    """Convert the Word report into main.tex, copy the figures and zip the Overleaf project."""
    proj = load_config()["project"]
    word = resolve_path(WORD_DIR) / "Final_Report.docx"
    if not word.exists():
        raise SystemExit("Run python -m src.reporting.build_report first.")
    out_dir, fig_dir = resolve_path(OVERLEAF_DIR), resolve_path(FIGURES_DIR)
    shutil.copy2(resolve_path("03_Results") / "figures" / "website_try_the_model.png", fig_dir)

    body = [el for el in Document(str(word)).element.body if el.tag in (qn("w:p"), qn("w:tbl"))]
    # Which citation key each number [1], [2] ... has in the Word report
    flat = lambda s: re.sub(r"[*\s]", "", s)
    by_text = {flat(v): k for k, v in REFS.items()}
    keys = [by_text[flat(re.sub(r"^\[\d+\]\s*", "", words(p)))] for p in body
            if p.tag == qn("w:p") and re.match(r"\[\d+\]", words(p))]
    tex = Tex(keys)

    doc: List[str] = [PREAMBLE + r"\begin{document}", ""]
    authors = []
    for m in proj["team"]:
        lines = [r"\textit{Faculty of Computer Science}", r"\textit{MSA University}", "Giza, Egypt", f"ID: {m['id']}"]
        if m.get("email"):
            lines.append(m["email"])
        authors.append(rf"\IEEEauthorblockN{{{m['name']}}}" + "\n" + r"\IEEEauthorblockA{" + " \\\\\n".join(lines) + "}")
    doc += [rf"\title{{{proj['title']}\\", r"{\footnotesize Big Data Analytics -- Project Technical Report}",
            r"\thanks{Supervised by Dr. Rabab Nabawy.}", "}", "", r"\author{" + "\n\\and\n".join(authors) + "\n}", "",
            r"\maketitle", ""]

    i, fig, eq, started, in_list, appendix = 0, 0, 0, False, False, False
    wide: List[str] = []                                   # Figs. 8-10, placed together after the checklist

    def close_list():
        """End the open bullet list, if there is one."""
        nonlocal in_list
        if in_list:
            doc.extend([r"\end{itemize}", ""])
            in_list = False

    while i < len(body):
        el = body[i]
        i += 1
        if el.tag == qn("w:tbl"):                          # the author block; other tables are read with their title
            continue
        s = words(el).strip()
        style = el.find(qn("w:pPr") + "/" + qn("w:pStyle"))
        style = style.get(qn("w:val")) if style is not None else ""
        if s.startswith("Abstract—"):
            doc += [r"\begin{abstract}", tex.par(el, skip=len("Abstract—")), r"\end{abstract}", ""]
            continue
        if s.startswith("Index Terms—"):
            doc += [r"\begin{IEEEkeywords}", tex.par(el, skip=len("Index Terms—")), r"\end{IEEEkeywords}", ""]
            started = True
            continue
        if not started:
            continue

        bullet = el.find(qn("w:pPr") + "/" + qn("w:numPr")) is not None
        check = s.startswith("☑")
        if not (bullet or check):
            close_list()

        if style == "Heading1":
            number, title = s.split(". ", 1)
            doc += ["", "% " + "=" * 70, f"% {number}. {title}", "% " + "=" * 70, rf"\section{{{tex.text(title)}}}", rf"\label{{sec:{number}}}"]
        elif style == "Heading2":
            doc.append(rf"\subsection{{{tex.text(s.split('. ', 1)[1])}}}")
        elif bullet or check:
            if not in_list:
                doc.append(r"\begin{itemize}" + (r"\raggedright" if check else ""))      # no stretched lines before links
                in_list = True
            doc.append((r"\item[\tickedbox] " + tex.par(el, skip=s.index("☑") + 2)) if check else r"\item " + tex.par(el))
        elif re.fullmatch(r"TABLE [IVX]+", s):             # number line, title line, table, optional note
            title, tbl = words(body[i]).strip(), body[i + 1]
            i += 2
            note = ""
            size = body[i].find(".//" + qn("w:sz")) if i < len(body) else None
            if size is not None and size.get(qn("w:val")) == "14":
                note = tex.par(body[i])
                i += 1
            doc += table(tex, tbl, s.split()[1], title, note)
        elif el.find(".//" + qn("w:drawing")) is not None:  # picture line, then its caption line
            fig += 1
            caption = tex.par(body[i], skip=len(f"Fig. {fig}. "))
            i += 1
            if appendix:                                   # the Spark UI screenshots: collected, placed at the end
                wide += [rf"\includegraphics[width=0.70\textwidth]{{{IMAGES[fig - 1]}.png}}", rf"\caption{{{caption}}}",
                         rf"\label{{fig:{fig}}}", r"\vspace{6pt}"]
                continue
            # the tall pictures are a little narrower, so that the references end before the appendix page
            width = {"website_try_the_model": r"0.76\columnwidth", "fig_eda_baskets": r"0.92\columnwidth",
                     "fig_hit_at_5": r"0.92\columnwidth", "fig_scalability": r"0.92\columnwidth"}.get(IMAGES[fig - 1], r"\columnwidth")
            doc += [r"\begin{figure}[t]", r"\centering", rf"\includegraphics[width={width}]{{{IMAGES[fig - 1]}.png}}",
                    rf"\caption{{{caption}}}", rf"\label{{fig:{fig}}}", r"\end{figure}", ""]
        elif re.search(r"\(\d\)$", s) and el.find(qn("w:pPr") + "/" + qn("w:tabs")) is not None:
            if doc and doc[-1] == "":                      # no empty line (new paragraph) before an equation
                doc.pop()
            doc += [r"\begin{equation}", EQUATIONS[eq], rf"\label{{eq:{eq + 1}}}", r"\end{equation}"]
            eq += 1
        elif s == "Team Contributions":
            doc += [r"\section*{Team Contributions}",
                    r"The main responsibilities are in Table~\ref{tab:VII}.", ""]
        elif s == "References":
            doc += ["% " + "=" * 70, "% References", "% " + "=" * 70, r"\begin{thebibliography}{00}", r"\raggedright"]
        elif re.match(r"\[\d+\]", s):
            n = int(re.match(r"\[(\d+)\]", s).group(1))
            doc.append(rf"\bibitem{{{keys[n - 1]}}} " + re.sub(r"^(\[\d+\]|\\cite\{\w+\})\s*", "", tex.par(el)))
            if n == len(keys):
                doc += [r"\end{thebibliography}", ""]
        elif s.startswith("Appendix:"):
            appendix = True
            doc += ["% " + "=" * 70, "% Appendix", "% " + "=" * 70, r"\clearpage", r"\onecolumn",
                    rf"\section*{{{tex.text(s)}}}", r"\small"]      # 9 pt, as in the course template
        elif s:
            t = tex.par(el)
            if "https://github.com" in s:                  # a long link: do not stretch the line before it
                t = r"{\raggedright " + t + r"\par}"
            doc += [(r"\noindent " if s.startswith("where ") else "") + t, ""]
    close_list()
    # The appendix has its own page in one column: checklist first, then the three screenshots, kept together
    doc += [r"\begin{figure}[!ht]", r"\centering", *wide[:-1], r"\end{figure}", "", r"\end{document}"]

    out_dir.mkdir(parents=True, exist_ok=True)
    main = out_dir / "main.tex"
    main.write_text("\n".join(doc) + "\n", encoding="utf-8", newline="\n")

    # One zip to upload to Overleaf: New Project -> Upload Project
    zpath = out_dir / "overleaf_report.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(main, "main.tex")
        for name in IMAGES:
            z.write(fig_dir / f"{name}.png", f"figures/{name}.png")
    return main


if __name__ == "__main__":
    print("Written:", build())
