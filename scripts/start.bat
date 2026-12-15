@echo off
rem Start the desktop app (Electron starts and stops the Python backend itself).
cd /d "%~dp0\..\frontend"
if not exist node_modules call npm install
call npm run build || exit /b 1
call npm run build:electron || exit /b 1
npx electron .
