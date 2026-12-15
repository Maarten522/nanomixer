"""Volume-popup (on-screen display) in een hoek van het scherm.

Draait in de hoofd-thread (tkinter). Andere threads roepen alleen show() aan.
Het venster neemt nooit de focus over en klikken gaan er dwars door.
"""
from __future__ import annotations

import ctypes
import queue
import sys
import time
import tkinter as tk

KEY = "#010203"          # colour made fully transparent (for rounded corners)
BG = "#1B1D23"
BORDER = "#2E323C"
TEXT = "#F3F4F6"
MUTED = "#9CA3AF"
TRACK = "#343844"


class Osd:
    def __init__(self, get_settings, stop_evt):
        """get_settings() -> (enabled: bool, position: str); position e.g. 'top-right'."""
        self.get_settings = get_settings
        self.stop_evt = stop_evt
        self.q: queue.Queue = queue.Queue()
        self.hide_at = 0.0
        self.alpha = 0.0
        self._img = None

        if sys.platform == "win32":
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
        self.root = tk.Tk()
        self.root.withdraw()
        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.W, self.H = int(330 * self.scale), int(84 * self.scale)

        self.root.overrideredirect(True)
        self.root.configure(bg=KEY)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass
        self.root.attributes("-alpha", 0.0)
        self.canvas = tk.Canvas(self.root, width=self.W, height=self.H, bg=KEY, highlightthickness=0)
        self.canvas.pack()
        self._place()
        self.root.deiconify()
        self.root.update_idletasks()
        self._make_click_through()
        self.root.after(16, self._poll)

    # -- public, thread-safe ---------------------------------------------------
    def show(self, **data):
        self.q.put(data)

    def run(self):
        self.root.mainloop()

    # -- internals -------------------------------------------------------------
    def _make_click_through(self):
        if sys.platform != "win32":
            return
        try:
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            GWL_EXSTYLE = -20
            style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            # LAYERED | TRANSPARENT (click-through) | TOOLWINDOW (no taskbar) | NOACTIVATE
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, style | 0x80000 | 0x20 | 0x80 | 0x08000000)
        except Exception:
            pass

    def _place(self):
        _, pos = self.get_settings()
        m = int(24 * self.scale)
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = m if "left" in pos else sw - self.W - m
        y = sh - self.H - m - int(48 * self.scale) if "bottom" in pos else m
        self.root.geometry(f"{self.W}x{self.H}+{x}+{y}")

    def _rounded(self, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
               x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.canvas.create_polygon(pts, smooth=True, **kw)

    def _draw(self, d: dict):
        c, s = self.canvas, self.scale
        c.delete("all")
        W, H = self.W, self.H
        self._rounded(1, 1, W - 2, H - 2, int(18 * s), fill=BG, outline=BORDER, width=max(1, int(s)))
        color = d.get("color") or "#4FA3FF"
        # accent stripe
        self._rounded(int(10 * s), int(14 * s), int(15 * s), H - int(14 * s), int(3 * s), fill=color, outline="")

        # icon (PIL image) or emoji
        ix, iy, isz = int(24 * s), int(18 * s), int(48 * s)
        self._img = None
        icon = d.get("icon")
        if icon is not None:
            try:
                from PIL import ImageTk
                self._img = ImageTk.PhotoImage(icon.resize((isz, isz)))
                c.create_image(ix, iy, image=self._img, anchor="nw")
            except Exception:
                self._img = None
        if self._img is None:
            c.create_text(ix + isz // 2, iy + isz // 2, text=d.get("emoji", "🔊"),
                          fill=TEXT, font=("Segoe UI Emoji", int(22 * 1)))

        tx = ix + isz + int(14 * s)
        title = d.get("title", "")
        sub = d.get("subtitle", "")
        c.create_text(tx, int(22 * s), text=title, anchor="w", fill=TEXT,
                      font=("Segoe UI Semibold", 12))
        value = d.get("value")
        if value is None:
            # text-only message
            c.create_text(tx, int(50 * s), text=sub, anchor="w", fill=MUTED,
                          font=("Segoe UI", 10), width=W - tx - int(14 * s))
            return
        muted = d.get("muted", False)
        pct = f"{round(value * 100)}%" if not muted else "MUTE"
        c.create_text(W - int(16 * s), int(22 * s), text=pct, anchor="e",
                      fill=("#F25F5C" if muted else TEXT), font=("Segoe UI Semibold", 12))
        if sub:
            c.create_text(tx, int(41 * s), text=sub, anchor="w", fill=MUTED, font=("Segoe UI", 9))
        bx1, bx2 = tx, W - int(16 * s)
        by = int(62 * s)
        bh = int(8 * s)
        self._rounded(bx1, by, bx2, by + bh, bh // 2, fill=TRACK, outline="")
        fill_w = int((bx2 - bx1) * max(0.0, min(1.0, value)))
        if fill_w > bh:
            self._rounded(bx1, by, bx1 + fill_w, by + bh, bh // 2,
                          fill=(MUTED if muted else color), outline="")

    def _poll(self):
        if self.stop_evt.is_set():
            self.root.destroy()
            return
        latest = None
        try:
            while True:
                latest = self.q.get_nowait()
        except queue.Empty:
            pass
        now = time.monotonic()
        enabled, _ = self.get_settings()
        if latest is not None and (enabled or latest.get("force")):
            self._place()
            self._draw(latest)
            self.hide_at = now + float(latest.get("duration", 1.4))
            self.alpha = 0.95
            self.root.attributes("-alpha", self.alpha)
            self.root.lift()
        elif self.alpha > 0 and now > self.hide_at:
            self.alpha = max(0.0, self.alpha - 0.08)
            self.root.attributes("-alpha", self.alpha)
        self.root.after(16, self._poll)
