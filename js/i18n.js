// js/i18n.js
// Sistema de Internacionalización (i18n) para TeleVault
// Soporte multilingüe completo: Español (ES) e Inglés (EN)

(function () {
    const STORAGE_KEY = 'televault_lang';

    const translations = {
        es: {
            brand: {
                title: "TeleVault",
                tagline: "Gestor multimedia para Telegram"
            },
            header: {
                toggle_sidebar: "Comprimir/Descomprimir menú lateral",
                expand_sidebar: "Descomprimir menú lateral",
                collapse_sidebar: "Comprimir menú lateral",
                refresh: "Recargar página",
                theme: "Cambiar a modo claro / oscuro",
                theme_light: "Cambiar a modo claro",
                theme_dark: "Cambiar a modo oscuro",
                lang: "Cambiar idioma (ES/EN) · Switch language",
                guide: "Guía de Configuración y Uso",
                about: "Acerca de TeleVault, repositorio y contacto",
                update_available: "Nueva actualización disponible",
                bot_button_title: "Configurar bot de Telegram y ver estado de conexión",
                bot_config: "Configurar Bot",
                bot_checking: "Comprobando...",
                bot_syncing: "Sincronizando...",
                bot_connected: "Conectado",
                bot_not_configured: "Sin configurar",
                bot_error: "Error de conexión",
                shortcuts_hint: "Atajos de teclado: Alt+1 (Subidas), Alt+2 (Descargas), Alt+U o Ctrl+O (Seleccionar vídeos), Alt+T (Tema), Alt+L (Idioma), Esc (Cerrar modal)"
            },
            sidebar: {
                title: "Canales",
                refresh_title: "Actualizar lista de canales desde Telegram",
                rescan_all_title: "Actualización masiva / Reescanear todo",
                manage_title: "Gestionar canales",
                reorder_title: "Organizar canales y temas",
                save_order_title: "Guardar nuevo orden",
                reset_order_title: "Restablecer orden alfabético",
                move_up: "Subir posición",
                move_down: "Bajar posición",
                sort_az: "Ordenar A-Z",
                sort_za: "Ordenar Z-A",
                order_saved: "Orden de canales y temas guardado correctamente.",
                order_save_failed: "No se pudo guardar el orden de canales y temas en el servidor. Vuelve a intentarlo.",
                order_reset: "Orden restablecido alfabéticamente.",
                drag_handle_title: "Arrastra para mover",
                collapse_title: "Comprimir menú lateral",
                expand_title: "Descomprimir menú lateral",
                toggle_channel_title: "Haz clic para comprimir o descomprimir este canal",
                search_placeholder: "Buscar por título de vídeo o tema...",
                scanning: "Escaneando canales de Telegram...",
                no_channels: "No hay canales configurados",
                add_channel_btn: "➕ Añadir canal",
                download_all_topic: "Descargar todos los archivos",
                download_video: "Descargar video",
                channel_expand_title: "Haz clic para comprimir o descomprimir este canal"
            },
            tabs: {
                uploads: "Subidas",
                downloads: "Descargas",
                copies: "Copias"
            },
            status: {
                uploaded_ok: "Subido OK",
                previously_uploaded: "Subido Previamente",
                pending_upload: "Pendiente Subir",
                cancelled: "Cancelado",
                upload_error: "Error en subida",
                uploading_pct: "Subiendo {pct}%",
                pending: "Pendiente",
                queued: "En cola",
                downloading: "Descargando",
                merging: "Uniendo partes binarias...",
                finished_ok: "Finalizado OK",
                error: "Error"
            },
            uploads: {
                category_label: "Categoría:",
                select_category: "Selecciona Categoria...",
                no_channels_option: "-- No hay canales configurados --",
                subcategory_label: "SubCategoría:",
                select_subcategory: "Selecciona subcategoria",
                new_series: "¿Serie nueva?",
                name_label: "Nombre:",
                season_label: "Temp.:",
                total_seasons_label: "Total Temp.:",
                series_placeholder: "Ej: Agata y Lola",
                season_placeholder: "Ej: 1",
                total_seasons_placeholder: "Ej: 6",
                create_topic: "Crear Tema",
                create_topics_multi: "Crear {n} Temas",
                create_topic_title: "Crear nuevo tema en el canal",
                select_videos: "Seleccionar vídeo(s)…",
                upload_content: "Subir Contenido",
                cancel_upload: "Cancelar subida",
                retry: "Reintentar",
                clear_completed: "Limpiar Finalizados OK",
                clear_all: "Vaciar Tabla",
                fill_notice: "Rellena los campos obligatorios para habilitar la selección de archivos.",
                th_original: "Título Original",
                th_transformed: "Título Transformado",
                th_destination: "Destino",
                th_size: "Tamaño",
                th_status: "Estado",
                th_action: "Eliminar",
                th_original_title: "Haz clic para ordenar por título original",
                th_transformed_title: "Haz clic para ordenar por título transformado",
                th_dest_title: "Haz clic para ordenar por destino",
                th_size_title: "Haz clic para ordenar por tamaño",
                empty_title: "No hay vídeos seleccionados para subir",
                empty_desc: "Selecciona la categoría y pulsa 'Seleccionar vídeo(s)…' para añadir archivos a la lista.",
                status_queued: "En cola ⏳",
                status_uploading: "Subiendo a Telegram",
                status_completed: "Completado",
                status_cancelled: "Cancelado",
                status_error: "Error en subida",
                edit_title_tooltip: "Editar título transformado",
                delete_btn_title: "Eliminar archivo de la lista",
                delete_row_tooltip: "Eliminar archivo de la lista",
                part_badge: "Parte {current}/{total}",
                split_badge_tooltip: "Archivo original de {size}. Dividido automáticamente en {parts} partes binarias para cumplir con el límite de Telegram (2 GB).",
                clear_completed_title: "Limpiar de la tabla los archivos finalizados correctamente",
                no_completed_title: "No hay archivos subidos correctamente para limpiar",
                clear_all_title: "Vaciar todos los archivos de la tabla",
                empty_table_title: "La tabla está vacía",
                no_subcategories_found: "Sin coincidencias"
            },
            downloads: {
                download_content: "Descargar contenido",
                cancel_download: "Cancelar descarga",
                cancelling_download: "Cancelando descarga...",
                retry_download: "Reintentar",
                clear_completed: "Limpiar Finalizados OK",
                clear_all: "Vaciar Tabla",
                hint: "Selecciona vídeos marcando las casillas o añade desde Canales con el icono ⬇️",
                select_all_title: "Marcar / Desmarcar todos",
                th_video_file: "Vídeo / Archivo",
                th_dest_folder: "Carpeta Destino",
                th_size: "Tamaño",
                th_status_progress: "Estado / Progreso",
                th_action: "Acción",
                th_delete: "Eliminar",
                clear_completed_title: "Limpiar de la tabla los archivos descargados correctamente",
                clear_all_title: "Vaciar todos los archivos de la tabla de descargas",
                empty_title: "No hay descargas en la lista",
                empty_desc: "Haz clic en el icono de descarga junto a cualquier tema o vídeo en el panel lateral para añadirlo a esta lista.",
                uncheck_video: "Desmarcar este vídeo",
                check_video: "Marcar este vídeo para descargar",
                parts_count: "{count} partes",
                parts_tooltip: "Archivo fraccionado en {count} partes binarias en Telegram",
                dest_unassigned: "Se asignará al descargar",
                delete_row_tooltip: "Eliminar archivo de la lista",
                status_pending: "Pendiente",
                status_downloading: "Descargando",
                status_merging: "Uniendo partes binarias...",
                status_done: "Finalizado OK",
                status_cancelled: "Cancelado",
                status_error: "Error",
                remove_download_title: "Quitar de la cola",
                change_folder_title: "Cambiar carpeta de destino para este archivo",
                locked_msg: "Descarga en curso. Al finalizar se volverá a habilitar",
                select_at_least_one: "Selecciona al menos un vídeo de la tabla para descargar",
                cancel_active_title: "Cancelar descarga en curso",
                no_active_title: "No hay ninguna descarga en curso",
                retry_failed_title: "Reintentar descargas fallidas"
            },
            activity: {
                title: "Log de Actividad",
                title_tooltip: "Haz clic para alternar entre mostrar y ocultar el Log de Actividad",
                clear_log: "Limpiar Log"
            },
            modals: {
                close: "Cerrar",
                cancel: "Cancelar",
                yes: "Sí",
                no: "No",
                yes_delete: "Sí, eliminar",
                download_all: "Descargar todos",
                confirm_delete_title: "¿Estás seguro de eliminarlo?",
                confirm_delete_all_title: "¿Estás seguro de eliminar todos los archivos de la tabla?",
                confirm_delete_ok_title: "¿Estás seguro de eliminar los archivos subidos correctamente?",
                confirm_delete_download_title: "¿Estás seguro de eliminar este archivo de la lista de descargas?",
                confirm_delete_all_downloads_title: "¿Estás seguro de eliminar todas las descargas de la tabla?",
                confirm_delete_ok_downloads_title: "¿Estás seguro de eliminar las descargas finalizadas correctamente?",
                confirm_download_topic_title: "¿Deseas descargar todos los vídeos de este tema?",
                confirm_delete_channel_title: "¿Estás seguro de que deseas eliminar este canal?",
                channels: {
                    title: "⚙️ Gestión de Canales",
                    label_add: "Añadir canal o grupo de Telegram:",
                    input_placeholder: "Escribe para buscar o pega enlace (t.me/+...), @usuario o ID",
                    btn_add: "Añadir",
                    btn_add_invalid: "Introduce un canal válido donde el bot sea Administrador",
                    btn_help: "Ayuda",
                    btn_help_title: "Mostrar u ocultar ayuda sobre canales y permisos",
                    btn_detect: "Detectar canales del bot",
                    btn_detect_title: "Detectar canales donde has añadido al bot recientemente",
                    registered_title: "Canales registrados",
                    btn_rescan: "⚡ Reescanear todo",
                    btn_rescan_title: "Forzar un reescaneo completo y profundo de todos los canales",
                    btn_refresh_title: "Actualizar lista",
                    tutorial_link: "Ver tutorial completo sobre cómo añadir el bot a canales",
                    visible_label: "Visible",
                    hidden_label: "Oculto",
                    show_title: "Haz clic para mostrar en la aplicación",
                    hide_title: "Haz clic para ocultar de la aplicación",
                    delete_title: "Eliminar este canal"
                },
                bot: {
                    title: "🤖 Configuración del Bot de Telegram",
                    desc: "Para que TeleVault pueda conectarse a Telegram y gestionar tus canales, introduce el HTTP API Token de tu bot creado en @BotFather.",
                    step1: "1. Abre Telegram y escribe a @BotFather.",
                    step2: "2. Envía /newbot y elige un nombre y usuario (ej: MiUploader_bot).",
                    step3: "3. Copia el API token recibido y pégalo a continuación:",
                    tutorial_link: "Ver tutorial paso a paso con @BotFather y claves API",
                    token_label: "Token del Bot (HTTP API Token):",
                    token_placeholder: "Ej: 123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ",
                    toggle_vis_title: "Mostrar/Ocultar Token",
                    adv_summary: "Opciones avanzadas (API ID / API Hash opcionales)",
                    api_id_label: "TG_API_ID (opcional):",
                    api_id_placeholder: "Predeterminado del sistema",
                    api_hash_label: "TG_API_HASH (opcional):",
                    api_hash_placeholder: "Predeterminado del sistema",
                    btn_save: "Guardar y Conectar",
                    cloud_sync_title: "☁️ Sincronización en la Nube (Telegram Cloud)",
                    cloud_sync_desc: "Sincroniza tu caché de temas y canales en silencio a través de tu chat privado con el bot, permitiendo usar TeleVault en varios ordenadores sin esperas.",
                    cloud_linked: "🟢 Chat privado vinculado. Respaldo silencioso activado.",
                    cloud_not_linked: "🟡 Chat privado no vinculado todavía.",
                    cloud_instructions: "Para vincular tu chat: pulsa 'Generar código de emparejamiento' y envía /pair <código> a tu bot en Telegram. El código caduca en 10 minutos y solo sirve una vez.",
                    btn_open_bot_chat: "💬 Abrir chat con el bot en Telegram",
                    btn_cloud_backup: "📤 Subir copia a la nube ahora",
                    btn_cloud_restore: "📥 Restaurar copia desde la nube",
                    cloud_last_backup: "Última copia en la nube:",
                    cloud_local_cache: "Caché local:",
                    cloud_backup_success: "Copia de seguridad subida a Telegram con éxito.",
                    cloud_restore_success: "Caché restaurada desde Telegram con éxito.",
                    rescan_started: "Actualización masiva iniciada. Sincronizando todos los canales..."
                },
                guide: {
                    title: "📖 Guía de Configuración y Uso",
                    subtitle: "Aprende paso a paso cómo vincular tu bot, obtener tus claves de Telegram y gestionar tus canales en TeleVault.",
                    item1_title: "Crear un bot con @BotFather en Telegram",
                    item1_desc: "Obtén el Token de acceso obligatorio para que TeleVault funcione",
                    btn_go_bot_config: "Ir a Configurar Bot en TeleVault",
                    btn_shortcut_bot: "Abrir Configuración del Bot",
                    item2_title: "Crear u obtener TG_API_ID y TG_API_HASH en my.telegram.org",
                    item2_desc: "Credenciales de desarrollador MTProto para descargas de alta velocidad",
                    btn_go_adv_bot: "Abrir opciones avanzadas en Configurar Bot",
                    btn_shortcut_api: "Abrir Configuración MTProto",
                    item3_title: "Añadir el bot a canales de Telegram y permisos",
                    item3_desc: "Permisos necesarios para gestionar archivos, temas y vídeos",
                    btn_go_channels: "Abrir Gestión de Canales en TeleVault",
                    btn_shortcut_channels: "Abrir Gestión de Canales",
                    item4_title: "Crear un grupo con temas (Foros) y organización recomendada",
                    item4_desc: "Estructuración óptima de series por temporadas y películas por colecciones",
                    btn_shortcut_topics: "Ir a Gestión de Canales"
                },
                about: {
                    title: "🚀 Acerca de TeleVault",
                    obj_title: "💡 Objetivo del Proyecto",
                    obj_desc: "TeleVault es una herramienta diseñada para simplificar y automatizar por completo la gestión, el fraccionamiento inteligente en partes, la subida y la descarga masiva de contenido multimedia (series, temporadas, películas y vídeos) hacia y desde canales y foros de Telegram. Preserva fielmente la calidad, integridad y extensión original de tus archivos sin coste alguno y con control 100% local.",
                    repo_title: "Repositorio Oficial en GitHub",
                    repo_sub: "Ver código fuente, ramas y novedades del proyecto",
                    contact_note: "Si tienes cualquier duda, sugerencia de mejora, idea o incidencia, puedes contactar libremente por email (nigromante2004@gmail.com) o abrir una propuesta en GitHub."
                },
                updater: {
                    badge_update_available: "Nueva versión {ver}",
                    btn_check_update: "Buscar actualizaciones",
                    btn_checking: "Comprobando...",
                    up_to_date: "TeleVault está actualizado ({ver})",
                    update_found: "¡Nueva versión disponible: {ver}!",
                    modal_title: "Actualizar TeleVault",
                    current_ver_label: "Versión actual instalada:",
                    latest_ver_label: "Nueva versión disponible:",
                    release_notes_label: "Novedades de la versión:",
                    safety_title: "Instalación automática desactivada",
                    safety_desc: "Por seguridad, TeleVault ya no instala actualizaciones automáticamente hasta disponer de releases firmadas. Descarga la nueva versión manualmente desde GitHub Releases; tus canales, configuración y sesiones se conservan.",
                    btn_install: "Actualizar ahora (1 Clic)",
                    btn_cancel: "Ahora no",
                    installing_title: "Actualizando TeleVault...",
                    installing_desc: "Descargando e instalando la actualización oficial desde GitHub. Por favor, no cierres esta ventana.",
                    install_success: "¡Actualización completada con éxito! Reiniciando la aplicación...",
                    install_error: "Error durante la actualización",
                    reloading_in: "Recargando en {n}s...",
                    busy_uploads: "Hay subidas en curso. Espera a que finalicen antes de actualizar.",
                    busy_downloads: "Hay descargas en curso. Espera a que finalicen antes de actualizar."
                }
            },
            audit: {
                btn_label: "Auditar Carpeta",
                btn_tooltip: "Auditar carpeta local (eMule/Descargas) contra Telegram",
                modal_title: "Auditor de Carpeta Local (eMule / Descargas)",
                select_folder_label: "Carpeta a auditar:",
                select_folder_placeholder: "Selecciona una carpeta del equipo...",
                btn_browse: "Examinar...",
                check_recursive: "Escanear subcarpetas recursivamente",
                check_sequential: "Numerar episodios secuencialmente por temporada (01, 02...)",
                phase_scanning: "1. Explorando carpetas",
                phase_comparing: "2. Comparando con Telegram",
                btn_cancel_scan: "✖ Cancelar análisis",
                btn_start_scan: "Iniciar Auditoría",
                btn_scanning: "Auditando carpeta y comparando con Telegram...",
                btn_rescan: "Reescanear",
                metric_total: "Total Vídeos",
                metric_uploaded: "Ya en Telegram",
                metric_missing: "Faltan por Subir",
                metric_missing_size: "Tamaño a Subir",
                filter_missing: "Faltan por Subir",
                filter_all: "Todos",
                filter_uploaded: "Ya en Telegram",
                search_placeholder: "Filtrar por nombre de archivo o serie...",
                btn_select_all: "Seleccionar todos",
                btn_deselect_all: "Deseleccionar",
                th_file: "Archivo Local",
                th_status: "Estado en Telegram",
                th_destination: "Destino Propuesto",
                th_transformed: "Nombre Resultante",
                status_uploaded: "Ya en Telegram",
                status_missing: "Falta por subir",
                status_no_dest: "Sin destino identificado",
                split_notice: "Se dividirá en {parts} partes",
                initial_desc: "Selecciona una carpeta local de tu equipo para auditar tus vídeos contra los canales y temas configurados en Telegram.",
                no_files_found: "No se encontraron vídeos en la carpeta seleccionada.",
                btn_add_to_queue: "Añadir a la cola",
                btn_add_to_queue_count: "Añadir a la cola ({count})",
                btn_add_to_queue_zero: "Añadir a la cola",
                summary_selected: "{count} archivos seleccionados ({size})",
                added_log: "Se han añadido {count} archivo(s) desde la auditoría a la cola de subidas.",
                error_select_folder: "Error al seleccionar carpeta: {error}",
                error_scan: "Error durante la auditoría: {error}",
                error_queue: "Error al añadir archivos a la cola: {error}",
                dest_unassigned: "-- Asignar destino manualmente --",
                confidence_exact: "Confianza: exacto",
                confidence_probable: "Confianza: probable",
                confidence_doubtful: "Confianza: dudoso",
                manual_review: "Revisión manual",
                manual_review_hint: "Coincidencia dudosa: no se preselecciona; revísala y márcala manualmente si procede.",
                doubtful_count: "{count} coincidencia(s) dudosa(s) sin preseleccionar: requieren revisión manual.",
                report_omitted: "Omisiones del escaneo ({count})",
                report_errors: "Errores del escaneo ({count})",
                report_warnings: "Avisos del escaneo ({count})",
                report_more: "… y {count} más"
            },
            copies: {
                picker_title: "📋 Seleccionar vídeos de Telegram para copiar",
                toggle_picker_hide: "Ocultar selector",
                toggle_picker_show: "Mostrar selector",
                source_channel: "Canal Origen:",
                select_source_channel: "Selecciona canal origen...",
                source_topic: "Tema Origen:",
                all_topics: "Todos los temas",
                filter_placeholder: "Filtrar capítulos (ej: 1x, 2x05, doble...)",
                select_visible: "Marcar visibles",
                unselect_all: "Desmarcar",
                empty_source_hint: "Elige un canal origen para ver sus vídeos disponibles.",
                dest_channel: "Canal Destino:",
                select_dest_channel: "Selecciona canal destino...",
                dest_topic: "Tema Destino:",
                dest_topic_placeholder: "Buscar tema destino...",
                server_side_note: "⚡ Copia directa en servidores de Telegram (sin descargar ni re-subir). Se conserva el archivo original y puedes editar cada título abajo antes de copiar.",
                add_to_queue: "Añadir marcados a Copias",
                start_copy: "Copiar Seleccionados",
                retry_copy: "Reintentar",
                cancel_copy: "Cancelar copia",
                cancelling_copy: "Cancelando copia...",
                clear_completed: "Limpiar Finalizados OK",
                clear_completed_title: "Limpiar de la tabla las copias finalizadas correctamente",
                clear_all: "Vaciar Tabla",
                clear_all_title: "Vaciar todos los elementos de la tabla de copias",
                select_all_title: "Marcar / Desmarcar todos",
                th_source: "Vídeo Origen",
                th_target: "Nombre Destino (Editable)",
                th_destination: "Destino",
                th_size: "Tamaño",
                th_status: "Estado",
                th_delete: "Eliminar",
                empty_title: "No hay copias en la cola",
                empty_desc: "Selecciona un canal origen y un destino arriba, marca los capítulos que quieras y pulsa 'Añadir marcados a Copias'."
            }
        },
        en: {
            brand: {
                title: "TeleVault",
                tagline: "Multimedia Manager for Telegram"
            },
            header: {
                toggle_sidebar: "Collapse/Expand sidebar",
                expand_sidebar: "Expand sidebar",
                collapse_sidebar: "Collapse sidebar",
                refresh: "Reload page",
                theme: "Switch light / dark theme",
                theme_light: "Switch to light theme",
                theme_dark: "Switch to dark theme",
                lang: "Switch language (ES/EN)",
                guide: "Setup & User Guide",
                about: "About TeleVault, repository & contact",
                update_available: "New update available",
                bot_button_title: "Configure Telegram bot and view connection status",
                bot_config: "Configure Bot",
                bot_checking: "Checking...",
                bot_syncing: "Syncing...",
                bot_connected: "Connected",
                bot_not_configured: "Not configured",
                bot_error: "Connection error",
                shortcuts_hint: "Keyboard shortcuts: Alt+1 (Uploads), Alt+2 (Downloads), Alt+U or Ctrl+O (Select videos), Alt+T (Theme), Alt+L (Language), Esc (Close modal)"
            },
            sidebar: {
                title: "Channels",
                refresh_title: "Refresh channels list from Telegram",
                rescan_all_title: "Full Rescan / Refresh All",
                manage_title: "Manage channels",
                reorder_title: "Organize channels and topics",
                save_order_title: "Save new order",
                reset_order_title: "Reset to alphabetical order",
                move_up: "Move up",
                move_down: "Move down",
                sort_az: "Sort A-Z",
                sort_za: "Sort Z-A",
                order_saved: "Channel and topic order saved successfully.",
                order_save_failed: "Could not save the channel and topic order on the server. Please try again.",
                order_reset: "Order reset to alphabetical.",
                drag_handle_title: "Drag to reorder",
                collapse_title: "Collapse sidebar",
                expand_title: "Expand sidebar",
                toggle_channel_title: "Click to collapse or expand this channel",
                search_placeholder: "Search by video title or topic...",
                scanning: "Scanning Telegram channels...",
                no_channels: "No channels configured",
                add_channel_btn: "➕ Add channel",
                download_all_topic: "Download all files",
                download_video: "Download video",
                channel_expand_title: "Click to collapse or expand this channel"
            },
            tabs: {
                uploads: "Uploads",
                downloads: "Downloads",
                copies: "Copies"
            },
            status: {
                uploaded_ok: "Uploaded OK",
                previously_uploaded: "Previously Uploaded",
                pending_upload: "Pending Upload",
                cancelled: "Cancelled",
                upload_error: "Upload error",
                uploading_pct: "Uploading {pct}%",
                pending: "Pending",
                queued: "Queued",
                downloading: "Downloading",
                merging: "Merging binary parts...",
                finished_ok: "Finished OK",
                error: "Error"
            },
            uploads: {
                category_label: "Category:",
                select_category: "Select Category...",
                no_channels_option: "-- No channels configured --",
                subcategory_label: "SubCategory:",
                select_subcategory: "Select subcategory",
                new_series: "New series?",
                name_label: "Name:",
                season_label: "Season:",
                total_seasons_label: "Total Seasons:",
                series_placeholder: "E.g.: Agatha and Lola",
                season_placeholder: "E.g.: 1",
                total_seasons_placeholder: "E.g.: 6",
                create_topic: "Create Topic",
                create_topics_multi: "Create {n} Topics",
                create_topic_title: "Create new topic in channel",
                select_videos: "Select video(s)…",
                upload_content: "Upload Content",
                cancel_upload: "Cancel upload",
                retry: "Retry",
                clear_completed: "Clear Completed OK",
                clear_all: "Clear Table",
                fill_notice: "Fill in required fields to enable file selection.",
                th_original: "Original Title",
                th_transformed: "Transformed Title",
                th_destination: "Destination",
                th_size: "Size",
                th_status: "Status",
                th_action: "Delete",
                th_original_title: "Click to sort by original title",
                th_transformed_title: "Click to sort by transformed title",
                th_dest_title: "Click to sort by destination",
                th_size_title: "Click to sort by size",
                empty_title: "No videos selected for upload",
                empty_desc: "Select a category and click 'Select video(s)…' to add files to the list.",
                status_queued: "Queued ⏳",
                status_uploading: "Uploading to Telegram",
                status_completed: "Completed",
                status_cancelled: "Cancelled",
                status_error: "Upload error",
                edit_title_tooltip: "Edit transformed title",
                delete_btn_title: "Remove file from list",
                delete_row_tooltip: "Remove file from list",
                part_badge: "Part {current}/{total}",
                split_badge_tooltip: "Original file of {size}. Automatically split into {parts} binary parts to comply with Telegram's 2 GB limit.",
                clear_completed_title: "Clear successfully uploaded files from the table",
                no_completed_title: "No successfully uploaded files to clear",
                clear_all_title: "Clear all files from the table",
                empty_table_title: "The table is empty",
                no_subcategories_found: "No matches found"
            },
            downloads: {
                download_content: "Download content",
                cancel_download: "Cancel download",
                cancelling_download: "Cancelling download...",
                retry_download: "Retry",
                clear_completed: "Clear Finished OK",
                clear_all: "Clear Table",
                hint: "Select videos by checking the boxes or add from Channels with the ⬇️ icon",
                select_all_title: "Check / Uncheck all",
                th_video_file: "Video / File",
                th_dest_folder: "Destination Folder",
                th_size: "Size",
                th_status_progress: "Status / Progress",
                th_action: "Action",
                th_delete: "Delete",
                clear_completed_title: "Clear successfully downloaded files from the table",
                clear_all_title: "Clear all files from the downloads table",
                empty_title: "No downloads in the list",
                empty_desc: "Click the download icon next to any topic or video in the sidebar to add it to this list.",
                uncheck_video: "Uncheck this video",
                check_video: "Check this video to download",
                parts_count: "{count} parts",
                parts_tooltip: "File split into {count} binary parts in Telegram",
                dest_unassigned: "Will be assigned on download",
                delete_row_tooltip: "Remove file from list",
                status_pending: "Pending",
                status_downloading: "Downloading",
                status_merging: "Merging binary parts...",
                status_done: "Finished OK",
                status_cancelled: "Cancelled",
                status_error: "Error",
                remove_download_title: "Remove from queue",
                change_folder_title: "Change destination folder for this file",
                locked_msg: "Download in progress. Will be re-enabled upon completion",
                select_at_least_one: "Select at least one video from the table to download",
                cancel_active_title: "Cancel download in progress",
                no_active_title: "No active download in progress",
                retry_failed_title: "Retry failed downloads"
            },
            activity: {
                title: "Activity Log",
                title_tooltip: "Click to toggle between showing and hiding the Activity Log",
                clear_log: "Clear Log"
            },
            modals: {
                close: "Close",
                cancel: "Cancel",
                yes: "Yes",
                no: "No",
                yes_delete: "Yes, delete",
                download_all: "Download all",
                confirm_delete_title: "Are you sure you want to delete it?",
                confirm_delete_all_title: "Are you sure you want to remove all files from the table?",
                confirm_delete_ok_title: "Are you sure you want to remove successfully uploaded files?",
                confirm_delete_download_title: "Are you sure you want to remove this file from the downloads list?",
                confirm_delete_all_downloads_title: "Are you sure you want to remove all downloads from the table?",
                confirm_delete_ok_downloads_title: "Are you sure you want to remove successfully finished downloads?",
                confirm_download_topic_title: "Do you want to download all videos from this topic?",
                confirm_delete_channel_title: "Are you sure you want to delete this channel?",
                channels: {
                    title: "⚙️ Channels Management",
                    label_add: "Add Telegram channel or group:",
                    input_placeholder: "Type to search or paste link (t.me/+...), @username or ID",
                    btn_add: "Add",
                    btn_add_invalid: "Enter a valid channel where the bot is Administrator",
                    btn_help: "Help",
                    btn_help_title: "Show or hide help on channels and permissions",
                    btn_detect: "Detect bot channels",
                    btn_detect_title: "Detect channels where you recently added the bot",
                    registered_title: "Registered channels",
                    btn_rescan: "⚡ Full Rescan",
                    btn_rescan_title: "Force a complete and deep rescan of all channels",
                    btn_refresh_title: "Refresh list",
                    tutorial_link: "View full tutorial on adding bot to channels",
                    visible_label: "Visible",
                    hidden_label: "Hidden",
                    show_title: "Click to show in application",
                    hide_title: "Click to hide in application",
                    delete_title: "Delete this channel"
                },
                bot: {
                    title: "🤖 Telegram Bot Setup",
                    desc: "To allow TeleVault to connect to Telegram and manage your channels, enter the HTTP API Token of your bot created in @BotFather.",
                    step1: "1. Open Telegram and message @BotFather.",
                    step2: "2. Send /newbot and choose a name and username (e.g., MyUploader_bot).",
                    step3: "3. Copy the received API token and paste it below:",
                    tutorial_link: "View step-by-step tutorial with @BotFather and API keys",
                    token_label: "Bot Token (HTTP API Token):",
                    token_placeholder: "E.g.: 123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ",
                    toggle_vis_title: "Show/Hide Token",
                    adv_summary: "Advanced options (optional API ID / API Hash)",
                    api_id_label: "TG_API_ID (optional):",
                    api_id_placeholder: "System default",
                    api_hash_label: "TG_API_HASH (optional):",
                    api_hash_placeholder: "System default",
                    btn_save: "Save & Connect",
                    cloud_sync_title: "☁️ Cloud Synchronization (Telegram Cloud)",
                    cloud_sync_desc: "Silently sync your topics and channels cache via your private bot chat, allowing you to use TeleVault across multiple PCs without waiting.",
                    cloud_linked: "🟢 Private chat linked. Silent backup enabled.",
                    cloud_not_linked: "🟡 Private chat not linked yet.",
                    cloud_instructions: "To link your chat: click 'Generate pairing code' and send /pair <code> to your bot on Telegram. The code expires in 10 minutes and works only once.",
                    btn_open_bot_chat: "💬 Open chat with bot in Telegram",
                    btn_cloud_backup: "📤 Backup to Cloud Now",
                    btn_cloud_restore: "📥 Restore from Cloud",
                    cloud_last_backup: "Last cloud backup:",
                    cloud_local_cache: "Local cache:",
                    cloud_backup_success: "Backup uploaded to Telegram successfully.",
                    cloud_restore_success: "Cache restored from Telegram successfully.",
                    rescan_started: "Full rescan started. Syncing all channels..."
                },
                guide: {
                    title: "📖 Setup & User Guide",
                    subtitle: "Learn step-by-step how to link your bot, get your Telegram keys, and manage channels in TeleVault.",
                    item1_title: "Create a bot with @BotFather in Telegram",
                    item1_desc: "Obtain the required access Token for TeleVault to operate",
                    btn_go_bot_config: "Go to Configure Bot in TeleVault",
                    btn_shortcut_bot: "Open Bot Settings",
                    item2_title: "Create or get TG_API_ID and TG_API_HASH on my.telegram.org",
                    item2_desc: "MTProto developer credentials for high-speed downloads",
                    btn_go_adv_bot: "Open advanced options in Configure Bot",
                    btn_shortcut_api: "Open MTProto Settings",
                    item3_title: "Add bot to Telegram channels and permissions",
                    item3_desc: "Required permissions to manage files, topics, and videos",
                    btn_go_channels: "Open Channels Management in TeleVault",
                    btn_shortcut_channels: "Open Channels Management",
                    item4_title: "Create a group with topics (Forums) and recommended organization",
                    item4_desc: "Optimal organization of series by seasons and movies by collections",
                    btn_shortcut_topics: "Go to Channels Management"
                },
                about: {
                    title: "🚀 About TeleVault",
                    obj_title: "💡 Project Goal",
                    obj_desc: "TeleVault is a tool designed to simplify and fully automate the management, intelligent part-splitting, bulk upload, and mass download of multimedia content to and from Telegram channels and forums. It faithfully preserves the original quality, integrity, and extension of your files with 100% local control at no cost.",
                    repo_title: "Official GitHub Repository",
                    repo_sub: "View source code, branches, and release updates",
                    contact_note: "If you have questions, improvement ideas, or issues, feel free to contact by email (nigromante2004@gmail.com) or open an issue on GitHub."
                },
                updater: {
                    badge_update_available: "New version {ver}",
                    btn_check_update: "Check for updates",
                    btn_checking: "Checking...",
                    up_to_date: "TeleVault is up to date ({ver})",
                    update_found: "New version available: {ver}!",
                    modal_title: "Update TeleVault",
                    current_ver_label: "Current installed version:",
                    latest_ver_label: "New version available:",
                    release_notes_label: "Release notes:",
                    safety_title: "Automatic installation disabled",
                    safety_desc: "For safety, TeleVault no longer installs updates automatically until signed releases are available. Download the new version manually from GitHub Releases; your channels, configuration and sessions are preserved.",
                    btn_install: "Update now (1 Click)",
                    btn_cancel: "Not now",
                    installing_title: "Updating TeleVault...",
                    installing_desc: "Downloading and installing official release from GitHub. Please do not close this window.",
                    install_success: "Update completed successfully! Restarting application...",
                    install_error: "Error during update",
                    reloading_in: "Reloading in {n}s...",
                    busy_uploads: "There are active uploads. Please wait for them to complete before updating.",
                    busy_downloads: "There are active downloads. Please wait for them to complete before updating."
                }
            },
            audit: {
                btn_label: "Audit Folder",
                btn_tooltip: "Audit local folder (eMule/Downloads) against Telegram",
                modal_title: "Local Folder Auditor (eMule / Downloads)",
                select_folder_label: "Folder to audit:",
                select_folder_placeholder: "Select a folder on your computer...",
                btn_browse: "Browse...",
                check_recursive: "Scan subfolders recursively",
                check_sequential: "Number episodes sequentially per season (01, 02...)",
                phase_scanning: "1. Scanning folders",
                phase_comparing: "2. Comparing with Telegram",
                btn_cancel_scan: "✖ Cancel scan",
                btn_start_scan: "Start Audit",
                btn_scanning: "Auditing folder and comparing with Telegram...",
                btn_rescan: "Rescan",
                metric_total: "Total Videos",
                metric_uploaded: "Already on Telegram",
                metric_missing: "Missing / To Upload",
                metric_missing_size: "Size to Upload",
                filter_missing: "Missing / To Upload",
                filter_all: "All",
                filter_uploaded: "Already on Telegram",
                search_placeholder: "Filter by file name or series...",
                btn_select_all: "Select all",
                btn_deselect_all: "Deselect",
                th_file: "Local File",
                th_status: "Status on Telegram",
                th_destination: "Proposed Destination",
                th_transformed: "Resulting Name",
                status_uploaded: "Already on Telegram",
                status_missing: "Missing / To upload",
                status_no_dest: "No destination found",
                split_notice: "Will split into {parts} parts",
                initial_desc: "Select a local folder on your computer to audit its videos against channels and topics configured in Telegram.",
                no_files_found: "No video files found in the selected folder.",
                btn_add_to_queue: "Add to Queue",
                btn_add_to_queue_count: "Add to Queue ({count})",
                btn_add_to_queue_zero: "Add to Queue",
                summary_selected: "{count} files selected ({size})",
                added_log: "Added {count} file(s) from audit to the upload queue.",
                error_select_folder: "Error selecting folder: {error}",
                error_scan: "Error during audit scan: {error}",
                error_queue: "Error adding files to queue: {error}",
                dest_unassigned: "-- Assign destination manually --",
                confidence_exact: "Confidence: exact",
                confidence_probable: "Confidence: probable",
                confidence_doubtful: "Confidence: doubtful",
                manual_review: "Manual review",
                manual_review_hint: "Doubtful match: not preselected; review it and check it manually if appropriate.",
                doubtful_count: "{count} doubtful match(es) not preselected: they require manual review.",
                report_omitted: "Scan omissions ({count})",
                report_errors: "Scan errors ({count})",
                report_warnings: "Scan warnings ({count})",
                report_more: "… and {count} more"
            },
            copies: {
                picker_title: "📋 Select Telegram videos to copy",
                toggle_picker_hide: "Hide picker",
                toggle_picker_show: "Show picker",
                source_channel: "Source Channel:",
                select_source_channel: "Select source channel...",
                source_topic: "Source Topic:",
                all_topics: "All topics",
                filter_placeholder: "Filter episodes (e.g.: 1x, 2x05, double...)",
                select_visible: "Select visible",
                unselect_all: "Unselect",
                empty_source_hint: "Choose a source channel to view available videos.",
                dest_channel: "Destination Channel:",
                select_dest_channel: "Select destination channel...",
                dest_topic: "Destination Topic:",
                dest_topic_placeholder: "Search destination topic...",
                server_side_note: "⚡ Direct server-side copy on Telegram (no download or re-upload). You can edit each target title below before copying.",
                add_to_queue: "Add selected to Copies",
                start_copy: "Copy Selected",
                retry_copy: "Retry",
                cancel_copy: "Cancel copy",
                cancelling_copy: "Cancelling copy...",
                clear_completed: "Clear Finished OK",
                clear_completed_title: "Remove successfully finished copies from table",
                clear_all: "Clear Table",
                clear_all_title: "Remove all items from copies table",
                select_all_title: "Check / Uncheck all",
                th_source: "Source Video",
                th_target: "Target Name (Editable)",
                th_destination: "Destination",
                th_size: "Size",
                th_status: "Status",
                th_delete: "Delete",
                empty_title: "No copies in queue",
                empty_desc: "Choose a source channel and destination above, check the videos you want and click 'Add selected to Copies'."
            }
        }
    };

    let currentLang = 'es';

    function resolveKey(obj, path) {
        if (!path || !obj) return null;
        const parts = path.split('.');
        let curr = obj;
        for (const p of parts) {
            if (curr && typeof curr === 'object' && p in curr) {
                curr = curr[p];
            } else {
                return null;
            }
        }
        return curr;
    }

    const TeleVaultI18n = {
        init() {
            let saved = null;
            try {
                saved = localStorage.getItem(STORAGE_KEY);
            } catch (e) {}

            if (!saved) {
                const navLang = (navigator.language || navigator.userLanguage || '').toLowerCase();
                saved = navLang.startsWith('en') ? 'en' : 'es';
            }

            this.setLanguage(saved, false);
        },

        getLanguage() {
            return currentLang;
        },

        setLanguage(lang, persist = true) {
            currentLang = (lang === 'en') ? 'en' : 'es';
            if (persist) {
                try {
                    localStorage.setItem(STORAGE_KEY, currentLang);
                } catch (e) {}
            }

            if (document.documentElement) {
                document.documentElement.lang = currentLang;
            }

            this.applyTranslations();

            // Despachar evento global para que app.js actualice estados dinámicos
            try {
                window.dispatchEvent(new CustomEvent('televault:langchange', { detail: { lang: currentLang } }));
            } catch (e) {}
        },

        toggleLanguage() {
            const next = currentLang === 'es' ? 'en' : 'es';
            this.setLanguage(next, true);
            return next;
        },

        t(key, fallback = '', params = null) {
            const dict = translations[currentLang] || translations.es;
            let val = resolveKey(dict, key);
            if (val === null || val === undefined) {
                val = resolveKey(translations.es, key);
            }
            if (val === null || val === undefined) {
                val = fallback || key;
            }

            if (params && typeof params === 'object') {
                for (const [k, v] of Object.entries(params)) {
                    val = val.replace(new RegExp(`\\{${k}\\}`, 'g'), v);
                }
            }
            return val;
        },

        // Pluralización sencilla ES/EN: clave_one / clave_other con {count}
        tn(key, count, params = null) {
            const suffix = count === 1 ? '_one' : '_other';
            return this.t(key + suffix, this.t(key, '', params),
                { ...(params || {}), count });
        },

        applyTranslations(root = document) {
            // 1. Textos directos o en elementos con data-i18n
            root.querySelectorAll('[data-i18n]').forEach(el => {
                const key = el.getAttribute('data-i18n');
                const trans = this.t(key);
                if (!trans) return;

                // Si el elemento contiene un .btn-text interno, actualizar solo el texto de dicho span
                const btnText = el.querySelector('.btn-text');
                if (btnText) {
                    btnText.textContent = trans;
                } else {
                    el.textContent = trans;
                }
            });

            // 2. Atributos title
            root.querySelectorAll('[data-i18n-title]').forEach(el => {
                const key = el.getAttribute('data-i18n-title');
                const trans = this.t(key);
                if (trans) el.setAttribute('title', trans);
            });

            // 3. Atributos placeholder
            root.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
                const key = el.getAttribute('data-i18n-placeholder');
                const trans = this.t(key);
                if (trans) el.setAttribute('placeholder', trans);
            });

            // 4. Atributos aria-label
            root.querySelectorAll('[data-i18n-aria-label]').forEach(el => {
                const key = el.getAttribute('data-i18n-aria-label');
                const trans = this.t(key);
                if (trans) el.setAttribute('aria-label', trans);
            });

            // 5. Actualizar etiqueta del botón de idioma
            const langLabel = document.getElementById('langCurrentText');
            if (langLabel) {
                langLabel.textContent = currentLang.toUpperCase();
            }
        }
    };

    window.TeleVaultI18n = TeleVaultI18n;

    // Inicializar al cargar el script o el DOM
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => TeleVaultI18n.init());
    } else {
        TeleVaultI18n.init();
    }
})();
