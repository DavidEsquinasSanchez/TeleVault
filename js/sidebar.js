// js/sidebar.js — utilidades, conexión, inicio y barra lateral
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

// ------------------------------------------------------------- Utilidades
function isWorkingStatus(status) {
    return WORKING.some(prefix => status.startsWith(prefix));
}

const naturalCompare = (a, b) => a.localeCompare(b, 'es', { numeric: true, sensitivity: 'base' });

function parseTransformedTitle(title) {
    if (!title) return { series: '', season: 0, episode: 0, part: 0, isEpisode: false };

    let clean = title.trim();
    let partNum = 0;

    // 1. Detectar corte binario tipo .001, .002
    const numericPartMatch = clean.match(/\.(\d{3,4})$/);
    if (numericPartMatch) {
        partNum = parseInt(numericPartMatch[1], 10);
        clean = clean.substring(0, numericPartMatch.index);
        // Volumen 7z: "Peli.7z.001" -> "Peli"
        clean = clean.replace(/\.7z$/i, '');
    }

    // 2. Quitar extensión de vídeo (ej: .mp4, .mkv) si queda al final
    const dotIdx = clean.lastIndexOf('.');
    if (dotIdx > 0) {
        clean = clean.substring(0, dotIdx);
    }

    // 3. Detectar compatibilidad con partes antiguas .part1, -part2
    let nameWithoutPart = clean;
    const legacyPartMatch = clean.match(/[\._-]part(\d+)$/i);
    if (legacyPartMatch) {
        if (!partNum) partNum = parseInt(legacyPartMatch[1], 10);
        nameWithoutPart = clean.substring(0, legacyPartMatch.index);
    }

    const matchX = nameWithoutPart.match(/^(.*?)(?:^|\s+)(\d+)x(\d+)(.*?)$/i);
    if (matchX) {
        const series = (matchX[1] + (matchX[4] || '')).trim();
        const season = parseInt(matchX[2], 10);
        // El episodio va completo: 1x101 es el 101, no el 01.
        const episode = parseInt(matchX[3], 10);
        return {
            series: series.toLowerCase(),
            season: season,
            episode: episode,
            part: partNum,
            isEpisode: true
        };
    }

    const matchSE = nameWithoutPart.match(/^(.*?)(?:^|\s+)s(\d+)e(\d+)(.*?)$/i);
    if (matchSE) {
        const series = (matchSE[1] + (matchSE[4] || '')).trim();
        const season = parseInt(matchSE[2], 10);
        const episode = parseInt(matchSE[3], 10);
        return {
            series: series.toLowerCase(),
            season: season,
            episode: episode,
            part: partNum,
            isEpisode: true
        };
    }

    // Cap.401 / Cap.104: concatenación solo con prefijo explícito.
    const matchCap = nameWithoutPart.match(/^(.*?)(?:capitulo|episodio|cap|ep)\.?\s*(\d{1,2})(\d{2})(?:[^0-9a-z]|$)/i);
    if (matchCap && parseInt(matchCap[3], 10) > 0) {
        return {
            series: matchCap[1].trim().toLowerCase(),
            season: parseInt(matchCap[2], 10),
            episode: parseInt(matchCap[3], 10),
            part: partNum,
            isEpisode: true
        };
    }

    // Numeración absoluta: número suelto de 3 dígitos = episodio
    // completo (Keroro 103 -> T1E103), saltando resoluciones.
    for (const m of nameWithoutPart.matchAll(/(?:^|[^0-9a-z])(\d{3})(?:[^0-9a-z]|$)/gi)) {
        const candidate = parseInt(m[1], 10);
        if (candidate === 0 || candidate === 360
                || candidate === 480 || candidate === 720) continue;
        return {
            series: nameWithoutPart.substring(0, m.index).trim().toLowerCase(),
            season: 1,
            episode: candidate,
            part: partNum,
            isEpisode: true
        };
    }

    return {
        series: nameWithoutPart.toLowerCase(),
        season: 0,
        episode: 0,
        part: partNum,
        isEpisode: false
    };
}

function compareTransformedTitles(aTitle, bTitle) {
    const a = parseTransformedTitle(aTitle);
    const b = parseTransformedTitle(bTitle);

    if (a.isEpisode && b.isEpisode) {
        const seriesCmp = naturalCompare(a.series, b.series);
        if (seriesCmp !== 0) return seriesCmp;
        if (a.season !== b.season) return a.season - b.season;
        if (a.episode !== b.episode) return a.episode - b.episode;
        if (a.part !== b.part) return a.part - b.part;
    } else if (a.series && b.series && a.series === b.series
            && a.part !== b.part) {
        return a.part - b.part;
    }
    return (aTitle || '').localeCompare(bTitle || '', 'es', { numeric: true, sensitivity: 'base' });
}

const compareForUpload = (a, b) => {
    const catA = a.categoryName || a.categoryId || '';
    const catB = b.categoryName || b.categoryId || '';
    if (catA !== catB) {
        return naturalCompare(catA, catB);
    }
    const topA = a.topicName || (a.topicId !== undefined && a.topicId !== null ? String(a.topicId) : '');
    const topB = b.topicName || (b.topicId !== undefined && b.topicId !== null ? String(b.topicId) : '');
    if (topA !== topB) {
        return naturalCompare(topA, topB);
    }
    return compareTransformedTitles(a.transformedName, b.transformedName) || naturalCompare(a.originalName, b.originalName);
};

// ---------------------------------------------------- Estado de conexión
let lastHealthState = { state: 'unknown', key: 'header.bot_checking', fallback: 'Comprobando...' };
function setConn(state, keyOrText, fallback = null) {
    if (connDot) connDot.className = `conn-dot conn-${state}`;
    if (connText) {
        connText.className = `conn-badge conn-badge-${state}`;
        let text = keyOrText;
        if (fallback !== null) {
            lastHealthState = { state, key: keyOrText, fallback };
            text = window.TeleVaultI18n ? window.TeleVaultI18n.t(keyOrText, fallback) : fallback;
        } else {
            lastHealthState = { state, key: null, fallback: keyOrText };
        }
        connText.textContent = text;
    }
}

let wasScanning = false;
async function checkHealth() {
    try {
        const h = await window.TelegramAPI.health();
        if (h.version) {
            if (brandVersionPill) {
                brandVersionPill.textContent = h.version;
                const branchInfo = h.branch ? ` · Rama: ${h.branch}` : '';
                const commitInfo = h.commit ? ` (${h.commit})` : '';
                brandVersionPill.title = `TeleVault ${h.version}${branchInfo}${commitInfo}`;
            }
            if (aboutVersionBadge) {
                aboutVersionBadge.textContent = h.version;
            }
            if (aboutMetaBadge) {
                aboutMetaBadge.classList.add('hidden');
            }
        }

        if (h.bot) {
            if (headerBotUsername) headerBotUsername.textContent = `@${h.bot}`;
            if (modalBotName) modalBotName.textContent = `@${h.bot}`;
        } else {
            if (headerBotUsername) {
                headerBotUsername.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('header.bot_config', 'Configurar Bot') : 'Configurar Bot';
            }
        }

        if (!h.configured) {
            setConn('error', 'header.bot_not_configured', 'Sin configurar');
            if (btnRescanAll) btnRescanAll.classList.remove('is-spinning');
            if (btnModalRescanChannels) btnModalRescanChannels.classList.remove('is-spinning');
        } else if (!h.telegram) {
            setConn('error', 'header.bot_error', 'Desconectado');
            if (btnRescanAll) btnRescanAll.classList.remove('is-spinning');
            if (btnModalRescanChannels) btnModalRescanChannels.classList.remove('is-spinning');
        } else if (h.scanning) {
            wasScanning = true;
            setConn('busy', 'header.bot_syncing', 'Sincronizando…');
            if (btnRescanAll) btnRescanAll.classList.add('is-spinning');
            if (btnModalRescanChannels) btnModalRescanChannels.classList.add('is-spinning');
        } else {
            if (wasScanning) {
                wasScanning = false;
                refreshSidebar();
            }
            setConn('ok', 'header.bot_connected', 'Conectado');
            if (btnRescanAll) btnRescanAll.classList.remove('is-spinning');
            if (btnModalRescanChannels) btnModalRescanChannels.classList.remove('is-spinning');
        }
    } catch (error) {
        setConn('error', error.status === 401 ? tvT('dyn.session_expired','Sesión caducada') : tvT('dyn.no_backend','Sin backend'));
        if (btnRescanAll) btnRescanAll.classList.remove('is-spinning');
        if (btnModalRescanChannels) btnModalRescanChannels.classList.remove('is-spinning');
    }
}

// ------------------------------------------------------------------- Inicio
async function init() {
    addLog(tvT('dyn.starting', "Iniciando aplicación y cargando interfaz..."), "info");
    initTableResizers();
    renderTable();
    renderDownloadsTable();
    renderCopiesTable();
    updateBadges();
    syncHeaderCheckbox();
    syncCopyHeaderCheckbox();
    checkDownloadButtonState();
    checkCopyButtonState();
    checkHealth();
    setInterval(checkHealth, HEALTH_INTERVAL_MS);

    // Comprobar actualizaciones oficiales en segundo plano
    setTimeout(() => {
        checkAppUpdates(false, true);
    }, 1500);

    // 0) Comprobar si hay descarga o copia en curso / cola previa
    try {
        const prog = await window.TelegramAPI.getDownloadProgress();
        if (prog && (prog.active || (prog.queue && prog.queue.length > 0))) {
            downloadsList = prog.queue || [];
            renderDownloadsTable(prog);
            updateBadges();
            if (prog.active) {
                setDownloadLock(true);
                startDownloadPolling();
            }
        }
    } catch (e) {
        // Ignorar error inicial
    }

    try {
        const cProg = await window.TelegramAPI.getCopyProgress();
        if (cProg && (cProg.active || (cProg.queue && cProg.queue.length > 0))) {
            copiesList = (cProg.queue || []).map(it => ({
                ...it,
                checked: it.status !== 'Completado'
            }));
            renderCopiesTable();
            updateBadges();
            syncCopyHeaderCheckbox();
            checkCopyButtonState();
            if (cProg.active) {
                setCopyLock(true);
                startCopyPolling();
            }
        }
    } catch (e) {
        // Ignorar error inicial
    }

    // Sincronizar orden personalizado de canales desde backend si no está en localStorage
    try {
        const serverOrder = await window.TelegramAPI.getSidebarOrder();
        if (serverOrder && typeof serverOrder === 'object') {
            // Conservar también el orden de temas (topics), no solo canales
            localStorage.setItem('televault_sidebar_order', JSON.stringify(serverOrder));
        }
    } catch (_) {}

    // 1) Al instante, con lo que el backend tiene guardado
    let hasCached = false;
    try {
        const cached = await window.TelegramAPI.getGrupos(true);
        if (cached.length > 0) {
            applyGroupsData(cached);
            hasCached = true;
        }
    } catch (error) {
        // el error ya se registra en el log
    }

    // 2) Datos al día desde Telegram (el backend ya los está actualizando en segundo plano)
    try {
        applyGroupsData(await window.TelegramAPI.getGrupos(false));
    } catch (error) {
        if (!hasCached) addLog(tvT('dyn.init_error', "Error crítico al inicializar los datos de Telegram."), "error");
    }
    checkHealth();
}

function getStoredSidebarOrder() {
    try {
        const raw = localStorage.getItem('televault_sidebar_order');
        if (raw) {
            return JSON.parse(raw);
        }
    } catch (_) {}
    return null;
}

function applySidebarOrdering(data) {
    let list = (data || []).filter(g => g.nombre && g.nombre.trim().toLowerCase() !== 'general');
    const order = getStoredSidebarOrder();
    if (order && Array.isArray(order.channels) && order.channels.length > 0) {
        const chMap = new Map(order.channels.map((id, idx) => [String(id), idx]));
        list.sort((a, b) => {
            const hasA = chMap.has(String(a.id));
            const hasB = chMap.has(String(b.id));
            if (hasA && hasB) return chMap.get(String(a.id)) - chMap.get(String(b.id));
            if (hasA) return -1;
            if (hasB) return 1;
            return naturalCompare(a.nombre || '', b.nombre || '');
        });
    } else {
        list.sort((a, b) => naturalCompare(a.nombre || '', b.nombre || ''));
    }
    list.forEach(grupo => {
        if (order && order.video_sort && order.video_sort[String(grupo.id)]) {
            grupo.sort_dir = order.video_sort[String(grupo.id)];
        } else if (!grupo.sort_dir) {
            grupo.sort_dir = 'asc';
        }
        if (grupo.tieneTemas && grupo.temas) {
            const topicOrder = (order && order.topics && Array.isArray(order.topics[String(grupo.id)]))
                ? order.topics[String(grupo.id)] : null;
            if (topicOrder && topicOrder.length > 0) {
                // Orden manual de temas guardado: manda sobre A-Z/Z-A; los temas
                // nuevos (no guardados) van después en orden natural/sort_dir.
                const posMap = new Map(topicOrder.map((id, idx) => [String(id), idx]));
                grupo.temas.sort((a, b) => {
                    const hasA = posMap.has(String(a.id));
                    const hasB = posMap.has(String(b.id));
                    if (hasA && hasB) return posMap.get(String(a.id)) - posMap.get(String(b.id));
                    if (hasA) return -1;
                    if (hasB) return 1;
                    return grupo.sort_dir === 'desc'
                        ? naturalCompare(b.nombre || '', a.nombre || '')
                        : naturalCompare(a.nombre || '', b.nombre || '');
                });
            } else if (grupo.sort_dir === 'desc') {
                grupo.temas.sort((a, b) => naturalCompare(b.nombre || '', a.nombre || ''));
            } else {
                grupo.temas.sort((a, b) => naturalCompare(a.nombre || '', b.nombre || ''));
            }
        } else if (!grupo.tieneTemas && grupo.videos) {
            if (order && order.direct_videos && Array.isArray(order.direct_videos[String(grupo.id)])) {
                const customList = order.direct_videos[String(grupo.id)];
                const posMap = new Map(customList.map((name, idx) => [name, idx]));
                const maxIdx = customList.length;
                grupo.videos.sort((a, b) => {
                    const hasA = posMap.has(a);
                    const hasB = posMap.has(b);
                    if (hasA && hasB) return posMap.get(a) - posMap.get(b);
                    if (hasA) return -1;
                    if (hasB) return 1;
                    return compareTransformedTitles(a, b);
                });
            } else {
                if (grupo.sort_dir === 'desc') {
                    grupo.videos.sort((a, b) => compareTransformedTitles(b, a));
                } else {
                    grupo.videos.sort(compareTransformedTitles);
                }
            }
        }
    });
    return list;
}

function moveGroup(fromIdx, dir) {
    const toIdx = fromIdx + dir;
    if (toIdx < 0 || toIdx >= telegramData.length) return;
    const item = telegramData.splice(fromIdx, 1)[0];
    telegramData.splice(toIdx, 0, item);
    renderSidebar();
    renderCategoriaOptions();
}

function isGeneralTopic(tema) {
    return !!tema && (String(tema.id) === '1' || (tema.nombre || '').trim().toLowerCase() === 'general');
}

// Temas visibles en el sidebar: todos, salvo un "General" vacío. Si General
// tiene vídeos deben verse (y poder descargarse), no quedar ocultos.
function visibleSidebarTopics(grupo) {
    return (grupo && grupo.temas ? grupo.temas : []).filter(
        t => !isGeneralTopic(t) || (Array.isArray(t.videos) && t.videos.length > 0)
    );
}

// Mueve un tema entre los visibles (los índices de la lista filtrada no
// coinciden con grupo.temas si hay un General vacío oculto).
function moveTopic(groupId, topicId, dir) {
    const grupo = telegramData.find(g => String(g.id) === String(groupId));
    if (!grupo || !grupo.temas) return;
    const visibles = visibleSidebarTopics(grupo);
    const vIdx = visibles.findIndex(t => String(t.id) === String(topicId));
    const target = visibles[vIdx + dir];
    if (vIdx < 0 || !target) return;
    const fromIdx = grupo.temas.indexOf(visibles[vIdx]);
    const toIdx = grupo.temas.indexOf(target);
    grupo.temas.splice(fromIdx, 1);
    grupo.temas.splice(toIdx, 0, visibles[vIdx]);
    renderSidebar();
    if (categoriaSelect.value === String(groupId)) {
        populateSubcategorias(grupo);
    }
}

function moveDirectVideo(groupId, fromIdx, dir) {
    const grupo = telegramData.find(g => String(g.id) === String(groupId));
    if (!grupo || !grupo.videos) return;
    const toIdx = fromIdx + dir;
    if (toIdx < 0 || toIdx >= grupo.videos.length) return;
    const item = grupo.videos.splice(fromIdx, 1)[0];
    grupo.videos.splice(toIdx, 0, item);
    renderSidebar();
}

function toggleGroupSort(groupId) {
    const grupo = telegramData.find(g => String(g.id) === String(groupId));
    if (!grupo) return;
    const nextDir = (grupo.sort_dir === 'desc') ? 'asc' : 'desc';
    grupo.sort_dir = nextDir;
    if (grupo.tieneTemas && grupo.temas) {
        if (nextDir === 'desc') {
            grupo.temas.sort((a, b) => naturalCompare(b.nombre || '', a.nombre || ''));
        } else {
            grupo.temas.sort((a, b) => naturalCompare(a.nombre || '', b.nombre || ''));
        }
        if (categoriaSelect.value === String(groupId)) {
            populateSubcategorias(grupo);
        }
    } else if (!grupo.tieneTemas && grupo.videos) {
        if (nextDir === 'desc') {
            grupo.videos.sort((a, b) => compareTransformedTitles(b, a));
        } else {
            grupo.videos.sort(compareTransformedTitles);
        }
    }
    renderSidebar();
}

async function toggleReorderMode() {
    if (!isReorderMode) {
        isReorderMode = true;
        renderSidebar();
    } else {
        isReorderMode = false;
        renderSidebar();
        await saveCurrentSidebarOrder();
    }
}

async function saveCurrentSidebarOrder() {
    const orderData = {
        channels: telegramData.map(g => String(g.id)),
        topics: {},
        video_sort: {},
        direct_videos: {}
    };
    telegramData.forEach(g => {
        if (g.sort_dir) {
            orderData.video_sort[String(g.id)] = g.sort_dir;
        }
        if (g.tieneTemas && Array.isArray(g.temas)) {
            // Persistir el orden manual de temas de este canal/grupo
            orderData.topics[String(g.id)] = g.temas.map(t => String(t.id));
        }
        if (!g.tieneTemas && Array.isArray(g.videos)) {
            orderData.direct_videos[String(g.id)] = g.videos.slice();
        }
    });
    const ok = await window.TelegramAPI.saveSidebarOrder(orderData);
    if (!ok) {
        // Sin confirmación de la API no se anuncia éxito ni se persiste en
        // local: el orden queda solo en pantalla hasta reintentarlo.
        const failMsg = window.TeleVaultI18n ?
            window.TeleVaultI18n.t('sidebar.order_save_failed', 'No se pudo guardar el orden de canales y temas en el servidor. Vuelve a intentarlo.') :
            'No se pudo guardar el orden de canales y temas en el servidor. Vuelve a intentarlo.';
        addLog(failMsg, 'error');
        return false;
    }
    try {
        localStorage.setItem('televault_sidebar_order', JSON.stringify(orderData));
    } catch (_) {}
    const msg = window.TeleVaultI18n ?
        window.TeleVaultI18n.t('sidebar.order_saved', 'Orden de canales y temas guardado correctamente.') :
        'Orden de canales y temas guardado correctamente.';
    addLog(msg, 'success');
    return true;
}

async function handleResetSidebarOrder() {
    const ok = await window.TelegramAPI.resetSidebarOrder();
    if (!ok) {
        const failMsg = window.TeleVaultI18n ?
            window.TeleVaultI18n.t('sidebar.order_save_failed', 'No se pudo guardar el orden de canales y temas en el servidor. Vuelve a intentarlo.') :
            'No se pudo guardar el orden de canales y temas en el servidor. Vuelve a intentarlo.';
        addLog(failMsg, 'error');
        return;
    }
    try {
        localStorage.removeItem('televault_sidebar_order');
    } catch (_) {}
    telegramData.sort((a, b) => naturalCompare(a.nombre || '', b.nombre || ''));
    telegramData.forEach(g => {
        g.sort_dir = 'asc';
        if (g.tieneTemas && g.temas) {
            g.temas.sort((a, b) => naturalCompare(a.nombre || '', b.nombre || ''));
        } else if (!g.tieneTemas && g.videos) {
            g.videos.sort(compareTransformedTitles);
        }
    });
    const msg = window.TeleVaultI18n ? 
        window.TeleVaultI18n.t('sidebar.order_reset', 'Orden restablecido alfabéticamente.') : 
        'Orden restablecido alfabéticamente.';
    addLog(msg, 'info');
    renderSidebar();
    renderCategoriaOptions();
}

// Pinta los datos y conserva lo que el usuario tenía seleccionado en el formulario
function applyGroupsData(data) {
    telegramData = applySidebarOrdering(data);
    if (window.TelegramAPI && window.TelegramAPI.setCatalog) {
        window.TelegramAPI.setCatalog(telegramData);
    }
    refreshQueuedDuplicateStatuses();
    renderSidebar();

    const prevCat = categoriaSelect.value;
    const prevSub = subcategoriaSelect.value;
    renderCategoriaOptions();
    const grupo = telegramData.find(g => g.id === prevCat);
    if (grupo) {
        categoriaSelect.value = prevCat;
        populateSubcategorias(grupo);
        if (prevSub && !serieNuevaCheck.checked &&
            Array.from(subcategoriaSelect.options).some(o => o.value === prevSub)) {
            subcategoriaSelect.value = prevSub;
            syncSubcategoriaCombobox();
        }
    }
    validateForm();
    refreshCopySelectors();
}

btnRefresh.addEventListener('click', () => { window.location.reload(); });

// Recarga rápida (desde la caché del backend) tras subir vídeos
async function refreshSidebar() {
    try {
        applyGroupsData(await window.TelegramAPI.getGrupos(true));
    } catch (error) {
        // el error ya se registra en el log
    }
}

// ------------------------------------------------------------ Barra lateral
function renderSidebar() {
    sidebarGroups.innerHTML = '';
    if (sidebar) {
        sidebar.classList.toggle('reorder-mode', isReorderMode);
    }
    if (btnReorderSidebar) {
        btnReorderSidebar.classList.toggle('active', isReorderMode);
        const reorderTitle = window.TeleVaultI18n ? 
            (isReorderMode ? window.TeleVaultI18n.t('sidebar.save_order_title', 'Guardar nuevo orden') : window.TeleVaultI18n.t('sidebar.reorder_title', 'Organizar canales y temas')) :
            (isReorderMode ? 'Guardar nuevo orden' : 'Organizar canales y temas');
        btnReorderSidebar.title = reorderTitle;
        btnReorderSidebar.setAttribute('aria-label', reorderTitle);
        btnReorderSidebar.innerHTML = isReorderMode ? SVG.saveDisk : SVG.arrowUpDown;
    }
    if (btnResetSidebarOrder) {
        btnResetSidebarOrder.classList.toggle('hidden', !isReorderMode);
    }

    if (!telegramData || telegramData.length === 0) {
        const noChannelsText = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.no_channels', 'No hay canales configurados') : 'No hay canales configurados';
        const addChannelText = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.add_channel_btn', '➕ Añadir canal') : '➕ Añadir canal';
        sidebarGroups.innerHTML = `
            <div class="sidebar-empty">
                <div class="empty-icon">📁</div>
                <div class="empty-text">${escapeHtml(noChannelsText)}</div>
                <button type="button" class="btn-sidebar-add-empty" id="btnSidebarEmptyAdd">${escapeHtml(addChannelText)}</button>
            </div>
        `;
        const btnEmpty = document.getElementById('btnSidebarEmptyAdd');
        if (btnEmpty) btnEmpty.addEventListener('click', () => openChannelsModal(true));
        return;
    }
    const sidebarQuery = sidebarSearchQuery.trim().toLowerCase();
    const groupMatches = (grupo) => !sidebarQuery
        || (grupo.nombre || '').toLowerCase().includes(sidebarQuery)
        || (grupo.temas || []).some(t => (t.nombre || '').toLowerCase().includes(sidebarQuery));
    telegramData.forEach((grupo, gIdx) => {
        if (!groupMatches(grupo)) return;
        const folderDiv = document.createElement('div');
        folderDiv.className = 'folder-item folder-collapsible';
        const isChannelExpanded = expandedChannels.has(grupo.id);
        if (isChannelExpanded) {
            folderDiv.classList.add('expanded');
        }

        const titleDiv = document.createElement('div');
        titleDiv.className = 'folder-title';
        titleDiv.tabIndex = 0;
        titleDiv.setAttribute('role', 'button');
        titleDiv.setAttribute('aria-expanded', String(isChannelExpanded));
        titleDiv.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.toggle_channel_title', 'Haz clic para comprimir o descomprimir este canal') : 'Haz clic para comprimir o descomprimir este canal';

        if (isReorderMode) {
            const dragHandle = document.createElement('span');
            dragHandle.className = 'folder-drag-handle';
            dragHandle.textContent = '⠿';
            dragHandle.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.drag_handle_title', 'Arrastra para mover') : 'Arrastra para mover';
            dragHandle.addEventListener('click', (e) => e.stopPropagation());
            titleDiv.appendChild(dragHandle);
        }

        const toggleIcon = document.createElement('span');
        toggleIcon.className = 'folder-toggle-icon';
        toggleIcon.textContent = '▶';

        const folderIcon = document.createElement('span');
        folderIcon.className = 'folder-emoji';
        folderIcon.textContent = isChannelExpanded ? '📂' : '📁';

        const titleText = document.createElement('span');
        titleText.className = 'folder-title-text';
        if (sidebarQuery && (grupo.nombre || '').toLowerCase().includes(sidebarQuery)) {
            const idx = grupo.nombre.toLowerCase().indexOf(sidebarQuery);
            const mark = document.createElement('mark');
            mark.textContent = grupo.nombre.slice(idx, idx + sidebarQuery.length);
            titleText.append(document.createTextNode(grupo.nombre.slice(0, idx)), mark,
                document.createTextNode(grupo.nombre.slice(idx + sidebarQuery.length)));
        } else {
            titleText.textContent = grupo.nombre;
        }

        titleDiv.append(toggleIcon, folderIcon, titleText);

        if (!isReorderMode && !grupo.tieneTemas && grupo.videos && grupo.videos.length > 0) {
            const chCount = document.createElement('span');
            chCount.className = 'video-count';
            chCount.textContent = grupo.videos.length;

            const btnDlChannel = document.createElement('button');
            btnDlChannel.type = 'button';
            btnDlChannel.className = 'btn-download-topic';
            const dlAllTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.download_all_topic', 'Descargar todos los archivos') : 'Descargar todos los archivos';
            btnDlChannel.title = isDownloading ? getDownloadLockedMsg() : dlAllTitle;
            btnDlChannel.disabled = isDownloading;
            btnDlChannel.innerHTML = SVG.download;
            btnDlChannel.addEventListener('click', (e) => {
                e.stopPropagation();
                if (isDownloading) return;
                pendingTopicDownload = { categoryId: grupo.id, topicId: null, topicName: grupo.nombre };
                if (downloadTopicModalText) {
                    downloadTopicModalText.textContent = tvT('dyn.confirm_download_channel', '', {name: grupo.nombre, count: grupo.videos.length});
                }
                if (downloadTopicModal) {
                    downloadTopicModal.classList.remove('hidden');
                }
            });

            titleDiv.append(chCount, btnDlChannel);
        }

        if (isReorderMode) {
            const orderActions = document.createElement('div');
            orderActions.className = 'folder-order-actions';

            const btnSort = document.createElement('button');
            btnSort.type = 'button';
            btnSort.className = 'btn-sort-toggle';
            const isDesc = (grupo.sort_dir === 'desc');
            btnSort.textContent = isDesc ? 'Z-A' : 'A-Z';
            btnSort.title = isDesc ? 
                (window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.sort_az', 'Ordenar A-Z') : 'Ordenar A-Z') : 
                (window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.sort_za', 'Ordenar Z-A') : 'Ordenar Z-A');
            btnSort.addEventListener('click', (e) => {
                e.stopPropagation();
                toggleGroupSort(grupo.id);
            });

            const btnUp = document.createElement('button');
            btnUp.type = 'button';
            btnUp.className = 'btn-move-arrow';
            btnUp.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_up', 'Subir posición') : 'Subir posición';
            btnUp.innerHTML = SVG.chevronUp;
            btnUp.disabled = (gIdx === 0);
            btnUp.addEventListener('click', (e) => {
                e.stopPropagation();
                moveGroup(gIdx, -1);
            });

            const btnDown = document.createElement('button');
            btnDown.type = 'button';
            btnDown.className = 'btn-move-arrow';
            btnDown.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_down', 'Bajar posición') : 'Bajar posición';
            btnDown.innerHTML = SVG.chevronDown;
            btnDown.disabled = (gIdx === telegramData.length - 1);
            btnDown.addEventListener('click', (e) => {
                e.stopPropagation();
                moveGroup(gIdx, 1);
            });

            orderActions.append(btnSort, btnUp, btnDown);
            titleDiv.appendChild(orderActions);

            folderDiv.setAttribute('draggable', 'true');
            folderDiv.addEventListener('dragstart', (e) => {
                if (!isReorderMode) return;
                draggedItem = { type: 'group', id: String(grupo.id), index: gIdx };
                e.dataTransfer.setData('text/plain', JSON.stringify(draggedItem));
                e.dataTransfer.effectAllowed = 'move';
                folderDiv.classList.add('dragging');
            });
            folderDiv.addEventListener('dragend', () => {
                folderDiv.classList.remove('dragging');
                document.querySelectorAll('.drag-over-top, .drag-over-bottom').forEach(el => {
                    el.classList.remove('drag-over-top', 'drag-over-bottom');
                });
                draggedItem = null;
            });
            folderDiv.addEventListener('dragover', (e) => {
                if (!isReorderMode || !draggedItem || draggedItem.type !== 'group') return;
                e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
                const rect = folderDiv.getBoundingClientRect();
                const midY = rect.top + rect.height / 2;
                if (e.clientY < midY) {
                    folderDiv.classList.add('drag-over-top');
                    folderDiv.classList.remove('drag-over-bottom');
                } else {
                    folderDiv.classList.add('drag-over-bottom');
                    folderDiv.classList.remove('drag-over-top');
                }
            });
            folderDiv.addEventListener('dragleave', () => {
                folderDiv.classList.remove('drag-over-top', 'drag-over-bottom');
            });
            folderDiv.addEventListener('drop', (e) => {
                if (!isReorderMode || !draggedItem || draggedItem.type !== 'group') return;
                e.preventDefault();
                e.stopPropagation();
                folderDiv.classList.remove('drag-over-top', 'drag-over-bottom');
                const fromIdx = draggedItem.index;
                const rect = folderDiv.getBoundingClientRect();
                const isTop = e.clientY < (rect.top + rect.height / 2);
                let toIdx = isTop ? gIdx : gIdx + 1;
                if (fromIdx < toIdx) toIdx--;
                if (fromIdx !== toIdx) {
                    const item = telegramData.splice(fromIdx, 1)[0];
                    telegramData.splice(toIdx, 0, item);
                    renderSidebar();
                    renderCategoriaOptions();
                }
            });
        }

        folderDiv.appendChild(titleDiv);

        const toggleChannel = () => {
            if (expandedChannels.has(grupo.id)) {
                expandedChannels.delete(grupo.id);
            } else {
                expandedChannels.add(grupo.id);
            }
            const nowExpanded = expandedChannels.has(grupo.id);
            folderDiv.classList.toggle('expanded', nowExpanded);
            titleDiv.setAttribute('aria-expanded', String(nowExpanded));
            folderIcon.textContent = nowExpanded ? '📂' : '📁';
        };

        titleDiv.addEventListener('click', toggleChannel);
        titleDiv.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                toggleChannel();
            }
        });

        // "General" solo se oculta si está vacío; con vídeos debe mostrarse
        const temasFiltrados = visibleSidebarTopics(grupo);

        if (grupo.tieneTemas && temasFiltrados.length > 0) {
            const sublist = document.createElement('ul');
            sublist.className = 'subfolder-list';

            temasFiltrados.forEach((tema, tIdx) => {
                const subItem = document.createElement('li');
                subItem.className = 'subfolder-item';

                // Vídeos del tema, ordenados por número de capítulo / parte
                const videos = (tema.videos || []).slice().sort(compareTransformedTitles);

                if (videos.length === 0 && !isReorderMode) {
                    subItem.textContent = tema.nombre;
                } else if (videos.length === 0) {
                    // Tema vacío en modo organizar: también debe poder moverse
                    const emptyRow = document.createElement('div');
                    emptyRow.className = 'subfolder-row';
                    const emptyName = document.createElement('span');
                    emptyName.className = 'subfolder-name';
                    emptyName.textContent = tema.nombre;
                    const emptyActions = document.createElement('div');
                    emptyActions.className = 'subfolder-order-actions';
                    const btnUpEmpty = document.createElement('button');
                    btnUpEmpty.type = 'button';
                    btnUpEmpty.className = 'btn-move-arrow';
                    btnUpEmpty.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_up', 'Subir posición') : 'Subir posición';
                    btnUpEmpty.innerHTML = SVG.chevronUp;
                    btnUpEmpty.disabled = (tIdx === 0);
                    btnUpEmpty.addEventListener('click', (e) => { e.stopPropagation(); moveTopic(grupo.id, tema.id, -1); });
                    const btnDownEmpty = document.createElement('button');
                    btnDownEmpty.type = 'button';
                    btnDownEmpty.className = 'btn-move-arrow';
                    btnDownEmpty.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_down', 'Bajar posición') : 'Bajar posición';
                    btnDownEmpty.innerHTML = SVG.chevronDown;
                    btnDownEmpty.disabled = (tIdx === temasFiltrados.length - 1);
                    btnDownEmpty.addEventListener('click', (e) => { e.stopPropagation(); moveTopic(grupo.id, tema.id, 1); });
                    emptyActions.append(btnUpEmpty, btnDownEmpty);
                    emptyRow.append(emptyName, emptyActions);
                    subItem.appendChild(emptyRow);
                } else {
                    const key = `${grupo.id}:${tema.id}`;
                    subItem.classList.add('subfolder-collapsible');

                    const row = document.createElement('div');
                    row.className = 'subfolder-row';
                    row.tabIndex = 0;
                    row.setAttribute('role', 'button');

                    if (isReorderMode) {
                        const topicDrag = document.createElement('span');
                        topicDrag.className = 'subfolder-drag-handle';
                        topicDrag.textContent = '⠿';
                        topicDrag.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.drag_handle_title', 'Arrastra para mover') : 'Arrastra para mover';
                        topicDrag.addEventListener('click', (e) => e.stopPropagation());
                        row.appendChild(topicDrag);
                    }

                    const icon = document.createElement('span');
                    icon.className = 'toggle-icon';
                    icon.textContent = '▶';

                    const name = document.createElement('span');
                    name.className = 'subfolder-name';
                    name.textContent = tema.nombre;

                    const count = document.createElement('span');
                    count.className = 'video-count';
                    count.textContent = videos.length;

                    row.append(icon, name, count);

                    if (isReorderMode) {
                        const topicActions = document.createElement('div');
                        topicActions.className = 'subfolder-order-actions';

                        const btnUp = document.createElement('button');
                        btnUp.type = 'button';
                        btnUp.className = 'btn-move-arrow';
                        btnUp.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_up', 'Subir posición') : 'Subir posición';
                        btnUp.innerHTML = SVG.chevronUp;
                        btnUp.disabled = (tIdx === 0);
                        btnUp.addEventListener('click', (e) => {
                            e.stopPropagation();
                            moveTopic(grupo.id, tema.id, -1);
                        });

                        const btnDown = document.createElement('button');
                        btnDown.type = 'button';
                        btnDown.className = 'btn-move-arrow';
                        btnDown.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_down', 'Bajar posición') : 'Bajar posición';
                        btnDown.innerHTML = SVG.chevronDown;
                        btnDown.disabled = (tIdx === temasFiltrados.length - 1);
                        btnDown.addEventListener('click', (e) => {
                            e.stopPropagation();
                            moveTopic(grupo.id, tema.id, 1);
                        });

                        topicActions.append(btnUp, btnDown);
                        row.appendChild(topicActions);

                        subItem.setAttribute('draggable', 'true');
                        subItem.addEventListener('dragstart', (e) => {
                            if (!isReorderMode) return;
                            e.stopPropagation();
                            draggedItem = { type: 'topic', groupId: String(grupo.id), topicId: String(tema.id) };
                            e.dataTransfer.setData('text/plain', JSON.stringify(draggedItem));
                            e.dataTransfer.effectAllowed = 'move';
                            subItem.classList.add('dragging');
                        });
                        subItem.addEventListener('dragend', (e) => {
                            e.stopPropagation();
                            subItem.classList.remove('dragging');
                            document.querySelectorAll('.drag-over-top, .drag-over-bottom').forEach(el => {
                                el.classList.remove('drag-over-top', 'drag-over-bottom');
                            });
                            draggedItem = null;
                        });
                        subItem.addEventListener('dragover', (e) => {
                            if (!isReorderMode || !draggedItem || draggedItem.type !== 'topic') return;
                            if (draggedItem.groupId !== String(grupo.id)) return;
                            e.preventDefault();
                            e.stopPropagation();
                            e.dataTransfer.dropEffect = 'move';
                            const rect = subItem.getBoundingClientRect();
                            const midY = rect.top + rect.height / 2;
                            if (e.clientY < midY) {
                                subItem.classList.add('drag-over-top');
                                subItem.classList.remove('drag-over-bottom');
                            } else {
                                subItem.classList.add('drag-over-bottom');
                                subItem.classList.remove('drag-over-top');
                            }
                        });
                        subItem.addEventListener('dragleave', (e) => {
                            e.stopPropagation();
                            subItem.classList.remove('drag-over-top', 'drag-over-bottom');
                        });
                        subItem.addEventListener('drop', (e) => {
                            if (!isReorderMode || !draggedItem || draggedItem.type !== 'topic') return;
                            if (draggedItem.groupId !== String(grupo.id)) return;
                            e.preventDefault();
                            e.stopPropagation();
                            subItem.classList.remove('drag-over-top', 'drag-over-bottom');
                            const draggedTopic = (grupo.temas || []).find(t => String(t.id) === draggedItem.topicId);
                            const fromIdx = draggedTopic ? grupo.temas.indexOf(draggedTopic) : -1;
                            const rect = subItem.getBoundingClientRect();
                            const isTop = e.clientY < (rect.top + rect.height / 2);
                            if (draggedTopic && draggedTopic !== tema && fromIdx >= 0) {
                                grupo.temas.splice(fromIdx, 1);
                                let toIdx = grupo.temas.indexOf(tema) + (isTop ? 0 : 1);
                                grupo.temas.splice(toIdx, 0, draggedTopic);
                                renderSidebar();
                                if (categoriaSelect.value === String(grupo.id)) {
                                    populateSubcategorias(grupo);
                                }
                            }
                        });
                    } else {
                        // Botón de descarga de todos los vídeos del tema
                        const btnDlTopic = document.createElement('button');
                        btnDlTopic.type = 'button';
                        btnDlTopic.className = 'btn-download-topic';
                        const dlAllTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.download_all_topic', 'Descargar todos los archivos') : 'Descargar todos los archivos';
                        btnDlTopic.title = isDownloading ? getDownloadLockedMsg() : dlAllTitle;
                        btnDlTopic.disabled = isDownloading;
                        btnDlTopic.innerHTML = SVG.download;
                        btnDlTopic.addEventListener('click', (e) => {
                            e.stopPropagation();
                            if (isDownloading) return;
                            pendingTopicDownload = { categoryId: grupo.id, topicId: tema.id, topicName: tema.nombre };
                            if (downloadTopicModalText) {
                                downloadTopicModalText.textContent = tvT('dyn.confirm_download_topic', '', {name: tema.nombre});
                            }
                            if (downloadTopicModal) {
                                downloadTopicModal.classList.remove('hidden');
                            }
                        });
                        row.appendChild(btnDlTopic);
                    }

                    const videoList = document.createElement('ul');
                    videoList.className = 'video-list';
                    let videoListBuilt = false;
                    const buildVideoList = () => {
                    if (videoListBuilt) return;
                    videoListBuilt = true;
                    const LAZY_VIDEO_LIMIT = 200;
                    const renderVideos = (list) => list.forEach(v => {
                        const li = document.createElement('li');
                        li.className = 'video-item';

                        const vTitle = document.createElement('span');
                        vTitle.className = 'video-item-title';
                        vTitle.textContent = v;
                        vTitle.title = v;
                        markVideoIntegrity(vTitle, grupo, v);

                        const btnDlVideo = document.createElement('button');
                        btnDlVideo.type = 'button';
                        btnDlVideo.className = 'btn-download-video';
                        const dlVideoTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.download_video', 'Descargar video') : 'Descargar video';
                        btnDlVideo.title = isDownloading ? getDownloadLockedMsg() : dlVideoTitle;
                        btnDlVideo.disabled = isDownloading;
                        btnDlVideo.innerHTML = SVG.download;
                        btnDlVideo.addEventListener('click', async (e) => {
                            e.stopPropagation();
                            if (isDownloading) return;
                            await promptAndAddVideoToDownloadList(grupo.id, tema.id, v);
                        });

                        li.append(vTitle, btnDlVideo);
                        videoList.appendChild(li);
                    });
                    renderVideos(videos.slice(0, LAZY_VIDEO_LIMIT));
                    if (videos.length > LAZY_VIDEO_LIMIT) {
                        const moreLi = document.createElement('li');
                        const btnMore = document.createElement('button');
                        btnMore.type = 'button';
                        btnMore.className = 'btn-show-more-videos';
                        btnMore.textContent = `Mostrar los ${videos.length - LAZY_VIDEO_LIMIT} restantes`;
                        btnMore.addEventListener('click', (e) => {
                            e.stopPropagation();
                            renderVideos(videos.slice(LAZY_VIDEO_LIMIT));
                            moreLi.remove();
                        });
                        moreLi.appendChild(btnMore);
                        videoList.appendChild(moreLi);
                    }
                    };

                    subItem.append(row, videoList);

                    const setExpanded = (open) => {
                        if (open) buildVideoList();
                        subItem.classList.toggle('expanded', open);
                        row.setAttribute('aria-expanded', String(open));
                        if (open) expandedTopics.add(key); else expandedTopics.delete(key);
                    };
                    setExpanded(expandedTopics.has(key));

                    row.addEventListener('click', () => setExpanded(!subItem.classList.contains('expanded')));
                    row.addEventListener('keydown', (e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            row.click();
                        }
                    });
                }
                sublist.appendChild(subItem);
            });
            folderDiv.appendChild(sublist);
        } else if (!grupo.tieneTemas && grupo.videos && grupo.videos.length > 0) {
            const videoList = document.createElement('ul');
            videoList.className = 'video-list direct-channel-videos';
            const directVideos = grupo.videos;

            directVideos.forEach((v, vIdx) => {
                const li = document.createElement('li');
                li.className = 'video-item';

                if (isReorderMode) {
                    const dragHandle = document.createElement('span');
                    dragHandle.className = 'subfolder-drag-handle video-drag-handle';
                    dragHandle.textContent = '⠿';
                    dragHandle.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.drag_handle_title', 'Arrastra para mover') : 'Arrastra para mover';
                    dragHandle.addEventListener('click', (e) => e.stopPropagation());
                    li.appendChild(dragHandle);
                }

                const vTitle = document.createElement('span');
                vTitle.className = 'video-item-title';
                vTitle.textContent = v;
                vTitle.title = v;
                markVideoIntegrity(vTitle, grupo, v);
                li.appendChild(vTitle);

                if (isReorderMode) {
                    const orderActions = document.createElement('div');
                    orderActions.className = 'subfolder-order-actions video-order-actions';

                    const btnUp = document.createElement('button');
                    btnUp.type = 'button';
                    btnUp.className = 'btn-move-arrow';
                    btnUp.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_up', 'Subir posición') : 'Subir posición';
                    btnUp.innerHTML = SVG.chevronUp;
                    btnUp.disabled = (vIdx === 0);
                    btnUp.addEventListener('click', (e) => {
                        e.stopPropagation();
                        moveDirectVideo(grupo.id, vIdx, -1);
                    });

                    const btnDown = document.createElement('button');
                    btnDown.type = 'button';
                    btnDown.className = 'btn-move-arrow';
                    btnDown.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.move_down', 'Bajar posición') : 'Bajar posición';
                    btnDown.innerHTML = SVG.chevronDown;
                    btnDown.disabled = (vIdx === directVideos.length - 1);
                    btnDown.addEventListener('click', (e) => {
                        e.stopPropagation();
                        moveDirectVideo(grupo.id, vIdx, 1);
                    });

                    orderActions.append(btnUp, btnDown);
                    li.appendChild(orderActions);

                    li.setAttribute('draggable', 'true');
                    li.addEventListener('dragstart', (e) => {
                        if (!isReorderMode) return;
                        e.stopPropagation();
                        draggedItem = { type: 'video', groupId: String(grupo.id), videoName: v, index: vIdx };
                        e.dataTransfer.setData('text/plain', JSON.stringify(draggedItem));
                        e.dataTransfer.effectAllowed = 'move';
                        li.classList.add('dragging');
                    });
                    li.addEventListener('dragend', (e) => {
                        e.stopPropagation();
                        li.classList.remove('dragging');
                        document.querySelectorAll('.drag-over-top, .drag-over-bottom').forEach(el => {
                            el.classList.remove('drag-over-top', 'drag-over-bottom');
                        });
                        draggedItem = null;
                    });
                    li.addEventListener('dragover', (e) => {
                        if (!isReorderMode || !draggedItem || draggedItem.type !== 'video') return;
                        if (draggedItem.groupId !== String(grupo.id)) return;
                        e.preventDefault();
                        e.stopPropagation();
                        e.dataTransfer.dropEffect = 'move';
                        const rect = li.getBoundingClientRect();
                        const midY = rect.top + rect.height / 2;
                        if (e.clientY < midY) {
                            li.classList.add('drag-over-top');
                            li.classList.remove('drag-over-bottom');
                        } else {
                            li.classList.add('drag-over-bottom');
                            li.classList.remove('drag-over-top');
                        }
                    });
                    li.addEventListener('dragleave', (e) => {
                        e.stopPropagation();
                        li.classList.remove('drag-over-top', 'drag-over-bottom');
                    });
                    li.addEventListener('drop', (e) => {
                        if (!isReorderMode || !draggedItem || draggedItem.type !== 'video') return;
                        if (draggedItem.groupId !== String(grupo.id)) return;
                        e.preventDefault();
                        e.stopPropagation();
                        li.classList.remove('drag-over-top', 'drag-over-bottom');
                        const fromIdx = draggedItem.index;
                        const rect = li.getBoundingClientRect();
                        const isTop = e.clientY < (rect.top + rect.height / 2);
                        let toIdx = isTop ? vIdx : vIdx + 1;
                        if (fromIdx < toIdx) toIdx--;
                        if (fromIdx !== toIdx) {
                            const item = grupo.videos.splice(fromIdx, 1)[0];
                            grupo.videos.splice(toIdx, 0, item);
                            renderSidebar();
                        }
                    });
                } else {
                    const btnDlVideo = document.createElement('button');
                    btnDlVideo.type = 'button';
                    btnDlVideo.className = 'btn-download-video';
                    const dlVideoTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.download_video', 'Descargar video') : 'Descargar video';
                    btnDlVideo.title = isDownloading ? getDownloadLockedMsg() : dlVideoTitle;
                    btnDlVideo.disabled = isDownloading;
                    btnDlVideo.innerHTML = SVG.download;
                    btnDlVideo.addEventListener('click', async (e) => {
                        e.stopPropagation();
                        if (isDownloading) return;
                        await promptAndAddVideoToDownloadList(grupo.id, null, v);
                    });
                    li.appendChild(btnDlVideo);
                }

                videoList.appendChild(li);
            });
            folderDiv.appendChild(videoList);
        }
        sidebarGroups.appendChild(folderDiv);
    });
}

