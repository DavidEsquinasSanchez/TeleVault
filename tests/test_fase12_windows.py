import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from paths import resolve_dirs  # noqa: E402


class WindowsAutonomoTests(unittest.TestCase):
    def test_rutas_desarrollo(self):
        base, data, frontend = resolve_dirs(
            ROOT / "backend", environ={}, frozen=False)
        self.assertEqual(data, ROOT / "backend")
        self.assertEqual(frontend, ROOT)

    def test_rutas_frozen_junto_al_exe(self):
        exe = ROOT / "dist" / "TeleVault" / "TeleVault.exe"
        base, data, frontend = resolve_dirs(
            ROOT / "backend", environ={}, frozen=True, executable=exe)
        self.assertEqual(frontend, exe.parent)
        self.assertEqual(data, exe.parent / "data")

    def test_frozen_frontend_en_internal(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "_internal").mkdir()
            (root / "_internal" / "index.html").write_text("x", encoding="utf-8")
            base, data, frontend = resolve_dirs(
                ROOT / "backend", environ={}, frozen=True,
                executable=root / "TeleVault.exe")
            self.assertEqual(frontend, root / "_internal")
            self.assertEqual(data, root / "data")

    def test_env_sigue_mandando(self):
        base, data, frontend = resolve_dirs(
            ROOT / "backend",
            environ={"TELEVAULT_DATA_DIR": "/tmp/datos",
                     "TELEVAULT_FRONTEND_DIR": "/tmp/front"},
            frozen=True, executable="/opt/TeleVault/TeleVault.exe")
        self.assertEqual(data, Path("/tmp/datos"))
        self.assertEqual(frontend, Path("/tmp/front"))

    def test_spec_y_build_presentes(self):
        spec = (ROOT / "TeleVault.spec").read_text(encoding="utf-8")
        compile(spec, "TeleVault.spec", "exec")
        self.assertIn("COLLECT", spec)
        self.assertIn("release_public_key.pem", spec)
        self.assertTrue((ROOT / "build_windows.bat").is_file())
        self.assertTrue((ROOT / "tools" / "build_windows.py").is_file())
        self.assertTrue((ROOT / "docs" / "ci-windows-build.yml.txt").is_file())
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("dist/", gitignore)
        self.assertIn(".venv-build/", gitignore)


if __name__ == "__main__":
    unittest.main()
