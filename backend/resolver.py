"""Resuelve un enlace de invitación al ID numérico del canal/grupo.

Uso (con TeleVault detenido, para no compartir la sesión SQLite):

    TG_INVITE_LINK='https://t.me/+…' python backend/resolver.py
    python backend/resolver.py 'https://t.me/+…'

La variable de entorno es la opción recomendada: un enlace pasado como
argumento puede quedar en el historial del shell. El enlace/hash nunca se
imprime. Lee TG_API_ID, TG_API_HASH y TG_BOT_TOKEN del entorno o del
archivo ``.env`` (no de ``backend/config.json``). Importar este módulo no
conecta ni exige credenciales; todo ocurre en ``main()``.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Callable, MutableMapping, Optional, Sequence

try:  # ejecución como script (python backend/resolver.py)
    from cli_common import (
        CliError, add_common_arguments, bot_client, format_channel_id,
        load_credentials, load_env, redact_secrets, resolve_invite_hash,
        session_path,
    )
except ImportError:  # importación como paquete (backend.resolver)
    from backend.cli_common import (
        CliError, add_common_arguments, bot_client, format_channel_id,
        load_credentials, load_env, redact_secrets, resolve_invite_hash,
        session_path,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resolver.py",
        description="Resuelve un enlace de invitación de Telegram al ID numérico "
                    "(-100…) del canal o grupo, usando TG_API_ID, TG_API_HASH y "
                    "TG_BOT_TOKEN del entorno o del .env.")
    parser.add_argument(
        "invite", nargs="?", default=None, metavar="ENLACE",
        help="enlace de invitación (https://t.me/+… o https://t.me/joinchat/…). "
             "Si se omite se usa TG_INVITE_LINK, que es lo recomendado: el "
             "argumento puede quedar en el historial del shell. Nunca se imprime.")
    add_common_arguments(parser)
    return parser


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def _default_request_factory(invite_hash: str):
    # Import perezoso: importar este módulo (o --help) no exige Telethon.
    from telethon.tl.functions.messages import CheckChatInviteRequest

    return CheckChatInviteRequest(invite_hash)


async def run_resolver(credentials, session: Path, invite_hash: str,
                       client_factory: Optional[Callable] = None,
                       request_factory: Optional[Callable] = None) -> Optional[str]:
    """Devuelve el ID ``-100…`` si el bot ya tiene acceso, o None si no."""
    make_request = request_factory or _default_request_factory
    async with bot_client(credentials, session, client_factory) as client:
        result = await client(make_request(invite_hash))
    chat = getattr(result, "chat", None)
    if chat is None or getattr(chat, "id", None) is None:
        return None
    return format_channel_id(chat.id)


def main(argv: Optional[Sequence[str]] = None,
         environ: Optional[MutableMapping] = None,
         client_factory: Optional[Callable] = None,
         request_factory: Optional[Callable] = None) -> int:
    args = parse_args(argv)
    credentials = None
    invite_hash = ""
    try:
        load_env(args.env_file, environ)
        credentials = load_credentials(environ)
        invite_hash = resolve_invite_hash(args.invite, environ)
        session = session_path(args.session, environ)
        channel_id = asyncio.run(
            run_resolver(credentials, session, invite_hash,
                         client_factory, request_factory))
    except CliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Cancelado.", file=sys.stderr)
        return 130
    except Exception as exc:  # red, enlace caducado/revocado, sesión bloqueada…
        secrets = (credentials.secrets() if credentials else ()) + (invite_hash,)
        print(f"Error al resolver la invitación: {redact_secrets(exc, secrets)}",
              file=sys.stderr)
        return 1
    if channel_id is None:
        print("La invitación es válida, pero el bot aún no es miembro: "
              "añádelo al canal/grupo y vuelve a intentarlo para obtener el ID.")
        return 0
    print(f"ID numérico del canal/grupo: {channel_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
