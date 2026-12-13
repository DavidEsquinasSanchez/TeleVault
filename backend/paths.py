"""Resolución de rutas en modo desarrollo y paquete autónomo (frozen).

En desarrollo: backend/ es BASE_DIR y su padre el frontend, como siempre.
En el paquete PyInstaller (onedir): el frontend va junto al .exe y los
datos escribibles en ``<exe>/data`` para no depender de permisos ni de
la carpeta temporal de extracción.
"""
import os
import sys
from pathlib import Path


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def exe_dir():
    return Path(sys.executable).resolve().parent


def resolve_dirs(base_dir=None, environ=None, frozen=None, executable=None):
    """Devuelve (base_dir, data_dir, frontend_dir) según el entorno."""
    environ = os.environ if environ is None else environ
    frozen = is_frozen() if frozen is None else frozen
    base = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parent
    if frozen:
        root = Path(executable).resolve().parent if executable else exe_dir()
        default_data = root / "data"
        # PyInstaller onedir coloca los datas en <exe>/_internal/
        internal = root / "_internal"
        default_frontend = internal if (internal / "index.html").is_file() else root
    else:
        default_data = base
        default_frontend = base.parent
    data = Path(environ.get("TELEVAULT_DATA_DIR")
                or environ.get("NIGRO_DATA_DIR") or default_data)
    frontend = Path(environ.get("TELEVAULT_FRONTEND_DIR")
                    or environ.get("NIGRO_FRONTEND_DIR") or default_frontend)
    return base, data, frontend
