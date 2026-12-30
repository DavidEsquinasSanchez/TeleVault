"""
TeleVault - Telegram Uploader (backend + servidor del frontend).

Un solo proceso y un solo puerto: FastAPI sirve la interfaz (index.html, css, js,
images) y la API (/api/...). Arranque: iniciar.bat (o `python backend/main.py`).
"""
import asyncio
import json
import logging
import logging.handlers
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from telethon import TelegramClient, errors, events, functions, types, utils
from telethon.tl.functions.messages import CheckChatInviteRequest

from parallel_upload import UploadMutatedError, UploadState, upload_file_parallel

try:
    import archive_split
    import sevenzip
    from multipart import (
        MultipartError, PartMeta, build_caption, compute_archive_manifest,
        compute_split_manifest, join_parts, parse_caption_meta, validate_part_set,
        verify_part_file,
    )
    from secrets_store import (
        SecretsError, collect_secrets, config_has_plaintext_secrets,
        protect_config, redact, restore_cache_bytes, restrict_permissions,
        unprotect_config, validate_cache_data, write_private_json,
        write_private_text,
    )
except ImportError:
    from backend import archive_split, sevenzip
    from backend.multipart import (
        MultipartError, PartMeta, build_caption, compute_archive_manifest,
        compute_split_manifest, join_parts, parse_caption_meta, validate_part_set,
        verify_part_file,
    )
    from backend.secrets_store import (
        SecretsError, collect_secrets, config_has_plaintext_secrets,
        protect_config, redact, restore_cache_bytes, restrict_permissions,
        unprotect_config, validate_cache_data, write_private_json,
        write_private_text,
    )

try:
    from updater import (
        UpdateBlockedError, UpdateError, check_github_update, install_latest_update,
    )
except ImportError:
    from backend.updater import (
        UpdateBlockedError, UpdateError, check_github_update, install_latest_update,
    )

try:
    from security_utils import (
        ALLOWED_DOWNLOAD_EXTENSIONS, decide_pairing, generate_pairing_code,
        is_owner_command_allowed, safe_destination, sanitize_download_name,
        sanitize_filename,
    )
except ImportError:
    from backend.security_utils import (
        ALLOWED_DOWNLOAD_EXTENSIONS, decide_pairing, generate_pairing_code,
        is_owner_command_allowed, safe_destination, sanitize_download_name,
        sanitize_filename,
    )

try:
    from audit import audit_local_folder, AuditCancelledError, episode_sort_key
    from persistence import (
        load_json, save_json, update_json, validate_cache_schema,
        validate_channels_schema, validate_config_schema, validate_sidebar_schema,
    )
except ImportError:
    from backend.audit import audit_local_folder, AuditCancelledError, episode_sort_key
    from backend.persistence import (
        load_json, save_json, update_json, validate_cache_schema,
        validate_channels_schema, validate_config_schema, validate_sidebar_schema,
    )

def _load_env():
    base = Path(__file__).resolve().parent
    for candidate in (base.parent / ".env", base / ".env"):
        if candidate.is_file():
            try:
                for line in candidate.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k, v = k.strip(), v.strip().strip('"\'')
                    if k and k not in os.environ:
                        os.environ[k] = v
            except Exception:
                pass
            break

_load_env()

# ---------------------------------------------------------------------------
# CONFIGURACIÓN
# Se cargan automáticamente desde el archivo .env o variables de entorno
# (TG_API_ID, TG_API_HASH, TG_BOT_TOKEN)
# ---------------------------------------------------------------------------
API_ID = int(os.getenv("TG_API_ID", "0"))
API_HASH = os.getenv("TG_API_HASH", "")
BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")
SESSION_NAME = "nigroserver_session"

# Sin canales por defecto del autor: una instalación nueva empieza vacía
# (solo se migran canales ya presentes en la caché local, si los hay).
DEFAULT_CHANNELS = []
# Lotes grandes reales (una serie completa puede superar los 200
# capítulos): 1000 elementos por lote en copias, descargas, auditoría
# y selector de subidas, manteniendo un tope anti-abuso claro.
MAX_SELECTED_FILES = 1000
MAX_QUEUE_ITEMS = 1000
MAX_CONCURRENT_UPLOADS = 3
MIN_FREE_BYTES = 64 * 1024 * 1024

# Servidor: solo accesible desde este equipo
HOST = "127.0.0.1"
PORT = 3000

# Subida de archivos
UPLOAD_CONNECTIONS = 4      # conexiones simultáneas a Telegram por archivo grande
UPLOAD_PIPELINE = 3         # partes en vuelo por conexión
UPLOAD_ATTEMPTS = 4         # intentos de subida (reanudando las partes ya enviadas)
SEND_ATTEMPTS = 5           # intentos del envío final

# Escaneo de canales
SCAN_BATCH = 100            # IDs por petición
SCAN_MIN_INTERVAL = 0.15    # pausa mínima entre peticiones de escaneo (compartida por todos los canales)
EMPTY_BATCHES_TO_STOP = 3
FALLBACK_MAX_ID = 3000      # solo para sembrar temas cuando no hay caché
SCAN_VERSION = 5            # súbelo para forzar un reescaneo completo de mensajes
TELEGRAM_REQUEST_TIMEOUT = 30   # s por petición MTProto de escaneo/temas
TELEGRAM_REQUEST_ATTEMPTS = 2   # intentos por petición antes de rendirse
SCAN_TIMEOUT_CIRCUIT = 3        # timeouts seguidos que abortan el escaneo

# Rutas: desarrollo (backend/ + frontend en el padre) o paquete autónomo
# PyInstaller (frontend junto al .exe, datos en <exe>/data). Ver paths.py.
try:
    from paths import resolve_dirs
except ImportError:
    from backend.paths import resolve_dirs
BASE_DIR, DATA_DIR, FRONTEND_DIR = resolve_dirs(Path(__file__).resolve().parent)
LOG_DIR = DATA_DIR / "logs"
CACHE_FILE = DATA_DIR / "topics_cache.json"
CHANNELS_FILE = DATA_DIR / "channels.json"
SIDEBAR_ORDER_FILE = DATA_DIR / "sidebar_order.json"
CONFIG_FILE = DATA_DIR / "config.json"
SESSION_PATH = str(DATA_DIR / SESSION_NAME)
TEMP_DIR = DATA_DIR / "temp_uploads"
SPLIT_THRESHOLD_BYTES = 1950 * 1024 * 1024  # 1950 MB (margen de seguridad para Telegram Free / Bot)
ARCHIVE_VOLUME_BYTES = archive_split.VOLUME_BYTES  # 1900 MiB por volumen .7z (sin comprimir)

LOG_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)


def purge_temp_dir(max_age_seconds: Optional[float] = None):
    """Elimina fragmentos temporales huérfanos que hayan podido quedar en disco."""
    if not TEMP_DIR.is_dir():
        return
    now = time.time()
    for f in TEMP_DIR.iterdir():
        if f.is_file():
            if max_age_seconds is not None:
                try:
                    if now - f.stat().st_mtime < max_age_seconds:
                        continue
                except Exception:
                    pass
            try:
                f.unlink()
            except Exception:
                pass


def _safe_unlink(path: Path, retries: int = 3, delay: float = 0.1) -> bool:
    """Elimina un archivo temporal con reintentos breves por si Windows aún libera el handle."""
    if not isinstance(path, Path):
        return False
    for attempt in range(retries):
        try:
            if not path.is_file():
                return True
            path.unlink()
            return True
        except PermissionError:
            if attempt < retries - 1:
                time.sleep(delay)
        except FileNotFoundError:
            return True
        except Exception:
            return False
    return False


# ---------------------------------------------------------------------------
# LOGGING (consola + archivo con rotación, con los secretos ocultos)
# ---------------------------------------------------------------------------
_known_secrets = set()


def _remember_secrets(*values):
    for v in collect_secrets(*values):
        _known_secrets.add(v)


def _secrets():
    return collect_secrets(BOT_TOKEN, API_HASH, globals().get("API_TOKEN", ""),
                           *_known_secrets)


class RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record), _secrets())


def setup_logging():
    fmt = RedactingFormatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in list(root.handlers):
        root.removeHandler(h)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_DIR / "nigroserver.log", maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(console)
    root.addHandler(file_handler)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


setup_logging()
log = logging.getLogger("nigro")


def public_error(exc: BaseException) -> str:
    return redact(str(exc) or exc.__class__.__name__, _secrets())


# ---------------------------------------------------------------------------
# ESTADO GLOBAL
# ---------------------------------------------------------------------------
client: Optional[TelegramClient] = None
bot_username = ""
started_at = time.time()

def _load_or_create_api_token() -> str:
    """Carga el token de API persistente desde disco o genera uno nuevo de 32 bytes."""
    token_file = DATA_DIR / ".api_token"
    if token_file.is_file():
        try:
            val = token_file.read_text(encoding="utf-8").strip()
            if len(val) >= 32:
                restrict_permissions(token_file)
                return val
        except Exception:
            pass
    val = secrets.token_urlsafe(32)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        write_private_text(token_file, val)
    except Exception:
        pass
    return val

API_TOKEN = _load_or_create_api_token()

# Limpiar centinela de reinicio si quedó tras una actualización previa
_restart_flag = FRONTEND_DIR / ".restart_televault"
if _restart_flag.is_file():
    try:
        _restart_flag.unlink()
    except Exception:
        pass

_uvicorn_server = None   # servidor uvicorn en ejecución (para reinicio ordenado)
_update_install_lock = asyncio.Lock()

selected_files = {}      # fileId -> {"path", "name", "size"}  (elegidos con el selector nativo)
reserved_file_ids = set()  # fileIds con subida en curso (reserva atómica, Fase 5)
upload_semaphore = asyncio.Semaphore(MAX_CONCURRENT_UPLOADS)
background_tasks = set()   # registro central de tareas (cierre ordenado)


def spawn_task(coro, name=None):
    task = asyncio.create_task(coro, name=name)
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)
    return task


def ensure_free_space(directory, needed_bytes):
    try:
        free = shutil.disk_usage(str(directory)).free
    except Exception:
        return
    if needed_bytes and free < needed_bytes + MIN_FREE_BYTES:
        raise RuntimeError(
            f"Espacio insuficiente en {directory}: libres {free // (1024*1024)} MB, "
            f"necesarios {(needed_bytes + MIN_FREE_BYTES) // (1024*1024)} MB")


async def await_thread_cancellable(func, *args, **kwargs):
    inner = asyncio.ensure_future(asyncio.to_thread(func, *args, **kwargs))
    try:
        return await asyncio.shield(inner)
    except asyncio.CancelledError:
        try:
            await inner
        except Exception:
            pass
        raise

split_manifests = {}     # group_key -> list[PartMeta] del archivo fragmentado
split_archives = {}      # group_key -> {"layout": Layout, "inner": str} del contenedor 7z
progress = {}            # clave de subida -> {"percent", "status", "ts"}
active_uploads = {}      # clave de subida -> asyncio.Task
cancelled_uploads = set() # claves de subida canceladas por el usuario
trackers = {}            # clave de subida -> SpeedTracker (para el tiempo restante)
refresh_task: Optional[asyncio.Task] = None
refresh_guard = asyncio.Lock()
active_channel_scans: set = set()
dialog_lock = asyncio.Lock()

active_download_task: Optional[asyncio.Task] = None
download_state = {
    "active": False,
    "status": "Inactivo",
    "percent": 0,
    "eta": None,
    "speed": None,
    "current_file": "",
    "file_index": 0,
    "total_files": 0,
    "dest_dir": "",
    "queue": [],
    "error": None,
    "logs": []
}
download_tracker: Optional["SpeedTracker"] = None


def add_download_log(msg: str, log_type: str = "info"):
    log.info("[DOWNLOAD] %s", msg)
    download_state["logs"].append({"msg": msg, "type": log_type, "ts": time.time()})
    if len(download_state["logs"]) > 150:
        download_state["logs"].pop(0)


active_copy_task: Optional[asyncio.Task] = None
copy_state = {
    "active": False,
    "status": "Inactivo",
    "percent": 0,
    "current_file": "",
    "file_index": 0,
    "total_files": 0,
    "queue": [],
    "error": None,
    "logs": []
}


def add_copy_log(msg: str, log_type: str = "info"):
    log.info("[COPY] %s", msg)
    copy_state["logs"].append({"msg": msg, "type": log_type, "ts": time.time()})
    if len(copy_state["logs"]) > 150:
        copy_state["logs"].pop(0)


class RateLimiter:
    """Separa las peticiones de escaneo un intervalo mínimo, aunque vengan de varios canales a la vez."""

    def __init__(self, interval: float):
        self.interval = interval
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self):
        async with self._lock:
            delay = self._next - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next = time.monotonic() + self.interval


scan_limiter = RateLimiter(SCAN_MIN_INTERVAL)


class SpeedTracker:
    """Velocidad media de los últimos segundos (ventana deslizante) para estimar el tiempo restante."""

    def __init__(self, window: float = 20.0, min_span: float = 2.0):
        self.window = window
        self.min_span = min_span
        self.total = 0
        self.samples = deque()

    def add(self, current: int, total: int, now: Optional[float] = None):
        now = time.monotonic() if now is None else now
        self.total = total
        self.samples.append((now, current))
        while len(self.samples) > 2 and now - self.samples[0][0] > self.window:
            self.samples.popleft()

    def eta(self, now: Optional[float] = None) -> Optional[int]:
        """Segundos que faltan, o None si todavía no hay datos suficientes (o la subida está parada)."""
        if not self.samples:
            return None
        now = time.monotonic() if now is None else now
        last_b = self.samples[-1][1]
        pts = [(t, b) for t, b in self.samples if now - t <= self.window] or [self.samples[-1]]
        first_t, first_b = pts[0]
        span = now - first_t
        if span < self.min_span or last_b <= first_b:
            return None
        speed = (last_b - first_b) / span
        return int(round(max(0, self.total - last_b) / speed))

    def speed(self, now: Optional[float] = None) -> Optional[float]:
        """Velocidad en bytes/segundo (ventana deslizante), o None."""
        if not self.samples:
            return None
        now = time.monotonic() if now is None else now
        pts = [(t, b) for t, b in self.samples if now - t <= self.window] or [self.samples[-1]]
        first_t, first_b = pts[0]
        span = now - first_t
        last_b = self.samples[-1][1]
        if span < self.min_span or last_b <= first_b:
            return None
        return (last_b - first_b) / span



# Estado de auditoría (antes definido entre las rutas de auditoría;
# vive en core porque lifespan y _active_jobs lo consultan).
audit_state = {
    "active": False,
    "cancelled": False,
    "phase": "idle",
    "current_folder": "",
    "current_file": "",
    "folders_scanned": 0,
    "files_found": 0,
    "processed": 0,
    "total": 0,
    "percent": 0,
    "started_at": 0.0,
    "elapsed": 0.0,
    "report": None,
    "error": None
}
active_audit_task: Optional[asyncio.Task] = None


SESSION_COOKIE = "televault_session"


def get_multipart_base(name: str) -> Optional[str]:
    """
    Si el nombre corresponde a un corte binario (ej. 'Serie 1x01.mp4.001' o 'Peli.mp4.002'),
    devuelve el nombre unificado base sin el sufijo de parte (ej. 'Serie 1x01.mp4').
    """
    sevenzip_base = archive_split.volume_base(name)
    if sevenzip_base:
        return sevenzip_base
    m = re.match(r"^(.*?\.(?:mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts))\.\d{3,4}$", name, re.IGNORECASE)
    if m:
        return m.group(1)
    m2 = re.match(r"^(.*?)\.\d{3,4}$", name)
    if m2:
        return m2.group(1)
    return None

# ---------------------------------------------------------------------------
# GESTIÓN DINÁMICA DE VERSIÓN Y RAMA (Git / VERSION)
# ---------------------------------------------------------------------------
_last_version_check = 0.0
_cached_version_info = {}

def parse_version_tuple(v_str: str) -> tuple:
    """Convierte una cadena de versión 'v3.3.0' en una tupla (3, 3, 0) para comparación segura."""
    if not v_str:
        return (0, 0, 0)
    clean = re.sub(r'^[^\d]*', '', str(v_str).strip())
    parts = re.split(r'[-+.]', clean)
    nums = []
    for p in parts:
        if p.isdigit():
            nums.append(int(p))
        else:
            break
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:3])

def get_app_version_info() -> dict:
    """Detecta dinámicamente la versión, rama y commit actuales (VERSION o Git)."""
    global _last_version_check, _cached_version_info
    now = time.time()
    if _cached_version_info and (now - _last_version_check < 3.0):
        return _cached_version_info

    file_version = ""
    branch = ""
    commit = ""
    git_tag_version = ""

    # 1. Archivo VERSION manual en la raíz (fuente oficial y autoritativa de la release)
    version_file = FRONTEND_DIR / "VERSION"
    if version_file.is_file():
        try:
            content = version_file.read_text(encoding="utf-8").strip()
            if content:
                file_version = content if content.startswith("v") else f"v{content}"
        except Exception:
            pass

    # 2. Consultar Git si está disponible
    try:
        r_b = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(FRONTEND_DIR), capture_output=True, text=True, timeout=1.5
        )
        if r_b.returncode == 0:
            b = r_b.stdout.strip()
            if b and b != "HEAD":
                branch = b

        r_c = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(FRONTEND_DIR), capture_output=True, text=True, timeout=1.5
        )
        if r_c.returncode == 0:
            commit = r_c.stdout.strip()

        r_t = subprocess.run(
            ["git", "describe", "--tags", "--abbrev=0"],
            cwd=str(FRONTEND_DIR), capture_output=True, text=True, timeout=1.5
        )
        if r_t.returncode == 0 and r_t.stdout.strip():
            gt = r_t.stdout.strip()
            git_tag_version = gt if gt.startswith("v") else f"v{gt}"
    except Exception as e:
        log.debug("No se pudo leer versión de git: %s", e)

    # 3. Determinar la versión sin degradación:
    # Si VERSION tiene v3.6.3 y Git tiene una etiqueta anterior, NUNCA degradar.
    # Se elige la versión más alta detectada entre archivo VERSION y etiquetas Git.
    version = file_version or git_tag_version or "v3.6.3"
    if file_version and git_tag_version:
        t_file = parse_version_tuple(file_version)
        t_git = parse_version_tuple(git_tag_version)
        version = git_tag_version if t_git > t_file else file_version
    elif file_version:
        version = file_version
    elif git_tag_version:
        version = git_tag_version

    # 4. Si la rama activa contiene un patrón de versión explícito (ej: feature/v3.4.0), respetarla
    if branch:
        m = re.search(r'(v?\d+\.\d+(?:\.\d+)?)', branch)
        if m:
            v_branch = m.group(1)
            v_branch_str = v_branch if v_branch.startswith("v") else f"v{v_branch}"
            if parse_version_tuple(v_branch_str) > parse_version_tuple(version):
                version = v_branch_str

    _cached_version_info = {
        "version": version,
        "branch": branch or "main",
        "commit": commit,
    }
    _last_version_check = now
    return _cached_version_info



__all__ = [name for name in list(globals()) if not name.startswith("__")]
