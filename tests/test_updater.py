"""Tests Fase 2 (v3.7.2): actualizador firmado y transaccional.

Genera claves Ed25519 temporales en cada test; no toca la red ni la
instalación real (todo ocurre en directorios temporales).
"""
import hashlib
import io
import json
import pathlib
import sys
import tempfile
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import updater  # noqa: E402
from updater import UpdateBlockedError, UpdateError  # noqa: E402

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    HAS_CRYPTOGRAPHY = True
except ImportError:
    HAS_CRYPTOGRAPHY = False


def make_zip(files: dict, extra_entries=None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
        for name, content, external_attr in (extra_entries or []):
            info = zipfile.ZipInfo(name)
            info.external_attr = external_attr
            zf.writestr(info, content)
    return buf.getvalue()


def package_files(version="3.7.2", requirements="cryptography>=42,<46\n"):
    return {
        "VERSION": version + "\n",
        "backend/main.py": "# main nuevo\n",
        "backend/updater.py": "# updater nuevo\n",
        "index.html": "<html>nuevo</html>\n",
        "requirements.txt": requirements,
        "js/app.js": "// app nueva\n",
    }


@unittest.skipUnless(HAS_CRYPTOGRAPHY, "cryptography no instalada")
class UpdaterTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name)
        self.app = self.base / "app"
        (self.app / "backend").mkdir(parents=True)
        (self.app / "js").mkdir()
        (self.app / "VERSION").write_text("3.7.1\n")
        (self.app / "backend" / "main.py").write_text("# main viejo\n")
        (self.app / "backend" / "updater.py").write_text("# updater viejo\n")
        (self.app / "backend" / "config.json").write_text('{"secreto": true}')
        (self.app / "index.html").write_text("<html>viejo</html>\n")
        (self.app / "requirements.txt").write_text("fastapi\n")
        (self.app / "js" / "app.js").write_text("// app vieja\n")

        self.private_key = Ed25519PrivateKey.generate()
        self.public_path = self.base / "release_public_key.pem"
        self.public_path.write_bytes(self.private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        ))

    def signed_package(self, version="3.7.2", files=None, extra_entries=None,
                       manifest_overrides=None, sign_with=None):
        zip_bytes = make_zip(files or package_files(version), extra_entries)
        manifest = {
            "version": version,
            "tag": f"v{version}",
            "file": f"TeleVault-v{version}.zip",
            "sha256": hashlib.sha256(zip_bytes).hexdigest(),
            "size": len(zip_bytes),
        }
        if manifest_overrides:
            manifest.update(manifest_overrides)
        manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode()
        signature = (sign_with or self.private_key).sign(manifest_bytes)
        return zip_bytes, manifest_bytes, signature

    def install(self, zip_bytes, manifest_bytes, signature, **kwargs):
        kwargs.setdefault("app_dir", self.app)
        kwargs.setdefault("public_key_path", self.public_path)
        kwargs.setdefault("pip_runner", lambda app_dir: None)
        return updater.install_from_package(zip_bytes, manifest_bytes, signature, **kwargs)

    def assert_app_unchanged(self):
        self.assertEqual((self.app / "VERSION").read_text(), "3.7.1\n")
        self.assertEqual((self.app / "backend" / "main.py").read_text(), "# main viejo\n")
        self.assertEqual((self.app / "index.html").read_text(), "<html>viejo</html>\n")


class TestHappyPath(UpdaterTestCase):
    def test_installs_signed_package_and_protects_user_data(self):
        files = package_files()
        files["backend/config.json"] = '{"secreto": false}'
        files[".env"] = "TG_BOT_TOKEN=robado\n"
        result = self.install(*self.signed_package(files=files))
        self.assertTrue(result["ok"])
        self.assertEqual(result["version"], "v3.7.2")
        self.assertEqual((self.app / "VERSION").read_text(), "3.7.2\n")
        self.assertEqual((self.app / "backend" / "main.py").read_text(), "# main nuevo\n")
        # Datos del usuario intactos aunque el paquete traiga otros.
        self.assertEqual((self.app / "backend" / "config.json").read_text(), '{"secreto": true}')
        self.assertFalse((self.app / ".env").exists())
        self.assertGreaterEqual(result["skipped_protected"], 2)
        # Sin restos de staging/backup.
        self.assertEqual(list(self.app.glob(".update-*")), [])

    def test_installs_package_with_root_folder(self):
        files = {f"TeleVault-3.7.2/{name}": content
                 for name, content in package_files().items()}
        result = self.install(*self.signed_package(files=files))
        self.assertTrue(result["ok"])
        self.assertEqual((self.app / "VERSION").read_text(), "3.7.2\n")

    def test_pip_runs_only_when_requirements_change(self):
        calls = []
        self.install(*self.signed_package(), pip_runner=lambda app_dir: calls.append(app_dir))
        self.assertEqual(len(calls), 1)  # requirements.txt cambió

        # Segunda instalación (3.7.3) con el mismo requirements: sin pip.
        files = package_files("3.7.3")
        self.install(*self.signed_package(version="3.7.3", files=files),
                     pip_runner=lambda app_dir: calls.append(app_dir))
        self.assertEqual(len(calls), 1)


class TestSignatureAndManifest(UpdaterTestCase):
    def test_no_public_key_blocks_install(self):
        zip_bytes, manifest_bytes, signature = self.signed_package()
        with self.assertRaises(UpdateBlockedError):
            self.install(zip_bytes, manifest_bytes, signature,
                         public_key_path=self.base / "no-existe.pem")
        self.assert_app_unchanged()

    def test_tampered_manifest_rejected(self):
        zip_bytes, manifest_bytes, signature = self.signed_package()
        tampered = manifest_bytes.replace(b"3.7.2", b"3.7.9")
        with self.assertRaises(UpdateError):
            self.install(zip_bytes, tampered, signature)
        self.assert_app_unchanged()

    def test_wrong_signing_key_rejected(self):
        other_key = Ed25519PrivateKey.generate()
        with self.assertRaises(UpdateError):
            self.install(*self.signed_package(sign_with=other_key))
        self.assert_app_unchanged()

    def test_wrong_hash_rejected(self):
        with self.assertRaises(UpdateError):
            self.install(*self.signed_package(
                manifest_overrides={"sha256": "0" * 64}))
        self.assert_app_unchanged()

    def test_wrong_size_rejected(self):
        zip_bytes, manifest_bytes, signature = self.signed_package()
        manifest = json.loads(manifest_bytes)
        manifest["size"] += 1
        manifest_bytes = json.dumps(manifest).encode()
        signature = self.private_key.sign(manifest_bytes)
        with self.assertRaises(UpdateError):
            self.install(zip_bytes, manifest_bytes, signature)
        self.assert_app_unchanged()


class TestVersionPolicy(UpdaterTestCase):
    def test_downgrade_rejected(self):
        with self.assertRaises(UpdateBlockedError):
            self.install(*self.signed_package(version="3.7.0",
                                              files=package_files("3.7.0")))
        self.assert_app_unchanged()

    def test_same_version_rejected(self):
        with self.assertRaises(UpdateBlockedError):
            self.install(*self.signed_package(version="3.7.1",
                                              files=package_files("3.7.1")))
        self.assert_app_unchanged()

    def test_prerelease_rejected_on_stable(self):
        with self.assertRaises(UpdateBlockedError):
            self.install(*self.signed_package(version="3.8.0-beta.1",
                                              files=package_files("3.8.0-beta.1")))
        self.assert_app_unchanged()

    def test_semver_compare(self):
        self.assertEqual(updater.compare_versions("3.7.2", "3.7.1"), 1)
        self.assertEqual(updater.compare_versions("3.7.1", "3.7.1"), 0)
        self.assertEqual(updater.compare_versions("3.8.0-beta.1", "3.8.0"), -1)
        self.assertEqual(updater.compare_versions("3.8.0-beta.2", "3.8.0-beta.10"), -1)
        self.assertIsNone(updater.parse_semver("no-es-version"))


class TestZipSafety(UpdaterTestCase):
    def test_zip_slip_rejected(self):
        files = package_files()
        files["../fuera.py"] = "evil"
        with self.assertRaises(UpdateError):
            self.install(*self.signed_package(files=files))
        self.assertFalse((self.base / "fuera.py").exists())
        self.assert_app_unchanged()

    def test_absolute_and_windows_paths_rejected(self):
        for evil in ("/etc/cron.d/evil", "C:\\Windows\\evil.py", "..\\fuera.py"):
            files = package_files()
            files[evil] = "evil"
            with self.assertRaises(UpdateError, msg=evil):
                self.install(*self.signed_package(files=files))
            self.assert_app_unchanged()

    def test_symlink_rejected(self):
        symlink_attr = (0o120777 << 16)  # S_IFLNK | 0777
        with self.assertRaises(UpdateError):
            self.install(*self.signed_package(
                extra_entries=[("backend/enlace.py", "/etc/passwd", symlink_attr)]))
        self.assertFalse((self.app / "backend" / "enlace.py").exists())
        self.assert_app_unchanged()

    def test_missing_structure_rejected(self):
        files = package_files()
        del files["backend/main.py"]
        with self.assertRaises(UpdateError):
            self.install(*self.signed_package(files=files))
        self.assert_app_unchanged()

    def test_version_mismatch_rejected(self):
        files = package_files("3.7.2")
        files["VERSION"] = "9.9.9\n"
        with self.assertRaises(UpdateError):
            self.install(*self.signed_package(files=files))
        self.assert_app_unchanged()


class TestRollback(UpdaterTestCase):
    def test_pip_failure_rolls_back_everything(self):
        def failing_pip(app_dir):
            raise UpdateError("pip install falló (código 1): simulado")

        with self.assertRaises(UpdateError):
            self.install(*self.signed_package(), pip_runner=failing_pip)
        self.assert_app_unchanged()
        self.assertEqual((self.app / "requirements.txt").read_text(), "fastapi\n")
        self.assertEqual(list(self.app.glob(".update-*")), [])

    def test_failure_mid_swap_rolls_back(self):
        # Un destino que es un directorio provoca el fallo a mitad del intercambio.
        (self.app / "js" / "app.js").unlink()
        (self.app / "js" / "app.js").mkdir()
        with self.assertRaises(UpdateError):
            self.install(*self.signed_package())
        self.assertEqual((self.app / "VERSION").read_text(), "3.7.1\n")
        self.assertEqual((self.app / "backend" / "main.py").read_text(), "# main viejo\n")
        self.assertEqual(list(self.app.glob(".update-*")), [])


class TestSignToolManifest(unittest.TestCase):
    def test_build_manifest(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import sign_release
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = pathlib.Path(tmp) / "TeleVault-v3.7.2.zip"
            zip_path.write_bytes(b"contenido")
            manifest = sign_release.build_manifest(zip_path, "3.7.2")
            self.assertEqual(manifest["tag"], "v3.7.2")
            self.assertEqual(manifest["file"], "TeleVault-v3.7.2.zip")
            self.assertEqual(manifest["size"], 9)
            self.assertEqual(manifest["sha256"],
                             hashlib.sha256(b"contenido").hexdigest())


if __name__ == "__main__":
    unittest.main()
