@echo off
title Finance Tracker setup
cd /d "%~dp0"
echo Setting up Finance Tracker...
echo.
python --version >nul 2>nul
if errorlevel 1 (
  echo Python was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
  echo then double-click this file again.
  echo.
  pause
  exit /b 1
)
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Installing the needed packages failed. Check your internet connection and try again.
  pause
  exit /b 1
)
echo.
python make_shortcut.py
echo.
echo All set. Double-click "Finance Tracker" on your desktop to open the app.
echo Opening it now...
start "" pythonw launch.py
timeout /t 5 >nul
