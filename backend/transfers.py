"""Validación de entradas, motor de subida y versión.
Extraído mecánicamente de main.py (Fase 13)."""
try:
    from core import *
    import core as state
    from telegram_service import *
except ImportError:
    from backend.core import *
    from backend import core as state
    from backend.telegram_service import *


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


async def upload_with_retries(key, path, name, on_progress, upload_state):
    last = None
    for attempt in range(1, UPLOAD_ATTEMPTS + 1):
        try:
            return await upload_file_parallel(
                state.client, path, file_name=name, connections=UPLOAD_CONNECTIONS,
                pipeline=UPLOAD_PIPELINE, progress_callback=on_progress, state=upload_state)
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
            if state.client and not state.client.is_connected():
                try:
                    await state.client.connect()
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
            return await state.client.send_file(entity, uploaded, caption=caption, reply_to=topic_id, silent=silent)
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
            if state.client and not state.client.is_connected():
                try:
                    await state.client.connect()
                except Exception as ce:
                    log.warning("No se pudo reconectar de inmediato: %s", public_error(ce))
            await asyncio.sleep(min(2 ** attempt, 20))
    raise last


async def upload_and_send(key, path, name, entity, topic_id, on_progress, upload_state, original_name=None, meta=None):
    for full_attempt in range(2):
        uploaded = await upload_with_retries(key, path, name, on_progress, upload_state)
        try:
            return await send_with_retries(key, entity, uploaded, name, topic_id, original_name=original_name, silent=True, meta=meta)
        except errors.RPCError as e:
            if full_attempt == 0 and _is_missing_parts(e):
                # Telegram descartó partes ya subidas: se repite la subida completa una vez
                log.warning("Telegram pide repetir la subida de '%s' (%s)", name, public_error(e))
                upload_state.reset()
                update_progress(key, percent=0, status="Reintentando subida completa")
                continue
            raise


async def run_upload(key, path, size, name, chat_id, topic_id, file_id=None, original_name=None, meta=None):
    started = time.monotonic()
    upload_state = UploadState()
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
        entity = await state.client.get_entity(chat_id)
        sent = await upload_and_send(key, path, name, entity, topic_id, on_progress, upload_state, original_name=original_name, meta=meta)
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



__all__ = [name for name in list(globals()) if not name.startswith("__")]
