"""Numeración absoluta (Keroro 002) en frontend y auditoría.

Bug v3.16.2: al copiar "Keroro 002 - titulo.avi" a "Sargento Keroro -
Temporada 1" el destino salía "Sargento Keroro 1x01.avi" para todos,
porque parseEpisodeNumber no reconocía el token de 3 dígitos con cero
inicial y caía al valor por defecto 1.

Criterio fijado:
- 0xx (001-099) = episodio absoluto 1-99 (no hay temporada 0).
- xxx que no empieza por la temporada destino = episodio absoluto
  (230 en Temporada 1 -> 230), saltando resoluciones 360/480/720.
- xxx que empieza por la temporada destino = concatenación existente
  (101 en T1 -> 01, 401 en T4 -> 01, Cap.104 -> 04).
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from audit import parse_media_filename  # noqa: E402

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
    ("Serie 101.avi", 1, 1),               # ambiguo: compatibilidad concat
    ("Serie 401.avi", 4, 1),               # concatenación temporada 4
    ("Serie Cap.401.avi", 4, 1),
    ("Serie Cap.104.avi", 1, 4),
    ("Serie Cap 104.avi", None, 4),
    ("Mi Serie S01E04.mkv", 1, 4),
    ("Mi Serie 1x01.mkv", 1, 1),
    ("Mi Serie 2x20 1080p.mkv", 2, 20),
    ("Pelicula 2021 1080p.mkv", 1, 1),     # año/resolución no son episodio
]


def run_js_cases():
    src = (ROOT / "js" / "app.js").read_text(encoding="utf-8")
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

    def test_carpeta_temporada_manda(self):
        info = parse_media_filename(
            "Keroro 002 - Titulo.avi", parent_folder="Temporada 2",
            grandparent_folder="Keroro")
        self.assertEqual(info["season"], 2)
        self.assertEqual(info["episodes"], [2])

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
