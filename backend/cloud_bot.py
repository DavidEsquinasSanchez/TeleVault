"""Copia en la nube, eventos del bot y resolución de canales.
Extraído mecánicamente de main.py (Fase 13)."""
try:
    from core import *
    import core as state
    from store import *
except ImportError:
    from backend.core import *
    from backend import core as state
    from backend.store import *


# ---------------------------------------------------------------------------
# COPIA DE SEGURIDAD EN LA NUBE (Telegram Cloud Cache vía Chat Privado)
# ---------------------------------------------------------------------------
_cloud_push_lock = asyncio.Lock()
_last_cloud_push_time = 0.0
_bot_events_registered = False


async def push_cloud_cache_backup(manual: bool = False) -> dict:
    """Envía una copia silenciosa de topics_cache.json al chat privado del usuario con el bot."""
    global _last_cloud_push_time
    if not state.client or not state.client.is_connected():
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
            await state.client.send_file(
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
    async for msg in state.client.iter_messages(int(owner_chat_id), limit=50):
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
    await state.client.download_media(target_msg, file=buf)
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
    if not state.client or not state.client.is_connected():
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
    token = (cfg.get("bot_token") or state.BOT_TOKEN or "").strip()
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
    bot_hint = f"@{state.bot_username}" if state.bot_username else "tu bot"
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

    bot_hint = f"@{state.bot_username}" if state.bot_username else "tu bot"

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
            if state.client and state.client.is_connected():
                try:
                    entity = await state.client.get_entity(candidate)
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
    if not state.client or not state.client.is_connected():
        raise HTTPException(503, "El cliente de Telegram no está conectado todavía")

    username = raw_input
    if "t.me/" in username:
        username = username.split("t.me/")[-1].split("/")[0].replace("@", "").strip()
    else:
        username = username.replace("@", "").strip()

    try:
        entity = await state.client.get_entity(username)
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
    bot_hint = f"@{state.bot_username}" if state.bot_username else "tu bot"
    # Probar con Bot API getChatMember primero (muy rápido y fiable)
    try:
        int_id = int(entity_or_id) if str(entity_or_id).replace("-", "").isdigit() else None
        if int_id:
            return await asyncio.to_thread(bot_api_check_admin, int_id)
    except Exception:
        pass

    if not state.client or not state.client.is_connected():
        return False, "El cliente de Telegram no está conectado."

    try:
        perms = await state.client.get_permissions(entity_or_id, 'me')
        if perms.is_admin:
            return True, None
        else:
            return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."
    except errors.UserNotParticipantError:
        return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."
    except Exception as e:
        log.warning("Fallo al comprobar permisos en %s: %s", entity_or_id, public_error(e))
        return False, f"El canal elegido no tiene al bot ({bot_hint}) añadido como Administrador."



__all__ = [name for name in list(globals()) if not name.startswith("__")]
