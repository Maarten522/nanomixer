"""Haalt app-icoontjes uit .exe-bestanden (Windows) en cachet ze als PNG in ./icons."""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes as wt
from pathlib import Path

from PIL import Image

from paths import DATA_DIR

ICON_DIR = DATA_DIR / "icons"
_mem: dict[str, tuple[float, Image.Image | None]] = {}
_FAIL_RETRY = 60.0  # seconds before we retry an app whose icon we couldn't get

if sys.platform == "win32":
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    class ICONINFO(ctypes.Structure):
        _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                    ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]

    class BITMAP(ctypes.Structure):
        _fields_ = [("bmType", wt.LONG), ("bmWidth", wt.LONG), ("bmHeight", wt.LONG),
                    ("bmWidthBytes", wt.LONG), ("bmPlanes", wt.WORD), ("bmBitsPixel", wt.WORD),
                    ("bmBits", ctypes.c_void_p)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                    ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                    ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]

    user32.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                            ctypes.POINTER(wt.HICON), ctypes.POINTER(wt.UINT),
                                            wt.UINT, wt.UINT]
    user32.PrivateExtractIconsW.restype = wt.UINT
    user32.GetIconInfo.argtypes = [wt.HICON, ctypes.POINTER(ICONINFO)]
    user32.GetIconInfo.restype = wt.BOOL
    user32.DestroyIcon.argtypes = [wt.HICON]
    user32.GetDC.argtypes = [wt.HWND]
    user32.GetDC.restype = wt.HDC
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    gdi32.GetObjectW.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p]
    gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
                                ctypes.c_void_p, wt.UINT]
    gdi32.DeleteObject.argtypes = [wt.HANDLE]


def _bits(hdc, hbm, w: int, h: int) -> bytes:
    bih = BITMAPINFOHEADER()
    bih.biSize = ctypes.sizeof(bih)
    bih.biWidth, bih.biHeight = w, -h  # negative = top-down
    bih.biPlanes, bih.biBitCount = 1, 32
    # BITMAPINFO = header + colour table; give GetDIBits some room for the table
    info = ctypes.create_string_buffer(ctypes.sizeof(bih) + 256 * 4)
    ctypes.memmove(info, ctypes.byref(bih), ctypes.sizeof(bih))
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(hdc, hbm, 0, h, buf, info, 0)
    return buf.raw


def _hicon_to_image(hicon) -> Image.Image | None:
    info = ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(info)):
        return None
    hdc = user32.GetDC(None)
    try:
        if not info.hbmColor:
            return None
        bm = BITMAP()
        gdi32.GetObjectW(info.hbmColor, ctypes.sizeof(bm), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight
        img = Image.frombuffer("RGBA", (w, h), _bits(hdc, info.hbmColor, w, h), "raw", "BGRA", 0, 1).copy()
        if img.getchannel("A").getextrema()[1] == 0 and info.hbmMask:
            # old-style icon without alpha: use the AND-mask (white = transparent)
            mask = Image.frombuffer("RGBA", (w, h), _bits(hdc, info.hbmMask, w, h), "raw", "BGRA", 0, 1)
            img.putalpha(mask.convert("L").point(lambda v: 0 if v > 127 else 255))
        return img
    finally:
        user32.ReleaseDC(None, hdc)
        if info.hbmColor:
            gdi32.DeleteObject(info.hbmColor)
        if info.hbmMask:
            gdi32.DeleteObject(info.hbmMask)


def extract_from_exe(path: str, size: int = 64) -> Image.Image | None:
    if sys.platform != "win32" or not path:
        return None
    hicon = wt.HICON()
    icon_id = wt.UINT()
    n = user32.PrivateExtractIconsW(path, 0, size, size, ctypes.byref(hicon), ctypes.byref(icon_id), 1, 0)
    if n == 0 or n == 0xFFFFFFFF or not hicon:
        return None
    try:
        img = _hicon_to_image(hicon)
    finally:
        user32.DestroyIcon(hicon)
    if img is None:
        return None
    bbox = img.getchannel("A").getbbox()
    return img if bbox else None


def _exe_for(proc_name: str, pid: int | None):
    import psutil
    if pid:
        try:
            return psutil.Process(pid).exe()
        except Exception:
            pass
    for p in psutil.process_iter(["name"]):
        if (p.info.get("name") or "").lower() == proc_name:
            try:
                return p.exe()
            except Exception:
                continue
    return None


def get_icon(proc_name: str, pid: int | None = None) -> Image.Image | None:
    """Icon for a process name like 'spotify.exe' (64x64 RGBA), or None."""
    proc_name = proc_name.lower()
    if not proc_name.endswith(".exe"):
        proc_name += ".exe"
    hit = _mem.get(proc_name)
    if hit and (hit[1] is not None or time.monotonic() - hit[0] < _FAIL_RETRY):
        return hit[1]
    png = ICON_DIR / (proc_name[:-4] + ".png")
    img = None
    if png.exists():
        try:
            img = Image.open(png).convert("RGBA")
        except Exception:
            img = None
    if img is None:
        try:
            img = extract_from_exe(_exe_for(proc_name, pid))
            if img is not None:
                ICON_DIR.mkdir(exist_ok=True)
                img.save(png)
        except Exception:
            img = None
    _mem[proc_name] = (time.monotonic(), img)
    return img
