"""
nanoMixer - per-app volume control for Windows with a Korg nanoKONTROL2.

Run:  pythonw nanomixer.py            (tray app, no console)
      pythonw nanomixer.py --settings (instellingen-venster)
      python  nanomixer.py --list     (show MIDI ports, audio devices and apps)
      python  nanomixer.py --monitor  (print incoming MIDI messages)
"""
from __future__ import annotations

import argparse
import ctypes
import logging
import os
import queue
import re
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path

import comtypes
import mido
import psutil
import yaml
from comtypes import CLSCTX_ALL
from pycaw.pycaw import (
    AudioUtilities,
    IAudioEndpointVolume,
    IAudioMeterInformation,
    IAudioSessionControl2,
    IAudioSessionManager2,
    IMMDeviceEnumerator,
    ISimpleAudioVolume,
)
from pycaw.constants import CLSID_MMDeviceEnumerator

from paths import DATA_DIR, FROZEN, RES_DIR, app_command

APP_NAME = "nanoMixer"
VERSION = "1.0.1"          # ook gebruikt door de exe, de installer en de GitHub-release
CONFIG_PATH = DATA_DIR / "config.yaml"
LOG_PATH = DATA_DIR / "nanomixer.log"

log = logging.getLogger(APP_NAME)

# ---------------------------------------------------------------------------
# nanoKONTROL2 factory default CC map (CC mode, channel 1)
# ---------------------------------------------------------------------------
FADER_CC = list(range(0, 8))
KNOB_CC = list(range(16, 24))
BUTTON_CC = {"S": list(range(32, 40)), "M": list(range(48, 56)), "R": list(range(64, 72))}
TRANSPORT_CC = {
    "track_prev": 58, "track_next": 59,
    "cycle": 46,
    "marker_set": 60, "marker_prev": 61, "marker_next": 62,
    "rewind": 43, "forward": 44, "stop": 42, "play": 41, "record": 45,
}

# Reverse lookup: cc -> (kind, index_or_name)
CC_MAP: dict[int, tuple[str, object]] = {}
for i, cc in enumerate(FADER_CC):
    CC_MAP[cc] = ("fader", i)
for i, cc in enumerate(KNOB_CC):
    CC_MAP[cc] = ("knob", i)
for btn, ccs in BUTTON_CC.items():
    for i, cc in enumerate(ccs):
        CC_MAP[cc] = ("button", (btn, i))
for name, cc in TRANSPORT_CC.items():
    CC_MAP[cc] = ("transport", name)

# ---------------------------------------------------------------------------
# Win32 helpers
# ---------------------------------------------------------------------------
user32 = ctypes.windll.user32 if sys.platform == "win32" else None

MEDIA_VK = {
    "play_pause": 0xB3,
    "next": 0xB0,
    "prev": 0xB1,
    "stop": 0xB2,
}


def press_media_key(action: str) -> None:
    vk = MEDIA_VK.get(action)
    if vk is None or user32 is None:
        log.warning("Onbekende media-actie: %s", action)
        return
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


def foreground_pid() -> int | None:
    if user32 is None:
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value or None


# ---------------------------------------------------------------------------
# Core Audio wrappers
# ---------------------------------------------------------------------------
E_RENDER, E_CAPTURE, E_ALL = 0, 1, 2
E_MULTIMEDIA = 1
DEVICE_STATE_ACTIVE = 1
AUDIO_SESSION_STATE_EXPIRED = 2


def _enumerator():
    return comtypes.CoCreateInstance(
        CLSID_MMDeviceEnumerator,
        IMMDeviceEnumerator,
        comtypes.CLSCTX_INPROC_SERVER,
    )


def _activate(imm_device, iface):
    return imm_device.Activate(iface._iid_, CLSCTX_ALL, None).QueryInterface(iface)


def _device_name(imm_device) -> str:
    try:
        return AudioUtilities.CreateDevice(imm_device).FriendlyName or "?"
    except Exception:
        return "?"


class Endpoint:
    """An audio device (speakers, headset, mic)."""

    def __init__(self, imm_device, flow: int):
        self.dev = imm_device
        self.flow = flow
        self.id = imm_device.GetId()
        self.name = _device_name(imm_device)
        self.vol = _activate(imm_device, IAudioEndpointVolume)
        try:
            self.meter = _activate(imm_device, IAudioMeterInformation)
        except Exception:
            self.meter = None

    def set_volume(self, v: float) -> None:
        self.vol.SetMasterVolumeLevelScalar(v, None)

    def set_mute(self, m: bool) -> None:
        self.vol.SetMute(int(m), None)

    def get_mute(self) -> bool:
        return bool(self.vol.GetMute())

    def peak(self) -> float:
        return self.meter.GetPeakValue() if self.meter else 0.0


class Session:
    """One app's audio session on one output device."""

    def __init__(self, ctl2, device_name: str):
        self.ctl = ctl2
        self.device_name = device_name
        self.pid = ctl2.GetProcessId()
        self.key = ctl2.GetSessionInstanceIdentifier()
        self.is_system = self.pid == 0
        self.process = "system" if self.is_system else _process_name(self.pid)
        self._simple = None
        self._meter = None

    @property
    def simple(self):
        if self._simple is None:
            self._simple = self.ctl.QueryInterface(ISimpleAudioVolume)
        return self._simple

    def set_volume(self, v: float) -> None:
        self.simple.SetMasterVolume(v, None)

    def set_mute(self, m: bool) -> None:
        self.simple.SetMute(int(m), None)

    def get_mute(self) -> bool:
        return bool(self.simple.GetMute())

    def peak(self) -> float:
        if self._meter is None:
            self._meter = self.ctl.QueryInterface(IAudioMeterInformation)
        return self._meter.GetPeakValue()


_pid_names: dict[int, str] = {}


def _process_name(pid: int) -> str:
    name = _pid_names.get(pid)
    if name is None:
        try:
            name = psutil.Process(pid).name().lower()
        except Exception:
            name = f"pid{pid}"
        _pid_names[pid] = name
    return name


class Audio:
    """Keeps a fresh view of devices and sessions. Must be used from one COM thread."""

    def __init__(self):
        self.enum = _enumerator()
        self.sessions: dict[str, Session] = {}
        self.endpoints: list[Endpoint] = []
        self.default_out: Endpoint | None = None
        self.default_in: Endpoint | None = None

    def refresh(self) -> list[Session]:
        """Re-scan devices and sessions. Returns sessions that are new since last scan."""
        known = {e.id: e for e in self.endpoints}
        endpoints = []
        for flow in (E_RENDER, E_CAPTURE):
            coll = self.enum.EnumAudioEndpoints(flow, DEVICE_STATE_ACTIVE)
            for i in range(coll.GetCount()):
                try:
                    dev = coll.Item(i)
                    endpoints.append(known.get(dev.GetId()) or Endpoint(dev, flow))
                except Exception as e:
                    log.debug("Endpoint skip: %s", e)
        self.endpoints = endpoints

        def default(flow):
            try:
                did = self.enum.GetDefaultAudioEndpoint(flow, E_MULTIMEDIA).GetId()
                return next((e for e in endpoints if e.id == did), None)
            except Exception:
                return None

        self.default_out = default(E_RENDER)
        self.default_in = default(E_CAPTURE)

        found: dict[str, Session] = {}
        for ep in endpoints:
            if ep.flow != E_RENDER:
                continue
            try:
                mgr = _activate(ep.dev, IAudioSessionManager2)
                se = mgr.GetSessionEnumerator()
                for i in range(se.GetCount()):
                    ctl = se.GetSession(i)
                    if ctl is None:
                        continue
                    ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                    if ctl2.GetState() == AUDIO_SESSION_STATE_EXPIRED:
                        continue
                    key = ctl2.GetSessionInstanceIdentifier()
                    found[key] = self.sessions.get(key) or Session(ctl2, ep.name)
            except Exception as e:
                log.debug("Session scan failed on %s: %s", ep.name, e)

        new = [s for k, s in found.items() if k not in self.sessions]
        self.sessions = found
        return new

    def find_render(self, needle: str) -> Endpoint | None:
        needle = needle.lower()
        return next((e for e in self.endpoints if e.flow == E_RENDER and needle in e.name.lower()), None)

    def find_device(self, needle: str) -> Endpoint | None:
        needle = needle.lower()
        return next((e for e in self.endpoints if needle in e.name.lower()), None)


def resolve_targets(a: "Audio", targets: list[str], mapped_procs: set[str]) -> list:
    """Turn config targets into Endpoint/Session objects."""
    out = []
    fg = None
    for t in targets:
        if t == "master":
            if a.default_out:
                out.append(a.default_out)
        elif t == "mic":
            if a.default_in:
                out.append(a.default_in)
        elif t.startswith("device:"):
            d = a.find_device(t[7:].strip())
            if d:
                out.append(d)
        elif t == "system":
            out += [s for s in a.sessions.values() if s.is_system]
        elif t == "focused":
            fg = fg if fg is not None else foreground_pid()
            if fg:
                fg_name = _process_name(fg)
                out += [s for s in a.sessions.values() if s.pid == fg or s.process == fg_name]
        elif t == "unmapped":
            out += [s for s in a.sessions.values()
                    if not s.is_system and s.process not in mapped_procs]
        else:
            p = _norm_proc(t)
            out += [s for s in a.sessions.values() if s.process == p]
    return out



# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v.strip().lower()]
    return [str(x).strip().lower() for x in v]


def _norm_proc(name: str) -> str:
    return name if name.endswith(".exe") or name == "system" else name + ".exe"


SPECIAL = {"master", "mic", "system", "focused", "unmapped"}
IGNORE_ASSIGN = {"explorer.exe", "python.exe", "pythonw.exe", "shellexperiencehost.exe",
                 "searchhost.exe", "startmenuexperiencehost.exe", "applicationframehost.exe"}
ASSIGN_TIMEOUT = 8.0
CLEAR_CONFIRM = 2.5
ACTIVITY_HOLD = 2.0   # seconds a 'smooth' activity LED stays on after the sound stops
CONFIG_HEADER = (
    "# nanoMixer config - bewerkt via het instellingen-venster of de controller.\n"
    "# Je mag dit bestand ook met de hand aanpassen; zie README.md voor alle opties.\n\n"
)
APP_NAMES = {
    "chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox", "opera.exe": "Opera",
    "brave.exe": "Brave", "spotify.exe": "Spotify", "discord.exe": "Discord", "steam.exe": "Steam",
    "vlc.exe": "VLC", "ms-teams.exe": "Teams", "zoom.exe": "Zoom", "obs64.exe": "OBS",
    "whatsapp.exe": "WhatsApp", "applemusic.exe": "Apple Music",
}


def pretty_name(proc: str) -> str:
    p = proc.lower()
    p = p if p.endswith(".exe") else p + ".exe"
    if p in APP_NAMES:
        return APP_NAMES[p]
    base = p[:-4]
    return base[:1].upper() + base[1:]


def _dev_name(v) -> str:
    v = str(v or "").strip()
    if v.lower().startswith("device:"):
        v = v[7:].strip()
    return "" if v.lower() in ("", "default", "standaard") else v


def _store(d: dict, key: str, vals: list[str]):
    if not vals:
        d.pop(key, None)
    elif len(vals) == 1:
        d[key] = vals[0]
    else:
        d[key] = vals


@dataclass
class Strip:
    name: str
    fader: list[str]
    knob: list[str]
    buttons: dict[str, str]
    color: str = "#4FA3FF"
    output: str = ""        # render device name (substring); "" = Windows default
    output_alt: str = ""    # second device for the 'output_swap' button


STRIP_COLORS = ["#FF8A3D", "#4FA3FF", "#1DB954", "#7C8CF8", "#F25F5C", "#F5C542", "#B07CF8", "#2DD4BF"]


@dataclass
class Config:
    port: str = "nanoKONTROL2"
    channel: int = 0
    led_feedback: bool = True
    activity_led: str = "sound"   # sound = flikkert mee, smooth = mee maar rustig, steady = aan zolang app actief
    curve: float = 1.0
    osd_enabled: bool = True
    osd_position: str = "top-right"
    open_settings_on_start: bool = False
    strips: list[Strip] = field(default_factory=list)
    transport: dict[str, str] = field(default_factory=dict)
    mapped_procs: set[str] = field(default_factory=set)

    @staticmethod
    def load(path: Path) -> "Config":
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        midi = raw.get("midi", {}) or {}
        cfg = Config(
            port=str(midi.get("port", "nanoKONTROL2")),
            channel=int(midi.get("channel", 1)) - 1,
            led_feedback=bool(midi.get("led_feedback", True)),
            activity_led=str(midi.get("activity_led", "sound")).lower(),
            curve=float(raw.get("volume_curve", 1.0)),
            transport={k: str(v).lower() for k, v in (raw.get("transport") or {}).items()},
            osd_enabled=bool((raw.get("osd") or {}).get("enabled", True)),
            osd_position=str((raw.get("osd") or {}).get("position", "top-right")).lower(),
            open_settings_on_start=bool((raw.get("startup") or {}).get("open_settings", False)),
        )
        for i, s in enumerate((raw.get("strips") or [])[:8]):
            s = s or {}
            strip = Strip(
                name=str(s.get("name", f"Strip {i + 1}")),
                fader=_as_list(s.get("fader")),
                knob=_as_list(s.get("knob")),
                buttons={b: str(s.get(b, "none")).lower() for b in ("S", "M", "R")},
                color=str(s.get("color") or STRIP_COLORS[i % 8]),
                output=_dev_name(s.get("output")),
                output_alt=_dev_name(s.get("output_alt")),
            )
            cfg.strips.append(strip)
        while len(cfg.strips) < 8:
            n = len(cfg.strips)
            cfg.strips.append(Strip(f"Strip {n + 1}", [], [], {"S": "none", "M": "none", "R": "none"},
                                    STRIP_COLORS[n % 8]))
        for s in cfg.strips:
            for t in s.fader + s.knob:
                if t not in SPECIAL and not t.startswith("device:"):
                    cfg.mapped_procs.add(_norm_proc(t))
        return cfg


# ---------------------------------------------------------------------------
# Mixer engine
# ---------------------------------------------------------------------------
class Mixer:
    def __init__(self):
        self.cfg = Config.load(CONFIG_PATH)
        self.cfg_mtime = CONFIG_PATH.stat().st_mtime
        self.q: queue.Queue = queue.Queue()
        self.stop_evt = threading.Event()
        self.inport = None
        self.outport = None
        self.status = "Opstarten..."
        # Remembered state, so apps that start later get the right volume/mute.
        self.values: dict[tuple[str, int], float] = {}   # ("fader"/"knob", strip) -> 0..1
        self.mutes: dict[tuple[str, int], bool] = {}     # ("fader"/"knob", strip) -> muted
        self.leds: dict[int, bool] = {}
        self.audio: Audio | None = None
        self.on_status = lambda s: None
        self.osd = lambda **kw: None           # replaced by Osd.show when the popup runs
        self.assign_pending: tuple[str, float] | None = None   # (process, deadline)
        self.clear_pending: tuple[int, float] | None = None    # (strip, deadline)
        self._last_sound: dict[int, float] = {}
        self.policy = None                      # AudioPolicy, created in the COM thread
        self._routed: dict[int, str] = {}       # pid -> endpoint id we sent it to

    # -- target resolution ---------------------------------------------------
    def resolve(self, targets: list[str]) -> list:
        return resolve_targets(self.audio, targets, self.cfg.mapped_procs)

    def _matches(self, sess: Session, targets: list[str]) -> bool:
        return any(sess is x for x in self.resolve(targets))

    def curve(self, v: float) -> float:
        return max(0.0, min(1.0, v ** self.cfg.curve))

    # -- MIDI ----------------------------------------------------------------
    def _open_midi(self) -> bool:
        needle = self.cfg.port.lower()
        ins = [n for n in mido.get_input_names() if needle in n.lower()]
        outs = [n for n in mido.get_output_names() if needle in n.lower()]
        if not ins:
            return False
        try:
            self.inport = mido.open_input(ins[0], callback=self.q.put)
            self.outport = mido.open_output(outs[0]) if outs else None
            self.leds.clear()
            log.info("MIDI verbonden: %s", ins[0])
            return True
        except Exception as e:
            log.warning("Kan MIDI-poort niet openen (bezet door een ander programma?): %s", e)
            self._close_midi()
            return False

    def _close_midi(self):
        for p in (self.inport, self.outport):
            try:
                if p:
                    p.close()
            except Exception:
                pass
        self.inport = self.outport = None

    def _midi_still_there(self) -> bool:
        try:
            return self.inport is not None and self.inport.name in mido.get_input_names()
        except Exception:
            return False

    def set_led(self, cc: int, on: bool):
        if not (self.cfg.led_feedback and self.outport):
            return
        if self.leds.get(cc) == on:
            return
        self.leds[cc] = on
        try:
            self.outport.send(mido.Message("control_change", channel=self.cfg.channel,
                                           control=cc, value=127 if on else 0))
        except Exception as e:
            log.debug("LED send failed: %s", e)

    # -- actions -------------------------------------------------------------
    def apply_volume(self, kind: str, idx: int, raw: int):
        strip = self.cfg.strips[idx]
        targets = strip.fader if kind == "fader" else strip.knob
        if not targets:
            return
        v = self.curve(raw / 127.0)
        self.values[(kind, idx)] = v
        objs = self.resolve(targets)
        for t in objs:
            try:
                t.set_volume(v)
            except Exception as e:
                log.debug("set_volume failed: %s", e)
        self.show_level(kind, idx, objs, v)

    # -- popup ---------------------------------------------------------------
    def describe(self, targets: list[str], objs: list) -> tuple[str, object, str]:
        """(subtitle, icon image or None, emoji) for a list of targets."""
        sessions = [o for o in objs if isinstance(o, Session) and not o.is_system]
        names = []
        for o in sessions:
            n = pretty_name(o.process)
            if n not in names:
                names.append(n)
        icon = None
        if sessions:
            try:
                import icons
                icon = icons.get_icon(sessions[0].process, sessions[0].pid)
            except Exception:
                icon = None
        emoji = "🔊"
        first = targets[0] if targets else ""
        if first == "mic":
            emoji = "🎙"
        elif first == "system":
            emoji = "🔔"
        elif first.startswith("device:"):
            emoji = "🎧"
        if names:
            sub = names[0] + (f" +{len(names) - 1}" if len(names) > 1 else "")
        else:
            labels = {"master": "Master", "mic": "Microfoon", "system": "Systeemgeluiden",
                      "focused": "Voorgrond-app (niks actief)", "unmapped": "Alle andere apps (niks actief)"}
            if first in labels:
                sub = labels[first]
            elif first.startswith("device:"):
                sub = first[7:].strip()
            elif first:
                sub = pretty_name(first) + " (speelt niet)"
            else:
                sub = ""
        return sub, icon, emoji

    def show_level(self, kind: str, idx: int, objs: list, v: float, muted: bool | None = None):
        strip = self.cfg.strips[idx]
        targets = strip.fader if kind == "fader" else strip.knob
        if muted is None:
            muted = self.mutes.get((kind, idx), False)
        sub, icon, emoji = self.describe(targets, objs)
        if kind == "knob":
            sub = "Knob · " + sub
        self.osd(title=strip.name, subtitle=sub, value=v, muted=muted, color=strip.color,
                 icon=icon, emoji=emoji)

    def message(self, title: str, text: str, idx: int | None = None, icon=None,
                emoji: str = "🎛", duration: float = 2.0):
        color = self.cfg.strips[idx].color if idx is not None else "#4FA3FF"
        self.osd(title=title, subtitle=text, value=None, color=color, icon=icon, emoji=emoji,
                 duration=duration, force=True)

    def toggle_mute(self, kind: str, idx: int):
        strip = self.cfg.strips[idx]
        targets = strip.fader if kind == "fader" else strip.knob
        objs = self.resolve(targets)
        if not targets:
            return
        current = self.mutes.get((kind, idx))
        if current is None:
            current = bool(objs) and all(o.get_mute() for o in objs)
        new = not current
        self.mutes[(kind, idx)] = new
        for o in objs:
            try:
                o.set_mute(new)
            except Exception as e:
                log.debug("set_mute failed: %s", e)
        self.show_level(kind, idx, objs, self.values.get((kind, idx), 1.0), muted=new)

    def run_action(self, action: str, idx: int | None):
        if action.startswith("media:"):
            press_media_key(action[6:])
        elif action == "mute" and idx is not None:
            self.toggle_mute("fader", idx)
        elif action == "mute_knob" and idx is not None:
            self.toggle_mute("knob", idx)
        elif action == "clear" and idx is not None:
            self.request_clear(idx)
        elif action == "assign":
            self.start_assign()
        elif action == "output_swap" and idx is not None:
            self.swap_output(idx)

    # -- per-app output device -------------------------------------------------
    def apply_outputs(self):
        """Send apps on strips with an 'output' to that device; undo it for apps that left."""
        if not (self.policy and self.policy.available()):
            return
        desired: dict[int, tuple[str, str]] = {}
        for strip in self.cfg.strips:
            if not strip.output:
                continue
            ep = self.audio.find_render(strip.output)
            if ep is None:
                continue
            for o in self.resolve([t for t in strip.fader if t != "focused"]):
                if isinstance(o, Session) and not o.is_system and o.pid:
                    desired[o.pid] = (ep.id, ep.name)
        for pid, (epid, epname) in desired.items():
            if self._routed.get(pid) != epid:
                if self.policy.set_output(pid, epid):
                    log.info("Uitvoer: %s -> %s", _process_name(pid), epname)
                self._routed[pid] = epid
        for pid in [p for p in self._routed if p not in desired]:
            self.policy.set_output(pid, None)
            log.info("Uitvoer: %s -> Windows standaard", _process_name(pid))
            del self._routed[pid]

    def swap_output(self, idx: int):
        strip = self.cfg.strips[idx]
        new_out, new_alt = strip.output_alt, strip.output
        if not new_out and not new_alt:
            self.message(f"{strip.name}: geen uitvoer ingesteld",
                         "Kies in Instellingen een uitvoer en wissel-uitvoer voor deze strip.", idx=idx, emoji="🎧")
            return

        def change(raw):
            strips = raw.setdefault("strips", [])
            strips[:] = [st or {} for st in strips]
            while len(strips) <= idx:
                strips.append({"name": f"Strip {len(strips) + 1}"})
            st = strips[idx]
            for k, v in (("output", new_out), ("output_alt", new_alt)):
                if v:
                    st[k] = v
                else:
                    st.pop(k, None)

        if self.edit_config(change):
            self.apply_outputs()
            self.message(f"{strip.name} → {new_out or 'Windows standaard'}",
                         "Sommige apps wisselen pas als hun geluid even herstart.", idx=idx, emoji="🎧")

    # -- SET: assign the foreground app to a strip ---------------------------
    def start_assign(self):
        if self.assign_pending and time.monotonic() < self.assign_pending[1]:
            self.assign_pending = None
            self.message("Toewijzen geannuleerd", "", duration=1.2)
            return
        pid = foreground_pid()
        name = _process_name(pid) if pid else None
        if not name or name in IGNORE_ASSIGN:
            self.message("Geen app gevonden", "Klik eerst in het venster van de app en druk dan op SET.")
            return
        self.assign_pending = (name, time.monotonic() + ASSIGN_TIMEOUT)
        icon = None
        try:
            import icons
            icon = icons.get_icon(name, pid)
        except Exception:
            pass
        self.message(f"{pretty_name(name)} toewijzen",
                     "Beweeg een fader/knob of druk een knop van de strip. SET = annuleren.",
                     icon=icon, emoji="🎯", duration=ASSIGN_TIMEOUT)

    def finish_assign(self, kind: str, idx: int):
        name, _ = self.assign_pending
        self.assign_pending = None
        key = "knob" if kind == "knob" else "fader"

        def change(raw):
            strips = raw.setdefault("strips", [])
            strips[:] = [st or {} for st in strips]
            while len(strips) < 8:
                strips.append({"name": f"Strip {len(strips) + 1}"})
            for st in strips:
                for k in ("fader", "knob"):
                    vals = [v for v in _as_list(st.get(k)) if _norm_proc(v) != name]
                    _store(st, k, vals)
            target = strips[idx]
            vals = _as_list(target.get(key))
            vals.append(name)
            _store(target, key, vals)

        if self.edit_config(change):
            icon = None
            try:
                import icons
                icon = icons.get_icon(name)
            except Exception:
                pass
            self.message(f"{pretty_name(name)} → {self.cfg.strips[idx].name}",
                         f"Staat nu op de {'knob' if key == 'knob' else 'fader'} van strip {idx + 1}.",
                         idx=idx, icon=icon, emoji="✅")
            # give it the volume that fader/knob is already at
            v = self.values.get((key, idx))
            if v is not None:
                for o in self.resolve([name]):
                    try:
                        o.set_volume(v)
                    except Exception:
                        pass

    # -- R: clear a strip (press twice) -----------------------------------------
    def request_clear(self, idx: int):
        now = time.monotonic()
        if self.clear_pending and self.clear_pending[0] == idx and now < self.clear_pending[1]:
            self.clear_pending = None

            def change(raw):
                strips = raw.setdefault("strips", [])
                strips[:] = [st or {} for st in strips]
                while len(strips) <= idx:
                    strips.append({"name": f"Strip {len(strips) + 1}"})
                strips[idx].pop("fader", None)

            if self.edit_config(change):
                self.message(f"{self.cfg.strips[idx].name} leeggemaakt",
                             "Deze fader stuurt nu niks meer aan.", idx=idx, emoji="🧹")
            return
        self.clear_pending = (idx, now + CLEAR_CONFIRM)
        self.message(f"{self.cfg.strips[idx].name} leegmaken?",
                     "Druk nog eens op R om alle apps van deze fader te halen.",
                     idx=idx, emoji="🧹", duration=CLEAR_CONFIRM)

    def edit_config(self, change) -> bool:
        """Load config.yaml, let change(raw) edit it, write it back and reload."""
        try:
            raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
            change(raw)
            text = CONFIG_HEADER + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True)
            tmp = CONFIG_PATH.with_suffix(".yaml.tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(CONFIG_PATH)
            self.cfg = Config.load(CONFIG_PATH)
            self.cfg_mtime = CONFIG_PATH.stat().st_mtime
            self.leds.clear()
            return True
        except Exception as e:
            log.error("Config aanpassen mislukt: %s", e)
            self.message("Opslaan mislukt", str(e)[:80], emoji="⚠")
            return False

    def handle(self, msg):
        if msg.type != "control_change" or msg.channel != self.cfg.channel:
            return
        entry = CC_MAP.get(msg.control)
        if not entry:
            return
        kind, what = entry

        # Assign mode: the first strip control you touch gets the app.
        if self.assign_pending:
            if time.monotonic() > self.assign_pending[1]:
                self.assign_pending = None
            elif kind in ("fader", "knob") or (kind == "button" and msg.value > 0):
                idx = what if kind != "button" else what[1]
                self.finish_assign(kind, idx)
                if kind == "button":
                    return
        if kind in ("fader", "knob"):
            self.apply_volume(kind, what, msg.value)
        elif kind == "button" and msg.value > 0:
            btn, idx = what
            self.run_action(self.cfg.strips[idx].buttons.get(btn, "none"), idx)
        elif kind == "transport" and msg.value > 0:
            self.run_action(self.cfg.transport.get(what, "none"), None)

    # -- periodic jobs -------------------------------------------------------
    def on_new_sessions(self, new: list[Session]):
        """Give freshly started apps the volume/mute their fader says."""
        for s in new:
            log.info("Nieuwe audio-app: %s (%s)", s.process, s.device_name)
            if not s.is_system:
                try:
                    import icons
                    icons.get_icon(s.process, s.pid)  # warms the icon cache for the UI
                except Exception:
                    pass
            for (kind, idx), v in self.values.items():
                strip = self.cfg.strips[idx]
                targets = strip.fader if kind == "fader" else strip.knob
                if self._matches(s, targets):
                    try:
                        s.set_volume(v)
                        if (kind, idx) in self.mutes:
                            s.set_mute(self.mutes[(kind, idx)])
                    except Exception:
                        pass

    def activity_on(self, cc: int, strip: "Strip") -> bool:
        mode = self.cfg.activity_led
        try:
            objs = self.resolve(strip.fader)
            if mode == "steady":
                # on as long as something on this fader exists (app open / device present)
                return bool(objs)
            playing = any(o.peak() > 0.01 for o in objs)
        except Exception:
            return False
        if mode != "smooth":
            return playing
        now = time.monotonic()
        if playing:
            self._last_sound[cc] = now
        return now - self._last_sound.get(cc, 0) < ACTIVITY_HOLD

    def update_leds(self):
        if not (self.cfg.led_feedback and self.outport):
            return
        for idx, strip in enumerate(self.cfg.strips):
            for btn, action in strip.buttons.items():
                cc = BUTTON_CC[btn][idx]
                if action in ("mute", "mute_knob"):
                    objs = self.resolve(strip.fader if action == "mute" else strip.knob)
                    try:
                        on = bool(objs) and all(o.get_mute() for o in objs)
                    except Exception:
                        on = False
                    # keep remembered state in sync with changes made in Windows itself
                    if objs:
                        self.mutes[("fader" if action == "mute" else "knob", idx)] = on
                    self.set_led(cc, on)
                elif action == "activity":
                    self.set_led(cc, self.activity_on(cc, strip))
                elif action == "clear":
                    cp = self.clear_pending
                    self.set_led(cc, bool(cp and cp[0] == idx and time.monotonic() < cp[1]))
                else:
                    self.set_led(cc, False)
        # SET (or whichever transport button does 'assign') blinks while waiting
        ap = self.assign_pending
        waiting = bool(ap and time.monotonic() < ap[1])
        for name, action in self.cfg.transport.items():
            if action == "assign":
                self.set_led(TRANSPORT_CC[name], waiting and int(time.monotonic() * 3) % 2 == 0)

    def check_config(self):
        try:
            m = CONFIG_PATH.stat().st_mtime
        except OSError:
            return
        if m == self.cfg_mtime:
            return
        self.cfg_mtime = m
        try:
            new = Config.load(CONFIG_PATH)
        except Exception as e:
            log.error("Config fout, oude config blijft actief: %s", e)
            self.set_status(f"Config fout: {e}")
            return
        port_changed = new.port != self.cfg.port
        self.cfg = new
        self.leds.clear()
        log.info("Config herladen")
        if port_changed:
            self._close_midi()

    def set_status(self, s: str):
        if s != self.status:
            self.status = s
            self.on_status(s)

    # -- main loop (runs in its own thread) ----------------------------------
    def run(self):
        comtypes.CoInitialize()
        try:
            self.audio = Audio()
            self.audio.refresh()
            try:
                from audio_policy import AudioPolicy
                self.policy = AudioPolicy()
            except Exception as e:
                log.warning("Per-app uitvoer niet beschikbaar: %s", e)
            last_scan = last_led = last_midi_check = last_cfg = 0.0
            while not self.stop_evt.is_set():
                now = time.monotonic()

                if now - last_midi_check > 2.0:
                    last_midi_check = now
                    if self.inport is not None and not self._midi_still_there():
                        log.info("nanoKONTROL2 losgekoppeld")
                        self._close_midi()
                    if self.inport is None:
                        if self._open_midi():
                            self.set_status("Verbonden met nanoKONTROL2")
                        else:
                            self.set_status("Wachten op nanoKONTROL2...")

                if now - last_cfg > 1.0:
                    last_cfg = now
                    self.check_config()

                if now - last_scan > 1.5:
                    last_scan = now
                    try:
                        self.on_new_sessions(self.audio.refresh())
                        self.apply_outputs()
                    except Exception as e:
                        log.warning("Audio scan fout: %s", e)

                # Drain MIDI queue; for faders/knobs only the latest value counts.
                latest: dict[int, object] = {}
                buttons = []
                try:
                    msg = self.q.get(timeout=0.05)
                    while True:
                        if msg.type == "control_change" and CC_MAP.get(msg.control, ("",))[0] in ("fader", "knob"):
                            latest[msg.control] = msg
                        else:
                            buttons.append(msg)
                        msg = self.q.get_nowait()
                except queue.Empty:
                    pass
                for m in list(latest.values()) + buttons:
                    try:
                        self.handle(m)
                    except Exception as e:
                        log.warning("Fout bij %s: %s", m, e)

                if now - last_led > 0.1:
                    last_led = now
                    try:
                        self.update_leds()
                    except Exception as e:
                        log.debug("LED update fout: %s", e)
        except Exception:
            log.exception("Mixer gecrasht")
            self.set_status("Gecrasht, zie nanomixer.log")
        finally:
            for cc in list(self.leds):
                self.set_led(cc, False)
            self._close_midi()
            comtypes.CoUninitialize()


# ---------------------------------------------------------------------------
# Tray icon
# ---------------------------------------------------------------------------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _autostart_value() -> str | None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return str(winreg.QueryValueEx(k, APP_NAME)[0])
    except OSError:
        return None


STARTUP_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def _startup_disabled() -> bool:
    """True if the user switched nanoMixer off in Task Manager > Startup apps."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_APPROVED_KEY) as k:
            data = winreg.QueryValueEx(k, APP_NAME)[0]
            return bool(data) and bool(data[0] & 1)   # odd first byte = disabled
    except OSError:
        return False


def autostart_enabled() -> bool:
    return _autostart_value() is not None and not _startup_disabled()


def fix_autostart_path():
    """Autostart on, but pointing at an old folder (app was moved)? Point it here.
    If autostart is off, leave it off."""
    try:
        value = _autostart_value()
        here = app_command()[-1]
        if value is not None and here.lower() not in value.lower():
            installed = re.match(r'"([^"]+\\nanoMixer\.exe)"', value, re.I)
            if not FROZEN and installed and Path(installed[1]).exists():
                return   # running from source next to an installed copy: leave that one alone
            _write_autostart()   # keeps a "disabled" mark from Task Manager
            log.info("Starten met Windows bijgewerkt: %s -> %s", value, _autostart_value())
    except Exception as e:
        log.warning("Autostart-pad bijwerken mislukt: %s", e)


def _write_autostart():
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, " ".join(f'"{a}"' for a in app_command()))


def set_autostart(on: bool):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            _write_autostart()
            # also clear a "disabled" mark from Task Manager > Startup apps
            try:
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, STARTUP_APPROVED_KEY, 0,
                                        winreg.KEY_SET_VALUE) as sk:
                    winreg.SetValueEx(sk, APP_NAME, 0, winreg.REG_BINARY, bytes([2] + [0] * 11))
            except OSError:
                pass
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


def launch_settings():
    import subprocess
    subprocess.Popen(app_command() + ["--settings"], cwd=str(DATA_DIR))


def first_run():
    """No config.yaml yet: take it from the Python version this pc used before, else the example."""
    if CONFIG_PATH.exists():
        return
    import shutil
    if FROZEN:
        # "Start met Windows" still points at the old nanomixer.py, so that is where the config is.
        old = re.search(r'"([^"]+\\nanomixer\.py)"', _autostart_value() or "", re.I)
        old_dir = Path(old[1]).parent if old else None
        if old_dir and (old_dir / "config.yaml").exists():
            if (old_dir / "icons").is_dir():
                shutil.copytree(old_dir / "icons", DATA_DIR / "icons", dirs_exist_ok=True)
            shutil.copyfile(old_dir / "config.yaml", CONFIG_PATH)
            log.info("Instellingen overgenomen uit %s", old_dir)
            return
    shutil.copyfile(RES_DIR / "config.example.yaml", CONFIG_PATH)


def make_icon():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, 62, 62), 10, fill=(30, 30, 36, 255))
    for i, h in enumerate((38, 20, 30)):
        x = 14 + i * 18
        d.line((x, 12, x, 52), fill=(120, 120, 130, 255), width=3)
        d.rectangle((x - 6, h - 4, x + 6, h + 4), fill=(255, 140, 0, 255))
    return img


def run_tray(mixer: Mixer):
    import pystray
    from pystray import Menu, MenuItem as Item

    def open_config(*_):
        os.startfile(str(CONFIG_PATH))

    def open_settings(*_):
        launch_settings()

    def open_log(*_):
        os.startfile(str(LOG_PATH))

    def toggle_autostart(*_):
        set_autostart(not autostart_enabled())

    def quit_app(icon, *_):
        mixer.stop_evt.set()
        icon.stop()

    icon = pystray.Icon(
        APP_NAME,
        make_icon(),
        APP_NAME,
        menu=Menu(
            Item(lambda _: mixer.status, None, enabled=False),
            Menu.SEPARATOR,
            Item("Instellingen...", open_settings, default=True),
            Item("Config-bestand openen", open_config),
            Item("Log openen", open_log),
            Item("Start met Windows", toggle_autostart, checked=lambda _: autostart_enabled()),
            Menu.SEPARATOR,
            Item("Afsluiten", quit_app),
        ),
    )

    def on_status(s):
        icon.title = f"{APP_NAME} - {s}"
        try:
            icon.update_menu()
        except Exception:
            pass

    mixer.on_status = on_status
    icon.run()


# ---------------------------------------------------------------------------
# CLI helpers
# ---------------------------------------------------------------------------
def cmd_list():
    print("MIDI inputs :", mido.get_input_names())
    print("MIDI outputs:", mido.get_output_names())
    comtypes.CoInitialize()
    a = Audio()
    a.refresh()
    print("\nAudio-apparaten:")
    for e in a.endpoints:
        tag = " (standaard)" if e in (a.default_out, a.default_in) else ""
        print(f"  [{'uit' if e.flow == E_RENDER else 'in '}] {e.name}{tag}")
    print("\nApps met een audiosessie (gebruik deze namen in config.yaml):")
    for s in sorted(a.sessions.values(), key=lambda s: s.process):
        print(f"  {s.process:30s} op {s.device_name}")


def cmd_monitor():
    cfg = Config.load(CONFIG_PATH)
    names = [n for n in mido.get_input_names() if cfg.port.lower() in n.lower()]
    if not names:
        print("Geen nanoKONTROL2 gevonden. Poorten:", mido.get_input_names())
        return
    print(f"Luisteren op {names[0]} (Ctrl+C om te stoppen)")
    with mido.open_input(names[0]) as port:
        for msg in port:
            print(msg, "->", CC_MAP.get(getattr(msg, "control", -1), "?"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="toon MIDI-poorten, audio-apparaten en apps")
    ap.add_argument("--monitor", action="store_true", help="toon binnenkomende MIDI-berichten")
    ap.add_argument("--settings", action="store_true", help="open het instellingen-venster")
    ap.add_argument("--enable-autostart", action="store_true",
                    help="zet 'Start met Windows' aan en stop (gebruikt door de installer)")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    ap.add_argument("--debug", action="store_true", help="uitgebreide logging")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8")]
        + ([logging.StreamHandler()] if sys.stdout else []),
    )

    first_run()
    if args.enable_autostart:
        return set_autostart(True)
    if args.settings:
        import settings_ui
        return settings_ui.main(CONFIG_PATH)
    if args.list:
        return cmd_list()
    if args.monitor:
        return cmd_monitor()

    # Single instance: a second copy would fight over the MIDI port.
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\nanoMixerSingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        log.info("nanoMixer draait al")
        return

    fix_autostart_path()

    mixer = Mixer()
    worker = threading.Thread(target=mixer.run, name="mixer", daemon=True)
    worker.start()
    if mixer.cfg.open_settings_on_start:
        try:
            launch_settings()
        except Exception:
            log.exception("Instellingen openen bij start mislukt")
    try:
        osd = None
        try:
            from osd import Osd
            osd = Osd(lambda: (mixer.cfg.osd_enabled, mixer.cfg.osd_position), mixer.stop_evt)
            mixer.osd = osd.show
        except Exception:
            log.exception("Volume-popup kon niet starten")
        if osd is not None:
            # tkinter (popup) wants the main thread; the tray icon is happy in its own.
            threading.Thread(target=run_tray, args=(mixer,), name="tray", daemon=True).start()
            osd.run()
        else:
            run_tray(mixer)
    finally:
        mixer.stop_evt.set()
        worker.join(timeout=3)
        del mutex


if __name__ == "__main__":
    main()
