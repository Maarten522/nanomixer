"""Schrijft THIRD-PARTY-LICENSES.txt voor alles wat PyInstaller in de exe stopt.

De teksten komen uit de pakketten zelf, zodat ze altijd bij de gebouwde versies passen.
Duikt er een library op die hier niet bekend is, dan stopt de build.
"""
import importlib.metadata as md
import sys
from pathlib import Path

OWN = {p.stem for p in Path(__file__).resolve().parent.parent.glob("*.py")}
LICENSE_NAMES = ("license", "copying", "notice")

# distribution -> (license, website)
PACKAGES = {
    "comtypes": ("MIT", "https://github.com/enthought/comtypes"),
    "customtkinter": ("MIT", "https://github.com/TomSchimansky/CustomTkinter"),
    "darkdetect": ("BSD-3-Clause", "https://github.com/albertosottile/darkdetect"),
    "mido": ("MIT", "https://github.com/mido/mido"),
    "packaging": ("Apache-2.0 OR BSD-2-Clause", "https://github.com/pypa/packaging"),
    "pillow": ("MIT-CMU, plus the bundled image libraries listed below", "https://github.com/python-pillow/Pillow"),
    "psutil": ("BSD-3-Clause", "https://github.com/giampaolo/psutil"),
    "pycaw": ("MIT", "https://github.com/AndreMiras/pycaw"),
    "pystray": ("LGPL-3.0", "https://github.com/moses-palmer/pystray"),
    "python-rtmidi": ("MIT, including RtMidi", "https://github.com/SpotlightKid/python-rtmidi"),
    "pyyaml": ("MIT, including LibYAML", "https://github.com/yaml/pyyaml"),
    "six": ("MIT", "https://github.com/benjaminp/six"),
}

INTRO = """THIRD-PARTY SOFTWARE IN NANOMIXER

nanoMixer itself is MIT licensed, see LICENSE. The Windows version also contains the
software below. Each part stays under its own license.

ABOUT PYSTRAY (LGPL-3.0)
nanoMixer uses the library pystray, which is covered by the GNU Lesser General Public
License version 3. It is unmodified and is installed as plain source code in the folder
_internal\\pystray, so you can replace it with your own modified version. Its license
texts (LGPL and GPL) are included below. You may modify nanoMixer for your own use and
reverse engineer it to debug such modifications. The source code of nanoMixer and its
build script are at https://github.com/Maarten522/nanomixer
"""

MIT = """Permission is hereby granted, free of charge, to any person obtaining a copy of this
software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons
to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE
FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE."""

# Parts that come along with Python or customtkinter without their own license file.
EXTRA = [
    ("Expat (in Python)", "MIT", "https://libexpat.github.io",
     "Copyright (c) 1998-2000 Thai Open Source Software Center Ltd and Clark Cooper\n"
     "Copyright (c) 2001-2025 Expat maintainers\n\n" + MIT),
    ("zlib (in Python)", "Zlib", "https://zlib.net",
     """Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler

This software is provided 'as-is', without any express or implied warranty. In no event
will the authors be held liable for any damages arising from the use of this software.

Permission is granted to anyone to use this software for any purpose, including commercial
applications, and to alter it and redistribute it freely, subject to the following
restrictions:

1. The origin of this software must not be misrepresented; you must not claim that you
   wrote the original software. If you use this software in a product, an acknowledgment
   in the product documentation would be appreciated but is not required.
2. Altered source versions must be plainly marked as such, and must not be misrepresented
   as being the original software.
3. This notice may not be removed or altered from any source distribution."""),
    ("libmpdec (in Python)", "BSD-2-Clause", "https://www.bytereef.org/mpdecimal/",
     """Copyright (c) 2008-2020 Stefan Krah. All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are
permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of
   conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice, this list of
   conditions and the following disclaimer in the documentation and/or other materials
   provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED
WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE AUTHOR OR
CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR
OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE."""),
    ("LibYAML (in PyYAML)", "MIT", "https://github.com/yaml/libyaml",
     "Copyright (c) 2017-2020 Ingy dot Net\nCopyright (c) 2006-2016 Kirill Simonov\n\n" + MIT),
    ("XZ Utils liblzma (in Python)", "Public domain", "https://tukaani.org/xz/", "No license text required."),
    ("OpenSSL 3 (in Python)", "Apache-2.0", "https://www.openssl.org",
     "Copyright (c) 1998-2025 The OpenSSL Project Authors\n\nSee the Apache License 2.0 text under 'packaging'."),
    ("Roboto font (in customtkinter)", "Apache-2.0", "https://github.com/googlefonts/roboto",
     "Copyright 2011 Google Inc.\n\nSee the Apache License 2.0 text under 'packaging'."),
    ("PyInstaller bootloader", "GPL-2.0-or-later with the PyInstaller Bootloader Exception", "https://pyinstaller.org",
     "The exception allows distributing the built program under any license."),
    ("Microsoft Visual C++ runtime and Universal CRT", "Microsoft redistributable", "https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files",
     "Copyright (c) Microsoft Corporation. Distributed unmodified under the Visual Studio redistribution terms."),
]


def write(target: Path, modules) -> None:
    owners = md.packages_distributions()
    top = {m.split(".")[0] for m in modules} - OWN - set(sys.stdlib_module_names)
    used, unknown = set(), set()
    for name in top:
        dists = {d.lower() for d in owners.get(name, [])}
        used |= dists & set(PACKAGES)
        if not dists & set(PACKAGES):
            unknown.add(name)
    if unknown:
        raise SystemExit(f"Licentie onbekend, vul packaging/licenses.py aan: {sorted(unknown)}")

    parts = []
    for name in sorted(used):
        dist = md.distribution(name)
        files = [f for f in dist.files or []
                 if ".dist-info" in str(f) and f.name.lower().startswith(LICENSE_NAMES)]
        if not files:
            raise SystemExit(f"Geen licentietekst gevonden in {name}")
        text = "\n\n".join(Path(dist.locate_file(f)).read_text(encoding="utf-8").strip() for f in files)
        parts.append((f"{name} {dist.version}", *PACKAGES[name], text))

    python = Path(sys.base_prefix)
    parts.append((f"Python {sys.version.split()[0]}", "PSF-2.0", "https://www.python.org",
                  (python / "LICENSE.txt").read_text(encoding="utf-8").strip()))
    tk = next(python.glob("tcl/tk8*/license.terms"))
    parts.append(("Tcl/Tk 8.6", "TCL", "https://www.tcl-lang.org", tk.read_text(encoding="latin-1").strip()))
    parts += EXTRA

    line = "=" * 80
    out = [INTRO, "CONTENTS\n" + "\n".join(f"- {t}: {lic}" for t, lic, _, _ in parts)]
    out += [f"{line}\n{t}\nLicense: {lic}\n{url}\n{line}\n\n{text}" for t, lic, url, text in parts]
    target.write_text("\n\n".join(out) + "\n", encoding="utf-8-sig")   # BOM: so Notepad reads it right
