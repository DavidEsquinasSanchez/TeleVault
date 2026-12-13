# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir: dist/TeleVault/TeleVault.exe sin Python ni Git.

Datos escribibles en dist/TeleVault/data (ver backend/paths.py).
Construir con build_windows.bat o tools/build_windows.py en Windows.
"""
from pathlib import Path

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "index.html"), "."),
    (str(ROOT / "css"), "css"),
    (str(ROOT / "js"), "js"),
    (str(ROOT / "VERSION"), "."),
    (str(ROOT / "backend" / "release_public_key.pem"), "backend"),
]
if (ROOT / "images").is_dir():
    datas.append((str(ROOT / "images"), "images"))

hiddenimports = [
    "uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto",
    "uvicorn.protocols", "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
    "telethon", "cryptography", "multipart", "imageio_ffmpeg",
]

a = Analysis(
    [str(ROOT / "tools" / "televault_entry.py")],
    pathex=[str(ROOT), str(ROOT / "backend")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TeleVault",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TeleVault",
)
