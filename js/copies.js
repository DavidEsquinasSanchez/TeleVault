// js/copies.js — pestaña de copias entre canales/temas
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

// ------------------------------------------------- Pestaña Copias entre Canales / Temas
function getCopySourceKey(v) {
    return `${copySourceChannel ? copySourceChannel.value : ''}:${(v.msgIds || []).join(',') || v.name}`;
}

function extractSeasonToken(name) {
    if (!name) return null;
    const mX = name.match(/(?:^|[^0-9a-z])(\d{1,2})x\d{1,4}(?:[^0-9a-z]|$)/i);
    if (mX) return `${parseInt(mX[1], 10)}x`;
    const mSE = name.match(/(?:^|[^0-9a-z])s(\d{1,2})e\d{1,4}(?:[^0-9a-z]|$)/i);
    if (mSE) return `${parseInt(mSE[1], 10)}x`;
    return null;
}

function getDestinationExistingVideosSet(destChatId, destTopicId) {
    const set = new Set();
    const grupo = telegramData.find(g => String(g.id) === String(destChatId));
    if (!grupo) return set;
    if (grupo.tieneTemas && destTopicId) {
        const tema = (grupo.temas || []).find(t => String(t.id) === String(destTopicId));
        if (tema && Array.isArray(tema.videos)) {
            tema.videos.forEach(v => set.add(getCleanVideoBaseName(v).toLowerCase()));
        }
    } else if (!grupo.tieneTemas && Array.isArray(grupo.videos)) {
        grupo.videos.forEach(v => set.add(getCleanVideoBaseName(v).toLowerCase()));
    }
    return set;
}

function suggestCopyTargetName(sourceName, destChatId, destTopicId) {
    const cleanSource = (sourceName || '').trim();
    const extMatch = cleanSource.match(/(\.(?:mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|mpg|mpeg))(?:\.7z)?(?:\.\d{3,4})?$/i);
    const ext = extMatch ? extMatch[1].toLowerCase() : '.mkv';

    const grupo = telegramData.find(g => String(g.id) === String(destChatId));
    if (grupo && grupo.tieneTemas && destTopicId) {
        const { seriesName, season } = extractSeriesInfoFromTopic(destChatId, destTopicId);
        // Detectar si el origen representa un episodio doble en esa temporada (ej: "4x01 y 4x02", "5x01 5x02")
        const doubleRe = new RegExp(`(?:^|[^0-9a-z])${season}x(\\d{1,3})\\s*(?:y|&|-|\\s)\\s*${season}x(\\d{1,3})(?:[^0-9a-z]|$)`, 'i');
        const mDouble = cleanSource.match(doubleRe);
        if (mDouble) {
            const e1 = String(parseInt(mDouble[1], 10)).padStart(2, '0');
            const e2 = String(parseInt(mDouble[2], 10)).padStart(2, '0');
            const code = `${season}x${e1}-${season}x${e2}`;
            return `${seriesName ? `${seriesName} ` : ''}${code}${ext}`;
        }
        const ep = parseEpisodeNumber(cleanSource, season);
        const epStr = String(ep).padStart(2, '0');
        const base = seriesName ? `${seriesName} ${season}x${epStr}` : `${season}x${epStr}`;
        return `${base}${ext}`;
    }

    // Canal sin temas: conservar nombre base con extensión válida (.mkv por defecto si no tenía)
    if (extMatch) return cleanSource;
    const dotIdx = cleanSource.lastIndexOf('.');
    if (dotIdx > 0 && cleanSource.length - dotIdx <= 5) return cleanSource;
    return `${cleanSource}${ext}`;
}

function refreshCopySelectors() {
    if (!copySourceChannel || !copyDestChannel) return;

    const prevSrc = copySourceChannel.value;
    const prevDst = copyDestChannel.value;

    setSelectPlaceholder(copySourceChannel, window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.select_source_channel', 'Selecciona canal origen...') : 'Selecciona canal origen...');
    setSelectPlaceholder(copyDestChannel, window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.select_dest_channel', 'Selecciona canal destino...') : 'Selecciona canal destino...');

    (telegramData || []).forEach(g => {
        const optS = document.createElement('option');
        optS.value = g.id;
        optS.textContent = g.nombre;
        copySourceChannel.appendChild(optS);

        const optD = document.createElement('option');
        optD.value = g.id;
        optD.textContent = g.nombre;
        copyDestChannel.appendChild(optD);
    });

    if (prevSrc && telegramData.some(g => String(g.id) === String(prevSrc))) {
        copySourceChannel.value = prevSrc;
    }
    if (prevDst && telegramData.some(g => String(g.id) === String(prevDst))) {
        copyDestChannel.value = prevDst;
        populateCopyDestTopics(telegramData.find(g => String(g.id) === String(prevDst)), true);
    } else {
        populateCopyDestTopics(null, false);
    }
    updateAddCopiesButtonState();
}

function getFilteredCopySourceVideos() {
    const q = normalizeSearchText(copySourceSearch ? copySourceSearch.value : '');
    return copySourceVideos.filter(v => {
        if (copyActiveSeasonFilter !== 'all') {
            const tok = extractSeasonToken(v.name) || 'other';
            if (tok !== copyActiveSeasonFilter) return false;
        }
        if (q && !normalizeSearchText(v.name).includes(q)) return false;
        return true;
    });
}

function renderCopySeasonPills() {
    if (!copySeasonPills) return;
    const tokens = new Set();
    let hasOther = false;
    copySourceVideos.forEach(v => {
        const tok = extractSeasonToken(v.name);
        if (tok) tokens.add(tok);
        else hasOther = true;
    });

    if (tokens.size <= 1) {
        copySeasonPills.innerHTML = '';
        copySeasonPills.classList.add('hidden');
        copyActiveSeasonFilter = 'all';
        return;
    }

    const sortedTokens = Array.from(tokens).sort((a, b) => parseInt(a, 10) - parseInt(b, 10));
    copySeasonPills.innerHTML = '';
    copySeasonPills.classList.remove('hidden');

    const makePill = (val, label) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `copy-season-pill${copyActiveSeasonFilter === val ? ' active' : ''}`;
        btn.textContent = label;
        btn.addEventListener('click', () => {
            copyActiveSeasonFilter = val;
            renderCopySeasonPills();
            renderCopySourceVideosBox();
        });
        return btn;
    };

    copySeasonPills.appendChild(makePill('all', `Todas (${copySourceVideos.length})`));
    sortedTokens.forEach(tok => {
        const cnt = copySourceVideos.filter(v => extractSeasonToken(v.name) === tok).length;
        copySeasonPills.appendChild(makePill(tok, `${tok} (${cnt})`));
    });
    if (hasOther) {
        const cnt = copySourceVideos.filter(v => !extractSeasonToken(v.name)).length;
        copySeasonPills.appendChild(makePill('other', `Otros (${cnt})`));
    }
}

function renderCopySourceVideosBox() {
    if (!copySourceVideosBox) return;
    const srcChatId = copySourceChannel ? copySourceChannel.value : '';
    if (!srcChatId) {
        const emptyHint = window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.empty_source_hint', 'Elige un canal origen para ver sus vídeos disponibles.') : 'Elige un canal origen para ver sus vídeos disponibles.';
        setEmptyMessage(copySourceVideosBox, emptyHint, 'copy-source-empty');
        if (copyPickerSummary) copyPickerSummary.textContent = '';
        updateAddCopiesButtonState();
        return;
    }

    const filtered = getFilteredCopySourceVideos();
    if (copyPickerSummary) {
        copyPickerSummary.textContent = tvT('dyn.copy_summary','',{selected: copySelectedSourceKeys.size, shown: filtered.length, total: copySourceVideos.length});
    }

    if (filtered.length === 0) {
        setEmptyMessage(copySourceVideosBox, tvT('dyn.copy_no_match','No hay vídeos que coincidan con el filtro actual.'), 'copy-source-empty');
        updateAddCopiesButtonState();
        return;
    }

    const queuedKeys = new Set(copiesList.map(it => `${it.sourceChatId}:${(it.msgIds || []).join(',') || it.sourceName}`));
    copySourceVideosBox.innerHTML = '';

    filtered.forEach(v => {
        const key = getCopySourceKey(v);
        const row = document.createElement('label');
        row.className = 'copy-source-item';

        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.checked = copySelectedSourceKeys.has(key);
        cb.addEventListener('change', () => {
            if (cb.checked) copySelectedSourceKeys.add(key);
            else copySelectedSourceKeys.delete(key);
            if (copyPickerSummary) {
                copyPickerSummary.textContent = tvT('dyn.copy_summary','',{selected: copySelectedSourceKeys.size, shown: filtered.length, total: copySourceVideos.length});
            }
            updateAddCopiesButtonState();
        });

        const nameSpan = document.createElement('span');
        nameSpan.className = 'copy-source-item-name';
        nameSpan.textContent = v.name;
        nameSpan.title = v.name;

        row.append(cb, nameSpan);

        if (queuedKeys.has(key)) {
            const qTag = document.createElement('span');
            qTag.className = 'copy-source-queued-tag';
            qTag.textContent = 'En cola';
            row.appendChild(qTag);
        }

        const szSpan = document.createElement('span');
        szSpan.className = 'copy-source-item-size';
        szSpan.textContent = v.size ? window.TelegramAPI.formatBytes(v.size) : '';
        row.appendChild(szSpan);

        copySourceVideosBox.appendChild(row);
    });

    updateAddCopiesButtonState();
}

async function loadCopySourceVideos() {
    const srcChatId = copySourceChannel ? copySourceChannel.value : '';
    copySourceVideos = [];
    copySelectedSourceKeys.clear();
    copyActiveSeasonFilter = 'all';

    if (!srcChatId) {
        renderCopySeasonPills();
        renderCopySourceVideosBox();
        return;
    }

    const srcTopicId = (copySourceTopic && !copySourceTopicContainer.classList.contains('hidden') && copySourceTopic.value)
        ? copySourceTopic.value
        : null;

    if (copySourceVideosBox) {
        setEmptyMessage(copySourceVideosBox, tvT('dyn.loading_videos','Cargando vídeos...'), 'copy-source-empty');
    }

    try {
        const res = await window.TelegramAPI.getCopySourceVideos(srcChatId, srcTopicId);
        copySourceVideos = (res && Array.isArray(res.videos)) ? res.videos.slice().sort((a, b) => compareTransformedTitles(a.name || '', b.name || '')) : [];
    } catch (err) {
        copySourceVideos = [];
        addLog(tvT('dyn.copy_source_error','',{error: err.message}), 'error');
    }
    renderCopySeasonPills();
    renderCopySourceVideosBox();
}

function syncCopyDestTopicCombobox() {
    if (!copyDestTopicSearch || !copyDestTopic) return;
    const val = copyDestTopic.value;
    if (!val) {
        copyDestTopicSearch.value = '';
        if (btnClearCopyDestTopicSearch) btnClearCopyDestTopicSearch.classList.add('hidden');
        return;
    }
    const opt = copyDestTopic.options[copyDestTopic.selectedIndex];
    copyDestTopicSearch.value = opt ? opt.textContent : '';
    if (btnClearCopyDestTopicSearch) btnClearCopyDestTopicSearch.classList.remove('hidden');
}

function closeCopyDestTopicDropdown() {
    if (!copyDestTopicDropdown) return;
    copyDestTopicDropdown.classList.add('hidden');
    if (copyDestTopicCombobox) copyDestTopicCombobox.classList.remove('open');
    copyDestComboboxActiveIdx = -1;
}

function selectCopyDestTopicOption(topic) {
    if (!copyDestTopic) return;
    copyDestTopic.value = topic.id;
    syncCopyDestTopicCombobox();
    closeCopyDestTopicDropdown();
    updateAddCopiesButtonState();
}

function openCopyDestTopicDropdown() {
    if (!copyDestTopicDropdown || !copyDestTopicSearch || copyDestTopicSearch.disabled) return;
    const query = normalizeSearchText(copyDestTopicSearch.value);
    const filtered = query
        ? copyDestComboboxTopics.filter(t => normalizeSearchText(t.nombre).includes(query))
        : copyDestComboboxTopics;

    copyDestTopicDropdown.innerHTML = '';
    copyDestComboboxActiveIdx = -1;

    if (filtered.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'combobox-empty';
        empty.textContent = 'No se encontraron temas coincidentes';
        copyDestTopicDropdown.appendChild(empty);
    } else {
        filtered.forEach((topic) => {
            const item = document.createElement('div');
            item.className = 'combobox-item';
            if (String(copyDestTopic.value) === String(topic.id)) item.classList.add('selected');
            item.textContent = topic.nombre;
            item.dataset.id = topic.id;
            item.addEventListener('mousedown', (e) => {
                e.preventDefault();
                selectCopyDestTopicOption(topic);
            });
            copyDestTopicDropdown.appendChild(item);
        });
    }
    copyDestTopicDropdown.classList.remove('hidden');
    if (copyDestTopicCombobox) copyDestTopicCombobox.classList.add('open');
}

function populateCopyDestTopics(grupo, preservePrev = false) {
    if (!copyDestTopicContainer || !copyDestTopic) return;
    const prevVal = preservePrev ? copyDestTopic.value : '';
    setSelectPlaceholder(copyDestTopic, 'Selecciona tema...');
    copyDestComboboxTopics = [];

    if (!grupo || !grupo.tieneTemas) {
        copyDestTopicContainer.classList.add('hidden');
        closeCopyDestTopicDropdown();
        return;
    }

    copyDestTopicContainer.classList.remove('hidden');
    const temasFiltrados = (grupo.temas || []).filter(
        t => String(t.id) !== '1' && (t.nombre || '').trim().toLowerCase() !== 'general'
    );
    copyDestComboboxTopics = temasFiltrados.map(t => ({ id: String(t.id), nombre: t.nombre }));
    temasFiltrados.forEach(t => {
        const opt = document.createElement('option');
        opt.value = t.id;
        opt.textContent = t.nombre;
        copyDestTopic.appendChild(opt);
    });

    if (prevVal && temasFiltrados.some(t => String(t.id) === String(prevVal))) {
        copyDestTopic.value = prevVal;
    }
    syncCopyDestTopicCombobox();
    closeCopyDestTopicDropdown();
}

function updateAddCopiesButtonState() {
    if (!btnAddCopiesToQueue) return;
    const dstChatId = copyDestChannel ? copyDestChannel.value : '';
    const dstGrupo = telegramData.find(g => String(g.id) === String(dstChatId));
    const needsTopic = Boolean(dstGrupo && dstGrupo.tieneTemas);
    const dstTopicId = (needsTopic && copyDestTopic) ? copyDestTopic.value : null;
    const count = copySelectedSourceKeys.size;
    const valid = Boolean(dstChatId && (!needsTopic || dstTopicId) && count > 0);
    btnAddCopiesToQueue.disabled = !valid || isCopying;
    if (btnAddCopiesToQueueText) {
        btnAddCopiesToQueueText.textContent = count > 0
            ? tvT('dyn.add_marked_copies','',{count})
            : (window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.add_to_queue', 'Añadir marcados a Copias') : 'Añadir marcados a Copias');
    }
}

if (btnToggleCopyPicker && copyPickerBody) {
    btnToggleCopyPicker.addEventListener('click', () => {
        const hidden = copyPickerBody.classList.toggle('hidden');
        const span = btnToggleCopyPicker.querySelector('.btn-text');
        if (span) {
            span.textContent = hidden
                ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.toggle_picker_show', 'Mostrar selector') : 'Mostrar selector')
                : (window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.toggle_picker_hide', 'Ocultar selector') : 'Ocultar selector');
        }
    });
}

if (copySourceChannel) {
    copySourceChannel.addEventListener('change', () => {
        const srcGrupo = telegramData.find(g => String(g.id) === String(copySourceChannel.value));
        if (copySourceTopicContainer && copySourceTopic) {
            setSelectPlaceholder(copySourceTopic, window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.all_topics', 'Todos los temas') : 'Todos los temas');
            if (srcGrupo && srcGrupo.tieneTemas) {
                copySourceTopicContainer.classList.remove('hidden');
                visibleSidebarTopics(srcGrupo)
                    .forEach(t => {
                        const opt = document.createElement('option');
                        opt.value = t.id;
                        opt.textContent = t.nombre;
                        copySourceTopic.appendChild(opt);
                    });
            } else {
                copySourceTopicContainer.classList.add('hidden');
            }
        }
        loadCopySourceVideos();
    });
}

if (copySourceTopic) {
    copySourceTopic.addEventListener('change', loadCopySourceVideos);
}

if (copySourceSearch) {
    copySourceSearch.addEventListener('input', window.TeleVaultPerf.debounce(renderCopySourceVideosBox, 150));
}

if (btnCopySelectVisible) {
    btnCopySelectVisible.addEventListener('click', () => {
        getFilteredCopySourceVideos().forEach(v => copySelectedSourceKeys.add(getCopySourceKey(v)));
        renderCopySourceVideosBox();
    });
}

if (btnCopyUnselectAll) {
    btnCopyUnselectAll.addEventListener('click', () => {
        copySelectedSourceKeys.clear();
        renderCopySourceVideosBox();
    });
}

if (copyDestChannel) {
    copyDestChannel.addEventListener('change', () => {
        const dstGrupo = telegramData.find(g => String(g.id) === String(copyDestChannel.value));
        populateCopyDestTopics(dstGrupo, false);
        updateAddCopiesButtonState();
    });
}

if (copyDestTopic) {
    copyDestTopic.addEventListener('change', () => {
        syncCopyDestTopicCombobox();
        updateAddCopiesButtonState();
    });
}

if (copyDestTopicSearch) {
    copyDestTopicSearch.addEventListener('input', () => {
        if (btnClearCopyDestTopicSearch) {
            btnClearCopyDestTopicSearch.classList.toggle('hidden', !copyDestTopicSearch.value.trim());
        }
        openCopyDestTopicDropdown();
    });
    copyDestTopicSearch.addEventListener('focus', openCopyDestTopicDropdown);
    copyDestTopicSearch.addEventListener('keydown', (e) => {
        if (!copyDestTopicDropdown || copyDestTopicDropdown.classList.contains('hidden')) {
            if (e.key === 'ArrowDown' || e.key === 'Enter') {
                openCopyDestTopicDropdown();
                e.preventDefault();
            }
            return;
        }
        const items = Array.from(copyDestTopicDropdown.querySelectorAll('.combobox-item'));
        if (items.length === 0) return;
        if (e.key === 'ArrowDown') {
            e.preventDefault();
            copyDestComboboxActiveIdx = (copyDestComboboxActiveIdx + 1) % items.length;
            items.forEach((it, i) => it.classList.toggle('active', i === copyDestComboboxActiveIdx));
            items[copyDestComboboxActiveIdx].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            copyDestComboboxActiveIdx = (copyDestComboboxActiveIdx - 1 + items.length) % items.length;
            items.forEach((it, i) => it.classList.toggle('active', i === copyDestComboboxActiveIdx));
            items[copyDestComboboxActiveIdx].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'Enter') {
            e.preventDefault();
            const idx = copyDestComboboxActiveIdx >= 0 ? copyDestComboboxActiveIdx : (items.length === 1 ? 0 : -1);
            if (idx >= 0) {
                const topic = copyDestComboboxTopics.find(t => String(t.id) === String(items[idx].dataset.id));
                if (topic) selectCopyDestTopicOption(topic);
            }
        } else if (e.key === 'Escape') {
            closeCopyDestTopicDropdown();
            syncCopyDestTopicCombobox();
        }
    });
    copyDestTopicSearch.addEventListener('blur', () => {
        setTimeout(() => {
            closeCopyDestTopicDropdown();
            syncCopyDestTopicCombobox();
        }, 200);
    });
}

if (btnToggleCopyDestTopicDropdown) {
    btnToggleCopyDestTopicDropdown.addEventListener('click', (e) => {
        e.stopPropagation();
        if (copyDestTopicDropdown && !copyDestTopicDropdown.classList.contains('hidden')) {
            closeCopyDestTopicDropdown();
        } else {
            if (copyDestTopicSearch) copyDestTopicSearch.focus();
            openCopyDestTopicDropdown();
        }
    });
}

if (btnClearCopyDestTopicSearch) {
    btnClearCopyDestTopicSearch.addEventListener('click', (e) => {
        e.stopPropagation();
        if (copyDestTopic) copyDestTopic.value = '';
        if (copyDestTopicSearch) {
            copyDestTopicSearch.value = '';
            copyDestTopicSearch.focus();
        }
        btnClearCopyDestTopicSearch.classList.add('hidden');
        updateAddCopiesButtonState();
        openCopyDestTopicDropdown();
    });
}

document.addEventListener('click', (e) => {
    if (copyDestTopicCombobox && !copyDestTopicCombobox.contains(e.target)) {
        closeCopyDestTopicDropdown();
    }
});

if (btnAddCopiesToQueue) {
    btnAddCopiesToQueue.addEventListener('click', () => {
        const srcChatId = copySourceChannel ? copySourceChannel.value : '';
        const dstChatId = copyDestChannel ? copyDestChannel.value : '';
        const dstGrupo = telegramData.find(g => String(g.id) === String(dstChatId));
        if (!srcChatId || !dstChatId || !dstGrupo) return;

        const dstTopicId = (dstGrupo.tieneTemas && copyDestTopic) ? (copyDestTopic.value || null) : null;
        if (dstGrupo.tieneTemas && !dstTopicId) return;

        const dstTopicObj = dstTopicId ? (dstGrupo.temas || []).find(t => String(t.id) === String(dstTopicId)) : null;
        const destLabel = dstTopicObj ? `${dstGrupo.nombre} › ${dstTopicObj.nombre}` : dstGrupo.nombre;

        const selectedVideos = copySourceVideos.filter(v => copySelectedSourceKeys.has(getCopySourceKey(v)));
        if (selectedVideos.length === 0) return;

        let added = 0;
        selectedVideos.forEach(v => {
            const msgIdsKey = (v.msgIds || []).join(',');
            const existing = copiesList.find(it =>
                String(it.sourceChatId) === String(srcChatId) &&
                (it.msgIds || []).join(',') === msgIdsKey &&
                String(it.destChatId) === String(dstChatId) &&
                String(it.destTopicId || '') === String(dstTopicId || '')
            );
            if (existing) return;

            const proposed = suggestCopyTargetName(v.name, dstChatId, dstTopicId);
            copiesList.push({
                id: 'cp_' + Date.now() + '_' + Math.random().toString(36).slice(2, 8),
                sourceChatId: String(srcChatId),
                sourceTopicId: v.topicId ? String(v.topicId) : null,
                msgIds: Array.isArray(v.msgIds) ? v.msgIds.slice() : [],
                sourceName: v.name,
                targetName: proposed,
                destChatId: String(dstChatId),
                destTopicId: dstTopicId ? String(dstTopicId) : null,
                destLabel: destLabel,
                parts: v.parts || 1,
                size: v.size || 0,
                checked: true,
                status: 'Pendiente',
                percent: 0,
                error: null
            });
            added++;
        });

        if (added > 0) {
            addLog(tvT('dyn.added_copies','',{count: added, dest: destLabel}), 'success');
        } else {
            addLog(tvT('dyn.already_copies','Los vídeos marcados ya estaban en la cola de Copias para ese destino.'), 'warning');
        }

        copySelectedSourceKeys.clear();
        renderCopySourceVideosBox();
        renderCopiesTable();
        updateBadges();
        syncCopyHeaderCheckbox();
        checkCopyButtonState();
    });
}

function syncCopyHeaderCheckbox() {
    if (!checkAllCopies) return;
    if (copiesList.length === 0) {
        checkAllCopies.checked = false;
        checkAllCopies.indeterminate = false;
        return;
    }
    const allChecked = copiesList.every(i => i.checked);
    const noneChecked = copiesList.every(i => !i.checked);
    checkAllCopies.checked = allChecked;
    checkAllCopies.indeterminate = !allChecked && !noneChecked;
}

if (checkAllCopies) {
    checkAllCopies.addEventListener('change', () => {
        if (isCopying) return;
        const checked = checkAllCopies.checked;
        copiesList.forEach(i => { i.checked = checked; });
        renderCopiesTable();
        checkCopyButtonState();
    });
}

function setCopyLock(locked) {
    isCopying = locked;
    if (checkAllCopies) checkAllCopies.disabled = locked;
    if (btnCancelCopy) {
        btnCancelCopy.disabled = !locked;
        if (!locked) {
            const cancelText = window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.cancel_copy', 'Cancelar copia') : 'Cancelar copia';
            btnCancelCopy.innerHTML = `<span class="btn-icon"><svg class="icon-svg" viewBox="0 0 24 24"><rect width="14" height="14" x="5" y="5" rx="2"/></svg></span><span class="btn-text">${escapeHtml(cancelText)}</span>`;
        }
    }
    updateAddCopiesButtonState();
    updateBadges();
    checkCopyButtonState();
}

function checkCopyButtonState() {
    if (!btnStartCopy || !btnRetryCopy || !btnCancelCopy) return;
    if (isCopying) {
        btnStartCopy.disabled = true;
        btnRetryCopy.disabled = true;
        btnCancelCopy.disabled = false;
    } else {
        btnCancelCopy.disabled = true;
        const hasChecked = copiesList.some(it => it.checked && (it.targetName || '').trim() !== '');
        btnStartCopy.disabled = !hasChecked;
        const hasError = copiesList.some(it => it.status === 'Error');
        btnRetryCopy.disabled = !hasError;
    }
    const hasCompleted = copiesList.some(it => it.status === 'Completado');
    const hasAny = copiesList.length > 0;
    if (btnClearCompletedCopies) btnClearCompletedCopies.disabled = isCopying || !hasCompleted;
    if (btnClearAllCopies) btnClearAllCopies.disabled = isCopying || !hasAny;
}

function renderCopiesTable() {
    if (!copiesTableBody) return;
    if (!copiesList || copiesList.length === 0) {
        const emptyTitle = (window.TeleVaultI18n && window.TeleVaultI18n.t('copies.empty_title')) || 'No hay copias en la cola';
        const emptyDesc = (window.TeleVaultI18n && window.TeleVaultI18n.t('copies.empty_desc')) || "Selecciona un canal origen y un destino arriba, marca los capítulos que quieras y pulsa 'Añadir marcados a Copias'.";
        copiesTableBody.innerHTML = `
            <tr class="empty-downloads-row">
                <td colspan="7" class="empty-table-cell">
                    <div class="empty-state-box">
                        <svg class="icon-svg empty-state-icon" viewBox="0 0 24 24"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
                        <div class="empty-state-text">${escapeHtml(emptyTitle)}</div>
                        <div class="empty-state-subtext">${escapeHtml(emptyDesc)}</div>
                    </div>
                </td>
            </tr>
        `;
        return;
    }

    copiesTableBody.innerHTML = '';
    const destSetsCache = new Map();

    copiesList.forEach((item, idx) => {
        const tr = document.createElement('tr');
        const status = item.status || 'Pendiente';
        if (status === 'Completado') tr.className = 'status-done';
        else if (status === 'Error') tr.className = 'status-error';
        else if (status === 'Cancelado') tr.className = 'status-cancelled';

        // 1. Checkbox
        const tdCheck = document.createElement('td');
        tdCheck.style.textAlign = 'center';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.checked = !!item.checked;
        cb.disabled = isCopying;
        cb.addEventListener('change', () => {
            item.checked = cb.checked;
            syncCopyHeaderCheckbox();
            checkCopyButtonState();
        });
        tdCheck.appendChild(cb);

        // 2. Origen
        const tdSource = document.createElement('td');
        tdSource.className = 'col-original';
        const srcLabel = item.parts > 1 ? `${item.sourceName} (${item.parts} partes)` : item.sourceName;
        tdSource.textContent = srcLabel;
        tdSource.title = item.sourceName;

        // 3. Nombre Destino (Editable) + aviso de duplicado
        const tdTarget = document.createElement('td');
        const wrap = document.createElement('div');
        wrap.className = 'copy-target-cell-wrap';

        const input = document.createElement('input');
        input.type = 'text';
        input.className = 'copy-target-input';
        input.value = item.targetName || '';
        input.disabled = isCopying || status === 'Completado';

        const destKey = `${item.destChatId}:${item.destTopicId || ''}`;
        if (!destSetsCache.has(destKey)) {
            destSetsCache.set(destKey, getDestinationExistingVideosSet(item.destChatId, item.destTopicId));
        }
        const destSet = destSetsCache.get(destKey);

        const dupBadge = document.createElement('span');
        dupBadge.className = 'copy-dup-badge';
        dupBadge.textContent = '⚠️ Ya existe';
        dupBadge.title = tvT('dyn.dup_exists_title','Ya existe un vídeo con este nombre en el destino');
        const refreshDup = () => {
            const cleanVal = getCleanVideoBaseName((input.value || '').trim()).toLowerCase();
            const isDup = status !== 'Completado' && cleanVal && destSet.has(cleanVal);
            dupBadge.classList.toggle('hidden', !isDup);
        };
        refreshDup();

        input.addEventListener('input', () => {
            item.targetName = input.value;
            refreshDup();
            checkCopyButtonState();
        });

        wrap.append(input, dupBadge);
        tdTarget.appendChild(wrap);

        // 4. Destino
        const tdDest = document.createElement('td');
        tdDest.className = 'col-destino';
        tdDest.textContent = item.destLabel || '';
        tdDest.title = item.destLabel || '';

        // 5. Tamaño
        const tdSize = document.createElement('td');
        tdSize.className = 'col-size';
        tdSize.textContent = item.size > 0 ? window.TelegramAPI.formatBytes(item.size) : '—';

        // 6. Estado
        const tdStatus = document.createElement('td');
        tdStatus.className = 'col-status';
        if (status === 'Completado') {
            tdStatus.textContent = 'Completado';
        } else if (status === 'Error') {
            tdStatus.textContent = item.error ? `Error: ${item.error}` : 'Error';
            tdStatus.title = item.error || '';
        } else {
            tdStatus.textContent = status;
        }

        // 7. Eliminar
        const tdAction = document.createElement('td');
        tdAction.className = 'td-delete';
        if (!status.startsWith('Copiando') && !status.startsWith('Esperando')) {
            const btnDel = document.createElement('button');
            btnDel.type = 'button';
            btnDel.className = 'btn-delete-row-icon';
            btnDel.innerHTML = SVG.trash;
            btnDel.disabled = isCopying;
            btnDel.title = 'Quitar de la cola de copias';
            btnDel.addEventListener('click', () => {
                if (isCopying) return;
                copiesList.splice(idx, 1);
                renderCopiesTable();
                renderCopySourceVideosBox();
                updateBadges();
                syncCopyHeaderCheckbox();
                checkCopyButtonState();
            });
            tdAction.appendChild(btnDel);
        }

        tr.append(tdCheck, tdSource, tdTarget, tdDest, tdSize, tdStatus, tdAction);
        copiesTableBody.appendChild(tr);
    });
}

function stopCopyTracking() {
    if (copyEventSource) {
        try { copyEventSource.close(); } catch (e) {}
        copyEventSource = null;
    }
    if (copyPollInterval) {
        clearInterval(copyPollInterval);
        copyPollInterval = null;
    }
}

function applyCopyProgressData(prog) {
    if (!prog) return;
    if (Array.isArray(prog.queue)) {
        prog.queue.forEach(qItem => {
            const local = copiesList.find(it => it.id === qItem.id);
            if (local) {
                local.status = qItem.status;
                local.percent = qItem.percent;
                local.error = qItem.error;
                if (qItem.status === 'Completado') {
                    local.checked = false;
                }
            }
        });
        renderCopiesTable();
        updateBadges();
        syncCopyHeaderCheckbox();
        checkCopyButtonState();
    }

    if (Array.isArray(prog.logs)) {
        prog.logs.forEach(l => {
            const k = `${l.ts}_${l.msg}`;
            if (!seenCopyLogs.has(k)) {
                seenCopyLogs.add(k);
                addLog(l.msg, l.type || 'info');
            }
        });
    }

    if (!prog.active && isCopying) {
        stopCopyTracking();
        setCopyLock(false);
        renderCopiesTable();
        updateBadges();
        syncCopyHeaderCheckbox();
        checkCopyButtonState();
        refreshSidebar();
    }
}

function startCopyPolling() {
    stopCopyTracking();
    seenCopyLogs.clear();

    const startFallback = () => {
        if (copyPollInterval) return;
        copyPollInterval = setInterval(async () => {
            try {
                const prog = await window.TelegramAPI.getCopyProgress();
                applyCopyProgressData(prog);
            } catch (e) {}
        }, 600);
    };

    if (window.TelegramAPI && typeof window.TelegramAPI.createCopyProgressSource === 'function') {
        copyEventSource = window.TelegramAPI.createCopyProgressSource(
            (data) => applyCopyProgressData(data),
            () => {
                if (copyEventSource) {
                    try { copyEventSource.close(); } catch (e) {}
                    copyEventSource = null;
                }
                startFallback();
            }
        );
        if (!copyEventSource) startFallback();
    } else {
        startFallback();
    }
}

async function executeCopyProcess() {
    const checkedItems = copiesList.filter(it => it.checked && (it.targetName || '').trim() !== '');
    if (checkedItems.length === 0) return;

    checkedItems.forEach(it => {
        it.status = 'En cola ⏳';
        it.percent = 0;
        it.error = null;
    });

    setCopyLock(true);
    renderCopiesTable();

    const payload = checkedItems.map(it => ({
        id: it.id,
        sourceChatId: it.sourceChatId,
        sourceTopicId: it.sourceTopicId,
        msgIds: it.msgIds,
        sourceName: it.sourceName,
        targetName: it.targetName.trim(),
        destChatId: it.destChatId,
        destTopicId: it.destTopicId,
        destLabel: it.destLabel,
        size: it.size || 0
    }));

    try {
        await window.TelegramAPI.startCopy(payload);
        startCopyPolling();
    } catch (err) {
        setCopyLock(false);
        checkedItems.forEach(it => {
            it.status = 'Error';
            it.error = err.message;
        });
        renderCopiesTable();
        checkCopyButtonState();
        addLog(`Error al iniciar copia: ${err.message}`, 'error');
    }
}

if (btnStartCopy) {
    btnStartCopy.addEventListener('click', () => {
        if (!isCopying) executeCopyProcess();
    });
}

if (btnRetryCopy) {
    btnRetryCopy.addEventListener('click', () => {
        if (isCopying) return;
        copiesList.forEach(it => {
            if (it.status === 'Error') {
                it.checked = true;
                it.status = 'Pendiente';
                it.error = null;
            } else {
                it.checked = false;
            }
        });
        syncCopyHeaderCheckbox();
        renderCopiesTable();
        checkCopyButtonState();
        executeCopyProcess();
    });
}

if (btnCancelCopy) {
    btnCancelCopy.addEventListener('click', async () => {
        if (!isCopying) return;
        btnCancelCopy.disabled = true;
        const cancellingText = window.TeleVaultI18n ? window.TeleVaultI18n.t('copies.cancelling_copy', 'Cancelando copia...') : 'Cancelando copia...';
        btnCancelCopy.innerHTML = `<span class="btn-icon">${SVG.spinner}</span><span class="btn-text">${escapeHtml(cancellingText)}</span>`;
        try {
            await window.TelegramAPI.cancelCopy();
        } catch (e) {
            addLog(`Error al cancelar copia: ${e.message}`, 'error');
        }
    });
}

if (btnClearCompletedCopies) {
    btnClearCompletedCopies.addEventListener('click', async () => {
        if (isCopying) return;
        const before = copiesList.length;
        copiesList = copiesList.filter(it => it.status !== 'Completado');
        await window.TelegramAPI.clearCopies('completed');
        renderCopiesTable();
        renderCopySourceVideosBox();
        updateBadges();
        syncCopyHeaderCheckbox();
        checkCopyButtonState();
        addLog(`Eliminadas ${before - copiesList.length} copia(s) completadas de la tabla.`, 'info');
    });
}

if (btnClearAllCopies) {
    btnClearAllCopies.addEventListener('click', async () => {
        if (isCopying) return;
        copiesList = [];
        await window.TelegramAPI.clearCopies('all');
        renderCopiesTable();
        renderCopySourceVideosBox();
        updateBadges();
        syncCopyHeaderCheckbox();
        checkCopyButtonState();
        addLog('Tabla de copias vaciada.', 'info');
    });
}

