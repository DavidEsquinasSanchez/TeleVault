// js/audit.js — auditor y sincronizador de carpeta local
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

// =========================================================================
// AUDITOR Y SINCRONIZADOR DE CARPETA LOCAL (eMule / Descargas)
// =========================================================================
const btnAuditFolder = document.getElementById('btnAuditFolder');
const auditModal = document.getElementById('auditModal');
const btnCloseAuditModal = document.getElementById('btnCloseAuditModal');
const btnCancelAuditModal = document.getElementById('btnCancelAuditModal');
const inputAuditFolder = document.getElementById('inputAuditFolder');
const btnBrowseAuditFolder = document.getElementById('btnBrowseAuditFolder');
const checkAuditRecursive = document.getElementById('checkAuditRecursive');
const checkAuditSequential = document.getElementById('checkAuditSequential');
const btnStartAuditScan = document.getElementById('btnStartAuditScan');
const btnStartAuditScanText = document.getElementById('btnStartAuditScanText');

const auditMetricsGrid = document.getElementById('auditMetricsGrid');
const metricAuditTotal = document.getElementById('metricAuditTotal');
const metricAuditTotalSize = document.getElementById('metricAuditTotalSize');
const metricAuditUploaded = document.getElementById('metricAuditUploaded');
const metricAuditUploadedSize = document.getElementById('metricAuditUploadedSize');
const metricAuditMissing = document.getElementById('metricAuditMissing');
const metricAuditMissingSize = document.getElementById('metricAuditMissingSize');

const auditReportNotices = document.getElementById('auditReportNotices');
const auditToolbar = document.getElementById('auditToolbar');
const btnAuditFilterMissing = document.getElementById('btnAuditFilterMissing');
const btnAuditFilterAll = document.getElementById('btnAuditFilterAll');
const btnAuditFilterUploaded = document.getElementById('btnAuditFilterUploaded');
const countAuditFilterMissing = document.getElementById('countAuditFilterMissing');
const countAuditFilterAll = document.getElementById('countAuditFilterAll');
const countAuditFilterUploaded = document.getElementById('countAuditFilterUploaded');
const inputAuditSearch = document.getElementById('inputAuditSearch');
const btnAuditSelectAll = document.getElementById('btnAuditSelectAll');
const btnAuditDeselectAll = document.getElementById('btnAuditDeselectAll');
const checkAuditSelectAllHeader = document.getElementById('checkAuditSelectAllHeader');

const auditEmptyState = document.getElementById('auditEmptyState');
const auditLoadingState = document.getElementById('auditLoadingState');
const auditPhase1Badge = document.getElementById('auditPhase1Badge');
const auditPhase2Badge = document.getElementById('auditPhase2Badge');
const auditProgressFill = document.getElementById('auditProgressFill');
const auditProgressPct = document.getElementById('auditProgressPct');
const auditLoadingText = document.getElementById('auditLoadingText');
const auditLoadingSubtext = document.getElementById('auditLoadingSubtext');
const btnCancelAuditScan = document.getElementById('btnCancelAuditScan');
const auditTableWrapper = document.getElementById('auditTableWrapper');
const auditTableBody = document.getElementById('auditTableBody');

const auditSelectionSummary = document.getElementById('auditSelectionSummary');
const btnConfirmAuditQueue = document.getElementById('btnConfirmAuditQueue');
const btnConfirmAuditQueueText = document.getElementById('btnConfirmAuditQueueText');

let currentAuditReport = null;
let auditCurrentFilter = 'missing'; // 'missing' | 'all' | 'uploaded'
let auditSearchQuery = '';
const selectedAuditFiles = new Set();
let isAuditing = false;
let auditEventSource = null;
let auditFallbackTimer = null;
let auditElapsedTimer = null;

function openAuditModal() {
    if (!auditModal) return;
    const lastFolder = localStorage.getItem('televault_last_audit_folder');
    if (lastFolder && inputAuditFolder) {
        inputAuditFolder.value = lastFolder;
        if (btnStartAuditScan) btnStartAuditScan.disabled = false;
    }
    updateAuditFooterSummary();
    auditModal.classList.remove('hidden');
}

function closeAuditModal() {
    if (!auditModal) return;
    auditModal.classList.add('hidden');
}

async function handleBrowseAuditFolder() {
    try {
        const path = await window.TelegramAPI.selectAuditFolder();
        if (path && typeof path === 'string' && path.trim()) {
            inputAuditFolder.value = path.trim();
            localStorage.setItem('televault_last_audit_folder', path.trim());
            if (btnStartAuditScan) btnStartAuditScan.disabled = false;
        }
    } catch (err) {
        addLog(window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.error_select_folder', err.message, { error: err.message }) : `Error al seleccionar carpeta: ${err.message}`, 'error');
    }
}

function stopAuditStream() {
    if (auditEventSource) {
        try { auditEventSource.close(); } catch (_) {}
        auditEventSource = null;
    }
    if (auditFallbackTimer) {
        clearInterval(auditFallbackTimer);
        auditFallbackTimer = null;
    }
    if (auditElapsedTimer) {
        clearInterval(auditElapsedTimer);
        auditElapsedTimer = null;
    }
}

function updateAuditProgressUI(data, localElapsedSec = 0) {
    const phase = (data && data.phase) || 'scanning';
    const elapsed = (data && typeof data.elapsed === 'number' && data.elapsed > localElapsedSec)
        ? data.elapsed.toFixed(1)
        : localElapsedSec.toFixed(1);

    if (auditPhase1Badge) {
        auditPhase1Badge.classList.toggle('active', phase === 'scanning');
        auditPhase1Badge.classList.toggle('done', phase === 'comparing' || phase === 'done');
    }
    if (auditPhase2Badge) {
        auditPhase2Badge.classList.toggle('active', phase === 'comparing');
        auditPhase2Badge.classList.toggle('done', phase === 'done');
    }

    if (phase === 'scanning') {
        if (auditProgressFill) {
            auditProgressFill.classList.add('indeterminate');
            auditProgressFill.style.width = '';
        }
        if (auditProgressPct) auditProgressPct.textContent = '…';
        const folderName = (data && data.current_folder) ? data.current_folder : '…';
        const foldersCount = (data && data.folders_scanned) ? data.folders_scanned : 0;
        const filesFound = (data && data.files_found) ? data.files_found : 0;
        if (auditLoadingText) {
            auditLoadingText.textContent = `📂 Explorando: ${folderName}`;
        }
        if (auditLoadingSubtext) {
            auditLoadingSubtext.textContent = `${foldersCount} carpeta(s) · ${filesFound} vídeo(s) encontrados · ⏱ ${elapsed}s`;
        }
    } else if (phase === 'comparing') {
        const pct = Math.max(0, Math.min(100, (data && data.percent) || 0));
        const processed = (data && data.processed) || 0;
        const total = (data && data.total) || 0;
        const curFile = (data && data.current_file) || '';
        if (auditProgressFill) {
            auditProgressFill.classList.remove('indeterminate');
            auditProgressFill.style.width = `${pct}%`;
        }
        if (auditProgressPct) auditProgressPct.textContent = `${pct}%`;
        if (auditLoadingText) {
            auditLoadingText.textContent = `🔍 Comparando con Telegram: ${processed} / ${total}`;
        }
        if (auditLoadingSubtext) {
            auditLoadingSubtext.textContent = `${curFile ? curFile + ' · ' : ''}⏱ ${elapsed}s`;
        }
    }
}


// --- Confianza de coincidencia (exacto/probable/dudoso) ---
// El backend puede devolverla en el item, en match/telegram_info o en la
// sugerencia, como texto o como puntuación numérica; se normaliza aquí.
function normalizeAuditConfidenceValue(raw) {
    if (raw === null || raw === undefined || raw === '') return null;
    if (typeof raw === 'number' && Number.isFinite(raw)) {
        const score = raw > 1 ? raw / 100 : raw;
        if (score >= 0.9) return 'exact';
        if (score >= 0.6) return 'probable';
        return 'doubtful';
    }
    const v = String(raw).trim().toLowerCase();
    if (['exact', 'exacto', 'exacta', 'high', 'alta', 'alto', 'verified', 'verificado', 'certain', 'seguro'].includes(v)) return 'exact';
    if (['probable', 'likely', 'medium', 'media', 'medio', 'fuzzy', 'approximate', 'aproximado'].includes(v)) return 'probable';
    if (['doubtful', 'dudoso', 'dudosa', 'uncertain', 'low', 'baja', 'bajo', 'ambiguous', 'ambiguo', 'ambigua', 'manual_review', 'needs_review', 'review'].includes(v)) return 'doubtful';
    return null;
}

function getAuditConfidence(item) {
    if (!item) return null;
    const sources = [item, item.match, item.telegram_info, item.suggestion, item.suggested_destination];
    for (const src of sources) {
        if (!src || typeof src !== 'object') continue;
        for (const key of ['confidence', 'match_confidence', 'confidence_level', 'match_type', 'confidence_score']) {
            const normalized = normalizeAuditConfidenceValue(src[key]);
            if (normalized) return normalized;
        }
    }
    if (item.requires_manual_review || item.needs_manual_review || item.manual_review || item.needs_review) return 'doubtful';
    const status = String(item.status || '').toLowerCase();
    if (['doubtful', 'uncertain', 'ambiguous', 'needs_review', 'manual_review'].includes(status)) return 'doubtful';
    return null;
}

function isAuditDoubtful(item) {
    return getAuditConfidence(item) === 'doubtful';
}

// Un item dudoso sigue siendo un faltante a revisar: debe verse en ese filtro
function isAuditMissing(item) {
    const status = String((item && item.status) || '').toLowerCase();
    return status === 'missing' || ['doubtful', 'uncertain', 'ambiguous', 'needs_review', 'manual_review'].includes(status);
}

function auditConfidenceLabel(confidence) {
    const fallbacks = { exact: 'Confianza: exacto', probable: 'Confianza: probable', doubtful: 'Confianza: dudoso' };
    return window.TeleVaultI18n
        ? window.TeleVaultI18n.t(`audit.confidence_${confidence}`, fallbacks[confidence] || confidence)
        : (fallbacks[confidence] || confidence);
}

// Informe de omisiones/errores/avisos si el backend lo devuelve en
// report.* o en summary.* (listas de textos u objetos, o solo contadores).
function renderAuditReportNotices() {
    if (!auditReportNotices) return;
    auditReportNotices.textContent = '';
    const report = currentAuditReport || {};
    const summary = report.summary || {};
    const sections = [
        { key: 'audit.report_omitted', fallback: 'Omisiones del escaneo ({count})',
          lists: [report.omitted, report.omissions, report.skipped, report.skipped_files, summary.omitted, summary.omissions, summary.skipped, summary.skipped_files],
          counts: [summary.omitted_count, summary.omissions_count, summary.skipped_count, report.omitted_count, report.skipped_count] },
        { key: 'audit.report_errors', fallback: 'Errores del escaneo ({count})',
          lists: [report.errors, report.scan_errors, summary.errors, summary.scan_errors],
          counts: [summary.error_count, summary.errors_count, report.error_count, report.errors_count] },
        { key: 'audit.report_warnings', fallback: 'Avisos del escaneo ({count})',
          lists: [report.warnings, summary.warnings],
          counts: [summary.warning_count, summary.warnings_count, report.warning_count] }
    ];
    let hasContent = false;
    const doubtfulCount = (report.items || []).filter(isAuditDoubtful).length;
    if (doubtfulCount > 0) {
        const p = document.createElement('p');
        p.textContent = window.TeleVaultI18n
            ? window.TeleVaultI18n.t('audit.doubtful_count', `${doubtfulCount} coincidencia(s) dudosa(s) sin preseleccionar: requieren revisión manual.`, { count: doubtfulCount })
            : `${doubtfulCount} coincidencia(s) dudosa(s) sin preseleccionar: requieren revisión manual.`;
        auditReportNotices.appendChild(p);
        hasContent = true;
    }
    for (const section of sections) {
        const entries = [];
        for (const list of section.lists) {
            if (Array.isArray(list)) entries.push(...list);
        }
        let count = entries.length;
        for (const c of section.counts) {
            if (typeof c === 'number' && c > count) count = c;
        }
        if (count === 0) continue;
        hasContent = true;
        const h = document.createElement('h4');
        h.textContent = window.TeleVaultI18n
            ? window.TeleVaultI18n.t(section.key, section.fallback, { count })
            : section.fallback.replace('{count}', count);
        auditReportNotices.appendChild(h);
        if (entries.length > 0) {
            const ul = document.createElement('ul');
            entries.slice(0, 50).forEach(entry => {
                const li = document.createElement('li');
                if (typeof entry === 'string') {
                    li.textContent = entry;
                } else if (entry && typeof entry === 'object') {
                    const where = entry.path || entry.full_path || entry.file || entry.filename || entry.folder || '';
                    const why = entry.reason || entry.error || entry.message || entry.detail || '';
                    li.textContent = [where, why].filter(Boolean).join(': ') || JSON.stringify(entry);
                } else {
                    li.textContent = String(entry);
                }
                ul.appendChild(li);
            });
            if (entries.length > 50) {
                const li = document.createElement('li');
                const rest = entries.length - 50;
                li.textContent = window.TeleVaultI18n
                    ? window.TeleVaultI18n.t('audit.report_more', `… y ${rest} más`, { count: rest })
                    : `… y ${rest} más`;
                ul.appendChild(li);
            }
            auditReportNotices.appendChild(ul);
        }
    }
    auditReportNotices.classList.toggle('hidden', !hasContent);
}

function applyAuditReport(report) {
    currentAuditReport = report;
    selectedAuditFiles.clear();

    // Por defecto, preseleccionar los que faltan y tienen destino, salvo los
    // dudosos: esos requieren revisión manual y nunca van preseleccionados.
    for (const it of currentAuditReport.items || []) {
        if (isAuditMissing(it) && it.suggested_destination && !isAuditDoubtful(it)) {
            selectedAuditFiles.add(it.full_path);
        }
    }

    const sum = currentAuditReport.summary || {
        total_files: currentAuditReport.total_files || 0,
        total_size: 0,
        uploaded_files: currentAuditReport.already_uploaded_count || 0,
        uploaded_size: 0,
        missing_files: currentAuditReport.missing_count || 0,
        missing_size: currentAuditReport.missing_bytes || 0
    };
    if (metricAuditTotal) metricAuditTotal.textContent = sum.total_files;
    if (metricAuditTotalSize) metricAuditTotalSize.textContent = window.TelegramAPI.formatBytes(sum.total_size || 0);
    if (metricAuditUploaded) metricAuditUploaded.textContent = sum.uploaded_files;
    if (metricAuditUploadedSize) metricAuditUploadedSize.textContent = window.TelegramAPI.formatBytes(sum.uploaded_size || 0);
    if (metricAuditMissing) metricAuditMissing.textContent = sum.missing_files;
    if (metricAuditMissingSize) metricAuditMissingSize.textContent = window.TelegramAPI.formatBytes(sum.missing_size || 0);

    if (countAuditFilterMissing) countAuditFilterMissing.textContent = sum.missing_files;
    if (countAuditFilterAll) countAuditFilterAll.textContent = sum.total_files;
    if (countAuditFilterUploaded) countAuditFilterUploaded.textContent = sum.uploaded_files;

    renderAuditReportNotices();
    if (auditMetricsGrid) auditMetricsGrid.classList.remove('hidden');
    if (auditToolbar) auditToolbar.classList.remove('hidden');
    if (auditTableWrapper) auditTableWrapper.classList.remove('hidden');

    if (sum.missing_files === 0 && sum.total_files > 0) {
        setAuditFilter('all');
    } else {
        setAuditFilter('missing');
    }

    renderAuditTable();
    updateAuditFooterSummary();
}

async function runAuditScan() {
    const folder = inputAuditFolder ? inputAuditFolder.value.trim() : '';
    if (!folder || isAuditing) return;

    isAuditing = true;
    if (btnStartAuditScan) btnStartAuditScan.disabled = true;
    if (btnBrowseAuditFolder) btnBrowseAuditFolder.disabled = true;
    if (btnCancelAuditScan) btnCancelAuditScan.disabled = false;
    if (btnStartAuditScanText) {
        btnStartAuditScanText.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.btn_scanning', 'Auditando...') : 'Auditando...';
    }

    if (auditEmptyState) auditEmptyState.classList.add('hidden');
    if (auditTableWrapper) auditTableWrapper.classList.add('hidden');
    if (auditReportNotices) auditReportNotices.classList.add('hidden');
    if (auditMetricsGrid) auditMetricsGrid.classList.add('hidden');
    if (auditToolbar) auditToolbar.classList.add('hidden');
    if (auditLoadingState) auditLoadingState.classList.remove('hidden');

    const startedAt = performance.now();
    let lastProgressData = { phase: 'scanning', current_folder: folder, folders_scanned: 0, files_found: 0 };
    updateAuditProgressUI(lastProgressData, 0);

    auditElapsedTimer = setInterval(() => {
        const sec = (performance.now() - startedAt) / 1000;
        updateAuditProgressUI(lastProgressData, sec);
    }, 250);

    const finishAudit = () => {
        stopAuditStream();
        isAuditing = false;
        if (auditLoadingState) auditLoadingState.classList.add('hidden');
        if (btnStartAuditScan) btnStartAuditScan.disabled = false;
        if (btnBrowseAuditFolder) btnBrowseAuditFolder.disabled = false;
        if (btnStartAuditScanText) {
            btnStartAuditScanText.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.btn_rescan', 'Reescanear') : 'Reescanear';
        }
    };

    try {
        const recursive = checkAuditRecursive ? checkAuditRecursive.checked : true;
        const sequentialPerSeason = checkAuditSequential ? checkAuditSequential.checked : false;
        await window.TelegramAPI.startAuditScan(folder, recursive, sequentialPerSeason);

        await new Promise((resolve, reject) => {
            const handlePayload = (data) => {
                if (!data) return;
                lastProgressData = data;
                const sec = (performance.now() - startedAt) / 1000;
                updateAuditProgressUI(data, sec);

                if (!data.active) {
                    if (data.phase === 'done' && data.report) {
                        applyAuditReport(data.report);
                        resolve();
                    } else if (data.phase === 'cancelled') {
                        addLog('Auditoría de carpeta cancelada por el usuario.', 'warning');
                        if (auditEmptyState) {
                            auditEmptyState.classList.remove('hidden');
                            const p = auditEmptyState.querySelector('p');
                            if (p) p.textContent = 'Auditoría cancelada. Puedes volver a iniciar el análisis cuando quieras.';
                        }
                        resolve();
                    } else if (data.phase === 'error') {
                        reject(new Error(data.error || 'Error desconocido al auditar la carpeta'));
                    }
                }
            };

            const startPolling = () => {
                if (auditFallbackTimer) return;
                auditFallbackTimer = setInterval(async () => {
                    try {
                        const pData = await window.TelegramAPI.getAuditProgress();
                        handlePayload(pData);
                    } catch (e) {
                        // Ignorar fallo puntual de red
                    }
                }, 400);
            };

            auditEventSource = window.TelegramAPI.createAuditProgressSource(
                handlePayload,
                () => {
                    if (auditEventSource) {
                        try { auditEventSource.close(); } catch (_) {}
                        auditEventSource = null;
                    }
                    startPolling();
                }
            );
            if (!auditEventSource) startPolling();
        });
    } catch (err) {
        addLog(window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.error_scan', err.message, { error: err.message }) : `Error durante la auditoría: ${err.message}`, 'error');
        if (auditEmptyState) {
            auditEmptyState.classList.remove('hidden');
            const p = auditEmptyState.querySelector('p');
            if (p) p.textContent = `Error: ${err.message}`;
        }
    } finally {
        finishAudit();
    }
}

function setAuditFilter(filter) {
    auditCurrentFilter = filter;
    if (btnAuditFilterMissing) btnAuditFilterMissing.classList.toggle('active', filter === 'missing');
    if (btnAuditFilterAll) btnAuditFilterAll.classList.toggle('active', filter === 'all');
    if (btnAuditFilterUploaded) btnAuditFilterUploaded.classList.toggle('active', filter === 'uploaded');
    renderAuditTable();
}

function populateDestinationOptions(select, selectedCategoryId, selectedTopicId) {
    const placeholder = window.TeleVaultI18n
        ? window.TeleVaultI18n.t('audit.dest_unassigned', '-- Asignar destino manualmente --')
        : '-- Asignar destino manualmente --';
    setSelectPlaceholder(select, placeholder);

    for (const group of telegramData) {
        if (group.visible === false) continue;
        if (group.tieneTemas && Array.isArray(group.temas)) {
            for (const topic of group.temas) {
                const opt = document.createElement('option');
                opt.value = `${group.id}:::${topic.id}`;
                opt.textContent = `📂 ${group.nombre} › ${topic.nombre}`;
                opt.selected = (String(selectedCategoryId) === String(group.id) && String(selectedTopicId) === String(topic.id));
                select.appendChild(opt);
            }
        } else {
            const opt = document.createElement('option');
            opt.value = `${group.id}:::null`;
            opt.textContent = `📢 ${group.nombre}`;
            opt.selected = (String(selectedCategoryId) === String(group.id) && (!selectedTopicId || selectedTopicId === 'null'));
            select.appendChild(opt);
        }
    }
}

function renderAuditTable() {
    if (!auditTableBody) return;
    auditTableBody.innerHTML = '';

    if (!currentAuditReport || !Array.isArray(currentAuditReport.items) || currentAuditReport.items.length === 0) {
        const tr = document.createElement('tr');
        const tdEmpty = document.createElement('td');
        tdEmpty.colSpan = 5;
        tdEmpty.style.cssText = 'text-align:center; padding: 30px; color: var(--text-muted);';
        tdEmpty.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.no_files_found', 'No se encontraron vídeos.') : 'No se encontraron vídeos.';
        tr.appendChild(tdEmpty);
        auditTableBody.appendChild(tr);
        if (checkAuditSelectAllHeader) checkAuditSelectAllHeader.checked = false;
        updateAuditFooterSummary();
        return;
    }

    const query = (auditSearchQuery || '').toLowerCase().trim();
    const filtered = currentAuditReport.items.filter(it => {
        if (auditCurrentFilter === 'missing' && !isAuditMissing(it)) return false;
        if (auditCurrentFilter === 'uploaded' && it.status !== 'already_uploaded') return false;

        if (query) {
            const matchName = (it.filename || '').toLowerCase().includes(query);
            const matchRel = (it.relative_path || '').toLowerCase().includes(query);
            const matchTrans = (it.transformed_name || '').toLowerCase().includes(query);
            const matchCat = (it.suggested_destination && it.suggested_destination.category_name || '').toLowerCase().includes(query);
            const matchTop = (it.suggested_destination && it.suggested_destination.topic_name || '').toLowerCase().includes(query);
            return matchName || matchRel || matchTrans || matchCat || matchTop;
        }
        return true;
    });

    if (filtered.length === 0) {
        const tr = document.createElement('tr');
        const tdEmpty2 = document.createElement('td');
        tdEmpty2.colSpan = 5;
        tdEmpty2.style.cssText = 'text-align:center; padding: 25px; color: var(--text-muted);';
        tdEmpty2.textContent = 'Sin vídeos que coincidan con el filtro actual.';
        tr.appendChild(tdEmpty2);
        auditTableBody.appendChild(tr);
        if (checkAuditSelectAllHeader) checkAuditSelectAllHeader.checked = false;
        updateAuditFooterSummary();
        return;
    }

    // Orden natural: primero los faltantes por subir, luego subidos
    filtered.sort((a, b) => {
        if (isAuditMissing(a) !== isAuditMissing(b)) {
            return isAuditMissing(a) ? -1 : 1;
        }
        const dirOf = (it) => {
            const rel = it.relative_path || it.filename || '';
            const idx = Math.max(rel.lastIndexOf('/'), rel.lastIndexOf('\\'));
            return idx >= 0 ? rel.substring(0, idx) : '';
        };
        const dirCmp = naturalCompare(dirOf(a), dirOf(b));
        if (dirCmp !== 0) return dirCmp;
        return compareTransformedTitles(a.filename || '', b.filename || '');
    });

    filtered.forEach(item => {
        const tr = document.createElement('tr');

        // 1. Checkbox
        const tdCheck = document.createElement('td');
        tdCheck.className = 'col-checkbox';
        const chk = document.createElement('input');
        chk.type = 'checkbox';
        chk.className = 'audit-item-check';
        const isUploaded = (item.status === 'already_uploaded');
        chk.checked = selectedAuditFiles.has(item.full_path);
        chk.disabled = isUploaded;
        if (isUploaded) {
            chk.title = 'Ya subido a Telegram';
        } else if (isAuditDoubtful(item)) {
            chk.title = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('audit.manual_review_hint', 'Coincidencia dudosa: no se preselecciona; revísala y márcala manualmente si procede.')
                : 'Coincidencia dudosa: no se preselecciona; revísala y márcala manualmente si procede.';
        }
        chk.addEventListener('change', () => {
            if (chk.checked) {
                selectedAuditFiles.add(item.full_path);
            } else {
                selectedAuditFiles.delete(item.full_path);
            }
            syncHeaderAuditCheckbox(filtered);
            updateAuditFooterSummary();
        });
        tdCheck.appendChild(chk);

        // 2. Archivo Local
        const tdFile = document.createElement('td');
        tdFile.className = 'col-file';
        const nameDiv = document.createElement('div');
        nameDiv.className = 'audit-file-name';
        nameDiv.textContent = item.filename;
        nameDiv.title = item.full_path;

        const metaDiv = document.createElement('div');
        metaDiv.className = 'audit-file-meta';
        const sizeStr = window.TelegramAPI.formatBytes(item.size);
        const sizeSpan = document.createElement('span');
        sizeSpan.textContent = sizeStr;
        const relSpan = document.createElement('span');
        relSpan.textContent = item.relative_path || '';
        metaDiv.append(sizeSpan, document.createTextNode(' • '), relSpan);

        if (item.size > 1950 * 1024 * 1024) {
            const parts = Math.ceil(item.size / (1950 * 1024 * 1024));
            const splitTag = document.createElement('span');
            splitTag.className = 'audit-split-tag';
            splitTag.textContent = `✂️ ${parts} partes`;
            splitTag.title = `El archivo supera 1.95 GB. Se empaquetará en un .7z sin comprimir y se dividirá en ${parts} volúmenes para Telegram.`;
            metaDiv.appendChild(splitTag);
        }
        tdFile.append(nameDiv, metaDiv);

        // 3. Estado en Telegram
        const tdStatus = document.createElement('td');
        tdStatus.className = 'col-status';
        const statusBadge = document.createElement('span');
        statusBadge.className = `audit-status-badge ${item.status === 'already_uploaded' ? 'uploaded' : (item.suggested_destination ? 'missing' : 'unmatched')}`;

        if (item.status === 'already_uploaded') {
            statusBadge.textContent = `✓ ${window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.status_uploaded', 'Ya en Telegram') : 'Ya en Telegram'}`;
            const destInfo = document.createElement('div');
            destInfo.className = 'audit-file-meta';
            const m = item.match || item.telegram_info || item.suggested_destination || {};
            const chTitle = m.channel_title || m.category_name || '';
            const topName = m.topic_name || m.topic_title || '';
            const topTitle = topName ? ` › ${topName}` : '';
            destInfo.textContent = `${chTitle}${topTitle}`;
            destInfo.title = `${chTitle}${topTitle}`;
            tdStatus.append(statusBadge, destInfo);
        } else if (item.suggested_destination) {
            statusBadge.textContent = `⏳ ${window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.status_missing', 'Falta por subir') : 'Falta por subir'}`;
            tdStatus.appendChild(statusBadge);
        } else {
            statusBadge.textContent = `❓ ${window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.status_no_dest', 'Sin destino') : 'Sin destino'}`;
            tdStatus.appendChild(statusBadge);
        }

        const confidence = getAuditConfidence(item);
        if (confidence) {
            const confBadge = document.createElement('span');
            confBadge.className = `audit-confidence-badge ${confidence}`;
            confBadge.textContent = auditConfidenceLabel(confidence);
            const reason = item.confidence_reason || item.match_reason || item.reason ||
                (item.match && (item.match.confidence_reason || item.match.reason)) ||
                (item.suggestion && (item.suggestion.confidence_reason || item.suggestion.reason)) || '';
            if (reason) confBadge.title = String(reason);
            tdStatus.appendChild(confBadge);
            if (confidence === 'doubtful') {
                const reviewNote = document.createElement('span');
                reviewNote.className = 'audit-manual-review';
                reviewNote.textContent = window.TeleVaultI18n
                    ? window.TeleVaultI18n.t('audit.manual_review', 'Revisión manual')
                    : 'Revisión manual';
                reviewNote.title = window.TeleVaultI18n
                    ? window.TeleVaultI18n.t('audit.manual_review_hint', 'Coincidencia dudosa: no se preselecciona; revísala y márcala manualmente si procede.')
                    : 'Coincidencia dudosa: no se preselecciona; revísala y márcala manualmente si procede.';
                tdStatus.appendChild(reviewNote);
            }
        }

        // 4. Destino Propuesto
        const tdDest = document.createElement('td');
        tdDest.className = 'col-dest';

        if (item.status === 'already_uploaded') {
            const spanFixed = document.createElement('span');
            spanFixed.className = 'dest-category-text';
            const m = item.match || item.telegram_info || item.suggested_destination || {};
            const ch = m.channel_title || m.category_name || 'Telegram';
            const top = m.topic_name || m.topic_title || '';
            spanFixed.textContent = top ? `${ch} › ${top}` : ch;
            spanFixed.title = spanFixed.textContent;
            tdDest.appendChild(spanFixed);
        } else {
            const destSelect = document.createElement('select');
            destSelect.className = 'audit-dest-select';
            const curCat = item.suggested_destination ? item.suggested_destination.category_id : null;
            const curTop = item.suggested_destination ? item.suggested_destination.topic_id : null;
            populateDestinationOptions(destSelect, curCat, curTop);

            destSelect.addEventListener('change', () => {
                const val = destSelect.value;
                if (val) {
                    const parts = val.split(':::');
                    const catId = parts[0];
                    const topId = (parts[1] && parts[1] !== 'null') ? parseInt(parts[1], 10) : null;
                    const grp = telegramData.find(g => String(g.id) === String(catId));
                    let catTitle = grp ? grp.nombre : '';
                    let topTitle = null;
                    if (topId && grp && Array.isArray(grp.temas)) {
                        const tp = grp.temas.find(t => String(t.id) === String(topId));
                        if (tp) topTitle = tp.nombre;
                    }

                    item.suggested_destination = {
                        category_id: catId,
                        category_name: catTitle,
                        topic_id: topId,
                        topic_name: topTitle
                    };

                    // Recalcular nombre transformado con la nueva asignación
                    const useSeqName = (checkAuditSequential && checkAuditSequential.checked && item.is_series && item.season != null && item.episode != null)
                        ? `${item.series_name || ''} ${item.season}x${String(item.episode).padStart(2, '0')}.mp4`.trim()
                        : item.filename;
                    const newTrans = getTransformedName({
                        name: useSeqName,
                        originalBase: useSeqName.replace(/\.[^/.]+$/, '')
                    }, catId, topId);
                    item.transformed_name = newTrans || item.filename;

                    statusBadge.className = 'audit-status-badge missing';
                    statusBadge.textContent = `⏳ ${window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.status_missing', 'Falta por subir') : 'Falta por subir'}`;
                } else {
                    item.suggested_destination = null;
                    item.transformed_name = item.filename;
                    statusBadge.className = 'audit-status-badge unmatched';
                    statusBadge.textContent = `❓ ${window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.status_no_dest', 'Sin destino') : 'Sin destino'}`;
                }

                // Actualizar celda de nombre transformado
                tdTrans.textContent = item.transformed_name || item.filename;
                tdTrans.title = item.transformed_name || item.filename;
                updateAuditFooterSummary();
            });
            tdDest.appendChild(destSelect);
        }

        // 5. Nombre Resultante
        const tdTrans = document.createElement('td');
        tdTrans.className = 'col-transformed';
        const resultingName = (item.status === 'already_uploaded' && item.match && item.match.video_name)
            ? item.match.video_name
            : (item.transformed_name || item.filename);
        tdTrans.textContent = resultingName;
        tdTrans.title = resultingName;

        tr.append(tdCheck, tdFile, tdStatus, tdDest, tdTrans);
        auditTableBody.appendChild(tr);
    });

    syncHeaderAuditCheckbox(filtered);
    updateAuditFooterSummary();
}

function syncHeaderAuditCheckbox(filteredItems) {
    if (!checkAuditSelectAllHeader) return;
    const selectable = (filteredItems || []).filter(it => it.status !== 'already_uploaded' && !isAuditDoubtful(it));
    if (selectable.length === 0) {
        checkAuditSelectAllHeader.checked = false;
        checkAuditSelectAllHeader.disabled = true;
        return;
    }
    checkAuditSelectAllHeader.disabled = false;
    const allSelected = selectable.every(it => selectedAuditFiles.has(it.full_path));
    checkAuditSelectAllHeader.checked = allSelected;
}

function updateAuditFooterSummary() {
    const count = selectedAuditFiles.size;
    let totalBytes = 0;
    if (currentAuditReport && Array.isArray(currentAuditReport.items)) {
        for (const it of currentAuditReport.items) {
            if (selectedAuditFiles.has(it.full_path)) {
                totalBytes += (it.size || 0);
            }
        }
    }

    const sizeStr = window.TelegramAPI.formatBytes(totalBytes);
    if (auditSelectionSummary) {
        auditSelectionSummary.textContent = window.TeleVaultI18n
            ? window.TeleVaultI18n.t('audit.summary_selected', `${count} archivos seleccionados (${sizeStr})`, { count: count, size: sizeStr })
            : `${count} archivos seleccionados (${sizeStr})`;
    }

    if (btnConfirmAuditQueue) {
        btnConfirmAuditQueue.disabled = (count === 0);
    }
    if (btnConfirmAuditQueueText) {
        if (count > 0) {
            btnConfirmAuditQueueText.textContent = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('audit.btn_add_to_queue_count', `Añadir a la cola (${count})`, { count: count })
                : `Añadir a la cola (${count})`;
        } else {
            btnConfirmAuditQueueText.textContent = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('audit.btn_add_to_queue', 'Añadir a la cola')
                : 'Añadir a la cola';
        }
    }
}

function selectAllAuditItems(visibleOnly = true) {
    if (!currentAuditReport || !Array.isArray(currentAuditReport.items)) return;
    const query = (auditSearchQuery || '').toLowerCase().trim();
    const itemsToProcess = visibleOnly
        ? currentAuditReport.items.filter(it => {
            if (auditCurrentFilter === 'missing' && !isAuditMissing(it)) return false;
            if (auditCurrentFilter === 'uploaded' && it.status !== 'already_uploaded') return false;
            if (query) {
                const matchName = (it.filename || '').toLowerCase().includes(query);
                const matchRel = (it.relative_path || '').toLowerCase().includes(query);
                const matchTrans = (it.transformed_name || '').toLowerCase().includes(query);
                return matchName || matchRel || matchTrans;
            }
            return true;
        })
        : currentAuditReport.items;

    for (const it of itemsToProcess) {
        if (it.status !== 'already_uploaded' && !isAuditDoubtful(it)) {
            selectedAuditFiles.add(it.full_path);
        }
    }
    renderAuditTable();
}

function deselectAllAuditItems() {
    selectedAuditFiles.clear();
    renderAuditTable();
}

async function handleConfirmAuditQueue() {
    if (!currentAuditReport || !Array.isArray(currentAuditReport.items)) return;
    const selected = currentAuditReport.items.filter(it => selectedAuditFiles.has(it.full_path));
    if (selected.length === 0) return;

    const unassigned = selected.filter(it => !it.suggested_destination || !it.suggested_destination.category_id);
    if (unassigned.length > 0) {
        addLog(`Hay ${unassigned.length} archivo(s) seleccionados sin canal de destino asignado. Asígnales un canal antes de añadirlos.`, 'warning');
        return;
    }

    btnConfirmAuditQueue.disabled = true;
    const origText = btnConfirmAuditQueueText ? btnConfirmAuditQueueText.textContent : '';
    if (btnConfirmAuditQueueText) btnConfirmAuditQueueText.textContent = 'Añadiendo a la cola...';

    try {
        const payload = selected.map(it => ({
            full_path: it.full_path,
            categoryId: it.suggested_destination.category_id,
            categoryName: it.suggested_destination.category_name,
            topicId: it.suggested_destination.topic_id,
            topicName: it.suggested_destination.topic_name,
            transformedName: it.transformed_name || it.filename
        }));

        const res = await window.TelegramAPI.prepareAuditQueue(payload);
        const queueItems = (res && Array.isArray(res.queue_items)) ? res.queue_items : (Array.isArray(res) ? res : []);
        if (queueItems.length > 0) {
            let addedCount = 0;
            for (const item of queueItems) {
                const isAlreadyInQueue = filesToUpload.some(f =>
                    f.id === item.id ||
                    (f.fullPath && f.fullPath === item.fullPath && (!item.isPart || f.partIndex === item.partIndex)) ||
                    (f.rawItem && f.rawItem.fullPath === item.fullPath && (!item.isPart || f.partIndex === item.partIndex))
                );
                if (isAlreadyInQueue) continue;

                const displayName = item.isPart
                    ? `${item.name} (Parte ${item.partIndex}/${item.totalParts})`
                    : item.name;
                const destLabel = item.topicName ? `${item.categoryName} › ${item.topicName}` : item.categoryName;

                filesToUpload.push({
                    id: item.id,
                    fullPath: item.fullPath,
                    size: item.size || 0,
                    totalFileSize: item.totalFileSize || item.size || 0,
                    originalName: displayName,
                    transformedName: item.transformedName || displayName,
                    categoryId: item.categoryId,
                    categoryName: item.categoryName,
                    topicId: item.topicId,
                    topicName: item.topicName,
                    destinationLabel: destLabel,
                    status: 'Pendiente Subir',
                    isPart: item.isPart || false,
                    partIndex: item.partIndex,
                    totalParts: item.totalParts,
                    innerName: item.innerName || null,
                    rawItem: item,
                    isCustom: false,
                    percent: 0,
                    eta: null,
                    speed: null
                });
                addedCount++;
            }

            validateForm();
            renderTable();
            checkUploadButtonState();
            updateBadges();

            const logMsg = window.TeleVaultI18n
                ? window.TeleVaultI18n.t('audit.added_log', `Se han añadido ${addedCount} archivo(s) desde la auditoría a la cola de subidas.`, { count: addedCount })
                : `Se han añadido ${addedCount} archivo(s) desde la auditoría a la cola de subidas.`;
            addLog(logMsg, 'info');

            switchTab('uploads');
            closeAuditModal();
        } else {
            throw new Error((res && res.error) || 'Respuesta inválida del servidor');
        }
    } catch (err) {
        addLog(window.TeleVaultI18n ? window.TeleVaultI18n.t('audit.error_queue', err.message, { error: err.message }) : `Error al añadir archivos a la cola: ${err.message}`, 'error');
    } finally {
        btnConfirmAuditQueue.disabled = false;
        if (btnConfirmAuditQueueText) btnConfirmAuditQueueText.textContent = origText;
    }
}

// Eventos del Auditor
if (btnAuditFolder) btnAuditFolder.addEventListener('click', openAuditModal);
if (btnCloseAuditModal) btnCloseAuditModal.addEventListener('click', closeAuditModal);
if (btnCancelAuditModal) btnCancelAuditModal.addEventListener('click', closeAuditModal);
if (btnBrowseAuditFolder) btnBrowseAuditFolder.addEventListener('click', handleBrowseAuditFolder);
if (btnStartAuditScan) btnStartAuditScan.addEventListener('click', runAuditScan);
if (btnCancelAuditScan) {
    btnCancelAuditScan.addEventListener('click', async () => {
        btnCancelAuditScan.disabled = true;
        if (auditLoadingText) auditLoadingText.textContent = 'Cancelando análisis…';
        try {
            await window.TelegramAPI.cancelAuditScan();
        } catch (_) {}
    });
}

if (auditModal) {
    auditModal.addEventListener('click', (e) => {
        if (e.target === auditModal && !isAuditing) closeAuditModal();
    });
}

if (btnAuditFilterMissing) btnAuditFilterMissing.addEventListener('click', () => setAuditFilter('missing'));
if (btnAuditFilterAll) btnAuditFilterAll.addEventListener('click', () => setAuditFilter('all'));
if (btnAuditFilterUploaded) btnAuditFilterUploaded.addEventListener('click', () => setAuditFilter('uploaded'));

if (inputAuditSearch) {
    inputAuditSearch.addEventListener('input', window.TeleVaultPerf.debounce(() => {
        auditSearchQuery = inputAuditSearch.value;
        renderAuditTable();
    }, 150));
}

if (btnAuditSelectAll) {
    btnAuditSelectAll.addEventListener('click', () => selectAllAuditItems(true));
}
if (btnAuditDeselectAll) {
    btnAuditDeselectAll.addEventListener('click', deselectAllAuditItems);
}
if (checkAuditSelectAllHeader) {
    checkAuditSelectAllHeader.addEventListener('change', () => {
        if (checkAuditSelectAllHeader.checked) {
            selectAllAuditItems(true);
        } else {
            deselectAllAuditItems();
        }
    });
}

if (btnConfirmAuditQueue) {
    btnConfirmAuditQueue.addEventListener('click', handleConfirmAuditQueue);
}

window.addEventListener('televault:langchange', () => {
    if (currentAuditReport) {
        renderAuditReportNotices();
        renderAuditTable();
        updateAuditFooterSummary();
    }
});

