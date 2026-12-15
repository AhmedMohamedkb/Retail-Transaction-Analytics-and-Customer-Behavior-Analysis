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
title Install requirements (only for a PC without 08_Python_Environment)
if exist "%ENV_DIR%\python\python.exe" (
    echo Nothing to install: the project already contains Python, Java and Spark in 08_Python_Environment.
    pause
    exit /b 0
)
echo [1/3] Installing Python packages...
python -m pip install -r requirements.txt install-jdk
echo.
echo [2/3] Java 17 (into %USERPROFILE%\.jdk if missing)...
python -c "import jdk; from pathlib import Path; p = Path.home()/'.jdk'; print('Java already installed:', list(p.glob('jdk-17*'))) if p.exists() and list(p.glob('jdk-17*')) else print('Installed Java:', jdk.install('17'))"
echo.
echo [3/3] Hadoop winutils for Windows (into %USERPROFILE%\.hadoop\bin)...
python -c "from pathlib import Path; import requests; hbin = Path.home()/'.hadoop'/'bin'; hbin.mkdir(parents=True, exist_ok=True); base='https://raw.githubusercontent.com/cdarlint/winutils/master/hadoop-3.3.5/bin'; [((hbin/f).write_bytes(requests.get(f'{base}/{f}',timeout=20).content), print('Ready:', hbin/f)) for f in ['winutils.exe','hadoop.dll'] if not (hbin/f).exists()]; print('winutils ready at:', hbin)"
echo.
echo Setup finished.
pause