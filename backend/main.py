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
    from backend.multipart import (
        MultipartError, PartMeta, build_caption, compute_split_manifest,
        join_parts, parse_caption_meta, validate_part_set, verify_part_file,
    )
    from backend.secrets_store import (
        SecretsError, collect_secrets, config_has_plaintext_secrets,
        protect_config, redact, restore_cache_bytes, restrict_permissions,
        unprotect_config, validate_cache_data, write_private_json,
        write_private_text,
    )
except ImportError:
    from multipart import (
        MultipartError, PartMeta, build_caption, compute_split_manifest,
        join_parts, parse_caption_meta, validate_part_set, verify_part_file,
    )
    from secrets_store import (
        SecretsError, collect_secrets, config_has_plaintext_secrets,
        protect_config, redact, restore_cache_bytes, restrict_permissions,
        unprotect_config, validate_cache_data, write_private_json,
        write_private_text,
    )

try:
    from backend.updater import (
        UpdateBlockedError, UpdateError, check_github_update, install_latest_update,
    )
except ImportError:
    from updater import (
        UpdateBlockedError, UpdateError, check_github_update, install_latest_update,
    )

try:
    from backend.security_utils import (
        ALLOWED_DOWNLOAD_EXTENSIONS, decide_pairing, generate_pairing_code,
        is_owner_command_allowed, safe_destination, sanitize_download_name,
        sanitize_filename,
    )
except ImportError:
    from security_utils import (
        ALLOWED_DOWNLOAD_EXTENSIONS, decide_pairing, generate_pairing_code,
        is_owner_command_allowed, safe_destination, sanitize_download_name,
        sanitize_filename,
    )

try:
    from backend.audit import audit_local_folder, AuditCancelledError, episode_sort_key
    from backend.persistence import (
        load_json, save_json, update_json, validate_cache_schema,
        validate_channels_schema, validate_config_schema, validate_sidebar_schema,
    )
except ImportError:
    from audit import audit_local_folder, AuditCancelledError, episode_sort_key
    from persistence import (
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
    from backend.paths import resolve_dirs
except ImportError:
    from paths import resolve_dirs
BASE_DIR, DATA_DIR, FRONTEND_DIR = resolve_dirs(Path(__file__).resolve().parent)
LOG_DIR = DATA_DIR / "logs"
CACHE_FILE = DATA_DIR / "topics_cache.json"
CHANNELS_FILE = DATA_DIR / "channels.json"
SIDEBAR_ORDER_FILE = DATA_DIR / "sidebar_order.json"
CONFIG_FILE = DATA_DIR / "config.json"
SESSION_PATH = str(DATA_DIR / SESSION_NAME)
TEMP_DIR = DATA_DIR / "temp_uploads"
SPLIT_THRESHOLD_BYTES = 1950 * 1024 * 1024  # 1950 MB (margen de seguridad para Telegram Free / Bot)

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


def remember_download_dir(dest_dir: Path) -> None:
    """Registra carpetas de destino usadas en descargas para poder limpiar temporales huérfanos tras un cierre brusco."""
    try:
        resolved = str(dest_dir.resolve())
        cfg = load_app_config()
        recent = list(cfg.get("recent_download_dirs") or [])
        if resolved in recent:
            recent.remove(resolved)
        recent.insert(0, resolved)
        cfg["recent_download_dirs"] = recent[:15]
        save_app_config(cfg)
    except Exception:
        pass


def purge_download_temps(extra_dirs=None) -> None:
    """Elimina temporales huérfanos de descarga (.tmp_part_*.part / .tmp_merged_*.tmp) en carpetas de destino conocidas."""
    dirs_to_check = set()
    try:
        default_dl = Path.home() / "Downloads"
        if default_dl.is_dir():
            dirs_to_check.add(default_dl.resolve())
    except Exception:
        pass
    try:
        cfg = load_app_config()
        for d in (cfg.get("recent_download_dirs") or []):
            p = Path(d)
            if p.is_dir():
                dirs_to_check.add(p.resolve())
    except Exception:
        pass
    if extra_dirs:
        for d in extra_dirs:
            try:
                p = Path(d)
                if p.is_dir():
                    dirs_to_check.add(p.resolve())
            except Exception:
                pass

    removed_count = 0
    removed_bytes = 0
    for directory in dirs_to_check:
        try:
            for f in directory.iterdir():
                if not f.is_file():
                    continue
                name = f.name
                is_dl_part = name.startswith(".tmp_part_") and name.endswith(".part")
                is_dl_merged = name.startswith(".tmp_merged_") and name.endswith(".tmp")
                if not (is_dl_part or is_dl_merged):
                    continue
                try:
                    sz = f.stat().st_size
                except Exception:
                    sz = 0
                if _safe_unlink(f):
                    removed_count += 1
                    removed_bytes += sz
        except Exception:
            pass

    if removed_count > 0:
        log.info("Limpieza de temporales huérfanos de descarga: %d archivo(s) eliminado(s) (%.2f MB liberados)",
                 removed_count, removed_bytes / (1024 * 1024))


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


# ---------------------------------------------------------------------------
# CICLO DE VIDA
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    global client, bot_username, refresh_task
    purge_temp_dir()
    purge_download_temps()
    import telethon
    log.info("Telethon %s (%s)", telethon.__version__, Path(telethon.__file__).parent)
    try:
        import cryptg  # noqa: F401
        log.info("cryptg disponible: cifrado acelerado")
    except Exception:
        log.warning("cryptg NO está instalado: el cifrado de Telethon será más lento")

    if not (FRONTEND_DIR / "index.html").is_file():
        log.warning("No se encuentra %s: la interfaz no se podrá servir", FRONTEND_DIR / "index.html")

    cfg = load_app_config()
    cur_token = cfg.get("bot_token", "")
    cur_api_id = int(cfg.get("api_id") or API_ID or 0)
    cur_api_hash = cfg.get("api_hash") or API_HASH or ""

    if cur_token and cur_api_id and cur_api_hash and "PON_AQUI" not in cur_token:
        try:
            client = TelegramClient(SESSION_PATH, cur_api_id, cur_api_hash,
                                    connection_retries=10, retry_delay=2,
                                    request_retries=5, flood_sleep_threshold=120)
            await client.start(bot_token=cur_token)
            me = await client.get_me()
            bot_username = getattr(me, "username", "") or ""
            cfg["bot_username"] = bot_username
            save_app_config(cfg)
            log.info("Conectado a Telegram como bot @%s", bot_username)
            register_bot_events(client)
            # Restaurar caché desde Telegram Cloud si es más reciente antes del escaneo
            if cfg.get("owner_chat_id"):
                try:
                    await restore_cloud_cache_backup(manual=False)
                except Exception as e:
                    log.warning("[CLOUD CACHE] No se pudo restaurar en inicio: %s", public_error(e))
            # Escaneo inicial y backfill de tamaños en segundo plano
            refresh_task = spawn_task(refresh_all(False))
            spawn_task(backfill_missing_video_sizes())
        except Exception as e:
            log.error("No se pudo conectar a Telegram con el token actual: %s", public_error(e))
            client = None
            bot_username = ""
    else:
        log.warning("TeleVault iniciado sin bot configurado. Se solicitará en la interfaz web.")
        client = None
        bot_username = ""

    log.info("Abre la herramienta en  http://%s:%s", HOST, PORT)

    yield

    audit_state["cancelled"] = True
    current = asyncio.current_task()
    all_tasks = [t for t in list(background_tasks) if t is not current and not t.done()]
    for task in all_tasks:
        task.cancel()
    if all_tasks:
        await asyncio.gather(*all_tasks, return_exceptions=True)
    purge_temp_dir()
    purge_download_temps()
    if client and client.is_connected():
        await client.disconnect()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ---------------------------------------------------------------------------
# SEGURIDAD
# - Solo se acepta Host 127.0.0.1/localhost (frena el DNS rebinding)
# - Las peticiones /api exigen la cookie de sesión HttpOnly (emitida al servir
#   la página) o la cabecera X-API-Token para clientes locales; el token ya no
#   viaja en el DOM ni en la query string. Si traen Origin, tiene que ser el
#   propio servidor (frena CSRF desde otras webs)
# - No hay CORS: el frontend se sirve desde el mismo origen
# ---------------------------------------------------------------------------
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
SESSION_COOKIE = "televault_session"


def _cookie_value(headers: dict, name: str) -> str:
    for part in headers.get("cookie", "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v
    return ""



class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        path = scope.get("path", "")
        is_api = path.startswith("/api/")

        denied = None
        if headers.get("host", "") not in ALLOWED_HOSTS:
            denied = (403, "Host no permitido")
        elif is_api and path != "/api/health":
            origin = headers.get("origin")
            if origin is not None and origin not in ALLOWED_ORIGINS:
                denied = (403, "Origen no permitido")
            else:
                token_to_check = headers.get("x-api-token", "") or _cookie_value(headers, SESSION_COOKIE)
                if not token_to_check or not secrets.compare_digest(token_to_check, API_TOKEN):
                    denied = (401, "Token inválido o ausente: recarga la página")

        if denied:
            log.warning("Petición rechazada (%s) %s %s", denied[1], scope.get("method"), path)
            await JSONResponse({"detail": denied[1]}, status_code=denied[0])(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
                h["Content-Security-Policy"] = CSP
                h["Cache-Control"] = "no-store" if (is_api or path == "/") else "no-cache"
                if path == "/" and scope.get("method") == "GET":
                    # Cookie HttpOnly: el JS nunca ve el token. Sin Secure porque
                    # el servidor local es http://127.0.0.1; SameSite=Strict +
                    # comprobación de Origin frenan CSRF.
                    h.append("set-cookie",
                             f"{SESSION_COOKIE}={API_TOKEN}; Path=/; HttpOnly; "
                             "SameSite=Strict; Max-Age=2592000")
            await send(message)

        await self.app(scope, receive, send_with_headers)


app.add_middleware(SecurityMiddleware)


# ---------------------------------------------------------------------------
# CACHÉ (temas y vídeos)
#   "title", "forum":  datos del canal (para pintar la interfaz sin consultar Telegram)
#   "scan_v", "msg_scanned": hasta qué mensaje se ha revisado
#   "topics": {id_tema: nombre}      "videos": {id_mensaje: [id_tema, nombre]}
# ---------------------------------------------------------------------------
def load_cache() -> dict:
    return load_json(CACHE_FILE, dict, validate_cache_schema)


def save_cache(cache: dict) -> None:
    save_json(CACHE_FILE, cache, validate_cache_schema)


def update_cache_entry(chat_key: str, mutate) -> None:
    update_json(CACHE_FILE, dict,
                lambda cache: mutate(cache.setdefault(str(chat_key), {})),
                validate_cache_schema)


def cache_add_topic(chat_id, topic_id, name: str) -> None:
    update_cache_entry(chat_id, lambda e: e.setdefault("topics", {}).__setitem__(str(topic_id), name))


def cache_add_video(chat_id, message_id: int, topic_id, name: str, size: int = 0,
                    meta=None) -> None:
    entry = [int(topic_id) if topic_id else 1, name, int(size or 0)]
    if meta is not None:
        entry.append(meta.to_dict() if hasattr(meta, "to_dict") else meta)
    update_cache_entry(chat_id, lambda e: e.setdefault("videos", {}).__setitem__(
        str(message_id), entry))


def _video_entry(mid, item):
    meta = None
    if len(item) > 3 and item[3]:
        try:
            meta = PartMeta.from_dict(item[3])
        except Exception:
            meta = None
    return (int(mid), item[1], item[2] if len(item) > 2 else 0, meta)


def read_cached(chat_key: str):
    entry = load_cache().get(str(chat_key), {})
    topics = {int(k): v for k, v in entry.get("topics", {}).items()}
    videos = {k: list(v) for k, v in entry.get("videos", {}).items()}
    return topics, videos


# ---------------------------------------------------------------------------
# CONFIGURACIÓN PERSISTENTE (config.json)
# ---------------------------------------------------------------------------
def load_app_config() -> dict:
    config = {}
    if CONFIG_FILE.is_file():
        try:
            stored = load_json(CONFIG_FILE, dict, validate_config_schema)
            config = unprotect_config(stored, DATA_DIR)
            if config_has_plaintext_secrets(stored):
                # Migración transparente: reescribir ya cifrado
                try:
                    save_json(CONFIG_FILE, protect_config(config, DATA_DIR), validate_config_schema)
                    log.info("Secretos de config.json migrados a formato cifrado")
                except Exception as e:
                    log.warning("No se pudo migrar config.json a cifrado: %s",
                                public_error(e))
        except SecretsError as e:
            log.error("%s", e)
            config = {}
        except Exception as e:
            log.warning("No se pudo leer %s: %s", CONFIG_FILE, public_error(e))
    # Fallback a variables de entorno / .env
    if not config.get("bot_token") and BOT_TOKEN and "PON_AQUI" not in BOT_TOKEN:
        config["bot_token"] = BOT_TOKEN
    if not config.get("api_id") and API_ID:
        config["api_id"] = API_ID
    if not config.get("api_hash") and API_HASH and "PON_AQUI" not in API_HASH:
        config["api_hash"] = API_HASH
    _remember_secrets(config.get("bot_token"), config.get("api_hash"))
    return config


def save_app_config(cfg: dict) -> None:
    _remember_secrets(cfg.get("bot_token"), cfg.get("api_hash"))
    save_json(CONFIG_FILE, protect_config(cfg, DATA_DIR), validate_config_schema)


# ---------------------------------------------------------------------------
# GESTIÓN DINÁMICA DE CANALES (channels.json)
# ---------------------------------------------------------------------------
def init_channels_file():
    """Crea channels.json si no existe, migrando los canales por defecto o existentes en caché."""
    if CHANNELS_FILE.is_file():
        return
    cache = load_cache()
    channels = []
    for cid_str, entry in cache.items():
        try:
            cid = int(cid_str)
        except (TypeError, ValueError):
            continue
        channels.append({
            "id": cid,
            "title": entry.get("title") or f"Canal {cid}",
            "forum": bool(entry.get("forum", False)),
            "visible": True,
            "added_at": int(time.time())
        })
    save_channels(channels)


def natural_sort_key(s: str):
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", str(s or ""))]


def load_sidebar_order() -> dict:
    """Devuelve la configuración de orden manual de canales y temas."""
    if not SIDEBAR_ORDER_FILE.is_file():
        return {"channels": [], "topics": {}, "video_sort": {}, "direct_videos": {}}
    try:
        data = load_json(SIDEBAR_ORDER_FILE, dict, validate_sidebar_schema)
        if True:
            return {
                "channels": [str(c) for c in data.get("channels", [])],
                "topics": {str(k): [str(t) for t in v] for k, v in data.get("topics", {}).items()},
                "video_sort": {str(k): str(v) for k, v in data.get("video_sort", {}).items()},
                "direct_videos": {str(k): [str(x) for x in v] for k, v in data.get("direct_videos", {}).items()}
            }
    except Exception as e:
        log.warning("No se pudo leer %s: %s", SIDEBAR_ORDER_FILE, public_error(e))
        return {"channels": [], "topics": {}, "video_sort": {}, "direct_videos": {}}


def save_sidebar_order(order_data: dict) -> None:
    """Guarda de forma atómica el orden manual de canales y temas en sidebar_order.json."""
    payload = {
        "version": 1,
        "channels": [str(c) for c in order_data.get("channels", [])],
        "topics": {str(k): [str(t) for t in v] for k, v in order_data.get("topics", {}).items()},
        "video_sort": {str(k): str(v) for k, v in order_data.get("video_sort", {}).items()},
        "direct_videos": {str(k): [str(x) for x in v] for k, v in order_data.get("direct_videos", {}).items()},
        "updated_at": int(time.time())
    }
    save_json(SIDEBAR_ORDER_FILE, payload, validate_sidebar_schema)


def clear_sidebar_order() -> None:
    """Elimina sidebar_order.json para restablecer el orden alfabético por defecto."""
    try:
        if SIDEBAR_ORDER_FILE.is_file():
            SIDEBAR_ORDER_FILE.unlink()
    except Exception as e:
        log.warning("No se pudo eliminar %s: %s", SIDEBAR_ORDER_FILE, public_error(e))


def load_channels() -> list:
    """Devuelve la lista de diccionarios de canales desde channels.json respetando orden manual si existe."""
    if not CHANNELS_FILE.is_file():
        init_channels_file()
    try:
        data = load_json(CHANNELS_FILE, {"version": 1, "channels": []},
                         validate_channels_schema)
        if True:
            channels = data.get("channels", []) if isinstance(data, dict) else data
            order_cfg = load_sidebar_order()
            custom_order = order_cfg.get("channels", [])
            if custom_order:
                order_map = {str(cid): idx for idx, cid in enumerate(custom_order)}
                max_idx = len(custom_order)
                return sorted(
                    channels,
                    key=lambda c: (order_map.get(str(c.get("id")), max_idx), natural_sort_key(c.get("title", "")))
                )
            return sorted(channels, key=lambda c: natural_sort_key(c.get("title", "")))
    except Exception as e:
        log.warning("No se pudo leer %s: %s", CHANNELS_FILE, public_error(e))
        return []


def save_channels(channels: list) -> None:
    """Guarda de forma atómica la lista de canales en channels.json (ordenada alfabéticamente)."""
    sorted_channels = sorted(channels, key=lambda c: natural_sort_key(c.get("title", "")))
    save_json(CHANNELS_FILE, {"version": 1, "channels": sorted_channels},
              validate_channels_schema)


# ---------------------------------------------------------------------------
# COPIA DE SEGURIDAD EN LA NUBE (Telegram Cloud Cache vía Chat Privado)
# ---------------------------------------------------------------------------
_cloud_push_lock = asyncio.Lock()
_last_cloud_push_time = 0.0
_bot_events_registered = False


async def push_cloud_cache_backup(manual: bool = False) -> dict:
    """Envía una copia silenciosa de topics_cache.json al chat privado del usuario con el bot."""
    global client, _last_cloud_push_time
    if not client or not client.is_connected():
        return {"ok": False, "error": "Bot de Telegram no conectado"}
    if not CACHE_FILE.is_file():
        return {"ok": False, "error": "No existe archivo de caché local"}

    cfg = load_app_config()
    owner_chat_id = cfg.get("owner_chat_id")
    if not owner_chat_id:
        return {"ok": False, "error": "Chat privado no vinculado. Genera un código de emparejamiento en la interfaz local y envía /pair <código> a tu bot."}

    now = time.time()
    if not manual and (now - _last_cloud_push_time < 30):
        return {"ok": True, "skipped": True, "message": "Respaldo omitido por debounce"}

    async with _cloud_push_lock:
        try:
            cache_data = load_cache()
            total_channels = len(cache_data)
            total_videos = sum(len(e.get("videos", {})) for e in cache_data.values())
            total_topics = sum(len(e.get("topics", {})) for e in cache_data.values())

            ts_str = time.strftime("%Y-%m-%d %H:%M:%S")
            host_name = os.environ.get("COMPUTERNAME", "TeleVault-Node")
            caption = (
                f"📦 #televault_cache · Respaldo en la nube\n"
                f"🕒 Fecha: {ts_str}\n"
                f"💻 Equipo: {host_name}\n"
                f"📊 Canales: {total_channels} | Temas: {total_topics} | Vídeos: {total_videos}"
            )
            await client.send_file(
                int(owner_chat_id),
                str(CACHE_FILE),
                caption=caption,
                silent=True,
                attributes=[types.DocumentAttributeFilename(file_name="topics_cache.json")]
            )
            _last_cloud_push_time = time.time()
            cfg["last_cloud_backup_time"] = _last_cloud_push_time
            save_app_config(cfg)
            log.info("[CLOUD CACHE] Copia de topics_cache.json enviada en silencio a chat %s (canales=%d, vídeos=%d)",
                     owner_chat_id, total_channels, total_videos)
            return {
                "ok": True,
                "timestamp": _last_cloud_push_time,
                "channels": total_channels,
                "videos": total_videos,
                "message": "Copia de seguridad subida a Telegram con éxito"
            }
        except Exception as e:
            log.warning("[CLOUD CACHE] Error al enviar copia a Telegram: %s", public_error(e))
            return {"ok": False, "error": public_error(e)}


async def _fetch_cloud_cache_candidate():
    """Descarga y valida la última copia cloud sin tocar la caché local."""
    cfg = load_app_config()
    owner_chat_id = cfg.get("owner_chat_id")
    if not owner_chat_id:
        return None, {"ok": False, "error": "Chat privado no vinculado"}
    target_msg = None
    async for msg in client.iter_messages(int(owner_chat_id), limit=50):
        if msg.file and (getattr(msg.file, "name", "") == "topics_cache.json" or (msg.text and "#televault_cache" in msg.text)):
            target_msg = msg
            break
    if not target_msg:
        return None, {"ok": False, "message": "No se encontró ninguna copia en la nube en el chat con el bot"}
    size = getattr(getattr(target_msg, "file", None), "size", 0) or 0
    if size > 50 * 1024 * 1024:
        return None, {"ok": False, "error": "La copia en la nube supera el límite de 50 MB"}
    import io
    buf = io.BytesIO()
    await client.download_media(target_msg, file=buf)
    raw = buf.getvalue()
    # Validación completa (tamaño, JSON, esquema) antes de tocar nada
    try:
        import json as _json
        data = _json.loads(raw.decode("utf-8"))
        validate_cache_data(data)
    except Exception as e:
        return None, {"ok": False, "error": f"Copia en la nube no válida, no se restauró nada: {e}"}
    return (target_msg, raw, data), None


def _apply_restored_cache(raw: bytes, remote_ts: float = 0) -> dict:
    result = restore_cache_bytes(raw, CACHE_FILE)
    data = result["data"]
    if remote_ts:
        try:
            os.utime(CACHE_FILE, (remote_ts, remote_ts))
        except Exception:
            pass
    existing_channels = load_channels()
    existing_ids = {c["id"] for c in existing_channels}
    added_any = False
    for k, v in data.items():
        cid = int(k)
        if cid not in existing_ids:
            existing_channels.append({
                "id": cid, "title": v.get("title", f"Canal {cid}"),
                "forum": bool(v.get("forum", False)), "visible": True,
                "added_at": int(time.time())})
            existing_ids.add(cid)
            added_any = True
    if added_any:
        save_channels(existing_channels)
    total_videos = sum(len(e.get("videos", {})) for e in data.values())
    return {"channels": len(data), "videos": total_videos, "backup": result["backup"]}


async def restore_cloud_cache_backup(manual: bool = False, confirmed: bool = False,
                                     source: str = "local") -> dict:
    """
    Restauración con validación estricta, backup previo y confirmación local.
    - source="bot" (/restore): solo descarga y valida; deja la copia pendiente
      de confirmación en la interfaz local, nunca reemplaza directamente.
    - manual sin confirmed: no reemplaza.
    - automática al arrancar: solo si no hay caché local.
    """
    global client
    if not client or not client.is_connected():
        return {"ok": False, "error": "Bot de Telegram no conectado"}
    try:
        candidate, error = await _fetch_cloud_cache_candidate()
        if error:
            return error
        target_msg, raw, data = candidate
        remote_ts = target_msg.date.timestamp()
        total_videos = sum(len(e.get("videos", {})) for e in data.values())

        if source == "bot":
            pending = DATA_DIR / "topics_cache.pending.json"
            write_private_text(pending, raw.decode("utf-8"))
            cfg = load_app_config()
            cfg["pending_restore"] = {
                "ts": time.time(), "channels": len(data), "videos": total_videos,
                "date": target_msg.date.strftime("%Y-%m-%d %H:%M:%S")}
            save_app_config(cfg)
            log.info("[CLOUD CACHE] Copia validada y pendiente de confirmación local")
            return {"ok": True, "restored": False, "pending": True,
                    "channels": len(data), "videos": total_videos,
                    "message": "Copia validada. Confirma la restauración en la interfaz local de TeleVault."}

        if manual and not confirmed:
            return {"ok": False, "pending": True,
                    "error": "La restauración requiere confirmación en la interfaz local"}

        if not manual:
            local_ts = CACHE_FILE.stat().st_mtime if CACHE_FILE.is_file() else 0.0
            if CACHE_FILE.is_file() and load_cache():
                log.info("[CLOUD CACHE] Hay caché local: no se restaura automáticamente")
                return {"ok": True, "restored": False,
                        "message": "Caché local presente; restauración automática omitida"}
            if remote_ts <= (local_ts + 5) and CACHE_FILE.is_file():
                return {"ok": True, "restored": False,
                        "message": "La caché local ya está actualizada"}

        applied = _apply_restored_cache(raw, remote_ts)
        cfg = load_app_config()
        cfg.pop("pending_restore", None)
        save_app_config(cfg)
        try:
            (DATA_DIR / "topics_cache.pending.json").unlink(missing_ok=True)
        except Exception:
            pass
        log.info("[CLOUD CACHE] Caché restaurada (canales=%d, vídeos=%d, backup=%s)",
                 applied["channels"], applied["videos"], applied["backup"])
        return {"ok": True, "restored": True, "channels": applied["channels"],
                "videos": applied["videos"], "backup": applied["backup"],
                "date": target_msg.date.strftime("%Y-%m-%d %H:%M:%S"),
                "message": f"Caché restaurada correctamente ({applied['channels']} canales, {applied['videos']} vídeos)"}
    except Exception as e:
        log.warning("[CLOUD CACHE] Error al restaurar copia desde Telegram: %s", public_error(e))
        return {"ok": False, "error": public_error(e)}


def register_bot_events(cl: TelegramClient):
    global _bot_events_registered
    if not cl:
        return
    if _bot_events_registered:
        return

    @cl.on(events.NewMessage(incoming=True, func=lambda e: e.is_private))
    async def _on_private_message(event):
        try:
            sender = await event.get_sender()
            if not sender or getattr(sender, "bot", False):
                return
            sender_id = int(event.chat_id)
            cfg = load_app_config()
            owner = cfg.get("owner_chat_id")
            is_owner = bool(owner) and str(owner) == str(sender_id)

            txt = (event.raw_text or "").strip()
            parts = txt.split()
            cmd = parts[0].split("@")[0].lower() if parts else ""

            if cmd == "/pair":
                code = parts[1] if len(parts) > 1 else ""
                ok, reason, updated = decide_pairing(owner, sender_id, cfg.get("owner_pairing"), code)
                if updated is None:
                    cfg.pop("owner_pairing", None)
                else:
                    cfg["owner_pairing"] = updated
                if ok and reason == "paired":
                    cfg["owner_chat_id"] = sender_id
                    cfg["owner_username"] = getattr(sender, "username", "") or ""
                    cfg["owner_first_name"] = getattr(sender, "first_name", "") or ""
                    save_app_config(cfg)
                    log.info("[PAIRING] Chat privado vinculado mediante código de emparejamiento (ID=%s)", sender_id)
                    await event.reply("✅ Chat vinculado como propietario de TeleVault. Ya puedes usar /backup, /restore y /status.")
                    spawn_task(push_cloud_cache_backup(manual=True))
                elif ok:  # ya era el propietario
                    save_app_config(cfg)
                    await event.reply("Este chat ya es el propietario vinculado de TeleVault.")
                else:
                    save_app_config(cfg)
                    log.warning("[PAIRING] Intento de emparejamiento rechazado (ID=%s, motivo=%s)", sender_id, reason)
                    await event.reply("❌ Código no válido, caducado o chat ya vinculado a otro propietario. Genera un código nuevo en la interfaz local de TeleVault.")
                return

            if cmd in ("/backup", "/restore", "/status") and not is_owner_command_allowed(owner, sender_id, cmd):
                log.warning("[PAIRING] Comando %s rechazado para chat no propietario (ID=%s)", cmd, sender_id)
                await event.reply("⛔ Este comando solo está disponible para el chat propietario vinculado. Genera un código en la interfaz local y envía /pair <código>.")
                return

            if cmd in ("/start", "/help"):
                if is_owner:
                    resp = (
                        "👋 Tu TeleVault está vinculado a este chat privado.\n\n"
                        "Comandos disponibles:\n"
                        "• /backup - Crear copia de seguridad ahora\n"
                        "• /restore - Forzar restauración de copia\n"
                        "• /status - Ver estado del servidor"
                    )
                else:
                    resp = (
                        "👋 Este bot pertenece a una instalación de TeleVault.\n\n"
                        "Para vincular este chat como propietario, genera un código de "
                        "emparejamiento en la interfaz local de TeleVault (Configurar Bot → "
                        "Sincronización en la Nube) y envíame: /pair <código>"
                    )
                await event.reply(resp)
            elif cmd == "/backup":
                await event.reply("⏳ Generando y subiendo copia de seguridad de la caché...")
                res = await push_cloud_cache_backup(manual=True)
                if res.get("ok"):
                    await event.reply("✅ Copia de seguridad subida correctamente a este chat.")
                else:
                    await event.reply(f"❌ Error al subir copia: {res.get('error', 'desconocido')}")
            elif cmd == "/restore":
                await event.reply("⏳ Descargando y validando la copia de este chat...")
                res = await restore_cloud_cache_backup(manual=True, source="bot")
                if res.get("ok"):
                    await event.reply(
                        "✅ Copia validada, pero NO restaurada todavía.\n"
                        "Confirma la restauración en la interfaz local de TeleVault "
                        "(Configurar Bot → Sincronización en la Nube → Restaurar copia).")
                else:
                    await event.reply(f"❌ Error al validar la copia: {res.get('error', res.get('message', 'desconocido'))}")
            elif cmd == "/status":
                cache = load_cache()
                vinfo = get_app_version_info()
                ver = vinfo.get("version", "v3.7.1")
                c_count = len(cache)
                vid_count = sum(len(e.get("videos", {})) for e in cache.values())
                await event.reply(
                    f"🤖 **TeleVault {ver}**\n"
                    f"📊 Canales en caché: {c_count}\n"
                    f"🎬 Vídeos indexados: {vid_count}\n"
                    f"💻 Host: {os.environ.get('COMPUTERNAME', 'Local')}\n"
                    f"🟢 Servidor activo y conectado."
                )
        except Exception as e:
            log.warning("[CLOUD CACHE] Error en mensaje privado entrante: %s", public_error(e))

    _bot_events_registered = True
    log.info("[CLOUD CACHE] Eventos de bot para chat privado registrados.")


def _bot_api_token() -> str:
    cfg = load_app_config()
    token = (cfg.get("bot_token") or BOT_TOKEN or "").strip()
    parts = token.split(":")
    if len(parts) > 2 and parts[0] == parts[1]:
        token = ":".join(parts[1:])
    return token


def _bot_api_call(method: str, params: dict = None) -> dict:
    token = _bot_api_token()
    if not token:
        raise ValueError("Token de bot no configurado")
    url = f"https://api.telegram.org/bot{token}/{method}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "TeleVault"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def bot_api_get_chat(chat_id: int) -> dict:
    """Obtiene información de un chat mediante Bot API."""
    data = _bot_api_call("getChat", {"chat_id": chat_id})
    if data.get("ok"):
        return data["result"]
    raise ValueError(data.get("description", "Error al obtener chat"))


def bot_api_check_admin(chat_id: int) -> tuple:
    """Comprueba si el bot es administrador en el chat."""
    token = _bot_api_token()
    bot_hint = f"@{bot_username}" if bot_username else "tu bot"
    if not token or ":" not in token:
        return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."
    try:
        bot_id = int(token.split(":")[0])
        data = _bot_api_call("getChatMember", {"chat_id": chat_id, "user_id": bot_id})
        if data.get("ok"):
            status = data["result"].get("status", "")
            if status in ("administrator", "creator"):
                return True, None
            return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."
    except Exception as e:
        log.warning("Fallo en getChatMember: %s", public_error(e))
    return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."


def bot_api_detect_chats() -> list:
    """Escanea actualizaciones recientes del bot para encontrar canales y grupos donde esté presente, obteniendo siempre el título en tiempo real."""
    detected = []
    seen = set()
    try:
        data = _bot_api_call("getUpdates", {"limit": 100})
        if data.get("ok"):
            # Recorrer del más reciente al más antiguo para capturar los datos más recientes
            for update in reversed(data.get("result", [])):
                chat = None
                if "channel_post" in update:
                    chat = update["channel_post"].get("chat")
                elif "message" in update:
                    chat = update["message"].get("chat")
                elif "my_chat_member" in update:
                    chat = update["my_chat_member"].get("chat")
                elif "chat_member" in update:
                    chat = update["chat_member"].get("chat")

                if chat and chat.get("id"):
                    cid = int(chat["id"])
                    # Los chats privados nunca fijan el propietario: eso solo
                    # ocurre con /pair <código> generado en la interfaz local.
                    if cid not in seen and chat.get("type") in ("channel", "supergroup", "group"):
                        seen.add(cid)
                        # Consultar getChat en vivo para obtener SIEMPRE el título actual de Telegram
                        title = chat.get("title") or str(cid)
                        is_forum = bool(chat.get("is_forum", False))
                        try:
                            live_chat = bot_api_get_chat(cid)
                            title = live_chat.get("title") or title
                            is_forum = bool(live_chat.get("is_forum", is_forum))
                        except Exception as e:
                            log.debug("No se pudo refrescar getChat para %s: %s", cid, e)

                        is_admin, _ = bot_api_check_admin(cid)
                        detected.append({
                            "id": str(cid),
                            "title": title,
                            "forum": is_forum,
                            "is_admin": is_admin
                        })
    except Exception as e:
        log.warning("Fallo al escanear getUpdates: %s", public_error(e))
    return detected


def get_target_channels(visible_only: bool = True) -> list:
    """Devuelve los IDs numéricos de los canales configurados."""
    channels = load_channels()
    if visible_only:
        return [int(c["id"]) for c in channels if c.get("visible", True)]
    return [int(c["id"]) for c in channels]


async def resolve_channel_input(raw_input: str):
    """
    Resuelve un enlace de invitación (t.me/+...), un ID numérico (-100...),
    un username (@canal o t.me/canal) o el título de un canal detectado.
    Devuelve (cid: int, title: str, forum: bool).
    """
    raw_input = (raw_input or "").strip()
    if not raw_input:
        raise HTTPException(400, "Debes introducir un enlace, nombre o ID de canal")

    bot_hint = f"@{bot_username}" if bot_username else "tu bot"

    # 1. Enlace de invitación (t.me/+... o t.me/joinchat/...)
    invite_match = re.search(r"(?:t\.me\/(?:\+|joinchat\/))([A-Za-z0-9_-]+)", raw_input)
    if invite_match:
        # Telegram MTProto y Bot API prohíben estrictamente que las cuentas bot procesen invite links
        raise HTTPException(
            400,
            "Telegram restringe el acceso mediante enlaces de invitación (t.me/+...) para bots.\n\n"
            "Como tu bot ya es Administrador en el canal, añade el canal de una de estas formas:\n"
            "• Pega el enlace de cualquier mensaje del canal (clic derecho en un mensaje -> Copiar enlace, ej: https://t.me/c/...)\n"
            "• O escribe cualquier mensaje en el canal (ej: 'hola') y pulsa el botón '🔍 Detectar canales del bot'."
        )

    # 2. Extracción de ID numérico si viene en el texto o como enlace de mensaje (https://t.me/c/2458901234/5)
    clean_id = raw_input
    if "t.me/c/" in clean_id:
        m = re.search(r"t\.me\/c\/(\d+)", clean_id)
        if m:
            clean_id = f"-100{m.group(1)}"
    else:
        m_id = re.search(r"(-100\d{9,})", clean_id)
        if m_id:
            clean_id = m_id.group(1)

    if re.match(r"^-?\d+$", clean_id):
        int_id = int(clean_id)
        candidates = [int_id]
        if not str(int_id).startswith("-100"):
            candidates.append(int(f"-100{abs(int_id)}"))

        for candidate in candidates:
            # 1. Intentar con Bot API getChat (100% fiable para canales donde el bot es miembro)
            try:
                chat_info = await asyncio.to_thread(bot_api_get_chat, candidate)
                cid = int(chat_info["id"])
                title = chat_info.get("title", str(cid))
                forum = bool(chat_info.get("is_forum", False))
                return cid, title, forum
            except Exception:
                pass

            # 2. Intentar con Telethon get_entity si está conectado
            if client and client.is_connected():
                try:
                    entity = await client.get_entity(candidate)
                    cid = utils.get_peer_id(entity)
                    title = getattr(entity, "title", str(cid))
                    forum = bool(getattr(entity, "forum", False))
                    return cid, title, forum
                except Exception:
                    continue

        raise HTTPException(
            400,
            f"No se pudo acceder al canal con ID {clean_id}. "
            f"Asegúrate de que {bot_hint} esté añadido como Administrador en ese canal."
        )

    # 3. Comprobar si coincide con el título o ID de algún canal detectado recientemente
    try:
        detected = await asyncio.to_thread(bot_api_detect_chats)
        clean_target = raw_input.strip().lower()
        for d in detected:
            if clean_target == d["title"].strip().lower() or clean_target == str(d["id"]):
                cid = int(d["id"])
                try:
                    live_info = await asyncio.to_thread(bot_api_get_chat, cid)
                    title = live_info.get("title") or d["title"]
                    forum = bool(live_info.get("is_forum", d.get("forum", False)))
                    return cid, title, forum
                except Exception:
                    return cid, d["title"], bool(d.get("forum", False))
    except Exception:
        pass

    for c in load_channels():
        if raw_input.strip().lower() == c.get("title", "").strip().lower():
            cid = int(c["id"])
            try:
                live_info = await asyncio.to_thread(bot_api_get_chat, cid)
                title = live_info.get("title") or c.get("title", str(cid))
                forum = bool(live_info.get("is_forum", c.get("forum", False)))
                return cid, title, forum
            except Exception:
                return cid, c.get("title", str(cid)), bool(c.get("forum", False))

    # 4. Username (@canal o https://t.me/canal)
    if not client or not client.is_connected():
        raise HTTPException(503, "El cliente de Telegram no está conectado todavía")

    username = raw_input
    if "t.me/" in username:
        username = username.split("t.me/")[-1].split("/")[0].replace("@", "").strip()
    else:
        username = username.replace("@", "").strip()

    try:
        entity = await client.get_entity(username)
        cid = utils.get_peer_id(entity)
        title = getattr(entity, "title", username)
        forum = bool(getattr(entity, "forum", False))
        return cid, title, forum
    except Exception as e:
        log.warning("Fallo al resolver username %s: %s", username, public_error(e))
        raise HTTPException(
            400,
            f"No se pudo acceder a '@{username}'. "
            f"Verifica el nombre y comprueba que el bot {bot_hint} sea Administrador del canal."
        )


async def check_bot_admin_status(entity_or_id):
    """
    Comprueba si el bot actual es Administrador del canal/grupo.
    Devuelve (is_admin: bool, error_msg: Optional[str])
    """
    bot_hint = f"@{bot_username}" if bot_username else "tu bot"
    # Probar con Bot API getChatMember primero (muy rápido y fiable)
    try:
        int_id = int(entity_or_id) if str(entity_or_id).replace("-", "").isdigit() else None
        if int_id:
            return await asyncio.to_thread(bot_api_check_admin, int_id)
    except Exception:
        pass

    if not client or not client.is_connected():
        return False, "El cliente de Telegram no está conectado."

    try:
        perms = await client.get_permissions(entity_or_id, 'me')
        if perms.is_admin:
            return True, None
        else:
            return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."
    except errors.UserNotParticipantError:
        return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."
    except Exception as e:
        log.warning("Fallo al comprobar permisos en %s: %s", entity_or_id, public_error(e))
        return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."


# ---------------------------------------------------------------------------
# UTILIDADES DE MENSAJES
# ---------------------------------------------------------------------------
VIDEO_EXTENSIONS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".ts", ".mpg", ".mpeg")


def is_video(msg) -> bool:
    if not msg or not getattr(msg, "media", None):
        return False
    try:
        if msg.video:
            return True
    except Exception:
        pass
    doc = getattr(msg, "document", None)
    if not doc:
        return False
    if (getattr(doc, "mime_type", "") or "").startswith("video/"):
        return True

    # 1. Comprobar caption (el uploader incluye el nombre con extensión en el caption)
    caption = (getattr(msg, "message", "") or "").strip().lower()
    if caption:
        first_line = caption.splitlines()[0]
        if first_line.endswith(VIDEO_EXTENSIONS):
            return True
        if re.search(r"\.(mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|mpg|mpeg)\.\d{3,4}$", first_line):
            return True

    # 2. Comprobar atributos del documento
    for attr in getattr(doc, "attributes", []) or []:
        if isinstance(attr, types.DocumentAttributeVideo):
            return True
        if isinstance(attr, types.DocumentAttributeFilename):
            fname = attr.file_name.lower()
            if fname.endswith(VIDEO_EXTENSIONS):
                return True
            if re.search(r"\.(mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|mpg|mpeg)\.\d{3,4}$", fname):
                return True
            if re.search(r"\.\d{3,4}$", fname):
                return True
    return False


def video_name(msg) -> str:
    caption = (msg.message or "").strip()
    if caption:
        return caption.splitlines()[0]
    if msg.file and msg.file.name:
        return msg.file.name
    return f"Vídeo {msg.id}"


def video_size(msg) -> int:
    try:
        if getattr(msg, "file", None) and getattr(msg.file, "size", None):
            return int(msg.file.size)
    except Exception:
        pass
    try:
        doc = getattr(msg, "document", None)
        if doc and getattr(doc, "size", None):
            return int(doc.size)
    except Exception:
        pass
    try:
        vid = getattr(msg, "video", None)
        if vid and getattr(vid, "size", None):
            return int(vid.size)
    except Exception:
        pass
    return 0


def raw_topic_of(msg) -> int:
    """ID de tema 'en bruto'; se valida contra los temas reales al construir la respuesta."""
    rt = getattr(msg, "reply_to", None)
    if rt:
        return rt.reply_to_top_id or rt.reply_to_msg_id or 1
    return 1


_scan_consecutive_timeouts = 0


class ScanUnavailableError(RuntimeError):
    """Telegram no responde al escaneo; se usa la caché."""


def _note_scan_timeout(context: str):
    global _scan_consecutive_timeouts
    _scan_consecutive_timeouts += 1
    if _scan_consecutive_timeouts >= SCAN_TIMEOUT_CIRCUIT:
        raise ScanUnavailableError(
            f"{_scan_consecutive_timeouts} timeouts seguidos en {context}; "
            "se aborta el escaneo y se usa la caché")


def _note_scan_success():
    global _scan_consecutive_timeouts
    _scan_consecutive_timeouts = 0


async def get_messages_by_ids(entity, ids):
    # channels.getMessages: los bots SÍ pueden usarlo (getHistory/getReplies no)
    for attempt in range(1, TELEGRAM_REQUEST_ATTEMPTS + 1):
        await scan_limiter.wait()
        try:
            result = await asyncio.wait_for(
                client.get_messages(entity, ids=ids),
                timeout=TELEGRAM_REQUEST_TIMEOUT)
            _note_scan_success()
            return result
        except errors.FloodWaitError as e:
            log.warning("FloodWait: esperando %ss...", e.seconds)
            await asyncio.sleep(e.seconds + 1)
        except asyncio.TimeoutError:
            log.warning("[SCAN] get_messages sin respuesta en %ss "
                        "(intento %d/%d)", TELEGRAM_REQUEST_TIMEOUT,
                        attempt, TELEGRAM_REQUEST_ATTEMPTS)
            _note_scan_timeout("get_messages")
            if attempt == TELEGRAM_REQUEST_ATTEMPTS:
                raise
    raise RuntimeError("get_messages agotó los intentos")


async def fetch_topics_by_ids(entity, ids):
    """Devuelve {id_tema: {"title": nombre, "top": id del último mensaje del tema}}."""
    try:
        request = functions.messages.GetForumTopicsByIDRequest(peer=entity, topics=ids)
    except AttributeError:
        request = functions.channels.GetForumTopicsByIDRequest(channel=entity, topics=ids)

    result = None
    for attempt in range(1, TELEGRAM_REQUEST_ATTEMPTS + 1):
        await scan_limiter.wait()
        try:
            result = await asyncio.wait_for(
                client(request), timeout=TELEGRAM_REQUEST_TIMEOUT)
            _note_scan_success()
            break
        except errors.FloodWaitError as e:
            log.warning("FloodWait: esperando %ss...", e.seconds)
            await asyncio.sleep(e.seconds + 1)
        except asyncio.TimeoutError:
            log.warning("[SCAN] GetForumTopicsByID sin respuesta en %ss "
                        "(intento %d/%d, %d temas pedidos)",
                        TELEGRAM_REQUEST_TIMEOUT, attempt,
                        TELEGRAM_REQUEST_ATTEMPTS, len(ids))
            _note_scan_timeout("GetForumTopicsByID")
            if attempt == TELEGRAM_REQUEST_ATTEMPTS:
                raise
    if result is None:
        raise RuntimeError("GetForumTopicsByID agotó los intentos")

    return {
        t.id: {"title": t.title, "top": getattr(t, "top_message", 0) or 0}
        for t in result.topics
        if isinstance(t, types.ForumTopic)
    }


async def load_topic_info(entity, ids):
    info = {}
    ids = sorted(ids)
    for i in range(0, len(ids), SCAN_BATCH):
        info.update(await fetch_topics_by_ids(entity, ids[i:i + SCAN_BATCH]))
    return info


# ---------------------------------------------------------------------------
# SINCRONIZACIÓN DE UN CANAL (temas + vídeos)
# Cada tema indica el ID de su último mensaje ("top_message"). El mayor de todos es
# el final real del canal: se escanea TODO el rango hasta ahí sin cortar por huecos
# y después se comprueba la cola por si hay mensajes o temas más recientes.
# ---------------------------------------------------------------------------
def process_message(m, videos, new_topic_ids) -> bool:
    if not m:
        return False
    if isinstance(getattr(m, "action", None), types.MessageActionTopicCreate):
        new_topic_ids.add(m.id)
    if is_video(m):
        entry = [raw_topic_of(m), video_name(m), video_size(m)]
        meta = parse_caption_meta(getattr(m, "message", "") or "")
        if meta is not None:
            entry.append(meta.to_dict())
        videos[str(m.id)] = entry
    return True


async def scan_range(entity, chat_key, first, last, videos, new_topic_ids) -> int:
    top = 0
    log.info("[SCAN] %s: mensajes %s..%s", chat_key, first, last)
    for n, start in enumerate(range(first, last + 1, SCAN_BATCH)):
        ids = list(range(start, min(start + SCAN_BATCH, last + 1)))
        for m in await get_messages_by_ids(entity, ids):
            if process_message(m, videos, new_topic_ids):
                top = max(top, m.id)
        if n % 10 == 9:
            log.info("[SCAN] %s: revisados hasta ~%s de %s", chat_key, ids[-1], last)
    return top


async def scan_tail(entity, first, videos, new_topic_ids) -> int:
    top = 0
    empty = 0
    while empty < EMPTY_BATCHES_TO_STOP:
        ids = list(range(first, first + SCAN_BATCH))
        found = False
        for m in await get_messages_by_ids(entity, ids):
            if process_message(m, videos, new_topic_ids):
                found = True
                top = max(top, m.id)
        empty = 0 if found else empty + 1
        first += SCAN_BATCH
    return top


async def sync_channel(entity, chat_key: str, force_rescan: bool = False, title: str = "", forum: bool = True):
    cache = load_cache()
    entry = cache.get(chat_key, {})
    topics_known = {int(k): v for k, v in entry.get("topics", {}).items()}
    videos = {k: list(v) for k, v in entry.get("videos", {}).items()}
    msg_scanned = entry.get("msg_scanned", 0)

    if entry.get("scan_v") != SCAN_VERSION:
        videos = {}
        msg_scanned = 0

    try:
        # 1) Temas conocidos (+ General). Sin caché, se siembran buscando por ID.
        if forum:
            candidates = set(topics_known) | {1}
            if len(candidates) <= 1:
                log.info("[SCAN] %s: sin caché de temas, busco por ID hasta %s", chat_key, FALLBACK_MAX_ID)
                candidates |= set(range(1, FALLBACK_MAX_ID + 1))
            log.info("[SCAN] %s: cargando información de %d temas...",
                     chat_key, len(candidates))
            try:
                topics = await load_topic_info(entity, candidates)
            except Exception as e:
                if not topics_known:
                    raise
                log.warning("[SCAN] %s: no se pudo cargar temas (%s); "
                            "se usan los %d temas de caché",
                            chat_key, public_error(e), len(topics_known))
                topics = {tid: {"title": name, "top": msg_scanned}
                          for tid, name in topics_known.items()}
        else:
            topics = {1: {"title": "General", "top": 0}}

        # 2) Revalidar vídeos conocidos (solo en escaneo completo forzado / rescan manual)
        if force_rescan and videos:
            log.info("[SCAN] %s: revalidando %d vídeos conocidos para comprobar bajas o ediciones...", chat_key, len(videos))
            known_ids = sorted(int(k) for k in videos)
            for i in range(0, len(known_ids), SCAN_BATCH):
                chunk = known_ids[i:i + SCAN_BATCH]
                msgs = await get_messages_by_ids(entity, chunk)
                for mid, m in zip(chunk, msgs):
                    if m and is_video(m):
                        entry = [raw_topic_of(m), video_name(m), video_size(m)]
                        meta = parse_caption_meta(getattr(m, "message", "") or "")
                        if meta is not None:
                            entry.append(meta.to_dict())
                        videos[str(mid)] = entry
                    else:
                        videos.pop(str(mid), None)

        # 3) Mensajes nuevos: hasta el final real del canal
        new_topic_ids = set()
        scanned_to = msg_scanned
        tail_done = False
        rounds = 4 if forum else 1
        for _ in range(rounds):
            target = max((t["top"] for t in topics.values()), default=0)
            if target > scanned_to:
                log.info("[SCAN] %s: escaneo incremental de mensajes nuevos %d..%d", chat_key, scanned_to + 1, target)
                await scan_range(entity, chat_key, scanned_to + 1, target, videos, new_topic_ids)
                scanned_to = target
            if not tail_done and (not forum or target == 0 or force_rescan):
                scanned_to = max(scanned_to, await scan_tail(entity, scanned_to + 1, videos, new_topic_ids))
                tail_done = True
            missing = new_topic_ids - set(topics)
            new_topic_ids -= missing
            if not missing:
                break
            if forum:
                topics.update(await load_topic_info(entity, missing))

        names = {k: v["title"] for k, v in topics.items()} if forum else {}

        def commit(e):
            # Conserva lo que haya añadido otra tarea (subidas, temas nuevos) más allá de lo escaneado
            for k, v in e.get("videos", {}).items():
                if int(k) > scanned_to and k not in videos:
                    videos[k] = v
            for k, v in e.get("topics", {}).items():
                if int(k) > scanned_to and int(k) not in names:
                    names[int(k)] = v
            e.update({"scan_v": SCAN_VERSION, "msg_scanned": scanned_to, "title": title,
                      "forum": forum, "topics": {str(k): v for k, v in names.items()},
                      "videos": videos})

        update_cache_entry(chat_key, commit)
        log.info("[SYNC] %s: temas=%s, vídeos=%s, revisado hasta el mensaje %s (incremental=%s)",
                 chat_key, len(names), len(videos), scanned_to, not force_rescan)
        return names, videos

    except Exception as e:
        log.error("Error al sincronizar %s: %s", chat_key, public_error(e), exc_info=True)
        log.warning("Se usan los datos guardados en caché.")
        return read_cached(chat_key)


# ---------------------------------------------------------------------------
# GRUPOS (lo que pinta la barra lateral)
# ---------------------------------------------------------------------------
def assemble_group(identifier, title, forum, topics, videos) -> dict:
    topics_list = []
    direct_videos = []
    direct_sizes = {}
    order_cfg = load_sidebar_order()
    custom_topics = order_cfg.get("topics", {}).get(str(identifier), [])
    video_sort_dir = order_cfg.get("video_sort", {}).get(str(identifier), "asc")
    custom_direct_videos = order_cfg.get("direct_videos", {}).get(str(identifier), [])

    if forum:
        by_topic = {}
        topic_sizes = {}
        for item in videos.values():
            tid = item[0]
            name = item[1]
            size = item[2] if len(item) > 2 else 0
            key = tid if tid in topics else 1
            by_topic.setdefault(key, []).append(name)
            topic_sizes.setdefault(key, {})[name] = size

        integrity = {}
        for item in videos.values():
            base = get_multipart_base(item[1]) or item[1]
            if get_multipart_base(item[1]):
                has_meta = len(item) > 3 and bool(item[3])
                prev = integrity.get(base)
                integrity[base] = "verified" if (has_meta and prev != "unverified") else "unverified"
        filtered_topics = [
            (tid, tname) for tid, tname in topics.items()
            if str(tid) != "1" or by_topic.get(tid) or by_topic.get(1)
        ]
        if by_topic.get(1) and not any(str(tid) == "1" for tid, _ in filtered_topics):
            filtered_topics.append((1, "General"))
        if custom_topics:
            order_map = {str(tid): idx for idx, tid in enumerate(custom_topics)}
            sorted_topics_tuples = sorted(
                filtered_topics,
                key=lambda kv: (order_map.get(str(kv[0]), len(order_map)),
                                natural_sort_key(kv[1])))
        else:
            sorted_topics_tuples = sorted(filtered_topics, key=lambda kv: natural_sort_key(kv[1]))
            if video_sort_dir == "desc":
                sorted_topics_tuples.reverse()

        topics_list = [
            {
                "id": str(tid),
                "nombre": tname,
                "videos": sorted(by_topic.get(tid, []), key=episode_sort_key),
                "video_sizes": topic_sizes.get(tid, {})
            }
            for tid, tname in sorted_topics_tuples
        ]
    else:
        raw_direct = [item[1] for item in videos.values()]
        if custom_direct_videos:
            order_map = {name: idx for idx, name in enumerate(custom_direct_videos)}
            max_idx = len(custom_direct_videos)
            direct_videos = sorted(
                raw_direct,
                key=lambda x: (order_map.get(x, max_idx), episode_sort_key(x))
            )
        else:
            direct_videos = sorted(raw_direct, key=episode_sort_key)
            if video_sort_dir == "desc":
                direct_videos.reverse()
        direct_sizes = {item[1]: (item[2] if len(item) > 2 else 0) for item in videos.values()}

    if not forum:
        integrity = {}
        for item in videos.values():
            base = get_multipart_base(item[1]) or item[1]
            if get_multipart_base(item[1]):
                has_meta = len(item) > 3 and bool(item[3])
                prev = integrity.get(base)
                integrity[base] = "verified" if (has_meta and prev != "unverified") else "unverified"
    return {
        "video_integrity": integrity,
        "id": str(identifier),
        "nombre": title,
        "tieneTemas": bool(forum),
        "temas": topics_list,
        "videos": direct_videos,
        "video_sizes": direct_sizes,
        "sort_dir": video_sort_dir
    }


async def group_from_cache(identifier):
    key = str(identifier)
    entry = load_cache().get(key)
    channels_cfg = {str(c["id"]): c for c in load_channels() if "id" in c}
    ch_cfg = channels_cfg.get(key, {})

    title = ch_cfg.get("title") or (entry.get("title") if entry else None)
    forum = ch_cfg.get("forum") if "forum" in ch_cfg else (entry.get("forum") if entry else None)

    if title is None or forum is None:
        try:
            live_info = await asyncio.to_thread(bot_api_get_chat, int(identifier))
            title = live_info.get("title", key)
            forum = bool(live_info.get("is_forum", False))
        except Exception:
            if not entry:
                return None
            title = key
            forum = False

    topics, videos = read_cached(key)
    return assemble_group(identifier, title, forum, topics, videos)


async def load_group(identifier, rescan: bool = False):
    key = str(identifier)
    try:
        entity = await asyncio.wait_for(
            client.get_entity(identifier),
            timeout=TELEGRAM_REQUEST_TIMEOUT)
        title = getattr(entity, "title", key)
        forum = bool(getattr(entity, "forum", False))
        topics, videos = await sync_channel(entity, key, rescan, title=title, forum=forum)
        group = assemble_group(identifier, title, forum, topics, videos)
        v_count = len(group.get("videos", [])) if not forum else sum(len(t["videos"]) for t in group["temas"])
        log.info("[OK] %s: foro=%s, temas=%s, vídeos=%s", title, forum, len(group["temas"]), v_count)
        return group
    except Exception as e:
        log.error("No se pudo resolver el canal %s: %s", identifier, public_error(e), exc_info=True)
        return await group_from_cache(identifier)


async def backfill_missing_video_sizes():
    """
    Rellena en segundo plano los tamaños de vídeos en topics_cache.json
    para cualquier entrada antigua que no tenga el campo 'size' o sea 0.
    Se ejecuta de forma paulatina para no saturar los límites de Telegram.
    """
    await asyncio.sleep(4)
    try:
        if not client or not client.is_connected():
            return
        cache = load_cache()
        for chat_id_str, chat_data in list(cache.items()):
            videos = chat_data.get("videos", {})
            missing_mids = [
                int(mid) for mid, val in videos.items()
                if len(val) < 3 or not val[2]
            ]
            if not missing_mids:
                continue

            try:
                entity = await client.get_entity(int(chat_id_str))
            except Exception as e:
                log.debug("No se pudo obtener entidad para backfill de tamaños (%s): %s", chat_id_str, e)
                continue

            log.info("[BACKFILL] Canal %s: completando tamaño de %d vídeos...", chat_id_str, len(missing_mids))
            batch_size = SCAN_BATCH
            for i in range(0, len(missing_mids), batch_size):
                chunk = missing_mids[i:i + batch_size]
                try:
                    msgs = await get_messages_by_ids(entity, chunk)
                    fetched_sizes = {}
                    for mid, m in zip(chunk, msgs):
                        if m and is_video(m):
                            fetched_sizes[str(mid)] = video_size(m)
                        elif m is None:
                            fetched_sizes[str(mid)] = None

                    def apply_updates(e):
                        vids = e.setdefault("videos", {})
                        for mid_str, sz in fetched_sizes.items():
                            if sz is None:
                                vids.pop(mid_str, None)
                            elif mid_str in vids:
                                cur = vids[mid_str]
                                if len(cur) >= 3:
                                    cur[2] = sz
                                elif len(cur) == 2:
                                    cur.append(sz)

                    update_cache_entry(chat_id_str, apply_updates)
                    await asyncio.sleep(0.3)
                except (asyncio.TimeoutError, ScanUnavailableError) as ex:
                    log.warning("[BACKFILL] Telegram no responde (%s); "
                                "se detiene el backfill", ex)
                    return
                except Exception as ex:
                    log.warning("[BACKFILL] Error en lote de mensajes: %s", ex)
                    await asyncio.sleep(1)
            log.info("[BACKFILL] Canal %s: completado.", chat_id_str)
    except Exception as e:
        log.warning("Error en backfill_missing_video_sizes: %s", e)


async def refresh_all(rescan: bool = False) -> list:
    targets = get_target_channels(visible_only=True)
    results = await asyncio.gather(*[load_group(i, rescan) for i in targets])
    # Si tenemos vinculado el chat del usuario, respaldar en Telegram Cloud silenciosamente
    cfg = load_app_config()
    if cfg.get("owner_chat_id"):
        spawn_task(push_cloud_cache_backup(manual=False))
    filtered = [g for g in results if g and g.get("nombre", "").strip().lower() != "general"]
    return filtered


async def run_refresh(rescan: bool = False) -> list:
    """Une la petición a un escaneo en curso (o lanza uno nuevo)."""
    global refresh_task
    while True:
        async with refresh_guard:
            running = refresh_task is not None and not refresh_task.done()
            if not running:
                refresh_task = spawn_task(refresh_all(rescan))
                task = refresh_task
                break
            if not rescan:
                task = refresh_task
                break
            to_wait = refresh_task
        await asyncio.shield(to_wait)       # un reescaneo espera a que termine el actual
    return await asyncio.shield(task)


# ---------------------------------------------------------------------------
# VALIDACIÓN DE ENTRADAS
# ---------------------------------------------------------------------------
KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def validate_key(key: str) -> str:
    if not KEY_RE.match(key or ""):
        raise HTTPException(400, "Identificador de subida no válido")
    return key


def validate_queue_items(items) -> list:
    """Valida el tamaño de un lote de cola (copias/descargas/auditoría).

    Devuelve la lista si es válida; 413 con mensaje claro si supera
    MAX_QUEUE_ITEMS. La lista vacía la gestiona cada endpoint.
    """
    if not isinstance(items, list):
        raise HTTPException(400, "Formato de elementos no válido")
    if len(items) > MAX_QUEUE_ITEMS:
        raise HTTPException(
            413,
            f"Demasiados elementos en el lote: {len(items)} "
            f"(máx. {MAX_QUEUE_ITEMS} por lote; divide la selección)")
    return items


def validate_chat(chat_id: str) -> int:
    try:
        chat = int(chat_id)
    except (TypeError, ValueError):
        raise HTTPException(400, "Canal no válido")
    valid_channels = get_target_channels(visible_only=False)
    if chat not in valid_channels:
        raise HTTPException(403, "Canal no permitido")
    return chat


def validate_target(chat_id: str, topic_id: Optional[str]):
    chat = validate_chat(chat_id)
    topic = None
    if topic_id and topic_id != "null":
        try:
            topic = int(topic_id)
        except ValueError:
            raise HTTPException(400, "Tema no válido")
        if topic not in read_cached(str(chat))[0]:
            raise HTTPException(400, "Tema desconocido: recarga la página")
    return chat, topic


def sanitize_name(name: str) -> str:
    clean = sanitize_filename(name or "")
    if not clean:
        raise HTTPException(400, "Nombre de archivo no válido")
    return clean


# ---------------------------------------------------------------------------
# MOTOR DE SUBIDA
# ---------------------------------------------------------------------------
def update_progress(key: str, **kw):
    entry = progress.setdefault(key, {"percent": 0, "status": ""})
    entry.update(kw)
    entry["ts"] = time.time()


def purge_progress(max_age: float = 600.0):
    now = time.time()
    for k in [k for k, v in progress.items() if k not in active_uploads and now - v.get("ts", now) > max_age]:
        progress.pop(k, None)


def _is_missing_parts(exc: BaseException) -> bool:
    name = type(exc).__name__.upper()
    msg = str(getattr(exc, "message", "") or exc).upper()
    return "FILEPART" in name or "FILEIDINVALID" in name or "FILE_PART" in msg


async def upload_with_retries(key, path, name, on_progress, state):
    last = None
    for attempt in range(1, UPLOAD_ATTEMPTS + 1):
        try:
            return await upload_file_parallel(
                client, path, file_name=name, connections=UPLOAD_CONNECTIONS,
                pipeline=UPLOAD_PIPELINE, progress_callback=on_progress, state=state)
        except asyncio.CancelledError:
            raise
        except (ValueError, UploadMutatedError):
            raise                       # archivo demasiado grande o mutado: reintentar no sirve
        except Exception as e:
            last = e
            if attempt == UPLOAD_ATTEMPTS:
                break
            wait = min(5 * attempt, 30)
            log.warning("Subida de '%s' interrumpida (%s). Reanudo en %ss (intento %s/%s)",
                        name, public_error(e), wait, attempt + 1, UPLOAD_ATTEMPTS)
            update_progress(key, status=f"Reintentando ({attempt}/{UPLOAD_ATTEMPTS - 1}) en {wait}s")
            if client and not client.is_connected():
                try:
                    await client.connect()
                except Exception as ce:
                    log.warning("No se pudo reconectar de inmediato: %s", public_error(ce))
            await asyncio.sleep(wait)
    raise last


async def send_with_retries(key, entity, uploaded, name, topic_id, original_name=None, silent=True, meta=None):
    last = None
    caption = build_caption(name, original_name, meta)
    for attempt in range(1, SEND_ATTEMPTS + 1):
        try:
            update_progress(key, status="Enviando a Telegram")
            return await client.send_file(entity, uploaded, caption=caption, reply_to=topic_id, silent=silent)
        except errors.FloodWaitError as e:
            last = e
            wait = e.seconds + 1
            log.warning("FloodWait al enviar '%s': espero %ss", name, wait)
            update_progress(key, status=f"Esperando a Telegram ({wait}s)")
            await asyncio.sleep(wait)
        except (ConnectionError, TimeoutError, asyncio.TimeoutError, OSError) as e:
            last = e
            if attempt == SEND_ATTEMPTS:
                break
            if client and not client.is_connected():
                try:
                    await client.connect()
                except Exception as ce:
                    log.warning("No se pudo reconectar de inmediato: %s", public_error(ce))
            await asyncio.sleep(min(2 ** attempt, 20))
    raise last


async def upload_and_send(key, path, name, entity, topic_id, on_progress, state, original_name=None, meta=None):
    for full_attempt in range(2):
        uploaded = await upload_with_retries(key, path, name, on_progress, state)
        try:
            return await send_with_retries(key, entity, uploaded, name, topic_id, original_name=original_name, silent=True, meta=meta)
        except errors.RPCError as e:
            if full_attempt == 0 and _is_missing_parts(e):
                # Telegram descartó partes ya subidas: se repite la subida completa una vez
                log.warning("Telegram pide repetir la subida de '%s' (%s)", name, public_error(e))
                state.reset()
                update_progress(key, percent=0, status="Reintentando subida completa")
                continue
            raise


async def run_upload(key, path, size, name, chat_id, topic_id, file_id=None, original_name=None, meta=None):
    started = time.monotonic()
    state = UploadState()
    tracker = SpeedTracker()
    trackers[key] = tracker
    last_logged = [-10]
    update_progress(key, percent=0, status="Preparando...")

    def on_progress(current, total):
        pct = int(current * 100 / total) if total else 0
        tracker.add(current, total)
        update_progress(key, percent=pct, status="Subiendo a Telegram")
        if pct - last_logged[0] >= 10 or pct == 100:
            last_logged[0] = pct
            log.info("Subiendo '%s': %s%% (%s / %s bytes)", name, pct, current, total)

    try:
        log.info("[INICIO] '%s' (%.1f MB) -> chat %s, tema %s", name, size / 1e6, chat_id, topic_id)
        entity = await client.get_entity(chat_id)
        sent = await upload_and_send(key, path, name, entity, topic_id, on_progress, state, original_name=original_name, meta=meta)
        try:
            cache_add_video(chat_id, sent.id, topic_id, name, size, meta=meta)
            cfg = load_app_config()
            if cfg.get("owner_chat_id"):
                spawn_task(push_cloud_cache_backup(manual=False))
        except Exception as e:
            log.warning("No se pudo registrar el vídeo en la caché: %s", public_error(e))
        if file_id:
            selected_files.pop(file_id, None)
        update_progress(key, percent=100, status="Completado")
        elapsed = max(time.monotonic() - started, 0.001)
        log.info("[ÉXITO] '%s' subido en %.0fs (%.1f MB/s)", name, elapsed, size / elapsed / 1e6)
    except asyncio.CancelledError:
        update_progress(key, status="Cancelado")
        log.info("[CANCELADO] '%s'", name)
        raise
    except Exception as e:
        update_progress(key, status=f"Error: {public_error(e)}")
        log.error("[ERROR] Falló la subida de '%s': %s", name, public_error(e), exc_info=True)
        raise
    finally:
        active_uploads.pop(key, None)
        trackers.pop(key, None)


async def start_and_wait(key, path, size, name, chat_id, topic_id, file_id=None, original_name=None, meta=None):
    if key in active_uploads and active_uploads[key] != asyncio.current_task():
        raise HTTPException(409, "Este archivo ya se está subiendo")
    purge_progress()
    purge_temp_dir(max_age_seconds=600)
    async with upload_semaphore:
        return await _start_and_wait_inner(key, path, size, name, chat_id,
                                           topic_id, file_id, original_name, meta)


async def _start_and_wait_inner(key, path, size, name, chat_id, topic_id,
                                file_id=None, original_name=None, meta=None):
    task = spawn_task(run_upload(key, path, size, name, chat_id, topic_id, file_id, original_name=original_name, meta=meta))
    active_uploads[key] = task
    try:
        await asyncio.wait({task})              # si el navegador se desconecta, la subida continúa
    except asyncio.CancelledError:
        if key in cancelled_uploads and not task.done():
            task.cancel()
        raise
    if task.cancelled() or key in cancelled_uploads:
        update_progress(key, percent=0, status="Cancelado")
        raise HTTPException(409, "Cancelado")
    exc = task.exception()
    if exc:
        raise HTTPException(500, public_error(exc))
    return {"status": 200, "message": "Subido correctamente"}


# ---------------------------------------------------------------------------
# SELECTOR NATIVO DE ARCHIVOS (tkinter en un proceso aparte)
# ---------------------------------------------------------------------------
DIALOG_SCRIPT = r'''
import json, sys
import tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
paths = filedialog.askopenfilenames(
    parent=root, title="Selecciona los vídeos a subir",
    filetypes=[("Vídeos", "*.mp4 *.mkv *.avi *.mov *.webm *.m4v *.wmv *.flv *.ts *.mpg *.mpeg"),
               ("Todos los archivos", "*.*")])
root.destroy()
sys.stdout.write(json.dumps(list(paths), ensure_ascii=True))
'''


def _run_file_dialog() -> list:
    proc = subprocess.run(
        [sys.executable, "-c", DIALOG_SCRIPT], capture_output=True, text=True, timeout=900,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "El selector de archivos terminó con error")
    return json.loads(proc.stdout or "[]")


# ---------------------------------------------------------------------------
# DIVISIÓN BINARIA DE ARCHIVOS GRANDES (> 1950 MB)
# ---------------------------------------------------------------------------
def extract_binary_part(source_path: str, output_path: str, start_byte: int, length_bytes: int, cancel_check=None) -> str:
    """Extrae una parte binaria fija del archivo por bytes sin recodificar."""
    with open(source_path, "rb") as f_in, open(output_path, "wb") as f_out:
        f_in.seek(start_byte)
        remaining = length_bytes
        buf_size = 1024 * 1024 * 16  # Bloques de 16 MiB para máxima velocidad
        while remaining > 0:
            if cancel_check and cancel_check():
                raise asyncio.CancelledError("Extracción cancelada por el usuario")
            chunk = f_in.read(min(remaining, buf_size))
            if not chunk:
                break
            f_out.write(chunk)
            remaining -= len(chunk)
    return output_path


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


# ---------------------------------------------------------------------------
# ENDPOINTS
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def index():
    page = FRONTEND_DIR / "index.html"
    if not page.is_file():
        return HTMLResponse("index.html no encontrado", status_code=404)
    html = page.read_text(encoding="utf-8")
    # El token ya no se inyecta en el HTML: viaja en cookie HttpOnly.

    vinfo = get_app_version_info()
    ver = vinfo.get("version", "v3.3.1")
    html = re.sub(
        r'<span([^>]*class="[^"]*brand-version-pill[^"]*"[^>]*)>.*?</span>',
        rf'<span\1>{ver}</span>',
        html,
        count=1
    )
    html = re.sub(
        r'<span([^>]*class="[^"]*about-version-badge[^"]*"[^>]*)>.*?</span>',
        rf'<span\1>{ver}</span>',
        html,
        count=1
    )
    return HTMLResponse(html)


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)


@app.get("/api/health")
async def health():
    is_configured = bool(client and client.is_connected() and bot_username)
    vinfo = get_app_version_info()
    return {
        "ok": is_configured,
        "configured": is_configured,
        "telegram": bool(client and client.is_connected()),
        "bot": bot_username,
        "scanning": bool((refresh_task and not refresh_task.done()) or active_channel_scans),
        "uploads": len(active_uploads),
        "uptime": int(time.time() - started_at),
        "version": vinfo.get("version", "v3.2.0"),
        "branch": vinfo.get("branch", "main"),
        "commit": vinfo.get("commit", ""),
    }


@app.get("/api/version")
async def get_version():
    """Devuelve la información dinámica de versión, rama y commit."""
    return get_app_version_info()


@app.get("/api/check_update")
async def check_update_endpoint(force: bool = False):
    """Comprueba si existe una versión más reciente de TeleVault en GitHub."""
    vinfo = get_app_version_info()
    curr_ver = vinfo.get("version", "v3.2.0")
    try:
        res = await asyncio.to_thread(check_github_update, curr_ver, force)
        return res
    except Exception as e:
        log.warning("Excepción al comprobar actualización: %s", e)
        return {
            "ok": False,
            "error": str(e),
            "current_version": curr_ver,
            "update_available": False
        }


def _active_jobs() -> list:
    """Trabajos en curso que impiden instalar una actualización."""
    jobs = []
    if active_uploads:
        jobs.append("subidas")
    if active_download_task and not active_download_task.done():
        jobs.append("descargas")
    if active_copy_task and not active_copy_task.done():
        jobs.append("copias")
    if globals().get("audit_state", {}).get("active"):
        jobs.append("auditoría")
    if refresh_task and not refresh_task.done():
        jobs.append("escaneo de canales")
    if active_channel_scans:
        jobs.append("escaneo de canales")
    return jobs


async def _graceful_restart_after_update():
    """Reinicio ordenado: deja que uvicorn cierre (lifespan) y que iniciar.bat relance."""
    await asyncio.sleep(1.0)
    try:
        (FRONTEND_DIR / ".restart_televault").write_text("1", encoding="utf-8")
    except Exception as e:
        log.warning("No se pudo escribir el centinela de reinicio: %s", e)
    if _uvicorn_server is not None:
        _uvicorn_server.should_exit = True
    else:
        log.warning("Reinicio automático no disponible; reinicia TeleVault manualmente.")


@app.post("/api/install_update")
async def install_update_endpoint(request: Request):
    """Instala la última release oficial firmada (Fase 2).

    El cliente solo pide actualizar: no puede aportar URL ni tag. El backend
    construye las URL desde el repositorio fijado, verifica la firma Ed25519
    del manifiesto y el SHA-256 del paquete, y revierte todo si algo falla.
    Sin clave pública instalada, la instalación queda bloqueada (403).
    Con trabajos activos se rechaza con 409.
    """
    jobs = _active_jobs()
    if jobs:
        raise HTTPException(
            status_code=409,
            detail=("Hay trabajos en curso (" + ", ".join(sorted(set(jobs))) +
                    "). Espera a que finalicen antes de actualizar."),
        )
    if _update_install_lock.locked():
        raise HTTPException(status_code=409, detail="Ya hay una actualización en curso.")
    async with _update_install_lock:
        # Recomprobar dentro del lock por si un trabajo arrancó entre medias.
        jobs = _active_jobs()
        if jobs:
            raise HTTPException(
                status_code=409,
                detail=("Hay trabajos en curso (" + ", ".join(sorted(set(jobs))) +
                        "). Espera a que finalicen antes de actualizar."),
            )
        try:
            result = await asyncio.to_thread(install_latest_update)
        except UpdateBlockedError as e:
            raise HTTPException(status_code=403, detail=public_error(e))
        except UpdateError as e:
            raise HTTPException(status_code=422, detail=public_error(e))
        except Exception as e:
            log.exception("Fallo inesperado instalando la actualización")
            raise HTTPException(status_code=500, detail=public_error(e))

    managed = os.environ.get("TELEVAULT_MANAGED_BY_BAT") == "1"
    result["restarting"] = bool(managed and _uvicorn_server is not None)
    if result["restarting"]:
        spawn_task(_graceful_restart_after_update())
    else:
        result["message"] = (result.get("message", "") +
                             " Cierra y vuelve a abrir TeleVault para usar la nueva versión.")
    return result


@app.get("/api/config/bot")
async def get_bot_config():
    """Devuelve el estado de configuración del bot."""
    cfg = load_app_config()
    token = cfg.get("bot_token", "")
    masked = f"{token[:8]}...{token[-4:]}" if len(token) > 12 else ("Configurado" if token else "")
    return {
        "configured": bool(client and client.is_connected() and bot_username),
        "bot": bot_username,
        "token_preview": masked,
        "api_id": cfg.get("api_id") or API_ID
    }


@app.post("/api/config/bot")
async def set_bot_config(
    botToken: str = Form(...),
    apiId: Optional[str] = Form(None),
    apiHash: Optional[str] = Form(None)
):
    global client, bot_username, refresh_task, BOT_TOKEN
    token = botToken.strip()
    parts = token.split(":")
    if len(parts) > 2 and parts[0] == parts[1]:
        token = ":".join(parts[1:])
    if not token:
        raise HTTPException(400, "Debes introducir el Token del Bot proporcionado por @BotFather")
    BOT_TOKEN = token

    cfg = load_app_config()
    final_api_id = int(apiId.strip()) if (apiId and apiId.strip().isdigit()) else (int(cfg.get("api_id") or API_ID or 0))
    final_api_hash = apiHash.strip() if (apiHash and apiHash.strip()) else (cfg.get("api_hash") or API_HASH or "")

    if not final_api_id or not final_api_hash:
        raise HTTPException(400, "Faltan credenciales API_ID y API_HASH de Telegram")

    test_client = TelegramClient(SESSION_PATH, final_api_id, final_api_hash,
                                 connection_retries=3, retry_delay=2, request_retries=3)
    try:
        await test_client.start(bot_token=token)
        me = await test_client.get_me()
        new_username = getattr(me, "username", "") or ""
        if not new_username:
            raise ValueError("No se pudo obtener el nombre de usuario del bot")
    except Exception as e:
        try:
            await test_client.disconnect()
        except Exception:
            pass
        log.warning("Fallo al validar nuevo bot token: %s", public_error(e))
        raise HTTPException(400, f"Error al conectar con Telegram: {public_error(e)}. Verifica que el token sea correcto.")

    if client and client.is_connected():
        try:
            await client.disconnect()
        except Exception:
            pass

    client = test_client
    bot_username = new_username
    global _bot_events_registered
    _bot_events_registered = False
    register_bot_events(client)

    cfg["bot_token"] = token
    cfg["bot_username"] = new_username
    cfg["api_id"] = final_api_id
    cfg["api_hash"] = final_api_hash
    save_app_config(cfg)

    refresh_task = spawn_task(refresh_all(False))
    log.info("Bot configurado con éxito: @%s", bot_username)
    return {
        "ok": True,
        "bot": bot_username,
        "message": f"Conectado exitosamente como @{bot_username}"
    }


@app.get("/api/groups")
async def get_groups(rescan: bool = False, scan: bool = True):
    """
    scan=false  -> devuelve al instante lo que hay en caché
    rescan=true -> escaneo completo de mensajes (ignora la caché de vídeos)
    """
    if not scan:
        targets = get_target_channels(visible_only=True)
        groups = await asyncio.gather(*[group_from_cache(i) for i in targets])
        filtered = [g for g in groups if g and g.get("nombre", "").strip().lower() != "general"]
        return filtered
    return await run_refresh(rescan)


@app.post("/api/select_files")
async def select_files():
    """Abre el selector nativo de archivos en este equipo y devuelve los elegidos (fraccionando los > 2000 MB)."""
    if dialog_lock.locked():
        raise HTTPException(409, "Ya hay un selector de archivos abierto")
    async with dialog_lock:
        try:
            paths = await asyncio.to_thread(_run_file_dialog)
        except Exception as e:
            log.error("Selector de archivos: %s", public_error(e))
            raise HTTPException(500, "No se pudo abrir el selector de archivos (¿tkinter instalado?)")

    def _nat_sort_key(path_str: str):
        return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", os.path.basename(path_str))]

    paths = sorted(dict.fromkeys(paths), key=_nat_sort_key)
    if len(paths) > MAX_SELECTED_FILES:
        raise HTTPException(413, f"Demasiados archivos seleccionados (máx. {MAX_SELECTED_FILES})")
    if len(selected_files) > MAX_SELECTED_FILES * 2:
        selected_files.clear()
    files = []
    for p in paths:
        if not os.path.isfile(p):
            continue
        size = os.path.getsize(p)
        filename = os.path.basename(p)
        name_no_ext = os.path.splitext(filename)[0]

        if size > SPLIT_THRESHOLD_BYTES:
            num_parts = math.ceil(size / SPLIT_THRESHOLD_BYTES)
            log.info("Archivo grande detectado '%s' (%.1f MB). Se fraccionará en %d partes binarias fijas (1950 MB).",
                     filename, size / (1024 * 1024), num_parts)

            group_key = uuid.uuid4().hex
            for part_idx in range(1, num_parts + 1):
                part_id = uuid.uuid4().hex
                start_byte = (part_idx - 1) * SPLIT_THRESHOLD_BYTES
                part_size = SPLIT_THRESHOLD_BYTES if part_idx < num_parts else (size - start_byte)
                selected_files[part_id] = {
                    "group_key": group_key,
                    "path": p,
                    "name": filename,
                    "size": part_size,
                    "is_part": True,
                    "part_index": part_idx,
                    "total_parts": num_parts,
                    "start_byte": start_byte,
                    "length_bytes": part_size,
                }
                files.append({
                    "id": part_id,
                    "name": filename,
                    "size": part_size,
                    "totalFileSize": size,
                    "isPart": True,
                    "partIndex": part_idx,
                    "totalParts": num_parts,
                    "originalBase": name_no_ext,
                })
        else:
            file_id = uuid.uuid4().hex
            selected_files[file_id] = {
                "path": p,
                "name": filename,
                "size": size,
                "is_part": False,
            }
            files.append({
                "id": file_id,
                "name": filename,
                "size": size,
                "totalFileSize": size,
                "isPart": False,
                "originalBase": name_no_ext,
            })
    return files



MAX_DROP_FILES = 100
MAX_DROP_TOTAL_BYTES = 20 * 1024 * 1024 * 1024
DROP_VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".webm", ".m4v",
                         ".mpg", ".mpeg", ".wmv", ".flv", ".ts", ".m2ts"}


def _register_selected_path(p: str, files: list):
    """Registra una ruta local en selected_files (fracciona > umbral)."""
    size = os.path.getsize(p)
    filename = os.path.basename(p)
    name_no_ext = os.path.splitext(filename)[0]
    if size > SPLIT_THRESHOLD_BYTES:
        num_parts = math.ceil(size / SPLIT_THRESHOLD_BYTES)
        group_key = uuid.uuid4().hex
        for part_idx in range(1, num_parts + 1):
            part_id = uuid.uuid4().hex
            start_byte = (part_idx - 1) * SPLIT_THRESHOLD_BYTES
            part_size = SPLIT_THRESHOLD_BYTES if part_idx < num_parts else (size - start_byte)
            selected_files[part_id] = {
                "group_key": group_key, "path": p, "name": filename,
                "size": part_size, "is_part": True, "part_index": part_idx,
                "total_parts": num_parts, "start_byte": start_byte,
                "length_bytes": part_size,
            }
            files.append({"id": part_id, "name": filename, "size": part_size,
                          "totalFileSize": size, "isPart": True,
                          "partIndex": part_idx, "totalParts": num_parts,
                          "originalBase": name_no_ext})
    else:
        file_id = uuid.uuid4().hex
        selected_files[file_id] = {"path": p, "name": filename, "size": size,
                                   "is_part": False}
        files.append({"id": file_id, "name": filename, "size": size,
                      "totalFileSize": size, "isPart": False,
                      "originalBase": name_no_ext})


@app.post("/api/drop_files")
async def drop_files(files: list[UploadFile] = File(...)):
    """Recibe archivos arrastrados a la ventana (sin ruta local en el
    navegador): se guardan en temporal seguro y se registran igual que
    los elegidos con el selector nativo."""
    if not files or len(files) > MAX_DROP_FILES:
        raise HTTPException(413, f"Demasiados archivos (máx. {MAX_DROP_FILES})")
    drop_dir = TEMP_DIR / "drop" / uuid.uuid4().hex
    drop_dir.mkdir(parents=True, exist_ok=True)
    registered, total = [], 0
    try:
        for upload in files:
            safe_name = Path(upload.filename or "archivo").name
            if Path(safe_name).suffix.lower() not in DROP_VIDEO_EXTENSIONS:
                raise HTTPException(415, f"Extensión no admitida: {safe_name}")
            dest = (drop_dir / safe_name).resolve()
            if drop_dir.resolve() not in dest.parents:
                raise HTTPException(400, "Nombre de archivo no válido")
            with open(dest, "wb") as out:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_DROP_TOTAL_BYTES:
                        raise HTTPException(413, "Tamaño total arrastrado excesivo")
                    out.write(chunk)
            _register_selected_path(str(dest), registered)
    except Exception:
        shutil.rmtree(drop_dir, ignore_errors=True)
        raise
    return registered

@app.get("/api/channels")
async def get_channels_api(refresh: bool = False):
    """Devuelve la lista de canales configurados y el usuario del bot, sincronizando títulos en vivo si se solicita."""
    channels = load_channels()
    if refresh:
        updated = False
        for ch in channels:
            try:
                cid = int(ch["id"])
                live_info = await asyncio.to_thread(bot_api_get_chat, cid)
                new_title = live_info.get("title")
                if new_title and new_title != ch.get("title"):
                    ch["title"] = new_title
                    updated = True
                if "is_forum" in live_info:
                    ch["forum"] = bool(live_info["is_forum"])
            except Exception:
                pass
        if updated:
            save_channels(channels)

    return {
        "bot": bot_username,
        "channels": channels
    }


@app.get("/api/sidebar/order")
async def get_sidebar_order_api():
    """Devuelve la configuración actual de orden personalizado."""
    return {
        "ok": True,
        "order": load_sidebar_order()
    }


@app.post("/api/sidebar/order")
async def save_sidebar_order_api(request: Request):
    """Guarda la configuración de orden personalizado de canales y temas."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Formato JSON inválido")

    save_sidebar_order(body)
    log.info("Orden manual de canales y temas guardado.")
    return {"ok": True, "message": "Orden guardado correctamente"}


@app.post("/api/sidebar/order/reset")
async def reset_sidebar_order_api():
    """Restablece el orden de canales y temas al orden alfabético/natural por defecto."""
    clear_sidebar_order()
    log.info("Orden manual de canales y temas restablecido a valores por defecto.")
    return {"ok": True, "message": "Orden restablecido alfabéticamente"}


@app.get("/api/channels/known")
async def get_known_channels_api():
    """Devuelve la lista de canales conocidos para autocompletado en el buscador."""
    channels_cfg = {c["id"]: c for c in load_channels()}
    cache = load_cache()

    all_known = []
    seen_ids = set()

    for cid, c in channels_cfg.items():
        seen_ids.add(cid)
        all_known.append({
            "id": str(cid),
            "title": c.get("title", str(cid)),
            "forum": c.get("forum", False),
            "is_added": True,
            "visible": c.get("visible", True)
        })

    for key, data in cache.items():
        try:
            cid = int(key)
        except ValueError:
            continue
        if cid not in seen_ids:
            seen_ids.add(cid)
            title = data.get("title") or str(cid)
            forum = data.get("forum", False)
            all_known.append({
                "id": str(cid),
                "title": title,
                "forum": bool(forum),
                "is_added": False,
                "visible": False
            })

    # También incluir canales detectados recientemente vía Bot API si aún no estaban en lista
    try:
        detected = await asyncio.to_thread(bot_api_detect_chats)
        for d in detected:
            cid = int(d["id"])
            if cid not in seen_ids:
                seen_ids.add(cid)
                all_known.append({
                    "id": str(cid),
                    "title": d.get("title", str(cid)),
                    "forum": d.get("forum", False),
                    "is_added": False,
                    "visible": False,
                    "is_admin": d.get("is_admin", False)
                })
    except Exception:
        pass

    return {"channels": all_known}


@app.post("/api/channels/detect")
async def detect_channels_api():
    """Detecta canales donde el bot ha recibido mensajes o fue añadido recientemente."""
    detected = await asyncio.to_thread(bot_api_detect_chats)
    channels_cfg = set()
    for c in load_channels():
        try:
            channels_cfg.add(int(c["id"]))
        except (ValueError, TypeError, KeyError):
            pass

    for d in detected:
        try:
            cid = int(d["id"])
            d["is_added"] = cid in channels_cfg
        except (ValueError, TypeError):
            d["is_added"] = False
    return {"ok": True, "detected": detected}


@app.post("/api/channels/check")
async def check_channel_api(channelInput: str = Form(...)):
    """Verifica si el canal existe y comprueba si el bot es Administrador."""
    cid, title, forum = await resolve_channel_input(channelInput)
    is_admin, err_msg = await check_bot_admin_status(cid)
    bot_hint = f"@{bot_username}" if bot_username else "tu bot"
    return {
        "ok": is_admin,
        "channel": {
            "id": str(cid),
            "title": title,
            "forum": forum
        },
        "is_admin": is_admin,
        "bot_username": bot_username,
        "error": err_msg if not is_admin else None,
        "message": f"Canal verificado: el bot {bot_hint} es Administrador." if is_admin else err_msg
    }


async def _scan_added_channel(cid: int):
    """Escanea un canal recién añadido marcando actividad para /api/health."""
    active_channel_scans.add(cid)
    try:
        return await load_group(cid, rescan=True)
    finally:
        active_channel_scans.discard(cid)


@app.post("/api/channels/add")
async def add_channel_api(channelInput: str = Form(...)):
    """Añade un canal por enlace, username o ID tras validar permisos en Telegram."""
    cid, title, forum = await resolve_channel_input(channelInput)
    is_admin, err_msg = await check_bot_admin_status(cid)
    if not is_admin:
        bot_hint = f"@{bot_username}" if bot_username else "tu bot"
        raise HTTPException(400, err_msg or f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador.")

    channels = load_channels()
    for c in channels:
        if c["id"] == cid:
            if not c.get("visible", True):
                c["visible"] = True
                save_channels(channels)
                scan_task = spawn_task(_scan_added_channel(cid))
                try:
                    await asyncio.wait_for(asyncio.shield(scan_task), timeout=15.0)
                except asyncio.TimeoutError:
                    pass
                return {"ok": True, "channel": c, "message": f"Canal '{title}' reactivado correctamente."}
            return {"ok": False, "channel": c, "message": f"El canal '{title}' ya está en tu lista."}

    new_channel = {
        "id": cid,
        "title": title,
        "forum": forum,
        "visible": True,
        "added_at": int(time.time())
    }
    channels.append(new_channel)
    save_channels(channels)
    order_cfg = load_sidebar_order()
    if order_cfg.get("channels"):
        order_cfg["channels"] = [str(c["id"]) for c in sorted(channels, key=lambda x: natural_sort_key(x.get("title", "")))]
        save_sidebar_order(order_cfg)
    scan_task = spawn_task(_scan_added_channel(cid))
    try:
        await asyncio.wait_for(asyncio.shield(scan_task), timeout=15.0)
    except asyncio.TimeoutError:
        pass
    log.info("Canal añadido: %s (id=%s, foro=%s)", title, cid, forum)
    return {"ok": True, "channel": new_channel, "message": f"Canal '{title}' añadido con éxito."}


@app.post("/api/channels/toggle")
async def toggle_channel_api(channelId: str = Form(...)):
    """Activa o desactiva la visibilidad de un canal."""
    try:
        cid = int(channelId)
    except ValueError:
        raise HTTPException(400, "ID de canal no válido")

    channels = load_channels()
    target = None
    for c in channels:
        if c["id"] == cid:
            target = c
            c["visible"] = not c.get("visible", True)
            break

    if not target:
        raise HTTPException(404, "Canal no encontrado")

    save_channels(channels)
    return {"ok": True, "channel": target}


@app.post("/api/channels/delete")
async def delete_channel_api(channelId: str = Form(...), purgeCache: bool = Form(False)):
    """Elimina un canal de la configuración."""
    try:
        cid = int(channelId)
    except ValueError:
        raise HTTPException(400, "ID de canal no válido")

    channels = load_channels()
    initial_len = len(channels)
    channels = [c for c in channels if c["id"] != cid]
    if len(channels) == initial_len:
        raise HTTPException(404, "Canal no encontrado")

    save_channels(channels)

    if purgeCache:
        cache = load_cache()
        if str(cid) in cache:
            del cache[str(cid)]
            save_cache(cache)

    log.info("Canal eliminado: id=%s (purge_cache=%s)", cid, purgeCache)
    return {"ok": True, "deleted_id": cid}


# ---------------------------------------------------------------------------
# RUTAS DE COPIA EN LA NUBE (TELEGRAM CLOUD CACHE) Y REESCANEO
# ---------------------------------------------------------------------------
@app.get("/api/cloud_cache/status")
async def cloud_cache_status_api():
    """Devuelve el estado de la sincronización silenciosa en la nube con el bot."""
    cfg = load_app_config()
    owner_chat_id = cfg.get("owner_chat_id")
    local_mtime = CACHE_FILE.stat().st_mtime if CACHE_FILE.is_file() else None
    cache = load_cache()
    return {
        "ok": True,
        "bot_configured": bool(client and client.is_connected() and bot_username),
        "bot_username": bot_username,
        "linked": bool(owner_chat_id),
        "pairing_pending": bool(cfg.get("owner_pairing")),
        "owner_chat_id": owner_chat_id,
        "owner_username": cfg.get("owner_username", ""),
        "owner_first_name": cfg.get("owner_first_name", ""),
        "local_cache_exists": CACHE_FILE.is_file(),
        "local_cache_size": CACHE_FILE.stat().st_size if CACHE_FILE.is_file() else 0,
        "local_cache_mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(local_mtime)) if local_mtime else None,
        "last_backup_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(cfg["last_cloud_backup_time"])) if cfg.get("last_cloud_backup_time") else None,
        "channels_count": len(cache),
        "videos_count": sum(len(e.get("videos", {})) for e in cache.values())
    }


@app.post("/api/cloud_cache/pairing_code")
async def cloud_cache_pairing_code_api():
    """Genera un código de emparejamiento de un solo uso (solo interfaz local)."""
    cfg = load_app_config()
    if cfg.get("owner_chat_id"):
        raise HTTPException(409, "Ya hay un chat propietario vinculado. Restablécelo primero si quieres vincular otro.")
    code, record = generate_pairing_code()
    cfg["owner_pairing"] = record
    save_app_config(cfg)
    log.info("[PAIRING] Código de emparejamiento generado desde la interfaz local")
    return {"ok": True, "code": code, "expires_in": int(record["expires_at"] - time.time())}


@app.post("/api/cloud_cache/reset_owner")
async def cloud_cache_reset_owner_api():
    """Desvincula el propietario (solo desde la interfaz local autenticada)."""
    cfg = load_app_config()
    for key in ("owner_chat_id", "owner_username", "owner_first_name", "owner_pairing"):
        cfg.pop(key, None)
    save_app_config(cfg)
    log.warning("[PAIRING] Propietario desvinculado desde la interfaz local")
    return {"ok": True, "message": "Chat propietario desvinculado. Genera un código nuevo para vincular otro."}


@app.post("/api/cloud_cache/backup")
async def cloud_cache_backup_api():
    """Fuerza la subida de una copia de respaldo a Telegram Cloud de forma silenciosa."""
    res = await push_cloud_cache_backup(manual=True)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "Error al subir copia de respaldo"))
    return res


@app.post("/api/cloud_cache/restore")
async def cloud_cache_restore_api(confirm: Optional[str] = Form(None)):
    """Restaura la copia cloud solo con confirmación explícita local."""
    if str(confirm).lower() not in ("true", "1", "yes"):
        raise HTTPException(
            409, "La restauración reemplaza la caché local (con backup previo). "
                 "Confírmala desde la interfaz para continuar.")
    res = await restore_cloud_cache_backup(manual=True, confirmed=True)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", res.get("message", "Error al restaurar copia")))
    spawn_task(run_refresh(rescan=False))
    return res


@app.post("/api/security/rotate_api_token")
async def rotate_api_token_api():
    """Rota el token de la API local y emite la cookie nueva en la respuesta."""
    global API_TOKEN
    new_token = secrets.token_urlsafe(32)
    write_private_text(DATA_DIR / ".api_token", new_token)
    _remember_secrets(API_TOKEN)
    API_TOKEN = new_token
    _remember_secrets(API_TOKEN)
    log.warning("[SEGURIDAD] Token de API local rotado desde la interfaz")
    response = JSONResponse({
        "ok": True,
        "message": "Token de API rotado. Las sesiones anteriores quedan invalidadas."})
    response.headers.append(
        "set-cookie",
        f"{SESSION_COOKIE}={API_TOKEN}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000")
    return response


@app.post("/api/channels/rescan")
async def rescan_channels_api():
    """Fuerza un reescaneo profundo y completo de todos los canales de Telegram."""
    spawn_task(run_refresh(rescan=True))
    return {"ok": True, "message": "Reescaneo profundo iniciado"}


async def _create_single_topic(chat: int, name: str, existing_names: Optional[set] = None) -> dict:
    """Crea un único tema en un grupo-foro de Telegram, manejando duplicados y 429 retry_after."""
    known = existing_names if existing_names is not None else {v.lower() for v in read_cached(str(chat))[0].values()}
    if name.lower() in known:
        return {"success": False, "reason": "duplicate"}

    result = {}
    for attempt in range(3):
        try:
            result = await asyncio.to_thread(_bot_api_create_topic, chat, name)
        except Exception as e:
            log.error("Error al crear el tema: %s", public_error(e))
            raise HTTPException(500, public_error(e))

        if result.get("ok"):
            topic_id = result["result"]["message_thread_id"]
            log.info("Tema creado: id=%s nombre=%s", topic_id, name)
            cache_add_topic(chat, topic_id, name)
            if existing_names is not None:
                existing_names.add(name.lower())
            return {"success": True, "topic": {"id": str(topic_id), "nombre": name}}

        if result.get("error_code") == 429 and attempt < 2:
            retry_after = float((result.get("parameters") or {}).get("retry_after", 2))
            wait_s = min(max(retry_after, 0.5) + 0.5, 30.0)
            log.warning("Telegram 429 al crear tema '%s'; esperando %.1fs...", name, wait_s)
            await asyncio.sleep(wait_s)
            continue
        break

    reason = result.get("description", "Error desconocido")
    log.warning("No se pudo crear el tema en Telegram: %s", reason)
    return {"success": False, "reason": reason}


@app.post("/api/create_topic")
async def create_topic(categoryId: str = Form(...), topicName: str = Form(...)):
    chat = validate_chat(categoryId)
    name = re.sub(r"[\x00-\x1f\x7f]", "", topicName or "").strip()
    if not name or len(name) > 128:
        raise HTTPException(400, "El nombre del tema debe tener entre 1 y 128 caracteres")

    try:
        entity = await client.get_entity(chat)
    except Exception as e:
        raise HTTPException(500, public_error(e))
    if not getattr(entity, "forum", False):
        raise HTTPException(400, "Este canal no tiene temas")

    return await _create_single_topic(chat, name)


@app.post("/api/create_topics_batch")
async def create_topics_batch(
    categoryId: str = Form(...),
    seriesName: str = Form(...),
    totalSeasons: int = Form(...),
):
    """Crea temas desde Temporada 1 hasta totalSeasons para una serie en un grupo-foro."""
    chat = validate_chat(categoryId)
    clean_series = re.sub(r"[\x00-\x1f\x7f]", "", seriesName or "").strip()
    if not clean_series or len(clean_series) > 108:
        raise HTTPException(400, "El nombre de la serie debe tener entre 1 y 108 caracteres")
    if totalSeasons < 1 or totalSeasons > 100:
        raise HTTPException(400, "El total de temporadas debe estar entre 1 y 100")

    try:
        entity = await client.get_entity(chat)
    except Exception as e:
        raise HTTPException(500, public_error(e))
    if not getattr(entity, "forum", False):
        raise HTTPException(400, "Este canal no tiene temas")

    existing_names = {v.lower() for v in read_cached(str(chat))[0].values()}
    created = []
    skipped = []
    errors_list = []

    for season in range(1, totalSeasons + 1):
        topic_name = f"{clean_series} - Temporada {season}"
        res = await _create_single_topic(chat, topic_name, existing_names=existing_names)
        if res.get("success"):
            created.append(res["topic"])
            if season < totalSeasons:
                await asyncio.sleep(0.35)
        elif res.get("reason") == "duplicate":
            skipped.append(topic_name)
        else:
            errors_list.append({"name": topic_name, "reason": res.get("reason", "Error desconocido")})

    return {
        "success": bool(created or skipped),
        "created": created,
        "skipped": skipped,
        "errors": errors_list,
    }


def _bot_api_create_topic(chat_id: int, name: str) -> dict:
    """Llamada HTTP bloqueante a la Bot API (se ejecuta en un hilo, no en el event loop)."""
    token = _bot_api_token()
    if not token:
        return {"ok": False, "description": "Token de bot no configurado"}
    url = f"https://api.telegram.org/bot{token}/createForumTopic"
    req = urllib.request.Request(
        url, data=json.dumps({"chat_id": chat_id, "name": name}).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"ok": False, "description": f"HTTP {e.code}"}


@app.get("/api/progress/{key}")
async def get_progress(key: str):
    entry = progress.get(key)
    if not entry:
        return {"percent": 0, "status": "Pendiente...", "eta": None, "speed": None}
    status = entry.get("status", "")
    tracker = trackers.get(key)
    eta = tracker.eta() if (tracker and status == "Subiendo a Telegram") else None
    speed = tracker.speed() if (tracker and status == "Subiendo a Telegram") else None
    return {"percent": entry.get("percent", 0), "status": status, "eta": eta, "speed": speed}


@app.get("/api/progress/stream/{key}")
async def stream_progress(key: str, request: Request):
    """Emite eventos SSE con el progreso en tiempo real de una subida específica."""
    async def event_generator():
        idle_cycles = 0
        try:
            while True:
                if await request.is_disconnected():
                    break

                entry = progress.get(key)
                if not entry:
                    payload = {"percent": 0, "status": "Pendiente...", "eta": None, "speed": None}
                else:
                    status = entry.get("status", "")
                    tracker = trackers.get(key)
                    is_uploading = (status == "Subiendo a Telegram")
                    eta = tracker.eta() if (tracker and is_uploading) else None
                    speed = tracker.speed() if (tracker and is_uploading) else None
                    payload = {
                        "percent": entry.get("percent", 0),
                        "status": status,
                        "eta": eta,
                        "speed": speed,
                    }

                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

                st = payload.get("status", "")
                is_terminal = (
                    st in ("Completado", "Cancelado")
                    or st.startswith("Error:")
                    or (key not in active_uploads and payload.get("percent") == 100)
                )
                if is_terminal:
                    idle_cycles += 1
                    if idle_cycles >= 2:
                        break

                await asyncio.sleep(0.35)
        except asyncio.CancelledError:
            pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@app.post("/api/upload")
async def upload_selected(
    fileId: str = Form(...),
    transformedName: str = Form(...),
    originalName: str = Form(None),
    chatId: str = Form(...),
    topicId: str = Form(None),
):
    """Sube un archivo elegido con el selector nativo: lee directamente de disco o extrae la parte con FFmpeg."""
    info = selected_files.get(fileId)
    if not info:
        raise HTTPException(404, "Archivo no seleccionado o ya subido: vuelve a seleccionarlo")
    if not os.path.isfile(info["path"]):
        raise HTTPException(404, "El archivo original ya no existe en el disco")
    key = validate_key(fileId)
    if key in cancelled_uploads:
        cancelled_uploads.discard(key)
        update_progress(key, percent=0, status="Cancelado")
        raise HTTPException(409, "Cancelado")

    if fileId in reserved_file_ids:
        raise HTTPException(409, "Este archivo ya se está subiendo")
    reserved_file_ids.add(fileId)
    try:
        return await _upload_selected_reserved(
            fileId, transformedName, originalName, chatId, topicId, info)
    finally:
        reserved_file_ids.discard(fileId)


async def _upload_selected_reserved(fileId, transformedName, originalName,
                                    chatId, topicId, info):
    key = validate_key(fileId)
    chat, topic = validate_target(chatId, topicId)
    name = sanitize_name(transformedName)
    orig_name = (info.get("name") if info else None) or originalName

    upload_path = info["path"]
    is_part = info.get("is_part", False)
    temp_part_file = None
    part_meta = None

    curr_task = asyncio.current_task()
    active_uploads[key] = curr_task

    try:
        if is_part:
            temp_part_file = TEMP_DIR / f"{fileId}.tmp"
            part_idx = info.get("part_index", 1)
            total_parts = info.get("total_parts", 1)
            start_byte = info.get("start_byte", 0)
            length_bytes = info.get("length_bytes", 0)
            log.info("[Split] Extrayendo parte binaria %d/%d de '%s' (%.1f MB) -> %s...",
                     part_idx, total_parts, info.get("name", ""), length_bytes / (1024 * 1024), name)
            progress[key] = {
                "percent": 0,
                "status": f"Preparando parte {part_idx}/{total_parts}...",
                "ts": time.time()
            }
            try:
                ensure_free_space(TEMP_DIR, length_bytes)
                await await_thread_cancellable(
                    extract_binary_part,
                    info["path"],
                    str(temp_part_file),
                    start_byte,
                    length_bytes,
                    cancel_check=lambda: key in cancelled_uploads
                )
            except (asyncio.CancelledError, InterruptedError):
                log.info("[CANCELADO durante preparación] '%s'", name)
                update_progress(key, percent=0, status="Cancelado")
                raise HTTPException(409, "Cancelado")
            except Exception as e:
                log.error("Error al extraer parte binaria: %s", public_error(e), exc_info=True)
                if temp_part_file and temp_part_file.is_file():
                    try: temp_part_file.unlink()
                    except Exception: pass
                raise HTTPException(500, f"Error al dividir archivo por bytes: {public_error(e)}")

            if key in cancelled_uploads:
                log.info("[CANCELADO tras extracción] '%s'", name)
                update_progress(key, percent=0, status="Cancelado")
                raise HTTPException(409, "Cancelado")

            upload_path = str(temp_part_file)

            # Manifiesto multipart: se calcula una vez por grupo de selección
            # (hash total + por parte) y la parte extraída se verifica contra él.
            group_key = info.get("group_key") or fileId
            manifest = split_manifests.get(group_key)
            if manifest is None:
                update_progress(key, status="Calculando manifiesto de integridad (SHA-256)...")
                manifest = await asyncio.to_thread(
                    compute_split_manifest, info["path"], SPLIT_THRESHOLD_BYTES)
                if len(manifest) != total_parts:
                    raise HTTPException(
                        409, "El archivo cambió desde que se seleccionó: vuelve a seleccionarlo")
                split_manifests[group_key] = manifest
            part_meta = manifest[part_idx - 1]
            if part_meta.size != length_bytes:
                raise HTTPException(
                    409, "El archivo cambió desde que se seleccionó: vuelve a seleccionarlo")
            try:
                await asyncio.to_thread(verify_part_file, upload_path, part_meta)
            except MultipartError as e:
                raise HTTPException(500, f"Verificación de integridad fallida: {e}")
            log.info("[Split] Parte %d/%d verificada (SHA-256) del archivo %s",
                     part_idx, total_parts, part_meta.file_uuid[:8])

        size = os.path.getsize(upload_path)
        return await start_and_wait(key, upload_path, size, name, chat, topic, file_id=fileId, original_name=orig_name, meta=part_meta)
    except asyncio.CancelledError:
        update_progress(key, percent=0, status="Cancelado")
        log.info("[CANCELADO] '%s'", name)
        raise HTTPException(409, "Cancelado")
    finally:
        active_uploads.pop(key, None)
        cancelled_uploads.discard(key)
        if temp_part_file and temp_part_file.is_file():
            if _safe_unlink(temp_part_file):
                log.info("Fragmento temporal eliminado tras la subida o cancelación: %s", temp_part_file.name)
            else:
                log.warning("No se pudo eliminar el fragmento temporal (se limpiará al reiniciar): %s", temp_part_file.name)


@app.post("/api/cancel")
async def cancel_uploads(keys: str = Form("")):
    cancelled = []
    for key in [k for k in keys.split(",") if k]:
        cancelled_uploads.add(key)
        update_progress(key, percent=0, status="Cancelado")
        task = active_uploads.get(key)
        if task and not task.done():
            task.cancel()
            cancelled.append(key)
    return {"cancelled": cancelled}


# ---------------------------------------------------------------------------
# SELECTOR NATIVO DE CARPETA (para guardar descargas)
# ---------------------------------------------------------------------------
FOLDER_DIALOG_SCRIPT = r'''
import sys
import tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
folder = filedialog.askdirectory(parent=root, title="Selecciona la carpeta donde guardar los vídeos")
root.destroy()
sys.stdout.write(folder or "")
'''


def _run_folder_dialog() -> str:
    proc = subprocess.run(
        [sys.executable, "-c", FOLDER_DIALOG_SCRIPT], capture_output=True, text=True, timeout=900,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "El selector de carpetas terminó con error")
    return (proc.stdout or "").strip()


# ---------------------------------------------------------------------------
# UTILIDADES Y MOTOR DE DESCARGA
# ---------------------------------------------------------------------------
def get_multipart_base(name: str) -> Optional[str]:
    """
    Si el nombre corresponde a un corte binario (ej. 'Serie 1x01.mp4.001' o 'Peli.mp4.002'),
    devuelve el nombre unificado base sin el sufijo de parte (ej. 'Serie 1x01.mp4').
    """
    m = re.match(r"^(.*?\.(?:mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts))\.\d{3,4}$", name, re.IGNORECASE)
    if m:
        return m.group(1)
    m2 = re.match(r"^(.*?)\.\d{3,4}$", name)
    if m2:
        return m2.group(1)
    return None


def detect_container_format(file_path: str) -> Optional[str]:
    """Detecta la extensión real del contenedor de vídeo analizando los magic bytes de cabecera."""
    try:
        with open(file_path, "rb") as f:
            header = f.read(16384)
        if len(header) < 12:
            return None
        # EBML (Matroska / WebM)
        if header.startswith(b"\x1a\x45\xdf\xa3"):
            if b"webm" in header[:64].lower():
                return ".webm"
            return ".mkv"
        # AVI (RIFF .... AVI )
        if header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"AVI ":
            return ".avi"
        # MP4 / QuickTime MOV / M4V
        if b"ftyp" in header[:32]:
            idx = header.find(b"ftyp")
            brand = header[idx+4:idx+8]
            if brand in (b"qt  ", b"moov"):
                return ".mov"
            return ".mp4"
        # FLV
        if header.startswith(b"FLV"):
            return ".flv"
        # WMV / ASF
        if header.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"):
            return ".wmv"
        # MPEG-TS (sync byte 0x47 con periodicidad de 188 o 204 bytes)
        if header[0] == 0x47 and len(header) >= 376 and header[188] == 0x47:
            return ".ts"
        # MPEG-1 / MPEG-2 Program Stream (.mpg / .mpeg)
        if header.startswith(b"\x00\x00\x01\xba"):
            return ".mpg"
    except Exception as e:
        log.warning("No se pudo inspeccionar cabecera binaria de '%s': %s", file_path, e)
    return None


def extract_original_meta(msg) -> Optional[str]:
    """Extrae el nombre original guardado en el caption de Telegram si existe ([orig:...])."""
    caption = (getattr(msg, "message", "") or "").strip()
    m = re.search(r"\[orig:(.*?)\]", caption)
    if m:
        return m.group(1).strip()
    return None


def resolve_final_name(msg, current_name: str, file_path: str) -> str:
    """
    Restaura el nombre o la extensión original si difiere:
    1) De los metadatos [orig:...] guardados en Telegram (para archivos subidos con esta versión).
    2) De la inspección de cabecera binaria (para archivos existentes o sin etiqueta).
    3) Del nombre de archivo adjunto en Telegram (DocumentAttributeFilename).
    4) Si no tiene ninguna extensión previa, asigna '.mkv' por defecto.
    """
    target_ext = None
    orig_meta = extract_original_meta(msg) if msg else None
    if orig_meta:
        _, ext = os.path.splitext(orig_meta)
        if ext and ext.lower() in ALLOWED_DOWNLOAD_EXTENSIONS:
            target_ext = ext.lower()
            add_download_log(f"Formato reconocido por metadatos de Telegram: {target_ext}", "info")
        elif ext:
            add_download_log(f"Extensión de metadatos no permitida, se ignora: {ext.lower()}", "warning")

    if not target_ext:
        detected = detect_container_format(file_path)
        if detected:
            target_ext = detected.lower()
            add_download_log(f"Formato detectado por firma binaria (Magic Bytes): {target_ext}", "info")

    if not target_ext and msg:
        doc = getattr(msg, "document", None)
        for attr in (getattr(doc, "attributes", []) or []):
            if isinstance(attr, types.DocumentAttributeFilename) and attr.file_name:
                _, ext = os.path.splitext(attr.file_name)
                if ext and ext.lower() in ALLOWED_DOWNLOAD_EXTENSIONS:
                    target_ext = ext.lower()
                    add_download_log(f"Formato obtenido del nombre adjunto en Telegram: {target_ext}", "info")
                    break

    base, cur_ext = os.path.splitext(current_name)
    if not target_ext and not cur_ext:
        target_ext = ".mkv"
        add_download_log(f"Sin extensión previa ni formato detectado; asignando extensión por defecto: {target_ext}", "info")

    if target_ext:
        if cur_ext.lower() != target_ext:
            restored = f"{base}{target_ext}" if cur_ext else f"{current_name}{target_ext}"
            add_download_log(f"Restaurando formato original: '{current_name}' -> '{restored}'", "info")
            return sanitize_download_name(restored, fallback_ext=target_ext)

    return sanitize_download_name(current_name, fallback_ext=target_ext or ".bin")


def _validate_parts_integrity(parts, label: str):
    """
    Si alguna parte trae manifiesto, todas deben traerlo y el conjunto debe
    estar completo y sin duplicados. Devuelve (metas|None, 'verified'|'unverified').
    """
    metas = [part[3] if len(part) > 3 else None for part in parts]
    if not any(metas):
        if len(parts) > 1:
            log.warning("[INTEGRIDAD] '%s' es un fragmentado antiguo sin manifiesto: "
                        "se procesa SIN VERIFICAR", label)
        return None, "unverified"
    if not all(metas):
        missing = [parts[i][1] for i, m in enumerate(metas) if m is None]
        raise MultipartError(
            f"Conjunto multipart incompleto de '{label}': faltan manifiestos en "
            f"{', '.join(missing)}; no se procesa para no mezclar versiones")
    ordered = validate_part_set(metas)
    # ordenar las partes según el índice del manifiesto
    parts_sorted = [part for _, part in sorted(zip(metas, parts), key=lambda x: x[0].index)]
    parts[:] = parts_sorted
    return ordered, "verified"


async def run_download_task(chat_id: int, items_to_download: list, default_dest_dir: Optional[Path] = None):
    global download_tracker, active_download_task
    started_total = time.monotonic()
    total_items = len(items_to_download)
    add_download_log(f"[INICIO DESCARGA] {total_items} elemento(s)", "info")
    download_state["active"] = True
    download_state["error"] = None
    download_state["total_files"] = total_items

    try:
        for item_idx, item in enumerate(items_to_download, 1):
            download_state["file_index"] = item_idx
            target_name = item["final_name"]
            parts = item["parts"]
            num_parts = len(parts)

            item_dest_dir = Path(item.get("dest_dir") or default_dest_dir)
            dest_dir = item_dest_dir
            download_state["dest_dir"] = str(dest_dir)
            remember_download_dir(dest_dir)

            item_chat_id = item.get("chat_id", chat_id)
            entity = await client.get_entity(item_chat_id)

            curr_queue_item = None
            if item_idx - 1 < len(download_state.get("queue", [])):
                curr_queue_item = download_state["queue"][item_idx - 1]
                curr_queue_item["status"] = "Descargando"
                curr_queue_item["current_part"] = 1
                curr_queue_item["percent"] = 0
                curr_queue_item["dest"] = str(dest_dir)

            part_suffix = f" ({num_parts} partes binarias)" if num_parts > 1 else ""
            add_download_log(f"[{item_idx}/{total_items}] Preparando descarga: '{target_name}'{part_suffix} -> '{dest_dir}'", "info")

            downloaded_temp_files = []
            first_msg = None

            try:
                part_metas, integrity = _validate_parts_integrity(parts, target_name)
                num_parts = len(parts)
                if curr_queue_item:
                    curr_queue_item["integrity"] = integrity
                if integrity == "unverified" and num_parts > 1:
                    add_download_log(
                        f"'{target_name}' es un fragmentado antiguo sin manifiesto: "
                        "descarga SIN VERIFICAR", "warning")
                for p_idx, part_info in enumerate(parts, 1):
                    mid = part_info[0]
                    pname = part_info[1]
                    msg = await client.get_messages(entity, ids=mid)
                    if not msg or not getattr(msg, "media", None):
                        raise RuntimeError(f"No se encontró el mensaje #{mid} ({pname}) en Telegram")

                    if first_msg is None:
                        first_msg = msg

                    msg_sz = video_size(msg)
                    if msg_sz > 0:
                        try:
                            update_cache_entry(str(item_chat_id), lambda e: (
                                e.get("videos", {}).get(str(mid)) and len(e["videos"][str(mid)]) >= 2 and (
                                    e["videos"][str(mid)].__setitem__(2, msg_sz) if len(e["videos"][str(mid)]) > 2 else e["videos"][str(mid)].append(msg_sz)
                                )
                            ))
                        except Exception:
                            pass

                    if curr_queue_item and (not curr_queue_item.get("size") or curr_queue_item.get("size") == 0):
                        total_parts_sz = sum(p[2] if len(p) > 2 and p[2] > 0 else (msg_sz if p[0] == mid else 0) for p in parts)
                        curr_queue_item["size"] = total_parts_sz or msg_sz

                    parts_dir = dest_dir / ".televault-parts"
                    parts_dir.mkdir(parents=True, exist_ok=True)
                    temp_part = parts_dir / f"{item_chat_id}_{mid}.part"
                    downloaded_temp_files.append(temp_part)
                    expected_size = (part_metas[p_idx - 1].size if part_metas
                                     else (part_info[2] if len(part_info) > 2 else 0))
                    if temp_part.is_file() and expected_size and temp_part.stat().st_size == expected_size:
                        if part_metas:
                            try:
                                await asyncio.to_thread(verify_part_file, str(temp_part), part_metas[p_idx - 1])
                            except Exception:
                                temp_part.unlink(missing_ok=True)
                            else:
                                add_download_log(f"Parte {p_idx}/{num_parts} ya descargada y verificada, se reutiliza", "success")
                                continue
                        else:
                            add_download_log(f"Parte {p_idx}/{num_parts} ya descargada (sin verificar), se reutiliza", "warning")
                            continue
                    ensure_free_space(dest_dir, expected_size or msg_sz or 0)

                    download_tracker = SpeedTracker()
                    last_logged = [-10]
                    part_start = time.monotonic()

                    if curr_queue_item:
                        curr_queue_item["current_part"] = p_idx

                    def on_progress(current, total):
                        pct = int(current * 100 / total) if total else 0
                        spd = None
                        eta = None
                        if download_tracker:
                            download_tracker.add(current, total)
                            eta = download_tracker.eta()
                            spd = download_tracker.speed()

                        download_state["percent"] = pct
                        download_state["eta"] = eta
                        download_state["speed"] = spd

                        part_info = f" (Parte {p_idx}/{num_parts})" if num_parts > 1 else ""
                        status_str = f"Descargando{part_info}: {pct}%"
                        if spd:
                            status_str += f" · {spd / 1e6:.1f} MB/s"
                        if eta is not None:
                            status_str += f" · quedan {eta}s"
                        download_state["status"] = status_str
                        download_state["current_file"] = f"{target_name}{part_info}"

                        if curr_queue_item:
                            curr_queue_item["percent"] = pct
                            curr_queue_item["speed"] = spd
                            curr_queue_item["eta"] = eta
                            curr_queue_item["status"] = status_str

                        if pct - last_logged[0] >= 10 or pct == 100:
                            last_logged[0] = pct
                            log.info("Descargando '%s'%s: %s%% (%s / %s bytes)", target_name, part_info, pct, current, total)

                    add_download_log(f"Descargando parte {p_idx}/{num_parts}: '{pname}'...", "info")
                    await client.download_media(msg, file=str(temp_part), progress_callback=on_progress)
                    part_elapsed = max(time.monotonic() - part_start, 0.001)
                    part_size = temp_part.stat().st_size
                    speed_mb = part_size / part_elapsed / 1e6
                    add_download_log(f"Completada parte {p_idx}/{num_parts}: '{pname}' en {part_elapsed:.0f}s ({speed_mb:.1f} MB/s)", "info")
                    if part_metas:
                        await asyncio.to_thread(
                            verify_part_file, str(temp_part), part_metas[p_idx - 1])
                        add_download_log(
                            f"Parte {p_idx}/{num_parts} verificada (SHA-256)", "success")

                # Unión de partes si fue fraccionado
                if num_parts > 1:
                    download_state["status"] = f"Uniendo {num_parts} partes binarias..."
                    if curr_queue_item:
                        curr_queue_item["status"] = f"Uniendo {num_parts} partes..."
                    add_download_log(f"Uniendo {num_parts} partes binarias en un único archivo...", "info")
                    part_files = list(downloaded_temp_files)
                    merged_tmp = dest_dir / f".tmp_merged_{uuid.uuid4().hex[:8]}.tmp"
                    # Registrar merged_tmp ANTES de abrirlo para garantizar limpieza si se cancela o falla
                    downloaded_temp_files.append(merged_tmp)
                    if part_metas:
                        # Unión verificada: cada parte y el SHA-256 total
                        await asyncio.to_thread(
                            join_parts, [str(x) for x in part_files],
                            part_metas, str(merged_tmp))
                        add_download_log(
                            "Archivo unido y verificado (SHA-256 total correcto)", "success")
                        for pth in part_files:
                            if _safe_unlink(pth) and pth in downloaded_temp_files:
                                downloaded_temp_files.remove(pth)
                    else:
                        def _join_unverified():
                            with open(merged_tmp, "wb") as f_out:
                                for pth in part_files:
                                    with open(pth, "rb") as f_in:
                                        shutil.copyfileobj(f_in, f_out, length=16*1024*1024)
                        await asyncio.to_thread(_join_unverified)
                        for pth in part_files:
                            if _safe_unlink(pth) and pth in downloaded_temp_files:
                                downloaded_temp_files.remove(pth)
                    assembly_file = merged_tmp
                else:
                    assembly_file = downloaded_temp_files[0]

                # Restaurar formato original si difiere
                final_name = resolve_final_name(first_msg, target_name, str(assembly_file))
                final_dest_path = safe_destination(dest_dir, final_name)
                final_name = final_dest_path.name

                if final_dest_path.exists():
                    base_stem, ext = os.path.splitext(final_name)
                    counter = 1
                    while final_dest_path.exists():
                        final_dest_path = safe_destination(dest_dir, f"{base_stem} ({counter}){ext}")
                        counter += 1
                    final_name = final_dest_path.name

                assembly_file.replace(final_dest_path)
                downloaded_temp_files.clear()
                try:
                    (dest_dir / ".televault-parts").rmdir()
                except Exception:
                    pass

                if curr_queue_item:
                    curr_queue_item["name"] = final_name
                    curr_queue_item["status"] = "Finalizado OK"
                    curr_queue_item["percent"] = 100
                    curr_queue_item["speed"] = None
                    curr_queue_item["eta"] = None

                add_download_log(f"[ÉXITO] Guardado archivo completo: '{final_name}'", "success")

            except (asyncio.CancelledError, Exception) as e:
                for p in list(downloaded_temp_files):
                    if isinstance(p, Path) and p.is_file() and ".tmp_merged_" in p.name:
                        _safe_unlink(p)
                downloaded_temp_files.clear()
                if isinstance(e, asyncio.CancelledError):
                    raise
                if curr_queue_item:
                    curr_queue_item["status"] = "Error"
                    curr_queue_item["error"] = str(e)
                add_download_log(f"Error descargando '{target_name}': {public_error(e)}", "error")

        total_elapsed = max(time.monotonic() - started_total, 0.001)
        has_errors = any(it.get("status") == "Error" for it in download_state.get("queue", []))
        if has_errors:
            download_state["status"] = "Finalizado con errores"
            add_download_log(f"[FIN] Descargas finalizadas con errores en {total_elapsed:.0f}s.", "warning")
        else:
            download_state["status"] = "Finalizado OK"
            add_download_log(f"[FIN] Todas las descargas finalizadas con éxito en {total_elapsed:.0f}s.", "success")
        download_state["percent"] = 100
        download_state["speed"] = None
        download_state["eta"] = None

    except asyncio.CancelledError:
        add_download_log("Descarga cancelada.", "warning")
        download_state["status"] = "Cancelado"
        download_state["speed"] = None
        download_state["eta"] = None
        for it in download_state.get("queue", []):
            if it.get("status") not in ("Finalizado OK", "Completado", "Error"):
                it["status"] = "Cancelado"
    except Exception as e:
        err_msg = public_error(e)
        add_download_log(f"Error en la descarga: {err_msg}", "error")
        download_state["status"] = f"Error: {err_msg}"
        download_state["error"] = err_msg
        download_state["speed"] = None
        download_state["eta"] = None
        for it in download_state.get("queue", []):
            if it.get("status") not in ("Finalizado OK", "Completado", "Error"):
                it["status"] = "Error"
                it["error"] = err_msg
    finally:
        download_state["active"] = False
        active_download_task = None


@app.post("/api/select_folder")
async def select_folder():
    """Abre el selector nativo de carpetas de Windows para elegir dónde guardar los vídeos."""
    if dialog_lock.locked():
        raise HTTPException(409, "Ya hay un selector abierto")
    async with dialog_lock:
        try:
            folder = await asyncio.to_thread(_run_folder_dialog)
        except Exception as e:
            log.error("Selector de carpetas: %s", public_error(e))
            raise HTTPException(500, "No se pudo abrir el selector de carpetas")
    return {"folder": folder or ""}


@app.post("/api/audit/select_folder")
async def audit_select_folder():
    """Abre el selector nativo de carpetas de Windows para elegir la carpeta a auditar."""
    if dialog_lock.locked():
        raise HTTPException(409, "Ya hay un selector abierto")
    async with dialog_lock:
        try:
            folder = await asyncio.to_thread(_run_folder_dialog)
        except Exception as e:
            log.error("Selector de carpetas para auditoría: %s", public_error(e))
            raise HTTPException(500, "No se pudo abrir el selector de carpetas")
    return {"ok": True, "folder": folder or ""}


@app.post("/api/audit/scan")
async def audit_scan(request: Request):
    """Escanea la carpeta local y devuelve el informe de auditoría frente a Telegram."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "JSON inválido")

    folder = body.get("folder")
    if not folder or not os.path.isdir(folder):
        raise HTTPException(400, f"La carpeta '{folder}' no es válida o no existe.")

    recursive = bool(body.get("recursive", True))
    sequential_per_season = bool(body.get("sequential_per_season", False))
    try:
        report = await asyncio.to_thread(
            audit_local_folder,
            folder,
            recursive,
            load_cache(),
            load_channels(),
            sequential_per_season
        )
        return {"ok": True, "report": report}
    except Exception as e:
        log.error("Error al auditar carpeta %s: %s", folder, e, exc_info=True)
        raise HTTPException(500, f"Error durante el análisis: {public_error(e)}")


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


@app.post("/api/audit/start")
async def audit_start(request: Request):
    """Inicia la auditoría de carpeta local en segundo plano con progreso en tiempo real."""
    global active_audit_task
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "JSON inválido")

    folder = body.get("folder")
    if not folder or not os.path.isdir(folder):
        raise HTTPException(400, f"La carpeta '{folder}' no es válida o no existe.")

    if active_audit_task and not active_audit_task.done():
        raise HTTPException(409, "Ya hay una auditoría en curso")

    recursive = bool(body.get("recursive", True))
    sequential_per_season = bool(body.get("sequential_per_season", False))

    audit_state.update({
        "active": True,
        "cancelled": False,
        "phase": "scanning",
        "current_folder": os.path.basename(folder) or folder,
        "current_file": "",
        "folders_scanned": 0,
        "files_found": 0,
        "processed": 0,
        "total": 0,
        "percent": 0,
        "started_at": time.monotonic(),
        "elapsed": 0.0,
        "report": None,
        "error": None
    })

    def _on_progress(info: dict):
        audit_state["phase"] = info.get("phase", audit_state["phase"])
        audit_state["current_folder"] = info.get("current_folder", audit_state["current_folder"])
        audit_state["current_file"] = info.get("current_file", "")
        audit_state["folders_scanned"] = info.get("folders_scanned", audit_state["folders_scanned"])
        audit_state["files_found"] = info.get("files_found", audit_state["files_found"])
        audit_state["processed"] = info.get("processed", audit_state["processed"])
        audit_state["total"] = info.get("total", audit_state["total"])
        audit_state["percent"] = info.get("percent", audit_state["percent"])
        audit_state["elapsed"] = round(time.monotonic() - audit_state["started_at"], 1)

    async def _run_audit_bg():
        try:
            report = await asyncio.to_thread(
                audit_local_folder,
                folder,
                recursive,
                load_cache(),
                load_channels(),
                sequential_per_season,
                _on_progress,
                lambda: audit_state["cancelled"]
            )
            audit_state["elapsed"] = round(time.monotonic() - audit_state["started_at"], 1)
            audit_state["percent"] = 100
            audit_state["phase"] = "done"
            audit_state["report"] = report
        except AuditCancelledError:
            audit_state["elapsed"] = round(time.monotonic() - audit_state["started_at"], 1)
            audit_state["phase"] = "cancelled"
            audit_state["report"] = None
            log.info("Auditoría de carpeta '%s' cancelada por el usuario.", folder)
        except Exception as e:
            audit_state["elapsed"] = round(time.monotonic() - audit_state["started_at"], 1)
            audit_state["phase"] = "error"
            audit_state["error"] = public_error(e)
            log.error("Error al auditar carpeta %s: %s", folder, e, exc_info=True)
        finally:
            audit_state["active"] = False

    active_audit_task = spawn_task(_run_audit_bg())
    return {"ok": True}


@app.post("/api/audit/cancel")
async def audit_cancel():
    """Solicita la cancelación de la auditoría en curso."""
    if audit_state["active"]:
        audit_state["cancelled"] = True
        return {"ok": True, "message": "Cancelación solicitada"}
    return {"ok": False, "message": "No hay ninguna auditoría en curso"}


def _build_audit_progress_payload(include_report: bool = True) -> dict:
    elapsed = round(time.monotonic() - audit_state["started_at"], 1) if audit_state["active"] and audit_state["started_at"] else audit_state["elapsed"]
    payload = {
        "active": audit_state["active"],
        "phase": audit_state["phase"],
        "current_folder": audit_state["current_folder"],
        "current_file": audit_state["current_file"],
        "folders_scanned": audit_state["folders_scanned"],
        "files_found": audit_state["files_found"],
        "processed": audit_state["processed"],
        "total": audit_state["total"],
        "percent": audit_state["percent"],
        "elapsed": elapsed,
        "error": audit_state["error"],
    }
    if include_report and not audit_state["active"] and audit_state["phase"] == "done":
        payload["report"] = audit_state["report"]
    return payload


@app.get("/api/audit/progress")
async def get_audit_progress():
    """Devuelve el estado actual de la auditoría de carpeta."""
    return _build_audit_progress_payload(include_report=True)


@app.get("/api/audit/progress/stream")
async def stream_audit_progress(request: Request):
    """Emite eventos SSE con el progreso en tiempo real de la auditoría de carpeta."""
    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                payload = _build_audit_progress_payload(include_report=True)
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                if not payload["active"]:
                    break
                await asyncio.sleep(0.25)
        except asyncio.CancelledError:
            pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.post("/api/audit/prepare_queue")
async def audit_prepare_queue(request: Request):
    """Convierte los archivos seleccionados de la auditoría al formato de cola de subidas."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "JSON inválido")

    items = validate_queue_items(body.get("items", []))
    if not items:
        return {"ok": True, "queue_items": []}

    queue_items = []
    for it in items:
        p = it.get("full_path")
        if not p or not os.path.isfile(p):
            continue
        size = os.path.getsize(p)
        filename = os.path.basename(p)
        name_no_ext = os.path.splitext(filename)[0]

        category_id = it.get("categoryId")
        category_name = it.get("categoryName")
        topic_id = it.get("topicId")
        topic_name = it.get("topicName")
        transformed_name = it.get("transformedName")

        if size > SPLIT_THRESHOLD_BYTES:
            num_parts = math.ceil(size / SPLIT_THRESHOLD_BYTES)
            group_key = uuid.uuid4().hex
            for part_idx in range(1, num_parts + 1):
                part_id = uuid.uuid4().hex
                part_start = (part_idx - 1) * SPLIT_THRESHOLD_BYTES
                part_len = min(SPLIT_THRESHOLD_BYTES, size - part_start)

                selected_files[part_id] = {
                    "group_key": group_key,
                    "path": p,
                    "name": filename,
                    "size": part_len,
                    "is_part": True,
                    "part_index": part_idx,
                    "total_parts": num_parts,
                    "start_byte": part_start,
                    "length_bytes": part_len,
                }

                if transformed_name:
                    part_str = f"{part_idx:03d}"
                    t_name = f"{transformed_name}.{part_str}"
                else:
                    t_name = None

                queue_items.append({
                    "id": part_id,
                    "name": filename,
                    "size": part_len,
                    "totalFileSize": size,
                    "isPart": True,
                    "partIndex": part_idx,
                    "totalParts": num_parts,
                    "originalBase": name_no_ext,
                    "fullPath": p,
                    "categoryId": str(category_id) if category_id is not None else None,
                    "categoryName": category_name,
                    "topicId": topic_id,
                    "topicName": topic_name,
                    "transformedName": t_name
                })
        else:
            file_id = uuid.uuid4().hex
            selected_files[file_id] = {
                "path": p,
                "name": filename,
                "size": size,
                "is_part": False,
            }
            queue_items.append({
                "id": file_id,
                "name": filename,
                "size": size,
                "totalFileSize": size,
                "isPart": False,
                "originalBase": name_no_ext,
                "fullPath": p,
                "categoryId": str(category_id) if category_id is not None else None,
                "categoryName": category_name,
                "topicId": topic_id,
                "topicName": topic_name,
                "transformedName": transformed_name
            })

    return {"ok": True, "queue_items": queue_items}


@app.get("/api/video_size")
async def get_video_size(chatId: str, videoName: str, topicId: Optional[str] = None):
    """
    Devuelve el tamaño total (sumando todas las partes si es fraccionado)
    y la cantidad de partes de un vídeo. Si el tamaño no está en caché o es 0,
    lo consulta directamente a Telegram y actualiza topics_cache.json de forma atómica.
    """
    if not chatId or not videoName:
        return {"size": 0, "parts": 1}

    try:
        chat = validate_chat(chatId)
    except Exception:
        return {"size": 0, "parts": 1}

    clean_name = str(videoName).strip()
    base = get_multipart_base(clean_name) or clean_name
    t_id = None
    if topicId is not None and str(topicId).strip() and str(topicId) != "null":
        try:
            t_id = int(topicId)
        except ValueError:
            t_id = None

    cache = load_cache()
    cached_chat = cache.get(str(chat), {})
    cached_videos = cached_chat.get("videos", {})

    matching_parts = []
    for mid_str, item in cached_videos.items():
        if len(item) < 2:
            continue
        tid = item[0]
        vname = item[1]
        vsize = item[2] if len(item) > 2 else 0
        if t_id is not None and tid != t_id:
            continue
        v_base = get_multipart_base(vname) or vname
        if v_base.lower() == base.lower():
            matching_parts.append(_video_entry(mid_str, item))

    if not matching_parts:
        return {"size": 0, "parts": 1}

    matching_parts.sort(key=lambda x: natural_sort_key(x[1]))
    num_parts = len(matching_parts)

    missing_mids = [mid for mid, vname, sz in matching_parts if sz <= 0]
    if not missing_mids:
        total_size = sum(sz for _, _, sz in matching_parts)
        return {"size": total_size, "parts": num_parts}

    if client and client.is_connected():
        try:
            entity = await client.get_entity(chat)
            msgs = await get_messages_by_ids(entity, missing_mids)
            fetched_sizes = {}
            for mid, m in zip(missing_mids, msgs):
                if m and is_video(m):
                    fetched_sizes[mid] = video_size(m)

            def update_entry(e):
                vids = e.setdefault("videos", {})
                for mid, sz in fetched_sizes.items():
                    mid_s = str(mid)
                    if mid_s in vids:
                        cur = vids[mid_s]
                        if len(cur) >= 3:
                            cur[2] = sz
                        elif len(cur) == 2:
                            cur.append(sz)

            update_cache_entry(str(chat), update_entry)

            total_size = 0
            for mid, vname, sz in matching_parts:
                total_size += fetched_sizes.get(mid, sz)

            return {"size": total_size, "parts": num_parts}
        except Exception as e:
            log.warning("No se pudo obtener tamaño en vivo para '%s': %s", base, e)

    total_size = sum(sz for _, _, sz in matching_parts)
    return {"size": total_size, "parts": num_parts}


@app.post("/api/download")
async def start_download(
    destFolder: Optional[str] = Form(None),
    chatId: Optional[str] = Form(None),
    topicId: Optional[str] = Form(None),
    videoName: Optional[str] = Form(None),
    itemsJson: Optional[str] = Form(None),
):
    global active_download_task
    if active_download_task and not active_download_task.done():
        raise HTTPException(409, "Ya hay una descarga en curso")

    folder_path = Path(destFolder) if destFolder and destFolder.strip() else None

    items_to_download = []
    default_chat = None

    # 1) Si se envía una lista estructurada de elementos (desde la tabla de descargas)
    if itemsJson and itemsJson.strip():
        try:
            raw_items = json.loads(itemsJson)
        except Exception:
            raise HTTPException(400, "Formato JSON de items inválido")

        raw_items = validate_queue_items(raw_items)
        for it in raw_items:
            c_id = validate_chat(it["chatId"])
            if default_chat is None:
                default_chat = c_id
            t_id = None
            if it.get("topicId") is not None and str(it["topicId"]).strip() and str(it["topicId"]) != "null":
                try:
                    t_id = int(it["topicId"])
                except ValueError:
                    t_id = None
            v_name = str(it.get("videoName", "")).strip()
            base = get_multipart_base(v_name) or v_name

            raw_dest = it.get("dest") or (str(folder_path) if folder_path else "")
            if not raw_dest or not Path(raw_dest).is_dir():
                raise HTTPException(400, f"La carpeta de destino no existe o no es válida: '{raw_dest}'")
            it_dest_path = Path(raw_dest)

            _, cached_videos = read_cached(str(c_id))
            parts = []
            item_total_size = 0
            for mid, item_val in cached_videos.items():
                tid = item_val[0]
                vn = item_val[1]
                vsize = item_val[2] if len(item_val) > 2 else 0
                if t_id is not None and tid != t_id:
                    continue
                vn_base = get_multipart_base(vn) or vn
                if vn_base.lower() == base.lower():
                    parts.append(_video_entry(mid, item_val))
                    item_total_size += vsize

            if parts:
                parts.sort(key=lambda x: natural_sort_key(x[1]))
                items_to_download.append({
                    "id": it.get("id"),
                    "final_name": base,
                    "original_name": v_name,
                    "parts": parts,
                    "size": int(it.get("size") or 0) or item_total_size,
                    "chat_id": c_id,
                    "topic_id": t_id,
                    "dest_dir": it_dest_path
                })

        if not items_to_download:
            raise HTTPException(404, "No se encontraron vídeos válidos en Telegram para los elementos seleccionados")

    # 2) Si se solicita un vídeo concreto directamente
    elif videoName and videoName != "null" and videoName.strip():
        if not chatId:
            raise HTTPException(400, "Falta chatId")
        if not folder_path or not folder_path.is_dir():
            raise HTTPException(400, f"La carpeta de destino no existe: {destFolder}")
        chat = validate_chat(chatId)
        default_chat = chat
        topic = int(topicId) if topicId and topicId != "null" and topicId.strip() else None
        _, cached_videos = read_cached(str(chat))
        target_name = videoName.strip()
        base = get_multipart_base(target_name) or target_name

        parts = []
        item_total_size = 0
        for mid, item_val in cached_videos.items():
            tid = item_val[0]
            vname = item_val[1]
            vsize = item_val[2] if len(item_val) > 2 else 0
            if topic is not None and tid != topic:
                continue
            v_base = get_multipart_base(vname) or vname
            if v_base.lower() == base.lower():
                parts.append(_video_entry(mid, item_val))
                item_total_size += vsize

        if not parts:
            raise HTTPException(404, f"No se encontró el vídeo '{videoName}' en Telegram")

        parts.sort(key=lambda x: natural_sort_key(x[1]))
        items_to_download = [{
            "id": None,
            "final_name": base,
            "original_name": target_name,
            "parts": parts,
            "size": item_total_size,
            "chat_id": chat,
            "topic_id": topic,
            "dest_dir": folder_path
        }]

    # 3) Si se solicita descargar todo un tema directamente
    elif topicId is not None and chatId is not None:
        if not folder_path or not folder_path.is_dir():
            raise HTTPException(400, f"La carpeta de destino no existe: {destFolder}")
        chat = validate_chat(chatId)
        default_chat = chat
        topic = int(topicId)
        _, cached_videos = read_cached(str(chat))
        logical_dict = {}
        logical_sizes = {}
        for mid, item_val in cached_videos.items():
            tid = item_val[0]
            vname = item_val[1]
            vsize = item_val[2] if len(item_val) > 2 else 0
            if tid != topic:
                continue
            base = get_multipart_base(vname) or vname
            logical_dict.setdefault(base, []).append(_video_entry(mid, item_val))
            logical_sizes[base] = logical_sizes.get(base, 0) + vsize

        if not logical_dict:
            raise HTTPException(404, "No hay vídeos para descargar en este tema")

        for base in sorted(logical_dict.keys(), key=episode_sort_key):
            parts = sorted(logical_dict[base], key=lambda x: episode_sort_key(x[1]))
            items_to_download.append({
                "id": None,
                "final_name": base,
                "original_name": base,
                "parts": parts,
                "size": logical_sizes.get(base, 0),
                "chat_id": chat,
                "topic_id": topic,
                "dest_dir": folder_path
            })

    else:
        raise HTTPException(400, "Debes especificar elementos para descargar")

    queue_items = []
    for idx, item in enumerate(items_to_download, 1):
        item_dest_str = str(item.get("dest_dir", folder_path or ""))
        queue_items.append({
            "id": item.get("id") or f"dl_{idx}_{uuid.uuid4().hex[:6]}",
            "name": item["final_name"],
            "original_name": item.get("original_name") or item["final_name"],
            "chatId": item.get("chat_id", default_chat),
            "topicId": item.get("topic_id"),
            "parts": len(item["parts"]),
            "size": item.get("size", 0),
            "current_part": 0,
            "integrity": "verified" if item["parts"] and all(len(x) > 3 and x[3] for x in item["parts"]) else "unverified",
            "status": "Pendiente",
            "percent": 0,
            "speed": None,
            "eta": None,
            "dest": item_dest_str,
            "error": None
        })

    download_state["logs"].clear()
    download_state["status"] = "Iniciando descarga..."
    download_state["percent"] = 0
    download_state["speed"] = None
    download_state["eta"] = None
    download_state["active"] = True
    download_state["dest_dir"] = str(queue_items[0]["dest"]) if queue_items else ""
    download_state["queue"] = queue_items

    active_download_task = spawn_task(run_download_task(default_chat or 0, items_to_download, folder_path))
    return {"ok": True, "total_items": len(items_to_download)}


@app.post("/api/cancel_download")
async def cancel_download():
    global active_download_task
    if active_download_task and not active_download_task.done():
        active_download_task.cancel()
        add_download_log("Cancelación de descarga solicitada por el usuario.", "warning")
        return {"ok": True, "message": "Descarga cancelada"}
    return {"ok": False, "message": "No hay descargas activas"}


@app.post("/api/clear_downloads")
async def clear_downloads(mode: Optional[str] = Form("completed")):
    if mode == "all":
        if download_state.get("active"):
            download_state["queue"] = [
                it for it in download_state.get("queue", [])
                if it.get("status", "").startswith("Descargando")
                or it.get("status", "").startswith("Uniendo")
            ]
        else:
            download_state["queue"] = []
    else:
        download_state["queue"] = [
            it for it in download_state.get("queue", [])
            if it.get("status") != "Finalizado OK" and it.get("status") != "Completado"
        ]
    return {"ok": True, "queue": download_state["queue"]}



# Estados por código (Fase 8): la API expone status_code estable y el
# frontend traduce al pintar; "status" textual se mantiene por compatibilidad.
STATUS_CODES = ("pending", "uploading", "downloading", "copying",
                "completed", "error", "paused", "cancelled")
_progress_seq = {"download": 0, "copy": 0}


def status_code_of(status: str) -> str:
    s = (status or "").strip().lower()
    if s.startswith(("descargando", "downloading")):
        return "downloading"
    if s.startswith(("subiendo", "preparando", "enviando", "reintentando",
                     "uploading")):
        return "uploading"
    if s.startswith(("copiando", "copying")):
        return "copying"
    if s.startswith(("completado", "finalizado", "subido ok", "completed")):
        return "completed"
    if s.startswith(("error", "fallo")):
        return "error"
    if s.startswith(("pausado", "pausa", "paused")):
        return "paused"
    if s.startswith(("cancelado", "cancelando", "cancelled")):
        return "cancelled"
    return "pending"


def _with_status_codes(payload: dict, channel: str) -> dict:
    _progress_seq[channel] += 1
    payload = dict(payload)
    payload["seq"] = _progress_seq[channel]
    payload["status_code"] = status_code_of(payload.get("status", ""))
    payload["queue"] = [
        {**item, "status_code": status_code_of(item.get("status", ""))}
        if isinstance(item, dict) else item
        for item in payload.get("queue", [])
    ]
    return payload

@app.get("/api/download_progress")
async def get_download_progress():
    return _with_status_codes({
        "active": download_state["active"],
        "status": download_state["status"],
        "percent": download_state["percent"],
        "eta": download_state["eta"],
        "speed": download_state.get("speed"),
        "current_file": download_state["current_file"],
        "file_index": download_state["file_index"],
        "total_files": download_state["total_files"],
        "dest_dir": download_state.get("dest_dir", ""),
        "queue": download_state.get("queue", []),
        "error": download_state["error"],
        "logs": download_state["logs"][-25:]
    }, "download")


@app.get("/api/download_progress/stream")
async def stream_download_progress(request: Request):
    """Emite eventos SSE con el progreso en tiempo real de las descargas en cola."""
    async def event_generator():
        idle_cycles = 0
        try:
            while True:
                if await request.is_disconnected():
                    break

                payload = {
                    "active": download_state["active"],
                    "status": download_state["status"],
                    "percent": download_state["percent"],
                    "eta": download_state["eta"],
                    "speed": download_state.get("speed"),
                    "current_file": download_state["current_file"],
                    "file_index": download_state["file_index"],
                    "total_files": download_state["total_files"],
                    "dest_dir": download_state.get("dest_dir", ""),
                    "queue": download_state.get("queue", []),
                    "error": download_state["error"],
                    "logs": download_state["logs"][-25:]
                }
                payload = _with_status_codes(payload, "download")
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

                if not payload["active"]:
                    idle_cycles += 1
                    if idle_cycles >= 2:
                        break

                await asyncio.sleep(0.4)
        except asyncio.CancelledError:
            pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


# ---------------------------------------------------------------------------
# COPIA DIRECTA ENTRE CANALES / TEMAS DE TELEGRAM (SERVER-SIDE)
# ---------------------------------------------------------------------------
@app.get("/api/copy_source_videos")
async def get_copy_source_videos(chatId: str, topicId: Optional[str] = None):
    """Devuelve los vídeos en caché de un canal/tema origen con sus message IDs reales."""
    chat = validate_chat(chatId)
    t_id = None
    if topicId is not None and str(topicId).strip() and str(topicId) != "null":
        try:
            t_id = int(topicId)
        except ValueError:
            raise HTTPException(400, "topicId no válido")

    _, cached_videos = read_cached(str(chat))
    logical = {}
    for mid_str, item_val in cached_videos.items():
        if len(item_val) < 2:
            continue
        tid = item_val[0]
        vname = item_val[1]
        vsize = item_val[2] if len(item_val) > 2 else 0
        if t_id is not None and tid != t_id:
            continue
        base = get_multipart_base(vname) or vname
        entry = logical.setdefault(base, {
            "name": base,
            "topicId": tid,
            "parts": [],
            "size": 0,
        })
        entry["parts"].append(_video_entry(mid_str, item_val))
        entry["size"] += vsize

    items = []
    for base in sorted(logical.keys(), key=episode_sort_key):
        entry = logical[base]
        parts = sorted(entry["parts"], key=lambda x: episode_sort_key(x[1]))
        metas = [p[3] if len(p) > 3 else None for p in parts]
        items.append({
            "name": entry["name"],
            "topicId": entry["topicId"],
            "msgIds": [p[0] for p in parts],
            "parts": len(parts),
            "size": entry["size"],
            "integrity": "verified" if parts and all(metas) else "unverified",
        })

    return {"ok": True, "videos": items}


async def _send_copied_media_with_retries(dst_entity, msg, caption: str, topic_id: Optional[int], curr_queue_item: Optional[dict], label: str):
    """Envía msg.media al destino sin descargar ni re-subir, manejando FloodWait y errores transitorios."""
    last = None
    for attempt in range(1, SEND_ATTEMPTS + 1):
        try:
            return await client.send_file(
                dst_entity,
                msg.media,
                caption=caption,
                reply_to=topic_id,
                silent=True,
            )
        except errors.ChatForwardsRestrictedError:
            raise RuntimeError("El canal origen tiene restringido el reenvío o copia de contenido.")
        except (errors.ChatWriteForbiddenError, errors.ChatAdminRequiredError):
            raise RuntimeError("El bot no tiene permisos para escribir en el canal/tema destino.")
        except errors.FloodWaitError as e:
            last = e
            wait = e.seconds + 1
            status_str = f"Esperando a Telegram ({wait}s)"
            copy_state["status"] = status_str
            if curr_queue_item:
                curr_queue_item["status"] = status_str
            add_copy_log(f"FloodWait al copiar '{label}': esperando {wait}s...", "warning")
            await asyncio.sleep(wait)
        except (ConnectionError, TimeoutError, asyncio.TimeoutError, OSError) as e:
            last = e
            if attempt == SEND_ATTEMPTS:
                break
            if client and not client.is_connected():
                try:
                    await client.connect()
                except Exception as ce:
                    log.warning("No se pudo reconectar durante copia: %s", public_error(ce))
            await asyncio.sleep(min(2 ** attempt, 20))
    raise last


async def run_copy_task(items_to_copy: list):
    """Copia en cola cada vídeo seleccionado entre canales/temas directamente en los servidores de Telegram."""
    global active_copy_task
    started_total = time.monotonic()
    total_items = len(items_to_copy)
    add_copy_log(f"[INICIO COPIA] {total_items} elemento(s)", "info")
    copy_state["active"] = True
    copy_state["error"] = None
    copy_state["total_files"] = total_items
    copied_any = False

    try:
        entity_cache = {}
        for item_idx, item in enumerate(items_to_copy, 1):
            copy_state["file_index"] = item_idx
            target_name = item["target_name"]
            src_chat_id = item["source_chat_id"]
            dst_chat_id = item["dest_chat_id"]
            dst_topic_id = item.get("dest_topic_id")
            parts = item["parts"]
            num_parts = len(parts)

            curr_queue_item = None
            if item_idx - 1 < len(copy_state.get("queue", [])):
                curr_queue_item = copy_state["queue"][item_idx - 1]
                curr_queue_item["status"] = "Copiando..."
                curr_queue_item["percent"] = 0
                curr_queue_item["error"] = None

            copy_state["current_file"] = target_name
            copy_state["status"] = f"Copiando {item_idx}/{total_items}: {target_name}"
            copy_state["percent"] = int(((item_idx - 1) / max(total_items, 1)) * 100)

            try:
                if src_chat_id not in entity_cache:
                    entity_cache[src_chat_id] = await client.get_entity(src_chat_id)
                if dst_chat_id not in entity_cache:
                    entity_cache[dst_chat_id] = await client.get_entity(dst_chat_id)
                src_entity = entity_cache[src_chat_id]
                dst_entity = entity_cache[dst_chat_id]

                part_metas, integrity = _validate_parts_integrity(parts, target_name)
                num_parts = len(parts)
                if curr_queue_item:
                    curr_queue_item["integrity"] = integrity
                if integrity == "unverified" and num_parts > 1:
                    add_copy_log(
                        f"'{target_name}' es un fragmentado antiguo sin manifiesto: "
                        "copia SIN VERIFICAR", "warning")

                for p_idx, part_tuple in enumerate(parts, 1):
                    mid, src_part_name, src_part_size = part_tuple[0], part_tuple[1], part_tuple[2]
                    part_meta = part_metas[p_idx - 1] if part_metas else None
                    if part_meta and src_part_size and src_part_size != part_meta.size:
                        raise MultipartError(
                            f"Parte {part_meta.index}/{part_meta.total} con tamaño "
                            f"en caché ({src_part_size}) distinto al manifiesto "
                            f"({part_meta.size}): copia cancelada")
                    msg = await client.get_messages(src_entity, ids=mid)
                    if not msg or not getattr(msg, "media", None):
                        raise RuntimeError(f"No se encontró el mensaje #{mid} ({src_part_name}) en Telegram")

                    if num_parts > 1:
                        suffix_match = re.search(r"(\.\d{3,4})$", src_part_name)
                        part_suffix = suffix_match.group(1) if suffix_match else f".{p_idx:03d}"
                        base_target = get_multipart_base(target_name) or target_name
                        part_target_name = f"{base_target}{part_suffix}"
                    else:
                        part_target_name = target_name

                    orig_ref = extract_original_meta(msg) or src_part_name
                    # Si el caption origen trae manifiesto y la caché no, úsalo
                    if part_meta is None:
                        part_meta = parse_caption_meta(getattr(msg, "message", "") or "")
                    caption = build_caption(part_target_name, orig_ref, part_meta)

                    sent = await _send_copied_media_with_retries(
                        dst_entity, msg, caption, dst_topic_id, curr_queue_item, part_target_name
                    )
                    copied_sz = src_part_size or video_size(msg)
                    cache_add_video(dst_chat_id, sent.id, dst_topic_id, part_target_name, copied_sz, meta=part_meta)
                    copied_any = True

                    if curr_queue_item:
                        curr_queue_item["percent"] = int((p_idx / num_parts) * 100)
                    if p_idx < num_parts:
                        await asyncio.sleep(0.4)

                if curr_queue_item:
                    curr_queue_item["status"] = "Completado"
                    curr_queue_item["percent"] = 100
                    curr_queue_item["error"] = None
                add_copy_log(f"[{item_idx}/{total_items}] Copiado: '{target_name}'", "success")

                if item_idx < total_items:
                    await asyncio.sleep(0.5)

            except asyncio.CancelledError:
                raise
            except Exception as e:
                err_txt = public_error(e)
                if curr_queue_item:
                    curr_queue_item["status"] = "Error"
                    curr_queue_item["error"] = err_txt
                add_copy_log(f"Error copiando '{target_name}': {err_txt}", "error")

        if copied_any:
            cfg = load_app_config()
            if cfg.get("owner_chat_id"):
                spawn_task(push_cloud_cache_backup(manual=False))

        total_elapsed = max(time.monotonic() - started_total, 0.001)
        has_errors = any(it.get("status") == "Error" for it in copy_state.get("queue", []))
        if has_errors:
            copy_state["status"] = "Finalizado con errores"
            add_copy_log(f"[FIN] Copias finalizadas con errores en {total_elapsed:.0f}s.", "warning")
        else:
            copy_state["status"] = "Finalizado OK"
            add_copy_log(f"[FIN] Todas las copias finalizadas con éxito en {total_elapsed:.0f}s.", "success")
        copy_state["percent"] = 100

    except asyncio.CancelledError:
        add_copy_log("Copia cancelada por el usuario.", "warning")
        copy_state["status"] = "Cancelado"
        for it in copy_state.get("queue", []):
            if it.get("status") not in ("Completado", "Error"):
                it["status"] = "Cancelado"
    except Exception as e:
        err_msg = public_error(e)
        add_copy_log(f"Error en el proceso de copia: {err_msg}", "error")
        copy_state["status"] = f"Error: {err_msg}"
        copy_state["error"] = err_msg
        for it in copy_state.get("queue", []):
            if it.get("status") not in ("Completado", "Error"):
                it["status"] = "Error"
                it["error"] = err_msg
    finally:
        copy_state["active"] = False
        active_copy_task = None


@app.post("/api/copy")
async def start_copy(itemsJson: str = Form(...)):
    """Inicia una cola de copias server-side entre canales o temas de Telegram."""
    global active_copy_task
    if active_copy_task and not active_copy_task.done():
        raise HTTPException(409, "Ya hay una copia en curso")
    if not client or not client.is_connected():
        raise HTTPException(503, "El cliente de Telegram no está conectado")

    try:
        raw_items = json.loads(itemsJson)
    except Exception:
        raise HTTPException(400, "Formato JSON de elementos inválido")

    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(400, "Debes seleccionar al menos un vídeo para copiar")
    validate_queue_items(raw_items)

    items_to_copy = []
    cached_by_chat = {}

    for it in raw_items:
        src_chat = validate_chat(str(it.get("sourceChatId", "")))
        dst_chat, dst_topic = validate_target(str(it.get("destChatId", "")), it.get("destTopicId"))
        target_name = sanitize_name(str(it.get("targetName") or it.get("sourceName") or "").strip())
        if not target_name:
            raise HTTPException(400, "El nombre destino no puede estar vacío")
        src_name = str(it.get("sourceName") or target_name).strip()

        if str(src_chat) not in cached_by_chat:
            _, cached_by_chat[str(src_chat)] = read_cached(str(src_chat))
        cached_videos = cached_by_chat[str(src_chat)]

        parts = []
        total_size = 0
        raw_mids = it.get("msgIds")
        if isinstance(raw_mids, list) and raw_mids:
            for m_id in raw_mids:
                item_val = cached_videos.get(str(m_id))
                if item_val and len(item_val) >= 2:
                    vsize = item_val[2] if len(item_val) > 2 else 0
                    parts.append(_video_entry(m_id, item_val))
                    total_size += vsize
                else:
                    parts.append((int(m_id), src_name, 0, None))
        else:
            src_topic = None
            if it.get("sourceTopicId") is not None and str(it.get("sourceTopicId")).strip() not in ("", "null"):
                try:
                    src_topic = int(it["sourceTopicId"])
                except ValueError:
                    src_topic = None
            base = get_multipart_base(src_name) or src_name
            for mid_str, item_val in cached_videos.items():
                if len(item_val) < 2:
                    continue
                if src_topic is not None and item_val[0] != src_topic:
                    continue
                v_base = get_multipart_base(item_val[1]) or item_val[1]
                if v_base.lower() == base.lower():
                    vsize = item_val[2] if len(item_val) > 2 else 0
                    parts.append(_video_entry(mid_str, item_val))
                    total_size += vsize

        if not parts:
            raise HTTPException(404, f"No se encontró el vídeo origen '{src_name}' en caché")

        parts.sort(key=lambda x: natural_sort_key(x[1]))
        items_to_copy.append({
            "id": it.get("id") or f"cp_{uuid.uuid4().hex[:8]}",
            "source_chat_id": src_chat,
            "dest_chat_id": dst_chat,
            "dest_topic_id": dst_topic,
            "source_name": src_name,
            "target_name": target_name,
            "dest_label": str(it.get("destLabel") or ""),
            "parts": parts,
            "size": int(it.get("size") or 0) or total_size,
        })

    queue_items = [
        {
            "id": item["id"],
            "sourceName": item["source_name"],
            "targetName": item["target_name"],
            "destChatId": str(item["dest_chat_id"]),
            "destTopicId": str(item["dest_topic_id"]) if item["dest_topic_id"] is not None else None,
            "destLabel": item["dest_label"],
            "parts": len(item["parts"]),
            "size": item["size"],
            "status": "Pendiente",
            "percent": 0,
            "error": None,
        }
        for item in items_to_copy
    ]

    copy_state["logs"].clear()
    copy_state["status"] = "Iniciando copia..."
    copy_state["percent"] = 0
    copy_state["current_file"] = ""
    copy_state["file_index"] = 0
    copy_state["total_files"] = len(items_to_copy)
    copy_state["error"] = None
    copy_state["active"] = True
    copy_state["queue"] = queue_items

    active_copy_task = spawn_task(run_copy_task(items_to_copy))
    return {"ok": True, "total_items": len(items_to_copy)}


@app.post("/api/cancel_copy")
async def cancel_copy():
    global active_copy_task
    if active_copy_task and not active_copy_task.done():
        active_copy_task.cancel()
        add_copy_log("Cancelación de copia solicitada por el usuario.", "warning")
        return {"ok": True, "message": "Copia cancelada"}
    return {"ok": False, "message": "No hay copias activas"}


@app.post("/api/clear_copies")
async def clear_copies(mode: Optional[str] = Form("completed")):
    if mode == "all":
        if copy_state.get("active"):
            copy_state["queue"] = [
                it for it in copy_state.get("queue", [])
                if it.get("status", "").startswith("Copiando")
                or it.get("status", "").startswith("Esperando")
            ]
        else:
            copy_state["queue"] = []
    else:
        copy_state["queue"] = [
            it for it in copy_state.get("queue", [])
            if it.get("status") != "Completado"
        ]
    return {"ok": True, "queue": copy_state["queue"]}


def _build_copy_progress_payload() -> dict:
    return _with_status_codes({
        "active": copy_state["active"],
        "status": copy_state["status"],
        "percent": copy_state["percent"],
        "current_file": copy_state["current_file"],
        "file_index": copy_state["file_index"],
        "total_files": copy_state["total_files"],
        "queue": copy_state.get("queue", []),
        "error": copy_state["error"],
        "logs": copy_state["logs"][-25:],
    }, "copy")


@app.get("/api/copy_progress")
async def get_copy_progress():
    return _build_copy_progress_payload()


@app.get("/api/copy_progress/stream")
async def stream_copy_progress(request: Request):
    """Emite eventos SSE con el progreso en tiempo real de las copias en cola."""
    async def event_generator():
        idle_cycles = 0
        try:
            while True:
                if await request.is_disconnected():
                    break

                payload = _build_copy_progress_payload()
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

                if not payload["active"]:
                    idle_cycles += 1
                    if idle_cycles >= 2:
                        break

                await asyncio.sleep(0.4)
        except asyncio.CancelledError:
            pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


# Archivos estáticos: solo estas carpetas (nunca la raíz, para no exponer backend/ ni la sesión)
for _folder in ("css", "js", "images"):
    app.mount(f"/{_folder}", StaticFiles(directory=FRONTEND_DIR / _folder, check_dir=False), name=_folder)


if __name__ == "__main__":
    import uvicorn
    _uvicorn_server = uvicorn.Server(
        uvicorn.Config(app, host=HOST, port=PORT, log_config=None, log_level="info"))
    _uvicorn_server.run()