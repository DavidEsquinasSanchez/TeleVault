// js/telegram.js
// Cliente de la API local. El frontend lo sirve el propio backend (mismo origen), así que
// no hace falta CORS. La autenticación viaja en una cookie HttpOnly que el JS
// no puede leer; el token ya no está en el DOM ni en la query string.

const API_BASE_URL = '/api';
const uploadAbortControllers = new Map();
// Catálogo (grupos/temas/vídeos) ya cargado por la UI; lo usa checkFileExists
// porque el backend no expone un endpoint de existencia de archivo.
let catalogCache = [];

function normalizeCatalogName(name) {
    return String(name || '').trim().replace(/\s+/g, ' ').toLowerCase();
}

function catalogVideoName(entry) {
    if (typeof entry === 'string') return entry;
    if (entry && typeof entry === 'object') return entry.name || entry.nombre || entry.filename || entry.title || '';
    return '';
}

// Comprobación local real contra el catálogo/sidebar: mismo canal, mismo tema
// (si se indica) y mismo nombre transformado. Un nombre sin sufijo de parte
// también casa con sus partes .001/.002…; un nombre de parte exige esa parte exacta.
function fileExistsInCatalog(filename, categoryId, topicId = null, catalog = null) {
    const target = normalizeCatalogName(filename);
    if (!target || categoryId === null || categoryId === undefined || String(categoryId) === '') return false;
    const groups = Array.isArray(catalog) ? catalog : catalogCache;
    const grupo = groups.find(g => g && String(g.id) === String(categoryId));
    if (!grupo) return false;
    let videos = [];
    const hasTopic = topicId !== null && topicId !== undefined && String(topicId).trim() !== '' && String(topicId) !== 'null';
    if (hasTopic) {
        const tema = (grupo.temas || []).find(t => String(t.id) === String(topicId));
        if (!tema) return false;
        videos = tema.videos || [];
    } else if (grupo.tieneTemas && Array.isArray(grupo.temas) && grupo.temas.length > 0) {
        videos = grupo.temas.flatMap(t => t.videos || []);
        if (Array.isArray(grupo.videos)) videos = videos.concat(grupo.videos);
    } else {
        videos = grupo.videos || [];
    }
    const targetIsPart = /\.\d{3,4}$/.test(target);
    const stripPart = (value) => value.replace(/\.\d{3,4}$/, '').replace(/\.7z$/i, '');
    return videos.some(entry => {
        const name = normalizeCatalogName(catalogVideoName(entry));
        if (!name) return false;
        if (name === target) return true;
        return !targetIsPart && stripPart(name) === stripPart(target);
    });
}

class ApiError extends Error {
    constructor(message, status = 0) {
        super(message);
        this.name = 'ApiError';
        this.status = status;
    }
}

async function apiFetch(path, options = {}) {
    const headers = new Headers(options.headers || {});

    let response;
    try {
        response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers, credentials: 'same-origin' });
    } catch (error) {
        throw new ApiError('Sin conexión con el backend', 0);
    }
    if (response.status === 401) {
        throw new ApiError('Sesión caducada o servidor reiniciado: recarga la página (F5)', 401);
    }
    return response;
}

async function readError(response) {
    try {
        const data = await response.json();
        return typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch (e) {
        return `Error HTTP ${response.status}`;
    }
}

const TelegramAPI = {
    // Configuración del bot de Telegram
    async getBotConfig() {
        const response = await apiFetch('/config/bot');
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async setBotConfig(botToken, apiId = null, apiHash = null) {
        const formData = new FormData();
        formData.append('botToken', botToken);
        if (apiId) formData.append('apiId', apiId);
        if (apiHash) formData.append('apiHash', apiHash);
        const response = await apiFetch('/config/bot', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    // Canales dinámicos
    async getChannels(refresh = false) {
        const url = refresh ? '/channels?refresh=true' : '/channels';
        const response = await apiFetch(url);
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async getKnownChannels() {
        const response = await apiFetch('/channels/known');
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async checkChannel(channelInput) {
        const formData = new FormData();
        formData.append('channelInput', channelInput);
        const response = await apiFetch('/channels/check', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async detectChannels() {
        const response = await apiFetch('/channels/detect', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async addChannel(channelInput) {
        const formData = new FormData();
        formData.append('channelInput', channelInput);
        const response = await apiFetch('/channels/add', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async toggleChannel(channelId) {
        const formData = new FormData();
        formData.append('channelId', channelId);
        const response = await apiFetch('/channels/toggle', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async deleteChannel(channelId, purgeCache = false) {
        const formData = new FormData();
        formData.append('channelId', channelId);
        formData.append('purgeCache', purgeCache ? 'true' : 'false');
        const response = await apiFetch('/channels/delete', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async rescanChannels() {
        const response = await apiFetch('/channels/rescan', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async getCloudCacheStatus() {
        const response = await apiFetch('/cloud_cache/status');
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async backupCloudCache() {
        const response = await apiFetch('/cloud_cache/backup', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async restoreCloudCache() {
        const formData = new FormData();
        formData.append('confirm', 'true');
        const response = await apiFetch('/cloud_cache/restore', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async generatePairingCode() {
        const response = await apiFetch('/cloud_cache/pairing_code', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async rotateApiToken() {
        const response = await apiFetch('/security/rotate_api_token', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async resetOwner() {
        const response = await apiFetch('/cloud_cache/reset_owner', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    // soloCache = true: respuesta instantánea con lo guardado; false: espera al escaneo de Telegram
    async getGrupos(soloCache = false) {
        if (!soloCache) addLog("Actualizando grupos, temas y vídeos desde Telegram...", "info");
        try {
            const response = await apiFetch(`/groups${soloCache ? '?scan=false' : ''}`);
            if (!response.ok) throw new Error(await readError(response));
            const grupos = await response.json();
            if (!soloCache) addLog("Grupos de TeleVault actualizados desde Telegram.", "success");
            return grupos;
        } catch (error) {
            addLog(`Error de conexión con el backend: ${error.message}`, "error");
            throw error;
        }
    },

    async createTopic(categoryId, topicName) {
        addLog(`Creando tema en Telegram: '${topicName}'...`, "info");
        try {
            const formData = new FormData();
            formData.append('categoryId', categoryId);
            formData.append('topicName', topicName);

            const response = await apiFetch('/create_topic', { method: 'POST', body: formData });
            if (!response.ok) throw new Error(await readError(response));
            return await response.json();
        } catch (error) {
            addLog(`Error al crear el tema: ${error.message}`, "error");
            throw error;
        }
    },

    async createTopicsBatch(categoryId, seriesName, totalSeasons) {
        addLog(`Creando ${totalSeasons} tema(s) en Telegram para '${seriesName}' (Temporada 1 a ${totalSeasons})...`, "info");
        try {
            const formData = new FormData();
            formData.append('categoryId', categoryId);
            formData.append('seriesName', seriesName);
            formData.append('totalSeasons', String(totalSeasons));

            const response = await apiFetch('/create_topics_batch', { method: 'POST', body: formData });
            if (!response.ok) throw new Error(await readError(response));
            return await response.json();
        } catch (error) {
            addLog(`Error al crear los temas: ${error.message}`, "error");
            throw error;
        }
    },

    // Registra el catálogo cargado (sidebar) para la comprobación de duplicados
    setCatalog(groups) {
        catalogCache = Array.isArray(groups) ? groups : [];
    },

    fileExistsInCatalog(filename, categoryId, topicId = null, catalog = null) {
        return fileExistsInCatalog(filename, categoryId, topicId, catalog);
    },

    // No hay endpoint backend de existencia: se comprueba contra el catálogo
    // ya descargado (mismo destino + mismo nombre), nunca se asume que no existe.
    async checkFileExists(filename, categoryId, topicId = null, catalog = null) {
        return fileExistsInCatalog(filename, categoryId, topicId, catalog);
    },

    // Abre el selector nativo de archivos del equipo (lo abre el backend) y devuelve [{id, name, size}]
    async selectFiles() {
        const response = await apiFetch('/select_files', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    // Archivos arrastrados a la ventana: el navegador no da ruta local,
    // se suben al backend local que los guarda en temporal seguro.
    async dropFiles(fileList) {
        const form = new FormData();
        for (const f of fileList) form.append('files', f, f.name);
        const response = await apiFetch('/drop_files', { method: 'POST', body: form });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async health() {
        const response = await apiFetch('/health');
        if (!response.ok) throw new ApiError(await readError(response), response.status);
        return await response.json();
    },

    async getVersion() {
        const response = await apiFetch('/version');
        if (!response.ok) throw new ApiError(await readError(response), response.status);
        return await response.json();
    },

    async checkUpdate(force = false) {
        const url = force ? '/check_update?force=true' : '/check_update';
        const response = await apiFetch(url);
        if (!response.ok) throw new ApiError(await readError(response), response.status);
        return await response.json();
    },

    async installUpdate() {
        // El cliente solo pide actualizar: el backend construye las URL desde
        // el repositorio fijado y verifica la firma de la release.
        const response = await apiFetch('/install_update', { method: 'POST' });
        if (!response.ok) throw new ApiError(await readError(response), response.status);
        return await response.json();
    },

    async cancelUploads(ids) {
        if (Array.isArray(ids)) {
            ids.forEach(id => {
                const ctrl = uploadAbortControllers.get(id);
                if (ctrl) {
                    try { ctrl.abort(); } catch (_) {}
                }
            });
        }
        if (!ids.length) return { cancelled: [] };
        const formData = new FormData();
        formData.append('keys', ids.join(','));
        try {
            const response = await apiFetch('/cancel', { method: 'POST', body: formData });
            return response.ok ? await response.json() : { cancelled: [] };
        } catch (_) {
            return { cancelled: [] };
        }
    },

    // Abre el selector nativo de carpetas para elegir destino de descargas
    async selectFolder() {
        const response = await apiFetch('/select_folder', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        const data = await response.json();
        return data.folder || '';
    },

    // Selector de carpeta para la auditoría y sincronización local
    async selectAuditFolder() {
        const response = await apiFetch('/audit/select_folder', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        const data = await response.json();
        return data.folder || '';
    },

    // Ejecuta el análisis de una carpeta local frente a Telegram
    async scanAuditFolder(folder, recursive = true, sequentialPerSeason = false) {
        const response = await apiFetch('/audit/scan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ folder, recursive, sequential_per_season: sequentialPerSeason })
        });
        if (!response.ok) throw new Error(await readError(response));
        const data = await response.json();
        return data;
    },

    async startAuditScan(folder, recursive = true, sequentialPerSeason = false) {
        const response = await apiFetch('/audit/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ folder, recursive, sequential_per_season: sequentialPerSeason })
        });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async cancelAuditScan() {
        const response = await apiFetch('/audit/cancel', { method: 'POST' });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async getAuditProgress() {
        const response = await apiFetch('/audit/progress');
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    createAuditProgressSource(onUpdate, onError) {
        if (typeof EventSource === 'undefined') return null;
        try {
            const sseUrl = `${API_BASE_URL}/audit/progress/stream`;
            const es = new EventSource(sseUrl, { withCredentials: true });
            es.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    if (onUpdate) onUpdate(data);
                } catch (e) {}
            };
            es.onerror = (err) => {
                if (onError) onError(err);
            };
            return es;
        } catch (e) {
            return null;
        }
    },

    // Prepara los elementos seleccionados de la auditoría para la cola de subidas
    async prepareAuditQueue(items) {
        const response = await apiFetch('/audit/prepare_queue', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ items })
        });
        if (!response.ok) throw new Error(await readError(response));
        const data = await response.json();
        return data;
    },

    // Obtiene la configuración de orden personalizado del sidebar
    async getSidebarOrder() {
        try {
            const res = await apiFetch('/sidebar/order');
            if (res.ok) {
                const data = await res.json();
                return data.order || { channels: [], topics: {}, video_sort: {} };
            }
        } catch (_) {}
        return null;
    },

    // Guarda la configuración de orden personalizado del sidebar
    async saveSidebarOrder(orderData) {
        try {
            const res = await apiFetch('/sidebar/order', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(orderData)
            });
            if (!res.ok) return false;
            try {
                const data = await res.json();
                return !data || data.ok !== false;
            } catch (_) {
                return true;
            }
        } catch (_) {
            return false;
        }
    },

    // Restablece el orden personalizado alfabético por defecto
    async resetSidebarOrder() {
        try {
            const res = await apiFetch('/sidebar/order/reset', { method: 'POST' });
            if (!res.ok) return false;
            try {
                const data = await res.json();
                return !data || data.ok !== false;
            } catch (_) {
                return true;
            }
        } catch (_) {
            return false;
        }
    },

    // Inicia una descarga en el backend (por lote estructurado o por vídeo/tema específico)
    async startDownload(arg1, topicId, videoName, destFolder) {
        const formData = new FormData();
        if (typeof arg1 === 'object' && arg1 !== null) {
            formData.append('destFolder', arg1.destFolder);
            if (arg1.itemsJson) formData.append('itemsJson', arg1.itemsJson);
            if (arg1.chatId) formData.append('chatId', arg1.chatId);
            if (arg1.topicId) formData.append('topicId', arg1.topicId);
            if (arg1.videoName) formData.append('videoName', arg1.videoName);
        } else {
            formData.append('chatId', arg1);
            if (topicId) formData.append('topicId', topicId);
            if (videoName) formData.append('videoName', videoName);
            formData.append('destFolder', destFolder);
        }

        const response = await apiFetch('/download', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    // Consulta el progreso y estado actual de la descarga (vía HTTP polling tradicional)
    async getDownloadProgress() {
        try {
            const response = await apiFetch('/download_progress');
            if (!response.ok) return { active: false };
            return await response.json();
        } catch (e) {
            return { active: false };
        }
    },

    // Suscripción en tiempo real vía Server-Sent Events (SSE) para el progreso de descargas
    createDownloadProgressSource(onUpdate, onError) {
        return this._openProgressStream('/download_progress/stream', onUpdate, onError);
    },

    _openProgressStream(endpoint, onUpdate, onError) {
        if (typeof EventSource === 'undefined') return null;
        let closed = false;
        let attempt = 0;
        let lastSeq = -1;
        let current = null;
        const handle = {
            close() {
                closed = true;
                if (current) { try { current.close(); } catch (e) {} }
            },
        };
        const connect = () => {
            if (closed) return;
            try {
                current = new EventSource(`${API_BASE_URL}${endpoint}`,
                    { withCredentials: true });
            } catch (e) {
                scheduleReconnect();
                return;
            }
            current.onmessage = (event) => {
                attempt = 0;
                try {
                    const data = JSON.parse(event.data);
                    // Descartar respuestas obsoletas por secuencia.
                    if (typeof data.seq === 'number') {
                        if (data.seq < lastSeq) return;
                        lastSeq = data.seq;
                    }
                    if (onUpdate) onUpdate(data);
                } catch (e) {}
            };
            current.onerror = (err) => {
                if (closed) return;
                try { current.close(); } catch (e) {}
                if (attempt >= 5) {
                    if (onError) onError(err);
                    return;
                }
                scheduleReconnect();
            };
        };
        const scheduleReconnect = () => {
            attempt++;
            const delay = Math.min(1000 * (2 ** attempt), 15000);
            setTimeout(connect, delay);
        };
        connect();
        return handle;
    },

    // Cancela la descarga activa en curso
    async cancelDownload() {
        try {
            const response = await apiFetch('/cancel_download', { method: 'POST' });
            return response.ok ? await response.json() : { ok: false };
        } catch (e) {
            return { ok: false };
        }
    },

    // Limpia las descargas completadas/canceladas o toda la cola
    async clearDownloads(mode = 'completed') {
        try {
            const formData = new FormData();
            formData.append('mode', mode);
            const response = await apiFetch('/clear_downloads', { method: 'POST', body: formData });
            return response.ok ? await response.json() : { ok: false };
        } catch (e) {
            return { ok: false };
        }
    },

    // Lista de vídeos disponibles en un canal/tema origen para copiar (incluye msgIds y tamaños)
    async getCopySourceVideos(chatId, topicId = null) {
        const params = new URLSearchParams({ chatId: String(chatId) });
        if (topicId !== null && topicId !== undefined && String(topicId).trim() !== '' && String(topicId) !== 'null') {
            params.append('topicId', String(topicId));
        }
        const response = await apiFetch(`/copy_source_videos?${params.toString()}`);
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async startCopy(items) {
        const formData = new FormData();
        formData.append('itemsJson', JSON.stringify(items));
        const response = await apiFetch('/copy', { method: 'POST', body: formData });
        if (!response.ok) throw new Error(await readError(response));
        return await response.json();
    },

    async getCopyProgress() {
        try {
            const response = await apiFetch('/copy_progress');
            if (!response.ok) return null;
            return await response.json();
        } catch (e) {
            return null;
        }
    },

    createCopyProgressSource(onUpdate, onError) {
        return this._openProgressStream('/copy_progress/stream', onUpdate, onError);
    },

    async cancelCopy() {
        try {
            const response = await apiFetch('/cancel_copy', { method: 'POST' });
            return response.ok ? await response.json() : { ok: false };
        } catch (e) {
            return { ok: false };
        }
    },

    async clearCopies(mode = 'completed') {
        try {
            const formData = new FormData();
            formData.append('mode', mode);
            const response = await apiFetch('/clear_copies', { method: 'POST', body: formData });
            return response.ok ? await response.json() : { ok: false };
        } catch (e) {
            return { ok: false };
        }
    },

    // Consulta y resuelve el tamaño total de un vídeo (sumando partes) desde el backend
    async resolveVideoSize(chatId, videoName, topicId = null) {
        if (!chatId || !videoName) return { size: 0, parts: 1 };
        try {
            const params = new URLSearchParams({
                chatId: String(chatId),
                videoName: String(videoName)
            });
            if (topicId !== null && topicId !== undefined && String(topicId).trim() !== '' && String(topicId) !== 'null') {
                params.append('topicId', String(topicId));
            }
            const response = await apiFetch(`/video_size?${params.toString()}`);
            if (response.ok) {
                return await response.json();
            }
            return { size: 0, parts: 1 };
        } catch (e) {
            return { size: 0, parts: 1 };
        }
    },

    // Formato de bytes a KB / MB / GB
    formatBytes(bytes) {
        if (!bytes || bytes <= 0) return '0 B';
        if (bytes >= 1024 * 1024 * 1024) {
            return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
        }
        if (bytes >= 1024 * 1024) {
            return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
        }
        if (bytes >= 1024) {
            return `${(bytes / 1024).toFixed(0)} KB`;
        }
        return `${bytes} B`;
    },

    // Formato de velocidad
    formatSpeed(bytesPerSec) {
        if (!bytesPerSec || bytesPerSec <= 0) return '';
        if (bytesPerSec >= 1024 * 1024) {
            return `${(bytesPerSec / (1024 * 1024)).toFixed(1)} MB/s`;
        }
        return `${(bytesPerSec / 1024).toFixed(0)} KB/s`;
    },

    // "45 s" · "3 min 20 s" · "1 h 05 min"
    formatDuration(totalSeconds) {
        const s = Math.max(0, Math.round(totalSeconds));
        if (s < 1) return 'menos de 1 s';
        if (s < 60) return `${s} s`;
        if (s < 3600) return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`;
        return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} min`;
    },

    // El archivo lo lee el backend directamente del disco (elegido con el selector nativo)
    // Utiliza SSE en tiempo real para el seguimiento del progreso con fallback automático a polling HTTP
    async uploadFile(fileItem, categoryId, topicId, onProgress) {
        const key = fileItem.id;
        let active = true;
        const abortController = new AbortController();
        uploadAbortControllers.set(key, abortController);

        let eventSource = null;
        let pollInterval = null;

        const handleProgressData = (data) => {
            if (!active || !data) return;
            if (data.status === 'Cancelado') {
                abortController.abort();
                return;
            }
            if (data.status === 'Subiendo a Telegram') {
                const resto = (data.eta === null || data.eta === undefined)
                    ? 'calculando...'
                    : `quedan ${TelegramAPI.formatDuration(data.eta)}`;
                onProgress(`Subiendo... ${data.percent}% · ${resto}`, data);
            } else if (data.status && data.status.startsWith('Error:')) {
                onProgress('Fallo interno', data);
            } else {
                onProgress(data.status, data);
            }
        };

        const startPollingFallback = () => {
            if (pollInterval || !active) return;
            const poll = async () => {
                try {
                    const res = await apiFetch(`/progress/${encodeURIComponent(key)}`);
                    if (!active || !res.ok) return;
                    const data = await res.json();
                    handleProgressData(data);
                } catch (e) {
                    // errores temporales del sondeo: se ignoran
                }
            };
            pollInterval = setInterval(poll, 700);
            poll();
        };

        // Iniciar streaming SSE de progreso en tiempo real
        if (typeof EventSource !== 'undefined') {
            try {
                const sseUrl = `${API_BASE_URL}/progress/stream/${encodeURIComponent(key)}`;
                eventSource = new EventSource(sseUrl, { withCredentials: true });
                eventSource.onmessage = (event) => {
                    try {
                        const data = JSON.parse(event.data);
                        handleProgressData(data);
                        const st = data.status || '';
                        if (st === 'Completado' || st === 'Cancelado' || st.startsWith('Error:')) {
                            if (eventSource) {
                                eventSource.close();
                                eventSource = null;
                            }
                        }
                    } catch (e) {}
                };
                eventSource.onerror = () => {
                    // Si el streaming SSE se corta o falla, activar fallback a polling HTTP sin interrumpir la subida
                    if (eventSource) {
                        eventSource.close();
                        eventSource = null;
                    }
                    if (active && !pollInterval) {
                        startPollingFallback();
                    }
                };
            } catch (e) {
                startPollingFallback();
            }
        } else {
            startPollingFallback();
        }

        try {
            const formData = new FormData();
            formData.append('fileId', key);
            formData.append('transformedName', fileItem.transformedName);
            if (fileItem.innerName) formData.append('innerName', fileItem.innerName);
            formData.append('originalName', fileItem.originalName || '');
            formData.append('chatId', categoryId);
            formData.append('topicId', topicId || '');

            const response = await apiFetch('/upload', {
                method: 'POST',
                body: formData,
                signal: abortController.signal
            });
            if (response.ok) return await response.json();

            const message = await readError(response);
            const error = new Error(message);
            error.cancelled = (response.status === 409 && message === 'Cancelado');
            throw error;
        } catch (err) {
            if (abortController.signal.aborted || err.name === 'AbortError') {
                const cancelErr = new Error('Cancelado');
                cancelErr.cancelled = true;
                throw cancelErr;
            }
            throw err;
        } finally {
            active = false;
            if (eventSource) {
                try { eventSource.close(); } catch (e) {}
                eventSource = null;
            }
            if (pollInterval) {
                clearInterval(pollInterval);
                pollInterval = null;
            }
            uploadAbortControllers.delete(key);
        }
    }
};

window.TelegramAPI = TelegramAPI;