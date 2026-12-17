"""Put a "Finance Tracker" icon on your desktop (and in the Start menu on Windows).
Run by setup_windows.bat / setup_mac.command; safe to run again."""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "Finance Tracker"


def windows() -> list[Path]:
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
    made = []
    ps_paths = {
        "Desktop": "[Environment]::GetFolderPath('Desktop')",   # works with OneDrive desktops too
        "Programs": "[Environment]::GetFolderPath('Programs')",  # Start menu
    }
    for label, expr in ps_paths.items():
        script = (
            f"$dir = {expr}; $lnk = Join-Path $dir '{NAME}.lnk';"
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk);"
            f"$s.TargetPath = '{pythonw}';"
            f"$s.Arguments = '\"{ROOT / 'launch.py'}\"';"
            f"$s.WorkingDirectory = '{ROOT}';"
            f"$s.IconLocation = '{ROOT / 'assets' / 'icon.ico'}';"
            "$s.Description = 'Open Finance Tracker';"
            "$s.Save(); Write-Output $lnk"
        )
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                             capture_output=True, text=True)
        if out.returncode == 0 and out.stdout.strip():
            made.append(Path(out.stdout.strip()))
    return made


def mac() -> list[Path]:
    path = Path.home() / "Desktop" / f"{NAME}.command"
    path.write_text(
        "#!/bin/sh\n"
        f'cd "{ROOT}"\n'
        f'"{sys.executable}" launch.py\n'
        # close the Terminal window this opened
        "osascript -e 'tell application \"Terminal\" to close (every window whose name contains "
        "\"Finance Tracker\")' >/dev/null 2>&1 &\n"
        "exit 0\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return [path]


def linux() -> list[Path]:
    desk = Path.home() / "Desktop"
    desk.mkdir(exist_ok=True)
    path = desk / "finance-tracker.desktop"
    path.write_text(
        "[Desktop Entry]\nType=Application\n"
        f"Name={NAME}\nExec=\"{sys.executable}\" \"{ROOT / 'launch.py'}\"\n"
        f"Path={ROOT}\nIcon={ROOT / 'assets' / 'icon.png'}\nTerminal=false\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return [path]


def main() -> int:
    if os.name == "nt":
        made = windows()
    elif sys.platform == "darwin":
        made = mac()
    else:
        made = linux()
    if not made:
        print("Couldn't create the shortcut. You can still start the app by double-clicking launch.py.")
        return 1
    for p in made:
        print(f"Created: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
