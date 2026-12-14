"""Numeración absoluta (Keroro 002) en frontend y auditoría.

Bug v3.16.2: al copiar "Keroro 002 - titulo.avi" a "Sargento Keroro -
Temporada 1" el destino salía "Sargento Keroro 1x01.avi" para todos,
porque parseEpisodeNumber no reconocía el token de 3 dígitos con cero
inicial y caía al valor por defecto 1.

Criterio fijado (v3.16.4, corrige el de v3.16.3):
- Número suelto de 3 dígitos, con o sin cero inicial, = episodio
  absoluto completo, nunca concatenación: 002 -> 2, 103 en
  Temporada 1 -> 103 (no 03), 401 en Temporada 4 -> 401.
- La concatenación solo existe con prefijo explícito Cap/Ep:
  Cap.401 -> 4x01, Cap.104 -> 1x04.
- Resoluciones 720/1080 y años no son episodio.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from audit import _episode_ref_in_name, parse_media_filename  # noqa: E402

JS_CASES = [
    # (filename, seasonHint, esperado)
    ("Keroro 001 - Keroro llega a la tierra.avi", 1, 1),
    ("Keroro 002 - Se presentan Momoka y Tamama.avi", 1, 2),
    ("Keroro 010 - La gran batalla dental.avi", 1, 10),
    ("Keroro 099 - Titulo.avi", 1, 99),
    ("Keroro 100 - Titulo.avi", 1, 100),   # episodio 00 no existe: absoluto
    ("Keroro 230 - Titulo.avi", 1, 230),
    ("Keroro 230 720p.avi", 1, 230),
    ("Serie 720p 002.avi", 1, 2),
    ("Keroro 101 - Titulo.avi", 1, 101),   # suelto: absoluto, no 01
    ("Keroro 103 - La sinceridad.avi", 1, 103),
    ("Keroro 110 - Titulo.avi", 1, 110),
    ("Serie 401.avi", 4, 401),             # suelto: absoluto, no 4x01
    ("Serie - 103.avi", 1, 103),
    ("Serie Cap 100.avi", 1, 100),         # Cap + 00 no concatena
    ("Serie Cap.401.avi", 4, 1),
    ("Serie Cap.104.avi", 1, 4),
    ("Serie Cap 104.avi", None, 4),
    ("Mi Serie S01E04.mkv", 1, 4),
    ("Mi Serie 1x01.mkv", 1, 1),
    ("Mi Serie 2x20 1080p.mkv", 2, 20),
    ("Pelicula 2021 1080p.mkv", 1, 1),     # año/resolución no son episodio
]


def run_js_cases():
    src = "\n".join((ROOT / "js" / n).read_text(encoding="utf-8") for n in ("app.js", "sidebar.js", "form.js", "downloads.js", "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js"))
    start = src.index("function parseEpisodeNumber")
    end = src.index("function extractSeriesInfoFromTopic")
    func = src[start:end]
    cases = json.dumps([[name, hint] for name, hint, _ in JS_CASES])
    script = (
        f"{func}\n"
        f"const cases = {cases};\n"
        "console.log(JSON.stringify(cases.map("
        "([name, hint]) => parseEpisodeNumber(name, hint))));"
    )
    # Por stdin: en Windows la línea de comandos tiene límite (~32k).
    out = subprocess.check_output(
        ["node", "-"], input=script, text=True, encoding="utf-8")
    return json.loads(out)


class ParseEpisodeNumberJsTests(unittest.TestCase):
    def test_casos(self):
        results = run_js_cases()
        for (name, hint, expected), got in zip(JS_CASES, results):
            with self.subTest(name=name, hint=hint):
                self.assertEqual(got, expected)


class AuditNumeracionAbsolutaTests(unittest.TestCase):
    def test_keroro_002_sin_carpeta(self):
        info = parse_media_filename(
            "Keroro 002 - Se presentan Momoka y Tamama.avi")
        self.assertTrue(info["is_series"])
        self.assertEqual(info["season"], 1)
        self.assertEqual(info["episodes"], [2])

    def test_keroro_010_y_099(self):
        for name, ep in (("Keroro 010 - Titulo.avi", 10),
                         ("Keroro 099 - Titulo.avi", 99)):
            info = parse_media_filename(name)
            self.assertEqual(info["episodes"], [ep], name)

    def test_keroro_103_sin_carpeta_es_absoluto(self):
        for name, ep in (("Keroro 101 - Titulo.avi", 101),
                         ("Keroro 103 - La sinceridad.avi", 103),
                         ("Keroro 110 - Titulo.avi", 110),
                         ("Serie 401.avi", 401)):
            info = parse_media_filename(name)
            self.assertTrue(info["is_series"], name)
            self.assertEqual(info["season"], 1, name)
            self.assertEqual(info["episodes"], [ep], name)

    def test_carpeta_temporada_manda(self):
        info = parse_media_filename(
            "Keroro 002 - Titulo.avi", parent_folder="Temporada 2",
            grandparent_folder="Keroro")
        self.assertEqual(info["season"], 2)
        self.assertEqual(info["episodes"], [2])
        info = parse_media_filename(
            "Keroro 103 - Titulo.avi", parent_folder="Temporada 2",
            grandparent_folder="Keroro")
        self.assertEqual(info["season"], 2)
        self.assertEqual(info["episodes"], [103])

    def test_ref_suelta_103_no_es_episodio_3(self):
        self.assertIsNone(
            _episode_ref_in_name("Keroro 103 - Titulo.avi", 1, [3]))
        ref = _episode_ref_in_name("Keroro 103 - Titulo.avi", 1, [103])
        self.assertEqual(ref["matched_episodes"], [103])
        # Con prefijo Cap sí concatena: Cap.103 = 1x03.
        ref = _episode_ref_in_name("Keroro Cap.103.avi", 1, [3])
        self.assertEqual(ref["matched_episodes"], [3])

    def test_convenciones_intactas(self):
        self.assertEqual(
            parse_media_filename("Mi Serie S01E04.mkv")["episodes"], [4])
        self.assertEqual(
            parse_media_filename("Mi Serie 1x01.mkv")["episodes"], [1])
        cap = parse_media_filename("Mi Serie Cap.401.mkv")
        self.assertEqual((cap["season"], cap["episodes"]), (4, [1]))
        self.assertFalse(
            parse_media_filename("Una Pelicula 2021 1080p.mkv")["is_series"])


if __name__ == "__main__":
    unittest.main()
