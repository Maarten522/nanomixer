"""Per-app uitvoerapparaat kiezen (zoals Instellingen > Volumemixer > Uitvoerapparaat per app).

Gebruikt de ongedocumenteerde Windows-interface IAudioPolicyConfigFactory, net als EarTrumpet.
Windows onthoudt de keuze per app, ook na een herstart van die app.
Kan stukgaan bij een grote Windows-update; dan geeft available() False en gebeurt er gewoon niks.
"""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes as wt

log = logging.getLogger("nanoMixer")

MMDEVAPI_TOKEN = "\\\\?\\SWD#MMDEVAPI#"
DEVINTERFACE_AUDIO_RENDER = "#{e6327cad-dcec-4949-ae8a-991e976a79d2}"
IIDS = [
    "{ab3d4648-e242-459f-b02f-541c70306324}",  # Windows 10 21H2+ / Windows 11
    "{2a59116d-6c4f-45e0-a74f-707e3fef9258}",  # older Windows 10
]
SLOT_SET = 6 + 19   # IInspectable (6 slots) + 19 methods we don't use
E_RENDER = 0
E_CONSOLE, E_MULTIMEDIA = 0, 1

HSTRING = ctypes.c_void_p


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _guid(s: str) -> _GUID:
    g = _GUID()
    ctypes.oledll.ole32.CLSIDFromString(wt.LPCWSTR(s), ctypes.byref(g))
    return g


class AudioPolicy:
    def __init__(self):
        self.factory = None
        self._set = None
        if sys.platform != "win32":
            return
        try:
            combase = ctypes.windll.combase
            combase.WindowsCreateString.argtypes = [wt.LPCWSTR, ctypes.c_uint32, ctypes.POINTER(HSTRING)]
            combase.WindowsDeleteString.argtypes = [HSTRING]
            combase.RoGetActivationFactory.argtypes = [HSTRING, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
            combase.RoGetActivationFactory.restype = ctypes.c_long
            self.combase = combase
            name = "Windows.Media.Internal.AudioPolicyConfig"
            hname = HSTRING()
            combase.WindowsCreateString(name, len(name), ctypes.byref(hname))
            try:
                for iid in IIDS:
                    fac = ctypes.c_void_p()
                    hr = combase.RoGetActivationFactory(hname, ctypes.byref(_guid(iid)), ctypes.byref(fac))
                    if hr == 0 and fac.value:
                        self.factory = fac
                        vtbl = ctypes.cast(fac, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                        proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wt.UINT, ctypes.c_int,
                                                   ctypes.c_int, HSTRING)
                        self._set = proto(vtbl[SLOT_SET])
                        log.info("Per-app uitvoer beschikbaar (%s)", iid)
                        break
            finally:
                combase.WindowsDeleteString(hname)
        except Exception as e:
            log.warning("Per-app uitvoer niet beschikbaar: %s", e)
            self.factory = None

    def available(self) -> bool:
        return self._set is not None

    def set_output(self, pid: int, endpoint_id: str | None) -> bool:
        """Route process `pid` to endpoint (IMMDevice id), or back to the Windows default with None."""
        if not self._set or not pid:
            return False
        h = HSTRING()
        if endpoint_id:
            full = MMDEVAPI_TOKEN + endpoint_id + DEVINTERFACE_AUDIO_RENDER
            self.combase.WindowsCreateString(full, len(full), ctypes.byref(h))
        try:
            ok = True
            for role in (E_MULTIMEDIA, E_CONSOLE):
                hr = self._set(self.factory, pid, E_RENDER, role, h)
                if hr != 0:
                    log.warning("Uitvoer zetten mislukt voor pid %s: 0x%08X", pid, hr & 0xFFFFFFFF)
                    ok = False
            return ok
        finally:
            if h.value:
                self.combase.WindowsDeleteString(h)
