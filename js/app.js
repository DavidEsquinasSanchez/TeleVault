// js/app.js

// Helper i18n global para mensajes dinámicos (Fase 11)
window.tvT = function (key, fallback = '', params = null) {
    return window.TeleVaultI18n ? window.TeleVaultI18n.t(key, fallback, params) : fallback;
};
const tvT = window.tvT;

const LOG_MAX_LINES = 500;
window.addLog = function(msg, type = 'info') {
    const consoleEl = document.getElementById('logConsole');
    if (!consoleEl) return;
    // Pausa de autoscroll: solo seguir si el usuario ya estaba abajo.
    const stickToBottom = consoleEl.scrollHeight - consoleEl.scrollTop
        - consoleEl.clientHeight < 40;
    const time = new Date().toLocaleTimeString();
    const div = document.createElement('div');
    div.className = `log-msg-${type}`;
    div.textContent = `[${time}] ${msg}`;
    consoleEl.appendChild(div);
    while (consoleEl.children.length > LOG_MAX_LINES) {
        consoleEl.removeChild(consoleEl.firstChild);
    }
    if (stickToBottom) consoleEl.scrollTop = consoleEl.scrollHeight;
    if (type === 'error' || type === 'success') {
        const live = document.getElementById('ariaLiveRegion');
        if (live) live.textContent = msg;
    }
};

window.TeleVaultPerf = {
    debounce(fn, wait = 150) {
        let timer = null;
        return function (...args) {
            clearTimeout(timer);
            timer = setTimeout(() => fn.apply(this, args), wait);
        };
    },
    // Render por lotes para listas grandes sin bloquear el hilo principal.
    renderChunked(items, batchSize, renderItem, done) {
        let index = 0;
        const step = () => {
            const end = Math.min(index + batchSize, items.length);
            for (; index < end; index++) renderItem(items[index], index);
            if (index < items.length) {
                if (window.requestIdleCallback) requestIdleCallback(step, { timeout: 100 });
                else setTimeout(step, 0);
            } else if (done) done();
        };
        step();
    },
};

document.addEventListener('DOMContentLoaded', async () => {
    // --- Accesibilidad (Fase 9): focus trap en modales + restauración ---
    let lastFocusedBeforeModal = null;
    document.addEventListener('keydown', (e) => {
        const openModal = document.querySelector('.modal:not(.hidden)');
        if (!openModal) return;
        if (e.key === 'Tab') {
            const focusables = Array.from(openModal.querySelectorAll(
                'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'))
                .filter(el => !el.disabled && el.offsetParent !== null);
            if (!focusables.length) return;
            const first = focusables[0];
            const last = focusables[focusables.length - 1];
            if (e.shiftKey && document.activeElement === first) {
                e.preventDefault(); last.focus();
            } else if (!e.shiftKey && document.activeElement === last) {
                e.preventDefault(); first.focus();
            }
        }
    });
    const modalObserver = new MutationObserver((mutations) => {
        for (const m of mutations) {
            const el = m.target;
            if (!el.classList || !el.classList.contains('modal')) continue;
            if (!el.classList.contains('hidden')) {
                lastFocusedBeforeModal = document.activeElement;
                const first = el.querySelector('button, input, select, textarea');
                if (first) setTimeout(() => first.focus(), 50);
            } else if (lastFocusedBeforeModal && document.contains(lastFocusedBeforeModal)) {
                lastFocusedBeforeModal.focus();
                lastFocusedBeforeModal = null;
            }
        }
    });
    document.querySelectorAll('.modal').forEach(el =>
        modalObserver.observe(el, { attributes: true, attributeFilter: ['class'] }));

    // Tabs con flechas izquierda/derecha (patrón ARIA)
    const tabList = document.querySelector('[role="tablist"]');
    if (tabList) {
        tabList.addEventListener('keydown', (e) => {
            if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
            const tabs = Array.from(tabList.querySelectorAll('[role="tab"]'));
            const idx = tabs.indexOf(document.activeElement);
            if (idx < 0) return;
            e.preventDefault();
            const next = tabs[(idx + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
            next.focus();
            next.click();
        });
    }

    // ---------------------------------------------------------------- Ajustes
    const SMALL_FILE_BYTES = 100 * 1024 * 1024;   // hasta 100 MB: se pueden subir varios a la vez
    const SMALL_CONCURRENCY = 3;                  // subidas simultáneas de archivos pequeños
    const UPLOADABLE = ['Pendiente Subir', 'Error en subida', 'Subido Previamente', 'Cancelado'];
    const WORKING = ['Subiendo', 'Preparando', 'Enviando', 'Reintentando', 'Esperando', 'Cancelando'];
    const HEALTH_INTERVAL_MS = 10000;
    // Estados por código (Fase 8): traducir solo al pintar.
    const STATUS_CODE_LABELS = {
        pending: 'Pendiente', uploading: 'Subiendo', downloading: 'Descargando',
        copying: 'Copiando', completed: 'Completado', error: 'Error',
        paused: 'Pausado', cancelled: 'Cancelado',
    };
    function statusLabel(item) {
        if (item && item.status_code && STATUS_CODE_LABELS[item.status_code]) {
            return STATUS_CODE_LABELS[item.status_code];
        }
        return (item && item.status) || 'Pendiente';
    }

    // ----------------------------------------------------------------- Estado
    let telegramData = [];
    let sidebarSearchQuery = '';
    let filesToUpload = [];
    let fileToDeleteId = null;
    let currentSortColumn = 'transformedName';
    let currentSortAsc = true;
    let uploading = false;
    let cancelRequested = false;
    let isReorderMode = false;
    let draggedItem = null;
    const expandedTopics = new Set(); // temas desplegados en la barra lateral (clave: grupo:tema)
    const expandedChannels = new Set(); // canales expandidos (por defecto todos comprimidos)

    // ------------------------------------------------------------- Catálogo SVG
    const SVG = {
        sun: '<svg class="icon-svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>',
        moon: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>',
        chevronLeft: '<svg class="icon-svg" viewBox="0 0 24 24"><polyline points="15 18 9 12 15 6"/></svg>',
        chevronRight: '<svg class="icon-svg" viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"/></svg>',
        chevronUp: '<svg class="icon-svg" viewBox="0 0 24 24"><polyline points="18 15 12 9 6 15"/></svg>',
        chevronDown: '<svg class="icon-svg" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>',
        arrowUpDown: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="m3 16 4 4 4-4"/><path d="M7 20V4"/><path d="m21 8-4-4-4 4"/><path d="M17 4v16"/></svg>',
        saveDisk: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg>',
        pencil: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/></svg>',
        trash: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/></svg>',
        check: '<svg class="icon-svg" viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"/></svg>',
        cross: '<svg class="icon-svg" viewBox="0 0 24 24"><line x1="18" x2="6" y1="6" y2="18"/><line x1="6" x2="18" y1="6" y2="18"/></svg>',
        download: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>',
        square: '<svg class="icon-svg" viewBox="0 0 24 24"><rect width="14" height="14" x="5" y="5" rx="2"/></svg>',
        spinner: '<svg class="icon-svg icon-spin" viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>',
        eye: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>',
        eyeOff: '<svg class="icon-svg" viewBox="0 0 24 24"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/></svg>'
    };

    // --------------------------------------------------------------- Elementos
    const sidebar = document.getElementById('sidebar');
    const btnToggleSidebar = document.getElementById('btnToggleSidebar');
    const btnSidebarCollapse = document.getElementById('btnSidebarCollapse');
    const sidebarGroups = document.getElementById('sidebarGroups');
    const btnRefresh = document.getElementById('btnRefresh');
    const connDot = document.getElementById('connDot');
    const connText = document.getElementById('connText');
    const brandVersionPill = document.getElementById('brandVersionPill');
    const aboutVersionBadge = document.getElementById('aboutVersionBadge');
    const aboutMetaBadge = document.getElementById('aboutMetaBadge');

    const uploadForm = document.getElementById('uploadForm');
    const categoriaSelect = document.getElementById('categoria');
    const temasContainer = document.getElementById('temasContainer');
    const serieNuevaCheck = document.getElementById('serieNueva');
    const subcategoriaContainer = document.getElementById('subcategoriaContainer');
    const subcategoriaSelect = document.getElementById('subcategoria');
    const subcategoriaSearch = document.getElementById('subcategoriaSearch');
    const btnToggleSubcategoriaDropdown = document.getElementById('btnToggleSubcategoriaDropdown');
    const btnClearSubcategoriaSearch = document.getElementById('btnClearSubcategoriaSearch');
    const subcategoriaDropdown = document.getElementById('subcategoriaDropdown');
    const subcategoriaCombobox = document.getElementById('subcategoriaCombobox');
    let currentComboboxTopics = [];
    let comboboxActiveIndex = -1;

    const nuevaSerieContainer = document.getElementById('nuevaSerieContainer');
    const nombreSerieInput = document.getElementById('nombreSerie');
    const temporadaInput = document.getElementById('temporada');
    const totalTemporadasInput = document.getElementById('totalTemporadas');
    const btnSeleccionar = document.getElementById('btnSeleccionar');

    const btnCrearTema = document.getElementById('btnCrearTema');
    const btnSubir = document.getElementById('btnSubir');
    const btnReintentar = document.getElementById('btnReintentar');
    const btnCancelar = document.getElementById('btnCancelar');

    const filesTable = document.getElementById('filesTable');
    const filesTableBody = document.getElementById('filesTableBody');
    const thOriginal = document.getElementById('thOriginal');
    const thTransformado = document.getElementById('thTransformado');
    const thDestino = document.getElementById('thDestino');
    const thSize = document.getElementById('thSize');

    const logSection = document.getElementById('logSection');
    const logToggleTitle = document.getElementById('logToggleTitle');
    const btnClearLog = document.getElementById('btnClearLog');
    const logConsole = document.getElementById('logConsole');

    const deleteModal = document.getElementById('deleteModal');
    const btnConfirmDelete = document.getElementById('btnConfirmDelete');
    const btnCancelDelete = document.getElementById('btnCancelDelete');

    const btnClearAllUploads = document.getElementById('btnClearAllUploads');
    const deleteAllModal = document.getElementById('deleteAllModal');
    const btnConfirmDeleteAll = document.getElementById('btnConfirmDeleteAll');
    const btnCancelDeleteAll = document.getElementById('btnCancelDeleteAll');

    const btnClearCompletedUploads = document.getElementById('btnClearCompletedUploads');
    const deleteOkModal = document.getElementById('deleteOkModal');
    const btnConfirmDeleteOk = document.getElementById('btnConfirmDeleteOk');
    const btnCancelDeleteOk = document.getElementById('btnCancelDeleteOk');
    const helpText = document.getElementById('helpText');

    const downloadTopicModal = document.getElementById('downloadTopicModal');
    const downloadTopicModalText = document.getElementById('downloadTopicModalText');
    const btnConfirmDownloadTopic = document.getElementById('btnConfirmDownloadTopic');
    const btnCancelDownloadTopic = document.getElementById('btnCancelDownloadTopic');

    const uploadViewControls = document.getElementById('uploadViewControls');
    const downloadViewControls = document.getElementById('downloadViewControls');
    const btnCancelarDescarga = document.getElementById('btnCancelarDescarga');
    const btnReintentarDescarga = document.getElementById('btnReintentarDescarga');
    const btnDescargarContenido = document.getElementById('btnDescargarContenido');
    const tabUploads = document.getElementById('tabUploads');
    const tabDownloads = document.getElementById('tabDownloads');
    const tabCopies = document.getElementById('tabCopies');
    const uploadsWrapper = document.getElementById('uploadsWrapper');
    const downloadsWrapper = document.getElementById('downloadsWrapper');
    const copiesWrapper = document.getElementById('copiesWrapper');
    const badgeUploads = document.getElementById('badgeUploads');
    const badgeDownloads = document.getElementById('badgeDownloads');
    const badgeCopies = document.getElementById('badgeCopies');

    // Elementos de la Pestaña Copias
    const copyPickerBody = document.getElementById('copyPickerBody');
    const copyPickerSummary = document.getElementById('copyPickerSummary');
    const btnToggleCopyPicker = document.getElementById('btnToggleCopyPicker');
    const copySourceChannel = document.getElementById('copySourceChannel');
    const copySourceTopicContainer = document.getElementById('copySourceTopicContainer');
    const copySourceTopic = document.getElementById('copySourceTopic');
    const copySourceSearch = document.getElementById('copySourceSearch');
    const btnCopySelectVisible = document.getElementById('btnCopySelectVisible');
    const btnCopyUnselectAll = document.getElementById('btnCopyUnselectAll');
    const copySeasonPills = document.getElementById('copySeasonPills');
    const copySourceVideosBox = document.getElementById('copySourceVideosBox');
    const copyDestChannel = document.getElementById('copyDestChannel');
    const copyDestTopicContainer = document.getElementById('copyDestTopicContainer');
    const copyDestTopicCombobox = document.getElementById('copyDestTopicCombobox');
    const copyDestTopicSearch = document.getElementById('copyDestTopicSearch');
    const btnClearCopyDestTopicSearch = document.getElementById('btnClearCopyDestTopicSearch');
    const btnToggleCopyDestTopicDropdown = document.getElementById('btnToggleCopyDestTopicDropdown');
    const copyDestTopicDropdown = document.getElementById('copyDestTopicDropdown');
    const copyDestTopic = document.getElementById('copyDestTopic');
    const btnAddCopiesToQueue = document.getElementById('btnAddCopiesToQueue');
    const btnAddCopiesToQueueText = document.getElementById('btnAddCopiesToQueueText');
    const btnStartCopy = document.getElementById('btnStartCopy');
    const btnRetryCopy = document.getElementById('btnRetryCopy');
    const btnCancelCopy = document.getElementById('btnCancelCopy');
    const btnClearCompletedCopies = document.getElementById('btnClearCompletedCopies');
    const btnClearAllCopies = document.getElementById('btnClearAllCopies');
    const checkAllCopies = document.getElementById('checkAllCopies');
    const copiesTableBody = document.getElementById('copiesTableBody');
    const downloadsTable = document.getElementById('downloadsTable');
    const downloadsTableBody = document.getElementById('downloadsTableBody');
    const checkAllDownloads = document.getElementById('checkAllDownloads');
    const btnClearCompletedDownloads = document.getElementById('btnClearCompletedDownloads');
    const btnClearAllDownloads = document.getElementById('btnClearAllDownloads');
    const deleteDownloadModal = document.getElementById('deleteDownloadModal');
    const btnConfirmDeleteDownload = document.getElementById('btnConfirmDeleteDownload');
    const btnCancelDeleteDownload = document.getElementById('btnCancelDeleteDownload');
    const deleteAllDownloadsModal = document.getElementById('deleteAllDownloadsModal');
    const btnConfirmDeleteAllDownloads = document.getElementById('btnConfirmDeleteAllDownloads');
    const btnCancelDeleteAllDownloads = document.getElementById('btnCancelDeleteAllDownloads');
    const deleteOkDownloadsModal = document.getElementById('deleteOkDownloadsModal');
    const btnConfirmDeleteOkDownloads = document.getElementById('btnConfirmDeleteOkDownloads');
    const btnCancelDeleteOkDownloads = document.getElementById('btnCancelDeleteOkDownloads');
    let downloadToDeleteId = null;

    // Elementos de Gestión de Canales y Reordenación
    const btnReorderSidebar = document.getElementById('btnReorderSidebar');
    const btnResetSidebarOrder = document.getElementById('btnResetSidebarOrder');
    const btnRescanAll = document.getElementById('btnRescanAll');
    const btnManageChannels = document.getElementById('btnManageChannels');
    const channelsModal = document.getElementById('channelsModal');
    const btnCloseChannelsModal = document.getElementById('btnCloseChannelsModal');
    const btnModalRescanChannels = document.getElementById('btnModalRescanChannels');
    const inputNewChannel = document.getElementById('inputNewChannel');
    const btnSubmitAddChannel = document.getElementById('btnSubmitAddChannel');
    const modalBotName = document.getElementById('modalBotName');
    const channelAddFeedback = document.getElementById('channelAddFeedback');
    const channelsCount = document.getElementById('channelsCount');
    const btnRefreshChannelsList = document.getElementById('btnRefreshChannelsList');
    const channelsListContainer = document.getElementById('channelsListContainer');
    const deleteChannelModal = document.getElementById('deleteChannelModal');
    const deleteChannelModalText = document.getElementById('deleteChannelModalText');
    const btnConfirmDeleteChannel = document.getElementById('btnConfirmDeleteChannel');
    const btnCancelDeleteChannel = document.getElementById('btnCancelDeleteChannel');
    let channelToDelete = null;

    // Configuración del Bot y Sugerencias de Canales
    const btnConfigBot = document.getElementById('btnConfigBot');
    const headerBotUsername = document.getElementById('headerBotUsername');
    const botConfigModal = document.getElementById('botConfigModal');
    const btnCloseBotConfigModal = document.getElementById('btnCloseBotConfigModal');
    const inputBotToken = document.getElementById('inputBotToken');
    const btnToggleBotTokenVis = document.getElementById('btnToggleBotTokenVis');
    const inputApiId = document.getElementById('inputApiId');
    const inputApiHash = document.getElementById('inputApiHash');
    const botConfigFeedback = document.getElementById('botConfigFeedback');
    const btnSaveBotConfig = document.getElementById('btnSaveBotConfig');
    const btnCancelBotConfig = document.getElementById('btnCancelBotConfig');
    const btnUploadCloudBackup = document.getElementById('btnUploadCloudBackup');
    const btnRestoreCloudBackup = document.getElementById('btnRestoreCloudBackup');
    const btnGeneratePairingCode = document.getElementById('btnGeneratePairingCode');
    const btnResetOwner = document.getElementById('btnResetOwner');
    const pairingCodeBlock = document.getElementById('pairingCodeBlock');
    const channelSuggestionsDropdown = document.getElementById('channelSuggestionsDropdown');
    const btnDetectChannels = document.getElementById('btnDetectChannels');
    const btnToggleChannelHelp = document.getElementById('btnToggleChannelHelp');
    const channelHelpBlock = document.getElementById('channelHelpBlock');
    let knownChannelsList = [];
    let checkChannelDebounceTimer = null;
    let selectedChannelToVerify = null;

    const DOWNLOAD_LOCKED_MSG = tvT('dyn.download_locked', "Descarga en curso. Al finalizar se volverá a habilitar");
    function getDownloadLockedMsg() {
        return window.TeleVaultI18n
            ? window.TeleVaultI18n.t('downloads.locked_msg', tvT('dyn.download_locked', "Descarga en curso. Al finalizar se volverá a habilitar"))
            : tvT('dyn.download_locked', "Descarga en curso. Al finalizar se volverá a habilitar");
    }
    let isDownloading = false;
    let pendingTopicDownload = null;
    let downloadPollInterval = null;
    let downloadEventSource = null;
    let seenDownloadLogs = new Set();
    let currentTab = 'uploads';
    let downloadsList = [];
    let isCopying = false;
    let copyPollInterval = null;
    let copyEventSource = null;
    let seenCopyLogs = new Set();
    let copiesList = [];
    let copySourceVideos = [];
    let copySelectedSourceKeys = new Set();
    let copyActiveSeasonFilter = 'all';
    let copyDestComboboxTopics = [];
    let copyDestComboboxActiveIdx = -1;

    // --------------------------------------------------- Modo Claro / Oscuro
    const btnToggleTheme = document.getElementById('btnToggleTheme');

    function applyTheme(theme) {
        if (theme === 'light') {
            document.body.classList.add('light-theme');
            if (btnToggleTheme) {
                btnToggleTheme.innerHTML = SVG.sun;
                const title = window.TeleVaultI18n ? window.TeleVaultI18n.t('header.theme_dark', 'Cambiar a modo oscuro') : 'Cambiar a modo oscuro';
                btnToggleTheme.title = title;
                btnToggleTheme.setAttribute('aria-label', title);
            }
        } else {
            document.body.classList.remove('light-theme');
            if (btnToggleTheme) {
                btnToggleTheme.innerHTML = SVG.moon;
                const title = window.TeleVaultI18n ? window.TeleVaultI18n.t('header.theme_light', 'Cambiar a modo claro') : 'Cambiar a modo claro';
                btnToggleTheme.title = title;
                btnToggleTheme.setAttribute('aria-label', title);
            }
        }
    }

    function initTheme() {
        const savedTheme = localStorage.getItem('teleVaultTheme') || 'dark';
        applyTheme(savedTheme);

        if (btnToggleTheme) {
            btnToggleTheme.addEventListener('click', () => {
                const isLight = document.body.classList.contains('light-theme');
                const nextTheme = isLight ? 'dark' : 'light';
                localStorage.setItem('teleVaultTheme', nextTheme);
                applyTheme(nextTheme);
            });
        }
    }
    initTheme();

    // --------------------------------------------------- Internacionalización (i18n)
    const btnToggleLang = document.getElementById('btnToggleLang');
    const langCurrentText = document.getElementById('langCurrentText');

    function updateLangButtonText(lang) {
        if (langCurrentText) {
            langCurrentText.textContent = (lang || 'es').toUpperCase();
        }
        if (btnToggleLang && window.TeleVaultI18n) {
            const title = window.TeleVaultI18n.t('header.lang');
            btnToggleLang.setAttribute('title', title);
            btnToggleLang.setAttribute('aria-label', title);
        }
    }

    function initLanguage() {
        if (!window.TeleVaultI18n) return;

        updateLangButtonText(window.TeleVaultI18n.getLanguage());

        if (btnToggleLang) {
            btnToggleLang.addEventListener('click', () => {
                const nextLang = window.TeleVaultI18n.toggleLanguage();
                updateLangButtonText(nextLang);
            });
        }

        window.addEventListener('televault:langchange', (e) => {
            const lang = e.detail && e.detail.lang;
            updateLangButtonText(lang);
            renderCategoriaOptions();
            renderSidebar();
            renderTable();
            renderDownloadsTable();
            updateBadges();
            validateForm();
            checkUploadButtonState();
            checkDownloadButtonState();
            applyTheme(document.body.classList.contains('light-theme') ? 'light' : 'dark');
            if (lastHealthState && lastHealthState.key) {
                setConn(lastHealthState.state, lastHealthState.key, lastHealthState.fallback);
            }
        });
    }
    initLanguage();

    // --------------------------------------------------- Atajos de Teclado Accesibles
    function initKeyboardShortcuts() {
        window.addEventListener('keydown', (e) => {
            // Ignorar atajos si se está escribiendo en campos de texto editables
            const target = e.target;
            const isTyping = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);

            // Escape: cerrar el modal visible actual
            if (e.key === 'Escape') {
                const openModal = document.querySelector('.modal:not(.hidden)');
                if (openModal) {
                    openModal.classList.add('hidden');
                    e.preventDefault();
                    return;
                }
            }

            if (isTyping) return;

            // Alt + 1: Pestaña Subidas
            if (e.altKey && e.key === '1') {
                if (tabUploads) tabUploads.click();
                e.preventDefault();
            }
            // Alt + 2: Pestaña Descargas
            else if (e.altKey && e.key === '2') {
                if (tabDownloads) tabDownloads.click();
                e.preventDefault();
            }
            // Alt + 3: Pestaña Copias
            else if (e.altKey && e.key === '3') {
                if (tabCopies) tabCopies.click();
                e.preventDefault();
            }
            // Alt + T: Alternar tema claro / oscuro
            else if (e.altKey && (e.key === 't' || e.key === 'T')) {
                if (btnToggleTheme) btnToggleTheme.click();
                e.preventDefault();
            }
            // Alt + L: Alternar idioma
            else if (e.altKey && (e.key === 'l' || e.key === 'L')) {
                if (btnToggleLang) btnToggleLang.click();
                e.preventDefault();
            }
            // Alt + U / Ctrl + O: Abrir selector de archivos (btnSeleccionar)
            else if ((e.altKey && !e.ctrlKey && !e.metaKey && (e.key || '').toLowerCase() === 'u') ||
                     (e.ctrlKey && !e.altKey && !e.metaKey && (e.key || '').toLowerCase() === 'o')) {
                if (currentTab === 'uploads' && btnSeleccionar && !btnSeleccionar.disabled) {
                    e.preventDefault();
                    btnSeleccionar.click();
                }
            }
        });
    }
    initKeyboardShortcuts();

    // --------------------------------------------------- Menú lateral colapsable y redimensionable
    const sidebarResizer = document.getElementById('sidebarResizer');
    let isResizingSidebar = false;

    function applySidebarWidth(w) {
        if (!sidebar) return;
        const maxAvail = Math.min(800, window.innerWidth - 360);
        const clamped = Math.max(220, Math.min(w, maxAvail));
        sidebar.style.width = clamped + 'px';
        sidebar.style.minWidth = clamped + 'px';
    }

    function initSidebar() {
        const savedWidth = parseInt(localStorage.getItem('teleVaultSidebarWidth'), 10);
        if (savedWidth && !isNaN(savedWidth) && savedWidth >= 220) {
            applySidebarWidth(savedWidth);
        }

        if (!sidebarResizer) return;

        sidebarResizer.addEventListener('mousedown', (e) => {
            if (sidebar.classList.contains('collapsed')) return;
            isResizingSidebar = true;
            document.body.classList.add('resizing-sidebar');
            sidebarResizer.classList.add('is-resizing');
            sidebar.classList.add('no-transition');
            const startX = e.clientX;
            const startWidth = sidebar.getBoundingClientRect().width;

            function onMouseMove(ev) {
                if (!isResizingSidebar) return;
                const deltaX = ev.clientX - startX;
                applySidebarWidth(startWidth + deltaX);
            }

            function onMouseUp() {
                if (!isResizingSidebar) return;
                isResizingSidebar = false;
                document.body.classList.remove('resizing-sidebar');
                sidebarResizer.classList.remove('is-resizing');
                sidebar.classList.remove('no-transition');
                window.removeEventListener('mousemove', onMouseMove);
                window.removeEventListener('mouseup', onMouseUp);

                const finalWidth = Math.round(sidebar.getBoundingClientRect().width);
                localStorage.setItem('teleVaultSidebarWidth', finalWidth);
            }

            window.addEventListener('mousemove', onMouseMove);
            window.addEventListener('mouseup', onMouseUp);
            e.preventDefault();
        });
    }

    function toggleSidebar() {
        if (!sidebar) return;
        const isCollapsed = sidebar.classList.toggle('collapsed');
        // Sidebar colapsado fuera del orden de tabulación (inert si existe)
        if ('inert' in sidebar) sidebar.inert = isCollapsed;
        sidebar.setAttribute('aria-hidden', String(isCollapsed));
        if (btnToggleSidebar) {
            btnToggleSidebar.innerHTML = isCollapsed ? SVG.chevronRight : SVG.chevronLeft;
            const expTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.expand_title', 'Descomprimir menú lateral') : 'Descomprimir menú lateral';
            const colTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('sidebar.collapse_title', 'Comprimir menú lateral') : 'Comprimir menú lateral';
            btnToggleSidebar.title = isCollapsed ? expTitle : colTitle;
        }
        if (!isCollapsed) {
            const savedWidth = parseInt(localStorage.getItem('teleVaultSidebarWidth'), 10) || 280;
            applySidebarWidth(savedWidth);
        }
    }

    if (btnToggleSidebar) btnToggleSidebar.addEventListener('click', toggleSidebar);
    if (btnSidebarCollapse) btnSidebarCollapse.addEventListener('click', toggleSidebar);
    initSidebar();

    // --------------------------------------------- Log de Actividad colapsable
    if (logToggleTitle && logSection) {
        logToggleTitle.addEventListener('click', () => {
            logSection.classList.toggle('collapsed');
        });
    }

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
            let episode = parseInt(matchX[3], 10);
            const epStr = String(matchX[3]);
            const sStr = String(season);
            if (epStr.length === sStr.length + 2 && epStr.startsWith(sStr)) {
                episode = parseInt(epStr.slice(sStr.length), 10);
            }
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
            let episode = parseInt(matchSE[3], 10);
            const epStr = String(matchSE[3]);
            const sStr = String(season);
            if (epStr.length === sStr.length + 2 && epStr.startsWith(sStr)) {
                episode = parseInt(epStr.slice(sStr.length), 10);
            }
            return {
                series: series.toLowerCase(),
                season: season,
                episode: episode,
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

        if (a.series && b.series && a.series === b.series) {
            if (a.isEpisode && b.isEpisode) {
                if (a.season !== b.season) return a.season - b.season;
                if (a.episode !== b.episode) return a.episode - b.episode;
            }
            if (a.part !== b.part) return a.part - b.part;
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
        return filename.replace(/\.\d{3,4}$/, '');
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

        // Contar partes binarias y calcular tamaño en bytes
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
            const partInfo = partsCount > 1 ? ` (${partsCount} partes binarias)` : '';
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
                    ? window.TeleVaultI18n.t('downloads.parts_tooltip', `Archivo fraccionado en ${item.parts} partes binarias en Telegram`, { count: item.parts })
                    : `Archivo fraccionado en ${item.parts} partes binarias en Telegram`;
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
                const mergingText = window.TeleVaultI18n ? window.TeleVaultI18n.t('status.merging', 'Uniendo partes binarias...') : status;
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
        const extMatch = cleanSource.match(/(\.(?:mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|mpg|mpeg))(?:\.\d{3,4})?$/i);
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
            copySourceVideos = (res && Array.isArray(res.videos)) ? res.videos : [];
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
            const num = parseInt(matchWord[1], 10);
            if (seasonHint && num >= 100 && num <= 9999) {
                const numStr = String(num);
                const seasonStr = String(seasonHint);
                if (numStr.startsWith(seasonStr) && numStr.length === seasonStr.length + 2) {
                    return parseInt(numStr.slice(seasonStr.length), 10);
                }
            }
            return num;
        }

        // 5. Numeración absoluta con cero inicial: "Keroro 002 - titulo"
        // 0xx nunca es concatenación de temporada (no hay temporada 0),
        // así que 001-099 es el episodio absoluto 1-99.
        const matchAbsoluteZero = filename.match(/(?:^|[^0-9a-z])0(\d{2})(?:[^0-9a-z]|$)/i);
        if (matchAbsoluteZero && parseInt(matchAbsoluteZero[1], 10) > 0) {
            return parseInt(matchAbsoluteZero[1], 10);
        }

        // 6. Número de 3 dígitos con prefijo de temporada conocido en guion, corchete o espacio
        // Ej: " - 401", "_401", "[401]", " 401 "
        if (seasonHint && seasonHint > 0) {
            const seasonStr = String(seasonHint);
            const regexSeasonConcat = new RegExp('(?:^|[^0-9a-z])' + seasonStr + '(\\d{2})(?:[^0-9a-z]|$)', 'i');
            const matchSeasonConcat = filename.match(regexSeasonConcat);
            if (matchSeasonConcat) {
                const candidate = parseInt(seasonStr + matchSeasonConcat[1], 10);
                const isResolution = (candidate === 720 || candidate === 1080 || candidate === 2160);
                // Episodio 00 no existe: "100" en T1 es absoluto 100.
                if (!isResolution && parseInt(matchSeasonConcat[1], 10) > 0) {
                    return parseInt(matchSeasonConcat[1], 10);
                }
            }
        }

        // 7. Concatenación genérica de 3 dígitos si no hay seasonHint: e.g. Cap.104
        const regexGenericCapConcat = /[Cc]ap\.?\s*\d(\d{2})(?:[^0-9a-z]|$)/i;
        const matchGenericCap = filename.match(regexGenericCapConcat);
        if (matchGenericCap) return parseInt(matchGenericCap[1], 10);

        // 8. Numeración absoluta de 3 dígitos que NO empieza por la
        // temporada destino: "Keroro 230" en Temporada 1 -> episodio 230.
        // Si empieza por la temporada (101 en T1, 401 en T4) manda la
        // concatenación del paso 6 (101 -> 01), por compatibilidad.
        // Se saltan resoluciones (360/480/720) y se sigue buscando.
        if (seasonHint && seasonHint > 0) {
            const seasonStr = String(seasonHint);
            for (const m of filename.matchAll(/(?:^|[^0-9a-z])(\d{3})(?:[^0-9a-z]|$)/gi)) {
                const candidate = parseInt(m[1], 10);
                if (candidate === 360 || candidate === 480 || candidate === 720) continue;
                if (m[1].startsWith(seasonStr)
                        && parseInt(m[1].slice(seasonStr.length), 10) > 0) continue;
                return candidate;
            }
        }

        // 9. - 01 o _01 o [01] o - 101
        const regexGuion = /(?:-\s*|_\s*|\[\s*)(\d{1,3})(?:\s*-|\s*_|\s*\]|\.|\s*$)/i;
        const matchGuion = filename.match(regexGuion);
        if (matchGuion) {
            const num = parseInt(matchGuion[1], 10);
            if (seasonHint && num >= 100 && num <= 9999) {
                const numStr = String(num);
                const seasonStr = String(seasonHint);
                if (numStr.startsWith(seasonStr) && numStr.length === seasonStr.length + 2) {
                    return parseInt(numStr.slice(seasonStr.length), 10);
                }
            }
            return num;
        }

        // 10. Cualquier número suelto de 1 o 2 dígitos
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

    function getTransformedName(item, categoryId, topicId = null) {
        const grupo = telegramData.find(g => g.id === categoryId);
        const hasTopics = grupo && grupo.tieneTemas;
        const nameWithoutExt = item.originalBase || (item.name ? item.name.substring(0, item.name.lastIndexOf('.')) : '') || item.name || '';

        if (item.isPart) {
            const partStr = item.partIndex.toString().padStart(3, '0');
            if (hasTopics) {
                // Serie fraccionada (> 2000 MB): "Agatha y Lola 2x20.mp4.001"
                const baseCode = getSeriesBaseCode(item.name || nameWithoutExt, categoryId, topicId);
                return `${baseCode}.mp4.${partStr}`;
            } else {
                // Película fraccionada (> 2000 MB): "NombrePelicula.mp4.001"
                return `${nameWithoutExt}.mp4.${partStr}`;
            }
        } else {
            if (hasTopics) {
                // Serie normal: "Agatha y Lola 1x01.mp4"
                const baseCode = getSeriesBaseCode(nameWithoutExt, categoryId, topicId);
                return `${baseCode}.mp4`;
            } else {
                // Película normal: "NombrePelicula.mp4"
                return `${nameWithoutExt}.mp4`;
            }
        }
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
                const cmp = naturalCompare(a.originalName, b.originalName);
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
                    ? window.TeleVaultI18n.t('uploads.split_badge_tooltip', `Archivo original de ${totalFormatted}. Dividido automáticamente en ${fileObj.totalParts} partes binarias para cumplir con el límite de Telegram (2 GB).`, { size: totalFormatted, parts: fileObj.totalParts })
                    : `Archivo original de ${totalFormatted}. Dividido automáticamente en ${fileObj.totalParts} partes binarias para cumplir con el límite de Telegram (2 GB).`;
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

    // -------------------------------------------------- Gestión de Canales
    async function openChannelsModal(focusInput = false) {
        if (!channelsModal) return;
        channelsModal.classList.remove('hidden');
        if (channelAddFeedback) {
            channelAddFeedback.className = 'channel-feedback hidden';
            channelAddFeedback.textContent = '';
        }
        if (inputNewChannel) inputNewChannel.value = '';
        if (btnSubmitAddChannel) {
            btnSubmitAddChannel.disabled = true;
            btnSubmitAddChannel.title = 'Introduce un canal válido donde el bot sea Administrador';
        }
        if (channelSuggestionsDropdown) {
            channelSuggestionsDropdown.classList.add('hidden');
            channelSuggestionsDropdown.innerHTML = '';
        }
        // Por defecto la ayuda inicia oculta y el botón inactivo
        if (channelHelpBlock) channelHelpBlock.classList.add('hidden');
        if (btnToggleChannelHelp) btnToggleChannelHelp.classList.remove('active');

        try {
            const res = await window.TelegramAPI.getKnownChannels();
            knownChannelsList = res.channels || [];
        } catch (e) {
            knownChannelsList = [];
        }
        loadChannelsManager();
        if (focusInput && inputNewChannel) {
            setTimeout(() => inputNewChannel.focus(), 100);
        }
    }

    function closeChannelsModal() {
        if (!channelsModal) return;
        channelsModal.classList.add('hidden');
        if (channelSuggestionsDropdown) channelSuggestionsDropdown.classList.add('hidden');
        if (channelHelpBlock) channelHelpBlock.classList.add('hidden');
        if (btnToggleChannelHelp) btnToggleChannelHelp.classList.remove('active');
    }

    function renderSuggestionsList(items, headerTitle = 'Canales sugeridos', filterQuery = '') {
        if (!channelSuggestionsDropdown) return;
        if (!items || items.length === 0) {
            channelSuggestionsDropdown.classList.add('hidden');
            channelSuggestionsDropdown.innerHTML = '';
            return;
        }

        channelSuggestionsDropdown.innerHTML = '';

        // Encabezado con título y botón de cerrar
        const header = document.createElement('div');
        header.className = 'channel-suggestions-header';

        const titleEl = document.createElement('span');
        titleEl.textContent = headerTitle;

        const btnClose = document.createElement('button');
        btnClose.type = 'button';
        btnClose.className = 'btn-close-suggestions';
        btnClose.title = 'Cerrar sugerencias';
        btnClose.textContent = '✕';
        btnClose.addEventListener('click', (e) => {
            e.stopPropagation();
            channelSuggestionsDropdown.classList.add('hidden');
        });

        header.append(titleEl, btnClose);
        channelSuggestionsDropdown.appendChild(header);

        // Lista de sugerencias
        items.slice(0, 8).forEach(c => {
            const item = document.createElement('div');
            item.className = 'channel-suggestion-item';

            const left = document.createElement('div');
            left.className = 'suggestion-left';

            const icon = document.createElement('span');
            icon.className = 'suggestion-icon';
            icon.textContent = c.forum ? '📂' : '📢';

            const text = document.createElement('div');
            text.className = 'suggestion-text';

            const titleSpan = document.createElement('span');
            titleSpan.className = 'suggestion-title';

            if (filterQuery) {
                appendHighlightedText(titleSpan, c.title || String(c.id), [filterQuery]);
            } else {
                titleSpan.textContent = c.title || String(c.id);
            }

            const idSpan = document.createElement('span');
            idSpan.className = 'suggestion-id';
            idSpan.textContent = `ID: ${c.id}`;

            text.append(titleSpan, idSpan);
            left.append(icon, text);

            const badge = document.createElement('span');
            if (c.is_added) {
                badge.className = 'suggestion-badge registered';
                badge.textContent = c.visible ? '✔ Registrado' : '👁️‍🗨️ Oculto';
            } else if (c.is_admin) {
                badge.className = 'suggestion-badge detected';
                badge.textContent = tvT('dyn.click_add','✨ Clic para añadir');
            } else {
                badge.className = 'suggestion-badge cached';
                badge.textContent = 'Disponible';
            }

            item.append(left, badge);

            item.addEventListener('click', (e) => {
                e.preventDefault();
                selectChannelSuggestion(c);
            });

            channelSuggestionsDropdown.appendChild(item);
        });

        channelSuggestionsDropdown.classList.remove('hidden');
    }

    function renderChannelSuggestions(filterText) {
        const q = (filterText || '').toLowerCase().trim();
        if (!q) {
            if (channelSuggestionsDropdown) channelSuggestionsDropdown.classList.add('hidden');
            return;
        }
        const matches = knownChannelsList.filter(c =>
            (c.title && c.title.toLowerCase().includes(q)) || String(c.id).includes(q)
        );
        if (matches.length > 0) {
            renderSuggestionsList(matches, `Canales sugeridos (${matches.length})`, q);
        } else if (channelSuggestionsDropdown) {
            channelSuggestionsDropdown.textContent = '';
            const header = document.createElement('div');
            header.className = 'channel-suggestions-header';
            const headerTitle = document.createElement('span');
            headerTitle.textContent = tvT('dyn.search','Búsqueda');
            const closeBtn = document.createElement('button');
            closeBtn.type = 'button';
            closeBtn.className = 'btn-close-suggestions';
            closeBtn.title = 'Cerrar';
            closeBtn.textContent = '✕';
            closeBtn.onclick = () => channelSuggestionsDropdown.classList.add('hidden');
            header.append(headerTitle, closeBtn);
            const empty = document.createElement('div');
            empty.className = 'suggestion-empty';
            empty.textContent = `No se encontraron canales guardados que coincidan con "${filterText.trim()}". Si es un canal privado, pulsa "Detectar canales del bot" o pega el enlace del mensaje.`;
            channelSuggestionsDropdown.append(header, empty);
            channelSuggestionsDropdown.classList.remove('hidden');
        }
    }

    function selectChannelSuggestion(c) {
        if (!inputNewChannel) return;
        selectedChannelToVerify = c;
        inputNewChannel.value = c.title || c.id;
        inputNewChannel.dataset.channelId = String(c.id);
        if (channelSuggestionsDropdown) channelSuggestionsDropdown.classList.add('hidden');

        if (c.is_added) {
            showChannelFeedback(`El canal "${c.title}" ya está registrado en tu lista inferior.`, 'info');
            if (btnSubmitAddChannel) {
                btnSubmitAddChannel.disabled = true;
                btnSubmitAddChannel.title = 'Este canal ya está registrado';
            }
        } else {
            verifyChannelAdmin(c.id);
        }
    }

    async function verifyChannelAdmin(channelInput) {
        if (!channelInput || !btnSubmitAddChannel) return;
        btnSubmitAddChannel.disabled = true;
        showChannelFeedback('Comprobando permisos del bot en Telegram...', 'info');

        try {
            const res = await window.TelegramAPI.checkChannel(channelInput);
            if (res.is_admin) {
                btnSubmitAddChannel.disabled = false;
                btnSubmitAddChannel.title = 'Añadir canal';
                const botName = res.bot_username ? `@${res.bot_username}` : 'el bot';
                showChannelFeedback(`✔ Canal verificado: el bot ${botName} es Administrador.`, 'success');
            } else {
                btnSubmitAddChannel.disabled = true;
                btnSubmitAddChannel.title = 'El bot no es Administrador';
                const botName = res.bot_username ? `@${res.bot_username}` : 'el bot';
                const errMsg = res.error || `El canal elegido no tiene al bot (${botName}) añadido como Administrador.`;
                showChannelFeedback(errMsg, 'error');
            }
        } catch (err) {
            btnSubmitAddChannel.disabled = true;
            showChannelFeedback(err.message || 'No se pudo verificar el canal', 'error');
        }
    }

    async function loadChannelsManager() {
        if (!channelsListContainer) return;
        setEmptyMessage(channelsListContainer, 'Cargando canales...', '', 'text-align:center; padding:15px; color:var(--text-muted);');
        try {
            const data = await window.TelegramAPI.getChannels(true);
            if (modalBotName && data.bot) {
                modalBotName.textContent = `@${data.bot}`;
            }
            const channels = (data.channels || []).slice().sort((a, b) => naturalCompare(a.title || '', b.title || ''));
            if (channelsCount) channelsCount.textContent = channels.length;

            if (channels.length === 0) {
                setEmptyMessage(channelsListContainer, 'No tienes ningún canal registrado todavía.', '', 'text-align:center; padding:20px; color:var(--text-muted);');
                return;
            }

            channelsListContainer.innerHTML = '';
            channels.forEach(ch => {
                const card = document.createElement('div');
                card.className = `channel-card ${!ch.visible ? 'channel-hidden' : ''}`;

                const left = document.createElement('div');
                left.className = 'channel-card-left';

                const icon = document.createElement('span');
                icon.className = 'channel-card-icon';
                icon.textContent = ch.forum ? '📂' : '📢';

                const info = document.createElement('div');
                info.className = 'channel-card-info';

                const titleRow = document.createElement('div');
                titleRow.className = 'channel-card-title-row';

                const titleSpan = document.createElement('span');
                titleSpan.className = 'channel-card-title';
                titleSpan.textContent = ch.title;
                titleSpan.title = ch.title;

                const badge = document.createElement('span');
                badge.className = 'channel-card-badge';
                badge.textContent = ch.forum ? 'Foro / Temas' : 'Canal Normal';

                titleRow.append(titleSpan, badge);

                const meta = document.createElement('span');
                meta.className = 'channel-card-meta';
                meta.textContent = `ID: ${ch.id}`;

                info.append(titleRow, meta);
                left.append(icon, info);

                const actions = document.createElement('div');
                actions.className = 'channel-card-actions';

                // Botón Visibilidad (Toggle)
                const btnToggle = document.createElement('button');
                btnToggle.type = 'button';
                btnToggle.className = `btn-channel-toggle ${ch.visible ? 'active' : ''}`;
                const hideTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.channels.hide_title', 'Haz clic para ocultar de la aplicación') : 'Haz clic para ocultar de la aplicación';
                const showTitle = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.channels.show_title', 'Haz clic para mostrar en la aplicación') : 'Haz clic para mostrar en la aplicación';
                const visibleLabel = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.channels.visible_label', 'Visible') : 'Visible';
                const hiddenLabel = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.channels.hidden_label', 'Oculto') : 'Oculto';
                btnToggle.title = ch.visible ? hideTitle : showTitle;
                btnToggle.innerHTML = ch.visible ? `${SVG.eye} <span>${escapeHtml(visibleLabel)}</span>` : `${SVG.eyeOff} <span>${escapeHtml(hiddenLabel)}</span>`;
                btnToggle.addEventListener('click', async () => {
                    btnToggle.disabled = true;
                    try {
                        await window.TelegramAPI.toggleChannel(ch.id);
                        await loadChannelsManager();
                        await refreshSidebar();
                    } catch (err) {
                        alert(`Error al cambiar visibilidad: ${err.message}`);
                    }
                });

                // Botón Eliminar
                const btnDelete = document.createElement('button');
                btnDelete.type = 'button';
                btnDelete.className = 'btn-channel-delete btn-delete-row-icon';
                btnDelete.title = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.channels.delete_title', 'Eliminar este canal') : 'Eliminar este canal';
                btnDelete.innerHTML = SVG.trash;
                btnDelete.addEventListener('click', () => {
                    channelToDelete = ch;
                    if (deleteChannelModalText) {
                        deleteChannelModalText.textContent = `¿Estás seguro de que deseas eliminar el canal "${ch.title}"?`;
                    }
                    if (deleteChannelModal) deleteChannelModal.classList.remove('hidden');
                });

                actions.append(btnToggle, btnDelete);
                card.append(left, actions);
                channelsListContainer.appendChild(card);
            });
        } catch (error) {
            setEmptyMessage(channelsListContainer, `Error al cargar: ${error.message}`, '', 'text-align:center; padding:15px; color:var(--error);');
        }
    }

    async function handleAddChannel() {
        if (!inputNewChannel || !btnSubmitAddChannel || btnSubmitAddChannel.disabled) return;
        
        // Priorizar el ID verificado del canal si proviene de una sugerencia/detección
        const verifiedId = inputNewChannel.dataset.channelId || (selectedChannelToVerify ? String(selectedChannelToVerify.id) : null);
        const val = (verifiedId || inputNewChannel.value).trim();
        
        if (!val) {
            showChannelFeedback('Introduce un enlace (t.me/+...), @usuario o ID', 'error');
            return;
        }

        btnSubmitAddChannel.disabled = true;
        inputNewChannel.disabled = true;
        showChannelFeedback('Verificando y guardando canal en Telegram...', 'info');

        try {
            const res = await window.TelegramAPI.addChannel(val);
            if (res.ok) {
                showChannelFeedback(res.message || 'Canal añadido con éxito', 'success');
                inputNewChannel.value = '';
                delete inputNewChannel.dataset.channelId;
                selectedChannelToVerify = null;
                if (channelSuggestionsDropdown) channelSuggestionsDropdown.classList.add('hidden');
                await loadChannelsManager();
                await refreshSidebar();
            } else {
                showChannelFeedback(res.message || 'No se pudo añadir el canal', 'error');
            }
        } catch (err) {
            showChannelFeedback(err.message || 'Error al conectar con el canal', 'error');
        } finally {
            btnSubmitAddChannel.disabled = false;
            inputNewChannel.disabled = false;
        }
    }

    function showChannelFeedback(msg, type) {
        if (!channelAddFeedback) return;
        channelAddFeedback.className = `channel-feedback ${type}`;
        channelAddFeedback.textContent = msg;
        channelAddFeedback.classList.remove('hidden');
    }

    // -------------------------------------------------- Configuración del Bot
    function openBotConfigModal() {
        if (!botConfigModal) return;
        botConfigModal.classList.remove('hidden');
        if (botConfigFeedback) {
            botConfigFeedback.className = 'channel-feedback hidden';
            botConfigFeedback.textContent = '';
        }
        loadBotConfigData();
    }

    function closeBotConfigModal() {
        if (!botConfigModal) return;
        botConfigModal.classList.add('hidden');
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    // --- Helpers anti-XSS: datos externos siempre como texto, nunca innerHTML ---
    function appendHighlightedText(el, text, terms) {
        const value = String(text ?? '');
        const cleanTerms = (Array.isArray(terms) ? terms : [terms]).filter(Boolean);
        if (!cleanTerms.length) { el.textContent = value; return; }
        const pattern = cleanTerms.map(t => String(t).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
        const regex = new RegExp(`(${pattern})`, 'gi');
        value.split(regex).forEach(part => {
            if (!part) return;
            if (cleanTerms.some(t => part.toLowerCase() === String(t).toLowerCase())) {
                const mark = document.createElement('mark');
                mark.textContent = part;
                el.appendChild(mark);
            } else {
                el.appendChild(document.createTextNode(part));
            }
        });
    }

    function setStatusSpan(cell, className, text, title) {
        cell.textContent = '';
        const span = document.createElement('span');
        if (className) span.className = className;
        span.textContent = text;
        if (title) span.title = title;
        cell.appendChild(span);
        return span;
    }

    function setSelectPlaceholder(select, text) {
        select.textContent = '';
        const opt = document.createElement('option');
        opt.value = '';
        opt.textContent = text;
        select.appendChild(opt);
    }

    function setEmptyMessage(el, text, className, styleText) {
        el.textContent = '';
        const div = document.createElement('div');
        if (className) div.className = className;
        if (styleText) div.style.cssText = styleText;
        div.textContent = text;
        el.appendChild(div);
        return div;
    }

    async function loadBotConfigData() {
        try {
            const cfg = await window.TelegramAPI.getBotConfig();
            if (inputBotToken && cfg.token_preview) {
                inputBotToken.placeholder = `Token actual: ${cfg.token_preview}`;
            }
            if (inputApiId && cfg.api_id) {
                inputApiId.value = cfg.api_id;
            }
        } catch (e) {
            // Ignorar
        }
        await renderCloudSyncStatus();
    }

    async function renderCloudSyncStatus() {
        const block = document.getElementById('cloudSyncStatusBlock');
        if (!block) return;
        const t = (k, def) => window.TeleVaultI18n ? window.TeleVaultI18n.t(k, def) : def;

        try {
            const status = await window.TelegramAPI.getCloudCacheStatus();
            block.textContent = '';

            if (!status.bot_configured) {
                setEmptyMessage(block, t('modals.bot.step1', 'Configura y conecta tu bot primero para activar la sincronización en la nube.'), '', 'color: var(--text-muted);');
                if (btnUploadCloudBackup) btnUploadCloudBackup.disabled = true;
                if (btnRestoreCloudBackup) btnRestoreCloudBackup.disabled = true;
                if (btnGeneratePairingCode) btnGeneratePairingCode.disabled = true;
                if (btnResetOwner) btnResetOwner.disabled = true;
                return;
            }

            const linked = Boolean(status.linked);
            if (btnUploadCloudBackup) btnUploadCloudBackup.disabled = !linked;
            if (btnRestoreCloudBackup) btnRestoreCloudBackup.disabled = !linked;
            if (btnGeneratePairingCode) btnGeneratePairingCode.disabled = linked;
            if (btnResetOwner) btnResetOwner.disabled = !linked;

            const head = document.createElement('div');
            head.style.cssText = linked
                ? 'color: #34d399; font-weight: 600; display: flex; align-items: center; gap: 6px;'
                : 'color: #f59e0b; font-weight: 600; display: flex; align-items: center; gap: 6px;';
            const dot = document.createElement('span');
            dot.textContent = linked ? '🟢' : '🟡';
            const headText = document.createElement('span');
            if (linked) {
                const ownerName = status.owner_username ? `@${status.owner_username}` : (status.owner_first_name || `ID ${status.owner_chat_id}`);
                headText.textContent = `${t('modals.bot.cloud_linked', 'Chat privado vinculado.')} (${ownerName})`;
            } else {
                headText.textContent = t('modals.bot.cloud_not_linked', 'Chat privado no vinculado todavía.');
            }
            head.append(dot, headText);
            block.appendChild(head);

            if (linked) {
                const sizeFmt = window.TelegramAPI.formatBytes ? window.TelegramAPI.formatBytes(status.local_cache_size) : `${status.local_cache_size} bytes`;
                const meta = document.createElement('div');
                meta.className = 'cloud-sync-meta';
                const rows = [
                    [t('modals.bot.cloud_last_backup', 'Última copia en la nube:'), status.last_backup_time || 'Aún no subida'],
                    [t('modals.bot.cloud_local_cache', 'Caché local:'), `${status.channels_count} canales · ${status.videos_count} vídeos (${sizeFmt})`],
                ];
                rows.forEach(([label, value]) => {
                    const item = document.createElement('div');
                    item.className = 'cloud-sync-meta-item';
                    const labelEl = document.createElement('span');
                    labelEl.textContent = label;
                    const valueEl = document.createElement('strong');
                    valueEl.style.color = 'var(--text-main)';
                    valueEl.textContent = value;
                    item.append(labelEl, valueEl);
                    meta.appendChild(item);
                });
                block.appendChild(meta);
            } else {
                const botUser = status.bot_username || 'tu_bot';
                const desc = document.createElement('div');
                desc.style.cssText = 'color: var(--text-muted); font-size: 0.78rem;';
                desc.textContent = t('modals.bot.cloud_instructions', 'Para vincular tu chat: pulsa "Generar código de emparejamiento" y envía /pair <código> a tu bot en Telegram. El código caduca en 10 minutos y solo sirve una vez.');
                const link = document.createElement('a');
                link.href = `https://t.me/${encodeURIComponent(botUser)}`;
                link.target = '_blank';
                link.rel = 'noopener noreferrer';
                link.className = 'btn-bot-link';
                const linkIcon = document.createElement('span');
                linkIcon.textContent = '💬';
                const linkText = document.createElement('span');
                linkText.textContent = `${t('modals.bot.btn_open_bot_chat', 'Abrir chat con el bot en Telegram')} (@${botUser})`;
                link.append(linkIcon, linkText);
                block.append(desc, link);
            }
        } catch (e) {
            setEmptyMessage(block, `Error al consultar estado de la nube: ${e.message}`, '', 'color: #f87171;');
        }
    }

    async function saveBotConfigHandler() {
        if (!inputBotToken || !btnSaveBotConfig) return;
        const token = inputBotToken.value.trim();
        if (!token) {
            showBotFeedback('Debes introducir el Token del Bot proporcionado por @BotFather', 'error');
            return;
        }

        btnSaveBotConfig.disabled = true;
        showBotFeedback('Conectando con Telegram y verificando bot...', 'info');

        try {
            const apiId = inputApiId ? inputApiId.value.trim() : null;
            const apiHash = inputApiHash ? inputApiHash.value.trim() : null;
            const res = await window.TelegramAPI.setBotConfig(token, apiId, apiHash);
            if (res.ok) {
                showBotFeedback(`✔ Conectado exitosamente como @${res.bot}`, 'success');
                if (headerBotUsername) headerBotUsername.textContent = `@${res.bot}`;
                if (modalBotName) modalBotName.textContent = `@${res.bot}`;
                inputBotToken.value = '';
                setTimeout(() => {
                    closeBotConfigModal();
                    checkHealth();
                    refreshSidebar();
                }, 1200);
            } else {
                showBotFeedback(res.message || 'No se pudo configurar el bot', 'error');
            }
        } catch (err) {
            showBotFeedback(err.message || 'Error al conectar con Telegram', 'error');
        } finally {
            btnSaveBotConfig.disabled = false;
        }
    }

    function showBotFeedback(msg, type) {
        if (!botConfigFeedback) return;
        botConfigFeedback.className = `channel-feedback ${type}`;
        botConfigFeedback.textContent = msg;
        botConfigFeedback.classList.remove('hidden');
    }

    if (btnConfigBot) btnConfigBot.addEventListener('click', openBotConfigModal);
    if (btnCloseBotConfigModal) btnCloseBotConfigModal.addEventListener('click', closeBotConfigModal);
    if (btnCancelBotConfig) btnCancelBotConfig.addEventListener('click', closeBotConfigModal);
    if (btnSaveBotConfig) btnSaveBotConfig.addEventListener('click', saveBotConfigHandler);
    if (btnToggleBotTokenVis && inputBotToken) {
        btnToggleBotTokenVis.addEventListener('click', () => {
            inputBotToken.type = inputBotToken.type === 'password' ? 'text' : 'password';
            btnToggleBotTokenVis.innerHTML = inputBotToken.type === 'password' ? SVG.eye : SVG.eyeOff;
        });
    }

    if (btnGeneratePairingCode) {
        btnGeneratePairingCode.addEventListener('click', async () => {
            btnGeneratePairingCode.disabled = true;
            try {
                const res = await window.TelegramAPI.generatePairingCode();
                if (pairingCodeBlock) {
                    pairingCodeBlock.textContent = '';
                    const label = document.createElement('div');
                    label.textContent = tvT('dyn.pairing_hint','Envía este comando a tu bot en Telegram (caduca en 10 minutos, un solo uso):');
                    const codeEl = document.createElement('code');
                    codeEl.textContent = `/pair ${res.code}`;
                    codeEl.style.cssText = 'display:block; font-size:1.1rem; font-weight:700; margin-top:6px; user-select:all;';
                    pairingCodeBlock.append(label, codeEl);
                    pairingCodeBlock.classList.remove('hidden');
                }
                showBotFeedback(tvT('dyn.pairing_generated','Código de emparejamiento generado.'), 'success');
            } catch (err) {
                showBotFeedback(tvT('dyn.pairing_error','',{error: err.message}), 'error');
            } finally {
                btnGeneratePairingCode.disabled = false;
            }
        });
    }

    if (btnResetOwner) {
        btnResetOwner.addEventListener('click', async () => {
            if (!confirm(tvT('dyn.confirm_unlink','¿Desvincular el chat propietario?'))) return;
            btnResetOwner.disabled = true;
            try {
                await window.TelegramAPI.resetOwner();
                if (pairingCodeBlock) pairingCodeBlock.classList.add('hidden');
                showBotFeedback('Chat propietario desvinculado.', 'success');
                renderCloudSyncStatus();
            } catch (err) {
                showBotFeedback(`Error al desvincular: ${err.message}`, 'error');
                btnResetOwner.disabled = false;
            }
        });
    }

    if (btnUploadCloudBackup) {
        btnUploadCloudBackup.addEventListener('click', async () => {
            btnUploadCloudBackup.disabled = true;
            showBotFeedback('Subiendo copia de seguridad silenciosa a Telegram...', 'info');
            try {
                await window.TelegramAPI.backupCloudCache();
                const t = (k, def) => window.TeleVaultI18n ? window.TeleVaultI18n.t(k, def) : def;
                showBotFeedback(t('modals.bot.cloud_backup_success', 'Copia de seguridad subida a Telegram con éxito.'), 'success');
                renderCloudSyncStatus();
            } catch (err) {
                showBotFeedback(`Error al subir copia: ${err.message}`, 'error');
            } finally {
                btnUploadCloudBackup.disabled = false;
            }
        });
    }

    if (btnRestoreCloudBackup) {
        btnRestoreCloudBackup.addEventListener('click', async () => {
            if (!confirm(tvT('dyn.confirm_restore','¿Restaurar la copia de la nube?'))) return;
            btnRestoreCloudBackup.disabled = true;
            showBotFeedback('Restaurando copia desde Telegram...', 'info');
            try {
                const res = await window.TelegramAPI.restoreCloudCache();
                const t = (k, def) => window.TeleVaultI18n ? window.TeleVaultI18n.t(k, def) : def;
                showBotFeedback(res.message || t('modals.bot.cloud_restore_success', 'Caché restaurada desde Telegram con éxito.'), 'success');
                renderCloudSyncStatus();
                refreshSidebar();
            } catch (err) {
                showBotFeedback(`Error al restaurar copia: ${err.message}`, 'error');
            } finally {
                btnRestoreCloudBackup.disabled = false;
            }
        });
    }

    const btnRotateApiToken = document.getElementById('btnRotateApiToken');
    if (btnRotateApiToken) {
        btnRotateApiToken.addEventListener('click', async () => {
            if (!confirm(tvT('dyn.confirm_rotate','¿Rotar el token de la API local?'))) return;
            btnRotateApiToken.disabled = true;
            try {
                const res = await window.TelegramAPI.rotateApiToken();
                showBotFeedback(res.message || 'Token de API rotado.', 'success');
            } catch (err) {
                showBotFeedback(`Error al rotar el token: ${err.message}`, 'error');
            } finally {
                btnRotateApiToken.disabled = false;
            }
        });
    }

    async function handleRescanAll() {
        const t = (k, def) => window.TeleVaultI18n ? window.TeleVaultI18n.t(k, def) : def;
        addLog(t('modals.bot.rescan_started', 'Actualización masiva iniciada. Sincronizando todos los canales...'), 'info');
        if (btnRescanAll) btnRescanAll.classList.add('is-spinning');
        if (btnModalRescanChannels) btnModalRescanChannels.classList.add('is-spinning');

        try {
            await window.TelegramAPI.rescanChannels();
            checkHealth();
        } catch (err) {
            addLog(`Error al iniciar reescaneo: ${err.message}`, 'error');
            if (btnRescanAll) btnRescanAll.classList.remove('is-spinning');
            if (btnModalRescanChannels) btnModalRescanChannels.classList.remove('is-spinning');
        }
    }

    if (btnReorderSidebar) {
        btnReorderSidebar.addEventListener('click', toggleReorderMode);
    }
    if (btnResetSidebarOrder) {
        btnResetSidebarOrder.addEventListener('click', handleResetSidebarOrder);
    }

    if (btnRescanAll) {
        btnRescanAll.addEventListener('click', handleRescanAll);
    }
    if (btnModalRescanChannels) {
        btnModalRescanChannels.addEventListener('click', handleRescanAll);
    }

    if (btnManageChannels) btnManageChannels.addEventListener('click', () => openChannelsModal(false));
    if (btnCloseChannelsModal) btnCloseChannelsModal.addEventListener('click', closeChannelsModal);
    if (btnRefreshChannelsList) btnRefreshChannelsList.addEventListener('click', loadChannelsManager);
    if (btnSubmitAddChannel) btnSubmitAddChannel.addEventListener('click', handleAddChannel);

    if (btnToggleChannelHelp && channelHelpBlock) {
        btnToggleChannelHelp.addEventListener('click', () => {
            const isHidden = channelHelpBlock.classList.toggle('hidden');
            btnToggleChannelHelp.classList.toggle('active', !isHidden);
        });
    }

    if (btnDetectChannels) {
        btnDetectChannels.addEventListener('click', async () => {
            btnDetectChannels.disabled = true;
            showChannelFeedback('Escaneando canales recientes del bot en Telegram...', 'info');
            try {
                const res = await window.TelegramAPI.detectChannels();
                const detected = res.detected || [];
                if (detected.length === 0) {
                    showChannelFeedback('No se detectaron canales nuevos. Asegúrate de enviar un mensaje en el canal (ej: "hola") para que el bot reciba la notificación.', 'error');
                    if (channelSuggestionsDropdown) channelSuggestionsDropdown.classList.add('hidden');
                } else {
                    // Actualizar lista en memoria con los detectados
                    detected.forEach(d => {
                        const existing = knownChannelsList.find(k => String(k.id) === String(d.id));
                        if (!existing) {
                            knownChannelsList.unshift(d);
                        } else {
                            existing.is_added = d.is_added;
                            existing.is_admin = d.is_admin;
                        }
                    });

                    // Mostrar siempre los canales detectados en el bloque de sugerencias
                    renderSuggestionsList(detected, `🔍 Canales detectados del bot (${detected.length})`);

                    const unadded = detected.filter(d => !d.is_added);
                    if (unadded.length > 0) {
                        showChannelFeedback(`✔ Se encontraron ${detected.length} canal(es). Haz clic sobre "${unadded[0].title}" en la lista de sugerencias para seleccionarlo y añadirlo.`, 'success');
                    } else {
                        showChannelFeedback(`Se detectaron ${detected.length} canal(es) donde el bot está activo. Ya se encuentran registrados en tu lista inferior.`, 'info');
                    }
                }
            } catch (err) {
                showChannelFeedback(err.message || 'Error al escanear canales', 'error');
            } finally {
                btnDetectChannels.disabled = false;
            }
        });
    }

    if (inputNewChannel) {
        inputNewChannel.addEventListener('input', () => {
            delete inputNewChannel.dataset.channelId;
            selectedChannelToVerify = null;
            const val = inputNewChannel.value;
            renderChannelSuggestions(val);
            if (btnSubmitAddChannel) btnSubmitAddChannel.disabled = true;

            clearTimeout(checkChannelDebounceTimer);
            const trimmed = val.trim();
            if (trimmed.startsWith('-100') || trimmed.startsWith('@') || trimmed.includes('t.me/')) {
                checkChannelDebounceTimer = setTimeout(() => {
                    verifyChannelAdmin(trimmed);
                }, 500);
            }
        });

        inputNewChannel.addEventListener('focus', () => {
            if (inputNewChannel.value.trim()) {
                renderChannelSuggestions(inputNewChannel.value);
            }
        });

        inputNewChannel.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                if (!btnSubmitAddChannel.disabled) {
                    handleAddChannel();
                } else if (inputNewChannel.value.trim()) {
                    verifyChannelAdmin(inputNewChannel.value.trim());
                }
            }
        });
    }

    // Ocultar sugerencias al hacer clic fuera
    document.addEventListener('click', (e) => {
        if (channelSuggestionsDropdown && !channelSuggestionsDropdown.contains(e.target) && e.target !== inputNewChannel) {
            channelSuggestionsDropdown.classList.add('hidden');
        }
    });

    if (btnConfirmDeleteChannel) {
        btnConfirmDeleteChannel.addEventListener('click', async () => {
            if (!channelToDelete) return;
            btnConfirmDeleteChannel.disabled = true;
            try {
                await window.TelegramAPI.deleteChannel(channelToDelete.id);
                if (deleteChannelModal) deleteChannelModal.classList.add('hidden');
                channelToDelete = null;
                await loadChannelsManager();
                await refreshSidebar();
            } catch (err) {
                alert(`Error al eliminar: ${err.message}`);
            } finally {
                btnConfirmDeleteChannel.disabled = false;
            }
        });
    }

    if (btnCancelDeleteChannel) {
        btnCancelDeleteChannel.addEventListener('click', () => {
            channelToDelete = null;
            if (deleteChannelModal) deleteChannelModal.classList.add('hidden');
        });
    }

    if (channelsModal) {
        channelsModal.addEventListener('click', (e) => {
            if (e.target === channelsModal) closeChannelsModal();
        });
    }
    if (botConfigModal) {
        botConfigModal.addEventListener('click', (e) => {
            if (e.target === botConfigModal) closeBotConfigModal();
        });
    }
    if (deleteChannelModal) {
        deleteChannelModal.addEventListener('click', (e) => {
            if (e.target === deleteChannelModal) {
                channelToDelete = null;
                deleteChannelModal.classList.add('hidden');
            }
        });
    }

    // -------------------------------------------------- Modal de Guía de Uso y Configuración
    const guideModal = document.getElementById('guideModal');
    const btnOpenGuideModal = document.getElementById('btnOpenGuideModal');
    const btnCloseGuideModal = document.getElementById('btnCloseGuideModal');
    const linkGuideFromBot = document.getElementById('linkGuideFromBot');
    const linkGuideFromChannels = document.getElementById('linkGuideFromChannels');
    const btnShortcutOpenBotConfig = document.getElementById('btnShortcutOpenBotConfig');
    const btnShortcutOpenApiConfig = document.getElementById('btnShortcutOpenApiConfig');
    const btnShortcutOpenChannels = document.getElementById('btnShortcutOpenChannels');

    function openGuideModal(openTopicId = null) {
        if (!guideModal) return;
        guideModal.classList.remove('hidden');

        // Cerrar otros modales si estuvieran abiertos
        if (channelsModal) channelsModal.classList.add('hidden');
        if (botConfigModal) botConfigModal.classList.add('hidden');

        const guideItems = guideModal.querySelectorAll('.guide-item');
        guideItems.forEach(item => {
            const content = item.querySelector('.guide-item-content');
            if (openTopicId && item.id === openTopicId) {
                item.classList.add('open');
                if (content) content.classList.remove('hidden');
                setTimeout(() => item.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 120);
            } else {
                item.classList.remove('open');
                if (content) content.classList.add('hidden');
            }
        });
    }

    function closeGuideModal() {
        if (!guideModal) return;
        guideModal.classList.add('hidden');
    }

    // Acordeón interactivo de guías
    const guideHeaders = document.querySelectorAll('.guide-item-header');
    guideHeaders.forEach(header => {
        header.addEventListener('click', () => {
            const item = header.closest('.guide-item');
            const targetId = header.getAttribute('data-target');
            const content = targetId ? document.getElementById(targetId) : (item ? item.querySelector('.guide-item-content') : null);
            if (!item || !content) return;

            const isOpen = item.classList.contains('open');
            if (isOpen) {
                item.classList.remove('open');
                content.classList.add('hidden');
            } else {
                item.classList.add('open');
                content.classList.remove('hidden');
            }
        });
    });

    if (btnOpenGuideModal) btnOpenGuideModal.addEventListener('click', () => openGuideModal());
    if (btnCloseGuideModal) btnCloseGuideModal.addEventListener('click', closeGuideModal);

    // Enlaces directos cruzados
    if (linkGuideFromBot) {
        linkGuideFromBot.addEventListener('click', () => {
            openGuideModal('guideItemBotFather');
        });
    }
    if (linkGuideFromChannels) {
        linkGuideFromChannels.addEventListener('click', () => {
            openGuideModal('guideItemChannels');
        });
    }
    if (btnShortcutOpenBotConfig) {
        btnShortcutOpenBotConfig.addEventListener('click', () => {
            closeGuideModal();
            openBotConfigModal();
        });
    }
    if (btnShortcutOpenApiConfig) {
        btnShortcutOpenApiConfig.addEventListener('click', () => {
            closeGuideModal();
            openBotConfigModal();
            const adv = document.querySelector('.bot-advanced-details');
            if (adv) adv.open = true;
        });
    }
    if (btnShortcutOpenChannels) {
        btnShortcutOpenChannels.addEventListener('click', () => {
            closeGuideModal();
            openChannelsModal();
        });
    }
    const btnShortcutOpenChannelsFromTopics = document.getElementById('btnShortcutOpenChannelsFromTopics');
    if (btnShortcutOpenChannelsFromTopics) {
        btnShortcutOpenChannelsFromTopics.addEventListener('click', () => {
            closeGuideModal();
            openChannelsModal();
        });
    }

    if (guideModal) {
        guideModal.addEventListener('click', (e) => {
            if (e.target === guideModal) closeGuideModal();
        });
    }

    // -------------------------------------------------- Modal Acerca de TeleVault
    const aboutModal = document.getElementById('aboutModal');
    const btnAboutProject = document.getElementById('btnAboutProject');
    const btnCloseAboutModal = document.getElementById('btnCloseAboutModal');
    const btnConfirmCloseAboutModal = document.getElementById('btnConfirmCloseAboutModal');

    function openAboutModal() {
        if (!aboutModal) return;
        aboutModal.classList.remove('hidden');
    }

    function closeAboutModal() {
        if (!aboutModal) return;
        aboutModal.classList.add('hidden');
    }

    if (btnAboutProject) btnAboutProject.addEventListener('click', openAboutModal);
    if (btnCloseAboutModal) btnCloseAboutModal.addEventListener('click', closeAboutModal);
    if (btnConfirmCloseAboutModal) btnConfirmCloseAboutModal.addEventListener('click', closeAboutModal);

    if (aboutModal) {
        aboutModal.addEventListener('click', (e) => {
            if (e.target === aboutModal) closeAboutModal();
        });
    }

    // -------------------------------------------------- Sistema de Actualizaciones de 1 Clic
    const btnUpdateNotification = document.getElementById('btnUpdateNotification');
    const updateNotificationText = document.getElementById('updateNotificationText');
    const aboutUpdateStatusText = document.getElementById('aboutUpdateStatusText');
    const aboutUpdateSubText = document.getElementById('aboutUpdateSubText');
    const btnAboutCheckUpdate = document.getElementById('btnAboutCheckUpdate');

    const updateModal = document.getElementById('updateModal');
    const btnCloseUpdateModal = document.getElementById('btnCloseUpdateModal');
    const btnCancelUpdateModal = document.getElementById('btnCancelUpdateModal');
    const updateConfirmView = document.getElementById('updateConfirmView');
    const updateProgressView = document.getElementById('updateProgressView');
    const updateCurrentVer = document.getElementById('updateCurrentVer');
    const updateLatestVer = document.getElementById('updateLatestVer');
    const updateReleaseNotes = document.getElementById('updateReleaseNotes');
    const btnConfirmInstallUpdate = document.getElementById('btnConfirmInstallUpdate');
    const updateProgressTitle = document.getElementById('updateProgressTitle');
    const updateProgressStatus = document.getElementById('updateProgressStatus');
    const updateProgressBar = document.getElementById('updateProgressBar');

    let cachedUpdateInfo = null;
    let isCheckingUpdate = false;
    let isInstallingUpdate = false;

    function formatMarkdownNotes(raw) {
        if (!raw) return '<p style="color:var(--text-muted); font-style:italic;">No se proporcionaron notas detalladas para esta versión.</p>';
        let text = String(raw).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        text = text.replace(/^### (.*$)/gim, '<h5 style="margin: 8px 0 4px; font-weight:700; color:var(--text-main);">$1</h5>');
        text = text.replace(/^## (.*$)/gim, '<h4 style="margin: 12px 0 6px; font-weight:700; color:var(--accent);">$1</h4>');
        text = text.replace(/^# (.*$)/gim, '<h3 style="margin: 14px 0 8px; font-weight:800; color:var(--accent);">$1</h3>');
        text = text.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
        text = text.replace(/\*(.*?)\*/g, '<em>$1</em>');
        text = text.replace(/`([^`]+)`/g, '<code style="background:rgba(255,255,255,0.08); padding:1px 5px; border-radius:4px; font-size:0.88em;">$1</code>');
        text = text.replace(/^\s*[-*]\s+(.*$)/gim, '<li style="margin-left: 18px; margin-bottom: 4px;">$1</li>');
        text = text.replace(/\n\n/g, '<br><br>');
        return text;
    }

    function updateUiForUpdateInfo(info) {
        if (!info) return;
        const currentVer = info.current_version || (brandVersionPill ? brandVersionPill.textContent : 'v3.2.0');
        const latestVer = info.latest_version || currentVer;

        if (info.update_available) {
            // Mostrar botón pill en el header
            if (btnUpdateNotification) {
                btnUpdateNotification.classList.remove('hidden');
                const badgeText = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.badge_update_available', `Nueva versión ${latestVer}`, { ver: latestVer }) : `Nueva versión ${latestVer}`;
                if (updateNotificationText) updateNotificationText.textContent = badgeText;
            }
            // En modal Acerca de
            if (aboutUpdateStatusText) {
                const foundText = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.update_found', `¡Nueva versión disponible: ${latestVer}!`, { ver: latestVer }) : `¡Nueva versión disponible: ${latestVer}!`;
                aboutUpdateStatusText.textContent = foundText;
                aboutUpdateStatusText.style.color = '#10b981';
            }
            if (aboutUpdateSubText) {
                aboutUpdateSubText.textContent = info.release_name ? `${info.release_name}` : `Versión ${latestVer} disponible en GitHub`;
            }
            if (btnAboutCheckUpdate) {
                btnAboutCheckUpdate.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.btn_install', 'Actualizar ahora (1 Clic)') : 'Actualizar ahora (1 Clic)';
                btnAboutCheckUpdate.classList.add('btn-install-action');
            }
        } else {
            // Ocultar botón pill en header
            if (btnUpdateNotification) {
                btnUpdateNotification.classList.add('hidden');
            }
            // En modal Acerca de
            if (aboutUpdateStatusText) {
                const upToDateText = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.up_to_date', `TeleVault está actualizado (${currentVer})`, { ver: currentVer }) : `TeleVault está actualizado (${currentVer})`;
                aboutUpdateStatusText.textContent = upToDateText;
                aboutUpdateStatusText.style.color = '';
            }
            if (aboutUpdateSubText) {
                aboutUpdateSubText.textContent = tvT('dyn.latest_installed','Tienes instalada la última versión disponible.');
            }
            if (btnAboutCheckUpdate) {
                btnAboutCheckUpdate.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.btn_check_update', 'Buscar actualizaciones') : 'Buscar actualizaciones';
                btnAboutCheckUpdate.classList.remove('btn-install-action');
            }
        }
    }

    async function checkAppUpdates(force = false, silent = true) {
        if (isCheckingUpdate || isInstallingUpdate) return;
        isCheckingUpdate = true;

        if (btnAboutCheckUpdate && !silent) {
            btnAboutCheckUpdate.disabled = true;
            btnAboutCheckUpdate.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.btn_checking', 'Comprobando...') : 'Comprobando...';
        }

        try {
            const res = await window.TelegramAPI.checkUpdate(force);
            cachedUpdateInfo = res;
            updateUiForUpdateInfo(res);

            if (!silent) {
                if (res.update_available) {
                    openUpdateModal(res);
                } else {
                    addLog(tvT('dyn.already_latest','',{ver: res.current_version}), 'info');
                }
            }
        } catch (err) {
            console.warn('[Updater] Error al comprobar actualización:', err);
            if (!silent) {
                addLog(tvT('dyn.update_check_error','',{error: err.message}), 'error');
            }
        } finally {
            isCheckingUpdate = false;
            if (btnAboutCheckUpdate) {
                btnAboutCheckUpdate.disabled = false;
                if (!cachedUpdateInfo?.update_available) {
                    btnAboutCheckUpdate.textContent = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.btn_check_update', 'Buscar actualizaciones') : 'Buscar actualizaciones';
                }
            }
        }
    }

    function openUpdateModal(info) {
        const updateData = info || cachedUpdateInfo;
        if (!updateData || !updateModal) return;

        // Si ya está en proceso de instalación, no reiniciar la vista
        if (!isInstallingUpdate) {
            if (updateConfirmView) updateConfirmView.classList.remove('hidden');
            if (updateProgressView) updateProgressView.classList.add('hidden');
            if (btnCloseUpdateModal) btnCloseUpdateModal.style.display = '';

            const current = updateData.current_version || (brandVersionPill ? brandVersionPill.textContent : 'v3.2.0');
            const latest = updateData.latest_version || current;

            if (updateCurrentVer) updateCurrentVer.textContent = current;
            if (updateLatestVer) updateLatestVer.textContent = latest;
            if (updateReleaseNotes) updateReleaseNotes.innerHTML = formatMarkdownNotes(updateData.release_notes);
            if (btnConfirmInstallUpdate) {
                const canInstall = !!updateData.install_available;
                btnConfirmInstallUpdate.disabled = !canInstall;
                btnConfirmInstallUpdate.textContent = canInstall
                    ? 'Descargar e instalar (release firmada)'
                    : tvT('dyn.install_unavailable','Instalación automática no disponible');
                btnConfirmInstallUpdate.title = canInstall
                    ? tvT('dyn.signature_note','Se verificará la firma Ed25519 de la release antes de instalar.')
                    : 'Falta la clave pública de firma o la release no publica assets firmados. Actualiza manualmente desde GitHub Releases.';
            }
        }

        updateModal.classList.remove('hidden');
    }

    function closeUpdateModal() {
        if (isInstallingUpdate) return; // Bloquear cierre mientras se instala
        if (updateModal) updateModal.classList.add('hidden');
    }

    async function handleInstallUpdate() {
        if (isInstallingUpdate) return;
        if (!cachedUpdateInfo?.install_available) {
            alert('La instalación automática no está disponible: falta la clave pública de firma o la release no publica assets firmados. Descarga la nueva versión manualmente desde GitHub Releases.');
            return;
        }

        // Comprobar que no haya transferencias activas
        const hasUploading = filesToUpload && filesToUpload.some(f => isWorkingStatus(f.status));
        if (hasUploading) {
            const busyMsg = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.busy_uploads', 'Hay subidas en curso. Espera a que finalicen antes de actualizar.') : 'Hay subidas en curso. Espera a que finalicen antes de actualizar.';
            alert(busyMsg);
            return;
        }

        if (isDownloading) {
            const busyMsg = window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.busy_downloads', 'Hay descargas en curso. Espera a que finalicen antes de actualizar.') : 'Hay descargas en curso. Espera a que finalicen antes de actualizar.';
            alert(busyMsg);
            return;
        }

        isInstallingUpdate = true;

        if (updateConfirmView) updateConfirmView.classList.add('hidden');
        if (updateProgressView) updateProgressView.classList.remove('hidden');
        if (btnCloseUpdateModal) btnCloseUpdateModal.style.display = 'none';

        if (updateProgressBar) updateProgressBar.style.width = '20%';
        if (updateProgressStatus) updateProgressStatus.textContent = 'Descargando paquete oficial de actualización desde GitHub...';

        const tag = cachedUpdateInfo?.latest_version || null;

        try {
            // Simular avance inicial fluido
            setTimeout(() => {
                if (isInstallingUpdate && updateProgressBar) updateProgressBar.style.width = '55%';
                if (isInstallingUpdate && updateProgressStatus) updateProgressStatus.textContent = 'Verificando e instalando archivos actualizados...';
            }, 800);

            const result = await window.TelegramAPI.installUpdate();

            if (updateProgressBar) updateProgressBar.style.width = '100%';
            if (updateProgressStatus) {
                updateProgressStatus.textContent = window.TeleVaultI18n
                    ? window.TeleVaultI18n.t('modals.updater.install_success', '¡Actualización completada con éxito! Reiniciando la aplicación...')
                    : '¡Actualización completada con éxito! Reiniciando la aplicación...';
                updateProgressStatus.style.color = '#10b981';
            }

            addLog(`TeleVault se ha actualizado con éxito a la versión ${result.version || tag}.`, 'success');

            if (!result.restarting) {
                isInstallingUpdate = false;
                if (btnCloseUpdateModal) btnCloseUpdateModal.style.display = '';
                if (updateProgressStatus) updateProgressStatus.textContent = result.message || 'Actualizado. Cierra y vuelve a abrir TeleVault.';
                return;
            }
            // Countdown para recarga automática
            let countdown = 2;
            const targetUrl = window.location.origin + window.location.pathname + '?v=' + Date.now();
            if (updateProgressStatus) {
                const reloadText = window.TeleVaultI18n
                    ? window.TeleVaultI18n.t('modals.updater.reloading_in', `Recargando en ${countdown}s...`, { n: countdown })
                    : `Recargando en ${countdown}s...`;
                updateProgressStatus.textContent = `${result.message || 'Actualizado correctamente.'} ${reloadText}`;
            }

            const timer = setInterval(() => {
                countdown--;
                if (updateProgressStatus) {
                    const reloadText = window.TeleVaultI18n
                        ? window.TeleVaultI18n.t('modals.updater.reloading_in', `Recargando en ${countdown}s...`, { n: countdown })
                        : `Recargando en ${countdown}s...`;
                    updateProgressStatus.textContent = `${result.message || 'Actualizado correctamente.'} ${reloadText}`;
                }
                if (countdown <= 0) {
                    clearInterval(timer);
                    pollServerAndReload();
                }
            }, 1000);

        } catch (err) {
            console.error('[Updater] Error durante la instalación:', err);
            isInstallingUpdate = false;
            if (btnCloseUpdateModal) btnCloseUpdateModal.style.display = '';
            if (updateProgressBar) updateProgressBar.style.width = '0%';
            if (updateProgressStatus) {
                updateProgressStatus.textContent = `${window.TeleVaultI18n ? window.TeleVaultI18n.t('modals.updater.install_error', 'Error durante la actualización') : 'Error durante la actualización'}: ${err.message}`;
                updateProgressStatus.style.color = '#ef4444';
            }
            addLog(`Fallo al instalar actualización: ${err.message}`, 'error');
        }
    }

    async function pollServerAndReload() {
        let attempts = 0;
        const maxAttempts = 25;
        const targetUrl = window.location.origin + window.location.pathname + '?v=' + Date.now();
        const check = async () => {
            attempts++;
            try {
                const res = await fetch('/api/health?_t=' + Date.now(), { cache: 'no-store' });
                if (res.status === 200 || res.status === 401) {
                    window.location.replace(targetUrl);
                    return;
                }
            } catch (e) {
                // Servidor reiniciándose
            }

            if (attempts < maxAttempts) {
                setTimeout(check, 600);
            } else {
                window.location.replace(targetUrl);
            }
        };
        setTimeout(check, 800);
    }

    if (btnUpdateNotification) {
        btnUpdateNotification.addEventListener('click', () => {
            openUpdateModal(cachedUpdateInfo);
        });
    }

    if (btnAboutCheckUpdate) {
        btnAboutCheckUpdate.addEventListener('click', () => {
            if (cachedUpdateInfo?.update_available) {
                closeAboutModal();
                openUpdateModal(cachedUpdateInfo);
            } else {
                checkAppUpdates(true, false);
            }
        });
    }

    if (btnCloseUpdateModal) btnCloseUpdateModal.addEventListener('click', closeUpdateModal);
    if (btnCancelUpdateModal) btnCancelUpdateModal.addEventListener('click', closeUpdateModal);
    if (btnConfirmInstallUpdate) btnConfirmInstallUpdate.addEventListener('click', handleInstallUpdate);

    if (updateModal) {
        updateModal.addEventListener('click', (e) => {
            if (e.target === updateModal) closeUpdateModal();
        });
    }

    window.addEventListener('televault:langchange', () => {
        if (cachedUpdateInfo) {
            updateUiForUpdateInfo(cachedUpdateInfo);
        }
    });

    // Tecla Escape para cerrar cualquier modal abierto de forma intuitiva
    window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            if (updateModal && !updateModal.classList.contains('hidden') && !isInstallingUpdate) {
                closeUpdateModal();
                return;
            }
            if (aboutModal && !aboutModal.classList.contains('hidden')) closeAboutModal();
            if (guideModal && !guideModal.classList.contains('hidden')) closeGuideModal();
            if (channelsModal && !channelsModal.classList.contains('hidden')) closeChannelsModal();
            if (botConfigModal && !botConfigModal.classList.contains('hidden')) closeBotConfigModal();
            if (deleteModal && !deleteModal.classList.contains('hidden')) {
                deleteModal.classList.add('hidden');
                fileToDelete = null;
            }
            if (downloadTopicModal && !downloadTopicModal.classList.contains('hidden')) {
                downloadTopicModal.classList.add('hidden');
                pendingTopicDownload = null;
            }
            if (auditModal && !auditModal.classList.contains('hidden')) {
                closeAuditModal();
                return;
            }
        }
    });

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
            return naturalCompare(a.relative_path || a.filename || '', b.relative_path || b.filename || '');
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
                splitTag.title = `El archivo supera 1.95 GB. Se dividirá automáticamente en ${parts} partes para Telegram.`;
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

    btnClearLog.addEventListener('click', () => { logConsole.innerHTML = ''; });

    init();
});
