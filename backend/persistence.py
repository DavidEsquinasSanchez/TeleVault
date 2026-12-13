"""Persistencia JSON robusta para TeleVault (Fase 5).

Sin SQLite: cada archivo JSON se lee/escribe con lock por ruta (válido entre
hilos del mismo proceso), escritura atómica con fsync, backups rotados
(.bak1..bak3, con throttle para no castigar la caché) y cuarentena de
archivos corruptos o que no pasan el esquema: el original se mueve a
``<nombre>.corrupt-<timestamp>`` y se intenta recuperar el backup más
reciente válido en vez de devolver vacío y sobrescribirlo después.
"""
import json
import os
import threading
import time
from pathlib import Path

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()
_LAST_BACKUP = {}


def _lock_for(path):
    key = str(Path(path).resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _restrict(path):
    try:
        os.chmod(path, 0o600)
    except Exception:
        pass


def _quarantine(path):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.corrupt-{stamp}")
    counter = 1
    while dest.exists():
        dest = path.with_name(f"{path.name}.corrupt-{stamp}-{counter}")
        counter += 1
    try:
        os.replace(path, dest)
        _restrict(dest)
        return dest
    except Exception:
        return None


def _read_valid(path, validator):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if validator is not None:
        validator(data)
    return data


def load_json(path, default, validator=None):
    """Lee JSON validado; corrupto -> cuarentena + backup válido o default."""
    path = Path(path)
    with _lock_for(path):
        if not path.is_file():
            return default() if callable(default) else default
        try:
            return _read_valid(path, validator)
        except Exception:
            _quarantine(path)
            for i in (1, 2, 3):
                backup = path.with_name(f"{path.name}.bak{i}")
                if backup.is_file():
                    try:
                        data = _read_valid(backup, validator)
                    except Exception:
                        continue
                    try:
                        _atomic_write(path, data, backup=False)
                    except Exception:
                        pass
                    return data
            return default() if callable(default) else default


def _rotate_backups(path):
    # Throttle: como mucho un backup por minuto y archivo (la caché se
    # escribe por vídeo; rotar en cada escritura sería contraproducente).
    now = time.monotonic()
    key = str(path)
    last = _LAST_BACKUP.get(key)
    if last is not None and now - last < 60:
        return
    _LAST_BACKUP[key] = now
    for i in (3, 2, 1):
        src = path.with_name(f"{path.name}.bak{i}") if i > 1 else path
        dst = path.with_name(f"{path.name}.bak{i}")
        if i == 1:
            dst = path.with_name(f"{path.name}.bak1")
            src = path
        else:
            src = path.with_name(f"{path.name}.bak{i - 1}")
        if src.is_file():
            try:
                os.replace(src, dst)
                _restrict(dst)
            except Exception:
                pass


def _atomic_write(path, data, backup=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.is_file():
        _rotate_backups(path)
        # _rotate_backups mueve el actual a .bak1; si el throttle lo impidió,
        # el archivo sigue en su sitio y se reemplaza abajo igualmente.
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    _restrict(tmp)
    os.replace(tmp, path)
    _restrict(path)


def save_json(path, data, validator=None):
    path = Path(path)
    if validator is not None:
        validator(data)
    with _lock_for(path):
        _atomic_write(path, data, backup=True)


def update_json(path, default, mutate, validator=None):
    """Lee-modifica-guarda bajo el mismo lock (sin lost updates entre hilos)."""
    path = Path(path)
    with _lock_for(path):
        data = load_json(path, default, validator)
        result = mutate(data)
        save_json(path, data, validator)
        return result


# --- Validadores de esquema (tolerantes con campos extra históricos) ---

def validate_cache_schema(data):
    if not isinstance(data, dict):
        raise ValueError("topics_cache no es un objeto")
    for key, entry in data.items():
        if not isinstance(entry, dict):
            raise ValueError(f"entrada de canal {key} no válida")
        for field in ("topics", "videos"):
            if field in entry and not isinstance(entry[field], dict):
                raise ValueError(f"{field} de {key} no válido")
    return data


def validate_channels_schema(data):
    if isinstance(data, list):
        channels = data
    elif isinstance(data, dict) and isinstance(data.get("channels"), list):
        channels = data["channels"]
    else:
        raise ValueError("channels.json sin lista de canales")
    for ch in channels:
        if not isinstance(ch, dict) or "id" not in ch:
            raise ValueError("canal sin id en channels.json")
        int(ch["id"])
    return data


def validate_sidebar_schema(data):
    if not isinstance(data, dict):
        raise ValueError("sidebar_order no es un objeto")
    for field in ("channels",):
        if field in data and not isinstance(data[field], list):
            raise ValueError(f"{field} no válido")
    for field in ("topics", "video_sort", "direct_videos"):
        if field in data and not isinstance(data[field], dict):
            raise ValueError(f"{field} no válido")
    return data


def validate_config_schema(data):
    if not isinstance(data, dict):
        raise ValueError("config.json no es un objeto")
    return data
