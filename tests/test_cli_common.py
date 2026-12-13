"""Tests de las CLI (login.py/resolver.py) y de backend/cli_common.py.

Sin red ni Telegram: el cliente se sustituye por un doble y las
credenciales son ficticias. Importar login/resolver no debe conectar ni
exigir credenciales (antes lo hacían al importarse).
"""
import asyncio
import contextlib
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import cli_common  # noqa: E402
import login  # noqa: E402
import resolver  # noqa: E402
from cli_common import CliError, Credentials  # noqa: E402

FAKE_ENV = {
    "TG_API_ID": "123456",
    "TG_API_HASH": "hash-ficticio-no-real",
    "TG_BOT_TOKEN": "123456:token-ficticio-no-real",
}
INVITE_HASH = "AbCdEfGhIjKlMnOpQrStUv"


class FakeClient:
    """Doble de TelegramClient: registra llamadas y crea la sesión."""

    def __init__(self, session, credentials, result=None):
        self.session = Path(session)
        self.credentials = credentials
        self.result = result
        self.started_with = None
        self.disconnected = False
        self.requests = []

    async def start(self, bot_token=None):
        self.started_with = bot_token
        Path(str(self.session) + ".session").write_text("fake", encoding="utf-8")
        return self

    async def get_me(self):
        return SimpleNamespace(username="bot_de_prueba", id=999)

    async def __call__(self, request):
        self.requests.append(request)
        return self.result

    async def disconnect(self):
        self.disconnected = True


def fake_factory(result=None, holder=None):
    def factory(session, credentials):
        client = FakeClient(session, credentials, result=result)
        if holder is not None:
            holder.append(client)
        return client
    return factory


class LoadEnvTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.backend = self.base / "backend"
        self.backend.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_raiz_antes_que_backend_y_entorno_gana(self):
        (self.base / ".env").write_text(
            "TG_API_ID=111\nTG_API_HASH=de-la-raiz\n", encoding="utf-8")
        (self.backend / ".env").write_text(
            "TG_API_ID=222\nTG_BOT_TOKEN=de-backend\n", encoding="utf-8")
        environ = {"TG_API_HASH": "del-entorno"}
        loaded = cli_common.load_env(environ=environ, backend_dir=self.backend)
        self.assertEqual(loaded, self.base / ".env")
        self.assertEqual(environ["TG_API_ID"], "111")
        self.assertEqual(environ["TG_API_HASH"], "del-entorno")  # no se sobrescribe
        self.assertNotIn("TG_BOT_TOKEN", environ)  # solo se lee un archivo

    def test_backend_como_respaldo_y_sin_env_no_es_error(self):
        environ = {}
        self.assertIsNone(cli_common.load_env(environ=environ, backend_dir=self.backend))
        (self.backend / ".env").write_text("TG_API_ID=222\n", encoding="utf-8")
        loaded = cli_common.load_env(environ=environ, backend_dir=self.backend)
        self.assertEqual(loaded, self.backend / ".env")
        self.assertEqual(environ["TG_API_ID"], "222")

    def test_formato_export_comillas_y_comentarios(self):
        env_file = self.base / "custom.env"
        env_file.write_text(
            "# comentario\n"
            "\n"
            "export TG_API_ID='123456'\n"
            'TG_API_HASH="hash-con=igual"\n'
            "linea-sin-igual\n"
            "1CLAVE_INVALIDA=x\n"
            "TG_BOT_TOKEN=token-ficticio\n",
            encoding="utf-8")
        environ = {}
        loaded = cli_common.load_env(env_file, environ=environ)
        self.assertEqual(loaded, env_file.resolve())
        self.assertEqual(environ, {
            "TG_API_ID": "123456",
            "TG_API_HASH": "hash-con=igual",
            "TG_BOT_TOKEN": "token-ficticio",
        })

    def test_env_file_explicito_inexistente_es_error(self):
        with self.assertRaises(CliError):
            cli_common.load_env(self.base / "no-existe.env", environ={})


class CredentialsTests(unittest.TestCase):
    def test_validas(self):
        creds = cli_common.load_credentials(dict(FAKE_ENV))
        self.assertEqual(creds, Credentials(123456, FAKE_ENV["TG_API_HASH"],
                                            FAKE_ENV["TG_BOT_TOKEN"]))

    def test_faltantes_nombran_variables_sin_valores(self):
        with self.assertRaises(CliError) as ctx:
            cli_common.load_credentials({"TG_API_HASH": "valor-que-no-debe-salir"})
        message = str(ctx.exception)
        self.assertIn("TG_API_ID", message)
        self.assertIn("TG_BOT_TOKEN", message)
        self.assertNotIn("valor-que-no-debe-salir", message)

    def test_api_id_no_numerico_y_placeholders(self):
        env = dict(FAKE_ENV, TG_API_ID="no-es-numero")
        with self.assertRaises(CliError) as ctx:
            cli_common.load_credentials(env)
        self.assertNotIn("no-es-numero", str(ctx.exception))
        env = dict(FAKE_ENV, TG_BOT_TOKEN="PON_AQUI_TU_TOKEN")
        with self.assertRaises(CliError):
            cli_common.load_credentials(env)

    def test_redact_secrets(self):
        text = cli_common.redact_secrets(
            f"fallo con {FAKE_ENV['TG_BOT_TOKEN']} y {INVITE_HASH}",
            (FAKE_ENV["TG_BOT_TOKEN"], INVITE_HASH, ""))
        self.assertNotIn(FAKE_ENV["TG_BOT_TOKEN"], text)
        self.assertNotIn(INVITE_HASH, text)


class SessionPathTests(unittest.TestCase):
    def test_por_defecto_absoluta_en_backend(self):
        path = cli_common.session_path(environ={})
        self.assertTrue(path.is_absolute())
        self.assertEqual(path, cli_common.BACKEND_DIR / "nigroserver_session")

    def test_nigro_data_dir_como_en_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = cli_common.session_path(environ={"NIGRO_DATA_DIR": tmp})
            self.assertEqual(path, Path(tmp).resolve() / "nigroserver_session")

    def test_relativa_se_resuelve_y_quita_extension(self):
        path = cli_common.session_path("mi-sesion.session", environ={})
        self.assertTrue(path.is_absolute())
        self.assertEqual(path.name, "mi-sesion")
        self.assertEqual(path.parent, Path.cwd().resolve())

    @unittest.skipUnless(os.name == "posix", "permisos POSIX")
    def test_protect_session_files_0600_y_carpeta_0700(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "nueva" / "sesion"
            cli_common.protect_session_files(session)
            self.assertEqual(stat.S_IMODE(session.parent.stat().st_mode), 0o700)
            session_file = Path(str(session) + ".session")
            session_file.write_text("fake", encoding="utf-8")
            session_file.chmod(0o644)
            cli_common.protect_session_files(session)
            self.assertEqual(stat.S_IMODE(session_file.stat().st_mode), 0o600)


class InviteTests(unittest.TestCase):
    def test_formatos_aceptados(self):
        for value in (
            f"https://t.me/+{INVITE_HASH}",
            f"https://t.me/joinchat/{INVITE_HASH}",
            f"t.me/+{INVITE_HASH}",
            f"+{INVITE_HASH}",
            INVITE_HASH,
            f"  https://telegram.me/+{INVITE_HASH}  ",
        ):
            self.assertEqual(cli_common.parse_invite_hash(value), INVITE_HASH, value)

    def test_invalidos_no_repiten_la_entrada(self):
        for value in (
            f"https://ejemplo.com/+{INVITE_HASH}",
            f"https://t.me/canalpublico",
            f"https://t.me/+{INVITE_HASH}?x=1",
            "no es un enlace!!",
            "",
        ):
            with self.assertRaises(CliError) as ctx:
                cli_common.parse_invite_hash(value)
            self.assertNotIn(INVITE_HASH, str(ctx.exception))

    def test_argumento_gana_a_la_variable(self):
        environ = {"TG_INVITE_LINK": "https://t.me/+OtroHashDistinto12345"}
        self.assertEqual(
            cli_common.resolve_invite_hash(f"https://t.me/+{INVITE_HASH}", environ),
            INVITE_HASH)
        self.assertEqual(cli_common.resolve_invite_hash(None, environ),
                         "OtroHashDistinto12345")
        with self.assertRaises(CliError):
            cli_common.resolve_invite_hash(None, {})

    def test_format_channel_id(self):
        self.assertEqual(cli_common.format_channel_id(1234567890), "-1001234567890")
        self.assertEqual(cli_common.format_channel_id(-1001234567890), "-1001234567890")


class CliMainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.session = str(Path(self.tmp.name) / "sesion")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, main, argv, environ, **kwargs):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(argv, environ=environ, **kwargs)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_parsers(self):
        args = login.parse_args([])
        self.assertIsNone(args.env_file)
        self.assertIsNone(args.session)
        args = resolver.parse_args(["--session", "x", "https://t.me/+abc"])
        self.assertEqual(args.session, "x")
        self.assertEqual(args.invite, "https://t.me/+abc")
        self.assertIsNone(resolver.parse_args([]).invite)

    def test_login_ok_sin_imprimir_secretos(self):
        holder = []
        code, out, err = self.run_main(
            login.main, ["--session", self.session], dict(FAKE_ENV),
            client_factory=fake_factory(holder=holder))
        self.assertEqual(code, 0, err)
        self.assertIn("@bot_de_prueba", out)
        self.assertNotIn(FAKE_ENV["TG_BOT_TOKEN"], out + err)
        self.assertNotIn(FAKE_ENV["TG_API_HASH"], out + err)
        self.assertTrue(holder[0].disconnected)
        self.assertTrue(holder[0].session.is_absolute())
        if os.name == "posix":
            mode = stat.S_IMODE(Path(self.session + ".session").stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_login_sin_credenciales_codigo_2(self):
        code, out, err = self.run_main(login.main, [], {})
        self.assertEqual(code, 2)
        self.assertIn("TG_BOT_TOKEN", err)

    def test_resolver_por_variable_sin_imprimir_enlace(self):
        holder = []
        result = SimpleNamespace(chat=SimpleNamespace(id=1234567890))
        environ = dict(FAKE_ENV, TG_INVITE_LINK=f"https://t.me/+{INVITE_HASH}")
        code, out, err = self.run_main(
            resolver.main, ["--session", self.session], environ,
            client_factory=fake_factory(result=result, holder=holder),
            request_factory=lambda h: ("request", h))
        self.assertEqual(code, 0, err)
        self.assertIn("-1001234567890", out)
        self.assertNotIn(INVITE_HASH, out + err)
        self.assertEqual(holder[0].requests, [("request", INVITE_HASH)])
        self.assertTrue(holder[0].disconnected)

    def test_resolver_sin_acceso_todavia(self):
        result = SimpleNamespace(title="Canal", participants_count=3)
        environ = dict(FAKE_ENV, TG_INVITE_LINK=f"https://t.me/joinchat/{INVITE_HASH}")
        code, out, err = self.run_main(
            resolver.main, ["--session", self.session], environ,
            client_factory=fake_factory(result=result),
            request_factory=lambda h: h)
        self.assertEqual(code, 0, err)
        self.assertIn("aún no es miembro", out)
        self.assertNotIn(INVITE_HASH, out + err)

    def test_resolver_sin_enlace_codigo_2(self):
        code, out, err = self.run_main(resolver.main, [], dict(FAKE_ENV))
        self.assertEqual(code, 2)
        self.assertIn("TG_INVITE_LINK", err)

    def test_error_de_red_redacta_secretos(self):
        class ExplodingClient(FakeClient):
            async def start(self, bot_token=None):
                raise RuntimeError(f"token {bot_token} rechazado")

        def factory(session, credentials):
            return ExplodingClient(session, credentials)

        code, out, err = self.run_main(
            login.main, ["--session", self.session], dict(FAKE_ENV),
            client_factory=factory)
        self.assertEqual(code, 1)
        self.assertNotIn(FAKE_ENV["TG_BOT_TOKEN"], out + err)

    def test_bot_client_desconecta_aunque_falle_el_cuerpo(self):
        holder = []
        creds = cli_common.load_credentials(dict(FAKE_ENV))

        async def scenario():
            with self.assertRaises(RuntimeError):
                async with cli_common.bot_client(
                        creds, Path(self.session), fake_factory(holder=holder)):
                    raise RuntimeError("boom")

        asyncio.run(scenario())
        self.assertTrue(holder[0].disconnected)


if __name__ == "__main__":
    unittest.main()
