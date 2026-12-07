@echo off
setlocal
cd /d "%~dp0"
echo.
echo  ShortList - one-time install
echo  ------------------------------
rem Pick the interpreter by running it: on a fresh Windows, "python" can be a Microsoft Store
rem placeholder that exists but is not Python. Needs 3.10 or newer.
set "PY="
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo  Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/
  echo  and tick "Add python.exe to PATH" in the installer, then run this again.
  echo  ^(If a Microsoft Store window opened, close it - that is a placeholder, not Python.^)
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo  Creating a private Python environment in .venv ...
  %PY% -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  Could not create the Python environment in .venv - see the text above.
  pause
  exit /b 1
)
echo  Installing packages ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo  Install failed. Copy the text above and ask for help.
  pause
  exit /b 1
)
echo.
echo  Done. Double-click "Start Review Dashboard.bat" to open the app.
echo  The first screen is the profile and resume setup.
pause
