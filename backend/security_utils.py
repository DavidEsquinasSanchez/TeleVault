"""Utilidades puras de seguridad de TeleVault (Fase 0/1, v3.7.1).

Sin dependencias de FastAPI/Telethon para poder testearlas de forma aislada:
- Saneado de nombres de archivo de descarga y verificación de destino.
- Emparejamiento del propietario del bot con código de un solo uso.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import time
from pathlib import Path
from typing import Optional, Tuple

# ---------------------------------------------------------------------------
# Nombres de archivo
# ---------------------------------------------------------------------------

ALLOWED_DOWNLOAD_EXTENSIONS = {
    # vídeo
    ".mkv", ".mp4", ".avi", ".mov", ".m4v", ".webm", ".ts", ".m2ts", ".mts",
    ".mpg", ".mpeg", ".wmv", ".flv", ".3gp", ".ogv", ".vob",
    # audio
    ".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus",
    # subtítulos
    ".srt", ".ass", ".ssa", ".vtt",
}

_WINDOWS_RESERVED = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

_ILLEGAL_CHARS = re.compile(r'[<>:"|?*\x00-\x1f\x7f]')


def sanitize_filename(name: str, max_len: int = 200) -> str:
    """Convierte cualquier cadena en un nombre de archivo seguro (sin ruta).

    - Descarta directorios (``/`` y ``\\``), unidades (``C:``) y ``..``.
    - Sustituye caracteres reservados de Windows por ``_``.
    - Elimina puntos/espacios finales y protege nombres reservados.
    Devuelve "" si no queda nada aprovechable.
    """
    raw = str(name or "")
    # Solo el último componente, sea cual sea el separador usado.
    raw = raw.replace("\\", "/").split("/")[-1]
    raw = re.sub(r"^[A-Za-z]:", "", raw)
    raw = _ILLEGAL_CHARS.sub("_", raw)
    raw = raw.strip().strip(".").strip()
    # Puntos y espacios al final (Windows los recorta y puede cambiar la ext.)
    raw = raw.rstrip(". ")
    if raw in ("", ".", ".."):
        return ""
    stem, ext = os.path.splitext(raw)
    stem = stem.rstrip(". ")
    if not stem:
        return ""
    if stem.upper() in _WINDOWS_RESERVED:
        stem = "_" + stem
    if len(stem) + len(ext) > max_len:
        stem = stem[: max(1, max_len - len(ext))].rstrip(". ")
    return f"{stem}{ext}"


def sanitize_download_name(name: str, fallback_ext: str = ".bin") -> str:
    """Nombre de descarga seguro con extensión de una lista permitida.

    Si la extensión no está permitida se sustituye por ``fallback_ext``
    (que a su vez debe estar permitida o ser ``.bin``).
    """
    fallback = (fallback_ext or ".bin").lower()
    if not fallback.startswith("."):
        fallback = "." + fallback
    if fallback not in ALLOWED_DOWNLOAD_EXTENSIONS and fallback != ".bin":
        fallback = ".bin"

    clean = sanitize_filename(name)
    if not clean:
        return f"descarga{fallback}"
    stem, ext = os.path.splitext(clean)
    ext = ext.lower()
    if ext not in ALLOWED_DOWNLOAD_EXTENSIONS:
        ext = fallback
    return f"{stem}{ext}"


def safe_destination(dest_dir, filename: str) -> Path:
    """Ruta final dentro de ``dest_dir`` o ValueError si intentaría salir."""
    base = Path(dest_dir).resolve()
    candidate = (base / sanitize_download_name(filename)).resolve()
    if candidate.parent != base:
        raise ValueError("El destino de descarga queda fuera de la carpeta elegida")
    return candidate


# ---------------------------------------------------------------------------
# Emparejamiento del propietario del bot
# ---------------------------------------------------------------------------

PAIRING_TTL_SECONDS = 600          # 10 minutos
PAIRING_MAX_ATTEMPTS = 5
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sin caracteres ambiguos


def _normalize_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())


def hash_pairing_code(code: str) -> str:
    return hashlib.sha256(_normalize_code(code).encode("utf-8")).hexdigest()


def generate_pairing_code(now: Optional[float] = None,
                          ttl: int = PAIRING_TTL_SECONDS) -> Tuple[str, dict]:
    """Devuelve (código en claro para mostrar en local, registro a guardar).

    Solo se persiste el hash; el código en claro no se guarda en disco.
    """
    now = time.time() if now is None else now
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
    code = f"{raw[:4]}-{raw[4:]}"
    record = {
        "hash": hash_pairing_code(code),
        "expires_at": now + ttl,
        "attempts": 0,
    }
    return code, record


def verify_pairing_code(record: Optional[dict], code: str,
                        now: Optional[float] = None) -> Tuple[bool, Optional[dict]]:
    """Comprueba el código contra el registro.

    Devuelve (ok, registro_actualizado). El registro actualizado es None si
    el código quedó consumido, caducó o agotó los intentos (hay que borrarlo).
    """
    now = time.time() if now is None else now
    if not record or not record.get("hash"):
        return False, None
    if now > float(record.get("expires_at") or 0):
        return False, None
    attempts = int(record.get("attempts") or 0)
    if attempts >= PAIRING_MAX_ATTEMPTS:
        return False, None
    if secrets.compare_digest(hash_pairing_code(code), str(record["hash"])):
        return True, None  # un solo uso: consumido
    attempts += 1
    if attempts >= PAIRING_MAX_ATTEMPTS:
        return False, None
    updated = dict(record)
    updated["attempts"] = attempts
    return False, updated


def decide_pairing(owner_chat_id, sender_id, record: Optional[dict], code: str,
                   now: Optional[float] = None) -> Tuple[bool, str, Optional[dict]]:
    """Decide si ``sender_id`` puede convertirse en propietario.

    El propietario, una vez vinculado, es inmutable: ni siquiera con un
    código válido puede otro chat sustituirlo (reset solo desde local).
    Devuelve (ok, motivo, registro_actualizado).
    """
    if owner_chat_id:
        if str(owner_chat_id) == str(sender_id):
            return True, "already_owner", record
        return False, "owner_immutable", record
    ok, updated = verify_pairing_code(record, code, now=now)
    if ok:
        return True, "paired", None
    return False, "invalid_code", updated


OWNER_COMMANDS = {"/backup", "/restore", "/status"}


def is_owner_command_allowed(owner_chat_id, sender_id, command: str) -> bool:
    """True solo si el comando es de propietario y lo envía el propietario."""
    cmd = str(command or "").split("@")[0].lower()
    if cmd not in OWNER_COMMANDS:
        return False
    if not owner_chat_id:
        return False
    return str(owner_chat_id) == str(sender_id)
