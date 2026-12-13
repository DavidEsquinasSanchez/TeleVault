#!/usr/bin/env python3
"""Punto de entrada del paquete autónomo Windows (PyInstaller).

Añade backend/ al path, abre el navegador cuando el servidor responde
y arranca uvicorn igual que `python backend/main.py`.
"""
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _root():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _open_browser_when_ready(url="http://127.0.0.1:3000", timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as resp:
                if resp.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.5)


def main():
    root = _root()
    backend = root / "backend"
    if backend.is_dir():
        sys.path.insert(0, str(backend))
    sys.path.insert(0, str(root))
    os.chdir(root)
    import main as televault_main
    import uvicorn

    threading.Thread(target=_open_browser_when_ready, daemon=True).start()
    server = uvicorn.Server(uvicorn.Config(
        televault_main.app, host=televault_main.HOST,
        port=televault_main.PORT, log_config=None, log_level="info"))
    televault_main._uvicorn_server = server
    server.run()


if __name__ == "__main__":
    main()
