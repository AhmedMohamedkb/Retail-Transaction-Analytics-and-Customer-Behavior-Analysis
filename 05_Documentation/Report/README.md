Final technical report, in two versions with the same text, tables and figures.

- Word_Version/: the course template (BigData_Project_Report_Template.docx) filled in. Final_Report.docx and its PDF.
- Overleaf_Version/: the same report in LaTeX with the IEEE conference template (IEEEtran): main.tex and figures/.

To open the LaTeX version: in Overleaf choose New Project -> Upload Project and upload Overleaf_Version/overleaf_report.zip.

The results are read from 03_Results (the Kaggle runs). To write both versions again, from 04_Source_Code run:

    python -m src.reporting.build_report      (Word, then save it as PDF from Word)
    python -m src.reporting.build_overleaf    (LaTeX, made from the Word version)

Building again overwrites changes made by hand. Team names, IDs, emails and responsibilities are in
04_Source_Code/config/settings.yaml (project.team).
