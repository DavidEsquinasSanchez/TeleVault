"""Rutas y motor de descargas.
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
    # ---------------------------------------------------------------------------
    # UTILIDADES Y MOTOR DE DESCARGA
    # ---------------------------------------------------------------------------


    def detect_container_format(file_path: str) -> Optional[str]:
        """Detecta la extensión real del contenedor de vídeo analizando los magic bytes de cabecera."""
        try:
            with open(file_path, "rb") as f:
                header = f.read(16384)
            if len(header) < 12:
                return None
            # EBML (Matroska / WebM)
            if header.startswith(b"\x1a\x45\xdf\xa3"):
                if b"webm" in header[:64].lower():
                    return ".webm"
                return ".mkv"
            # AVI (RIFF .... AVI )
            if header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"AVI ":
                return ".avi"
            # MP4 / QuickTime MOV / M4V
            if b"ftyp" in header[:32]:
                idx = header.find(b"ftyp")
                brand = header[idx+4:idx+8]
                if brand in (b"qt  ", b"moov"):
                    return ".mov"
                return ".mp4"
            # FLV
            if header.startswith(b"FLV"):
                return ".flv"
            # WMV / ASF
            if header.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"):
                return ".wmv"
            # MPEG-TS (sync byte 0x47 con periodicidad de 188 o 204 bytes)
            if header[0] == 0x47 and len(header) >= 376 and header[188] == 0x47:
                return ".ts"
            # MPEG-1 / MPEG-2 Program Stream (.mpg / .mpeg)
            if header.startswith(b"\x00\x00\x01\xba"):
                return ".mpg"
        except Exception as e:
            log.warning("No se pudo inspeccionar cabecera binaria de '%s': %s", file_path, e)
        return None


    def extract_original_meta(msg) -> Optional[str]:
        """Extrae el nombre original guardado en el caption de Telegram si existe ([orig:...])."""
        caption = (getattr(msg, "message", "") or "").strip()
        m = re.search(r"\[orig:(.*?)\]", caption)
        if m:
            return m.group(1).strip()
        return None


    def resolve_final_name(msg, current_name: str, file_path: str) -> str:
        """
        Restaura el nombre o la extensión original si difiere:
        1) De los metadatos [orig:...] guardados en Telegram (para archivos subidos con esta versión).
        2) De la inspección de cabecera binaria (para archivos existentes o sin etiqueta).
        3) Del nombre de archivo adjunto en Telegram (DocumentAttributeFilename).
        4) Si no tiene ninguna extensión previa, asigna '.mkv' por defecto.
        """
        target_ext = None
        orig_meta = extract_original_meta(msg) if msg else None
        if orig_meta:
            _, ext = os.path.splitext(orig_meta)
            if ext and ext.lower() in ALLOWED_DOWNLOAD_EXTENSIONS:
                target_ext = ext.lower()
                add_download_log(f"Formato reconocido por metadatos de Telegram: {target_ext}", "info")
            elif ext:
                add_download_log(f"Extensión de metadatos no permitida, se ignora: {ext.lower()}", "warning")

        if not target_ext:
            detected = detect_container_format(file_path)
            if detected:
                target_ext = detected.lower()
                add_download_log(f"Formato detectado por firma binaria (Magic Bytes): {target_ext}", "info")

        if not target_ext and msg:
            doc = getattr(msg, "document", None)
            for attr in (getattr(doc, "attributes", []) or []):
                if isinstance(attr, types.DocumentAttributeFilename) and attr.file_name:
                    _, ext = os.path.splitext(attr.file_name)
                    if ext and ext.lower() in ALLOWED_DOWNLOAD_EXTENSIONS:
                        target_ext = ext.lower()
                        add_download_log(f"Formato obtenido del nombre adjunto en Telegram: {target_ext}", "info")
                        break

        base, cur_ext = os.path.splitext(current_name)
        if not target_ext and not cur_ext:
            target_ext = ".mkv"
            add_download_log(f"Sin extensión previa ni formato detectado; asignando extensión por defecto: {target_ext}", "info")

        if target_ext:
            if cur_ext.lower() != target_ext:
                restored = f"{base}{target_ext}" if cur_ext else f"{current_name}{target_ext}"
                add_download_log(f"Restaurando formato original: '{current_name}' -> '{restored}'", "info")
                return sanitize_download_name(restored, fallback_ext=target_ext)

        return sanitize_download_name(current_name, fallback_ext=target_ext or ".bin")


    def _validate_parts_integrity(parts, label: str):
        """
        Si alguna parte trae manifiesto, todas deben traerlo y el conjunto debe
        estar completo y sin duplicados. Devuelve (metas|None, 'verified'|'unverified').
        """
        metas = [part[3] if len(part) > 3 else None for part in parts]
        if not any(metas):
            if len(parts) > 1:
                log.warning("[INTEGRIDAD] '%s' es un fragmentado antiguo sin manifiesto: "
                            "se procesa SIN VERIFICAR", label)
            return None, "unverified"
        if not all(metas):
            missing = [parts[i][1] for i, m in enumerate(metas) if m is None]
            raise MultipartError(
                f"Conjunto multipart incompleto de '{label}': faltan manifiestos en "
                f"{', '.join(missing)}; no se procesa para no mezclar versiones")
        ordered = validate_part_set(metas)
        # ordenar las partes según el índice del manifiesto
        parts_sorted = [part for _, part in sorted(zip(metas, parts), key=lambda x: x[0].index)]
        parts[:] = parts_sorted
        return ordered, "verified"


    async def run_download_task(chat_id: int, items_to_download: list, default_dest_dir: Optional[Path] = None):
        started_total = time.monotonic()
        total_items = len(items_to_download)
        add_download_log(f"[INICIO DESCARGA] {total_items} elemento(s)", "info")
        download_state["active"] = True
        download_state["error"] = None
        download_state["total_files"] = total_items

        try:
            for item_idx, item in enumerate(items_to_download, 1):
                download_state["file_index"] = item_idx
                target_name = item["final_name"]
                parts = item["parts"]
                num_parts = len(parts)

                item_dest_dir = Path(item.get("dest_dir") or default_dest_dir)
                dest_dir = item_dest_dir
                download_state["dest_dir"] = str(dest_dir)
                remember_download_dir(dest_dir)

                item_chat_id = item.get("chat_id", chat_id)
                entity = await state.client.get_entity(item_chat_id)

                curr_queue_item = None
                if item_idx - 1 < len(download_state.get("queue", [])):
                    curr_queue_item = download_state["queue"][item_idx - 1]
                    curr_queue_item["status"] = "Descargando"
                    curr_queue_item["current_part"] = 1
                    curr_queue_item["percent"] = 0
                    curr_queue_item["dest"] = str(dest_dir)

                part_suffix = f" ({num_parts} volúmenes)" if num_parts > 1 else ""
                add_download_log(f"[{item_idx}/{total_items}] Preparando descarga: '{target_name}'{part_suffix} -> '{dest_dir}'", "info")

                downloaded_temp_files = []
                first_msg = None

                try:
                    part_metas, integrity = _validate_parts_integrity(parts, target_name)
                    num_parts = len(parts)
                    if curr_queue_item:
                        curr_queue_item["integrity"] = integrity
                    if integrity == "unverified" and num_parts > 1:
                        add_download_log(
                            f"'{target_name}' es un fragmentado antiguo sin manifiesto: "
                            "descarga SIN VERIFICAR", "warning")
                    for p_idx, part_info in enumerate(parts, 1):
                        mid = part_info[0]
                        pname = part_info[1]
                        msg = await state.client.get_messages(entity, ids=mid)
                        if not msg or not getattr(msg, "media", None):
                            raise RuntimeError(f"No se encontró el mensaje #{mid} ({pname}) en Telegram")

                        if first_msg is None:
                            first_msg = msg

                        msg_sz = video_size(msg)
                        if msg_sz > 0:
                            try:
                                update_cache_entry(str(item_chat_id), lambda e: (
                                    e.get("videos", {}).get(str(mid)) and len(e["videos"][str(mid)]) >= 2 and (
                                        e["videos"][str(mid)].__setitem__(2, msg_sz) if len(e["videos"][str(mid)]) > 2 else e["videos"][str(mid)].append(msg_sz)
                                    )
                                ))
                            except Exception:
                                pass

                        if curr_queue_item and (not curr_queue_item.get("size") or curr_queue_item.get("size") == 0):
                            total_parts_sz = sum(p[2] if len(p) > 2 and p[2] > 0 else (msg_sz if p[0] == mid else 0) for p in parts)
                            curr_queue_item["size"] = total_parts_sz or msg_sz

                        parts_dir = dest_dir / ".televault-parts"
                        parts_dir.mkdir(parents=True, exist_ok=True)
                        temp_part = parts_dir / f"{item_chat_id}_{mid}.part"
                        downloaded_temp_files.append(temp_part)
                        expected_size = (part_metas[p_idx - 1].size if part_metas
                                         else (part_info[2] if len(part_info) > 2 else 0))
                        if temp_part.is_file() and expected_size and temp_part.stat().st_size == expected_size:
                            if part_metas:
                                try:
                                    await asyncio.to_thread(verify_part_file, str(temp_part), part_metas[p_idx - 1])
                                except Exception:
                                    temp_part.unlink(missing_ok=True)
                                else:
                                    add_download_log(f"Parte {p_idx}/{num_parts} ya descargada y verificada, se reutiliza", "success")
                                    continue
                            else:
                                add_download_log(f"Parte {p_idx}/{num_parts} ya descargada (sin verificar), se reutiliza", "warning")
                                continue
                        ensure_free_space(dest_dir, expected_size or msg_sz or 0)

                        state.download_tracker = SpeedTracker()
                        last_logged = [-10]
                        part_start = time.monotonic()

                        if curr_queue_item:
                            curr_queue_item["current_part"] = p_idx

                        def on_progress(current, total):
                            pct = int(current * 100 / total) if total else 0
                            spd = None
                            eta = None
                            if state.download_tracker:
                                state.download_tracker.add(current, total)
                                eta = state.download_tracker.eta()
                                spd = state.download_tracker.speed()

                            download_state["percent"] = pct
                            download_state["eta"] = eta
                            download_state["speed"] = spd

                            part_info = f" (Parte {p_idx}/{num_parts})" if num_parts > 1 else ""
                            status_str = f"Descargando{part_info}: {pct}%"
                            if spd:
                                status_str += f" · {spd / 1e6:.1f} MB/s"
                            if eta is not None:
                                status_str += f" · quedan {eta}s"
                            download_state["status"] = status_str
                            download_state["current_file"] = f"{target_name}{part_info}"

                            if curr_queue_item:
                                curr_queue_item["percent"] = pct
                                curr_queue_item["speed"] = spd
                                curr_queue_item["eta"] = eta
                                curr_queue_item["status"] = status_str

                            if pct - last_logged[0] >= 10 or pct == 100:
                                last_logged[0] = pct
                                log.info("Descargando '%s'%s: %s%% (%s / %s bytes)", target_name, part_info, pct, current, total)

                        add_download_log(f"Descargando parte {p_idx}/{num_parts}: '{pname}'...", "info")
                        await state.client.download_media(msg, file=str(temp_part), progress_callback=on_progress)
                        part_elapsed = max(time.monotonic() - part_start, 0.001)
                        part_size = temp_part.stat().st_size
                        speed_mb = part_size / part_elapsed / 1e6
                        add_download_log(f"Completada parte {p_idx}/{num_parts}: '{pname}' en {part_elapsed:.0f}s ({speed_mb:.1f} MB/s)", "info")
                        if part_metas:
                            await asyncio.to_thread(
                                verify_part_file, str(temp_part), part_metas[p_idx - 1])
                            add_download_log(
                                f"Parte {p_idx}/{num_parts} verificada (SHA-256)", "success")

                    # Unión de volúmenes si fue fraccionado
                    if num_parts > 1:
                        download_state["status"] = f"Uniendo {num_parts} volúmenes..."
                        if curr_queue_item:
                            curr_queue_item["status"] = f"Uniendo {num_parts} volúmenes..."
                        add_download_log(f"Uniendo {num_parts} volúmenes en un único contenedor...", "info")
                        part_files = list(downloaded_temp_files)
                        merged_tmp = dest_dir / f".tmp_merged_{uuid.uuid4().hex[:8]}.tmp"
                        # Registrar merged_tmp ANTES de abrirlo para garantizar limpieza si se cancela o falla
                        downloaded_temp_files.append(merged_tmp)
                        if part_metas:
                            # Unión verificada: cada parte y el SHA-256 total
                            await asyncio.to_thread(
                                join_parts, [str(x) for x in part_files],
                                part_metas, str(merged_tmp))
                            add_download_log(
                                "Archivo unido y verificado (SHA-256 total correcto)", "success")
                            for pth in part_files:
                                if _safe_unlink(pth) and pth in downloaded_temp_files:
                                    downloaded_temp_files.remove(pth)
                        else:
                            def _join_unverified():
                                with open(merged_tmp, "wb") as f_out:
                                    for pth in part_files:
                                        with open(pth, "rb") as f_in:
                                            shutil.copyfileobj(f_in, f_out, length=16*1024*1024)
                            await asyncio.to_thread(_join_unverified)
                            for pth in part_files:
                                if _safe_unlink(pth) and pth in downloaded_temp_files:
                                    downloaded_temp_files.remove(pth)
                        assembly_file = merged_tmp
                    else:
                        assembly_file = downloaded_temp_files[0]

                    # Contenedor 7z (fraccionado desde la v3.19.0): sacar el vídeo de dentro
                    if sevenzip.is_sevenzip(assembly_file):
                        download_state["status"] = "Extrayendo el vídeo del contenedor 7z..."
                        if curr_queue_item:
                            curr_queue_item["status"] = "Extrayendo el vídeo del contenedor 7z..."
                        add_download_log("Contenedor 7z verificado: extrayendo el vídeo...", "info")
                        extracted_tmp = dest_dir / f".tmp_extract_{uuid.uuid4().hex[:8]}.tmp"
                        downloaded_temp_files.append(extracted_tmp)
                        extract_info = await asyncio.to_thread(
                            sevenzip.extract_single, str(assembly_file), str(extracted_tmp))
                        add_download_log(
                            f"Vídeo extraído: '{extract_info['name']}' "
                            f"({extract_info['size'] / (1024 * 1024):.1f} MB)", "success")
                        if assembly_file in downloaded_temp_files:
                            downloaded_temp_files.remove(assembly_file)
                        _safe_unlink(assembly_file)
                        assembly_file = extracted_tmp

                    # Restaurar formato original si difiere
                    final_name = resolve_final_name(first_msg, target_name, str(assembly_file))
                    final_dest_path = safe_destination(dest_dir, final_name)
                    final_name = final_dest_path.name

                    if final_dest_path.exists():
                        base_stem, ext = os.path.splitext(final_name)
                        counter = 1
                        while final_dest_path.exists():
                            final_dest_path = safe_destination(dest_dir, f"{base_stem} ({counter}){ext}")
                            counter += 1
                        final_name = final_dest_path.name

                    assembly_file.replace(final_dest_path)
                    downloaded_temp_files.clear()
                    try:
                        (dest_dir / ".televault-parts").rmdir()
                    except Exception:
                        pass

                    if curr_queue_item:
                        curr_queue_item["name"] = final_name
                        curr_queue_item["status"] = "Finalizado OK"
                        curr_queue_item["percent"] = 100
                        curr_queue_item["speed"] = None
                        curr_queue_item["eta"] = None

                    add_download_log(f"[ÉXITO] Guardado archivo completo: '{final_name}'", "success")

                except (asyncio.CancelledError, Exception) as e:
                    for p in list(downloaded_temp_files):
                        if isinstance(p, Path) and p.is_file() and ".tmp_merged_" in p.name:
                            _safe_unlink(p)
                    downloaded_temp_files.clear()
                    if isinstance(e, asyncio.CancelledError):
                        raise
                    if curr_queue_item:
                        curr_queue_item["status"] = "Error"
                        curr_queue_item["error"] = str(e)
                    add_download_log(f"Error descargando '{target_name}': {public_error(e)}", "error")

            total_elapsed = max(time.monotonic() - started_total, 0.001)
            has_errors = any(it.get("status") == "Error" for it in download_state.get("queue", []))
            if has_errors:
                download_state["status"] = "Finalizado con errores"
                add_download_log(f"[FIN] Descargas finalizadas con errores en {total_elapsed:.0f}s.", "warning")
            else:
                download_state["status"] = "Finalizado OK"
                add_download_log(f"[FIN] Todas las descargas finalizadas con éxito en {total_elapsed:.0f}s.", "success")
            download_state["percent"] = 100
            download_state["speed"] = None
            download_state["eta"] = None

        except asyncio.CancelledError:
            add_download_log("Descarga cancelada.", "warning")
            download_state["status"] = "Cancelado"
            download_state["speed"] = None
            download_state["eta"] = None
            for it in download_state.get("queue", []):
                if it.get("status") not in ("Finalizado OK", "Completado", "Error"):
                    it["status"] = "Cancelado"
        except Exception as e:
            err_msg = public_error(e)
            add_download_log(f"Error en la descarga: {err_msg}", "error")
            download_state["status"] = f"Error: {err_msg}"
            download_state["error"] = err_msg
            download_state["speed"] = None
            download_state["eta"] = None
            for it in download_state.get("queue", []):
                if it.get("status") not in ("Finalizado OK", "Completado", "Error"):
                    it["status"] = "Error"
                    it["error"] = err_msg
        finally:
            download_state["active"] = False
            state.active_download_task = None


    @app.post("/api/select_folder")
    async def select_folder():
        """Abre el selector nativo de carpetas de Windows para elegir dónde guardar los vídeos."""
        if dialog_lock.locked():
            raise HTTPException(409, "Ya hay un selector abierto")
        async with dialog_lock:
            try:
                folder = await asyncio.to_thread(_run_folder_dialog)
            except Exception as e:
                log.error("Selector de carpetas: %s", public_error(e))
                raise HTTPException(500, "No se pudo abrir el selector de carpetas")
        return {"folder": folder or ""}


    @app.post("/api/download")
    async def start_download(
        destFolder: Optional[str] = Form(None),
        chatId: Optional[str] = Form(None),
        topicId: Optional[str] = Form(None),
        videoName: Optional[str] = Form(None),
        itemsJson: Optional[str] = Form(None),
    ):
        if state.active_download_task and not state.active_download_task.done():
            raise HTTPException(409, "Ya hay una descarga en curso")

        folder_path = Path(destFolder) if destFolder and destFolder.strip() else None

        items_to_download = []
        default_chat = None

        # 1) Si se envía una lista estructurada de elementos (desde la tabla de descargas)
        if itemsJson and itemsJson.strip():
            try:
                raw_items = json.loads(itemsJson)
            except Exception:
                raise HTTPException(400, "Formato JSON de items inválido")

            raw_items = validate_queue_items(raw_items)
            for it in raw_items:
                c_id = validate_chat(it["chatId"])
                if default_chat is None:
                    default_chat = c_id
                t_id = None
                if it.get("topicId") is not None and str(it["topicId"]).strip() and str(it["topicId"]) != "null":
                    try:
                        t_id = int(it["topicId"])
                    except ValueError:
                        t_id = None
                v_name = str(it.get("videoName", "")).strip()
                base = get_multipart_base(v_name) or v_name

                raw_dest = it.get("dest") or (str(folder_path) if folder_path else "")
                if not raw_dest or not Path(raw_dest).is_dir():
                    raise HTTPException(400, f"La carpeta de destino no existe o no es válida: '{raw_dest}'")
                it_dest_path = Path(raw_dest)

                _, cached_videos = read_cached(str(c_id))
                parts = []
                item_total_size = 0
                for mid, item_val in cached_videos.items():
                    tid = item_val[0]
                    vn = item_val[1]
                    vsize = item_val[2] if len(item_val) > 2 else 0
                    if t_id is not None and tid != t_id:
                        continue
                    vn_base = get_multipart_base(vn) or vn
                    if vn_base.lower() == base.lower():
                        parts.append(_video_entry(mid, item_val))
                        item_total_size += vsize

                if parts:
                    parts.sort(key=lambda x: natural_sort_key(x[1]))
                    items_to_download.append({
                        "id": it.get("id"),
                        "final_name": base,
                        "original_name": v_name,
                        "parts": parts,
                        "size": int(it.get("size") or 0) or item_total_size,
                        "chat_id": c_id,
                        "topic_id": t_id,
                        "dest_dir": it_dest_path
                    })

            if not items_to_download:
                raise HTTPException(404, "No se encontraron vídeos válidos en Telegram para los elementos seleccionados")

        # 2) Si se solicita un vídeo concreto directamente
        elif videoName and videoName != "null" and videoName.strip():
            if not chatId:
                raise HTTPException(400, "Falta chatId")
            if not folder_path or not folder_path.is_dir():
                raise HTTPException(400, f"La carpeta de destino no existe: {destFolder}")
            chat = validate_chat(chatId)
            default_chat = chat
            topic = int(topicId) if topicId and topicId != "null" and topicId.strip() else None
            _, cached_videos = read_cached(str(chat))
            target_name = videoName.strip()
            base = get_multipart_base(target_name) or target_name

            parts = []
            item_total_size = 0
            for mid, item_val in cached_videos.items():
                tid = item_val[0]
                vname = item_val[1]
                vsize = item_val[2] if len(item_val) > 2 else 0
                if topic is not None and tid != topic:
                    continue
                v_base = get_multipart_base(vname) or vname
                if v_base.lower() == base.lower():
                    parts.append(_video_entry(mid, item_val))
                    item_total_size += vsize

            if not parts:
                raise HTTPException(404, f"No se encontró el vídeo '{videoName}' en Telegram")

            parts.sort(key=lambda x: natural_sort_key(x[1]))
            items_to_download = [{
                "id": None,
                "final_name": base,
                "original_name": target_name,
                "parts": parts,
                "size": item_total_size,
                "chat_id": chat,
                "topic_id": topic,
                "dest_dir": folder_path
            }]

        # 3) Si se solicita descargar todo un tema directamente
        elif topicId is not None and chatId is not None:
            if not folder_path or not folder_path.is_dir():
                raise HTTPException(400, f"La carpeta de destino no existe: {destFolder}")
            chat = validate_chat(chatId)
            default_chat = chat
            topic = int(topicId)
            _, cached_videos = read_cached(str(chat))
            logical_dict = {}
            logical_sizes = {}
            for mid, item_val in cached_videos.items():
                tid = item_val[0]
                vname = item_val[1]
                vsize = item_val[2] if len(item_val) > 2 else 0
                if tid != topic:
                    continue
                base = get_multipart_base(vname) or vname
                logical_dict.setdefault(base, []).append(_video_entry(mid, item_val))
                logical_sizes[base] = logical_sizes.get(base, 0) + vsize

            if not logical_dict:
                raise HTTPException(404, "No hay vídeos para descargar en este tema")

            for base in sorted(logical_dict.keys(), key=episode_sort_key):
                parts = sorted(logical_dict[base], key=lambda x: episode_sort_key(x[1]))
                items_to_download.append({
                    "id": None,
                    "final_name": base,
                    "original_name": base,
                    "parts": parts,
                    "size": logical_sizes.get(base, 0),
                    "chat_id": chat,
                    "topic_id": topic,
                    "dest_dir": folder_path
                })

        else:
            raise HTTPException(400, "Debes especificar elementos para descargar")

        queue_items = []
        for idx, item in enumerate(items_to_download, 1):
            item_dest_str = str(item.get("dest_dir", folder_path or ""))
            queue_items.append({
                "id": item.get("id") or f"dl_{idx}_{uuid.uuid4().hex[:6]}",
                "name": item["final_name"],
                "original_name": item.get("original_name") or item["final_name"],
                "chatId": item.get("chat_id", default_chat),
                "topicId": item.get("topic_id"),
                "parts": len(item["parts"]),
                "size": item.get("size", 0),
                "current_part": 0,
                "integrity": "verified" if item["parts"] and all(len(x) > 3 and x[3] for x in item["parts"]) else "unverified",
                "status": "Pendiente",
                "percent": 0,
                "speed": None,
                "eta": None,
                "dest": item_dest_str,
                "error": None
            })

        download_state["logs"].clear()
        download_state["status"] = "Iniciando descarga..."
        download_state["percent"] = 0
        download_state["speed"] = None
        download_state["eta"] = None
        download_state["active"] = True
        download_state["dest_dir"] = str(queue_items[0]["dest"]) if queue_items else ""
        download_state["queue"] = queue_items

        state.active_download_task = spawn_task(run_download_task(default_chat or 0, items_to_download, folder_path))
        return {"ok": True, "total_items": len(items_to_download)}


    @app.post("/api/cancel_download")
    async def cancel_download():
        if state.active_download_task and not state.active_download_task.done():
            state.active_download_task.cancel()
            add_download_log("Cancelación de descarga solicitada por el usuario.", "warning")
            return {"ok": True, "message": "Descarga cancelada"}
        return {"ok": False, "message": "No hay descargas activas"}


    @app.post("/api/clear_downloads")
    async def clear_downloads(mode: Optional[str] = Form("completed")):
        if mode == "all":
            if download_state.get("active"):
                download_state["queue"] = [
                    it for it in download_state.get("queue", [])
                    if it.get("status", "").startswith("Descargando")
                    or it.get("status", "").startswith("Uniendo")
                ]
            else:
                download_state["queue"] = []
        else:
            download_state["queue"] = [
                it for it in download_state.get("queue", [])
                if it.get("status") != "Finalizado OK" and it.get("status") != "Completado"
            ]
        return {"ok": True, "queue": download_state["queue"]}



    # Estados por código (Fase 8): la API expone status_code estable y el
    # frontend traduce al pintar; "status" textual se mantiene por compatibilidad.
    STATUS_CODES = ("pending", "uploading", "downloading", "copying",
                    "completed", "error", "paused", "cancelled")
    _progress_seq = {"download": 0, "copy": 0}


    def status_code_of(status: str) -> str:
        s = (status or "").strip().lower()
        if s.startswith(("descargando", "downloading")):
            return "downloading"
        if s.startswith(("subiendo", "preparando", "enviando", "reintentando",
                         "uploading")):
            return "uploading"
        if s.startswith(("copiando", "copying")):
            return "copying"
        if s.startswith(("completado", "finalizado", "subido ok", "completed")):
            return "completed"
        if s.startswith(("error", "fallo")):
            return "error"
        if s.startswith(("pausado", "pausa", "paused")):
            return "paused"
        if s.startswith(("cancelado", "cancelando", "cancelled")):
            return "cancelled"
        return "pending"


    def _with_status_codes(payload: dict, channel: str) -> dict:
        _progress_seq[channel] += 1
        payload = dict(payload)
        payload["seq"] = _progress_seq[channel]
        payload["status_code"] = status_code_of(payload.get("status", ""))
        payload["queue"] = [
            {**item, "status_code": status_code_of(item.get("status", ""))}
            if isinstance(item, dict) else item
            for item in payload.get("queue", [])
        ]
        return payload

    @app.get("/api/download_progress")
    async def get_download_progress():
        return _with_status_codes({
            "active": download_state["active"],
            "status": download_state["status"],
            "percent": download_state["percent"],
            "eta": download_state["eta"],
            "speed": download_state.get("speed"),
            "current_file": download_state["current_file"],
            "file_index": download_state["file_index"],
            "total_files": download_state["total_files"],
            "dest_dir": download_state.get("dest_dir", ""),
            "queue": download_state.get("queue", []),
            "error": download_state["error"],
            "logs": download_state["logs"][-25:]
        }, "download")


    @app.get("/api/download_progress/stream")
    async def stream_download_progress(request: Request):
        """Emite eventos SSE con el progreso en tiempo real de las descargas en cola."""
        async def event_generator():
            idle_cycles = 0
            try:
                while True:
                    if await request.is_disconnected():
                        break

                    payload = {
                        "active": download_state["active"],
                        "status": download_state["status"],
                        "percent": download_state["percent"],
                        "eta": download_state["eta"],
                        "speed": download_state.get("speed"),
                        "current_file": download_state["current_file"],
                        "file_index": download_state["file_index"],
                        "total_files": download_state["total_files"],
                        "dest_dir": download_state.get("dest_dir", ""),
                        "queue": download_state.get("queue", []),
                        "error": download_state["error"],
                        "logs": download_state["logs"][-25:]
                    }
                    payload = _with_status_codes(payload, "download")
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
    return {k: v for k, v in list(locals().items()) if k not in ("app", "_helpers")}
