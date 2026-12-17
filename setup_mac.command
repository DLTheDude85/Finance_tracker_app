#!/bin/sh
# Double-click this file once to set up Finance Tracker on a Mac.
cd "$(dirname "$0")"
echo "Setting up Finance Tracker..."
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python was not found. Install it from https://www.python.org/downloads/ and run this again."
  read -r -p "Press Return to close." _
  exit 1
fi
python3 -m pip install --user -r requirements.txt || { echo "Installing packages failed."; read -r _; exit 1; }
python3 make_shortcut.py
echo "All set. Double-click 'Finance Tracker' on your desktop to open the app. Opening it now..."
python3 launch.py
