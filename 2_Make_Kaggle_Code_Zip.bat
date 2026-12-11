@echo off
rem Do not leave __pycache__ folders in the project
set PYTHONDONTWRITEBYTECODE=1
title Make the code zip for Kaggle
cd /d "%~dp004_Source_Code"
echo Creating 07_Exports\retail_project_code.zip ...
echo.
python tools\make_kaggle_zip.py
echo.
echo Next: upload this zip to Kaggle as a dataset named retail-project-code (see README.md, "How to run").
explorer "%~dp007_Exports"
pause
