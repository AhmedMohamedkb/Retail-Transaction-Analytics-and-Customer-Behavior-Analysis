"""Make the zip to upload on e-learning, in a folder next to the project (..\\Submission).

CS455_E-Learning_Submission.zip (must stay under 20 MB) holds the report (PDF), the presentation and a short text
file with the Google Drive and GitHub links and how to run the project.

Run (from 04_Source_Code):  python -m tools.make_submission
"""

import zipfile
from pathlib import Path

# The project folder (two levels above this file) and the output folder next to it
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT.parent / "Submission"
# Where the full project can be found
DRIVE_LINK = "https://drive.google.com/drive/folders/1BbQLE7aBU37ScwW_1rYVyvY4iM0QUrNY?usp=sharing"
GITHUB_LINK = "https://github.com/AhmedMohamedkb/Retail-Transaction-Analytics-and-Customer-Behavior-Analysis"

# Text of the links file inside the zip
LINKS = f"""Retail Transaction Analytics and Customer Behavior Analysis
Big Data Analytics (CS455), MSA University - supervised by Dr. Rabab Nabawy

Team
  Ahmed Mohamed Mostafa   234465
  Yousseif Tamer          221313

In this zip
  Final_Report.pdf             the technical report (IEEE format)
  Project_Presentation.pptx    the presentation (speaker notes under each slide)

Full project (code, results, notebooks with the Kaggle run, documents, ready-to-run environment)
  Google Drive: {DRIVE_LINK}
  GitHub (code): {GITHUB_LINK}
  Website video tour: 09_Website_Video/Final_Website_Tour.mp4 in the Drive folder

How to run on any Windows PC (nothing to install, no Internet needed)
  1. Download the project from the Drive folder and unzip it to a short path, e.g. C:\\CS455_Project
  2. Double-click 3_Open_Website.bat  -> the dashboard opens in the browser (http://localhost:8501)
  3. Optional: double-click 4_Run_Tests.bat -> 32 automated tests (Spark, Delta Lake, models, website)
  The full pipeline runs on Kaggle (8.4 hours on all data): see README.md in the project.
"""


def elearning_zip() -> Path:
    """Report, presentation and the links file; checked to be under 20 MB."""
    path = OUT / "CS455_E-Learning_Submission.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        # The Overleaf PDF is the final report
        z.write(ROOT / "05_Documentation/Report/Overleaf_Version/overleaf_report.pdf", "Final_Report.pdf")
        z.write(ROOT / "05_Documentation/Presentation/Project_Presentation.pptx", "Project_Presentation.pptx")
        # Windows line endings so Notepad shows the lines correctly
        z.writestr("Project_Links_and_How_to_Run.txt", LINKS.replace("\n", "\r\n"))
    # Check the upload limit
    size = path.stat().st_size / 1e6
    print(f"{path.name}: {size:.1f} MB")
    if size >= 20:
        raise SystemExit("The e-learning zip is 20 MB or more.")
    return path


if __name__ == "__main__":
    # Create the Submission folder if needed, then build the zip
    OUT.mkdir(exist_ok=True)
    elearning_zip()
