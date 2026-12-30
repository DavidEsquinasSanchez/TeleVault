# 🚀 TeleVault

> **Gestor local de subidas, descargas y organización multimedia en canales, grupos y foros de Telegram.**

![Versión](https://img.shields.io/badge/Versi%C3%B3n-3.9.0-blue)
![Python](https://img.shields.io/badge/Python-3.10--3.13-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![Telethon](https://img.shields.io/badge/Telethon-MTProto-2CA5E0?logo=telegram&logoColor=white)
![Plataforma](https://img.shields.io/badge/Plataforma-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)
![Licencia](https://img.shields.io/badge/Licencia-MIT-green)

TeleVault convierte tus canales y foros de Telegram en una biblioteca
multimedia organizada: sube series, temporadas y películas con renombrado
estandarizado y temas automáticos, descarga en bloque, copia entre canales
y audita una carpeta local contra lo que ya hay en Telegram. Es una
aplicación **local**: el servidor escucha solo en `http://127.0.0.1:3000`,
tus credenciales y tu sesión viven en tu equipo, y el contenido viaja
únicamente entre tu equipo y Telegram (más la comprobación de
actualizaciones en GitHub).

---

## 📑 Tabla de contenidos

1. [Características](#-características)
2. [Requisitos](#-requisitos)
3. [Instalación y puesta en marcha](#-instalación-y-puesta-en-marcha)
4. [Configuración inicial](#-configuración-inicial)
5. [Emparejar tu chat: `/pair`](#-emparejar-tu-chat-pair)
6. [`.env` frente a `config.json`](#-env-frente-a-configjson)
7. [Herramientas CLI](#-herramientas-cli)
8. [Actualizaciones y firma de releases](#-actualizaciones-y-firma-de-releases)
9. [FFmpeg e `imageio-ffmpeg`](#-ffmpeg-e-imageio-ffmpeg)
10. [Límites, privacidad y derechos](#-límites-privacidad-y-derechos)
11. [Estructura del proyecto](#-estructura-del-proyecto)
12. [Desarrollo, tests y CI](#-desarrollo-tests-y-ci)
13. [Seguridad](#-seguridad)
14. [Roadmap](#-roadmap)
15. [Licencia](#-licencia)

---

## ✨ Características

* 📤 **Subidas organizadas:** series, temporadas y películas con renombrado
  estandarizado, asignación de temas y selector múltiple con vista previa.
  Cola multi-destino por lotes (varios canales/temas en un solo proceso) y
  envío silencioso (`silent=True`) para no inundar de avisos.
* 💬 **Foros y temas:** detección y creación automática de *topics* en
  supergrupos, y gestión dinámica de canales (`channels.json`) con
  verificación en vivo de que el bot es administrador. Soporte de canales
  privados mediante detección de actualizaciones o enlaces `t.me/c/…`.
* 📥 **Descargas masivas** con progreso, velocidad y ETA en tiempo real
  (Server-Sent Events), nombres saneados contra rutas maliciosas y destino
  verificado dentro de la carpeta elegida.
* 📋 **Copia entre canales** y **auditoría** de una carpeta local contra el
  contenido de Telegram para preparar la cola de lo que falta.
* 🧩 **Archivos grandes:** por encima de 1950 MiB se empaquetan en un `.7z`
  sin comprimir (modo guardar, sin recomprimir) y se suben como volúmenes
  `Peli.7z.001`, `.002`…, con manifiesto SHA-256 por volumen y del conjunto.
  Así los reproductores que admiten conjuntos multiparte (por ejemplo
  TeveFlipe) los tratan como una sola película y los reproducen de corrido.
  Al descargar se verifica cada volumen y el hash total, se unen y se extrae
  el vídeo original. Las películas se suben siempre con extensión `.mkv`
  (renombrado, no conversión). Los fragmentados antiguos (`.mp4.001`) se
  siguen uniendo como siempre. Las subidas reanudables están vinculadas a la
  identidad del archivo: si cambia entre intentos, se aborta.
* 🤖 **Bot con propietario emparejado:** los comandos sensibles
  (`/backup`, `/restore`, `/status`) solo responden al chat vinculado con
  `/pair <código>`; nadie se convierte en propietario por escribir al bot.
* ☁️ **Copia de la caché en tu chat privado** con el bot, con restauración
  validada y confirmación local antes de reemplazar nada.
* 🔐 **Secretos cifrados en reposo** en `config.json` (clave local separada),
  token de API local fuera del DOM (cookie `HttpOnly`), logs con secretos
  redactados y actualizador con releases firmadas (ver abajo).
* 🌐 **Interfaz bilingüe** (español/inglés) sin frameworks, temas claro/oscuro,
  atajos de teclado (`Alt+1`, `Alt+2`, `Alt+T`, `Alt+L`, `Esc`) y atributos
  ARIA. La versión mostrada se resuelve desde Git o del archivo `VERSION`.

---

## 📋 Requisitos

* **Python 3.10–3.13** (3.14 aún no está validado), salvo el paquete
  Windows autónomo, que no necesita Python ni Git.
* Un **bot de Telegram** creado con `@BotFather` y tus claves
  `TG_API_ID` / `TG_API_HASH` de [my.telegram.org](https://my.telegram.org).
  Las tres credenciales son necesarias para conectar; el token por sí solo
  no basta.
* Un navegador moderno. En Linux, el selector nativo de archivos/carpetas
  puede requerir el paquete Tk de tu distribución.
* No necesitas instalar FFmpeg en el sistema (ver
  [FFmpeg e `imageio-ffmpeg`](#-ffmpeg-e-imageio-ffmpeg)).

---

## 🚀 Instalación y puesta en marcha

### Windows (recomendado): `iniciar.bat`

```bash
git clone https://github.com/DavidEsquinasSanchez/TeleVault.git
cd TeleVault
```

Haz doble clic en **`iniciar.bat`**: crea/repara el entorno virtual,
instala las dependencias desde `requirements.lock` con verificación de
hashes (y `cryptg` opcional si está disponible), arranca el servidor y te
indica la URL. La aplicación queda en **`http://127.0.0.1:3000`**, accesible
solo desde tu equipo. Cierra la ventana o pulsa `Ctrl+C` para detenerla.

### Windows autónomo: sin Python ni Git

Descarga `TeleVault-Windows.zip` de una release (cuando esté publicado),
descomprímelo y ejecuta **`TeleVault.exe`**. No necesitas Python ni Git:
el paquete PyInstaller incluye el intérprete y las dependencias, abre el
navegador al estar listo y guarda tus datos escribibles en la carpeta
`data` junto al ejecutable. Para compilarlo desde el código en Windows:
doble clic en `build_windows.bat` (genera `dist/TeleVault/`). El workflow
propuesto para compilarlo en GitHub Actions está en
`docs/ci-windows-build.yml.txt`.

### Sin Git: desde el zip de una release

Descarga `TeleVault-vX.Y.Z.zip` de
[GitHub Releases](https://github.com/DavidEsquinasSanchez/TeleVault/releases),
descomprímelo en una carpeta y haz doble clic en `iniciar.bat` (Windows)
o ejecuta `./start.sh` (Linux/macOS). No necesitas Git; solo Python
3.10-3.13. Las siguientes actualizaciones llegarán firmadas desde la
propia aplicación.

### Linux / macOS: `start.sh`

```bash
./start.sh
```

Crea/repara el entorno virtual, instala desde el lock con hashes,
arranca el servidor, espera a que `/api/health` responda y abre el
navegador en `http://127.0.0.1:3000`.

### Manual (Windows / Linux / macOS)

```bash
git clone https://github.com/DavidEsquinasSanchez/TeleVault.git
cd TeleVault
python3 -m venv .venv            # Windows: python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.lock
python backend/main.py
```

Y abre `http://127.0.0.1:3000`. El lock está versionado con versiones
exactas y hashes SHA-256, así que todas las instalaciones son idénticas;
`requirements.txt` guarda los rangos directos (ver
[`docs/DESARROLLO.md`](docs/DESARROLLO.md)).

---

## 🔧 Configuración inicial

1. **Configura el bot:** botón **`🤖 Configurar Bot`**, introduce el token de
   `@BotFather` y, en opciones avanzadas, tu `TG_API_ID` y `TG_API_HASH`.
   Pulsa **Guardar y Conectar**. Las credenciales quedan cifradas en
   `backend/config.json`. La propia app incluye guías paso a paso
   (**`📖 Guía de Uso`**).
2. **Añade el bot como administrador** a tus canales/grupos, con permiso
   para publicar mensajes y, si es un foro, gestionar temas.
3. **Vincula los canales** desde la gestión de canales (`⚙️`): públicos por
   `@nombre` o enlace; privados enviando un mensaje de prueba en el canal y
   pulsando **`🔍 Detectar canales del bot`**.

---

## 🔑 Emparejar tu chat: `/pair`

La copia de la caché en la nube y los comandos `/backup`, `/restore` y
`/status` solo funcionan para el **chat propietario** vinculado. El
emparejamiento es explícito y de un solo uso:

1. En **Configurar Bot → Sincronización en la Nube**, pulsa
   **Generar código de emparejamiento**.
2. Envía a tu bot, en chat privado: `/pair <código>`.
3. El código caduca a los **10 minutos**, sirve **una sola vez**, se guarda
   hasheado y admite un número limitado de intentos. El propietario queda
   fijo: desvincularlo solo se puede desde la interfaz local
   (**Desvincular propietario**).

Escribir al bot sin código no vincula nada, y los comandos sensibles de
cualquier otro chat se rechazan y quedan registrados en el log.

---

## 🗂️ `.env` frente a `config.json`

Hay dos vías de configuración y conviene no mezclarlas sin saber cuál manda:

| | Interfaz → `backend/config.json` | Entorno / `.env` |
|---|---|---|
| Qué guarda | Token, API ID/hash (cifrados), propietario, preferencias | `TG_BOT_TOKEN`, `TG_API_ID`, `TG_API_HASH` |
| Prioridad en la app | **Manda** si el valor está presente | Solo respaldo si `config.json` no lo tiene |
| CLI (`login.py`, `resolver.py`) | No lo leen | Es su única fuente |

Detalles:

* El `.env` se busca primero en la raíz del proyecto y luego en `backend/`;
  las variables ya presentes en el entorno del proceso tienen prioridad
  sobre el archivo. Plantilla comentada en [`.env.example`](.env.example).
* `config.json` cifra token y API hash con una clave local en
  `backend/.secrets_key`: protege ambos archivos juntos, nunca los subas a
  git (ya están en `.gitignore`) ni los compartas.
* Si cambias credenciales en un sitio y no ves el efecto, probablemente la
  otra vía tiene un valor que manda: revisa `config.json` primero.

---

## 🧰 Herramientas CLI

Dos utilidades de diagnóstico en `backend/`, con `argparse` (`--help` en
ambas). Comparten el cargador de `.env` y la lógica de sesión de
`backend/cli_common.py`. Importarlas no conecta ni exige credenciales.

> ⚠️ Ejecútalas con **TeleVault detenido**: comparten la sesión MTProto
> (`backend/nigroserver_session.session`) y SQLite no admite dos procesos
> a la vez. La sesión se pasa siempre como ruta absoluta y sus archivos
> quedan con permisos `0600` en POSIX (en Windows manda la ACL de tu
> carpeta de usuario). Las credenciales solo vienen del entorno/`.env`,
> nunca de argumentos.

```bash
# Comprobar que las credenciales del .env conectan (muestra el @bot)
python backend/login.py

# Resolver el ID numérico (-100…) de un canal/grupo privado.
# Recomendado por variable: el argumento puede quedar en el historial.
TG_INVITE_LINK='https://t.me/+…' python backend/resolver.py
python backend/resolver.py 'https://t.me/joinchat/…'   # también vale

# Opciones comunes
python backend/login.py --env-file ruta/al/.env --session ruta/a/otra_sesion
```

`resolver.py` acepta enlaces `t.me/+…`, `t.me/joinchat/…` o el hash a secas
como argumento o en `TG_INVITE_LINK` (el argumento tiene prioridad). El
enlace es un secreto de acceso: nunca se imprime, ni siquiera en errores.
Si el bot aún no es miembro, lo indica sin inventar un ID: añádelo al
canal/grupo y repite. Códigos de salida: `0` correcto, `2` error de
configuración/uso, `1` error de conexión, `130` cancelado.

---

## 🔄 Actualizaciones y firma de releases

La instalación automática solo acepta releases **firmadas con Ed25519**:
cada release publica `TeleVault-vX.Y.Z.zip`, `manifest.json` (versión,
SHA-256 y tamaño del zip) y `manifest.json.sig`. TeleVault construye las
URL internamente desde el repositorio oficial, verifica la firma contra
`backend/release_public_key.pem`, rechaza downgrades y prereleases sobre
versiones estables, extrae a staging validando rutas (Zip Slip), symlinks
y límites, e instala de forma transaccional con rollback sin tocar tus
datos (config, canales, sesiones, `.env`…). Con trabajos en curso, la
instalación se rechaza hasta que terminen. Procedimiento completo de
custodia de la clave y firma en [`docs/FIRMA_RELEASES.md`](docs/FIRMA_RELEASES.md).

> **Estado en la 3.9.0:** esta versión ya incluye la clave pública en
> `backend/release_public_key.pem`. Quien actualice desde una versión
> anterior debe hacerlo manualmente una última vez (su versión instalada
> aún no puede verificar firmas); a partir de la 3.9.0, las releases
> firmadas podrán instalarse automáticamente.

---

## 🎞️ FFmpeg e `imageio-ffmpeg`

`imageio-ffmpeg` está en las dependencias (y por tanto en el lock): es un
paquete que distribuye un binario de FFmpeg listo para usar desde Python.
**En la 3.19.0 TeleVault todavía no lo invoca**: no transcodifica vídeos ni
genera miniaturas, y no necesitas instalar FFmpeg en tu sistema. El
fraccionado de archivos grandes no recodifica nada: envuelve el archivo en
un `.7z` sin comprimir y lo parte en volúmenes de 1900 MiB, así que el
contenido se preserva byte a byte y la descarga devuelve el archivo
original.
La integración con FFmpeg (transcodificación y miniaturas) sigue en el
roadmap; la dependencia ya está fijada para cuando llegue.

---

## ⚖️ Límites, privacidad y derechos

* **Solo local:** el servidor escucha en `127.0.0.1:3000` y rechaza otros
  `Host`/`Origin`. No lo expongas a internet ni a tu red con port
  forwarding o proxies: no está pensado como servicio multiusuario.
* **Tus datos:** credenciales, sesión, caché de canales/temas, logs y
  rutas locales viven en tu equipo (`backend/`, ignorado por git). El
  contenido y los metadatos que subas van a Telegram según sus términos; la
  copia de caché en la nube va a tu chat privado con el bot si lo vinculas.
  La única otra salida de red es la comprobación de actualizaciones en
  GitHub. Los logs y la caché contienen títulos y rutas: trátalos como
  datos personales y redacta secretos antes de compartirlos al pedir ayuda.
* **Límites de Telegram:** el bot debe ser administrador del destino;
  Telegram impone sus propios límites de tamaño (por eso el corte a
  1950 MiB), ritmo y `FloodWait`, y puede restringir bots o cuentas que
  abusen. TeleVault reintenta y respeta esperas, pero no puede saltarse
  esos límites ni garantiza disponibilidad o permanencia del contenido en
  Telegram: no es tu única copia de seguridad.
* **Derechos:** usa TeleVault solo con contenido propio o sobre el que
  tengas derechos/permiso, y solo en canales y grupos a los que tengas
  acceso legítimo. No es una herramienta para eludir controles de acceso,
  DRM o medidas técnicas de protección, ni para redistribuir contenido
  ajeno. Cumplir los términos de Telegram y la legislación aplicable es
  responsabilidad de quien lo usa.

---

## 📁 Estructura del proyecto

```text
TeleVault/
├── backend/
│   ├── main.py               # Composición y arranque (app, middleware, rutas)
│   ├── core.py               # Configuración, logging y estado compartido
│   ├── store.py              # Caché, config.json y canales
│   ├── cloud_bot.py          # Copia en la nube y eventos del bot
│   ├── sync.py               # Escaneo/sincronización y grupos del sidebar
│   ├── transfers.py          # Validación y motor de subida
│   └── routes_*.py           # Rutas API por dominio (core/nube/auditoría/descargas/copias)
│   ├── audit.py              # Auditoría carpeta local ↔ Telegram
│   ├── multipart.py          # Manifiesto SHA-256 de archivos fragmentados
│   ├── parallel_upload.py    # Subida paralela MTProto reanudable
│   ├── secrets_store.py      # Secretos cifrados en reposo (config.json)
│   ├── security_utils.py     # Emparejamiento /pair, saneado de descargas
│   ├── updater.py            # Actualizador firmado y transaccional
│   ├── cli_common.py         # .env, credenciales y sesión para las CLI
│   ├── login.py              # CLI: comprobar conexión del bot
│   ├── resolver.py           # CLI: enlace de invitación → ID -100…
│   └── release_public_key.pem  # Clave pública de releases (pendiente, ver arriba)
├── css/styles.css            # Temas claro/oscuro y accesibilidad
├── js/
│   ├── app.js                # Estado, elementos, tema e i18n
│   ├── sidebar.js            # Barra lateral y conexión
│   ├── form.js / downloads.js / copies.js / uploads.js  # Pestañas y subidas
│   ├── channels_bot.js       # Canales, bot, guía y actualizaciones
│   ├── audit.js              # Auditor de carpeta local
│   ├── main.js               # Arranque
│   ├── telegram.js           # Cliente HTTP/SSE de la API local
│   └── i18n.js               # Español / inglés
├── docs/
│   ├── DESARROLLO.md         # Tests, CI y regenerar el lock
│   └── FIRMA_RELEASES.md     # Claves Ed25519 y firma de releases
├── tests/                    # Suite unittest (sin Telegram ni red)
├── tools/
│   ├── check_lock.py         # Verifica que el lock corresponde a requirements.txt
│   └── sign_release.py       # Generar claves y firmar releases (local)
├── .github/                  # CI (Windows/Linux × Python 3.10–3.13) y Dependabot
├── index.html                # Interfaz principal
├── iniciar.bat               # Arranque en Windows (venv + lock + servidor)
├── actualizar.bat            # Lanzador del actualizador en Windows
├── requirements.txt          # Dependencias directas (rangos acotados)
├── requirements.lock         # Versiones exactas con hashes (versionado)
├── requirements-optional.txt # cryptg opcional (acelera el cifrado)
├── pyproject.toml            # Python soportado, dependencias y ruff
├── .env.example              # Plantilla de variables de entorno
├── VERSION                   # Versión actual
├── CHANGELOG.md              # Historial de cambios
├── GUIA_GIT.md               # Flujo de ramas, commits y releases
├── SECURITY.md               # Política de seguridad y reporte privado
├── LICENSE                   # MIT
└── README.md
```

Los datos en tiempo de ejecución (`backend/config.json`, `channels.json`,
`topics_cache.json`, `*.session`, `.secrets_key`, `.api_token`, logs y
temporales) se crean junto al código, están en `.gitignore` y nunca deben
subirse al repositorio.

---

## 🧪 Desarrollo, tests y CI

La suite no necesita Telegram ni red (lógica pura, claves y directorios
temporales, clientes dobles para las CLI):

```bash
pip install --require-hashes -r requirements.lock
python -m unittest discover -s tests -v
python -m compileall -q backend tools tests
```

CI (GitHub Actions) valida en cada push a `main` y en cada PR: matriz
**Windows/Linux × Python 3.10–3.13**, instalación desde el lock con
hashes, sintaxis Python y JavaScript (`node --check`), ruff con reglas
básicas y la suite unittest completa. Dependabot propone semanalmente
actualizaciones de pip y de GitHub Actions. Cómo regenerar el lock y el
resto de detalles: [`docs/DESARROLLO.md`](docs/DESARROLLO.md). Flujo de
ramas y releases: [`GUIA_GIT.md`](GUIA_GIT.md).

---

## 🛡️ Seguridad

Resumen: propietario por emparejamiento de un solo uso, secretos cifrados
en reposo y redactados en logs, token de API local fuera del DOM, descargas
saneadas, restauración de caché validada y actualizador firmado. Cómo
reportar vulnerabilidades en privado, qué proteger y cómo rotar secretos:
[`SECURITY.md`](SECURITY.md).

---

## 🗺️ Roadmap

* [ ] Publicar la clave pública de releases y activar la actualización
  automática firmada.
* [ ] Integración con FFmpeg (vía `imageio-ffmpeg`): transcodificación a
  formatos compatibles y miniaturas desde fotogramas.
* [ ] Planificador de subidas por fecha y franja horaria.
* [ ] Pausar y reanudar descargas individuales.
* [ ] Métricas de cuota y ancho de banda transferido.

---

## 📄 Licencia

Este proyecto se distribuye bajo la licencia **MIT**. Consulta el archivo
[`LICENSE`](LICENSE) para más información.


## ❓ Preguntas frecuentes

Errores comunes y soluciones en [`docs/FAQ.md`](docs/FAQ.md).
