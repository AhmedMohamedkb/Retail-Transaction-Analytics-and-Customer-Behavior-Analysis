"""Make the two submission zips, in a folder next to the project (..\\Submission).

1. CS455_Big_Data_Analytics_E-Learning_Submission.zip (must stay under 20 MB, uploaded on e-learning):
   the report (PDF), the presentation, a Word file with the links and how to run the project, and the references.
2. CS455_Big_Data_Analytics_Full_Project.zip (uploaded on Google Drive): the whole project folder, without the git
   history, the unzipped CSV files (the dataset zip is kept) and Python caches.

Run (from 04_Source_Code):  python -m tools.make_submission
"""

import io
import sys
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

# The project folder (two levels above this file) and the output folder next to it
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "Submissions"
# File names of the two zips
ELEARNING_ZIP = "CS455_Big_Data_Analytics_E-Learning_Submission.zip"
FULL_ZIP = "CS455_Big_Data_Analytics_Full_Project.zip"
# Where the full project can be found
DRIVE_LINK = "https://drive.google.com/drive/folders/1BbQLE7aBU37ScwW_1rYVyvY4iM0QUrNY?usp=sharing"
GITHUB_LINK = "https://github.com/AhmedMohamedkb/Retail-Transaction-Analytics-and-Customer-Behavior-Analysis"
# Team members: name and student ID
TEAM = [("Ahmed Mohamed Mostafa", "234465"), ("Yousseif Tamer", "221313")]
# Folders and files left out of the full project zip
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".ipynb_checkpoints", "Submissions", "artifacts"}
SKIP_PATHS = {Path("01_Dataset") / "raw"}


def table(doc, rows, header):
    """A simple table with a bold header row."""
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Light Grid Accent 1"
    for cell, text in zip(t.rows[0].cells, header):
        cell.text = text
        cell.paragraphs[0].runs[0].bold = True
    for row in rows:
        cells = t.add_row().cells
        for cell, text in zip(cells, row):
            cell.text = text
    doc.add_paragraph()


def links_docx() -> bytes:
    """The Word file with the team, the zip contents, the links and how to run the project."""
    doc = Document()
    # Default font of the document
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    # Empty file properties: no personal or tool metadata
    doc.core_properties.author = doc.core_properties.last_modified_by = doc.core_properties.comments = ""
    doc.core_properties.title = "Project Links and How to Run"

    # Title block
    title = doc.add_heading("Retail Transaction Analytics and Customer Behavior Analysis", 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph("Big Data Analytics (CS455) · MSA University · Supervised by Dr. Rabab Nabawy")
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.runs[0].font.color.rgb = RGBColor(0x44, 0x55, 0x66)

    # Team
    doc.add_heading("Team", 1)
    table(doc, TEAM, ["Name", "Student ID"])

    # What is in this zip
    doc.add_heading("In this zip", 1)
    table(doc, [("1_Final_Report.pdf", "The technical report (IEEE format)"),
                ("2_Project_Presentation.pptx", "The presentation (19 parts + one backup slide)"),
                ("3_Project_Links_and_How_to_Run.docx", "This file"),
                ("4_References_2024-2026.docx", "The 19 references of the report, with a link to each paper"),
                ("5_Website_Video_Tour.mp4", "A 5.6-minute tour of all 8 pages of the website (720p)"),
                ("6_Project/", "The project: source code, the two Kaggle notebooks with their real output, the "
                               "results (tables, metrics, figures, logs) and the scripts to run it")],
          ["File", "What it is"])

    # How to run
    doc.add_heading("How to run the website from this zip (Windows, Python 3.10+)", 1)
    for step in ["Unzip, then open the 6_Project folder.",
                 "Double-click 1_Install_Requirements.bat once (installs the Python libraries).",
                 "Double-click 3_Open_Website.bat: the website opens in the browser (http://localhost:8501).",
                 "Optional: double-click 4_Run_Tests.bat to run the 32 automated tests "
                 "(Spark, Delta Lake, models, website)."]:
        doc.add_paragraph(step, style="List Number")
    doc.add_paragraph("Every page works from this zip except the \"Try the model\" page: its basket index is 245 MB, "
                      "too large for 20 MB. It is in the optional full copy below, and the video shows it.")

    # Optional extras
    doc.add_heading("Optional: full copy", 1)
    table(doc, [("Google Drive (full project, 1080p video, ready-to-run Python)", DRIVE_LINK),
                ("GitHub (code)", GITHUB_LINK)],
          ["Where", "Link"])
    doc.add_paragraph("The full Spark pipeline runs on Kaggle (5.3 hours on all 34.56 GB of H&M data); the steps are in "
                      "README.md in the project.")

    # Save to memory, so it can be written straight into the zip
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def project_files():
    """The project files that fit in the e-learning zip: code, notebooks with their Kaggle output, the result
    files the website reads (Parquet tables, metrics, figures, logs) and the launch scripts."""
    for name in ("README.md", "1_Install_Requirements.bat", "2_Make_Kaggle_Code_Zip.bat", "3_Open_Website.bat",
                 "4_Run_Tests.bat"):
        if (ROOT / name).exists():
            yield ROOT / name
    for folder, pattern in (("02_Notebooks", "*.ipynb"), ("04_Source_Code", "*"), ("03_Results/metrics", "*"),
                            ("03_Results/figures", "*"), ("03_Results/logs", "*"), ("03_Results/tables", "*.parquet")):
        for file in sorted((ROOT / folder).rglob(pattern)):
            rel = file.relative_to(ROOT)
            if file.is_file() and not any(part in SKIP_DIRS for part in rel.parts):
                yield file
    # The product photos the website shows (outer clothes only, about 2 MB)
    import pandas as pd
    sys.path.insert(0, str(ROOT / "04_Source_Code"))
    from website.components.ui import is_outerwear
    codes = set()
    for name in ("product_performance", "rule_item_lookup"):
        df = pd.read_parquet(ROOT / "03_Results/tables" / f"{name}.parquet")
        codes |= {str(c).zfill(10) for c, g, a, d in zip(df["article_code"], df["product_group"], df["aisle"],
                                                         df["department"]) if is_outerwear(g, a, d)}
    for code in sorted(codes):
        photo = ROOT / "03_Results/images" / f"{code}.jpg"
        if photo.exists():
            yield photo


def elearning_zip() -> Path:
    """Everything the course asks for in one zip under 20 MB: report, presentation, links, references, the website
    video (720p) and the project itself (code, notebooks, results)."""
    path = OUT / ELEARNING_ZIP
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        # Numbered names, so the files are listed in reading order
        z.write(ROOT / "05_Documentation/Report/Word_Version/Final_Report.pdf", "1_Final_Report.pdf")
        z.write(ROOT / "05_Documentation/Presentation/Project_Presentation.pptx", "2_Project_Presentation.pptx")
        z.writestr("3_Project_Links_and_How_to_Run.docx", links_docx())
        z.write(ROOT / "06_Related_Work/References_2024-2026.docx", "4_References_2024-2026.docx")
        z.write(ROOT / "09_Website_Video/Final_Website_Tour_720p.mp4", "5_Website_Video_Tour.mp4")
        for file in project_files():
            z.write(file, f"6_Project/{file.relative_to(ROOT).as_posix()}")
    # Check the upload limit
    size = path.stat().st_size / 1e6
    print(f"{path.name}: {size:.1f} MB")
    if size >= 20:
        raise SystemExit("The e-learning zip is 20 MB or more.")
    return path


def full_project_zip() -> Path:
    """The whole project folder in one zip (for Google Drive)."""
    path = OUT / FULL_ZIP
    top = "CS455_Big_Data_Analytics_Project"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for file in sorted(ROOT.rglob("*")):
            rel = file.relative_to(ROOT)
            # Skip git history, caches and the unzipped CSV files
            if any(part in SKIP_DIRS for part in rel.parts) or any(rel.is_relative_to(p) for p in SKIP_PATHS):
                continue
            if file.is_file():
                z.write(file, f"{top}/{rel.as_posix()}")
    print(f"{path.name}: {path.stat().st_size / 1e6:.0f} MB")
    return path


if __name__ == "__main__":
    # Create the Submission folder if needed, then build both zips
    OUT.mkdir(exist_ok=True)
    elearning_zip()
    full_project_zip()
