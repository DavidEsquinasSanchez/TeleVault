"""
TeleVault - Telegram Uploader (backend + servidor del frontend).

Composición y arranque (Fase 13): la lógica vive en módulos por dominio
(core, store, cloud_bot, sync, transfers, routes_*) y aquí solo se crea la app,
se instala el middleware de seguridad y se registran las rutas en el
orden original. Arranque: iniciar.bat (o `python backend/main.py`).
"""
try:
    from core import *
    import core as state
    from telegram_service import *
    from transfers import *
    import routes_audit, routes_cloud_upload, routes_copy, routes_core, routes_download
except ImportError:
    from backend.core import *
    from backend import core as state
    from backend.telegram_service import *
    from backend.transfers import *
    from backend import routes_audit, routes_cloud_upload, routes_copy, routes_core, routes_download

# ---------------------------------------------------------------------------
# CICLO DE VIDA
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    purge_temp_dir()
    purge_download_temps()
    import telethon
    log.info("Telethon %s (%s)", telethon.__version__, Path(telethon.__file__).parent)
    try:
        import cryptg  # noqa: F401
        log.info("cryptg disponible: cifrado acelerado")
    except Exception:
        log.warning("cryptg NO está instalado: el cifrado de Telethon será más lento")

    if not (FRONTEND_DIR / "index.html").is_file():
        log.warning("No se encuentra %s: la interfaz no se podrá servir", FRONTEND_DIR / "index.html")

    cfg = load_app_config()
    cur_token = cfg.get("bot_token", "")
    cur_api_id = int(cfg.get("api_id") or state.API_ID or 0)
    cur_api_hash = cfg.get("api_hash") or state.API_HASH or ""

    if cur_token and cur_api_id and cur_api_hash and "PON_AQUI" not in cur_token:
        try:
            state.client = TelegramClient(SESSION_PATH, cur_api_id, cur_api_hash,
                                    connection_retries=10, retry_delay=2,
                                    request_retries=5, flood_sleep_threshold=120)
            await state.client.start(bot_token=cur_token)
            me = await state.client.get_me()
            state.bot_username = getattr(me, "username", "") or ""
            cfg["bot_username"] = state.bot_username
            save_app_config(cfg)
            log.info("Conectado a Telegram como bot @%s", state.bot_username)
            register_bot_events(state.client)
            # Restaurar caché desde Telegram Cloud si es más reciente antes del escaneo
            if cfg.get("owner_chat_id"):
                try:
                    await restore_cloud_cache_backup(manual=False)
                except Exception as e:
                    log.warning("[CLOUD CACHE] No se pudo restaurar en inicio: %s", public_error(e))
            # Escaneo inicial y backfill de tamaños en segundo plano
            state.refresh_task = spawn_task(refresh_all(False))
            spawn_task(backfill_missing_video_sizes())
        except Exception as e:
            log.error("No se pudo conectar a Telegram con el token actual: %s", public_error(e))
            state.client = None
            state.bot_username = ""
    else:
        log.warning("TeleVault iniciado sin bot configurado. Se solicitará en la interfaz web.")
        state.client = None
        state.bot_username = ""

    log.info("Abre la herramienta en  http://%s:%s", HOST, PORT)

    yield

    audit_state["cancelled"] = True
    current = asyncio.current_task()
    all_tasks = [t for t in list(background_tasks) if t is not current and not t.done()]
    for task in all_tasks:
        task.cancel()
    if all_tasks:
        await asyncio.gather(*all_tasks, return_exceptions=True)
    purge_temp_dir()
    purge_download_temps()
    if state.client and state.client.is_connected():
        await state.client.disconnect()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ---------------------------------------------------------------------------
# SEGURIDAD
# - Solo se acepta Host 127.0.0.1/localhost (frena el DNS rebinding)
# - Las peticiones /api exigen la cookie de sesión HttpOnly (emitida al servir
#   la página) o la cabecera X-API-Token para clientes locales; el token ya no
#   viaja en el DOM ni en la query string. Si traen Origin, tiene que ser el
#   propio servidor (frena CSRF desde otras webs)
# - No hay CORS: el frontend se sirve desde el mismo origen
# ---------------------------------------------------------------------------
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def _cookie_value(headers: dict, name: str) -> str:
    for part in headers.get("cookie", "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v
    return ""



class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        path = scope.get("path", "")
        is_api = path.startswith("/api/")

        denied = None
        if headers.get("host", "") not in ALLOWED_HOSTS:
            denied = (403, "Host no permitido")
        elif is_api and path != "/api/health":
            origin = headers.get("origin")
            if origin is not None and origin not in ALLOWED_ORIGINS:
                denied = (403, "Origen no permitido")
            else:
                token_to_check = headers.get("x-api-token", "") or _cookie_value(headers, SESSION_COOKIE)
                if not token_to_check or not secrets.compare_digest(token_to_check, state.API_TOKEN):
                    denied = (401, "Token inválido o ausente: recarga la página")

        if denied:
            log.warning("Petición rechazada (%s) %s %s", denied[1], scope.get("method"), path)
            await JSONResponse({"detail": denied[1]}, status_code=denied[0])(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
                h["Content-Security-Policy"] = CSP
                h["Cache-Control"] = "no-store" if (is_api or path == "/") else "no-cache"
                if path == "/" and scope.get("method") == "GET":
                    # Cookie HttpOnly: el JS nunca ve el token. Sin Secure porque
                    # el servidor local es http://127.0.0.1; SameSite=Strict +
                    # comprobación de Origin frenan CSRF.
                    h.append("set-cookie",
                             f"{SESSION_COOKIE}={state.API_TOKEN}; Path=/; HttpOnly; "
                             "SameSite=Strict; Max-Age=2592000")
            await send(message)

        await self.app(scope, receive, send_with_headers)


app.add_middleware(SecurityMiddleware)



# Registro de rutas por dominio, en el orden original de main.py.
_helpers = {}
for _routes in (routes_core, routes_cloud_upload, routes_audit, routes_download, routes_copy):
    _helpers.update(_routes.register(app, _helpers))

# Archivos estáticos: solo estas carpetas (nunca la raíz, para no exponer backend/ ni la sesión)
for _folder in ("css", "js", "images"):
    app.mount(f"/{_folder}", StaticFiles(directory=FRONTEND_DIR / _folder, check_dir=False), name=_folder)


if __name__ == "__main__":
    import uvicorn
    state._uvicorn_server = uvicorn.Server(
        uvicorn.Config(app, host=HOST, port=PORT, log_config=None, log_level="info"))
    state._uvicorn_server.run()
