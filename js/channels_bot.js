// js/channels_bot.js — canales, bot, guía, acerca de y actualizaciones
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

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

