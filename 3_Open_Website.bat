@echo off
rem Do not leave __pycache__ folders in the project
set PYTHONDONTWRITEBYTECODE=1
title Instacart project - website
cd /d "%~dp004_Source_Code"
echo Opening the website at http://localhost:8501
echo Keep this window open while you use the website. Close it to stop.
echo.
python -m streamlit run website/app.py
pause
