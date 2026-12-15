@echo off
rem One-time setup (Windows): Python venv + backend deps + frontend deps.
cd /d "%~dp0\.."
python -m venv backend\.venv || goto :err
backend\.venv\Scripts\python -m pip install --upgrade pip
backend\.venv\Scripts\pip install -r backend\requirements.txt || goto :err
cd frontend && call npm install || goto :err
echo Setup complete. Start with: scripts\start.bat
exit /b 0
:err
echo Setup failed.
exit /b 1
