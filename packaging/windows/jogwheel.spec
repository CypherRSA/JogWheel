# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent.parent
BIN_DIR = Path(SPECPATH).resolve() / "bin"
if not BIN_DIR.is_dir():
    BIN_DIR = ROOT / "packaging" / "windows" / "bin"

datas = [
    (str(ROOT / "jogwheel" / "ui"), "jogwheel/ui"),
    (str(ROOT / "jogwheel" / "data"), "jogwheel/data"),
]

license_file = ROOT / "LICENSE"
if license_file.is_file():
    datas.append((str(license_file), "."))
else:
    print("WARNING: JogWheel LICENSE file not found.")

binaries = []
ffmpeg_candidates = [
    BIN_DIR / "ffmpeg.exe",
    ROOT / "packaging" / "windows" / "bin" / "ffmpeg.exe",
]
ffmpeg_exe = next((p for p in ffmpeg_candidates if p.is_file()), None)
if ffmpeg_exe is None:
    raise FileNotFoundError(f"ffmpeg.exe not found in any of: {ffmpeg_candidates}")
binaries.append((str(ffmpeg_exe), "bin"))

for extra in ("LICENSE-FFMPEG.txt", "ffmpeg-version.txt"):
    extra_path = ffmpeg_exe.parent / extra
    if extra_path.is_file():
        datas.append((str(extra_path), "bin"))
    else:
        print(f"WARNING: {extra} not found next to ffmpeg.exe")

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def _jogwheel_submodules(root):
    pkg_dir = root / "jogwheel"
    mods = []
    for py in sorted(pkg_dir.rglob("*.py")):
        rel = py.relative_to(root).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts.pop()
        if parts:
            mods.append(".".join(parts))
    return sorted(set(mods))

hiddenimports = _jogwheel_submodules(ROOT)
if not hiddenimports:
    raise RuntimeError(f"No jogwheel submodules found under {ROOT / 'jogwheel'}.")
print(f"Bundling {len(hiddenimports)} jogwheel submodules.")

for pkg in ("yt_dlp", "mutagen", "soundfile", "certifi"):
    d, b, h = collect_all(pkg)
    if not h and not d and not b:
        raise RuntimeError(f"Essential dependency '{pkg}' produced no files during collect_all.")
    datas += d
    binaries += b
    hiddenimports += h

icon_path = Path(SPECPATH).resolve() / "jogwheel.ico"
if not icon_path.is_file():
    print(f"WARNING: Application icon not found at {icon_path}")

a = Analysis(
    [str(ROOT / "jogwheel" / "windows_entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JogWheel",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(icon_path) if icon_path.is_file() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="JogWheel",
)
