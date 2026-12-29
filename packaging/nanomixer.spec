# PyInstaller-recept: maakt dist/nanoMixer/ met nanoMixer.exe (tray) en nanoMixer-cli.exe (--list, --monitor).
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "packaging" / "nanomixer.ico")
VERSION = re.search(r'^VERSION = "([\d.]+)"', (ROOT / "nanomixer.py").read_text(encoding="utf-8"), re.M)[1]
numbers = tuple((list(map(int, VERSION.split("."))) + [0] * 4)[:4])

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "nanoMixer"),   # the name Task Manager shows
            StringStruct("ProductName", "nanoMixer"),
            StringStruct("CompanyName", "Maarten Van der Schueren"),
            StringStruct("FileVersion", VERSION),
            StringStruct("ProductVersion", VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "nanomixer.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "config.example.yaml"), "."), (str(ROOT / "LICENSE"), ".")]
    + collect_data_files("customtkinter"),
    hiddenimports=["mido.backends.rtmidi", "pystray._win32"],
)
pyz = PYZ(a.pure)


def exe(name, console):
    return EXE(pyz, a.scripts, exclude_binaries=True, name=name, console=console,
               icon=ICON, version=version_info, upx=False)


COLLECT(exe("nanoMixer", False), exe("nanoMixer-cli", True), a.binaries, a.datas, name="nanoMixer", upx=False)
