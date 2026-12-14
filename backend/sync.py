"""Utilidades de mensajes, escaneo/sincronización y grupos del sidebar.
Extraído mecánicamente de main.py (Fase 13)."""
try:
    from core import *
    import core as state
    from store import *
    from cloud_bot import *
except ImportError:
    from backend.core import *
    from backend import core as state
    from backend.store import *
    from backend.cloud_bot import *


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
                state.client.get_messages(entity, ids=ids),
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
                state.client(request), timeout=TELEGRAM_REQUEST_TIMEOUT)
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
            state.client.get_entity(identifier),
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
        if not state.client or not state.client.is_connected():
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
                entity = await state.client.get_entity(int(chat_id_str))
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
    while True:
        async with refresh_guard:
            running = state.refresh_task is not None and not state.refresh_task.done()
            if not running:
                state.refresh_task = spawn_task(refresh_all(rescan))
                task = state.refresh_task
                break
            if not rescan:
                task = state.refresh_task
                break
            to_wait = state.refresh_task
        await asyncio.shield(to_wait)       # un reescaneo espera a que termine el actual
    return await asyncio.shield(task)




__all__ = [name for name in list(globals()) if not name.startswith("__")]
