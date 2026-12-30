// js/uploads.js — nombres de episodio, selección, tabla y subida
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

// ------------------------------------------------- Nombres de episodio/serie
function parseEpisodeNumber(filename, seasonHint = null) {
    if (!filename) return 1;

    // 1. S01E04 o s1e4
    const regexSE = /(?:^|[^0-9a-z])s(\d{1,2})e(\d{1,4})(?:[^0-9a-z]|$)/i;
    const matchSE = filename.match(regexSE);
    if (matchSE) return parseInt(matchSE[2], 10);

    // 2. 1x01 o 2x20 o 4x04 o 27x1032
    const regexX = /(?:^|[^0-9a-z])\d{1,2}x(\d{1,4})(?:[^0-9a-z]|$)/i;
    const matchX = filename.match(regexX);
    if (matchX) return parseInt(matchX[1], 10);

    // 3. Cap.104 o Cap.401 (concatenación temporada + 2 dígitos de capítulo con Cap/Ep)
    // Debe evaluarse ANTES de regexWord para no ser devorado por \d{1,3}
    const regexCapConcat = /(?:capitulo|episodio|cap|ep)\.?\s*(\d{1,2})(\d{2})(?:[^0-9a-z]|$)/i;
    const matchCapConcat = filename.match(regexCapConcat);
    if (matchCapConcat) {
        if ((!seasonHint || parseInt(matchCapConcat[1], 10) === seasonHint)
                && parseInt(matchCapConcat[2], 10) > 0) {
            return parseInt(matchCapConcat[2], 10);
        }
    }

    // 4. Episodio 20, Cap. 04, Ep 3 (1 a 3 dígitos tras palabra clave)
    const regexWord = /(?:capitulo|episodio|cap|ep)\.?\s*(\d{1,3})(?:[^0-9a-z]|$)/i;
    const matchWord = filename.match(regexWord);
    if (matchWord) {
        // La concatenación con prefijo explícito ya la resolvió el
        // paso 3; aquí el número tras Cap/Ep va completo (Cap 100).
        const num = parseInt(matchWord[1], 10);
        if (num > 0) return num;
    }

    // 5. Numeración absoluta: un número suelto de 3 dígitos, con o
    // sin cero inicial, es SIEMPRE el episodio completo, nunca
    // concatenación de temporada: "Keroro 002" -> 2, "Keroro 103"
    // en Temporada 1 -> 103 (no 03), "Serie 401" en Temporada 4
    // -> 401. La concatenación solo existe con prefijo explícito
    // Cap/Ep (paso 3: Cap.401 -> 4x01, Cap.104 -> 1x04).
    // Se saltan resoluciones (360/480/720) y se sigue buscando;
    // 1080/2160 y los años son de 4 dígitos y no entran aquí.
    for (const m of filename.matchAll(/(?:^|[^0-9a-z])(\d{3})(?:[^0-9a-z]|$)/gi)) {
        const candidate = parseInt(m[1], 10);
        if (candidate === 0 || candidate === 360
                || candidate === 480 || candidate === 720) continue;
        return candidate;
    }

    // 6. - 01 o _01 o [01]
    const regexGuion = /(?:-\s*|_\s*|\[\s*)(\d{1,3})(?:\s*-|\s*_|\s*\]|\.|\s*$)/i;
    const matchGuion = filename.match(regexGuion);
    if (matchGuion) {
        const num = parseInt(matchGuion[1], 10);
        if (num > 0) return num;
    }

    // 7. Cualquier número suelto de 1 o 2 dígitos
    const regexAnyNum = /(?:^|[^0-9a-z])(\d{1,2})(?:[^0-9a-z]|$)/i;
    const matchAnyNum = filename.match(regexAnyNum);
    if (matchAnyNum) return parseInt(matchAnyNum[1], 10);

    return 1;
}

function extractSeriesInfoFromTopic(categoryId, topicId, fallbackSelectEl = null) {
    let seriesName = '';
    let season = 1;

    const grupo = telegramData.find(g => String(g.id) === String(categoryId));
    let topicName = '';
    if (grupo && grupo.temas) {
        const tema = grupo.temas.find(t => String(t.id) === String(topicId));
        if (tema) topicName = tema.nombre.trim();
    }
    if (!topicName && fallbackSelectEl && fallbackSelectEl.selectedIndex >= 0) {
        const opt = fallbackSelectEl.options[fallbackSelectEl.selectedIndex];
        if (opt && opt.value) topicName = opt.text.trim();
    }

    if (topicName) {
        // Ejemplo: "Agatha y Lola - Temporada 1" o "Agatha y Lola - Temporada 2"
        const match = topicName.match(/^(.*?)\s*-\s*(?:Temporada|Temp\.?|T)\s*(\d+)\s*$/i);
        if (match) {
            seriesName = match[1].trim();
            season = parseInt(match[2], 10) || 1;
        } else {
            const matchDashNum = topicName.match(/^(.*?)\s*-\s*(\d+)\s*$/);
            if (matchDashNum) {
                seriesName = matchDashNum[1].trim();
                season = parseInt(matchDashNum[2], 10) || 1;
            } else {
                seriesName = topicName.trim();
                season = 1;
            }
        }
    }
    return { seriesName, season };
}

function getSeriesInfo(categoryId, topicId) {
    if (serieNuevaCheck && serieNuevaCheck.checked) {
        return {
            seriesName: nombreSerieInput.value.trim(),
            season: parseInt(temporadaInput.value.trim(), 10) || 1
        };
    }
    const tId = topicId || (subcategoriaSelect ? subcategoriaSelect.value : null);
    return extractSeriesInfoFromTopic(categoryId, tId, subcategoriaSelect);
}

function getSeriesBaseCode(filename, categoryId, topicId) {
    const { seriesName, season } = getSeriesInfo(categoryId, topicId);
    const episode = parseEpisodeNumber(filename, season);
    const episodeStr = episode.toString().padStart(2, '0');
    const epCode = `${season}x${episodeStr}`;
    return seriesName ? `${seriesName} ${epCode}` : epCode;
}

// Las películas se suben siempre con extensión .mkv (se renombra el archivo,
// no se convierte) y con el nombre limpio: "Título (Año)". Las series
// conservan su .mp4 habitual.
function cleanMovieBase(nameWithoutExt) {
    const limpio = (window.TeleVaultTitles && window.TeleVaultTitles.cleanMovieName)
        ? window.TeleVaultTitles.cleanMovieName(nameWithoutExt)
        : '';
    return limpio || nameWithoutExt;
}

function getMovieName(nameWithoutExt) {
    return `${cleanMovieBase(nameWithoutExt)}.mkv`;
}

function getTransformedName(item, categoryId, topicId = null) {
    const grupo = telegramData.find(g => g.id === categoryId);
    const hasTopics = grupo && grupo.tieneTemas;
    const nameWithoutExt = item.originalBase || (item.name ? item.name.substring(0, item.name.lastIndexOf('.')) : '') || item.name || '';

    if (item.isPart) {
        const partStr = item.partIndex.toString().padStart(3, '0');
        if (hasTopics) {
            // Serie fraccionada: "Agatha y Lola 2x20.7z.001" (7z sin comprimir)
            const baseCode = getSeriesBaseCode(item.name || nameWithoutExt, categoryId, topicId);
            return `${baseCode}.7z.${partStr}`;
        } else {
            // Película fraccionada: "Titulo (Año).7z.001" (7z sin comprimir)
            return `${cleanMovieBase(nameWithoutExt)}.7z.${partStr}`;
        }
    } else {
        if (hasTopics) {
            // Serie normal: "Agatha y Lola 1x01.mp4"
            const baseCode = getSeriesBaseCode(nameWithoutExt, categoryId, topicId);
            return `${baseCode}.mp4`;
        } else {
            // Película normal: "NombrePelicula.mkv"
            return getMovieName(nameWithoutExt);
        }
    }
}

// Nombre del vídeo dentro del contenedor 7z (el que recupera la descarga).
function getInnerName(item, categoryId, topicId = null) {
    const grupo = telegramData.find(g => g.id === categoryId);
    const hasTopics = grupo && grupo.tieneTemas;
    const nameWithoutExt = item.originalBase || (item.name ? item.name.substring(0, item.name.lastIndexOf('.')) : '') || item.name || '';
    if (hasTopics) {
        const baseCode = getSeriesBaseCode(item.name || nameWithoutExt, categoryId, topicId);
        return `${baseCode}.mp4`;
    }
    return getMovieName(nameWithoutExt);
}

// Clave de duplicado en la selección: destino (canal+tema) + nombre resultante
function uploadDestinationNameKey(categoryId, topicId, transformedName) {
    return [String(categoryId ?? ''), normalizeTopicId(topicId) || '',
        String(transformedName || '').trim().replace(/\s+/g, ' ').toLowerCase()].join('|');
}

function isQueuedDuplicate(itemId, categoryId, topicId, transformedName, except = null) {
    const key = uploadDestinationNameKey(categoryId, topicId, transformedName);
    return filesToUpload.some(f => f !== except && (
        (itemId && f.id && String(f.id) === String(itemId)) ||
        uploadDestinationNameKey(f.categoryId, f.topicId, f.transformedName) === key
    ));
}

// Recalcula Pendiente/Subido Previamente contra el catálogo real y contra
// duplicados ya en cola (mismo destino+nombre; la primera copia manda).
function refreshQueuedDuplicateStatuses() {
    if (!window.TelegramAPI || !window.TelegramAPI.fileExistsInCatalog) return;
    const seenKeys = new Set();
    filesToUpload.forEach(fileObj => {
        const key = uploadDestinationNameKey(fileObj.categoryId, fileObj.topicId, fileObj.transformedName);
        const duplicateInQueue = seenKeys.has(key);
        seenKeys.add(key);
        if (fileObj.status !== 'Pendiente Subir' && fileObj.status !== 'Subido Previamente') return;
        const exists = duplicateInQueue || window.TelegramAPI.fileExistsInCatalog(
            fileObj.transformedName, fileObj.categoryId, fileObj.topicId, telegramData);
        fileObj.status = exists ? 'Subido Previamente' : 'Pendiente Subir';
    });
}

function updatePendingTransformedNames() {
    let changed = false;

    filesToUpload.forEach(fileObj => {
        if (!fileObj.isCustom && (fileObj.status === 'Pendiente Subir' || fileObj.status === 'Subido Previamente')) {
            const item = fileObj.rawItem || {
                name: fileObj.originalName.replace(/\s*\(Parte\s+\d+\/\d+\)$/, ''),
                isPart: fileObj.isPart,
                partIndex: fileObj.partIndex,
                totalParts: fileObj.totalParts
            };
            const catId = fileObj.categoryId || categoriaSelect.value;
            const topId = fileObj.topicId !== undefined ? fileObj.topicId : (subcategoriaSelect.value || null);
            const newName = getTransformedName(item, catId, topId);

            if (newName && newName !== fileObj.transformedName) {
                fileObj.transformedName = newName;
                changed = true;
            }
            if (fileObj.isPart) {
                const newInner = getInnerName(item, catId, topId);
                if (newInner && newInner !== fileObj.innerName) {
                    fileObj.innerName = newInner;
                    changed = true;
                }
            }
        }
    });

    if (changed) {
        refreshQueuedDuplicateStatuses();
        renderTable();
    }
}

// ------------------------------------------------- Selección de archivos
async function addFilesToQueue(items) {
    const categoryId = categoriaSelect.value;
    const topicId = subcategoriaSelect.value || null;
    const grupo = telegramData.find(g => g.id === categoryId);
    const tema = (grupo && grupo.temas) ? grupo.temas.find(t => String(t.id) === String(topicId)) : null;
    const categoryName = grupo ? (grupo.titulo || grupo.nombre || categoryId) : categoryId;
    const topicName = tema ? (tema.titulo || tema.nombre || (topicId ? `Tema ${topicId}` : null)) : null;
    const destinationLabel = topicName ? `${categoryName} › ${topicName}` : categoryName;

    btnSeleccionar.disabled = true;
    btnSubir.disabled = true;
    btnReintentar.disabled = true;

    let skippedDuplicates = 0;
    for (const item of items) {
        const transformedName = getTransformedName(item, categoryId, topicId);
        // Deduplicación de la selección por id y por destino+nombre resultante
        if (isQueuedDuplicate(item.id, categoryId, topicId, transformedName)) {
            skippedDuplicates++;
            addLog(tvT('dyn.dup_skipped','',{dest: destinationLabel, name: item.name, transformed: transformedName}), "warning");
            continue;
        }
        const existe = await window.TelegramAPI.checkFileExists(transformedName, categoryId, topicId, telegramData);
        const status = existe ? 'Subido Previamente' : 'Pendiente Subir';

        const displayName = item.isPart
            ? `${item.name} (Parte ${item.partIndex}/${item.totalParts})`
            : item.name;

        filesToUpload.push({
            id: item.id,
            size: item.size || 0,
            totalFileSize: item.totalFileSize || item.size || 0,
            originalName: displayName,
            transformedName: transformedName,
            categoryId: categoryId,
            categoryName: categoryName,
            topicId: topicId,
            topicName: topicName,
            destinationLabel: destinationLabel,
            status: status,
            isPart: item.isPart || false,
            partIndex: item.partIndex,
            totalParts: item.totalParts,
            innerName: item.isPart ? getInnerName(item, categoryId, topicId) : null,
            rawItem: item,
            isCustom: false,
            percent: 0,
            eta: null,
            speed: null
        });

        if (item.isPart) {
            addLog(`Archivo grande dividido en cola [${destinationLabel}]: ${item.name} [Parte ${item.partIndex}/${item.totalParts}] -> ${transformedName} [${status}]`, "info");
        } else {
            addLog(tvT('dyn.file_queued','',{dest: destinationLabel, name: item.name, transformed: transformedName, status}), "info");
        }
    }

    if (skippedDuplicates > 0) {
        addLog(tvT('dyn.dups_skipped','',{count: skippedDuplicates}), "warning");
    }
    validateForm();
    renderTable();
    checkUploadButtonState();
}

btnSeleccionar.addEventListener('click', async () => {
    btnSeleccionar.disabled = true;
    addLog("Abriendo el selector de archivos del equipo...", "info");
    try {
        const files = await window.TelegramAPI.selectFiles();
        if (files.length === 0) {
            addLog(tvT('dyn.no_file_selected', "No se ha seleccionado ningún archivo."), "info");
        } else {
            await addFilesToQueue(files);
        }
    } catch (error) {
        addLog(`Error al seleccionar archivos: ${error.message}`, "error");
    } finally {
        validateForm();
    }
});

// Drag-and-drop de archivos a la ventana para encolar subidas
const dropOverlay = document.getElementById('dropOverlay');
let dragDepth = 0;
window.addEventListener('dragenter', (e) => {
    e.preventDefault();
    dragDepth++;
    if (dropOverlay) dropOverlay.classList.remove('hidden');
});
window.addEventListener('dragleave', (e) => {
    e.preventDefault();
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0 && dropOverlay) dropOverlay.classList.add('hidden');
});
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('drop', async (e) => {
    e.preventDefault();
    dragDepth = 0;
    if (dropOverlay) dropOverlay.classList.add('hidden');
    const dropped = Array.from(e.dataTransfer ? e.dataTransfer.files : []);
    if (!dropped.length) return;
    const VIDEO_EXT = ['.mkv', '.mp4', '.avi', '.mov', '.webm', '.m4v', '.mpg', '.mpeg', '.wmv', '.flv', '.ts', '.m2ts'];
    const valid = dropped.filter(f => VIDEO_EXT.some(ext => f.name.toLowerCase().endsWith(ext)));
    if (valid.length < dropped.length) {
        addLog(tvT('dyn.bad_ext_skipped','',{count: dropped.length - valid.length}), 'warning');
    }
    if (!valid.length) return;
    try {
        addLog(`Recibiendo ${valid.length} archivo(s) arrastrado(s)...`, 'info');
        const files = await window.TelegramAPI.dropFiles(valid);
        await addFilesToQueue(files);
    } catch (error) {
        addLog(`Error al recibir archivos arrastrados: ${error.message}`, 'error');
    } finally {
        validateForm();
    }
});
const inputSidebarSearch = document.getElementById('inputSidebarSearch');
if (inputSidebarSearch) {
    inputSidebarSearch.addEventListener('input', window.TeleVaultPerf.debounce(() => {
        sidebarSearchQuery = inputSidebarSearch.value;
        renderSidebar();
    }, 150));
}

// ------------------------------------------------------------------ Tabla
function getStatusClass(status) {
    if (isWorkingStatus(status)) return 'status-curso';
    switch (status) {
        case 'Pendiente Subir': return 'status-pendiente';
        case 'Subido OK': return 'status-ok';
        case 'Error en subida': return 'status-error';
        case 'Subido Previamente': return 'status-previo';
        case 'Cancelado': return 'status-cancelado';
        default: return '';
    }
}

thOriginal.addEventListener('click', (e) => {
    if (e.target.closest('.resizer')) return;
    handleSort('originalName');
});

thTransformado.addEventListener('click', (e) => {
    if (e.target.closest('.resizer')) return;
    handleSort('transformedName');
});

if (thDestino) {
    thDestino.addEventListener('click', (e) => {
        if (e.target.closest('.resizer')) return;
        handleSort('destinationLabel');
    });
}

if (thSize) {
    thSize.addEventListener('click', (e) => {
        if (e.target.closest('.resizer')) return;
        handleSort('size');
    });
}

function handleSort(column) {
    if (currentSortColumn === column) {
        currentSortAsc = !currentSortAsc;
    } else {
        currentSortColumn = column;
        currentSortAsc = true;
    }
    renderTable();
}

function updateSortIcons() {
    if (thOriginal) thOriginal.querySelector('.sort-icon').textContent = '';
    if (thTransformado) thTransformado.querySelector('.sort-icon').textContent = '';
    if (thDestino) thDestino.querySelector('.sort-icon').textContent = '';
    if (thSize) thSize.querySelector('.sort-icon').textContent = '';
    if (currentSortColumn === 'originalName' && thOriginal) {
        thOriginal.querySelector('.sort-icon').textContent = currentSortAsc ? '▲' : '▼';
    } else if (currentSortColumn === 'transformedName' && thTransformado) {
        thTransformado.querySelector('.sort-icon').textContent = currentSortAsc ? '▲' : '▼';
    } else if (currentSortColumn === 'destinationLabel' && thDestino) {
        thDestino.querySelector('.sort-icon').textContent = currentSortAsc ? '▲' : '▼';
    } else if (currentSortColumn === 'size' && thSize) {
        thSize.querySelector('.sort-icon').textContent = currentSortAsc ? '▲' : '▼';
    }
}

function sortFiles() {
    if (currentSortColumn === 'size') {
        return [...filesToUpload].sort((a, b) => {
            const diff = (a.size || 0) - (b.size || 0);
            return currentSortAsc ? diff : -diff;
        });
    }
    if (currentSortColumn === 'destinationLabel') {
        return [...filesToUpload].sort((a, b) => {
            const cmp = naturalCompare(a.destinationLabel || '', b.destinationLabel || '');
            return currentSortAsc ? cmp : -cmp;
        });
    }
    if (!currentSortColumn || currentSortColumn === 'transformedName') {
        return [...filesToUpload].sort((a, b) => {
            const cmp = compareForUpload(a, b);
            return currentSortAsc ? cmp : -cmp;
        });
    }
    return [...filesToUpload].sort((a, b) => {
        if (currentSortColumn === 'originalName') {
            const cmp = compareTransformedTitles(a.originalName, b.originalName);
            return currentSortAsc ? cmp : -cmp;
        }
        const valA = (a[currentSortColumn] || '').toLowerCase();
        const valB = (b[currentSortColumn] || '').toLowerCase();
        if (valA < valB) return currentSortAsc ? -1 : 1;
        if (valA > valB) return currentSortAsc ? 1 : -1;
        return 0;
    });
}

// Edición en línea del título transformado con el lápiz
function startEditingTransformedName(fileObj, cellWrapper) {
    cellWrapper.innerHTML = '';

    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'input-edit-transformed';
    input.value = fileObj.transformedName;

    const actionsDiv = document.createElement('div');
    actionsDiv.className = 'edit-actions';

    const btnSave = document.createElement('button');
    btnSave.type = 'button';
    btnSave.className = 'btn-save-transformed';
    btnSave.title = 'Guardar';
    btnSave.innerHTML = SVG.check;

    const btnCancel = document.createElement('button');
    btnCancel.type = 'button';
    btnCancel.className = 'btn-cancel-transformed';
    btnCancel.title = 'Cancelar';
    btnCancel.innerHTML = SVG.cross;

    actionsDiv.append(btnSave, btnCancel);

    let isFinished = false;

    const save = () => {
        if (isFinished) return;
        isFinished = true;
        const val = input.value.trim();
        if (val && val !== fileObj.transformedName) {
            const oldName = fileObj.transformedName;
            fileObj.transformedName = val;
            fileObj.isCustom = true;
            refreshQueuedDuplicateStatuses();
            addLog(tvT('dyn.title_changed','',{old: oldName, new: val}), 'info');
        }
        renderTable();
    };

    const cancel = () => {
        if (isFinished) return;
        isFinished = true;
        renderTable();
    };

    btnSave.addEventListener('click', (e) => {
        e.stopPropagation();
        save();
    });

    btnCancel.addEventListener('click', (e) => {
        e.stopPropagation();
        cancel();
    });

    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            save();
        } else if (e.key === 'Escape') {
            e.preventDefault();
            cancel();
        }
    });

    cellWrapper.append(input, actionsDiv);
    input.focus();
    input.select();
}

// Render de celda de estado con soporte para barra de progreso en vivo
function renderStatusCell(cell, fileObj) {
    if (!cell || !fileObj) return;
    const status = fileObj.status || 'Pendiente Subir';

    if (status === 'Subiendo a Telegram' || (isWorkingStatus(status) && (fileObj.percent > 0 || status.includes('%')))) {
        cell.className = 'status-curso';
        cell.innerHTML = '';

        const container = document.createElement('div');
        container.className = 'upload-progress-cell';

        const meta = document.createElement('div');
        meta.className = 'upload-progress-meta';

        const statusText = document.createElement('span');
        statusText.className = 'upload-progress-status-text status-curso';
        const pct = Math.min(100, Math.max(0, fileObj.percent || 0));
        statusText.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.uploading_pct', `Subiendo ${pct}%`, { pct }) : `Subiendo ${pct}%`;

        const speedText = document.createElement('span');
        speedText.className = 'upload-progress-speed-text';
        const speedFormatted = fileObj.speed ? window.TelegramAPI.formatSpeed(fileObj.speed) : '';
        const etaFormatted = (fileObj.eta !== null && fileObj.eta !== undefined)
            ? `ETA: ${window.TelegramAPI.formatDuration(fileObj.eta)}`
            : '';
        speedText.textContent = [speedFormatted, etaFormatted].filter(Boolean).join(' · ');

        meta.append(statusText, speedText);

        const track = document.createElement('div');
        track.className = 'upload-bar-track';
        const fill = document.createElement('div');
        fill.className = 'upload-bar-fill';
        fill.style.width = `${pct}%`;
        track.appendChild(fill);

        container.append(meta, track);
        cell.appendChild(container);

    } else if (status === 'Subido OK') {
        cell.className = 'status-ok';
        const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.uploaded_ok', 'Subido OK') : 'Subido OK';
        setStatusSpan(cell, 'status-ok', text);
    } else if (status === 'Subido Previamente') {
        cell.className = 'status-previo';
        const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.previously_uploaded', 'Subido Previamente') : 'Subido Previamente';
        setStatusSpan(cell, 'status-previo', text);
    } else if (status === 'Pendiente Subir') {
        cell.className = 'status-pendiente';
        const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.pending_upload', 'Pendiente Subir') : 'Pendiente Subir';
        setStatusSpan(cell, 'status-pendiente', text);
    } else if (status === 'Cancelado') {
        cell.className = 'status-cancelado';
        const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.cancelled', 'Cancelado') : 'Cancelado';
        setStatusSpan(cell, 'status-cancelado', text);
    } else if (status === 'Error en subida') {
        cell.className = 'status-error';
        const text = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.upload_error', 'Error en subida') : 'Error en subida';
        setStatusSpan(cell, 'status-error', text, text);
    } else {
        cell.className = getStatusClass(status);
        cell.textContent = status;
        cell.title = status;
    }
}

// Render de filas
function renderTable() {
    filesTableBody.innerHTML = '';

    if (!filesToUpload || filesToUpload.length === 0) {
        const emptyTitle = (window.TeleVaultI18n && window.TeleVaultI18n.t('uploads.empty_title')) || 'No hay vídeos seleccionados para subir';
        const emptyDesc = (window.TeleVaultI18n && window.TeleVaultI18n.t('uploads.empty_desc')) || 'Selecciona la categoría y pulsa "Seleccionar vídeo(s)…" para añadir archivos a la lista.';
        filesTableBody.innerHTML = `
            <tr class="empty-files-row">
                <td colspan="6" class="empty-table-cell">
                    <div class="empty-state-box">
                        <svg class="icon-svg empty-state-icon" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/></svg>
                        <div class="empty-state-text">${escapeHtml(emptyTitle)}</div>
                        <div class="empty-state-subtext">${escapeHtml(emptyDesc)}</div>
                    </div>
                </td>
            </tr>
        `;
        updateSortIcons();
        updateBadges();
        checkUploadButtonState();
        return;
    }

    sortFiles().forEach(fileObj => {
        const tr = document.createElement('tr');

        // 1. Título Original
        const tdOriginal = document.createElement('td');
        tdOriginal.textContent = fileObj.originalName;
        tdOriginal.title = fileObj.originalName;

        // 2. Título Transformado con botón lápiz
        const tdTransformed = document.createElement('td');
        tdTransformed.className = 'td-transformed';

        const cellWrapper = document.createElement('div');
        cellWrapper.className = 'transformed-cell-wrapper';

        const nameSpan = document.createElement('span');
        nameSpan.className = 'transformed-name-text';
        nameSpan.textContent = fileObj.transformedName;
        nameSpan.title = fileObj.transformedName;

        const btnEdit = document.createElement('button');
        btnEdit.type = 'button';
        btnEdit.className = 'btn-edit-transformed';
        btnEdit.title = isDownloading ? getDownloadLockedMsg() : (window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.edit_title_tooltip', 'Editar título transformado') : 'Editar título transformado');
        btnEdit.innerHTML = SVG.pencil;
        btnEdit.disabled = isWorkingStatus(fileObj.status) || isDownloading;
        btnEdit.addEventListener('click', (e) => {
            e.stopPropagation();
            startEditingTransformedName(fileObj, cellWrapper);
        });

        cellWrapper.append(nameSpan, btnEdit);
        tdTransformed.appendChild(cellWrapper);

        // 3. Destino (Canal y/o Tema)
        const tdDestino = document.createElement('td');
        tdDestino.className = 'td-destination';

        const destBox = document.createElement('div');
        destBox.className = 'destination-cell-box';

        const destBadge = document.createElement('span');
        destBadge.className = 'destination-badge';

        if (fileObj.topicName) {
            const catSpan = document.createElement('span');
            catSpan.className = 'dest-category-text';
            catSpan.textContent = fileObj.categoryName || '';

            const sepSpan = document.createElement('span');
            sepSpan.className = 'dest-separator';
            sepSpan.textContent = ' › ';

            const topicSpan = document.createElement('span');
            topicSpan.className = 'dest-topic-text';
            topicSpan.textContent = fileObj.topicName;

            destBadge.append(catSpan, sepSpan, topicSpan);
            destBadge.title = fileObj.destinationLabel || `${fileObj.categoryName || ''} › ${fileObj.topicName}`;
        } else {
            const catSpan = document.createElement('span');
            catSpan.className = 'dest-category-text';
            catSpan.textContent = fileObj.categoryName || fileObj.destinationLabel || '';
            destBadge.appendChild(catSpan);
            destBadge.title = fileObj.categoryName || fileObj.destinationLabel || '';
        }

        destBox.appendChild(destBadge);
        tdDestino.appendChild(destBox);

        // 4. Tamaño / Info de Partición
        const tdSize = document.createElement('td');
        tdSize.className = 'td-size';
        const sizeBox = document.createElement('div');
        sizeBox.className = 'file-size-cell';

        const sizeText = document.createElement('span');
        sizeText.className = 'file-size-value';
        sizeText.textContent = window.TelegramAPI.formatBytes(fileObj.size);
        sizeBox.appendChild(sizeText);

        if (fileObj.isPart) {
            const splitBadge = document.createElement('span');
            splitBadge.className = 'file-split-badge';
            const totalFormatted = window.TelegramAPI.formatBytes(fileObj.totalFileSize || fileObj.size);
            splitBadge.title = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('uploads.split_badge_tooltip', `Archivo original de ${totalFormatted}. Dividido automáticamente en ${fileObj.totalParts} volúmenes 7z sin comprimir para cumplir con el límite de Telegram (2 GB).`, { size: totalFormatted, parts: fileObj.totalParts })
                : `Archivo original de ${totalFormatted}. Dividido automáticamente en ${fileObj.totalParts} volúmenes 7z sin comprimir para cumplir con el límite de Telegram (2 GB).`;
            const partLabel = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('uploads.part_badge', `Parte ${fileObj.partIndex}/${fileObj.totalParts}`, { current: fileObj.partIndex, total: fileObj.totalParts })
                : `Parte ${fileObj.partIndex}/${fileObj.totalParts}`;
            splitBadge.innerHTML = `<svg class="icon-svg size-badge-icon" viewBox="0 0 24 24"><path d="m16 3 4 4-4 4"/><path d="M20 7H4"/><path d="m8 21-4-4 4-4"/><path d="M4 17h16"/></svg> ${escapeHtml(partLabel)}`;
            sizeBox.appendChild(splitBadge);
        }
        tdSize.appendChild(sizeBox);

        // 5. Estado con barra de progreso reactiva
        const tdStatus = document.createElement('td');
        tdStatus.id = `status-${fileObj.id}`;
        renderStatusCell(tdStatus, fileObj);

        // 6. Eliminar
        const tdDelete = document.createElement('td');
        tdDelete.className = 'td-delete';
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn-delete-row-icon';
        btn.dataset.id = fileObj.id;
        btn.innerHTML = SVG.trash;
        btn.title = isDownloading ? getDownloadLockedMsg() : (window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.delete_row_tooltip', 'Eliminar archivo de la lista') : 'Eliminar archivo de la lista');
        btn.disabled = isWorkingStatus(fileObj.status) || isDownloading;
        btn.addEventListener('click', () => {
            fileToDeleteId = fileObj.id;
            deleteModal.classList.remove('hidden');
        });
        tdDelete.appendChild(btn);

        tr.append(tdOriginal, tdTransformed, tdDestino, tdSize, tdStatus, tdDelete);
        filesTableBody.appendChild(tr);
    });
    updateSortIcons();
    updateBadges();
    checkUploadButtonState();
}

function updateRowStatus(id, newStatus, meta = null) {
    const fileObj = filesToUpload.find(f => f.id === id);
    if (!fileObj) return;
    fileObj.status = newStatus;
    if (meta) {
        if (meta.percent !== undefined) fileObj.percent = meta.percent;
        if (meta.eta !== undefined) fileObj.eta = meta.eta;
        if (meta.speed !== undefined) fileObj.speed = meta.speed;
    } else if (newStatus === 'Subido OK') {
        fileObj.percent = 100;
    }

    const statusCell = document.getElementById(`status-${id}`);
    if (statusCell) {
        renderStatusCell(statusCell, fileObj);
    }
    const deleteBtn = filesTableBody.querySelector(`button[data-id="${id}"]`);
    if (deleteBtn) deleteBtn.disabled = isWorkingStatus(newStatus);

    const row = statusCell ? statusCell.closest('tr') : null;
    if (row) {
        const editBtn = row.querySelector('.btn-edit-transformed');
        if (editBtn) editBtn.disabled = isWorkingStatus(newStatus);
    }
    checkUploadButtonState();
}

// ------------------------------------ Redimensionamiento de columnas de la tabla
function initTableResizers() {
    const resizers = document.querySelectorAll('.table-section .resizer');

    resizers.forEach(resizer => {
        const th = resizer.parentElement;
        let startX = 0;
        let startWidth = 0;

        const onMouseMove = (e) => {
            const diff = e.pageX - startX;
            const newWidth = Math.max(65, startWidth + diff);
            th.style.width = `${newWidth}px`;
        };

        const onMouseUp = () => {
            resizer.classList.remove('resizing');
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
        };

        resizer.addEventListener('mousedown', (e) => {
            e.preventDefault();
            e.stopPropagation();
            startX = e.pageX;
            startWidth = th.offsetWidth;
            resizer.classList.add('resizing');
            document.addEventListener('mousemove', onMouseMove);
            document.addEventListener('mouseup', onMouseUp);
        });

        resizer.addEventListener('click', (e) => {
            e.stopPropagation();
        });
    });
}

// ---------------------------------------------------------------- Borrado
btnCancelDelete.addEventListener('click', () => { deleteModal.classList.add('hidden'); fileToDeleteId = null; });
deleteModal.addEventListener('click', (e) => { if (e.target === deleteModal) { deleteModal.classList.add('hidden'); fileToDeleteId = null; } });
btnConfirmDelete.addEventListener('click', () => {
    if (fileToDeleteId) {
        filesToUpload = filesToUpload.filter(f => f.id !== fileToDeleteId);
        renderTable();
        checkUploadButtonState();
        addLog("Archivo eliminado de la lista.", "info");
    }
    deleteModal.classList.add('hidden');
    fileToDeleteId = null;
});

if (btnClearAllUploads) {
    btnClearAllUploads.addEventListener('click', () => {
        if (!btnClearAllUploads.disabled && filesToUpload.length > 0 && deleteAllModal) {
            deleteAllModal.classList.remove('hidden');
        }
    });
}
if (btnCancelDeleteAll && deleteAllModal) {
    btnCancelDeleteAll.addEventListener('click', () => { deleteAllModal.classList.add('hidden'); });
    deleteAllModal.addEventListener('click', (e) => { if (e.target === deleteAllModal) deleteAllModal.classList.add('hidden'); });
}
if (btnConfirmDeleteAll) {
    btnConfirmDeleteAll.addEventListener('click', () => {
        filesToUpload = [];
        renderTable();
        checkUploadButtonState();
        addLog("Se han eliminado todos los archivos de la tabla.", "warning");
        if (deleteAllModal) deleteAllModal.classList.add('hidden');
    });
}

if (btnClearCompletedUploads) {
    btnClearCompletedUploads.addEventListener('click', () => {
        if (!btnClearCompletedUploads.disabled && filesToUpload.some(f => f.status === 'Subido OK') && deleteOkModal) {
            deleteOkModal.classList.remove('hidden');
        }
    });
}
if (btnCancelDeleteOk && deleteOkModal) {
    btnCancelDeleteOk.addEventListener('click', () => { deleteOkModal.classList.add('hidden'); });
    deleteOkModal.addEventListener('click', (e) => { if (e.target === deleteOkModal) deleteOkModal.classList.add('hidden'); });
}
if (btnConfirmDeleteOk) {
    btnConfirmDeleteOk.addEventListener('click', () => {
        const totalBefore = filesToUpload.length;
        filesToUpload = filesToUpload.filter(f => f.status !== 'Subido OK');
        renderTable();
        checkUploadButtonState();
        addLog(`Se han eliminado ${totalBefore - filesToUpload.length} archivo(s) con estado 'Subido OK'.`, "info");
        if (deleteOkModal) deleteOkModal.classList.add('hidden');
    });
}

// ---------------------------------------------------------------- Borrado en Descargas
if (btnCancelDeleteDownload && deleteDownloadModal) {
    btnCancelDeleteDownload.addEventListener('click', () => {
        deleteDownloadModal.classList.add('hidden');
        downloadToDeleteId = null;
    });
    deleteDownloadModal.addEventListener('click', (e) => {
        if (e.target === deleteDownloadModal) {
            deleteDownloadModal.classList.add('hidden');
            downloadToDeleteId = null;
        }
    });
}

if (btnConfirmDeleteDownload) {
    btnConfirmDeleteDownload.addEventListener('click', () => {
        if (downloadToDeleteId) {
            downloadsList = downloadsList.filter(it => it.id !== downloadToDeleteId);
            renderDownloadsTable();
            checkDownloadButtonState();
            updateBadges();
            syncHeaderCheckbox();
            addLog("Descarga eliminada de la lista.", "info");
        }
        if (deleteDownloadModal) deleteDownloadModal.classList.add('hidden');
        downloadToDeleteId = null;
    });
}

if (btnClearAllDownloads) {
    btnClearAllDownloads.addEventListener('click', () => {
        if (!btnClearAllDownloads.disabled && downloadsList.length > 0 && deleteAllDownloadsModal) {
            deleteAllDownloadsModal.classList.remove('hidden');
        }
    });
}
if (btnCancelDeleteAllDownloads && deleteAllDownloadsModal) {
    btnCancelDeleteAllDownloads.addEventListener('click', () => {
        deleteAllDownloadsModal.classList.add('hidden');
    });
    deleteAllDownloadsModal.addEventListener('click', (e) => {
        if (e.target === deleteAllDownloadsModal) deleteAllDownloadsModal.classList.add('hidden');
    });
}
if (btnConfirmDeleteAllDownloads) {
    btnConfirmDeleteAllDownloads.addEventListener('click', async () => {
        downloadsList = [];
        await window.TelegramAPI.clearDownloads('all');
        renderDownloadsTable();
        checkDownloadButtonState();
        updateBadges();
        syncHeaderCheckbox();
        addLog("Se han eliminado todos los archivos de la tabla de descargas.", "warning");
        if (deleteAllDownloadsModal) deleteAllDownloadsModal.classList.add('hidden');
    });
}

if (btnClearCompletedDownloads) {
    btnClearCompletedDownloads.addEventListener('click', () => {
        if (!btnClearCompletedDownloads.disabled && downloadsList.some(it => it.status === 'Finalizado OK' || it.status === 'Completado') && deleteOkDownloadsModal) {
            deleteOkDownloadsModal.classList.remove('hidden');
        }
    });
}
if (btnCancelDeleteOkDownloads && deleteOkDownloadsModal) {
    btnCancelDeleteOkDownloads.addEventListener('click', () => {
        deleteOkDownloadsModal.classList.add('hidden');
    });
    deleteOkDownloadsModal.addEventListener('click', (e) => {
        if (e.target === deleteOkDownloadsModal) deleteOkDownloadsModal.classList.add('hidden');
    });
}
if (btnConfirmDeleteOkDownloads) {
    btnConfirmDeleteOkDownloads.addEventListener('click', async () => {
        const totalBefore = downloadsList.length;
        downloadsList = downloadsList.filter(it => it.status !== 'Finalizado OK' && it.status !== 'Completado');
        await window.TelegramAPI.clearDownloads('completed');
        renderDownloadsTable();
        checkDownloadButtonState();
        updateBadges();
        syncHeaderCheckbox();
        addLog(tvT('dyn.removed_finished','',{count: totalBefore - downloadsList.length}), "info");
        if (deleteOkDownloadsModal) deleteOkDownloadsModal.classList.add('hidden');
    });
}

// ---------------------------------------------------------------- Descarga de tema (Modal)
if (btnConfirmDownloadTopic) {
    btnConfirmDownloadTopic.addEventListener('click', async () => {
        if (downloadTopicModal) downloadTopicModal.classList.add('hidden');
        if (pendingTopicDownload) {
            const { categoryId, topicId, topicName } = pendingTopicDownload;
            pendingTopicDownload = null;
            await promptAndAddTopicVideosToDownloadList(categoryId, topicId, topicName);
        }
    });
}

if (btnCancelDownloadTopic) {
    btnCancelDownloadTopic.addEventListener('click', () => {
        if (downloadTopicModal) downloadTopicModal.classList.add('hidden');
        pendingTopicDownload = null;
    });
}

if (downloadTopicModal) {
    downloadTopicModal.addEventListener('click', (e) => {
        if (e.target === downloadTopicModal) {
            downloadTopicModal.classList.add('hidden');
            pendingTopicDownload = null;
        }
    });
}

// ------------------------------------------------------------------ Subida
async function runOne(fileObj, categoryId, topicId) {
    const startedAt = performance.now();
    updateRowStatus(fileObj.id, 'Preparando...');

    const destLabel = fileObj.destinationLabel || (fileObj.topicName ? `${fileObj.categoryName || ''} › ${fileObj.topicName}` : (fileObj.categoryName || ''));
    try {
        await window.TelegramAPI.uploadFile(
            fileObj, categoryId, topicId,
            (statusText, meta) => { if (!cancelRequested) updateRowStatus(fileObj.id, statusText, meta); }
        );
        const duration = window.TelegramAPI.formatDuration((performance.now() - startedAt) / 1000);
        updateRowStatus(fileObj.id, 'Subido OK');
        addLog(tvT('dyn.upload_done','',{dest: destLabel, name: fileObj.transformedName, duration}), "success");
    } catch (error) {
        if (error.cancelled || cancelRequested) {
            updateRowStatus(fileObj.id, 'Cancelado');
            addLog(`Subida cancelada: ${fileObj.transformedName}`, "warning");
        } else {
            updateRowStatus(fileObj.id, 'Error en subida');
            addLog(`Error en ${fileObj.transformedName} [${destLabel}]: ${error.message}`, "error");
        }
    }
}

async function executeUploadProcess() {
    if (uploading) return;
    const defaultCategoryId = categoriaSelect.value;
    const defaultTopicId = subcategoriaSelect.value || null;

    uploading = true;
    cancelRequested = false;
    setFormLocked(true);
    btnSubir.disabled = true;
    btnReintentar.disabled = true;
    btnCrearTema.disabled = true;
    btnSeleccionar.disabled = true;
    if (btnClearAllUploads) btnClearAllUploads.disabled = true;
    if (btnClearCompletedUploads) btnClearCompletedUploads.disabled = true;
    btnCancelar.disabled = false;
    btnCancelar.classList.remove('hidden');

    addLog("Iniciando proceso de subida...", "info");

    const queue = filesToUpload.filter(f => UPLOADABLE.includes(f.status)).sort(compareForUpload);

    await new Promise((resolve) => {
        const running = new Set();
        let bigRunning = false;

        const pump = () => {
            if (!cancelRequested) {
                while (queue.length > 0) {
                    const next = queue[0];
                    const isBig = (next.size || 0) > SMALL_FILE_BYTES;

                    const targetCat = next.categoryId || defaultCategoryId;
                    const targetTop = next.topicId !== undefined ? next.topicId : defaultTopicId;
                    const grupo = telegramData.find(g => String(g.id) === String(targetCat));
                    const isTopic = Boolean(targetTop || (grupo && grupo.tieneTemas));

                    if (isTopic) {
                        // Para temas/series: subida estrictamente secuencial para mantener orden 01, 02.part1, 02.part2, 03...
                        if (running.size > 0) break;
                    } else {
                        if (bigRunning) break;
                        if (isBig ? running.size > 0 : running.size >= SMALL_CONCURRENCY) break;
                    }

                    queue.shift();
                    running.add(next.id);
                    if (isBig) bigRunning = true;
                    runOne(next, targetCat, targetTop).finally(() => {
                        running.delete(next.id);
                        if (isBig) bigRunning = false;
                        pump();
                    });
                }
            }
            if (running.size === 0 && (queue.length === 0 || cancelRequested)) resolve();
        };
        pump();
    });

    uploading = false;
    btnCancelar.classList.add('hidden');
    setFormLocked(false);
    addLog(cancelRequested
        ? "Subida cancelada. Los archivos pendientes siguen en la lista."
        : "Cola de subida procesada.", cancelRequested ? "warning" : "info");
    cancelRequested = false;

    // Asegurar que ninguna fila quede en 'Cancelando...' ni en estado de ejecución
    filesToUpload.forEach(f => {
        if (f.status === 'Cancelando...' || isWorkingStatus(f.status)) {
            updateRowStatus(f.id, 'Cancelado');
        }
    });

    validateForm();
    checkUploadButtonState();

    if (filesToUpload.some(f => f.status === 'Subido OK')) {
        refreshSidebar();
    }
}

btnSubir.addEventListener('click', executeUploadProcess);

btnReintentar.addEventListener('click', async () => {
    addLog("Preparando archivos para reintentar la subida...", "info");
    filesToUpload.forEach(fileObj => {
        if (fileObj.status === 'Error en subida') updateRowStatus(fileObj.id, 'Pendiente Subir');
    });
    await executeUploadProcess();
});

btnCancelar.addEventListener('click', async () => {
    if (!uploading || cancelRequested) return;
    cancelRequested = true;
    btnCancelar.disabled = true;
    addLog("Cancelando subida...", "warning");

    const running = filesToUpload.filter(f => isWorkingStatus(f.status));
    running.forEach(f => updateRowStatus(f.id, 'Cancelando...'));

    const ids = running.map(f => f.id);
    try {
        await window.TelegramAPI.cancelUploads(ids);
    } catch (error) {
        addLog(`No se pudo cancelar: ${error.message}`, "error");
    }
});

// Aviso si se intenta cerrar la pestaña mientras se sube
window.addEventListener('beforeunload', (e) => {
    if (uploading) {
        e.preventDefault();
        e.returnValue = '';
    }
});

