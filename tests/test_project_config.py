"""Tests de configuracion del proyecto: lock reproducible, CI y Dependabot."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_lock  # noqa: E402


class CheckLockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.req = Path(self.tmp.name) / "requirements.txt"
        self.lock = Path(self.tmp.name) / "requirements.lock"
        self.req.write_text("fastapi>=0.115,<1\n", encoding="utf-8")
        self.lock.write_text("fastapi==0.115.0 --hash=sha256:abc\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sin_lock(self):
        self.lock.unlink()
        self.assertEqual(check_lock.check(self.req, self.lock), 1)

    def test_lock_sin_cabecera_es_desactualizado(self):
        self.assertEqual(check_lock.check(self.req, self.lock), 2)

    def test_stamp_y_check_ok(self):
        self.assertEqual(check_lock.stamp(self.req, self.lock), 0)
        self.assertEqual(check_lock.check(self.req, self.lock), 0)

    def test_cambio_en_requirements_invalida(self):
        check_lock.stamp(self.req, self.lock)
        self.req.write_text("fastapi>=0.116,<1\n", encoding="utf-8")
        self.assertEqual(check_lock.check(self.req, self.lock), 2)

    def test_crlf_no_invalida(self):
        check_lock.stamp(self.req, self.lock)
        self.req.write_bytes(b"fastapi>=0.115,<1\r\n")
        self.assertEqual(check_lock.check(self.req, self.lock), 0)


class RepoConfigTests(unittest.TestCase):
    def test_lock_versionado_al_dia_y_con_hashes(self):
        self.assertEqual(
            check_lock.check(ROOT / "requirements.txt", ROOT / "requirements.lock"), 0,
            "requirements.lock desactualizado: regenerar (ver docs/DESARROLLO.md)")
        lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
        self.assertIn("--hash=sha256:", lock)
        # Todas las dependencias directas estan fijadas con version exacta.
        for name in ("telethon", "fastapi", "uvicorn", "python-multipart",
                     "imageio-ffmpeg", "cryptography"):
            self.assertRegex(lock, rf"(?m)^{re.escape(name)}==")

    def test_requirements_con_rangos_acotados(self):
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            self.assertTrue("==" in line or "<" in line, f"sin limite superior: {line}")

    def test_pyproject_requires_python_y_version(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('requires-python = ">=3.10', text)
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertIn(f'version = "{version}"', text)

    def test_ci_matriz_completa(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for token in ("ubuntu-latest", "windows-latest", '"3.10"', '"3.11"',
                      '"3.12"', '"3.13"', "unittest", "node --check",
                      "--require-hashes"):
            self.assertIn(token, ci)

    def test_dependabot_pip_y_actions(self):
        dep = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn('package-ecosystem: "pip"', dep)
        self.assertIn('package-ecosystem: "github-actions"', dep)

    def test_gitignore_no_ignora_el_lock(self):
        lines = [l.strip() for l in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
        self.assertNotIn("requirements.lock", lines)


if __name__ == "__main__":
    unittest.main()
