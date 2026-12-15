@echo off
setlocal
rem ---- Use the Python, Java and Spark that come with the project (08_Python_Environment) ----
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "ENV_DIR=%~dp008_Python_Environment"
set "PY=python"
if not exist "%ENV_DIR%\python\python.exe" goto :env_ready
set "PY=%ENV_DIR%\python\python.exe"
set "JAVA_HOME=%ENV_DIR%\java"
set "HADOOP_HOME=%ENV_DIR%\hadoop"
set "DELTA_JARS_DIR=%ENV_DIR%\spark_jars"
set "PATH=%ENV_DIR%\python;%ENV_DIR%\java\bin;%ENV_DIR%\hadoop\bin;%PATH%"
:env_ready
cd /d "%~dp004_Source_Code"
title Retail Transaction Analytics - website
echo Opening the website at http://localhost:8501 (it opens in your browser in a few seconds).
echo Keep this window open while you use the website. Close it to stop.
echo.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 7; Start-Process 'http://localhost:8501'"
"%PY%" -s -B -m streamlit run website/app.py --server.headless true --server.port 8501 --browser.gatherUsageStats false
pause