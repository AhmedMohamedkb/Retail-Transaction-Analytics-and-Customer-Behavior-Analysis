Final technical report, in the course template (BigData_Project_Report_Template.docx, IEEE style, sections I-X).

- Final_Report.docx: the report to submit.
- figures/: the charts inside the report, drawn from 03_Results.

Every number in the report is read from 03_Results (the Kaggle runs), so it always matches the website.
To write it again after new results, from 04_Source_Code run:

    python -m src.reporting.build_report

It also uses the Spark UI screenshots in 03_Results/figures/spark_ui and the website screenshot
03_Results/figures/website_try_the_model.png. Team names, IDs, emails and responsibilities are in
04_Source_Code/config/settings.yaml (project.team).
