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
title Make the code zip for Kaggle
echo Creating 07_Exports\retail_project_code.zip ...
echo.
"%PY%" -s -B tools\make_kaggle_zip.py
echo.
echo Next: upload this zip to Kaggle as a dataset named retail-project-code (see README.md, "How to run").
explorer "%~dp007_Exports"
pause