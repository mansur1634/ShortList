@echo off
setlocal
set "PY=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
"%PY%" -c "import flask" >nul 2>nul
if errorlevel 1 (
  echo  Packages are missing. Run Install.bat first.
  pause
  exit /b 1
)
cd /d "%~dp0webapp"
"%PY%" app.py
if errorlevel 1 pause
