"""Tests Fase 15: contenedor 7z sin comprimir para archivos grandes.

Cubre el escritor/lector 7z, el reparto en volúmenes (que es lo que reproduce
TeveFlipe), el manifiesto SHA-256 por volumen y el nombre base de un conjunto.
"""
import binascii
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import archive_split  # noqa: E402
import sevenzip  # noqa: E402
from core import get_multipart_base  # noqa: E402
from multipart import (  # noqa: E402
    MultipartError, compute_archive_manifest, join_parts, validate_part_set,
    verify_part_file,
)


class Uint64Tests(unittest.TestCase):
    def test_ida_y_vuelta(self):
        for value in (0, 1, 127, 128, 255, 256, 7528360, 2 ** 32, 2 ** 40 + 7, 2 ** 56):
            encoded = sevenzip.encode_uint64(value)
            decoded, pos = sevenzip._decode_uint64(encoded, 0)
            self.assertEqual(decoded, value, f"valor {value}")
            self.assertEqual(pos, len(encoded))

    def test_codificacion_conocida(self):
        # 7-Zip codifica 7528360 como e0 a8 df 72 (bytes bajos primero)
        self.assertEqual(sevenzip.encode_uint64(7528360).hex(), "e0a8df72")


class SevenZipContainerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.src = self.dir / "peli.mkv"
        self.payload = os.urandom(400_000)
        self.src.write_bytes(self.payload)
        self.crc = binascii.crc32(self.payload) & 0xFFFFFFFF
        self.layout = sevenzip.plan_layout(len(self.payload), "Encanto.mkv", self.crc)

    def tearDown(self):
        self.tmp.cleanup()

    def _write_archive(self, path):
        with open(path, "wb") as f:
            for block in sevenzip.iter_archive(str(self.src), self.layout):
                f.write(block)

    def test_cabecera_7z(self):
        header = self.layout.signature_header()
        self.assertEqual(len(header), sevenzip.SIGNATURE_HEADER_SIZE)
        self.assertEqual(header[:6], sevenzip.MAGIC)
        self.assertEqual(self.layout.total_size,
                         sevenzip.SIGNATURE_HEADER_SIZE + len(self.payload)
                         + len(self.layout.next_header))

    def test_lectura_de_cabecera(self):
        out = self.dir / "peli.7z"
        self._write_archive(out)
        info = sevenzip.read_archive_info(out)
        self.assertEqual(info["name"], "Encanto.mkv")
        self.assertEqual(info["size"], len(self.payload))
        self.assertEqual(info["crc32"], self.crc)
        self.assertEqual(info["data_offset"], sevenzip.SIGNATURE_HEADER_SIZE)

    def test_extraccion_byte_a_byte(self):
        out = self.dir / "peli.7z"
        self._write_archive(out)
        destino = self.dir / "extraido.bin"
        info = sevenzip.extract_single(out, destino)
        self.assertEqual(info["name"], "Encanto.mkv")
        self.assertEqual(destino.read_bytes(), self.payload)

    def test_crc_corrupto_se_detecta(self):
        out = self.dir / "peli.7z"
        self._write_archive(out)
        roto = self.dir / "roto.7z"
        data = bytearray(out.read_bytes())
        data[100] ^= 0xFF
        roto.write_bytes(bytes(data))
        with self.assertRaises(sevenzip.SevenZipError):
            sevenzip.extract_single(roto, self.dir / "x.bin")
        self.assertFalse((self.dir / "x.bin").exists())

    def test_no_es_un_7z(self):
        falso = self.dir / "falso.7z"
        falso.write_bytes(b"no soy un 7z" * 10)
        self.assertFalse(sevenzip.is_sevenzip(falso))
        with self.assertRaises(sevenzip.SevenZipError):
            sevenzip.read_archive_info(falso)

    def test_volumenes_reconstruyen_el_contenedor(self):
        total = self.layout.total_size
        volumen = 150_000
        partes = []
        for index, start, length in archive_split.parts_for_layout(self.layout, volumen):
            ruta = self.dir / f"peli.7z.{index:03d}"
            sevenzip.copy_range(str(self.src), self.layout, start, length, str(ruta))
            self.assertEqual(ruta.stat().st_size, length)
            partes.append(ruta)
        unido = self.dir / "unido.7z"
        with open(unido, "wb") as f:
            for parte in partes:
                f.write(parte.read_bytes())
        self.assertEqual(unido.stat().st_size, total)
        self.assertEqual(sevenzip.extract_single(unido, self.dir / "v.bin")["size"],
                         len(self.payload))
        self.assertEqual((self.dir / "v.bin").read_bytes(), self.payload)

    def test_manifiesto_por_volumen(self):
        volumen = 150_000
        manifest = compute_archive_manifest(str(self.src), self.layout, volumen)
        self.assertEqual(sum(meta.size for meta in manifest), self.layout.total_size)
        self.assertEqual(len(manifest),
                         max(1, -(-self.layout.total_size // volumen)))
        validate_part_set(manifest)
        # cada volumen coincide con su SHA-256 y con el tramo del contenedor
        for meta in manifest:
            ruta = self.dir / f"vol{meta.index}.part"
            sevenzip.copy_range(str(self.src), self.layout,
                                (meta.index - 1) * volumen, meta.size, str(ruta))
            verify_part_file(str(ruta), meta)
        # y la unión verificada coincide con el contenedor completo
        rutas = [str(self.dir / f"vol{meta.index}.part") for meta in manifest]
        unido = self.dir / "completo.7z"
        join_parts(rutas, manifest, str(unido))
        self.assertEqual(hashlib.sha256(unido.read_bytes()).hexdigest(),
                         manifest[0].total_sha256)

    def test_volumen_que_no_existe_falla(self):
        manifest = compute_archive_manifest(str(self.src), self.layout, 150_000)
        with self.assertRaises(sevenzip.SevenZipError):
            sevenzip.copy_range(str(self.src), self.layout,
                                self.layout.total_size + 10, 10, str(self.dir / "x"))

    def test_7z_del_sistema_lo_abre(self):
        """Si hay 7z instalado, comprueba que lo acepta como archivo válido."""
        if not any(Path(p).exists() for p in ("/usr/bin/7z", "/usr/bin/7za", "/usr/local/bin/7z")):
            self.skipTest("7-Zip no está instalado en este equipo")
        out = self.dir / "peli.7z"
        self._write_archive(out)
        prueba = subprocess.run(["7z", "t", str(out)], capture_output=True, text=True)
        self.assertEqual(prueba.returncode, 0, prueba.stdout + prueba.stderr)


class ArchiveSplitTests(unittest.TestCase):
    def test_plan_nunca_se_queda_corto(self):
        # 4 GB: 3 volúmenes de 1900 MiB con el contenedor real
        size = 4 * 1024 ** 3
        plan = archive_split.plan_parts(size)
        layout = sevenzip.plan_layout(size, "Peli de ejemplo.mkv", 0)
        reales = len(archive_split.parts_for_layout(layout))
        self.assertGreaterEqual(plan["parts"], reales)
        self.assertEqual(sum(plan["sizes"]), plan["archive_size"])

    def test_nombre_interior(self):
        self.assertEqual(archive_split.inner_name_for("Encanto.7z.001"), "Encanto.mkv")
        self.assertEqual(archive_split.inner_name_for("Encanto.7z.002", ".mp4"), "Encanto.mp4")
        self.assertEqual(archive_split.inner_name_for("sin_sufijo"), "sin_sufijo.mkv")

    def test_volumen_planificado_cabe_en_el_limite(self):
        self.assertLess(archive_split.VOLUME_BYTES, 1950 * 1024 * 1024)

    def test_build_parts(self):
        partes = archive_split.build_parts("/tmp/peli.mkv", "peli.mkv",
                                           3 * 1024 ** 3, "peli")
        self.assertGreaterEqual(len(partes), 2)
        grupos = {p["info"]["group_key"] for p in partes}
        self.assertEqual(len(grupos), 1)
        for index, parte in enumerate(partes, 1):
            self.assertEqual(parte["info"]["part_index"], index)
            self.assertTrue(parte["info"]["archive"])
            self.assertEqual(parte["ui"]["id"], parte["part_id"])


class FlujoCompletoTests(unittest.TestCase):
    """Imita el recorrido real: planificar, subir cada volumen, unir y extraer."""

    def test_subida_y_descarga(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directorio = Path(tmp.name)
        original = directorio / "Encanto.avi"
        contenido = os.urandom(900_000)
        original.write_bytes(contenido)
        volumen = 200_000

        # 1) Selección: plan de volúmenes
        partes = archive_split.build_parts(str(original), original.name,
                                           len(contenido), "Encanto",
                                           volume_bytes=200_000)
        self.assertGreaterEqual(len(partes), 2)

        # 2) Primera subida: CRC, disposición y manifiesto
        crc = sevenzip.crc32_file(str(original))
        layout = sevenzip.plan_layout(len(contenido), "Encanto.mkv", crc)
        manifest = compute_archive_manifest(str(original), layout, volumen)
        reales = len(archive_split.parts_for_layout(layout, volumen))
        self.assertGreaterEqual(len(partes), reales)

        # 3) Cada volumen se extrae, se verifica y se sube
        subidos = []
        for meta in manifest:
            destino = directorio / f"vol_{meta.index}.tmp"
            start = (meta.index - 1) * volumen
            sevenzip.copy_range(str(original), layout, start, meta.size, str(destino))
            verify_part_file(str(destino), meta)
            subidos.append(str(destino))

        # 4) Descarga: unir, verificar y extraer
        unido = directorio / "unido.7z"
        join_parts(subidos, manifest, str(unido))
        self.assertTrue(sevenzip.is_sevenzip(unido))
        salida = directorio / "Encanto.mkv"
        info = sevenzip.extract_single(unido, salida)
        self.assertEqual(info["name"], "Encanto.mkv")
        self.assertEqual(salida.read_bytes(), contenido)

    def test_volumen_sobrante_de_la_planificacion(self):
        """Si el nombre real es más corto que el de holgura, sobra el último volumen."""
        plan = archive_split.plan_parts(5 * 1024 ** 3)
        layout = sevenzip.plan_layout(5 * 1024 ** 3, "P.mkv", 0)
        reales = len(archive_split.parts_for_layout(layout))
        self.assertGreaterEqual(plan["parts"], reales)
        # el backend omite los índices por encima del manifiesto real
        self.assertTrue(plan["parts"] - reales in (0, 1))


class MultipartBaseTests(unittest.TestCase):
    def test_base_de_volumen_7z(self):
        self.assertEqual(get_multipart_base("Encanto.(2021).7z.001"),
                         "Encanto.(2021)")
        self.assertEqual(get_multipart_base("Encanto.7z.002"), "Encanto")

    def test_base_de_parte_antigua(self):
        self.assertEqual(get_multipart_base("Peli.mp4.001"), "Peli.mp4")
        self.assertIsNone(get_multipart_base("Peli.mkv"))


if __name__ == "__main__":
    unittest.main()
