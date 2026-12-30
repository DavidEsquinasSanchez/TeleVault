"""Tests Fase 15 (2): subida real de volúmenes 7z por la API.

Recorre el endpoint `/api/upload` con un cliente de Telegram falso: comprueba
que cada volumen sale con su nombre `.7z.NNN`, su caption con manifiesto, y que
los bytes subidos reconstruyen el contenedor y devuelven el vídeo original.
"""
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
os.environ.setdefault("TELEVAULT_DATA_DIR", tempfile.mkdtemp())
os.environ.setdefault(
    "TELEVAULT_FRONTEND_DIR",
    str(Path(__file__).resolve().parent.parent))

import core  # noqa: E402
import sevenzip  # noqa: E402
import transfers  # noqa: E402
import routes_cloud_upload as rcu  # noqa: E402
import main  # noqa: E402

try:  # TestClient necesita httpx, que no está en el lock de producción
    from fastapi.testclient import TestClient  # noqa: E402
    import httpx  # noqa: E402,F401
except Exception:  # pragma: no cover - sin httpx la clase se omite
    TestClient = None

VOLUMEN_PRUEBA = 200_000


class FakeClient:
    def __init__(self):
        self.subidos = {}
        self.captions = {}

    def is_connected(self):
        return True

    async def get_entity(self, chat_id):
        return SimpleNamespace(id=chat_id)

    async def upload_file(self, path, file_name=None, progress_callback=None):
        self.subidos[file_name] = Path(path).read_bytes()
        if progress_callback:
            progress_callback(1, 1)
        return SimpleNamespace(name=file_name)

    async def send_file(self, entity, uploaded, caption=None,
                        reply_to=None, silent=True):
        self.captions[uploaded.name] = caption
        return SimpleNamespace(id=42)


@unittest.skipUnless(TestClient is not None, "httpx no instalado: sin TestClient")
class SubidaVolumenesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.original = self.dir / "Encanto.avi"
        self.datos = os.urandom(900_000)
        self.original.write_bytes(self.datos)

        self.fake = FakeClient()
        self._guardados = {
            "client": core.client,
            "token": core.API_TOKEN,
            "volumen": rcu.ARCHIVE_VOLUME_BYTES,
            "validate_target": rcu.validate_target,
            "cache_add_video": transfers.cache_add_video,
            "load_app_config": transfers.load_app_config,
        }
        core.client = self.fake
        core.API_TOKEN = "token-de-prueba"
        rcu.ARCHIVE_VOLUME_BYTES = VOLUMEN_PRUEBA
        rcu.validate_target = lambda chat_id, topic_id: (int(chat_id), None)
        transfers.cache_add_video = lambda *a, **kw: None
        transfers.load_app_config = lambda: {}
        self.group_key = "grupo-" + uuid.uuid4().hex
        core.split_archives.pop(self.group_key, None)
        core.split_manifests.pop(self.group_key, None)
        self.claves = []
        self.client = TestClient(
            main.app,
            headers={"x-api-token": "token-de-prueba", "host": "127.0.0.1:3000"})

    def tearDown(self):
        core.client = self._guardados["client"]
        core.API_TOKEN = self._guardados["token"]
        rcu.ARCHIVE_VOLUME_BYTES = self._guardados["volumen"]
        rcu.validate_target = self._guardados["validate_target"]
        transfers.cache_add_video = self._guardados["cache_add_video"]
        transfers.load_app_config = self._guardados["load_app_config"]
        for clave in self.claves:
            core.selected_files.pop(clave, None)
        core.split_archives.pop(self.group_key, None)
        core.split_manifests.pop(self.group_key, None)
        self.tmp.cleanup()

    def _encolar(self, indice, total):
        clave = uuid.uuid4().hex
        self.claves.append(clave)
        core.selected_files[clave] = {
            "group_key": self.group_key,
            "path": str(self.original),
            "name": "Encanto.avi",
            "size": VOLUMEN_PRUEBA,
            "is_part": True,
            "archive": True,
            "part_index": indice,
            "total_parts": total,
            "start_byte": (indice - 1) * VOLUMEN_PRUEBA,
            "length_bytes": VOLUMEN_PRUEBA,
        }
        return clave

    def _subir(self, indice, total):
        clave = self._encolar(indice, total)
        nombre = f"Encanto.7z.{indice:03d}"
        respuesta = self.client.post("/api/upload", data={
            "fileId": clave,
            "transformedName": nombre,
            "originalName": "Encanto.avi",
            "chatId": "-1001",
            "topicId": "",
            "innerName": "Encanto.mkv",
        })
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        return nombre

    def test_volumenes_reconstruyen_el_video(self):
        primer_nombre = self._subir(1, 1)
        self.assertIn(primer_nombre, self.fake.subidos)
        caption = self.fake.captions[primer_nombre]
        self.assertIn("[tvmp1:", caption)
        self.assertIn("[orig:Encanto.avi]", caption)

        layout = core.split_archives[self.group_key]["layout"]
        manifest = core.split_manifests[self.group_key]
        self.assertEqual(layout.inner_name, "Encanto.mkv")
        self.assertEqual(sum(m.size for m in manifest), layout.total_size)
        self.assertEqual(len(manifest),
                         max(1, -(-layout.total_size // VOLUMEN_PRUEBA)))

        for indice in range(2, len(manifest) + 1):
            self._subir(indice, len(manifest))

        unido = b"".join(self.fake.subidos[f"Encanto.7z.{i:03d}"]
                         for i in range(1, len(manifest) + 1))
        self.assertEqual(len(unido), layout.total_size)
        contenedor = self.dir / "unido.7z"
        contenedor.write_bytes(unido)
        self.assertTrue(sevenzip.is_sevenzip(contenedor))
        info = sevenzip.extract_single(contenedor, self.dir / "salida.mkv")
        self.assertEqual(info["name"], "Encanto.mkv")
        self.assertEqual((self.dir / "salida.mkv").read_bytes(), self.datos)

    def test_volumen_sobrante_se_omite(self):
        self._subir(1, 1)
        total = len(core.split_manifests[self.group_key])
        sobrante = self._subir(total + 1, total + 1)
        self.assertNotIn(sobrante, self.fake.subidos)
        self.assertEqual(transfers.progress[self.claves[-1]]["percent"], 100)


if __name__ == "__main__":
    unittest.main()
