"""Tests Fase 3: manifiesto multipart, UploadState vinculado, secretos y restauración."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from multipart import (  # noqa: E402
    MultipartError, build_caption, compute_split_manifest, join_parts,
    parse_caption_meta, validate_part_set, verify_part_file,
)
from secrets_store import (  # noqa: E402
    config_has_plaintext_secrets, protect_config, redact, restore_cache_bytes,
    unprotect_config, validate_cache_data,
)


class MultipartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.src = self.dir / "peli.mkv"
        self.src.write_bytes(os.urandom(250_000))
        self.manifest = compute_split_manifest(str(self.src), 100_000)

    def tearDown(self):
        self.tmp.cleanup()

    def _split_files(self):
        data = self.src.read_bytes()
        paths = []
        offset = 0
        for meta in self.manifest:
            part = self.dir / f"parte{meta.index}.bin"
            part.write_bytes(data[offset:offset + meta.size])
            offset += meta.size
            paths.append(str(part))
        return paths

    def test_manifest_roundtrip_and_caption(self):
        self.assertEqual(len(self.manifest), 3)
        self.assertEqual(sum(m.size for m in self.manifest), 250_000)
        caption = build_caption("Peli.mkv.001", "Peli original.mkv", self.manifest[0])
        self.assertLessEqual(len(caption), 1024)
        parsed = parse_caption_meta(caption)
        self.assertEqual(parsed, self.manifest[0])
        self.assertIsNone(parse_caption_meta("Peli.mkv.001\n[orig:Peli.mkv]"))

    def test_caption_long_name_keeps_manifest(self):
        caption = build_caption("x" * 900 + ".mkv.001", "y" * 500, self.manifest[0])
        self.assertLessEqual(len(caption), 1024)
        self.assertEqual(parse_caption_meta(caption), self.manifest[0])

    def test_join_parts_verified(self):
        paths = self._split_files()
        out = self.dir / "unido.mkv"
        join_parts(paths, self.manifest, str(out))
        self.assertEqual(out.read_bytes(), self.src.read_bytes())

    def test_missing_part_rejected_with_detail(self):
        with self.assertRaises(MultipartError) as ctx:
            validate_part_set(self.manifest[:2])
        self.assertIn("3", str(ctx.exception))

    def test_duplicate_part_rejected(self):
        with self.assertRaises(MultipartError) as ctx:
            validate_part_set(self.manifest + [self.manifest[0]])
        self.assertIn("duplicada", str(ctx.exception))

    def test_mixed_files_rejected(self):
        other = compute_split_manifest(str(self.src), 100_000)
        with self.assertRaises(MultipartError):
            validate_part_set([self.manifest[0], other[1], self.manifest[2]])

    def test_corrupt_part_detected_and_no_output(self):
        paths = self._split_files()
        Path(paths[1]).write_bytes(b"\x00" * self.manifest[1].size)
        with self.assertRaises(MultipartError) as ctx:
            verify_part_file(paths[1], self.manifest[1])
        self.assertIn("2/3", str(ctx.exception))
        out = self.dir / "unido.mkv"
        with self.assertRaises(MultipartError):
            join_parts(paths, self.manifest, str(out))
        self.assertFalse(out.exists())


class UploadStateTests(unittest.TestCase):
    def test_state_bound_to_identity(self):
        from parallel_upload import FileIdentity, UploadMutatedError, UploadState
        state = UploadState()
        ident = FileIdentity(size=10, mtime_ns=1, sha256="a" * 64)
        state.bind(ident)
        state.bind(ident)  # mismo archivo: ok
        with self.assertRaises(UploadMutatedError):
            state.bind(FileIdentity(size=10, mtime_ns=2, sha256="b" * 64))
        state.reset()
        state.bind(FileIdentity(size=10, mtime_ns=2, sha256="b" * 64))

    def test_part_mutation_detected(self):
        from parallel_upload import UploadMutatedError, UploadState
        state = UploadState()
        state.check_part(0, b"hola")
        state.check_part(0, b"hola")
        with self.assertRaises(UploadMutatedError):
            state.check_part(0, b"adios")

    def test_upload_rejects_mutated_resume(self):
        from parallel_upload import (
            BIG_FILE_THRESHOLD, UploadMutatedError, UploadState,
            compute_identity, upload_file_parallel,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "grande.bin"
            path.write_bytes(os.urandom(BIG_FILE_THRESHOLD + 1000))
            state = UploadState()
            state.bind(compute_identity(str(path)))
            state.done.add(0)
            # el archivo cambia entre intentos
            with open(path, "r+b") as f:
                f.write(b"XXXX")
            os.utime(path, ns=(1_000_000_000, 1_000_000_000))

            class FakeClient:
                pass

            with self.assertRaises(UploadMutatedError):
                asyncio.run(upload_file_parallel(
                    FakeClient(), str(path), connections=99, pipeline=99,
                    state=state))


class SecretsTests(unittest.TestCase):
    def test_encrypt_migrate_and_redact(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"bot_token": "123456:secreto-del-bot", "api_hash": "hashsecreto123",
                   "owner_chat_id": 42}
            self.assertTrue(config_has_plaintext_secrets(cfg))
            protected = protect_config(cfg, tmp)
            self.assertTrue(protected["bot_token"].startswith("enc:v1:"))
            self.assertNotIn("secreto-del-bot", json.dumps(protected))
            self.assertEqual(protected["owner_chat_id"], 42)
            self.assertFalse(config_has_plaintext_secrets(protected))
            restored = unprotect_config(protected, tmp)
            self.assertEqual(restored["bot_token"], cfg["bot_token"])
            self.assertEqual(restored["api_hash"], cfg["api_hash"])
            # clave con permisos restrictivos en POSIX
            if os.name == "posix":
                mode = oct(os.stat(Path(tmp) / ".secrets_key").st_mode)[-3:]
                self.assertEqual(mode, "600")
            text = redact(f"token {cfg['bot_token']} y hash {cfg['api_hash']}",
                          [cfg["bot_token"], cfg["api_hash"]])
            self.assertNotIn("secreto", text)


class RestoreCacheTests(unittest.TestCase):
    def _cache(self):
        return {"-100123": {"title": "Series", "forum": True, "scan_v": 5,
                             "msg_scanned": 10, "topics": {"1": "General"},
                             "videos": {"5": [1, "Peli.mkv.001", 100,
                                              {"file_uuid": "a" * 32, "index": 1,
                                               "total": 2, "size": 100,
                                               "sha256": "b" * 64,
                                               "total_size": 200,
                                               "total_sha256": "c" * 64}]}}}

    def test_valid_restore_with_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_file = Path(tmp) / "topics_cache.json"
            cache_file.write_text(json.dumps({"-100999": {"title": "Viejo"}}))
            result = restore_cache_bytes(
                json.dumps(self._cache()).encode(), cache_file)
            self.assertTrue(Path(result["backup"]).is_file())
            self.assertEqual(json.loads(cache_file.read_text()), self._cache())

    def test_malformed_restore_does_not_touch_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_file = Path(tmp) / "topics_cache.json"
            original = json.dumps({"-100999": {"title": "Viejo"}})
            cache_file.write_text(original)
            for raw in (b"no es json", b"[1,2,3]",
                        json.dumps({"x": {"videos": []}}).encode(),
                        json.dumps({"-1001": {"videos": {"5": [1]}}}).encode(),
                        json.dumps({"-1001": {"campo_raro": 1}}).encode(),
                        b"x" * 100):
                with self.assertRaises(ValueError):
                    restore_cache_bytes(raw, cache_file, max_bytes=50) \
                        if len(raw) > 50 and raw == b"x" * 100 else \
                        restore_cache_bytes(raw, cache_file)
                self.assertEqual(cache_file.read_text(), original)

    def test_schema_validation(self):
        validate_cache_data(self._cache())
        with self.assertRaises(ValueError):
            validate_cache_data({"-1001": {"videos": {"5": [1, "x.mkv", -1]}}})


if __name__ == "__main__":
    unittest.main()
