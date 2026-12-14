"""Tests de regresión Fase 0/1 (v3.7.1): saneado, emparejamiento y XSS estático."""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from security_utils import (  # noqa: E402
    decide_pairing,
    generate_pairing_code,
    is_owner_command_allowed,
    safe_destination,
    sanitize_download_name,
    sanitize_filename,
    verify_pairing_code,
)


class TestSanitizeDownloadName(unittest.TestCase):
    def test_path_traversal(self):
        self.assertEqual(sanitize_download_name("../../etc/passwd.mkv"), "passwd.mkv")
        self.assertEqual(sanitize_download_name("..\\..\\windows\\evil.mp4"), "evil.mp4")
        self.assertEqual(sanitize_download_name("/abs/path/peli.mkv"), "peli.mkv")

    def test_windows_drive_and_reserved_chars(self):
        self.assertEqual(sanitize_download_name('C:\\peli: "x" <y>.mkv'), "peli_ _x_ _y_.mkv")
        self.assertEqual(sanitize_download_name("CON.mkv"), "_CON.mkv")
        self.assertEqual(sanitize_download_name("nul.mp4"), "_nul.mp4")
        self.assertEqual(sanitize_download_name("com1.mkv"), "_com1.mkv")

    def test_trailing_dots_and_spaces(self):
        self.assertEqual(sanitize_download_name("peli.mkv...   "), "peli.mkv")
        self.assertEqual(sanitize_download_name("peli .mkv"), "peli.mkv")

    def test_disallowed_extension_falls_back(self):
        self.assertEqual(sanitize_download_name("peli.exe"), "peli.bin")
        self.assertEqual(sanitize_download_name("peli.bat", fallback_ext=".mkv"), "peli.mkv")
        self.assertEqual(sanitize_download_name("peli.sh", fallback_ext=".exe"), "peli.bin")
        self.assertEqual(sanitize_download_name("sin-extension"), "sin-extension.bin")

    def test_empty_and_dot_names(self):
        self.assertEqual(sanitize_download_name(""), "descarga.bin")
        self.assertEqual(sanitize_download_name(".."), "descarga.bin")
        self.assertEqual(sanitize_filename("..."), "")

    def test_long_name_truncated_preserving_ext(self):
        name = sanitize_download_name("a" * 300 + ".mkv")
        self.assertLessEqual(len(name), 200)
        self.assertTrue(name.endswith(".mkv"))

    def test_safe_destination_stays_inside(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = safe_destination(tmp, "../../fuera.mkv")
            self.assertEqual(dest.parent, pathlib.Path(tmp).resolve())
            self.assertEqual(dest.name, "fuera.mkv")


class TestPairing(unittest.TestCase):
    def test_valid_code_pairs_once(self):
        code, record = generate_pairing_code(now=1000.0)
        ok, reason, updated = decide_pairing(None, 111, record, code, now=1001.0)
        self.assertTrue(ok)
        self.assertEqual(reason, "paired")
        self.assertIsNone(updated)  # consumido
        # Reutilizar el mismo código sin registro ya no sirve
        ok2, _, _ = decide_pairing(None, 222, None, code, now=1002.0)
        self.assertFalse(ok2)

    def test_code_stored_hashed(self):
        code, record = generate_pairing_code(now=1000.0)
        self.assertNotIn(code.replace("-", ""), str(record))
        self.assertEqual(len(record["hash"]), 64)

    def test_invalid_and_expired_code(self):
        code, record = generate_pairing_code(now=1000.0, ttl=600)
        ok, updated = verify_pairing_code(record, "XXXX-XXXX", now=1001.0)
        self.assertFalse(ok)
        self.assertEqual(updated["attempts"], 1)
        ok, updated = verify_pairing_code(record, code, now=1000.0 + 601)
        self.assertFalse(ok)
        self.assertIsNone(updated)

    def test_attempts_exhausted(self):
        code, record = generate_pairing_code(now=1000.0)
        for _ in range(5):
            ok, record = verify_pairing_code(record, "AAAA-AAAA", now=1001.0)
            self.assertFalse(ok)
        self.assertIsNone(record)

    def test_owner_immutable(self):
        code, record = generate_pairing_code(now=1000.0)
        ok, reason, _ = decide_pairing(111, 222, record, code, now=1001.0)
        self.assertFalse(ok)
        self.assertEqual(reason, "owner_immutable")
        ok, reason, _ = decide_pairing(111, 111, record, code, now=1001.0)
        self.assertTrue(ok)
        self.assertEqual(reason, "already_owner")

    def test_owner_commands(self):
        for cmd in ("/backup", "/restore", "/status", "/backup@MiBot"):
            self.assertTrue(is_owner_command_allowed(111, 111, cmd))
            self.assertFalse(is_owner_command_allowed(111, 222, cmd))
            self.assertFalse(is_owner_command_allowed(None, 111, cmd))
        self.assertFalse(is_owner_command_allowed(111, 111, "/start"))


class TestNoKnownXssSinks(unittest.TestCase):
    """Comprobación estática: los puntos corregidos no deben reaparecer."""

    @classmethod
    def setUpClass(cls):
        cls.app = "\n".join((ROOT / "js" / n).read_text(encoding="utf-8") for n in ("app.js", "sidebar.js", "form.js", "downloads.js", "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js"))
        cls.telegram = (ROOT / "js" / "telegram.js").read_text(encoding="utf-8")
        cls.main = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "backend").glob("*.py")))

    def test_no_external_data_in_innerhtml(self):
        forbidden = [
            "itemEl.innerHTML = `<span>${html}</span>`",
            "titleSpan.innerHTML = (c.title",
            'title="${item.error',
            "${item.relative_path}</span>",
            "buildDestinationOptionsHtml",
            "Error al cargar: ${error.message}</div>",
            'suggestion-empty">No se encontraron canales guardados que coincidan con "${filterText',
            "block.innerHTML = html",
        ]
        for pattern in forbidden:
            self.assertNotIn(pattern, self.app, pattern)

    def test_token_not_in_dom_or_query(self):
        self.assertNotIn("apiToken", self.telegram)
        self.assertNotIn("API_TOKEN", self.telegram)
        self.assertNotIn("?token=", self.telegram)
        self.assertNotIn("nigro-token", self.main)
        self.assertNotIn("token_query", self.main)
        self.assertIn("HttpOnly", self.main)
        self.assertIn("SameSite=Strict", self.main)

    def test_no_auto_owner_assignment(self):
        self.assertNotIn("Chat privado detectado automáticamente", self.main)
        self.assertIn("decide_pairing", self.main)
        self.assertIn("/pair", self.main)

    def test_updater_install_signed_only(self):
        # Fase 2: el cliente no aporta URL/tag; instala solo releases firmadas.
        self.assertNotIn("downloadUrl", self.main)
        self.assertIn("install_latest_update", self.main)
        self.assertIn("409", self.main)


if __name__ == "__main__":
    unittest.main()
