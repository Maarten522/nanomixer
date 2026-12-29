"""Waar nanoMixer zijn bestanden vindt, als script en als geinstalleerde exe."""
from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))   # True in the PyInstaller exe

if FROZEN:
    # Program files are replaced by every update, so personal files live in %APPDATA%.
    RES_DIR = Path(sys._MEIPASS)
    DATA_DIR = Path(os.environ["APPDATA"]) / "nanoMixer"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
else:
    RES_DIR = DATA_DIR = Path(__file__).resolve().parent


def app_command() -> list[str]:
    """Command that starts the tray app without a console."""
    exe = Path(sys.executable)
    if FROZEN:
        return [str(exe.with_name("nanoMixer.exe"))]
    pyw = exe.with_name("pythonw.exe")
    return [str(pyw if pyw.exists() else exe), str(RES_DIR / "nanomixer.py")]
