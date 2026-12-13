"""Comprueba que las credenciales del bot conectan con Telegram.

Uso (con TeleVault detenido, para no compartir la sesión SQLite):

    python backend/login.py [--env-file RUTA] [--session RUTA]

Lee TG_API_ID, TG_API_HASH y TG_BOT_TOKEN del entorno o del archivo
``.env`` (no de ``backend/config.json``) y muestra la identidad del bot.
Importar este módulo no conecta ni exige credenciales; todo ocurre en
``main()``.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Callable, Mapping, MutableMapping, Optional, Sequence

try:  # ejecución como script (python backend/login.py)
    from cli_common import (
        CliError, add_common_arguments, bot_client, load_credentials,
        load_env, redact_secrets, session_path,
    )
except ImportError:  # importación como paquete (backend.login)
    from backend.cli_common import (
        CliError, add_common_arguments, bot_client, load_credentials,
        load_env, redact_secrets, session_path,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="login.py",
        description="Verifica la conexión del bot de TeleVault con Telegram "
                    "usando TG_API_ID, TG_API_HASH y TG_BOT_TOKEN del entorno o del .env.")
    add_common_arguments(parser)
    return parser


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


async def run_login(credentials, session: Path,
                    client_factory: Optional[Callable] = None) -> str:
    """Conecta como bot y devuelve su identidad pública (@usuario o id)."""
    async with bot_client(credentials, session, client_factory) as client:
        me = await client.get_me()
    username = getattr(me, "username", "") or ""
    if username:
        return f"@{username}"
    return f"id {getattr(me, 'id', '?')}"


def main(argv: Optional[Sequence[str]] = None,
         environ: Optional[MutableMapping] = None,
         client_factory: Optional[Callable] = None) -> int:
    args = parse_args(argv)
    credentials = None
    try:
        load_env(args.env_file, environ)
        credentials = load_credentials(environ)
        session = session_path(args.session, environ)
        identity = asyncio.run(run_login(credentials, session, client_factory))
    except CliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Cancelado.", file=sys.stderr)
        return 130
    except Exception as exc:  # red, token revocado, sesión bloqueada…
        secrets = credentials.secrets() if credentials else ()
        print(f"Error al conectar con Telegram: {redact_secrets(exc, secrets)}",
              file=sys.stderr)
        return 1
    print(f"Conexión exitosa. Autenticado como el bot: {identity}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
