// js/downloads.js — pestaña y tabla de descargas
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

// ------------------------------------------------- Pestañas y Tabla de Descargas
function switchTab(tab) {
    currentTab = tab;
    if (tabUploads) tabUploads.classList.toggle('active', tab === 'uploads');
    if (tabDownloads) tabDownloads.classList.toggle('active', tab === 'downloads');
    if (tabCopies) tabCopies.classList.toggle('active', tab === 'copies');

    if (uploadsWrapper) uploadsWrapper.classList.toggle('hidden', tab !== 'uploads');
    if (downloadsWrapper) downloadsWrapper.classList.toggle('hidden', tab !== 'downloads');
    if (copiesWrapper) copiesWrapper.classList.toggle('hidden', tab !== 'copies');

    if (tab === 'uploads') {
        validateForm();
        checkUploadButtonState();
    } else if (tab === 'downloads') {
        checkDownloadButtonState();
    } else if (tab === 'copies') {
        refreshCopySelectors();
        checkCopyButtonState();
    }
}

if (tabUploads) tabUploads.addEventListener('click', () => switchTab('uploads'));
if (tabDownloads) tabDownloads.addEventListener('click', () => switchTab('downloads'));
if (tabCopies) tabCopies.addEventListener('click', () => switchTab('copies'));

function updateBadges() {
    if (badgeUploads) badgeUploads.textContent = filesToUpload.length;
    if (badgeDownloads) {
        badgeDownloads.textContent = downloadsList.length;
        if (isDownloading) {
            badgeDownloads.classList.add('badge-active-pulse');
        } else {
            badgeDownloads.classList.remove('badge-active-pulse');
        }
    }
    if (badgeCopies) {
        badgeCopies.textContent = copiesList.length;
        badgeCopies.classList.toggle('badge-active-pulse', isCopying);
    }
}

function syncHeaderCheckbox() {
    if (!checkAllDownloads) return;
    if (downloadsList.length === 0) {
        checkAllDownloads.checked = false;
        checkAllDownloads.indeterminate = false;
        return;
    }
    const allChecked = downloadsList.every(i => i.checked);
    const noneChecked = downloadsList.every(i => !i.checked);
    checkAllDownloads.checked = allChecked;
    checkAllDownloads.indeterminate = !allChecked && !noneChecked;
}

if (checkAllDownloads) {
    checkAllDownloads.addEventListener('change', () => {
        if (isDownloading) return;
        const checked = checkAllDownloads.checked;
        downloadsList.forEach(i => { i.checked = checked; });
        renderDownloadsTable();
        checkDownloadButtonState();
    });
}

function checkDownloadButtonState() {
    if (!btnDescargarContenido || !btnCancelarDescarga || !btnReintentarDescarga) return;

    const lockedMsg = getDownloadLockedMsg();

    if (isDownloading) {
        btnCancelarDescarga.disabled = false;
        btnCancelarDescarga.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.cancel_active_title', 'Cancelar descarga en curso') : 'Cancelar descarga en curso';

        btnReintentarDescarga.disabled = true;
        btnReintentarDescarga.title = lockedMsg;

        btnDescargarContenido.disabled = true;
        btnDescargarContenido.title = lockedMsg;
    } else {
        btnCancelarDescarga.disabled = true;
        btnCancelarDescarga.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.no_active_title', 'No hay ninguna descarga en curso') : 'No hay ninguna descarga en curso';

        // Reintentar: solo si al finalizar alguna descarga tuvo error
        const hasError = downloadsList.some(it => it.status === 'Error');
        btnReintentarDescarga.disabled = !hasError;
        btnReintentarDescarga.title = hasError
            ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.retry_failed_title', 'Reintentar descargas fallidas') : 'Reintentar descargas fallidas')
            : '';

        // Descargar contenido: habilitado si hay al menos un elemento marcado
        const hasChecked = downloadsList.some(it => it.checked);
        btnDescargarContenido.disabled = !hasChecked;
        btnDescargarContenido.title = hasChecked
            ? ''
            : (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.select_at_least_one', 'Selecciona al menos un vídeo de la tabla para descargar') : 'Selecciona al menos un vídeo de la tabla para descargar');
    }

    const hasCompleted = downloadsList.some(it => it.status === 'Finalizado OK' || it.status === 'Completado');
    const hasAnyItems = downloadsList.length > 0;

    if (btnClearCompletedDownloads) {
        btnClearCompletedDownloads.disabled = isDownloading || uploading || !hasCompleted;
        btnClearCompletedDownloads.title = isDownloading
            ? lockedMsg
            : (hasCompleted
                ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.clear_completed_title', 'Limpiar de la tabla los archivos descargados correctamente') : 'Limpiar de la tabla los archivos descargados correctamente')
                : '');
    }

    if (btnClearAllDownloads) {
        btnClearAllDownloads.disabled = isDownloading || uploading || !hasAnyItems;
        btnClearAllDownloads.title = isDownloading
            ? lockedMsg
            : (hasAnyItems
                ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.clear_all_title', 'Vaciar todos los archivos de la tabla de descargas') : 'Vaciar todos los archivos de la tabla de descargas')
                : '');
    }
}


function markVideoIntegrity(vTitle, grupo, videoName) {
    const integrity = (grupo && grupo.video_integrity) || {};
    const base = getCleanVideoBaseName(videoName);
    if (integrity[base] === 'unverified') {
        vTitle.textContent = `${videoName} ⚠ sin verificar`;
        vTitle.title = `${videoName} — fragmentado antiguo sin manifiesto de integridad`;
    } else if (integrity[base] === 'verified') {
        vTitle.title = `${videoName} — integridad verificable (manifiesto SHA-256)`;
    }
}

function getCleanVideoBaseName(filename) {
    if (!filename) return '';
    // Volúmenes 7z: "Peli.7z.001" -> "Peli"; partes antiguas: "Peli.mp4.001" -> "Peli.mp4"
    return filename.replace(/\.\d{3,4}$/, '').replace(/\.7z$/i, '');
}

function normalizeTopicId(topicId) {
    if (topicId === null || topicId === undefined) return null;
    const v = String(topicId).trim();
    return (v === '' || v === 'null') ? null : v;
}

// Una descarga ya en lista es la misma solo si coinciden canal, tema y nombre:
// el mismo vídeo en otro tema es otra descarga distinta.
function findExistingDownload(chatId, topicId, baseName) {
    const wantedTopic = normalizeTopicId(topicId);
    return downloadsList.find(it =>
        String(it.chatId) === String(chatId) &&
        normalizeTopicId(it.topicId) === wantedTopic &&
        (it.name || '').toLowerCase() === String(baseName || '').toLowerCase()
    );
}

// Emparejado progreso<->lista por ID + tema (y canal si viene), nunca por
// nombre: dos temas pueden tener vídeos homónimos y no deben cruzarse.
// Si el backend aún no devuelve tema, el ID único sigue siendo la clave.
function downloadProgressMatches(qItem, localItem) {
    if (!qItem || !localItem || !qItem.id || !localItem.id) return false;
    if (String(qItem.id) !== String(localItem.id)) return false;
    const qTopic = ('topicId' in qItem) ? qItem.topicId : qItem.topic_id;
    if (qTopic !== undefined && normalizeTopicId(qTopic) !== normalizeTopicId(localItem.topicId)) return false;
    const qChat = (qItem.chatId !== undefined) ? qItem.chatId : qItem.chat_id;
    if (qChat !== undefined && qChat !== null && String(qChat) !== String(localItem.chatId)) return false;
    return true;
}

async function promptAndAddVideoToDownloadList(chatId, topicId, videoName, switchTabToDownloads = true) {
    if (!videoName || isDownloading) return;
    const baseName = getCleanVideoBaseName(videoName);

    addLog(`Selecciona la carpeta donde guardar '${baseName}'...`, 'info');
    let folder;
    try {
        folder = await window.TelegramAPI.selectFolder();
    } catch (err) {
        addLog(`Error al abrir selector de carpetas: ${err.message}`, 'error');
        return;
    }

    if (!folder) {
        addLog(tvT('dyn.op_cancelled_no_folder','Operación cancelada: no se seleccionó ninguna carpeta.'), 'warning');
        return;
    }

    // Contar volúmenes y calcular tamaño en bytes
    const grupo = telegramData.find(g => String(g.id) === String(chatId));
    let partsCount = 1;
    let totalBytes = 0;
    if (grupo) {
        let vList = [];
        let vSizes = {};
        if (topicId) {
            const tema = (grupo.temas || []).find(t => String(t.id) === String(topicId));
            if (tema) {
                vList = tema.videos || [];
                vSizes = tema.video_sizes || {};
            }
        } else {
            vList = grupo.videos || [];
            vSizes = grupo.video_sizes || {};
        }
        const matching = vList.filter(vn => getCleanVideoBaseName(vn).toLowerCase() === baseName.toLowerCase());
        if (matching.length > 1) {
            partsCount = matching.length;
        }
        matching.forEach(vn => {
            if (vSizes && vSizes[vn]) {
                totalBytes += Number(vSizes[vn]) || 0;
            }
        });
    }

    const existing = findExistingDownload(chatId, topicId, baseName);
    if (existing) {
        existing.dest = folder;
        existing.checked = true;
        if (!existing.size && totalBytes > 0) existing.size = totalBytes;
        addLog(tvT('dyn.location_updated','',{name: baseName, folder}), 'info');
        if ((!existing.size || existing.size === 0) && window.TelegramAPI && window.TelegramAPI.resolveVideoSize) {
            window.TelegramAPI.resolveVideoSize(chatId, baseName, topicId).then(res => {
                if (res && res.size > 0) {
                    existing.size = res.size;
                    if (res.parts && res.parts > (existing.parts || 1)) existing.parts = res.parts;
                    renderDownloadsTable();
                }
            }).catch(() => {});
        }
    } else {
        const newItem = {
            id: 'dl_' + Date.now() + '_' + Math.random().toString(36).substr(2, 6),
            chatId: chatId,
            topicId: topicId,
            name: baseName,
            parts: partsCount,
            size: totalBytes,
            checked: true,
            status: 'Pendiente',
            percent: 0,
            speed: null,
            eta: null,
            dest: folder,
            error: null
        };
        downloadsList.push(newItem);
        const partInfo = partsCount > 1 ? ` (${partsCount} volúmenes 7z)` : '';
        addLog(tvT('dyn.added_download','',{name: baseName, part: partInfo, folder}), 'info');
        if (totalBytes === 0 && window.TelegramAPI && window.TelegramAPI.resolveVideoSize) {
            window.TelegramAPI.resolveVideoSize(chatId, baseName, topicId).then(res => {
                if (res && res.size > 0) {
                    newItem.size = res.size;
                    if (res.parts && res.parts > (newItem.parts || 1)) newItem.parts = res.parts;
                    renderDownloadsTable();
                }
            }).catch(() => {});
        }
    }

    if (switchTabToDownloads) {
        switchTab('downloads');
    }
    renderDownloadsTable();
    updateBadges();
    syncHeaderCheckbox();
    checkDownloadButtonState();
}

async function promptAndAddTopicVideosToDownloadList(chatId, topicId, topicName) {
    if (isDownloading) return;
    const grupo = telegramData.find(g => String(g.id) === String(chatId));
    if (!grupo) return;

    const isChannelDownload = (topicId === null || topicId === undefined || String(topicId).trim() === '' || String(topicId) === 'null');
    const tema = isChannelDownload ? null : (grupo.temas || []).find(t => String(t.id) === String(topicId));
    const sourceVideos = isChannelDownload ? (grupo.videos || []) : (tema ? (tema.videos || []) : []);
    const vSizes = isChannelDownload ? (grupo.video_sizes || {}) : (tema ? (tema.video_sizes || {}) : {});
    const label = topicName || (tema ? tema.nombre : grupo.nombre);
    const targetScope = isChannelDownload ? `del canal '${label}'` : `del tema '${label}'`;

    if (sourceVideos.length === 0) {
        addLog(tvT('dyn.no_videos_scope','',{scope: tvT(isChannelDownload ? 'dyn.channel_scope' : 'dyn.topic_scope',''), label}), 'warning');
        return;
    }

    addLog(tvT('dyn.choose_folder_scope','',{scope: targetScope}), 'info');
    let folder;
    try {
        folder = await window.TelegramAPI.selectFolder();
    } catch (err) {
        addLog(`Error al abrir selector de carpetas: ${err.message}`, 'error');
        return;
    }

    if (!folder) {
        addLog(tvT('dyn.op_cancelled_no_folder','Operación cancelada: no se seleccionó ninguna carpeta.'), 'warning');
        return;
    }

    const uniqueBases = new Set();
    sourceVideos.forEach(v => uniqueBases.add(getCleanVideoBaseName(v)));

    let count = 0;
    uniqueBases.forEach(baseName => {
        const matching = sourceVideos.filter(vn => getCleanVideoBaseName(vn).toLowerCase() === baseName.toLowerCase());
        const partsCount = matching.length > 1 ? matching.length : 1;
        let totalBytes = 0;
        matching.forEach(vn => {
            if (vSizes && vSizes[vn]) {
                totalBytes += Number(vSizes[vn]) || 0;
            }
        });

        const normalizedTopicId = isChannelDownload ? null : topicId;
        const existing = findExistingDownload(chatId, normalizedTopicId, baseName);
        if (existing) {
            existing.dest = folder;
            existing.checked = true;
            if (!existing.size && totalBytes > 0) existing.size = totalBytes;
            if ((!existing.size || existing.size === 0) && window.TelegramAPI && window.TelegramAPI.resolveVideoSize) {
                window.TelegramAPI.resolveVideoSize(chatId, baseName, normalizedTopicId).then(res => {
                    if (res && res.size > 0) {
                        existing.size = res.size;
                        if (res.parts && res.parts > (existing.parts || 1)) existing.parts = res.parts;
                        renderDownloadsTable();
                    }
                }).catch(() => {});
            }
        } else {
            const newItem = {
                id: 'dl_' + Date.now() + '_' + Math.random().toString(36).substr(2, 6),
                chatId: chatId,
                topicId: normalizedTopicId,
                name: baseName,
                parts: partsCount,
                size: totalBytes,
                checked: true,
                status: 'Pendiente',
                percent: 0,
                speed: null,
                eta: null,
                dest: folder,
                error: null
            };
            downloadsList.push(newItem);
            if (totalBytes === 0 && window.TelegramAPI && window.TelegramAPI.resolveVideoSize) {
                window.TelegramAPI.resolveVideoSize(chatId, baseName, normalizedTopicId).then(res => {
                    if (res && res.size > 0) {
                        newItem.size = res.size;
                        if (res.parts && res.parts > (newItem.parts || 1)) newItem.parts = res.parts;
                        renderDownloadsTable();
                    }
                }).catch(() => {});
            }
        }
        count++;
    });

    addLog(tvT('dyn.added_downloads_scope','',{count, scope: targetScope, folder}), 'success');
    switchTab('downloads');
    renderDownloadsTable();
    updateBadges();
    syncHeaderCheckbox();
    checkDownloadButtonState();
}

function renderDownloadsTable(prog = null) {
    if (!downloadsTableBody) return;

    if (!downloadsList || downloadsList.length === 0) {
        const emptyTitle = (window.TeleVaultI18n && window.TeleVaultI18n.t('downloads.empty_title')) || 'No hay descargas en la lista';
        const emptyDesc = (window.TeleVaultI18n && window.TeleVaultI18n.t('downloads.empty_desc')) || 'Haz clic en el icono de descarga junto a cualquier tema o vídeo en el panel lateral para añadirlo a esta lista.';
        downloadsTableBody.innerHTML = `
            <tr class="empty-downloads-row">
                <td colspan="6" class="empty-table-cell">
                    <div class="empty-state-box">
                        <svg class="icon-svg empty-state-icon" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>
                        <div class="empty-state-text">${escapeHtml(emptyTitle)}</div>
                        <div class="empty-state-subtext">${escapeHtml(emptyDesc)}</div>
                    </div>
                </td>
            </tr>
        `;
        return;
    }

    downloadsTableBody.innerHTML = '';

    downloadsList.forEach((item, index) => {
        const tr = document.createElement('tr');

        // 0. Columna Checkbox
        const tdCheck = document.createElement('td');
        tdCheck.className = 'download-check-cell';
        const chk = document.createElement('input');
        chk.type = 'checkbox';
        chk.className = 'download-item-check';
        chk.dataset.id = item.id;
        chk.checked = Boolean(item.checked);
        chk.disabled = isDownloading;
        chk.title = chk.checked
            ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.uncheck_video', 'Desmarcar este vídeo') : 'Desmarcar este vídeo')
            : (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.check_video', 'Marcar este vídeo para descargar') : 'Marcar este vídeo para descargar');
        chk.addEventListener('change', (e) => {
            e.stopPropagation();
            item.checked = chk.checked;
            syncHeaderCheckbox();
            checkDownloadButtonState();
        });
        tdCheck.appendChild(chk);

        // 1. Vídeo / Archivo
        const tdName = document.createElement('td');
        tdName.className = 'download-cell-name';
        const nameSpan = document.createElement('span');
        nameSpan.className = 'download-file-text';
        nameSpan.textContent = item.name;
        nameSpan.title = item.name;
        tdName.appendChild(nameSpan);

        if (item.parts > 1) {
            const partBadge = document.createElement('span');
            partBadge.className = 'download-part-badge';
            partBadge.textContent = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('downloads.parts_count', `${item.parts} partes`, { count: item.parts })
                : `${item.parts} partes`;
            partBadge.title = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('downloads.parts_tooltip', `Archivo fraccionado en ${item.parts} volúmenes 7z en Telegram`, { count: item.parts })
                : `Archivo fraccionado en ${item.parts} volúmenes 7z en Telegram`;
            tdName.appendChild(partBadge);
        }

        // 2. Carpeta Destino
        const tdDest = document.createElement('td');
        const destSpan = document.createElement('span');
        destSpan.className = 'download-dest-text';
        destSpan.textContent = item.dest || '-';
        destSpan.title = item.dest || (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.dest_unassigned', 'Se asignará al descargar') : 'Se asignará al descargar');
        tdDest.appendChild(destSpan);

        // 3. Tamaño
        const tdSize = document.createElement('td');
        tdSize.className = 'download-cell-size';
        const sizeVal = Number(item.size) || 0;
        if (sizeVal > 0) {
            tdSize.textContent = window.TelegramAPI.formatBytes(sizeVal);
            tdSize.title = `${sizeVal.toLocaleString()} bytes`;
        } else {
            tdSize.textContent = item._fetchingSize ? '…' : '-';
            tdSize.title = '';
            if (!item._fetchingSize && window.TelegramAPI && window.TelegramAPI.resolveVideoSize && item.chatId && item.name) {
                item._fetchingSize = true;
                window.TelegramAPI.resolveVideoSize(item.chatId, item.name, item.topicId).then(res => {
                    item._fetchingSize = false;
                    if (res && res.size > 0) {
                        item.size = res.size;
                        if (res.parts && res.parts > (item.parts || 1)) {
                            item.parts = res.parts;
                        }
                        renderDownloadsTable();
                    }
                }).catch(() => {
                    item._fetchingSize = false;
                });
            }
        }

        // 4. Estado / Progreso
        const tdProgress = document.createElement('td');
        const status = item.status || 'Pendiente';

        if (status.startsWith('Descargando')) {
            const container = document.createElement('div');
            container.className = 'download-progress-cell';

            const meta = document.createElement('div');
            meta.className = 'download-progress-meta';

            const statusText = document.createElement('span');
            statusText.className = 'download-progress-status-text status-curso';
            statusText.textContent = status;

            const speedText = document.createElement('span');
            speedText.className = 'download-progress-speed-text';
            const speedFormatted = item.speed ? window.TelegramAPI.formatSpeed(item.speed) : '';
            const etaFormatted = (item.eta !== null && item.eta !== undefined) ? `ETA: ${window.TelegramAPI.formatDuration(item.eta)}` : '';
            const stats = [speedFormatted, etaFormatted].filter(Boolean).join(' · ');
            speedText.textContent = stats;

            meta.appendChild(statusText);
            meta.appendChild(speedText);

            const track = document.createElement('div');
            track.className = 'download-bar-track';
            const fill = document.createElement('div');
            fill.className = 'download-bar-fill';
            fill.style.width = `${item.percent || 0}%`;
            track.appendChild(fill);

            container.appendChild(meta);
            container.appendChild(track);
            tdProgress.appendChild(container);

        } else if (status.startsWith('Uniendo')) {
            const container = document.createElement('div');
            container.className = 'download-progress-cell';

            const meta = document.createElement('div');
            meta.className = 'download-progress-meta';

            const statusText = document.createElement('span');
            statusText.className = 'download-progress-status-text status-curso';
            const mergingText = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.merging', 'Uniendo volúmenes 7z...') : status;
            statusText.textContent = mergingText;

            meta.appendChild(statusText);

            const track = document.createElement('div');
            track.className = 'download-bar-track';
            const fill = document.createElement('div');
            fill.className = 'download-bar-fill status-merging';
            track.appendChild(fill);

            container.appendChild(meta);
            container.appendChild(track);
            tdProgress.appendChild(container);

        } else if (status === 'Completado' || status === 'Finalizado OK') {
            const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.finished_ok', 'Finalizado OK') : 'Finalizado OK';
            setStatusSpan(tdProgress, 'status-ok', text);
        } else if (status === 'Pendiente') {
            const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.pending', 'Pendiente') : 'Pendiente';
            setStatusSpan(tdProgress, 'status-pendiente', text);
        } else if (status === 'En cola ⏳' || status === 'En cola') {
            const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.queued', 'En cola') : 'En cola';
            setStatusSpan(tdProgress, 'status-pendiente', text);
        } else if (status === 'Cancelado') {
            const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.cancelled', 'Cancelado') : 'Cancelado';
            setStatusSpan(tdProgress, 'status-cancelado', text);
        } else if (status === 'Error') {
            const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.error', 'Error') : 'Error';
            setStatusSpan(tdProgress, 'status-error', text, item.error || 'Error');
        } else {
            setStatusSpan(tdProgress, '', status);
        }

        // 5. Eliminar (Acción)
        const tdAction = document.createElement('td');
        tdAction.className = 'td-delete';
        const isItemActive = status.startsWith('Descargando') || status.startsWith('Uniendo');

        if (!isItemActive) {
            const btnDel = document.createElement('button');
            btnDel.type = 'button';
            btnDel.className = 'btn-delete-row-icon';
            btnDel.innerHTML = SVG.trash;
            btnDel.title = isDownloading ? getDownloadLockedMsg() : (window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.delete_row_tooltip', 'Eliminar archivo de la lista') : 'Eliminar archivo de la lista');
            btnDel.disabled = isDownloading;
            btnDel.addEventListener('click', () => {
                if (isDownloading) return;
                downloadToDeleteId = item.id;
                if (deleteDownloadModal) {
                    deleteDownloadModal.classList.remove('hidden');
                }
            });
            tdAction.appendChild(btnDel);
        }

        tr.append(tdCheck, tdName, tdDest, tdSize, tdProgress, tdAction);
        downloadsTableBody.appendChild(tr);
    });
}

async function executeDownloadProcess() {
    const checkedItems = downloadsList.filter(it => it.checked);
    if (checkedItems.length === 0) return;

    // Si algún elemento seleccionado no tiene carpeta de destino asignada (ej. restaurado sin dest), pedirla
    const missingDest = checkedItems.filter(it => !it.dest);
    if (missingDest.length > 0) {
        addLog(tvT('dyn.missing_location','',{count: missingDest.length}), 'info');
        let folder;
        try {
            folder = await window.TelegramAPI.selectFolder();
        } catch (err) {
            addLog(`Error al abrir selector de carpetas: ${err.message}`, 'error');
            return;
        }

        if (!folder) {
            addLog(tvT('dyn.download_cancelled_no_folder','Descarga cancelada: no se seleccionó ninguna carpeta.'), 'warning');
            return;
        }

        missingDest.forEach(it => {
            it.dest = folder;
        });
    }

    checkedItems.forEach(it => {
        it.status = 'En cola ⏳';
        it.percent = 0;
        it.speed = null;
        it.eta = null;
        it.error = null;
    });

    setDownloadLock(true);
    renderDownloadsTable();

    const itemsPayload = checkedItems.map(it => {
        if (!it.id) {
            it.id = 'dl_' + Date.now() + '_' + Math.random().toString(36).substr(2, 6);
        }
        return {
            id: it.id,
            chatId: it.chatId,
            topicId: it.topicId,
            videoName: it.name,
            dest: it.dest
        };
    });

    addLog(tvT('dyn.starting_downloads','',{count: checkedItems.length}), 'info');

    try {
        await window.TelegramAPI.startDownload({
            destFolder: checkedItems[0].dest || '',
            itemsJson: JSON.stringify(itemsPayload)
        });
        startDownloadPolling();
    } catch (err) {
        setDownloadLock(false);
        checkedItems.forEach(it => {
            it.status = 'Error';
            it.error = err.message;
        });
        renderDownloadsTable();
        checkDownloadButtonState();
        addLog(`Error al iniciar descarga: ${err.message}`, 'error');
    }
}

if (btnDescargarContenido) {
    btnDescargarContenido.addEventListener('click', () => {
        if (isDownloading) return;
        executeDownloadProcess();
    });
}

if (btnReintentarDescarga) {
    btnReintentarDescarga.addEventListener('click', () => {
        if (isDownloading) return;
        downloadsList.forEach(it => {
            if (it.status === 'Error') {
                it.checked = true;
                it.status = 'Pendiente';
                it.error = null;
            } else {
                it.checked = false;
            }
        });
        syncHeaderCheckbox();
        renderDownloadsTable();
        checkDownloadButtonState();
        executeDownloadProcess();
    });
}

if (btnCancelarDescarga) {
    btnCancelarDescarga.addEventListener('click', async () => {
        if (!isDownloading) return;
        btnCancelarDescarga.disabled = true;
        const cancellingText = window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.cancelling_download', 'Cancelando descarga...') : 'Cancelando descarga...';
        btnCancelarDescarga.innerHTML = `<span class="btn-icon">${SVG.spinner}</span><span class="btn-text">${escapeHtml(cancellingText)}</span>`;
        addLog('Cancelando descarga en curso...', 'warning');
        try {
            await window.TelegramAPI.cancelDownload();
        } catch (e) {
            addLog(`Error al cancelar descarga: ${e.message}`, 'error');
        }
    });
}

function stopDownloadTracking() {
    if (downloadEventSource) {
        try { downloadEventSource.close(); } catch (e) {}
        downloadEventSource = null;
    }
    if (downloadPollInterval) {
        clearInterval(downloadPollInterval);
        downloadPollInterval = null;
    }
}

function applyDownloadProgressData(prog) {
    if (!prog) return;

    const syncQueueItems = () => {
        (prog.queue || []).forEach(qItem => {
            const localItem = downloadsList.find(it => downloadProgressMatches(qItem, it));
            if (!localItem) return;
            if (qItem.name && localItem.name !== qItem.name) {
                localItem.name = qItem.name;
            }
            if (qItem.size && (!localItem.size || localItem.size === 0)) {
                localItem.size = qItem.size;
            }
            const qTopic = ('topicId' in qItem) ? qItem.topicId : qItem.topic_id;
            if (qTopic !== undefined) localItem.topicId = normalizeTopicId(qTopic);
            const qChat = (qItem.chatId !== undefined) ? qItem.chatId : qItem.chat_id;
            if (qChat !== undefined && qChat !== null) localItem.chatId = qChat;
            localItem.status = qItem.status;
            localItem.status_code = qItem.status_code;
            localItem.percent = qItem.percent;
            localItem.speed = qItem.speed;
            localItem.eta = qItem.eta;
            localItem.dest = qItem.dest || localItem.dest;
            localItem.error = qItem.error;
            if (qItem.status === 'Completado' || qItem.status === 'Finalizado OK') {
                localItem.checked = false;
            }
        });
    };

    if (prog.queue && Array.isArray(prog.queue)) {
        syncQueueItems();
        // Repintado de tabla como máximo 4 veces/s durante el progreso.
        const nowMs = Date.now();
        if (!applyDownloadProgressData._lastRender
                || nowMs - applyDownloadProgressData._lastRender >= 250
                || !prog.active) {
            applyDownloadProgressData._lastRender = nowMs;
            renderDownloadsTable(prog);
        }
        updateBadges();
        checkDownloadButtonState();
    }

    if (prog.logs && Array.isArray(prog.logs)) {
        prog.logs.forEach(l => {
            const logKey = `${l.ts}_${l.msg}`;
            if (!seenDownloadLogs.has(logKey)) {
                seenDownloadLogs.add(logKey);
                addLog(l.msg, l.type || 'info');
            }
        });
    }

    if (!prog.active) {
        stopDownloadTracking();
        syncQueueItems();
        setDownloadLock(false);
        renderDownloadsTable(prog);
        updateBadges();
        syncHeaderCheckbox();
        checkDownloadButtonState();
        if (prog.error) {
            addLog(`Descarga finalizada con error: ${prog.error}`, 'error');
        }
    }
}

function startDownloadPolling() {
    stopDownloadTracking();
    seenDownloadLogs.clear();

    const startFallback = () => {
        if (downloadPollInterval) return;
        downloadPollInterval = setInterval(async () => {
            try {
                const prog = await window.TelegramAPI.getDownloadProgress();
                applyDownloadProgressData(prog);
            } catch (e) {
                // Errores temporales de red/sondeo
            }
        }, 750);
    };

    // Preferir streaming en tiempo real vía SSE
    if (window.TelegramAPI && typeof window.TelegramAPI.createDownloadProgressSource === 'function') {
        downloadEventSource = window.TelegramAPI.createDownloadProgressSource(
            (data) => {
                applyDownloadProgressData(data);
            },
            () => {
                // Si SSE experimenta error o desconexión, fallback fluido a sondeo HTTP
                if (downloadEventSource) {
                    try { downloadEventSource.close(); } catch (e) {}
                    downloadEventSource = null;
                }
                startFallback();
            }
        );
        if (!downloadEventSource) {
            startFallback();
        }
    } else {
        startFallback();
    }
}

