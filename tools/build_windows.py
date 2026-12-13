#!/usr/bin/env python3
"""Construye el paquete Windows autónomo dist/TeleVault/TeleVault.exe.

Uso en Windows (con Python 3.10-3.13 instalado solo para compilar):
    py -3 tools\\build_windows.py
Crea .venv-build, instala el lock con hashes + PyInstaller acotado y
ejecuta PyInstaller con TeleVault.spec (onedir).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYINSTALLER = "pyinstaller>=6.10,<7"


def run(cmd):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    if sys.platform != "win32":
        print("Aviso: PyInstaller no compila cruzado; el .exe debe "
              "generarse en Windows. Se valida solo la especificación.")
        compile((ROOT / "TeleVault.spec").read_text(encoding="utf-8"),
                "TeleVault.spec", "exec")
        print("TeleVault.spec: sintaxis OK")
        return 0
    venv = ROOT / ".venv-build"
    python = venv / "Scripts" / "python.exe"
    if not python.is_file():
        run([sys.executable, "-m", "venv", str(venv)])
    run([str(python), "-m", "pip", "install", "--upgrade", "pip"])
    run([str(python), "-m", "pip", "install",
         "--require-hashes", "-r", "requirements.lock"])
    run([str(python), "-m", "pip", "install", PYINSTALLER])
    run([str(python), "-m", "PyInstaller", "--noconfirm", "--clean",
         "TeleVault.spec"])
    exe = ROOT / "dist" / "TeleVault" / "TeleVault.exe"
    if not exe.is_file():
        raise SystemExit(f"No se generó {exe}")
    (ROOT / "dist" / "TeleVault" / "data").mkdir(exist_ok=True)
    print(f"OK: {exe}")
    print("Comprime dist/TeleVault como TeleVault-Windows.zip para publicar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
