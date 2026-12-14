"""Rutas: índice, versión/actualizador, bot, grupos, selector y canales.
Extraído mecánicamente de main.py (Fase 13); register(app) conserva
el orden original de registro de rutas."""
try:
    from core import *
    import core as state
    from telegram_service import *
    from transfers import *
except ImportError:
    from backend.core import *
    from backend import core as state
    from backend.telegram_service import *
    from backend.transfers import *


def register(app, _helpers=None):
    globals().update(_helpers or {})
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
        is_configured = bool(state.client and state.client.is_connected() and state.bot_username)
        vinfo = get_app_version_info()
        return {
            "ok": is_configured,
            "configured": is_configured,
            "telegram": bool(state.client and state.client.is_connected()),
            "bot": state.bot_username,
            "scanning": bool((state.refresh_task and not state.refresh_task.done()) or active_channel_scans),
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
        if state.active_download_task and not state.active_download_task.done():
            jobs.append("descargas")
        if state.active_copy_task and not state.active_copy_task.done():
            jobs.append("copias")
        if audit_state.get("active"):
            jobs.append("auditoría")
        if state.refresh_task and not state.refresh_task.done():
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
        if state._uvicorn_server is not None:
            state._uvicorn_server.should_exit = True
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
        result["restarting"] = bool(managed and state._uvicorn_server is not None)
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
            "configured": bool(state.client and state.client.is_connected() and state.bot_username),
            "bot": state.bot_username,
            "token_preview": masked,
            "api_id": cfg.get("api_id") or state.API_ID
        }


    @app.post("/api/config/bot")
    async def set_bot_config(
        botToken: str = Form(...),
        apiId: Optional[str] = Form(None),
        apiHash: Optional[str] = Form(None)
    ):
        token = botToken.strip()
        parts = token.split(":")
        if len(parts) > 2 and parts[0] == parts[1]:
            token = ":".join(parts[1:])
        if not token:
            raise HTTPException(400, "Debes introducir el Token del Bot proporcionado por @BotFather")
        state.BOT_TOKEN = token

        cfg = load_app_config()
        final_api_id = int(apiId.strip()) if (apiId and apiId.strip().isdigit()) else (int(cfg.get("api_id") or state.API_ID or 0))
        final_api_hash = apiHash.strip() if (apiHash and apiHash.strip()) else (cfg.get("api_hash") or state.API_HASH or "")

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

        if state.client and state.client.is_connected():
            try:
                await state.client.disconnect()
            except Exception:
                pass

        state.client = test_client
        state.bot_username = new_username
        global _bot_events_registered
        _bot_events_registered = False
        register_bot_events(state.client)

        cfg["bot_token"] = token
        cfg["bot_username"] = new_username
        cfg["api_id"] = final_api_id
        cfg["api_hash"] = final_api_hash
        save_app_config(cfg)

        state.refresh_task = spawn_task(refresh_all(False))
        log.info("Bot configurado con éxito: @%s", state.bot_username)
        return {
            "ok": True,
            "bot": state.bot_username,
            "message": f"Conectado exitosamente como @{state.bot_username}"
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
            "bot": state.bot_username,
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
        bot_hint = f"@{state.bot_username}" if state.bot_username else "tu bot"
        return {
            "ok": is_admin,
            "channel": {
                "id": str(cid),
                "title": title,
                "forum": forum
            },
            "is_admin": is_admin,
            "bot_username": state.bot_username,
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
            bot_hint = f"@{state.bot_username}" if state.bot_username else "tu bot"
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

    return {k: v for k, v in list(locals().items()) if k not in ("app", "_helpers")}
