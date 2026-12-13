"""Utilidades compartidas por las herramientas CLI de TeleVault.

Este módulo no importa Telethon ni lee credenciales al importarse: solo
define el cargador de ``.env``, la validación de credenciales, la ruta
protegida de la sesión MTProto y el parseo del enlace de invitación que
usan ``backend/login.py`` y ``backend/resolver.py``. Así ambos scripts se
pueden importar (y testear) sin red, sin credenciales y sin efectos
secundarios; la conexión solo ocurre dentro de ``main()``.

Reglas de seguridad que se mantienen aquí:

- Los secretos (token del bot, API hash, hash de invitación) nunca se
  imprimen ni se incluyen en mensajes de error.
- La sesión de Telethon se pasa siempre como ruta absoluta y sus archivos
  quedan con permisos ``0600`` en POSIX (en Windows manda la ACL de la
  carpeta del usuario).
- Las credenciales solo vienen de variables de entorno o del archivo
  ``.env``; nunca de argumentos de línea de comandos (quedarían en el
  historial del shell y en la lista de procesos).
"""
from __future__ import annotations

import os
import re
import stat
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Callable, Iterator, Mapping, MutableMapping, Optional
from urllib.parse import urlparse

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent

# Mismo nombre que usa backend/main.py (SESSION_NAME), para que las CLI
# compartan la sesión de la aplicación en vez de crear una paralela.
DEFAULT_SESSION_NAME = "nigroserver_session"

_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_INVITE_HASH_RE = re.compile(r"^[A-Za-z0-9_-]{5,}$")
_INVITE_HOSTS = {"t.me", "telegram.me", "www.t.me", "www.telegram.me"}
_PLACEHOLDER_MARKER = "PON_AQUI"


class CliError(Exception):
    """Error de uso/configuración: mensaje seguro para mostrar tal cual."""


# ---------------------------------------------------------------------------
# Carga de .env
# ---------------------------------------------------------------------------

def _parse_env_line(line: str) -> Optional[tuple]:
    """Devuelve (clave, valor) o None si la línea no es una asignación."""
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    if line.startswith("export "):
        line = line[len("export "):].lstrip()
    key, _, value = line.partition("=")
    key = key.strip()
    value = value.strip()
    if not _ENV_KEY_RE.match(key):
        return None
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return key, value


def default_env_candidates(backend_dir: Path = BACKEND_DIR) -> tuple:
    """Orden de búsqueda del ``.env``: raíz del proyecto y luego backend/.

    Es el mismo orden que usa ``backend/main.py``.
    """
    backend_dir = Path(backend_dir)
    return (backend_dir.parent / ".env", backend_dir / ".env")


def load_env(env_file: Optional[object] = None,
             environ: Optional[MutableMapping] = None,
             backend_dir: Path = BACKEND_DIR) -> Optional[Path]:
    """Carga variables desde un ``.env`` sin sobrescribir el entorno real.

    - Con ``env_file`` explícito (``--env-file``) ese archivo debe existir;
      si no, se lanza :class:`CliError`.
    - Sin él se usa el primer ``.env`` que exista (raíz, luego backend/);
      si no hay ninguno no es un error: las variables pueden venir ya del
      entorno del proceso.
    - Las variables ya presentes en ``environ`` tienen prioridad sobre el
      archivo.

    Devuelve la ruta cargada o ``None`` si no se cargó ningún archivo.
    """
    if environ is None:
        environ = os.environ
    if env_file is not None:
        path = Path(env_file).expanduser()
        if not path.is_absolute():
            path = (Path.cwd() / path)
        path = path.resolve()
        if not path.is_file():
            raise CliError(f"No existe el archivo de entorno indicado: {path}")
        candidates = (path,)
    else:
        candidates = default_env_candidates(backend_dir)

    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            text = candidate.read_text(encoding="utf-8")
        except OSError as exc:
            raise CliError(f"No se pudo leer el archivo de entorno {candidate}: {exc.strerror or exc}") from None
        for line in text.splitlines():
            parsed = _parse_env_line(line)
            if parsed is None:
                continue
            key, value = parsed
            if key not in environ:
                environ[key] = value
        return candidate
    return None


# ---------------------------------------------------------------------------
# Credenciales
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Credentials:
    api_id: int
    api_hash: str
    bot_token: str

    def secrets(self) -> tuple:
        """Valores que jamás deben aparecer en salida o errores."""
        return (self.bot_token, self.api_hash)


def load_credentials(environ: Optional[Mapping] = None) -> Credentials:
    """Lee y valida TG_API_ID/TG_API_HASH/TG_BOT_TOKEN del entorno.

    Los errores nombran las variables que faltan o son inválidas, pero
    nunca muestran sus valores.
    """
    if environ is None:
        environ = os.environ
    raw_id = str(environ.get("TG_API_ID") or "").strip()
    api_hash = str(environ.get("TG_API_HASH") or "").strip()
    bot_token = str(environ.get("TG_BOT_TOKEN") or "").strip()

    missing = []
    if not raw_id:
        missing.append("TG_API_ID")
    if not api_hash or _PLACEHOLDER_MARKER in api_hash:
        missing.append("TG_API_HASH")
    if not bot_token or _PLACEHOLDER_MARKER in bot_token:
        missing.append("TG_BOT_TOKEN")
    if missing:
        raise CliError(
            "Faltan credenciales: define " + ", ".join(missing) +
            " en el entorno o en el archivo .env (ver .env.example). "
            "Las CLI no leen backend/config.json.")
    try:
        api_id = int(raw_id)
    except ValueError:
        raise CliError("TG_API_ID debe ser un número entero (el de https://my.telegram.org).") from None
    if api_id <= 0:
        raise CliError("TG_API_ID debe ser un número entero positivo.")
    return Credentials(api_id=api_id, api_hash=api_hash, bot_token=bot_token)


def redact_secrets(text: object, secrets) -> str:
    """Sustituye cualquier secreto conocido en ``text`` por ``***``."""
    result = str(text)
    for secret in secrets or ():
        if secret:
            result = result.replace(str(secret), "***")
    return result


# ---------------------------------------------------------------------------
# Sesión MTProto: ruta absoluta y permisos restrictivos
# ---------------------------------------------------------------------------

def session_path(session_arg: Optional[object] = None,
                 environ: Optional[Mapping] = None,
                 backend_dir: Path = BACKEND_DIR) -> Path:
    """Ruta absoluta de la sesión (sin la extensión ``.session``).

    - Con ``--session`` se usa esa ruta; si es relativa se resuelve contra
      el directorio de trabajo actual.
    - Sin ella, la sesión vive junto al resto de datos de la aplicación:
      ``$NIGRO_DATA_DIR`` si está definido (igual que ``backend/main.py``)
      o ``backend/`` en caso contrario, con el nombre histórico
      ``nigroserver_session``.
    """
    if environ is None:
        environ = os.environ
    if session_arg:
        path = Path(session_arg).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
    else:
        data_dir = str(environ.get("NIGRO_DATA_DIR") or "").strip()
        base = Path(data_dir).expanduser() if data_dir else Path(backend_dir)
        if not base.is_absolute():
            base = Path.cwd() / base
        path = base / DEFAULT_SESSION_NAME
    path = path.resolve()
    if path.name.endswith(".session"):
        path = path.with_name(path.name[:-len(".session")])
    return path


def _session_files(path: Path) -> tuple:
    """Archivos que Telethon/SQLite pueden crear para una sesión."""
    return (
        Path(str(path) + ".session"),
        Path(str(path) + ".session-journal"),
        Path(str(path) + ".session-wal"),
        Path(str(path) + ".session-shm"),
    )


def protect_session_files(path: Path) -> None:
    """Crea la carpeta de la sesión si falta y restringe sus permisos.

    En POSIX la carpeta creada queda ``0700`` y cada archivo de sesión
    existente ``0600``. Una carpeta ya existente no se toca (puede ser
    ``backend/``). En Windows los permisos POSIX no aplican y la
    protección depende de la ACL de la carpeta del usuario.
    """
    parent = Path(path).parent
    if not parent.is_dir():
        parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                parent.chmod(stat.S_IRWXU)
            except OSError:
                pass
    if os.name != "posix":
        return
    for candidate in _session_files(Path(path)):
        if candidate.is_file():
            try:
                candidate.chmod(stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass


@contextmanager
def _restrictive_umask() -> Iterator[None]:
    """Umask 0077 mientras Telethon crea la sesión (solo POSIX)."""
    if os.name != "posix":
        yield
        return
    previous = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(previous)


# ---------------------------------------------------------------------------
# Enlace de invitación (resolver.py)
# ---------------------------------------------------------------------------

def parse_invite_hash(value: object) -> str:
    """Extrae el hash de un enlace de invitación sin imprimirlo nunca.

    Acepta ``https://t.me/+HASH``, ``https://t.me/joinchat/HASH``,
    ``t.me/+HASH``, ``+HASH`` o el hash a secas. Cualquier otra cosa
    lanza :class:`CliError` con un mensaje genérico que no repite la
    entrada (el enlace es un secreto de acceso).
    """
    raw = str(value or "").strip()
    candidate = ""
    if raw:
        lowered = raw.lower()
        if "://" in raw or lowered.startswith(("t.me/", "telegram.me/",
                                               "www.t.me/", "www.telegram.me/")):
            parsed = urlparse(raw if "://" in raw else "https://" + raw)
            if parsed.scheme not in ("http", "https") or \
                    (parsed.hostname or "").lower() not in _INVITE_HOSTS or \
                    parsed.query or parsed.fragment:
                raise CliError("Enlace de invitación no válido: se esperaba un enlace t.me/+… o t.me/joinchat/…")
            parts = [part for part in parsed.path.split("/") if part]
            if len(parts) == 1 and parts[0].startswith("+"):
                candidate = parts[0][1:]
            elif len(parts) == 2 and parts[0] == "joinchat":
                candidate = parts[1]
            else:
                raise CliError("Enlace de invitación no válido: se esperaba un enlace t.me/+… o t.me/joinchat/…")
        else:
            candidate = raw[1:] if raw.startswith("+") else raw
    if not _INVITE_HASH_RE.match(candidate):
        raise CliError("Enlace de invitación no válido: se esperaba un enlace t.me/+… o t.me/joinchat/…")
    return candidate


def resolve_invite_hash(invite_arg: Optional[str] = None,
                        environ: Optional[Mapping] = None) -> str:
    """Hash de invitación desde el argumento o de ``TG_INVITE_LINK``.

    El argumento tiene prioridad; la variable de entorno es la opción
    recomendada porque el argumento puede quedar en el historial del
    shell. El valor nunca se imprime.
    """
    if environ is None:
        environ = os.environ
    value = (invite_arg or "").strip() or str(environ.get("TG_INVITE_LINK") or "").strip()
    if not value:
        raise CliError(
            "Falta el enlace de invitación: pásalo como argumento o define "
            "TG_INVITE_LINK en el entorno/.env (recomendado, no queda en el historial).")
    return parse_invite_hash(value)


def format_channel_id(chat_id: object) -> str:
    """ID en el formato ``-100…`` que usa TeleVault para canales/grupos."""
    value = int(chat_id)
    if value < 0:
        return str(value)
    return f"-100{value}"


# ---------------------------------------------------------------------------
# Cliente del bot
# ---------------------------------------------------------------------------

def _default_client_factory(session: Path, credentials: Credentials):
    # Import perezoso: importar este módulo (o --help) no exige Telethon.
    from telethon import TelegramClient

    return TelegramClient(str(session), credentials.api_id, credentials.api_hash)


@asynccontextmanager
async def bot_client(credentials: Credentials, session: Path,
                     client_factory: Optional[Callable] = None) -> AsyncIterator[object]:
    """Conecta como bot y garantiza desconexión y sesión protegida.

    ``client_factory(session, credentials)`` es inyectable para tests.
    """
    factory = client_factory or _default_client_factory
    protect_session_files(session)
    client = factory(session, credentials)
    try:
        with _restrictive_umask():
            await client.start(bot_token=credentials.bot_token)
        protect_session_files(session)
        yield client
    finally:
        try:
            await client.disconnect()
        finally:
            protect_session_files(session)


def add_common_arguments(parser) -> None:
    """Argumentos comunes a login.py y resolver.py."""
    parser.add_argument(
        "--env-file", metavar="RUTA", default=None,
        help="archivo .env concreto (por defecto: .env en la raíz del proyecto "
             "o en backend/; las variables ya presentes en el entorno tienen prioridad)")
    parser.add_argument(
        "--session", metavar="RUTA", default=None,
        help="ruta de la sesión MTProto, sin extensión .session (por defecto: "
             "backend/nigroserver_session, la misma de la aplicación; se resuelve "
             "a ruta absoluta y se protege con permisos 0600 en POSIX)")
