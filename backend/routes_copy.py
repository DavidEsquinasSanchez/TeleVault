"""Rutas y motor de copias entre canales/temas.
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
    # COPIA DIRECTA ENTRE CANALES / TEMAS DE TELEGRAM (SERVER-SIDE)
    # ---------------------------------------------------------------------------
    @app.get("/api/copy_source_videos")
    async def get_copy_source_videos(chatId: str, topicId: Optional[str] = None):
        """Devuelve los vídeos en caché de un canal/tema origen con sus message IDs reales."""
        chat = validate_chat(chatId)
        t_id = None
        if topicId is not None and str(topicId).strip() and str(topicId) != "null":
            try:
                t_id = int(topicId)
            except ValueError:
                raise HTTPException(400, "topicId no válido")

        _, cached_videos = read_cached(str(chat))
        logical = {}
        for mid_str, item_val in cached_videos.items():
            if len(item_val) < 2:
                continue
            tid = item_val[0]
            vname = item_val[1]
            vsize = item_val[2] if len(item_val) > 2 else 0
            if t_id is not None and tid != t_id:
                continue
            base = get_multipart_base(vname) or vname
            entry = logical.setdefault(base, {
                "name": base,
                "topicId": tid,
                "parts": [],
                "size": 0,
            })
            entry["parts"].append(_video_entry(mid_str, item_val))
            entry["size"] += vsize

        items = []
        for base in sorted(logical.keys(), key=episode_sort_key):
            entry = logical[base]
            parts = sorted(entry["parts"], key=lambda x: episode_sort_key(x[1]))
            metas = [p[3] if len(p) > 3 else None for p in parts]
            items.append({
                "name": entry["name"],
                "topicId": entry["topicId"],
                "msgIds": [p[0] for p in parts],
                "parts": len(parts),
                "size": entry["size"],
                "integrity": "verified" if parts and all(metas) else "unverified",
            })

        return {"ok": True, "videos": items}


    async def _send_copied_media_with_retries(dst_entity, msg, caption: str, topic_id: Optional[int], curr_queue_item: Optional[dict], label: str):
        """Envía msg.media al destino sin descargar ni re-subir, manejando FloodWait y errores transitorios."""
        last = None
        for attempt in range(1, SEND_ATTEMPTS + 1):
            try:
                return await state.client.send_file(
                    dst_entity,
                    msg.media,
                    caption=caption,
                    reply_to=topic_id,
                    silent=True,
                )
            except errors.ChatForwardsRestrictedError:
                raise RuntimeError("El canal origen tiene restringido el reenvío o copia de contenido.")
            except (errors.ChatWriteForbiddenError, errors.ChatAdminRequiredError):
                raise RuntimeError("El bot no tiene permisos para escribir en el canal/tema destino.")
            except errors.FloodWaitError as e:
                last = e
                wait = e.seconds + 1
                status_str = f"Esperando a Telegram ({wait}s)"
                copy_state["status"] = status_str
                if curr_queue_item:
                    curr_queue_item["status"] = status_str
                add_copy_log(f"FloodWait al copiar '{label}': esperando {wait}s...", "warning")
                await asyncio.sleep(wait)
            except (ConnectionError, TimeoutError, asyncio.TimeoutError, OSError) as e:
                last = e
                if attempt == SEND_ATTEMPTS:
                    break
                if state.client and not state.client.is_connected():
                    try:
                        await state.client.connect()
                    except Exception as ce:
                        log.warning("No se pudo reconectar durante copia: %s", public_error(ce))
                await asyncio.sleep(min(2 ** attempt, 20))
        raise last


    async def run_copy_task(items_to_copy: list):
        """Copia en cola cada vídeo seleccionado entre canales/temas directamente en los servidores de Telegram."""
        started_total = time.monotonic()
        total_items = len(items_to_copy)
        add_copy_log(f"[INICIO COPIA] {total_items} elemento(s)", "info")
        copy_state["active"] = True
        copy_state["error"] = None
        copy_state["total_files"] = total_items
        copied_any = False

        try:
            entity_cache = {}
            for item_idx, item in enumerate(items_to_copy, 1):
                copy_state["file_index"] = item_idx
                target_name = item["target_name"]
                src_chat_id = item["source_chat_id"]
                dst_chat_id = item["dest_chat_id"]
                dst_topic_id = item.get("dest_topic_id")
                parts = item["parts"]
                num_parts = len(parts)

                curr_queue_item = None
                if item_idx - 1 < len(copy_state.get("queue", [])):
                    curr_queue_item = copy_state["queue"][item_idx - 1]
                    curr_queue_item["status"] = "Copiando..."
                    curr_queue_item["percent"] = 0
                    curr_queue_item["error"] = None

                copy_state["current_file"] = target_name
                copy_state["status"] = f"Copiando {item_idx}/{total_items}: {target_name}"
                copy_state["percent"] = int(((item_idx - 1) / max(total_items, 1)) * 100)

                try:
                    if src_chat_id not in entity_cache:
                        entity_cache[src_chat_id] = await state.client.get_entity(src_chat_id)
                    if dst_chat_id not in entity_cache:
                        entity_cache[dst_chat_id] = await state.client.get_entity(dst_chat_id)
                    src_entity = entity_cache[src_chat_id]
                    dst_entity = entity_cache[dst_chat_id]

                    part_metas, integrity = _validate_parts_integrity(parts, target_name)
                    num_parts = len(parts)
                    if curr_queue_item:
                        curr_queue_item["integrity"] = integrity
                    if integrity == "unverified" and num_parts > 1:
                        add_copy_log(
                            f"'{target_name}' es un fragmentado antiguo sin manifiesto: "
                            "copia SIN VERIFICAR", "warning")

                    for p_idx, part_tuple in enumerate(parts, 1):
                        mid, src_part_name, src_part_size = part_tuple[0], part_tuple[1], part_tuple[2]
                        part_meta = part_metas[p_idx - 1] if part_metas else None
                        if part_meta and src_part_size and src_part_size != part_meta.size:
                            raise MultipartError(
                                f"Parte {part_meta.index}/{part_meta.total} con tamaño "
                                f"en caché ({src_part_size}) distinto al manifiesto "
                                f"({part_meta.size}): copia cancelada")
                        msg = await state.client.get_messages(src_entity, ids=mid)
                        if not msg or not getattr(msg, "media", None):
                            raise RuntimeError(f"No se encontró el mensaje #{mid} ({src_part_name}) en Telegram")

                        if num_parts > 1:
                            suffix_match = re.search(r"(\.\d{3,4})$", src_part_name)
                            part_suffix = suffix_match.group(1) if suffix_match else f".{p_idx:03d}"
                            base_target = get_multipart_base(target_name) or target_name
                            part_target_name = f"{base_target}{part_suffix}"
                        else:
                            part_target_name = target_name

                        orig_ref = extract_original_meta(msg) or src_part_name
                        # Si el caption origen trae manifiesto y la caché no, úsalo
                        if part_meta is None:
                            part_meta = parse_caption_meta(getattr(msg, "message", "") or "")
                        caption = build_caption(part_target_name, orig_ref, part_meta)

                        sent = await _send_copied_media_with_retries(
                            dst_entity, msg, caption, dst_topic_id, curr_queue_item, part_target_name
                        )
                        copied_sz = src_part_size or video_size(msg)
                        cache_add_video(dst_chat_id, sent.id, dst_topic_id, part_target_name, copied_sz, meta=part_meta)
                        copied_any = True

                        if curr_queue_item:
                            curr_queue_item["percent"] = int((p_idx / num_parts) * 100)
                        if p_idx < num_parts:
                            await asyncio.sleep(0.4)

                    if curr_queue_item:
                        curr_queue_item["status"] = "Completado"
                        curr_queue_item["percent"] = 100
                        curr_queue_item["error"] = None
                    add_copy_log(f"[{item_idx}/{total_items}] Copiado: '{target_name}'", "success")

                    if item_idx < total_items:
                        await asyncio.sleep(0.5)

                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    err_txt = public_error(e)
                    if curr_queue_item:
                        curr_queue_item["status"] = "Error"
                        curr_queue_item["error"] = err_txt
                    add_copy_log(f"Error copiando '{target_name}': {err_txt}", "error")

            if copied_any:
                cfg = load_app_config()
                if cfg.get("owner_chat_id"):
                    spawn_task(push_cloud_cache_backup(manual=False))

            total_elapsed = max(time.monotonic() - started_total, 0.001)
            has_errors = any(it.get("status") == "Error" for it in copy_state.get("queue", []))
            if has_errors:
                copy_state["status"] = "Finalizado con errores"
                add_copy_log(f"[FIN] Copias finalizadas con errores en {total_elapsed:.0f}s.", "warning")
            else:
                copy_state["status"] = "Finalizado OK"
                add_copy_log(f"[FIN] Todas las copias finalizadas con éxito en {total_elapsed:.0f}s.", "success")
            copy_state["percent"] = 100

        except asyncio.CancelledError:
            add_copy_log("Copia cancelada por el usuario.", "warning")
            copy_state["status"] = "Cancelado"
            for it in copy_state.get("queue", []):
                if it.get("status") not in ("Completado", "Error"):
                    it["status"] = "Cancelado"
        except Exception as e:
            err_msg = public_error(e)
            add_copy_log(f"Error en el proceso de copia: {err_msg}", "error")
            copy_state["status"] = f"Error: {err_msg}"
            copy_state["error"] = err_msg
            for it in copy_state.get("queue", []):
                if it.get("status") not in ("Completado", "Error"):
                    it["status"] = "Error"
                    it["error"] = err_msg
        finally:
            copy_state["active"] = False
            state.active_copy_task = None


    @app.post("/api/copy")
    async def start_copy(itemsJson: str = Form(...)):
        """Inicia una cola de copias server-side entre canales o temas de Telegram."""
        if state.active_copy_task and not state.active_copy_task.done():
            raise HTTPException(409, "Ya hay una copia en curso")
        if not state.client or not state.client.is_connected():
            raise HTTPException(503, "El cliente de Telegram no está conectado")

        try:
            raw_items = json.loads(itemsJson)
        except Exception:
            raise HTTPException(400, "Formato JSON de elementos inválido")

        if not isinstance(raw_items, list) or not raw_items:
            raise HTTPException(400, "Debes seleccionar al menos un vídeo para copiar")
        validate_queue_items(raw_items)

        items_to_copy = []
        cached_by_chat = {}

        for it in raw_items:
            src_chat = validate_chat(str(it.get("sourceChatId", "")))
            dst_chat, dst_topic = validate_target(str(it.get("destChatId", "")), it.get("destTopicId"))
            target_name = sanitize_name(str(it.get("targetName") or it.get("sourceName") or "").strip())
            if not target_name:
                raise HTTPException(400, "El nombre destino no puede estar vacío")
            src_name = str(it.get("sourceName") or target_name).strip()

            if str(src_chat) not in cached_by_chat:
                _, cached_by_chat[str(src_chat)] = read_cached(str(src_chat))
            cached_videos = cached_by_chat[str(src_chat)]

            parts = []
            total_size = 0
            raw_mids = it.get("msgIds")
            if isinstance(raw_mids, list) and raw_mids:
                for m_id in raw_mids:
                    item_val = cached_videos.get(str(m_id))
                    if item_val and len(item_val) >= 2:
                        vsize = item_val[2] if len(item_val) > 2 else 0
                        parts.append(_video_entry(m_id, item_val))
                        total_size += vsize
                    else:
                        parts.append((int(m_id), src_name, 0, None))
            else:
                src_topic = None
                if it.get("sourceTopicId") is not None and str(it.get("sourceTopicId")).strip() not in ("", "null"):
                    try:
                        src_topic = int(it["sourceTopicId"])
                    except ValueError:
                        src_topic = None
                base = get_multipart_base(src_name) or src_name
                for mid_str, item_val in cached_videos.items():
                    if len(item_val) < 2:
                        continue
                    if src_topic is not None and item_val[0] != src_topic:
                        continue
                    v_base = get_multipart_base(item_val[1]) or item_val[1]
                    if v_base.lower() == base.lower():
                        vsize = item_val[2] if len(item_val) > 2 else 0
                        parts.append(_video_entry(mid_str, item_val))
                        total_size += vsize

            if not parts:
                raise HTTPException(404, f"No se encontró el vídeo origen '{src_name}' en caché")

            parts.sort(key=lambda x: natural_sort_key(x[1]))
            items_to_copy.append({
                "id": it.get("id") or f"cp_{uuid.uuid4().hex[:8]}",
                "source_chat_id": src_chat,
                "dest_chat_id": dst_chat,
                "dest_topic_id": dst_topic,
                "source_name": src_name,
                "target_name": target_name,
                "dest_label": str(it.get("destLabel") or ""),
                "parts": parts,
                "size": int(it.get("size") or 0) or total_size,
            })

        queue_items = [
            {
                "id": item["id"],
                "sourceName": item["source_name"],
                "targetName": item["target_name"],
                "destChatId": str(item["dest_chat_id"]),
                "destTopicId": str(item["dest_topic_id"]) if item["dest_topic_id"] is not None else None,
                "destLabel": item["dest_label"],
                "parts": len(item["parts"]),
                "size": item["size"],
                "status": "Pendiente",
                "percent": 0,
                "error": None,
            }
            for item in items_to_copy
        ]

        copy_state["logs"].clear()
        copy_state["status"] = "Iniciando copia..."
        copy_state["percent"] = 0
        copy_state["current_file"] = ""
        copy_state["file_index"] = 0
        copy_state["total_files"] = len(items_to_copy)
        copy_state["error"] = None
        copy_state["active"] = True
        copy_state["queue"] = queue_items

        state.active_copy_task = spawn_task(run_copy_task(items_to_copy))
        return {"ok": True, "total_items": len(items_to_copy)}


    @app.post("/api/cancel_copy")
    async def cancel_copy():
        if state.active_copy_task and not state.active_copy_task.done():
            state.active_copy_task.cancel()
            add_copy_log("Cancelación de copia solicitada por el usuario.", "warning")
            return {"ok": True, "message": "Copia cancelada"}
        return {"ok": False, "message": "No hay copias activas"}


    @app.post("/api/clear_copies")
    async def clear_copies(mode: Optional[str] = Form("completed")):
        if mode == "all":
            if copy_state.get("active"):
                copy_state["queue"] = [
                    it for it in copy_state.get("queue", [])
                    if it.get("status", "").startswith("Copiando")
                    or it.get("status", "").startswith("Esperando")
                ]
            else:
                copy_state["queue"] = []
        else:
            copy_state["queue"] = [
                it for it in copy_state.get("queue", [])
                if it.get("status") != "Completado"
            ]
        return {"ok": True, "queue": copy_state["queue"]}


    def _build_copy_progress_payload() -> dict:
        return _with_status_codes({
            "active": copy_state["active"],
            "status": copy_state["status"],
            "percent": copy_state["percent"],
            "current_file": copy_state["current_file"],
            "file_index": copy_state["file_index"],
            "total_files": copy_state["total_files"],
            "queue": copy_state.get("queue", []),
            "error": copy_state["error"],
            "logs": copy_state["logs"][-25:],
        }, "copy")


    @app.get("/api/copy_progress")
    async def get_copy_progress():
        return _build_copy_progress_payload()


    @app.get("/api/copy_progress/stream")
    async def stream_copy_progress(request: Request):
        """Emite eventos SSE con el progreso en tiempo real de las copias en cola."""
        async def event_generator():
            idle_cycles = 0
            try:
                while True:
                    if await request.is_disconnected():
                        break

                    payload = _build_copy_progress_payload()
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

                    if not payload["active"]:
                        idle_cycles += 1
                        if idle_cycles >= 2:
                            break

                    await asyncio.sleep(0.4)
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

    return {k: v for k, v in list(locals().items()) if k not in ("app", "_helpers")}
