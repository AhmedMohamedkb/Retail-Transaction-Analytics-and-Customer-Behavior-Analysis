@echo off
setlocal
title Retail Transaction Analytics - automated tests
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"

rem Spark on Windows cannot start from a folder whose path has spaces or brackets, e.g. "(CS455)".
rem So the project folder gets a temporary drive letter (removed at the end), and everything runs from there.
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "DRV="
for %%D in (S T U V W X Y Z R Q P O N M) do if not defined DRV if not exist %%D:\ set "DRV=%%D:"
if not defined DRV goto :no_letter
subst %DRV% "%ROOT%"
set "BASE=%DRV%"
goto :letter_ready
:no_letter
set "BASE=%ROOT%"
:letter_ready

rem ---- Use the Python, Java and Spark that come with the project (08_Python_Environment) ----
set "ENV_DIR=%BASE%\08_Python_Environment"
set "PY=python"
if not exist "%ENV_DIR%\python\python.exe" goto :env_ready
set "PY=%ENV_DIR%\python\python.exe"
set "JAVA_HOME=%ENV_DIR%\java"
set "HADOOP_HOME=%ENV_DIR%\hadoop"
set "DELTA_JARS_DIR=%ENV_DIR%\spark_jars"
rem SPARK_HOME is given explicitly: otherwise PySpark finds it through the long path again
set "SPARK_HOME=%ENV_DIR%\python\Lib\site-packages\pyspark"
set "PATH=%ENV_DIR%\python;%ENV_DIR%\java\bin;%ENV_DIR%\hadoop\bin;%PATH%"
:env_ready
cd /d "%BASE%\04_Source_Code"

echo Running the 32 automated tests (Spark, Delta Lake, models, website). This takes about 2 minutes.
echo.
"%PY%" -s -B -m pytest tests -q -p no:cacheprovider
set "RESULT=%ERRORLEVEL%"

cd /d "%ROOT%"
if defined DRV subst %DRV% /d
echo.
pause
exit /b %RESULT%