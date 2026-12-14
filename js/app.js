// js/app.js — ayudantes, estado, elementos, tema, i18n y atajos
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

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

