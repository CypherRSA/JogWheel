# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent.parent
datas = [
    (str(ROOT / "jogwheel" / "ui"), "jogwheel/ui"),
    (str(ROOT / "jogwheel" / "data"), "jogwheel/data"),
]
binaries = []
ffmpeg_candidates = [
    Path(SPECPATH).resolve() / "bin" / "ffmpeg.exe",
    ROOT / "packaging" / "windows" / "bin" / "ffmpeg.exe",
]
ffmpeg_exe = next((p for p in ffmpeg_candidates if p.is_file()), None)
if ffmpeg_exe is None:
    raise FileNotFoundError(f"ffmpeg.exe not found in any of: {ffmpeg_candidates}")
binaries.append((str(ffmpeg_exe), "bin"))

hiddenimports = [
    "jogwheel",
    "jogwheel.server",
    "jogwheel.updater",
    "jogwheel.windows_entry",
    "jogwheel.core.analysis",
    "jogwheel.core.drops",
    "jogwheel.core.feedback",
    "jogwheel.core.library",
    "jogwheel.core.ordering",
    "jogwheel.exporters",
]

for pkg in ("yt_dlp", "mutagen", "soundfile", "certifi"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

icon_path = Path(SPECPATH).resolve().parent / "jogwheel.ico"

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
