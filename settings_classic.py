"""Eenvoudig (klassiek) instellingen-venster, gebruikt als customtkinter ontbreekt."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import yaml

BUTTON_ACTIONS = [
    "none", "mute", "mute_knob", "activity",
    "media:play_pause", "media:next", "media:prev", "media:stop",
]
TRANSPORT_ACTIONS = ["none", "media:play_pause", "media:next", "media:prev", "media:stop"]
TRANSPORT_LABELS = {
    "play": "Play ▶", "stop": "Stop ■", "rewind": "Rewind ◀◀", "forward": "Forward ▶▶",
    "record": "Record ●", "cycle": "Cycle", "track_prev": "Track ◀", "track_next": "Track ▶",
    "marker_set": "Marker set", "marker_prev": "Marker ◀", "marker_next": "Marker ▶",
}
ACTION_HELP = {
    "none": "niks",
    "mute": "mute fader-doelen",
    "mute_knob": "mute knob-doelen",
    "activity": "LED = speelt geluid",
}
SPECIAL_TARGETS = [
    ("master", "Master (standaard uitvoer)"),
    ("mic", "Microfoon (standaard invoer)"),
    ("system", "Systeemgeluiden"),
    ("focused", "App op de voorgrond"),
    ("unmapped", "Alle andere apps"),
]

HEADER = (
    "# nanoMixer config - bewerkt via het instellingen-venster.\n"
    "# Je mag dit bestand ook nog met de hand aanpassen; zie README.md voor alle opties.\n\n"
)


def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    return [str(x) for x in v]


def discover_targets() -> list[tuple[str, str]]:
    """Specials + audio devices + apps that currently have an audio session."""
    found = list(SPECIAL_TARGETS)
    try:
        import comtypes
        from nanomixer import Audio, E_RENDER

        comtypes.CoInitialize()
        a = Audio()
        a.refresh()
        for e in a.endpoints:
            kind = "uitvoer" if e.flow == E_RENDER else "invoer"
            found.append((f"device:{e.name}", f"Apparaat ({kind}): {e.name}"))
        procs = sorted({s.process for s in a.sessions.values() if not s.is_system})
        for p in procs:
            found.append((p, f"App: {p}"))
    except Exception as e:  # UI must still open if audio scan fails
        print("Audio scan mislukt:", e)
    return found


class TargetList(ttk.Frame):
    """A small list of targets with an 'add' dropdown and a remove button."""

    def __init__(self, master, choices: list[tuple[str, str]], values: list[str], height: int):
        super().__init__(master)
        self.choices = choices
        self.lb = tk.Listbox(self, height=height, width=26, exportselection=False, activestyle="none")
        self.lb.grid(row=0, column=0, columnspan=3, sticky="ew")
        for v in values:
            self.lb.insert("end", v)

        self.combo = ttk.Combobox(self, width=20, values=[label for _, label in choices])
        self.combo.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        self.combo.bind("<Return>", lambda _e: self.add())
        ttk.Button(self, text="+", width=3, command=self.add).grid(row=1, column=1, pady=(2, 0))
        ttk.Button(self, text="−", width=3, command=self.remove).grid(row=1, column=2, pady=(2, 0))
        self.columnconfigure(0, weight=1)

    def add(self):
        text = self.combo.get().strip()
        if not text:
            return
        # map a label back to its value; otherwise treat typed text as a process name
        value = next((v for v, label in self.choices if label == text), text).strip()
        if value and value not in self.values():
            self.lb.insert("end", value)
        self.combo.set("")

    def remove(self):
        for i in reversed(self.lb.curselection()):
            self.lb.delete(i)

    def values(self) -> list[str]:
        return list(self.lb.get(0, "end"))


class StripEditor(ttk.LabelFrame):
    def __init__(self, master, idx: int, data: dict, choices):
        super().__init__(master, text=f" Strip {idx + 1} ", padding=6)
        self.name = tk.StringVar(value=data.get("name", f"Strip {idx + 1}"))
        ttk.Label(self, text="Naam").grid(row=0, column=0, sticky="w")
        ttk.Entry(self, textvariable=self.name, width=24).grid(row=0, column=1, sticky="ew")

        ttk.Label(self, text="Knob").grid(row=1, column=0, sticky="nw", pady=(6, 0))
        self.knob = TargetList(self, choices, _as_list(data.get("knob")), height=2)
        self.knob.grid(row=1, column=1, sticky="ew", pady=(6, 0))

        ttk.Label(self, text="Fader").grid(row=2, column=0, sticky="nw", pady=(6, 0))
        self.fader = TargetList(self, choices, _as_list(data.get("fader")), height=4)
        self.fader.grid(row=2, column=1, sticky="ew", pady=(6, 0))

        self.buttons = {}
        for r, b in enumerate(("S", "M", "R"), start=3):
            ttk.Label(self, text=f"{b}-knop").grid(row=r, column=0, sticky="w", pady=(4, 0))
            var = tk.StringVar(value=str(data.get(b, "none")).lower())
            ttk.Combobox(self, textvariable=var, values=BUTTON_ACTIONS, state="readonly", width=22)\
                .grid(row=r, column=1, sticky="ew", pady=(4, 0))
            self.buttons[b] = var
        self.columnconfigure(1, weight=1)

    def to_dict(self) -> dict:
        d: dict = {"name": self.name.get().strip() or "Strip"}
        for key, tl in (("fader", self.fader), ("knob", self.knob)):
            vals = tl.values()
            if len(vals) == 1:
                d[key] = vals[0]
            elif vals:
                d[key] = vals
        for b, var in self.buttons.items():
            d[b] = var.get()
        return d


class SettingsApp:
    def __init__(self, config_path: Path):
        self.path = config_path
        self.raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
        self.raw = self.raw or {}

        self.root = tk.Tk()
        self.root.title("nanoMixer - instellingen")
        try:
            ttk.Style().theme_use("vista")
        except tk.TclError:
            pass

        choices = discover_targets()

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=8, pady=8)

        # --- tab 1: strips ---------------------------------------------------
        tab = ttk.Frame(nb, padding=6)
        nb.add(tab, text="Faders & knoppen")
        strips = list(self.raw.get("strips") or [])
        strips += [{}] * (8 - len(strips))
        self.strips = []
        for i in range(8):
            ed = StripEditor(tab, i, strips[i] or {}, choices)
            ed.grid(row=i // 4, column=i % 4, sticky="nsew", padx=4, pady=4)
            self.strips.append(ed)
        for c in range(4):
            tab.columnconfigure(c, weight=1)
        ttk.Label(
            tab,
            foreground="#666",
            text="Kies een doel in de lijst of typ een procesnaam (bv. vlc.exe) en klik +. "
                 "Meerdere doelen op één fader mag. Apps die nu geen geluid spelen staan niet in de lijst: typ ze dan gewoon.",
            wraplength=900,
        ).grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))

        # --- tab 2: transport + general -----------------------------------------
        tab2 = ttk.Frame(nb, padding=10)
        nb.add(tab2, text="Transport & algemeen")
        tr = self.raw.get("transport") or {}
        tf = ttk.LabelFrame(tab2, text=" Transportknoppen ", padding=8)
        tf.grid(row=0, column=0, sticky="nw", padx=(0, 12))
        self.transport = {}
        for r, (key, label) in enumerate(TRANSPORT_LABELS.items()):
            ttk.Label(tf, text=label).grid(row=r, column=0, sticky="w", pady=2)
            var = tk.StringVar(value=str(tr.get(key, "none")).lower())
            ttk.Combobox(tf, textvariable=var, values=TRANSPORT_ACTIONS, state="readonly", width=20)\
                .grid(row=r, column=1, pady=2, padx=(8, 0))
            self.transport[key] = var

        midi = self.raw.get("midi") or {}
        gf = ttk.LabelFrame(tab2, text=" Algemeen ", padding=8)
        gf.grid(row=0, column=1, sticky="nw")
        self.port = tk.StringVar(value=str(midi.get("port", "nanoKONTROL2")))
        self.channel = tk.IntVar(value=int(midi.get("channel", 1)))
        self.leds = tk.BooleanVar(value=bool(midi.get("led_feedback", True)))
        self.curve = tk.DoubleVar(value=float(self.raw.get("volume_curve", 1.0)))
        ttk.Label(gf, text="MIDI-poort bevat").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(gf, textvariable=self.port, width=22).grid(row=0, column=1, pady=2, padx=(8, 0))
        ttk.Label(gf, text="MIDI-kanaal").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Spinbox(gf, from_=1, to=16, textvariable=self.channel, width=6).grid(row=1, column=1, sticky="w", pady=2, padx=(8, 0))
        ttk.Checkbutton(gf, text="LED's aansturen", variable=self.leds).grid(row=2, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(gf, text="Volumecurve").grid(row=3, column=0, sticky="w", pady=2)
        cf = ttk.Frame(gf)
        cf.grid(row=3, column=1, sticky="w", padx=(8, 0))
        self.curve_lbl = ttk.Label(cf, width=5)
        ttk.Scale(cf, from_=0.5, to=3.0, variable=self.curve, length=140,
                  command=lambda _v: self._curve_label()).pack(side="left")
        self.curve_lbl.pack(side="left", padx=4)
        self._curve_label()
        ttk.Label(gf, foreground="#666", wraplength=280,
                  text="1.0 = lineair. Hoger = fijnere controle bij lage volumes.")\
            .grid(row=4, column=0, columnspan=2, sticky="w")

        legend = ttk.LabelFrame(tab2, text=" Knopacties ", padding=8)
        legend.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        for r, (k, v) in enumerate(ACTION_HELP.items()):
            ttk.Label(legend, text=k, font=("Segoe UI", 9, "bold")).grid(row=r, column=0, sticky="w")
            ttk.Label(legend, text=v).grid(row=r, column=1, sticky="w", padx=(8, 0))
        ttk.Label(legend, text="media:…", font=("Segoe UI", 9, "bold")).grid(row=4, column=0, sticky="w")
        ttk.Label(legend, text="mediatoets (play/pause, volgende, vorige, stop)").grid(row=4, column=1, sticky="w", padx=(8, 0))

        # --- bottom bar -------------------------------------------------------
        bar = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        bar.pack(fill="x")
        self.status = ttk.Label(bar, foreground="#2a7")
        self.status.pack(side="left")
        ttk.Button(bar, text="Sluiten", command=self.root.destroy).pack(side="right")
        ttk.Button(bar, text="Opslaan", command=self.save).pack(side="right", padx=6)
        self.root.bind("<Control-s>", lambda _e: self.save())

    def _curve_label(self):
        self.curve_lbl.config(text=f"{self.curve.get():.1f}")

    def build(self) -> dict:
        try:
            ch = max(1, min(16, int(self.channel.get())))
        except (tk.TclError, ValueError):
            ch = 1
        return {
            "midi": {
                "port": self.port.get().strip() or "nanoKONTROL2",
                "channel": ch,
                "led_feedback": bool(self.leds.get()),
            },
            "volume_curve": round(float(self.curve.get()), 2),
            "strips": [s.to_dict() for s in self.strips],
            "transport": {k: v.get() for k, v in self.transport.items()},
        }

    def save(self):
        data = self.build()
        try:
            text = HEADER + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
            tmp = self.path.with_suffix(".yaml.tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(self.path)  # atomic, so the mixer never reads half a file
        except Exception as e:
            messagebox.showerror("Opslaan mislukt", str(e))
            return
        self.status.config(text="Opgeslagen. nanoMixer past het meteen toe.")
        self.root.after(4000, lambda: self.status.config(text=""))

    def run(self):
        self.root.mainloop()


def main(config_path: Path):
    SettingsApp(config_path).run()


if __name__ == "__main__":
    main(Path(__file__).resolve().parent / "config.yaml")
