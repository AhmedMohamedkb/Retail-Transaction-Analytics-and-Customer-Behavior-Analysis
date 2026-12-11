@echo off
rem Do not leave __pycache__ folders in the project
set PYTHONDONTWRITEBYTECODE=1
title Install requirements: Python packages, Java 17, Hadoop winutils (run once)
cd /d "%~dp004_Source_Code"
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
