"""Regresión v3.18.1: `state` local (UploadState) sombreaba core as state.

En transfers.run_upload, `state = UploadState()` ocultaba el módulo
compartido y `state.client.get_entity` lanzaba AttributeError en cada
subida tras el refactor modular. El parámetro/local ahora es
`upload_state` y `state` sigue siendo core.
"""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
os.environ.setdefault("TELEVAULT_DATA_DIR", tempfile.mkdtemp())
os.environ.setdefault(
    "TELEVAULT_FRONTEND_DIR",
    str(Path(__file__).resolve().parent.parent))

import core  # noqa: E402
import transfers  # noqa: E402


class FakeClient:
    def __init__(self):
        self.calls = []

    def is_connected(self):
        return True

    async def get_entity(self, chat_id):
        self.calls.append(("get_entity", chat_id))
        return SimpleNamespace(id=chat_id)

    async def upload_file(self, path, file_name=None, progress_callback=None):
        self.calls.append(("upload_file", file_name))
        if progress_callback:
            progress_callback(1, 1)
        return SimpleNamespace(name=file_name)

    async def send_file(self, entity, uploaded, caption=None,
                        reply_to=None, silent=True):
        self.calls.append(("send_file", entity.id, caption))
        return SimpleNamespace(id=42)


class StateSombreadoTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.original_client = core.client
        core.client = self.client
        self.original_cache = transfers.cache_add_video
        self.original_config = transfers.load_app_config
        transfers.cache_add_video = lambda *a, **kw: None
        transfers.load_app_config = lambda: {}

    def tearDown(self):
        core.client = self.original_client
        transfers.cache_add_video = self.original_cache
        transfers.load_app_config = self.original_config

    def test_run_upload_usa_cliente_compartido(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as fh:
            fh.write(b"x" * 1024)
            path = fh.name
        try:
            asyncio.run(transfers.run_upload(
                "clave123", path, 1024, "Pelicula.mp4", -1001, None))
        finally:
            os.unlink(path)
        kinds = [c[0] for c in self.client.calls]
        self.assertEqual(kinds, ["get_entity", "upload_file", "send_file"])
        self.assertEqual(transfers.progress["clave123"]["status"],
                         "Completado")

    def test_upload_with_retries_no_sombrea_state(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as fh:
            fh.write(b"x" * 512)
            path = fh.name
        try:
            result = asyncio.run(transfers.upload_with_retries(
                "clave456", path, "Pelicula.mp4", None,
                transfers.UploadState()))
        finally:
            os.unlink(path)
        self.assertEqual(result.name, "Pelicula.mp4")
        self.assertEqual([c[0] for c in self.client.calls], ["upload_file"])


if __name__ == "__main__":
    unittest.main()
