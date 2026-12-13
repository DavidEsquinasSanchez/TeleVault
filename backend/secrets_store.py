"""
Secretos en reposo y restauración segura de caché (lógica pura testeable).

- Bot token y API hash se guardan cifrados (Fernet, de `cryptography`) en
  config.json con prefijo `enc:v1:`. La clave local vive en un archivo
  aparte (`.secrets_key`) con permisos restrictivos, fuera de config.json.
  La migración desde texto plano es transparente al guardar.
- Escrituras JSON privadas: temporal + os.replace + permisos 0600 (en
  Windows, donde chmod es limitado, se intenta igualmente y no se rompe).
- Restauración de topics_cache.json: límite de tamaño, esquema estricto,
  backup previo de la caché actual y reemplazo atómico. Un archivo
  malformado o ajeno nunca toca la caché vigente.
"""
import json
import os
import re
import stat
import time
from pathlib import Path

try:
    from cryptography.fernet import Fernet, InvalidToken
except Exception:  # pragma: no cover - cryptography es dependencia declarada
    Fernet = None
    InvalidToken = Exception

ENC_PREFIX = "enc:v1:"
SECRET_FIELDS = ("bot_token", "api_hash")
MAX_CACHE_BYTES = 50 * 1024 * 1024
MAX_CACHE_CHANNELS = 10000
MAX_CACHE_VIDEOS = 2000000


class SecretsError(RuntimeError):
    pass


def restrict_permissions(path) -> None:
    """0600 en POSIX; en Windows es un intento sin efecto práctico."""
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass


def write_private_text(path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    restrict_permissions(tmp)
    os.replace(tmp, path)
    restrict_permissions(path)


def write_private_json(path, data) -> None:
    write_private_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _key_file(data_dir) -> Path:
    return Path(data_dir) / ".secrets_key"


def load_or_create_key(data_dir) -> bytes:
    if Fernet is None:
        raise SecretsError("Falta la dependencia 'cryptography' para cifrar secretos")
    key_file = _key_file(data_dir)
    if key_file.is_file():
        key = key_file.read_bytes().strip()
        if key:
            restrict_permissions(key_file)
            return key
    key = Fernet.generate_key()
    write_private_text(key_file, key.decode("ascii"))
    return key


def _fernet(data_dir):
    if Fernet is None:
        raise SecretsError("Falta la dependencia 'cryptography' para cifrar secretos")
    return Fernet(load_or_create_key(data_dir))


def encrypt_value(value: str, data_dir) -> str:
    if not value or str(value).startswith(ENC_PREFIX):
        return value
    token = _fernet(data_dir).encrypt(str(value).encode("utf-8")).decode("ascii")
    return ENC_PREFIX + token


def decrypt_value(value: str, data_dir) -> str:
    if not value or not str(value).startswith(ENC_PREFIX):
        return value
    try:
        return _fernet(data_dir).decrypt(
            str(value)[len(ENC_PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken as e:
        raise SecretsError(
            "No se pudo descifrar un secreto guardado: ¿se perdió o cambió "
            "el archivo .secrets_key? Vuelve a configurar el bot.") from e


def protect_config(cfg: dict, data_dir) -> dict:
    """Copia de cfg con los secretos cifrados, lista para guardar en disco."""
    out = dict(cfg or {})
    for field in SECRET_FIELDS:
        if out.get(field):
            out[field] = encrypt_value(str(out[field]), data_dir)
    return out


def unprotect_config(cfg: dict, data_dir) -> dict:
    """Copia de cfg con los secretos en claro para usar en memoria."""
    out = dict(cfg or {})
    for field in SECRET_FIELDS:
        if out.get(field):
            out[field] = decrypt_value(str(out[field]), data_dir)
    return out


def config_has_plaintext_secrets(cfg: dict) -> bool:
    return any(cfg.get(f) and not str(cfg[f]).startswith(ENC_PREFIX)
               for f in SECRET_FIELDS)


def collect_secrets(*values) -> list:
    """Valores sensibles a redactar de logs/errores (sin duplicados ni cortos)."""
    seen = []
    for value in values:
        if value and isinstance(value, str) and len(value) >= 8 \
                and "PON_AQUI" not in value and value not in seen:
            seen.append(value)
    return seen


def redact(text: str, secrets) -> str:
    out = str(text)
    for secret in secrets or []:
        if secret:
            out = out.replace(secret, "***")
    return out


# ---------------------------------------------------------------------------
# Esquema estricto de topics_cache.json y restauración segura
# ---------------------------------------------------------------------------
_VIDEO_META_KEYS = {"file_uuid", "index", "total", "size", "sha256",
                    "total_size", "total_sha256"}


def validate_cache_data(data) -> dict:
    """
    Valida el esquema de la caché. Lanza ValueError con el motivo si no es
    exactamente la estructura que TeleVault escribe.
    """
    if not isinstance(data, dict):
        raise ValueError("La caché restaurada no es un objeto JSON")
    if len(data) > MAX_CACHE_CHANNELS:
        raise ValueError("La caché restaurada tiene demasiados canales")
    total_videos = 0
    for chat_key, entry in data.items():
        if not re.fullmatch(r"-?\d+", str(chat_key)):
            raise ValueError(f"Clave de canal no válida en la caché: {chat_key!r}")
        if not isinstance(entry, dict):
            raise ValueError(f"Entrada de canal {chat_key} no válida")
        for key, value in entry.items():
            if key in ("scan_v", "msg_scanned"):
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    raise ValueError(f"Campo {key} no válido en el canal {chat_key}")
            elif key == "title":
                if not isinstance(value, str):
                    raise ValueError(f"Título no válido en el canal {chat_key}")
            elif key == "forum":
                if not isinstance(value, bool):
                    raise ValueError(f"Campo forum no válido en el canal {chat_key}")
            elif key == "topics":
                if not isinstance(value, dict) or not all(
                        re.fullmatch(r"-?\d+", str(k)) and isinstance(v, str)
                        for k, v in value.items()):
                    raise ValueError(f"Temas no válidos en el canal {chat_key}")
            elif key == "videos":
                if not isinstance(value, dict):
                    raise ValueError(f"Vídeos no válidos en el canal {chat_key}")
                total_videos += len(value)
                if total_videos > MAX_CACHE_VIDEOS:
                    raise ValueError("La caché restaurada tiene demasiados vídeos")
                for msg_key, item in value.items():
                    if not re.fullmatch(r"-?\d+", str(msg_key)):
                        raise ValueError(f"ID de mensaje no válido: {msg_key!r}")
                    if not isinstance(item, list) or not (2 <= len(item) <= 4):
                        raise ValueError(f"Vídeo {msg_key} con formato no válido")
                    if not isinstance(item[0], int) or isinstance(item[0], bool):
                        raise ValueError(f"Vídeo {msg_key} con tema no válido")
                    if not isinstance(item[1], str) or not item[1]:
                        raise ValueError(f"Vídeo {msg_key} sin nombre válido")
                    if len(item) >= 3 and (not isinstance(item[2], int)
                                           or isinstance(item[2], bool) or item[2] < 0):
                        raise ValueError(f"Vídeo {msg_key} con tamaño no válido")
                    if len(item) == 4 and item[3] is not None:
                        meta = item[3]
                        if not isinstance(meta, dict) or set(meta) != _VIDEO_META_KEYS:
                            raise ValueError(
                                f"Vídeo {msg_key} con manifiesto multipart no válido")
            else:
                raise ValueError(f"Campo desconocido {key!r} en el canal {chat_key}")
    return data


def restore_cache_bytes(raw: bytes, cache_file, max_bytes: int = MAX_CACHE_BYTES) -> dict:
    """
    Restaura la caché desde bytes descargados: tamaño, JSON y esquema se
    validan ANTES de tocar nada; la caché actual se respalda y el reemplazo
    es atómico. Devuelve {"data":..., "backup": ruta o None}.
    """
    if raw is None or len(raw) == 0:
        raise ValueError("La copia restaurada está vacía")
    if len(raw) > max_bytes:
        raise ValueError(
            f"La copia restaurada supera el límite de {max_bytes // (1024 * 1024)} MB")
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise ValueError("La copia restaurada no es JSON válido") from e
    validate_cache_data(data)

    cache_file = Path(cache_file)
    backup = None
    if cache_file.is_file():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = cache_file.with_name(f"topics_cache.backup-{stamp}.json")
        counter = 1
        while backup.exists():
            backup = cache_file.with_name(
                f"topics_cache.backup-{stamp}-{counter}.json")
            counter += 1
        backup.write_bytes(cache_file.read_bytes())
        restrict_permissions(backup)
    write_private_json(cache_file, data)
    return {"data": data, "backup": str(backup) if backup else None}
