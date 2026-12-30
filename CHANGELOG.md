# Changelog

## [3.19.2] - 2026-12-30

### Añadido
- **Nombre limpio de las películas al subirlas:** el nombre del release se
  reduce a `Título (Año).mkv` antes de enviarlo. Se quitan dominios y grupos
  (`(filibusteros.com)`, `x264-AC3`), corchetes, y los tags de calidad,
  fuente, códec, audio e idioma; los paréntesis que solo llevan ficha técnica
  desaparecen y los que son parte del título se quedan. Si el nombre no trae
  año, no se inventa: sale sin paréntesis.
- **Marca de versión conservada:** `(V.E.)`, `(V.O.)`, `(V.O.S.)` y
  `(V.O.S.E.)` sobreviven a la limpieza y se colocan al final del nombre
  (`Dune (2021) (V.E.).mkv`), en mayúsculas canónicas.
- **El año se detecta con cuidado:** `1917 (2019)` y `2012 (2009)` conservan
  su año real y su número como título, y `Blade Runner 2049 (2017)` no toma
  2049 por año.
- Nuevos módulos `backend/titles.py` y `js/titles.js` con la misma lógica
  (el test `tests/test_fase16_nombres.py` comprueba con Node que las dos dan
  exactamente el mismo resultado).
- El nombre sugerido en la auditoría de películas también sale limpio y en
  `.mkv`; el resultado incluye `source_name` con el nombre original.

### Cambiado
- Las películas fraccionadas pasan a llamarse `Título (Año).7z.001`,
  `.002`… en lugar de arrastrar el nombre del release.

## [3.19.1] - 2026-12-30

### Cambiado
- **Clave de firma nueva:** `backend/release_public_key.pem` pasa a la clave
  Ed25519 nueva. La anterior se perdió sin respaldo, así que esta versión hay
  que instalarla a mano una última vez; a partir de ella la actualización
  automática vuelve a funcionar con la clave nueva.
- Sin cambios de comportamiento respecto a la 3.19.0.

## [3.19.0] - 2026-12-30

### Añadido
- **Contenedor 7z sin comprimir para archivos grandes:** lo que supera
  1950 MiB ya no se sube como corte crudo de bytes (`.mp4.001`), que
  ningún reproductor sabe encadenar, sino dentro de un `.7z` en modo
  guardar (codificador *Copy*, sin recomprimir) partido en volúmenes
  `Peli.7z.001`, `.002`… Reproductores que reconocen conjuntos multiparte
  (TeveFlipe) los tratan como una sola película y reproducen de corrido.
  El contenedor se compone al vuelo (cabecera + archivo + índice): no se
  escribe un `.7z` de 5 GB en disco. Nuevo módulo `backend/sevenzip.py`
  (escritor y lector propios, sin dependencias) y `backend/archive_split.py`
  (planificación de volúmenes y nombres).
- **Películas siempre en `.mkv`:** al subir una película se cambia la
  extensión a `.mkv` (si ya la tiene, se deja igual). Es un renombrado,
  no una conversión: el contenido se envía sin tocar. Las series
  conservan su `.mp4`.

### Cambiado
- **Descarga:** tras unir los volúmenes y verificar el SHA-256 del
  conjunto, si el resultado es un `.7z` en modo guardar se extrae el
  vídeo (comprobando su CRC32) y se guarda con su nombre y extensión
  originales. Los fragmentados antiguos (`.mp4.001`) se siguen uniendo
  como siempre.
- **Nombres base:** `Peli.7z.001` agrupa como `Peli` en el catálogo, la
  descarga, la copia y la auditoría.
- **Auditoría y cola:** los archivos grandes auditados se encolan con el
  mismo esquema de volúmenes 7z que los elegidos con el selector.
- Textos de la interfaz (ES/EN) actualizados: se habla de volúmenes 7z
  sin comprimir, no de partes binarias.

### Notas
- Los archivos ya subidos como `.mp4.001` no cambian: siguen
  descargándose y uniéndose bien, pero para verlos en TeveFlipe hay que
  volver a subirlos.
- 10 tests nuevos en `tests/test_fase15_contenedor7z.py` (ida y vuelta
  del contenedor, volúmenes, manifiesto, extracción y nombres).

## [3.18.1] - 2026-12-14

### Corregido
- **Subidas rotas tras el refactor modular:** en `transfers.py` el
  `UploadState` local se llamaba `state` y sombreaba el módulo
  compartido `core as state`, así que `state.client.get_entity`
  lanzaba `AttributeError` en cada subida (también desde Auditoría
  de carpeta). El parámetro/local pasa a `upload_state`; barrido de
  todo el backend sin otros casos. Test de regresión con cliente
  falso cubriendo `run_upload` y `upload_with_retries`.

## [3.18.0] - 2026-12-14

### Cambiado
- **Frontend modular (Fase 14):** `js/app.js` (7.431 líneas) se parte
  en scripts clásicos por dominio cargados en orden desde
  `index.html`, sin bundler ni cambio de comportamiento: `app.js`
  (estado y elementos), `sidebar.js`, `form.js`, `downloads.js`,
  `copies.js`, `uploads.js`, `channels_bot.js`, `audit.js` y
  `main.js` (arranque). Comparten ámbito global como antes dentro
  del cierre de `DOMContentLoaded`; los scripts se cargan al final
  del body, tras el overlay y la región aria-live.

## [3.17.0] - 2026-12-14

### Cambiado
- **Backend modular (Fase 13):** `backend/main.py` (4.957 líneas) se
  parte en módulos por dominio sin cambio de comportamiento: `core`
  (configuración, logging y estado compartido), `store` (caché,
  config y canales), `cloud_bot` (nube y bot), `sync` (escaneo y
  grupos), `transfers` (validación y subidas) y rutas por dominio
  (`routes_core`, `routes_cloud_upload`, `routes_audit`,
  `routes_download`, `routes_copy`) registradas en el orden
  original. `main.py` queda como composición y arranque (187
  líneas) y `telegram_service` como fachada de compatibilidad.

## [3.16.6] - 2026-12-14

### Corregido
- **Orden de episodios en listas:** el comparador de títulos quitaba
  el primer dígito a episodios de tres cifras (1x101 se ordenaba como
  1x01), dejando la lista 1x100, 1x01, 1x101, 1x02... Ahora sidebar
  de temas, vídeos directos, selector de copias, subidas, descargas
  de tema y auditoría ordenan por serie, temporada y episodio
  numéricos (S01E02 antes que 1x10, «Keroro 103» absoluto como
  T1E103, Cap.401 como 4x01), con las partes multipart tras su
  episodio y desempate natural por nombre.

## [3.16.5] - 2026-12-13

### Corregido
- **Límite de lote de 200 a 1000 elementos:** copiar una serie
  completa (233 capítulos de Keroro) era rechazado con «Demasiados
  elementos (máx. 200)». El tope compartido de copias, descargas y
  preparación de cola desde auditoría sube a 1000, igual que el
  selector de archivos para subidas, manteniendo protección
  anti-abuso y un mensaje claro si se supera (divide la selección).
  El arrastrar y soltar conserva su límite propio de 100 archivos /
  20 GB por ser copia temporal local.

## [3.16.4] - 2026-12-13

### Corregido
- **Numeración absoluta desde el 100:** un número suelto de 3 dígitos
  es siempre el episodio completo, nunca concatenación de temporada.
  «Keroro 103» en Temporada 1 ahora sale «1x103» (antes «1x03»),
  igual 101 -> 1x101 y 110 -> 1x110, en copias, subidas y auditoría.
  Cambio de comportamiento: «Serie 401» suelto en Temporada 4 pasa a
  ser el episodio 401; la concatenación solo se mantiene con prefijo
  explícito Cap/Ep (Cap.401 -> 4x01, Cap.104 -> 1x04). S01E04, 1x01,
  resoluciones y años intactos.

## [3.16.3] - 2026-12-13

### Corregido
- **Numeración absoluta de episodios:** al copiar o subir archivos tipo
  «Keroro 002 - título.avi» a un tema de Temporada 1, el destino salía
  siempre «1x01». Ahora `0xx` es el episodio absoluto 1-99 y un número
  de 3 dígitos que no empieza por la temporada destino es absoluto
  (230 en T1 -> 1x230), saltando resoluciones. Se mantiene la
  concatenación existente cuando empieza por la temporada (101 en T1
  -> 1x01, 401 en T4 -> 4x01, Cap.104 -> 1x04) y el episodio 00 deja
  de producirse («100» en T1 -> 1x100). La auditoría reconoce también
  `0xx` sin carpeta de temporada.

## [3.16.2] - 2026-12-13

### Corregido
- **Paquete Windows:** el frontend empaquetado vive en `_internal/` junto
  al exe (PyInstaller onedir); la resolución de rutas frozen ahora lo
  busca ahí y deja de responder «index.html no encontrado».

## [3.16.1] - 2026-12-13

### Actualizado
- **Dependencias (Dependabot):** Telethon 1.46.0, cryptography >=51,<52,
  uvicorn >=0.54, python-multipart >=0.0.32 y cryptg opcional >=0.5.2,
  con `requirements.lock` universal regenerado con hashes y verificado
  con instalación limpia `--require-hashes`.
- Pendiente manual: actualizar GitHub Actions a v7
  (checkout/setup-node/setup-python) en `.github/workflows/ci.yml`;
  Muse no tiene permiso de workflows. El workflow de paquete Windows
  propuesto ya usa v7.

## [3.16.0] - 2026-12-13

### Añadido
- **Paquete Windows autónomo sin Python ni Git:** `TeleVault.spec`
  (PyInstaller onedir), `build_windows.bat` y `tools/build_windows.py`
  generan `dist/TeleVault/TeleVault.exe` con frontend junto al ejecutable
  y datos escribibles en `data/`. Detección frozen en `backend/paths.py`
  sin cambiar el modo desarrollo. Workflow de compilación propuesto en
  `docs/ci-windows-build.yml.txt` para copiar a `.github/workflows/`.

## [3.15.0] - 2026-12-13

### Añadido
- **i18n completa:** guía integrada bilingüe ES/EN (`data-i18n-html` con
  HTML estático propio del diccionario) y mensajes dinámicos de la
  interfaz por claves `dyn.*` con parámetros, en vez de texto español
  hardcodeado. Test de paridad de claves ES/EN y de claves referenciadas
  sin definir.

## [3.14.0] - 2026-12-13

### Añadido
- **Onboarding:** `start.sh` para Linux/macOS (entorno virtual, lock con
  hashes, comprobación de salud antes de abrir el navegador), guía de
  instalación sin Git desde el zip de una release en el README y
  `docs/FAQ.md` con errores frecuentes.

## [3.13.0] - 2026-12-13

### Mejorado
- **Accesibilidad:** focus trap con restauración de foco en modales,
  tabs navegables con flechas (patrón ARIA), región `aria-live` que
  anuncia errores y éxitos del log, sidebar colapsado fuera del orden
  de tabulación (`inert`/`aria-hidden`) y respeto a
  `prefers-reduced-motion`.
- **i18n:** helper de pluralización ES/EN (`tn` con `_one`/`_other`).

## [3.12.0] - 2026-12-13

### Mejorado
- **SSE resiliente:** reconexión con backoff exponencial (hasta 5
  intentos) en los streams de progreso de descargas y copias, con
  descarte de respuestas obsoletas por número de secuencia.
- **Estados por código:** la API de progreso expone `status_code`
  (`pending/uploading/downloading/copying/completed/error/paused/
  cancelled`) y `seq`; el frontend traduce el código al pintar y el
  campo textual `status` se mantiene por compatibilidad.

## [3.11.0] - 2026-12-13

### Añadido
- **Drag-and-drop:** arrastra vídeos a la ventana para encolarlos como
  subidas, con overlay visual, validación de extensiones y reutilizando
  la cola existente. Como el navegador no da la ruta local, los archivos
  se reciben en un temporal seguro del backend con límites de número y
  tamaño y protección contra path traversal.
- **Búsqueda en el sidebar:** filtra canales y temas con debounce y
  resaltado seguro del texto coincidente.

## [3.10.0] - 2026-12-13

### Mejorado
- **Rendimiento con bibliotecas grandes:** los vídeos de un tema del
  sidebar solo se construyen al expandirlo (antes se creaba el DOM de
  miles de vídeos aunque estuvieran colapsados) y se muestran 200 de
  inicio con botón para el resto. Log de interfaz con límite de 500
  líneas y autoscroll que se pausa si el usuario sube a leer. Debounce
  en búsqueda de auditoría y de copias. Repintado de la tabla de
  descargas durante el progreso limitado a 4 veces por segundo.

## [3.9.2] - 2026-12-13

### Corregido
- **Cortocircuito de escaneo:** si Telegram deja de responder, tras 3
  timeouts seguidos la sincronización se aborta y usa la caché, en vez de
  reintentar lote a lote durante horas con el indicador de sincronizando
  encendido. El backfill de tamaños también se detiene ante timeouts.

## [3.9.1] - 2026-12-13

### Corregido
- **Sincronización colgada en canales con foro:** las peticiones MTProto de
  escaneo (temas y mensajes) y la resolución de entidad ahora tienen
  timeout de 30 s con reintentos acotados y registro en el log. Si cargar
  los temas falla, la sincronización sigue con los temas de caché en vez
  de quedarse esperando indefinidamente sin dejar rastro.

## [3.9.0] - 2026-12-13

Fase 5 del plan de corrección P0/P1: fiabilidad de uso diario
(auditoría, trabajos/concurrencia/persistencia y arreglos rápidos).

### Añadido
- **Auditoría con confianza:** niveles exacto/probable/dudoso con
  puntuación y motivos; los dudosos quedan en revisión manual y no se
  preseleccionan. Informe de errores y omisiones (permisos, ocultos,
  symlinks, archivos pequeños, extensiones) en vez de presentar una
  auditoría parcial como completa.
- **Persistencia JSON robusta** (`backend/persistence.py`): locks por
  archivo, escritura atómica con fsync, backups rotados y cuarentena de
  JSON corrupto con recuperación desde backup.
- **Descargas reanudables por partes:** las partes completas se conservan
  en `.televault-parts/` y se reutilizan tras verificar tamaño/hash.
- `LICENSE` (MIT) y `SECURITY.md`.
- **Clave pública de firma de releases** (`backend/release_public_key.pem`):
  a partir de esta versión, las releases firmadas podrán instalarse
  automáticamente; actualizar a la 3.9.0 desde versiones anteriores sigue
  siendo manual.
- CLI `backend/login.py` y `backend/resolver.py` con argparse y sesión
  absoluta protegida; ya no conectan al importarse.

### Corregido
- Falso positivo de auditoría: `1x1` ya no coincide con `1x10` ni
  `cap 1` con `cap 10` (límites numéricos exactos). Comparación de
  tamaño, destino sugerido por mejor puntuación, episodios dobles,
  títulos que son años y estructura Serie/Temporada/archivo.
- Doble subida del mismo archivo: reserva atómica por fileId, límite de
  subidas concurrentes y cancelación cooperativa también en extracción.
- Registro central de tareas y cierre ordenado completo (copia,
  auditoría, backfill y backups cloud incluidos); límites de colas,
  selección y espacio en disco; Bot API y unión de archivos fuera del
  event loop.
- Orden de temas persistente, detección de duplicados real al encolar,
  deduplicación de selección, descargas emparejadas por ID+tema,
  atajo Alt+U/Ctrl+O, vídeos del tema General visibles y sin canales
  por defecto del autor en instalaciones nuevas.
- README y guía Git al día (estructura, FFmpeg, .env, límites,
  privacidad y firma de releases).


## [3.8.1] - 2026-12-13

Fase 4 del plan de corrección P0/P1: red de seguridad (tests, CI y
dependencias reproducibles).

### Añadido
- **CI en GitHub Actions** (`.github/workflows/ci.yml`): matriz
  Windows/Linux × Python 3.10-3.13 con instalación desde el lock con
  hashes, comprobación de sintaxis Python/JS, ruff con reglas básicas y la
  suite unittest completa en cada push a `main` y cada PR.
- **Tests de parser/auditoría y de configuración del proyecto:** episodios
  `S01E05`/`1x05`/`Cap105`/carpeta de temporada, matching de títulos y de
  episodios, y verificación de lock/CI/Dependabot. El falso positivo
  `1x1` dentro de `1x10` queda documentado como `expectedFailure` hasta la
  corrección de auditoría de la Fase 5.
- **`pyproject.toml`** con `requires-python >=3.10,<3.14`, dependencias
  directas y configuración mínima de ruff.
- **Dependabot** semanal para pip y GitHub Actions.
- **`docs/DESARROLLO.md`:** cómo ejecutar tests, CI y regenerar el lock.

### Cambiado
- **`requirements.lock` versionado con hashes** (lock universal generado
  con `uv --universal --generate-hashes`): `iniciar.bat` y CI instalan
  exactamente las mismas versiones verificadas con `--require-hashes`.
  La cabecera del lock lleva el hash de `requirements.txt`;
  `tools/check_lock.py` detecta si queda desactualizado, en cuyo caso
  `iniciar.bat` avisa e instala los rangos en vez de usar un lock obsoleto
  en silencio. Ya no se genera un lock local en el primer arranque.
- Rangos de dependencias acotados en todos los casos
  (`imageio-ffmpeg<1`, `cryptg<1` en el opcional).
- `actualizar.bat` valida que el Python del entorno existe y es
  3.10-3.13 (con búsqueda alternativa), comprueba que existe el
  actualizador y propaga su código de salida.
- `.gitignore` ya no ignora `requirements.lock` y cubre artefactos de
  calidad/CI (`.ruff_cache/`, cobertura, `dist/`, `build/`).

## [3.8.0] - 2026-12-13

Fase 3 del plan de corrección P0/P1: integridad de datos.

### Añadido
- **Manifiesto multipart con SHA-256:** cada parte de un archivo fragmentado
  lleva en el caption de Telegram una línea compacta `[tvmp1:...]` con UUID
  del archivo, índice/total, tamaño y SHA-256 de la parte y del archivo
  completo; el mismo manifiesto se guarda en la caché local. Al descargar se
  verifica cada parte y el hash total al unir; al copiar se valida que el
  conjunto esté completo y sin duplicados y el manifiesto se preserva.
  Conjuntos incompletos, duplicados ambiguos, partes de otro archivo o
  hashes distintos se rechazan diciendo qué parte falta o falla.
- **Compatibilidad:** los fragmentados antiguos sin manifiesto se siguen
  pudiendo descargar/copiar, marcados como «sin verificar» en la barra
  lateral, las colas y el log. Nunca se presentan como verificados.
- **Rotación del token de API local** desde Configurar Bot; las sesiones
  anteriores quedan invalidadas.

### Seguridad
- **Subida reanudable vinculada al archivo:** el estado guarda tamaño, fecha
  y SHA-256 del archivo y el hash de cada parte leída. Si el archivo cambia
  entre intentos o durante la subida, se aborta en vez de mezclar partes de
  versiones distintas. Concurrencia acotada (máx. 8 conexiones × 8 en vuelo)
  y timeout por parte.
- **Secretos cifrados en reposo:** bot token y API hash se guardan cifrados
  (Fernet) en `config.json`; la clave local vive en `.secrets_key` con
  permisos restrictivos, fuera de `config.json`. La migración desde texto
  plano es transparente al arrancar. Archivos sensibles con permisos 0600.
- **Redacción de logs completa:** se ocultan también los secretos que vienen
  de `config.json` y el token de API, no solo los de `.env`.
- **Restauración de caché segura:** límite de 50 MB, esquema estricto,
  backup previo de la caché actual y confirmación explícita en la interfaz
  local antes de reemplazar. El comando `/restore` del bot solo descarga y
  valida la copia y la deja pendiente de confirmación local; la restauración
  automática al arrancar solo actúa si no hay caché local. Una copia
  malformada o ajena nunca toca la caché vigente.

### Tests
- Nuevos tests de manifiesto multipart (ida y vuelta, parte que falta,
  duplicada, mezclada o corrupta), `UploadState` mutado, cifrado/migración
  de secretos y restauración malformada.

## [3.7.2] - 2026-12-13

Fase 2 del plan de corrección P0/P1: actualizador firmado y transaccional.

### Seguridad
- **Releases firmadas con Ed25519:** la instalación automática solo acepta
  releases cuyos assets (`TeleVault-vX.Y.Z.zip`, `manifest.json`,
  `manifest.json.sig`) verifican contra la clave pública instalada en
  `backend/release_public_key.pem`. El manifiesto firmado fija versión, tag,
  nombre del zip, SHA-256 y tamaño; cualquier alteración rechaza la
  instalación. Sin clave pública instalada, la instalación automática sigue
  bloqueada (la comprobación de versiones continúa activa).
- **El cliente ya no aporta URL ni tag:** el backend construye las URL desde
  el repositorio fijado y solo descarga de hosts oficiales de GitHub.
- **Sin downgrades ni prereleases** sobre versiones estables: solo se instala
  una versión semver estrictamente superior.
- **Extracción segura:** validación Zip Slip, rechazo de symlinks/archivos
  especiales y duplicados, límites de tamaño de descarga/descompresión,
  número de entradas y ratio de compresión, extracción a staging y
  comprobación de estructura mínima y de que `VERSION` coincide con el
  manifiesto firmado.
- **Instalación transaccional:** backup de cada archivo reemplazado e
  intercambio con rollback completo si algo falla, incluido `pip install`
  con código de salida comprobado. Nunca se sobrescriben datos del usuario
  (config, sesiones, canales, `.env`, `.venv`, `.git`, `data/`, logs) ni se
  borran archivos obsoletos.
- **Sin reinicios a mitad de trabajo:** con subidas, descargas, copias,
  auditoría o escaneo en curso, la instalación se rechaza con HTTP 409. El
  reinicio tras actualizar es ordenado (cierre limpio de uvicorn y
  relanzamiento por `iniciar.bat`), sin `os._exit`.

### Añadido
- `tools/sign_release.py`: herramienta local para generar el par de claves
  Ed25519 (privada cifrada con frase de paso, guardada donde indique el
  propietario) y para crear/firmar `manifest.json` de cada release.
- `docs/FIRMA_RELEASES.md`: procedimiento completo de custodia de la clave,
  firma de releases y rotación.
- Dependencia `cryptography>=42,<46` para verificar la firma.
- Tests del actualizador en `tests/test_updater.py` (Zip Slip, symlink,
  firma/manifiesto alterados, hash incorrecto, downgrade, rollback, fallo de
  pip y bloqueo sin clave pública).

## [3.7.1] - 2026-12-13

Fase 0/1 del plan de corrección P0/P1: contención y cierre de lo explotable.

### Seguridad
- **Propietario del bot por emparejamiento:** ya nadie se convierte en
  propietario por escribir al bot. El chat se vincula con un código de un
  solo uso (10 minutos, guardado hasheado) generado en la interfaz local y
  enviado como `/pair <código>`. El propietario es inmutable; desvincularlo
  solo se puede desde la interfaz local. `/backup`, `/restore` y `/status`
  se rechazan para cualquier otro chat y el intento queda en el log. Si ya
  tenías un chat vinculado, se respeta.
- **Token API fuera del DOM:** la autenticación local pasa a cookie
  `HttpOnly` con `SameSite=Strict`; el token ya no se inyecta en el HTML,
  no se expone en JavaScript y no viaja en la URL de los streams SSE.
- **XSS:** títulos de canales/temas, rutas de auditoría, errores, búsqueda
  y opciones de destino se insertan como texto (DOM/`textContent`, con
  nodos `<mark>` para el resaltado), nunca como HTML.
- **Descargas:** los nombres se sanean como nombre de archivo (sin rutas,
  `..`, caracteres ni nombres reservados de Windows), la extensión debe
  estar en una lista permitida y el destino final se verifica dentro de la
  carpeta elegida.
- **Actualizador:** la instalación automática queda desactivada hasta
  disponer de releases firmadas (Fase 2). La comprobación de nuevas
  versiones sigue activa; actualiza manualmente desde GitHub Releases.
- Eliminado el enlace privado de invitación que estaba en el código de
  `backend/resolver.py` (ahora se pasa por la variable `TG_INVITE_LINK`).

### Añadido
- Botones en Configurar Bot → Sincronización en la Nube para generar el
  código de emparejamiento y desvincular el propietario.
- Tests de regresión en `tests/` (saneado de nombres, emparejamiento y
  comprobación estática de los puntos XSS corregidos).
