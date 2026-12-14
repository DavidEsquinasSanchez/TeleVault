// js/form.js — formulario de subida y bloqueo de descargas
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

// --------------------------------------------------------------- Formulario
function renderCategoriaOptions() {
    const currentVal = categoriaSelect.value;
    const noChannelsText = window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.no_channels_option', '-- No hay canales configurados --') : '-- No hay canales configurados --';
    const selectCatText = window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.select_category', 'Selecciona Categoria...') : 'Selecciona Categoria...';
    if (!telegramData || telegramData.length === 0) {
        setSelectPlaceholder(categoriaSelect, noChannelsText);
        return;
    }
    setSelectPlaceholder(categoriaSelect, selectCatText);
    telegramData.forEach(grupo => {
        const option = document.createElement('option');
        option.value = grupo.id;
        option.textContent = grupo.nombre;
        categoriaSelect.appendChild(option);
    });
    if (currentVal) categoriaSelect.value = currentVal;
}

function normalizeSearchText(text) {
    if (!text) return '';
    return text
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLowerCase()
        .trim();
}

function syncSubcategoriaCombobox() {
    if (!subcategoriaSearch || !subcategoriaSelect) return;
    const selectedId = subcategoriaSelect.value;
    if (!selectedId) {
        subcategoriaSearch.value = '';
        if (btnClearSubcategoriaSearch) btnClearSubcategoriaSearch.classList.add('hidden');
        return;
    }
    const opt = subcategoriaSelect.options[subcategoriaSelect.selectedIndex];
    subcategoriaSearch.value = opt ? opt.textContent : '';
    if (btnClearSubcategoriaSearch) btnClearSubcategoriaSearch.classList.remove('hidden');
}

function closeSubcategoriaDropdown() {
    if (!subcategoriaDropdown) return;
    subcategoriaDropdown.classList.add('hidden');
    if (subcategoriaCombobox) subcategoriaCombobox.classList.remove('open');
    comboboxActiveIndex = -1;
}

function openSubcategoriaDropdown() {
    if (!subcategoriaDropdown || (subcategoriaSearch && subcategoriaSearch.disabled)) return;
    renderSubcategoriaDropdown(subcategoriaSearch ? subcategoriaSearch.value : '');
    subcategoriaDropdown.classList.remove('hidden');
    if (subcategoriaCombobox) subcategoriaCombobox.classList.add('open');
}

function renderSubcategoriaDropdown(query = '') {
    if (!subcategoriaDropdown) return;
    subcategoriaDropdown.innerHTML = '';
    comboboxActiveIndex = -1;

    const normQuery = normalizeSearchText(query);
    const queryTerms = normQuery.split(/\s+/).filter(Boolean);

    let filtered = currentComboboxTopics;
    if (queryTerms.length > 0) {
        filtered = currentComboboxTopics.filter(topic => {
            const normName = normalizeSearchText(topic.nombre);
            return queryTerms.every(term => normName.includes(term));
        });
    }

    if (filtered.length === 0) {
        const noMatchesText = window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.no_subcategories_found', 'Sin coincidencias') : 'Sin coincidencias';
        const emptyEl = document.createElement('div');
        emptyEl.className = 'combobox-empty';
        emptyEl.textContent = noMatchesText;
        subcategoriaDropdown.appendChild(emptyEl);
        return;
    }

    filtered.forEach((topic, idx) => {
        const itemEl = document.createElement('div');
        itemEl.className = 'combobox-item';
        itemEl.dataset.id = topic.id;
        itemEl.dataset.index = idx;
        if (String(subcategoriaSelect.value) === String(topic.id)) {
            itemEl.classList.add('selected');
        }

        if (queryTerms.length > 0) {
            const span = document.createElement('span');
            appendHighlightedText(span, topic.nombre, queryTerms);
            itemEl.appendChild(span);
        } else {
            itemEl.textContent = topic.nombre;
        }

        itemEl.addEventListener('mousedown', (e) => {
            e.preventDefault();
            selectSubcategoriaOption(topic);
        });

        subcategoriaDropdown.appendChild(itemEl);
    });

    const selectedEl = subcategoriaDropdown.querySelector('.combobox-item.selected');
    if (selectedEl) {
        selectedEl.scrollIntoView({ block: 'nearest' });
    }
}

function selectSubcategoriaOption(topic) {
    if (!topic) return;
    subcategoriaSelect.value = topic.id;
    if (subcategoriaSearch) subcategoriaSearch.value = topic.nombre;
    if (btnClearSubcategoriaSearch) btnClearSubcategoriaSearch.classList.remove('hidden');
    closeSubcategoriaDropdown();
    subcategoriaSelect.dispatchEvent(new Event('change'));
}

function clearSubcategoriaSelection() {
    subcategoriaSelect.value = '';
    if (subcategoriaSearch) subcategoriaSearch.value = '';
    if (btnClearSubcategoriaSearch) btnClearSubcategoriaSearch.classList.add('hidden');
    closeSubcategoriaDropdown();
    subcategoriaSelect.dispatchEvent(new Event('change'));
}

function populateSubcategorias(grupo) {
    const selectSubText = window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.select_subcategory', 'Selecciona subcategoria') : 'Selecciona subcategoria';
    setSelectPlaceholder(subcategoriaSelect, selectSubText);
    currentComboboxTopics = [];
    if (!grupo) {
        subcategoriaSelect.value = '';
        if (subcategoriaSearch) {
            subcategoriaSearch.value = '';
            subcategoriaSearch.disabled = true;
        }
        if (btnToggleSubcategoriaDropdown) btnToggleSubcategoriaDropdown.disabled = true;
        if (btnClearSubcategoriaSearch) btnClearSubcategoriaSearch.classList.add('hidden');
        closeSubcategoriaDropdown();
        return;
    }
    // Filtrar temas para no mostrar ni permitir elegir "General" respetando el orden del grupo
    const temasFiltrados = (grupo.temas || []).filter(
        t => String(t.id) !== '1' && t.nombre.trim().toLowerCase() !== 'general'
    );
    currentComboboxTopics = temasFiltrados.map(t => ({ id: String(t.id), nombre: t.nombre }));
    temasFiltrados.forEach(tema => {
        const opt = document.createElement('option');
        opt.value = tema.id;
        opt.textContent = tema.nombre;
        subcategoriaSelect.appendChild(opt);
    });

    if (subcategoriaSearch) {
        subcategoriaSearch.disabled = false;
        subcategoriaSearch.value = '';
    }
    if (btnToggleSubcategoriaDropdown) btnToggleSubcategoriaDropdown.disabled = false;
    if (btnClearSubcategoriaSearch) btnClearSubcategoriaSearch.classList.add('hidden');
    closeSubcategoriaDropdown();
}

if (subcategoriaSearch) {
    subcategoriaSearch.addEventListener('input', () => {
        if (btnClearSubcategoriaSearch) {
            if (subcategoriaSearch.value.trim()) {
                btnClearSubcategoriaSearch.classList.remove('hidden');
            } else {
                btnClearSubcategoriaSearch.classList.add('hidden');
            }
        }
        openSubcategoriaDropdown();
    });

    subcategoriaSearch.addEventListener('focus', () => {
        openSubcategoriaDropdown();
    });

    subcategoriaSearch.addEventListener('keydown', (e) => {
        if (!subcategoriaDropdown || subcategoriaDropdown.classList.contains('hidden')) {
            if (e.key === 'ArrowDown' || e.key === 'Enter') {
                openSubcategoriaDropdown();
                e.preventDefault();
            }
            return;
        }

        const items = Array.from(subcategoriaDropdown.querySelectorAll('.combobox-item'));
        if (items.length === 0) return;

        if (e.key === 'ArrowDown') {
            e.preventDefault();
            comboboxActiveIndex = (comboboxActiveIndex + 1) % items.length;
            items.forEach((it, i) => it.classList.toggle('active', i === comboboxActiveIndex));
            items[comboboxActiveIndex].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            comboboxActiveIndex = (comboboxActiveIndex - 1 + items.length) % items.length;
            items.forEach((it, i) => it.classList.toggle('active', i === comboboxActiveIndex));
            items[comboboxActiveIndex].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'Enter') {
            e.preventDefault();
            if (comboboxActiveIndex >= 0 && comboboxActiveIndex < items.length) {
                const chosenId = items[comboboxActiveIndex].dataset.id;
                const topic = currentComboboxTopics.find(t => String(t.id) === String(chosenId));
                if (topic) selectSubcategoriaOption(topic);
            } else if (items.length === 1) {
                const chosenId = items[0].dataset.id;
                const topic = currentComboboxTopics.find(t => String(t.id) === String(chosenId));
                if (topic) selectSubcategoriaOption(topic);
            }
        } else if (e.key === 'Escape') {
            closeSubcategoriaDropdown();
            syncSubcategoriaCombobox();
        }
    });

    subcategoriaSearch.addEventListener('blur', () => {
        setTimeout(() => {
            closeSubcategoriaDropdown();
            syncSubcategoriaCombobox();
        }, 200);
    });
}

if (btnToggleSubcategoriaDropdown) {
    btnToggleSubcategoriaDropdown.addEventListener('click', (e) => {
        e.stopPropagation();
        if (subcategoriaSearch && subcategoriaSearch.disabled) return;
        if (subcategoriaDropdown && !subcategoriaDropdown.classList.contains('hidden')) {
            closeSubcategoriaDropdown();
        } else {
            if (subcategoriaSearch) subcategoriaSearch.focus();
            openSubcategoriaDropdown();
        }
    });
}

if (btnClearSubcategoriaSearch) {
    btnClearSubcategoriaSearch.addEventListener('click', (e) => {
        e.stopPropagation();
        clearSubcategoriaSelection();
        if (subcategoriaSearch) subcategoriaSearch.focus();
        openSubcategoriaDropdown();
    });
}

document.addEventListener('click', (e) => {
    if (subcategoriaCombobox && !subcategoriaCombobox.contains(e.target)) {
        closeSubcategoriaDropdown();
    }
});

categoriaSelect.addEventListener('change', (e) => {
    const selectedId = e.target.value;
    const grupo = telegramData.find(g => g.id === selectedId);

    serieNuevaCheck.checked = false;
    serieNuevaCheck.disabled = true;
    nombreSerieInput.value = '';
    temporadaInput.value = '';
    if (totalTemporadasInput) totalTemporadasInput.value = '';
    populateSubcategorias(null);

    if (grupo && grupo.tieneTemas) {
        temasContainer.classList.remove('hidden');
        subcategoriaContainer.classList.remove('hidden');
        nuevaSerieContainer.classList.add('hidden');
        serieNuevaCheck.disabled = false;
        populateSubcategorias(grupo);
    } else {
        temasContainer.classList.add('hidden');
    }
    validateForm();
    refreshCopySelectors();
});

function adjustSeriesInputWidth() {
    if (!nombreSerieInput) return;
    const len = nombreSerieInput.value.length;
    if (len === 0) {
        nombreSerieInput.style.width = '';
        return;
    }
    // Base de 220px, se expande fluidamente según los caracteres hasta un máximo de 420px
    const targetWidth = Math.min(420, Math.max(220, len * 9.2 + 28));
    nombreSerieInput.style.width = `${Math.round(targetWidth)}px`;
}

serieNuevaCheck.addEventListener('change', (e) => {
    if (e.target.checked) {
        subcategoriaContainer.classList.add('hidden');
        nuevaSerieContainer.classList.remove('hidden');
        subcategoriaSelect.value = '';
        syncSubcategoriaCombobox();
        adjustSeriesInputWidth();
    } else {
        subcategoriaContainer.classList.remove('hidden');
        nuevaSerieContainer.classList.add('hidden');
        nombreSerieInput.value = '';
        temporadaInput.value = '';
        if (totalTemporadasInput) totalTemporadasInput.value = '';
        subcategoriaSelect.value = '';
        syncSubcategoriaCombobox();
        adjustSeriesInputWidth();
    }
    validateForm();
    refreshCopySelectors();
});

subcategoriaSelect.addEventListener('change', () => {
    syncSubcategoriaCombobox();
    validateForm();
    updatePendingTransformedNames();
});
nombreSerieInput.addEventListener('input', () => {
    adjustSeriesInputWidth();
    validateForm();
    refreshCopySelectors();
});
temporadaInput.addEventListener('input', () => {
    if (totalTemporadasInput && temporadaInput.value.trim() !== '') {
        totalTemporadasInput.value = '';
    }
    validateForm();
    refreshCopySelectors();
});
if (totalTemporadasInput) {
    totalTemporadasInput.addEventListener('input', () => {
        if (totalTemporadasInput.value.trim() !== '') {
            temporadaInput.value = '';
        }
        validateForm();
    });
}

// Bloquea / desbloquea el formulario mientras se sube
function setFormLocked(locked) {
    categoriaSelect.disabled = locked;
    subcategoriaSelect.disabled = locked;
    if (subcategoriaSearch) subcategoriaSearch.disabled = locked;
    if (btnToggleSubcategoriaDropdown) btnToggleSubcategoriaDropdown.disabled = locked;
    if (btnClearSubcategoriaSearch) btnClearSubcategoriaSearch.disabled = locked;
    if (locked) closeSubcategoriaDropdown();
    nombreSerieInput.disabled = locked;
    temporadaInput.disabled = locked;
    if (totalTemporadasInput) totalTemporadasInput.disabled = locked;
    const grupo = telegramData.find(g => g.id === categoriaSelect.value);
    serieNuevaCheck.disabled = locked || !(grupo && grupo.tieneTemas);
}

function getParsedTotalSeasons() {
    if (!totalTemporadasInput) return NaN;
    const raw = totalTemporadasInput.value.trim();
    if (!/^\d+$/.test(raw)) return NaN;
    const n = parseInt(raw, 10);
    return (n >= 1 && n <= 100) ? n : NaN;
}

function updateCreateTopicButtonLabel(totalSeasonsNum) {
    const btnText = btnCrearTema ? btnCrearTema.querySelector('.btn-text') : null;
    if (!btnText) return;
    if (Number.isInteger(totalSeasonsNum) && totalSeasonsNum > 1) {
        const tpl = window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.create_topics_multi', 'Crear {n} Temas') : 'Crear {n} Temas';
        btnText.textContent = tpl.replace('{n}', String(totalSeasonsNum));
    } else {
        btnText.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.create_topic', 'Crear Tema') : 'Crear Tema';
    }
}

function validateForm() {
    let isFormValid = true;
    let canCreateTopic = false;
    const selectedId = categoriaSelect.value;
    const grupo = telegramData.find(g => g.id === selectedId);
    const totalSeasonsNum = getParsedTotalSeasons();

    if (!selectedId) {
        isFormValid = false;
    } else if (grupo && grupo.tieneTemas) {
        if (serieNuevaCheck.checked) {
            isFormValid = false;
            if (nombreSerieInput.value.trim() !== '' && (temporadaInput.value.trim() !== '' || Number.isInteger(totalSeasonsNum))) {
                canCreateTopic = true;
            }
        } else {
            if (!subcategoriaSelect.value) {
                isFormValid = false;
            }
        }
    }

    updateCreateTopicButtonLabel(serieNuevaCheck.checked ? totalSeasonsNum : NaN);

    const selectionEnabled = isFormValid && !uploading;
    btnSeleccionar.disabled = !selectionEnabled;
    btnCrearTema.disabled = !canCreateTopic || uploading;
    if (helpText) helpText.style.display = selectionEnabled ? 'none' : '';

    if (isDownloading) {
        const lockedMsg = getDownloadLockedMsg();
        btnSeleccionar.disabled = true;
        btnSeleccionar.title = lockedMsg;
        btnSubir.disabled = true;
        btnSubir.title = lockedMsg;
        btnReintentar.disabled = true;
        btnReintentar.title = lockedMsg;
        btnCrearTema.disabled = !canCreateTopic;
        btnCrearTema.title = canCreateTopic ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.create_topic_title', 'Crear nuevo tema en el canal') : 'Crear nuevo tema en el canal') : '';
        if (btnClearCompletedUploads) {
            btnClearCompletedUploads.disabled = true;
            btnClearCompletedUploads.title = lockedMsg;
        }
        if (btnClearAllUploads) {
            btnClearAllUploads.disabled = true;
            btnClearAllUploads.title = lockedMsg;
        }
        return;
    }

    checkUploadButtonState();
}

function applyCreatedTopicsToUI(categoryId, createdTopics, fallbackSelectName = null) {
    const grupoNuevo = telegramData.find(g => g.id === categoryId);
    if (grupoNuevo) {
        if (!Array.isArray(grupoNuevo.temas)) grupoNuevo.temas = [];
        createdTopics.forEach(t => {
            if (!grupoNuevo.temas.some(existing => String(existing.id) === String(t.id))) {
                grupoNuevo.temas.push({ id: t.id, nombre: t.nombre, videos: [] });
            }
        });
        if (grupoNuevo.sort_dir === 'desc') {
            grupoNuevo.temas.sort((a, b) => naturalCompare(b.nombre || '', a.nombre || ''));
        } else {
            grupoNuevo.temas.sort((a, b) => naturalCompare(a.nombre || '', b.nombre || ''));
        }
    }
    expandedChannels.add(categoryId);
    renderSidebar();

    serieNuevaCheck.checked = false;
    subcategoriaContainer.classList.remove('hidden');
    nuevaSerieContainer.classList.add('hidden');
    nombreSerieInput.value = '';
    temporadaInput.value = '';
    if (totalTemporadasInput) totalTemporadasInput.value = '';

    populateSubcategorias(grupoNuevo);
    let targetId = createdTopics.length > 0 ? createdTopics[0].id : null;
    if (!targetId && fallbackSelectName && grupoNuevo) {
        const match = grupoNuevo.temas.find(t => (t.nombre || '').toLowerCase() === fallbackSelectName.toLowerCase());
        if (match) targetId = match.id;
    }
    if (targetId) {
        subcategoriaSelect.value = targetId;
    }
    syncSubcategoriaCombobox();
    validateForm();
    updatePendingTransformedNames();
}

btnCrearTema.addEventListener('click', async () => {
    const categoryId = categoriaSelect.value;
    const nombreSerie = nombreSerieInput.value.trim();
    const temporada = temporadaInput.value.trim();
    const totalSeasonsNum = getParsedTotalSeasons();

    btnCrearTema.disabled = true;

    try {
        if (Number.isInteger(totalSeasonsNum)) {
            const result = await window.TelegramAPI.createTopicsBatch(categoryId, nombreSerie, totalSeasonsNum);
            const created = Array.isArray(result.created) ? result.created : [];
            const skipped = Array.isArray(result.skipped) ? result.skipped : [];
            const errs = Array.isArray(result.errors) ? result.errors : [];

            if (created.length > 0) {
                addLog(`Creados ${created.length} tema(s) para '${nombreSerie}' (Temporada 1 a ${totalSeasonsNum}).`, "success");
            }
            if (skipped.length > 0) {
                addLog(tvT('dyn.skipped_topics','',{count: skipped.length, list: skipped.join(', ')}), "warning");
            }
            errs.forEach(err => {
                addLog(`No se pudo crear '${err.name}': ${err.reason || 'motivo desconocido'}`, "error");
            });

            if (created.length > 0 || skipped.length > 0) {
                applyCreatedTopicsToUI(categoryId, created, `${nombreSerie} - Temporada 1`);
            } else {
                validateForm();
            }
            return;
        }

        const topicName = `${nombreSerie} - Temporada ${temporada}`;
        const result = await window.TelegramAPI.createTopic(categoryId, topicName);

        if (result.success) {
            addLog(`Tema creado correctamente: ${topicName}`, "success");
            applyCreatedTopicsToUI(categoryId, [result.topic]);
        } else if (result.reason === "duplicate") {
            addLog("No se ha creado el tema. Ya existe un tema con el mismo nombre previamente", "warning");
            validateForm();
        } else {
            addLog(`No se pudo crear el tema: ${result.reason || 'motivo desconocido'}`, "error");
            validateForm();
        }
    } catch (error) {
        addLog(`Error al crear el tema: ${error.message || 'Error desconocido'}`, "error");
        validateForm();
    }
});

function checkUploadButtonState() {
    const hasCompleted = filesToUpload.some(f => f.status === 'Subido OK');
    const hasAnyFiles = filesToUpload.length > 0;
    const lockedMsg = getDownloadLockedMsg();

    if (btnClearCompletedUploads) {
        btnClearCompletedUploads.disabled = uploading || isDownloading || !hasCompleted;
        btnClearCompletedUploads.title = isDownloading
            ? lockedMsg
            : (hasCompleted
                ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.clear_completed_title', 'Limpiar de la tabla los archivos finalizados correctamente') : 'Limpiar de la tabla los archivos finalizados correctamente')
                : (window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.no_completed_title', 'No hay archivos subidos correctamente para limpiar') : 'No hay archivos subidos correctamente para limpiar'));
    }

    if (btnClearAllUploads) {
        btnClearAllUploads.disabled = uploading || isDownloading || !hasAnyFiles;
        btnClearAllUploads.title = isDownloading
            ? lockedMsg
            : (hasAnyFiles
                ? (window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.clear_all_title', 'Vaciar todos los archivos de la tabla') : 'Vaciar todos los archivos de la tabla')
                : (window.TeleVaultI18n ? window.TeleVaultI18n.t('uploads.empty_table_title', 'La tabla está vacía') : 'La tabla está vacía'));
    }

    if (isDownloading) {
        btnSubir.disabled = true;
        btnSubir.title = lockedMsg;
        btnReintentar.disabled = true;
        btnReintentar.title = lockedMsg;
        return;
    }
    const hasFilesToUpload = filesToUpload.some(f => UPLOADABLE.includes(f.status));
    btnSubir.disabled = !hasFilesToUpload || uploading;
    btnSubir.title = '';
    // "Reintentar" solo tiene sentido si hay archivos con error (y no se está subiendo)
    btnReintentar.disabled = uploading || !filesToUpload.some(f => f.status === 'Error en subida');
    btnReintentar.title = '';
    checkDownloadButtonState();
}

// ------------------------------------------------- Bloqueo y Control de Descargas
function setDownloadLock(locked) {
    isDownloading = locked;

    if (btnCancelarDescarga) {
        const cancelText = window.TeleVaultI18n ? window.TeleVaultI18n.t('downloads.cancel_download', 'Cancelar descarga') : 'Cancelar descarga';
        btnCancelarDescarga.innerHTML = `<span class="btn-icon">${SVG.square}</span><span class="btn-text">${escapeHtml(cancelText)}</span>`;
    }

    checkDownloadButtonState();
    checkUploadButtonState();

    const lockedMsg = getDownloadLockedMsg();
    const dlAllTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.download_all_topic', 'Descargar todos los archivos') : 'Descargar todos los archivos';
    const dlVideoTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.download_video', 'Descargar video') : 'Descargar video';

    document.querySelectorAll('.btn-download-topic, .btn-download-video').forEach(btn => {
        btn.disabled = locked;
        if (locked) {
            btn.setAttribute('title', lockedMsg);
        } else {
            btn.setAttribute('title', btn.classList.contains('btn-download-topic') ? dlAllTitle : dlVideoTitle);
        }
    });

    if (!locked) {
        validateForm();
        renderTable();
    }
    renderSidebar();
    renderDownloadsTable();
    updateBadges();
}

