"""Open Finance Tracker: start the app in the background (no terminal window)
if it isn't already running, then open it in your web browser.

The desktop shortcut made by setup runs this file. To stop the app, click
"Quit app" in the dashboard's side menu.

    python launch.py          # your finances
    python launch.py --demo   # the demo with made-up data (runs separately)
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEMO = "--demo" in sys.argv
PORT = 8502 if DEMO else 8501
URL = f"http://localhost:{PORT}"
LOG = ROOT / "data" / ("demo.log" if DEMO else "app.log")


def running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def python_exe() -> str:
    """The console python next to this interpreter (pythonw.exe can't run Streamlit)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def tell(msg: str) -> None:
    """Show a message even when there's no terminal (double-clicked shortcut)."""
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("Finance Tracker", msg)
        root.destroy()
    except Exception:
        print(msg, file=sys.stderr)


def start() -> None:
    LOG.parent.mkdir(exist_ok=True)
    cmd = [python_exe(), "-m", "streamlit", "run", str(ROOT / "app.py"),
           "--server.port", str(PORT), "--server.headless", "true",
           "--server.address", "localhost"]  # only reachable from this computer
    kw = {"env": {**os.environ, "FINANCE_TRACKER_DEMO": "1" if DEMO else "0"}}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000 | 0x00000200  # no window, own process group
    else:
        kw["start_new_session"] = True
    with open(LOG, "w", encoding="utf-8") as log:
        subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)


def main() -> int:
    if not running():
        start()
        for _ in range(60):  # wait up to 30 seconds
            if running():
                break
            time.sleep(0.5)
        else:
            tell("Finance Tracker didn't start.\n\nIf this is the first time, run the setup again. "
                 f"Details are in:\n{LOG}")
            return 1
    webbrowser.open(URL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
