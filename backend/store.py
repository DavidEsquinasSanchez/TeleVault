"""Caché, configuración persistente, canales y orden de la barra lateral.
Extraído mecánicamente de main.py (Fase 13)."""
try:
    from core import *
    import core as state
except ImportError:
    from backend.core import *
    from backend import core as state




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
    if not config.get("bot_token") and state.BOT_TOKEN and "PON_AQUI" not in state.BOT_TOKEN:
        config["bot_token"] = state.BOT_TOKEN
    if not config.get("api_id") and state.API_ID:
        config["api_id"] = state.API_ID
    if not config.get("api_hash") and state.API_HASH and "PON_AQUI" not in state.API_HASH:
        config["api_hash"] = state.API_HASH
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



__all__ = [name for name in list(globals()) if not name.startswith("__")]
