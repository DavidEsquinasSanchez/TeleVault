"""Rutas de auditoría de carpeta local y tamaño de vídeo.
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
def register(app, _helpers=None):
    globals().update(_helpers or {})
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



    @app.post("/api/audit/start")
    async def audit_start(request: Request):
        """Inicia la auditoría de carpeta local en segundo plano con progreso en tiempo real."""
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(400, "JSON inválido")

        folder = body.get("folder")
        if not folder or not os.path.isdir(folder):
            raise HTTPException(400, f"La carpeta '{folder}' no es válida o no existe.")

        if state.active_audit_task and not state.active_audit_task.done():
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

        state.active_audit_task = spawn_task(_run_audit_bg())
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

        if state.client and state.client.is_connected():
            try:
                entity = await state.client.get_entity(chat)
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


    return {k: v for k, v in list(locals().items()) if k not in ("app", "_helpers")}
