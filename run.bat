@echo off
REM Start Touchline on http://127.0.0.1:8000
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Creating virtual environment...
  python -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
set PYTHONIOENCODING=utf-8
.venv\Scripts\python -m touchline.server
