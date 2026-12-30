"""Rutas: nube/emparejamiento, temas, progreso y subidas.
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
            "bot_configured": bool(state.client and state.client.is_connected() and state.bot_username),
            "bot_username": state.bot_username,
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
        new_token = secrets.token_urlsafe(32)
        write_private_text(DATA_DIR / ".api_token", new_token)
        _remember_secrets(state.API_TOKEN)
        state.API_TOKEN = new_token
        _remember_secrets(state.API_TOKEN)
        log.warning("[SEGURIDAD] Token de API local rotado desde la interfaz")
        response = JSONResponse({
            "ok": True,
            "message": "Token de API rotado. Las sesiones anteriores quedan invalidadas."})
        response.headers.append(
            "set-cookie",
            f"{SESSION_COOKIE}={state.API_TOKEN}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000")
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
            entity = await state.client.get_entity(chat)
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
            entity = await state.client.get_entity(chat)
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
        innerName: str = Form(None),
    ):
        """Sube un archivo elegido con el selector nativo: lo envía tal cual o extrae su volumen del contenedor 7z."""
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
                fileId, transformedName, originalName, chatId, topicId, info, innerName)
        finally:
            reserved_file_ids.discard(fileId)


    async def _upload_selected_reserved(fileId, transformedName, originalName,
                                        chatId, topicId, info, innerName=None):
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
            if is_part and info.get("archive"):
                temp_part_file = TEMP_DIR / f"{fileId}.tmp"
                part_idx = info.get("part_index", 1)
                group_key = info.get("group_key") or fileId
                cached = state.split_archives.get(group_key)
                if cached is None:
                    inner = sanitize_name(innerName or "") if innerName else ""
                    if not inner:
                        inner = archive_split.inner_name_for(name)
                    update_progress(key, status="Calculando huellas del contenedor 7z (SHA-256)...")
                    log.info("[Split] Empaquetando '%s' en 7z sin comprimir como '%s'...",
                             info.get("name", ""), inner)
                    crc = await asyncio.to_thread(sevenzip.crc32_file, info["path"])
                    layout = sevenzip.plan_layout(
                        os.path.getsize(info["path"]), inner, crc)
                    manifest = await asyncio.to_thread(
                        compute_archive_manifest, info["path"], layout, ARCHIVE_VOLUME_BYTES)
                    state.split_archives[group_key] = {"layout": layout, "inner": inner}
                    state.split_manifests[group_key] = manifest
                    cached = state.split_archives[group_key]
                    log.info("[Split] Contenedor 7z de '%s': %.2f MB en %d volúmenes de %.0f MB",
                             inner, layout.total_size / (1024 * 1024), len(manifest),
                             ARCHIVE_VOLUME_BYTES / (1024 * 1024))
                layout = cached["layout"]
                manifest = state.split_manifests.get(group_key) or []
                if part_idx > len(manifest):
                    # La planificación usa un nombre de holgura máxima; si el nombre
                    # real es más corto, el último volumen planificado puede sobrar.
                    log.info("[Split] Volumen %d innecesario: el contenedor cabe en %d",
                             part_idx, len(manifest))
                    update_progress(key, percent=100, status="Volumen innecesario (omitido)")
                    return {"ok": True, "skipped": True, "part": part_idx,
                            "message": "Volumen innecesario: el contenedor cabe en menos partes"}
                part_meta = manifest[part_idx - 1]
                start_byte = (part_idx - 1) * ARCHIVE_VOLUME_BYTES
                update_progress(key, percent=0,
                                status=f"Preparando volumen {part_idx}/{len(manifest)}...")
                try:
                    ensure_free_space(TEMP_DIR, part_meta.size)
                    await await_thread_cancellable(
                        sevenzip.copy_range,
                        info["path"], layout, start_byte, part_meta.size,
                        str(temp_part_file),
                        cancel_check=lambda: key in cancelled_uploads
                    )
                except (asyncio.CancelledError, InterruptedError):
                    log.info("[CANCELADO durante preparación] '%s'", name)
                    update_progress(key, percent=0, status="Cancelado")
                    raise HTTPException(409, "Cancelado")
                except Exception as e:
                    log.error("Error al preparar el volumen 7z: %s", public_error(e), exc_info=True)
                    if temp_part_file and temp_part_file.is_file():
                        try: temp_part_file.unlink()
                        except Exception: pass
                    raise HTTPException(500, f"Error al preparar el volumen 7z: {public_error(e)}")

                if key in cancelled_uploads:
                    log.info("[CANCELADO tras preparación] '%s'", name)
                    update_progress(key, percent=0, status="Cancelado")
                    raise HTTPException(409, "Cancelado")

                upload_path = str(temp_part_file)
                try:
                    await asyncio.to_thread(verify_part_file, upload_path, part_meta)
                except MultipartError as e:
                    raise HTTPException(500, f"Verificación de integridad fallida: {e}")
                log.info("[Split] Volumen %d/%d verificado (SHA-256) del contenedor %s",
                         part_idx, len(manifest), part_meta.file_uuid[:8])

                size = os.path.getsize(upload_path)
                return await start_and_wait(key, upload_path, size, name, chat, topic,
                                            file_id=fileId, original_name=orig_name,
                                            meta=part_meta)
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

    return {k: v for k, v in list(locals().items()) if k not in ("app", "_helpers")}
