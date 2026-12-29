"""nanoMixer instellingen-venster (modern, donker/licht, live meters).

Start via het tray-icoon of: pythonw nanomixer.py --settings
Valt terug op settings_classic.py als customtkinter niet geinstalleerd kan worden.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml


def _ensure_customtkinter() -> bool:
    try:
        import customtkinter  # noqa: F401
        return True
    except ImportError:
        pass
    if getattr(sys, "frozen", False):
        return False   # in de exe zit geen pip
    exe = Path(sys.executable)
    py = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
    try:
        subprocess.run([str(py), "-m", "pip", "install", "customtkinter"],
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=180)
        import customtkinter  # noqa: F401
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Friendly labels
# ---------------------------------------------------------------------------
STRIP_COLORS = ["#FF8A3D", "#4FA3FF", "#1DB954", "#7C8CF8", "#F25F5C", "#F5C542", "#B07CF8", "#2DD4BF"]

SPECIAL_LABELS = {
    "master": "🔊  Master",
    "mic": "🎙  Microfoon",
    "system": "🔔  Systeemgeluiden",
    "focused": "🪟  App op voorgrond",
    "unmapped": "📦  Alle andere apps",
}
APP_NAMES = {
    "chrome.exe": "🌐  Chrome", "msedge.exe": "🌐  Edge", "firefox.exe": "🌐  Firefox",
    "opera.exe": "🌐  Opera", "brave.exe": "🌐  Brave", "spotify.exe": "🎵  Spotify",
    "applemusic.exe": "🎵  Apple Music", "vlc.exe": "🎬  VLC", "discord.exe": "💬  Discord",
    "ms-teams.exe": "💬  Teams", "teams.exe": "💬  Teams", "zoom.exe": "💬  Zoom",
    "whatsapp.exe": "💬  WhatsApp", "steam.exe": "🎮  Steam", "obs64.exe": "🎥  OBS",
}
BUTTON_ACTIONS = {
    "none": "—  niks",
    "mute": "🔇  Mute fader",
    "mute_knob": "🔇  Mute knob",
    "clear": "🧹  Strip leegmaken",
    "output_swap": "🎧  Wissel uitvoer",
    "activity": "💡  Geluid-LED",
    "media:play_pause": "⏯  Play / pauze",
    "media:next": "⏭  Volgende",
    "media:prev": "⏮  Vorige",
    "media:stop": "⏹  Stop",
}
TRANSPORT_ACTIONS = {k: v for k, v in BUTTON_ACTIONS.items() if k == "none" or k.startswith("media:")}
TRANSPORT_ACTIONS["assign"] = "🎯  Voorgrond-app toewijzen"
START_MODES = {"tray": "Geminimaliseerd (tray)", "open": "Instellingen openen"}


def _autostart_get() -> bool:
    try:
        import nanomixer
        return nanomixer.autostart_enabled()
    except Exception:
        return False


def _autostart_set(on: bool) -> bool:
    try:
        import nanomixer
        nanomixer.set_autostart(on)
        return nanomixer.autostart_enabled() == on
    except Exception:
        return False


LED_MODES = {"sound": "Flikkert mee", "smooth": "Rustig mee", "steady": "Altijd aan"}
OSD_POSITIONS = {"top-left": "Linksboven", "top-right": "Rechtsboven"}
TRANSPORT_LABELS = {
    "play": "▶  Play", "stop": "■  Stop", "rewind": "◀◀  Rewind", "forward": "▶▶  Forward",
    "record": "●  Record", "cycle": "⟳  Cycle", "track_prev": "◀  Track", "track_next": "▶  Track",
    "marker_set": "Marker set", "marker_prev": "◀  Marker", "marker_next": "▶  Marker",
}
ADD_LABEL = "+  Toevoegen"
DEFAULT_OUT = "Windows standaard"
TYPE_LABEL = "✎  Andere app typen…"
HEADER = (
    "# nanoMixer config - bewerkt via het instellingen-venster of de controller.\n"
    "# Je mag dit bestand ook met de hand aanpassen; zie README.md voor alle opties.\n\n"
)


def target_label(t: str) -> str:
    t = t.strip()
    low = t.lower()
    if low in SPECIAL_LABELS:
        return SPECIAL_LABELS[low]
    if low.startswith("device:"):
        return "🎧  " + t[7:].strip()
    name = low if low.endswith(".exe") else low + ".exe"
    if name in APP_NAMES:
        return APP_NAMES[name]
    base = t[:-4] if low.endswith(".exe") else t
    return "🔹  " + (base[:1].upper() + base[1:])


def plain_name(t: str) -> str | None:
    """Display name without emoji for app targets; None for specials/devices."""
    low = t.strip().lower()
    if low in SPECIAL_LABELS or low.startswith("device:"):
        return None
    return target_label(t).split("  ", 1)[-1]


def short(s: str, n: int = 20) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    return [str(x) for x in v]


# ---------------------------------------------------------------------------
# Live audio (for meters and the "add" dropdown)
# ---------------------------------------------------------------------------
class LiveAudio:
    def __init__(self):
        self.ok = False
        try:
            import comtypes
            import nanomixer as nm
            comtypes.CoInitialize()
            self.nm = nm
            self.audio = nm.Audio()
            self.audio.refresh()
            self.ok = True
        except Exception as e:
            print("Audio niet beschikbaar:", e)

    def refresh(self):
        if self.ok:
            try:
                self.audio.refresh()
            except Exception:
                pass

    def choices(self) -> list[str]:
        out = list(SPECIAL_LABELS)
        if not self.ok:
            return out
        out += [f"device:{e.name}" for e in self.audio.endpoints]
        out += sorted({s.process for s in self.audio.sessions.values() if not s.is_system})
        return out

    def outputs(self) -> list[str]:
        if not self.ok:
            return []
        return [e.name for e in self.audio.endpoints if e.flow == self.nm.E_RENDER]

    def level(self, targets: list[str], mapped: set[str]) -> float:
        if not self.ok or not targets:
            return 0.0
        try:
            objs = self.nm.resolve_targets(self.audio, [t.lower() for t in targets], mapped)
            return max((o.peak() for o in objs), default=0.0)
        except Exception:
            return 0.0


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
def build_app(config_path: Path):
    import customtkinter as ctk
    from tkinter import colorchooser, messagebox

    raw = (yaml.safe_load(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}) or {}
    ui_cfg = raw.get("ui") or {}
    ctk.set_appearance_mode(str(ui_cfg.get("theme", "dark")))
    ctk.set_default_color_theme("dark-blue")

    MUTED = ("#6B7280", "#9CA3AF")
    CARD = ("#F3F4F6", "#1F2229")
    CHIP = ("#E5E7EB", "#2B2F38")
    BG = ("#FAFAFA", "#15171C")

    live = LiveAudio()
    _icon_cache: dict = {}

    def app_icon(target: str):
        if plain_name(target) is None:
            return None
        key = target.lower()
        if key not in _icon_cache:
            img = None
            try:
                import icons
                pil = icons.get_icon(key)
                if pil is not None:
                    img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(18, 18))
            except Exception:
                img = None
            _icon_cache[key] = img
        return _icon_cache[key]

    class TargetBox(ctk.CTkFrame):
        """List of target 'chips' with an add-menu."""

        def __init__(self, master, values: list[str], color: str, on_change):
            super().__init__(master, fg_color="transparent")
            self.values = list(values)
            self.color = color
            self.on_change = on_change
            self.chips = ctk.CTkFrame(self, fg_color="transparent")
            self.chips.pack(fill="x")
            self.menu = ctk.CTkOptionMenu(
                self, values=[ADD_LABEL], command=self._picked, height=26,
                fg_color=CHIP, button_color=CHIP, button_hover_color=CARD,
                text_color=MUTED, dynamic_resizing=False,
            )
            self.menu.set(ADD_LABEL)
            self.menu.pack(fill="x", pady=(4, 0))
            self._fill_menu()
            self.render()

        def _fill_menu(self):
            self._map = {}
            for v in live.choices():
                if v not in self.values:
                    self._map[short(target_label(v), 28)] = v
            values = list(self._map) + [TYPE_LABEL]
            # Only touch the widget when the list really changed: reconfiguring
            # rebuilds the dropdown, which made an open dropdown flicker.
            if values != getattr(self, "_values", None):
                self._values = values
                self.menu.configure(values=values)

        def _picked(self, label):
            self.menu.set(ADD_LABEL)
            if label == TYPE_LABEL:
                dlg = ctk.CTkInputDialog(title="App toevoegen",
                                         text="Procesnaam van de app (bv. vlc.exe of vlc):")
                v = (dlg.get_input() or "").strip()
            else:
                v = self._map.get(label, "")
            if v and v not in self.values:
                self.values.append(v)
                self.render()
                self.on_change()
            self._fill_menu()

        def remove(self, v):
            self.values.remove(v)
            self.render()
            self._fill_menu()
            self.on_change()

        def render(self):
            for w in self.chips.winfo_children():
                w.destroy()
            if not self.values:
                ctk.CTkLabel(self.chips, text="(leeg)", text_color=MUTED, height=24).pack(anchor="w")
            for v in self.values:
                chip = ctk.CTkFrame(self.chips, fg_color=CHIP, corner_radius=8)
                chip.pack(fill="x", pady=2)
                ctk.CTkFrame(chip, width=4, height=18, fg_color=self.color, corner_radius=2)\
                    .pack(side="left", padx=(6, 0))
                ctk.CTkButton(chip, text="✕", width=24, height=24, fg_color="transparent",
                              hover_color=CARD, text_color=MUTED,
                              command=lambda v=v: self.remove(v)).pack(side="right", padx=2)
                img = app_icon(v)
                if img is not None:
                    ctk.CTkLabel(chip, text="", image=img, width=18).pack(side="left", padx=(6, 0))
                    text = short(plain_name(v) or v, 16)
                else:
                    text = short(target_label(v), 18)
                ctk.CTkLabel(chip, text=text, anchor="w", height=26)\
                    .pack(side="left", padx=6, fill="x", expand=True)

        def set_color(self, c):
            self.color = c
            self.render()

    class StripCard(ctk.CTkFrame):
        def __init__(self, master, idx: int, data: dict, on_change):
            super().__init__(master, fg_color=CARD, corner_radius=14)
            self.idx = idx
            self.color = str(data.get("color") or STRIP_COLORS[idx % 8])
            self.on_change = on_change

            top = ctk.CTkFrame(self, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(10, 0))
            self.num = ctk.CTkLabel(top, text=str(idx + 1), width=28, height=28, corner_radius=14,
                                    fg_color=self.color, text_color="#111",
                                    font=ctk.CTkFont(size=13, weight="bold"))
            self.num.pack(side="left")
            self.swatch = ctk.CTkButton(top, text="🎨", width=28, height=28, fg_color="transparent",
                                        hover_color=CHIP, command=self.pick_color)
            self.swatch.pack(side="right")

            self.name = ctk.StringVar(value=str(data.get("name", f"Strip {idx + 1}")))
            self.name.trace_add("write", lambda *_: on_change())
            ctk.CTkEntry(self, textvariable=self.name, height=34, border_width=0, fg_color=CHIP,
                         font=ctk.CTkFont(size=15, weight="bold")).pack(fill="x", padx=10, pady=(8, 4))

            self.bar = ctk.CTkFrame(self, height=3, fg_color=self.color, corner_radius=2)
            self.bar.pack(fill="x", padx=10, pady=(0, 8))

            self._section("KNOB")
            self.knob = TargetBox(self, _as_list(data.get("knob")), self.color, on_change)
            self.knob.pack(fill="x", padx=10)

            self._section("KNOPPEN")
            self.buttons = {}
            labels = list(BUTTON_ACTIONS.values())
            for b in ("S", "M", "R"):
                row = ctk.CTkFrame(self, fg_color="transparent")
                row.pack(fill="x", padx=10, pady=2)
                badge_col = {"S": "#F5C542", "M": "#4FA3FF", "R": "#F25F5C"}[b]
                ctk.CTkLabel(row, text=b, width=24, height=24, corner_radius=6, fg_color=badge_col,
                             text_color="#111", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left")
                cur = BUTTON_ACTIONS.get(str(data.get(b, "none")).lower(), BUTTON_ACTIONS["none"])
                om = ctk.CTkOptionMenu(row, values=labels, height=26, dynamic_resizing=False,
                                       fg_color=CHIP, button_color=CHIP, button_hover_color=BG,
                                       text_color=("#111", "#EEE"), command=lambda _v: on_change())
                om.set(cur)
                om.pack(side="left", fill="x", expand=True, padx=(6, 0))
                self.buttons[b] = om

            self._section("FADER")
            self.fader = TargetBox(self, _as_list(data.get("fader")), self.color, on_change)
            self.fader.pack(fill="x", padx=10)

            self._section("UITVOER")
            self.out_menus = {}
            for key, label in (("output", "🔈"), ("output_alt", "⇄")):
                row = ctk.CTkFrame(self, fg_color="transparent")
                row.pack(fill="x", padx=10, pady=2)
                ctk.CTkLabel(row, text=label, width=24).pack(side="left")
                om = ctk.CTkOptionMenu(row, values=[DEFAULT_OUT], height=26, dynamic_resizing=False,
                                       fg_color=CHIP, button_color=CHIP, button_hover_color=BG,
                                       text_color=("#111", "#EEE"), command=lambda _v: on_change())
                om.pack(side="left", fill="x", expand=True, padx=(6, 0))
                self.out_menus[key] = om
            self.set_outputs(data)

            ctk.CTkFrame(self, fg_color="transparent").pack(fill="both", expand=True)
            self.meter = ctk.CTkProgressBar(self, height=8, progress_color=self.color, fg_color=CHIP)
            self.meter.set(0)
            self.meter.pack(fill="x", padx=10, pady=(10, 12))
            self.level = 0.0
            self._shown = -1.0

        def set_outputs(self, data: dict):
            for key, om in self.out_menus.items():
                cur = str(data.get(key) or "").strip()
                if cur.lower().startswith("device:"):
                    cur = cur[7:].strip()
                om.set(cur or DEFAULT_OUT)
            self.refresh_output_choices()

        def refresh_output_choices(self):
            """Update the device lists (e.g. a Bluetooth headset that just connected).
            Only reconfigures when the list really changed, so open dropdowns don't flicker."""
            devices = live.outputs()
            if not hasattr(self, "_out_vals"):
                self._out_vals = {}
            for key, om in self.out_menus.items():
                cur = om.get()
                vals = [DEFAULT_OUT] + devices
                if cur and cur not in vals:
                    vals.append(cur)  # chosen device not connected right now: keep it
                if vals != self._out_vals.get(key):
                    self._out_vals[key] = vals
                    om.configure(values=vals)
                    om.set(cur or DEFAULT_OUT)

        def _section(self, text):
            ctk.CTkLabel(self, text=text, text_color=MUTED, height=18,
                         font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(10, 2))

        def pick_color(self):
            c = colorchooser.askcolor(color=self.color, title=f"Kleur voor strip {self.idx + 1}")[1]
            if c:
                self.apply_color(c)
                self.on_change()

        def apply_color(self, c):
            self.color = c
            self.num.configure(fg_color=c)
            self.bar.configure(fg_color=c)
            self.meter.configure(progress_color=c)
            self.knob.set_color(c)
            self.fader.set_color(c)

        def load(self, data: dict):
            """Refresh this card from config data (e.g. after SET/R on the controller)."""
            self.name.set(str(data.get("name", f"Strip {self.idx + 1}")))
            self.apply_color(str(data.get("color") or STRIP_COLORS[self.idx % 8]))
            for key, box in (("fader", self.fader), ("knob", self.knob)):
                box.values = _as_list(data.get(key))
                box.render()
                box._fill_menu()
            for b, om in self.buttons.items():
                om.set(BUTTON_ACTIONS.get(str(data.get(b, "none")).lower(), BUTTON_ACTIONS["none"]))
            self.set_outputs(data)

        def to_dict(self) -> dict:
            d: dict = {"name": self.name.get().strip() or f"Strip {self.idx + 1}", "color": self.color}
            for key, box in (("fader", self.fader), ("knob", self.knob)):
                if len(box.values) == 1:
                    d[key] = box.values[0]
                elif box.values:
                    d[key] = list(box.values)
            rev = {v: k for k, v in BUTTON_ACTIONS.items()}
            for b, om in self.buttons.items():
                d[b] = rev.get(om.get(), "none")
            for key, om in self.out_menus.items():
                if om.get() != DEFAULT_OUT:
                    d[key] = om.get()
            return d

    class App(ctk.CTk):
        def __init__(self):
            super().__init__(fg_color=BG)
            # Build everything while hidden and show it in one go (no "drawing animation").
            self.withdraw()
            self.title("nanoMixer")
            self.geometry("1500x860")
            self.minsize(1200, 700)
            self.dirty = False

            head = ctk.CTkFrame(self, fg_color="transparent")
            head.pack(fill="x", padx=20, pady=(16, 4))
            ctk.CTkLabel(head, text="nanoMixer", font=ctk.CTkFont(size=26, weight="bold")).pack(side="left")
            ctk.CTkLabel(head, text="   instellingen voor je nanoKONTROL2", text_color=MUTED,
                         font=ctk.CTkFont(size=14)).pack(side="left", pady=(8, 0))
            self.save_btn = ctk.CTkButton(head, text="Opslaan", width=120, height=36,
                                          font=ctk.CTkFont(size=14, weight="bold"), command=self.save)
            self.save_btn.pack(side="right")
            self.status = ctk.CTkLabel(head, text="", text_color=MUTED)
            self.status.pack(side="right", padx=12)

            # Two pages stacked in the same spot; switching just raises one.
            # Both stay fully drawn, so switching is instant (CTkTabview redraws piece by piece).
            self.nav = ctk.CTkSegmentedButton(self, values=["Mixer", "Transport & algemeen"],
                                              command=self.show_page, font=ctk.CTkFont(size=13))
            self.nav.pack(pady=(4, 8))
            body = ctk.CTkFrame(self, fg_color=BG)
            body.pack(fill="both", expand=True, padx=14, pady=(0, 14))
            body.grid_rowconfigure(0, weight=1)
            body.grid_columnconfigure(0, weight=1)
            mix = ctk.CTkFrame(body, fg_color=BG)
            more = ctk.CTkFrame(body, fg_color=BG)
            for page in (more, mix):
                page.grid(row=0, column=0, sticky="nsew")
            self.pages = {"Mixer": mix, "Transport & algemeen": more}

            strips = list(raw.get("strips") or [])
            strips += [{}] * (8 - len(strips))
            self.cards = []
            for i in range(8):
                card = StripCard(mix, i, strips[i] or {}, self.changed)
                card.grid(row=0, column=i, sticky="nsew", padx=5, pady=6)
                mix.columnconfigure(i, weight=1, uniform="strip")
                self.cards.append(card)
            mix.rowconfigure(0, weight=1)

            self._build_more(more)
            self.saved = self.build()
            self.dirty = False
            self._mtime = config_path.stat().st_mtime if config_path.exists() else 0
            self._update_status()

            self.bind("<Control-s>", lambda _e: self.save())
            self.protocol("WM_DELETE_WINDOW", self.on_close)
            self._last_scan = 0
            self.nav.set("Mixer")
            self.show_page("Mixer")
            self.update_idletasks()
            self.after(10, self._reveal)
            self.after(100, self.tick)

        def _reveal(self):
            # Tk only really draws widgets once the window is on screen, so a hidden build
            # isn't enough. Show it fully transparent, let every widget (and the DPI
            # scaling pass) finish drawing, then make it visible in one go.
            try:
                self.attributes("-alpha", 0.0)
            except Exception:
                pass
            self.deiconify()
            self.update()
            self.after(300, self._fade_in)

        def _fade_in(self):
            self.update()
            try:
                self.attributes("-alpha", 1.0)
            except Exception:
                pass
            self.lift()
            self.focus_force()

        def show_page(self, name):
            self.pages[name].tkraise()

        def _build_more(self, parent):
            tr = raw.get("transport") or {}
            midi = raw.get("midi") or {}

            left = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14)
            left.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
            right = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14)
            right.grid(row=0, column=1, sticky="nsew", padx=6, pady=6)
            parent.columnconfigure((0, 1), weight=1)

            def title(f, t):
                ctk.CTkLabel(f, text=t, font=ctk.CTkFont(size=16, weight="bold"))\
                    .grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 8))

            title(left, "Transportknoppen")
            self.transport = {}
            for r, (key, label) in enumerate(TRANSPORT_LABELS.items(), start=1):
                ctk.CTkLabel(left, text=label, anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=3)
                om = ctk.CTkOptionMenu(left, values=list(TRANSPORT_ACTIONS.values()), width=220,
                                       fg_color=CHIP, button_color=CHIP, button_hover_color=BG,
                                       text_color=("#111", "#EEE"), command=lambda _v: self.changed())
                om.set(TRANSPORT_ACTIONS.get(str(tr.get(key, "none")).lower(), TRANSPORT_ACTIONS["none"]))
                om.grid(row=r, column=1, sticky="w", padx=16, pady=3)
                self.transport[key] = om

            title(right, "Algemeen")
            r = 1
            ctk.CTkLabel(right, text="Thema", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=6)
            self.theme = ctk.CTkSegmentedButton(right, values=["Donker", "Licht", "Systeem"],
                                                command=self._theme_changed)
            self.theme.set({"dark": "Donker", "light": "Licht"}.get(str(ui_cfg.get("theme", "dark")), "Systeem"))
            self.theme.grid(row=r, column=1, sticky="w", padx=16, pady=6)

            r += 1
            ctk.CTkLabel(right, text="MIDI-poort bevat", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=6)
            self.port = ctk.StringVar(value=str(midi.get("port", "nanoKONTROL2")))
            self.port.trace_add("write", lambda *_: self.changed())
            ctk.CTkEntry(right, textvariable=self.port, width=220).grid(row=r, column=1, sticky="w", padx=16, pady=6)

            r += 1
            ctk.CTkLabel(right, text="MIDI-kanaal", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=6)
            self.channel = ctk.CTkOptionMenu(right, values=[str(i) for i in range(1, 17)], width=80,
                                             command=lambda _v: self.changed())
            self.channel.set(str(midi.get("channel", 1)))
            self.channel.grid(row=r, column=1, sticky="w", padx=16, pady=6)

            r += 1
            self.leds = ctk.CTkSwitch(right, text="LED's op de controller aansturen", command=self.changed)
            if midi.get("led_feedback", True):
                self.leds.select()
            self.leds.grid(row=r, column=0, columnspan=2, sticky="w", padx=16, pady=8)

            r += 1
            ctk.CTkLabel(right, text="Geluid-LED's", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=6)
            self.led_mode = ctk.CTkSegmentedButton(right, values=list(LED_MODES.values()),
                                                   command=lambda _v: self.changed())
            self.led_mode.set(LED_MODES.get(str(midi.get("activity_led", "sound")), LED_MODES["sound"]))
            self.led_mode.grid(row=r, column=1, sticky="w", padx=16, pady=6)
            r += 1
            ctk.CTkLabel(right, text="Flikkert mee = volgt het geluid exact. Rustig mee = blijft 2 s branden na geluid.\n"
                                     "Altijd aan = brandt zolang de app open is, los van geluid.",
                         text_color=MUTED, justify="left").grid(row=r, column=0, columnspan=2, sticky="w", padx=16)

            osd_cfg = raw.get("osd") or {}
            r += 1
            self.osd_on = ctk.CTkSwitch(right, text="Volume-popup tonen bij fader/knob", command=self.changed)
            if osd_cfg.get("enabled", True):
                self.osd_on.select()
            self.osd_on.grid(row=r, column=0, columnspan=2, sticky="w", padx=16, pady=8)
            r += 1
            ctk.CTkLabel(right, text="Popup-positie", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=6)
            self.osd_pos = ctk.CTkSegmentedButton(right, values=list(OSD_POSITIONS.values()),
                                                  command=lambda _v: self.changed())
            self.osd_pos.set(OSD_POSITIONS.get(str(osd_cfg.get("position", "top-right")), "Rechtsboven"))
            self.osd_pos.grid(row=r, column=1, sticky="w", padx=16, pady=6)

            r += 1
            ctk.CTkLabel(right, text="Opstarten", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=(14, 6))
            self.autostart = ctk.CTkSwitch(right, text="Starten met Windows", command=self._toggle_autostart)
            if _autostart_get():
                self.autostart.select()
            self.autostart.grid(row=r, column=1, sticky="w", padx=16, pady=(14, 6))
            r += 1
            ctk.CTkLabel(right, text="Bij het starten", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=6)
            self.start_mode = ctk.CTkSegmentedButton(right, values=list(START_MODES.values()),
                                                     command=lambda _v: self.changed())
            open_on_start = bool((raw.get("startup") or {}).get("open_settings", False))
            self.start_mode.set(START_MODES["open" if open_on_start else "tray"])
            self.start_mode.grid(row=r, column=1, sticky="w", padx=16, pady=6)

            r += 1
            ctk.CTkLabel(right, text="Volumecurve", anchor="w").grid(row=r, column=0, sticky="w", padx=16, pady=6)
            cf = ctk.CTkFrame(right, fg_color="transparent")
            cf.grid(row=r, column=1, sticky="w", padx=16, pady=6)
            self.curve = ctk.CTkSlider(cf, from_=0.5, to=3.0, number_of_steps=25, width=200,
                                       command=lambda _v: (self._curve_lbl(), self.changed()))
            self.curve.set(float(raw.get("volume_curve", 1.0)))
            self.curve.pack(side="left")
            self.curve_val = ctk.CTkLabel(cf, text="", width=40)
            self.curve_val.pack(side="left", padx=8)
            self._curve_lbl()
            r += 1
            ctk.CTkLabel(right, text="1.0 = lineair. Hoger = fijnere controle bij lage volumes.",
                         text_color=MUTED).grid(row=r, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 14))

            r += 1
            tip = ("Tips\n"
                   "•  Klik 🎨 op een strip om zijn kleur te kiezen.\n"
                   "•  Geluid-LED: het lampje van die knop brandt zolang die app geluid maakt.\n"
                   "•  Het balkje onderaan elke strip toont live of daar geluid uit komt.\n"
                   "•  Staat een app niet in de lijst? Hij speelt nu geen geluid. Kies 'Andere app typen…'.\n"
                   "•  SET op de controller: wijs de app op de voorgrond toe aan de strip die je daarna aanraakt.\n"
                   "•  Strip leegmaken (R): 2x drukken haalt alle apps van die fader.\n"
                   "•  UITVOER: 🔈 = naar welk apparaat de apps van die strip gaan, ⇄ = tweede apparaat voor 'Wissel uitvoer'.\n"
                   "•  Ctrl+S slaat op; nanoMixer past het meteen toe.")
            ctk.CTkLabel(right, text=tip, justify="left", anchor="w", text_color=MUTED)\
                .grid(row=r, column=0, columnspan=2, sticky="w", padx=16, pady=(4, 16))

        def _toggle_autostart(self):
            want = bool(self.autostart.get())
            if not _autostart_set(want):
                messagebox.showerror("nanoMixer", "Kon 'Starten met Windows' niet aanpassen.")
                (self.autostart.select if not want else self.autostart.deselect)()
                return
            self.status.configure(text="✓ start nu " + ("mee met Windows" if want else "niet meer mee met Windows"),
                                  text_color="#1DB954")
            self.after(3000, self._update_status)

        def _curve_lbl(self):
            self.curve_val.configure(text=f"{self.curve.get():.1f}")

        def _theme_changed(self, v):
            ctk.set_appearance_mode({"Donker": "dark", "Licht": "light"}.get(v, "system"))
            self.changed()

        def changed(self):
            if hasattr(self, "saved"):
                self.dirty = self.build() != self.saved
                self._update_status()

        def _update_status(self):
            if self.dirty:
                self.status.configure(text="● niet opgeslagen", text_color="#F5C542")
            else:
                self.status.configure(text="✓ alles opgeslagen", text_color=MUTED)

        def build(self) -> dict:
            theme = {"Donker": "dark", "Licht": "light"}.get(self.theme.get(), "system")
            rev = {v: k for k, v in TRANSPORT_ACTIONS.items()}
            return {
                "midi": {
                    "port": self.port.get().strip() or "nanoKONTROL2",
                    "channel": int(self.channel.get()),
                    "led_feedback": bool(self.leds.get()),
                    "activity_led": {v: k for k, v in LED_MODES.items()}.get(self.led_mode.get(), "sound"),
                },
                "volume_curve": round(float(self.curve.get()), 2),
                "ui": {"theme": theme},
                "startup": {"open_settings": self.start_mode.get() == START_MODES["open"]},
                "osd": {
                    "enabled": bool(self.osd_on.get()),
                    "position": {v: k for k, v in OSD_POSITIONS.items()}.get(self.osd_pos.get(), "top-right"),
                },
                "strips": [c.to_dict() for c in self.cards],
                "transport": {k: rev.get(om.get(), "none") for k, om in self.transport.items()},
            }

        def save(self):
            data = self.build()
            try:
                text = HEADER + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
                tmp = config_path.with_suffix(".yaml.tmp")
                tmp.write_text(text, encoding="utf-8")
                tmp.replace(config_path)  # atomic: the mixer never reads half a file
            except Exception as e:
                messagebox.showerror("Opslaan mislukt", str(e))
                return
            self.saved = data
            self.dirty = False
            self._mtime = config_path.stat().st_mtime
            self.status.configure(text="✓ opgeslagen, meteen actief", text_color="#1DB954")
            self.after(3000, self._update_status)

        def on_close(self):
            if self.dirty:
                ans = messagebox.askyesnocancel("nanoMixer", "Wijzigingen opslaan voor je sluit?")
                if ans is None:
                    return
                if ans:
                    self.save()
            self.destroy()

        def check_external(self):
            """Config changed by the controller (SET / R)? Show it right away."""
            try:
                m = config_path.stat().st_mtime
            except OSError:
                return
            if m == self._mtime:
                return
            self._mtime = m
            try:
                new = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            except Exception:
                return
            if self.dirty:
                self.status.configure(text="⚠ config gewijzigd via controller; opslaan overschrijft dat",
                                      text_color="#F25F5C")
                return
            strips = list(new.get("strips") or [])
            strips += [{}] * (8 - len(strips))
            for c, d in zip(self.cards, strips):
                c.load(d or {})
            self.saved = self.build()
            self.dirty = False
            self.status.configure(text="↻ bijgewerkt vanaf controller", text_color="#4FA3FF")
            self.after(3000, self._update_status)

        def tick(self):
            import time
            now = time.monotonic()
            if now - getattr(self, "_last_ext", 0) > 0.7:
                self._last_ext = now
                self.check_external()
            if now - self._last_scan > 2:
                self._last_scan = now
                live.refresh()
                for c in self.cards:
                    c.knob._fill_menu()
                    c.fader._fill_menu()
                    c.refresh_output_choices()
            mapped = set()
            for c in self.cards:
                for t in c.fader.values + c.knob.values:
                    lt = t.lower()
                    if lt not in SPECIAL_LABELS and not lt.startswith("device:"):
                        mapped.add(lt if lt.endswith(".exe") else lt + ".exe")
            for c in self.cards:
                peak = live.level(c.fader.values, mapped)
                c.level = max(peak, c.level * 0.8)
                shown = round(min(1.0, c.level), 2)
                # skip redraws for tiny changes; keeps the window calm
                if abs(shown - getattr(c, "_shown", -1)) >= 0.03 or (shown == 0 and c._shown != 0):
                    c._shown = shown
                    c.meter.set(shown)
            self.after(80, self.tick)

    return App()


def main(config_path: Path):
    if not _ensure_customtkinter():
        import settings_classic
        return settings_classic.main(config_path)
    build_app(config_path).mainloop()


if __name__ == "__main__":
    main(Path(__file__).resolve().parent / "config.yaml")
