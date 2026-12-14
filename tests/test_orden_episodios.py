"""Orden de episodios en listas (sidebar Keroro).

Bug v3.16.5: parseTransformedTitle quitaba el primer dígito a
episodios de tres cifras (1x101 -> episodio 01), así que el tema
salía 1x100, 1x01, 1x101, 1x02, 1x102...
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from audit import episode_sort_key  # noqa: E402

KERORO = [
    "Sargento Keroro 1x01.avi", "Sargento Keroro 1x02.avi",
    "Sargento Keroro 1x10.avi", "Sargento Keroro 1x99.avi",
    "Sargento Keroro 1x100.avi", "Sargento Keroro 1x101.avi",
    "Sargento Keroro 1x103.avi", "Sargento Keroro 1x230.avi",
]


def run_js_sort(names):
    src = "\n".join((ROOT / "js" / n).read_text(encoding="utf-8") for n in ("app.js", "sidebar.js", "form.js", "downloads.js", "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js"))
    start = src.index("const naturalCompare")
    end = src.index("const compareForUpload")
    funcs = src[start:end]
    script = (
        f"{funcs}\n"
        f"const names = {json.dumps(names)};\n"
        "console.log(JSON.stringify(names.slice().sort(compareTransformedTitles)));"
    )
    out = subprocess.check_output(
        ["node", "-"], input=script, text=True, encoding="utf-8")
    return json.loads(out)


class OrdenEpisodiosJsTests(unittest.TestCase):
    def test_keroro_orden_numerico(self):
        shuffled = [KERORO[i] for i in (4, 0, 5, 1, 6, 2, 7, 3)]
        self.assertEqual(run_js_sort(shuffled), KERORO)

    def test_mezcla_formatos_y_multipart(self):
        names = [
            "Mi Serie 1x10.mkv", "Mi Serie S01E02.mkv",
            "Mi Serie 1x02.mp4.002", "Mi Serie 1x02.mp4.001",
            "Mi Serie 1x01.mkv",
        ]
        self.assertEqual(run_js_sort(names), [
            "Mi Serie 1x01.mkv", "Mi Serie S01E02.mkv",
            "Mi Serie 1x02.mp4.001", "Mi Serie 1x02.mp4.002",
            "Mi Serie 1x10.mkv",
        ])

    def test_absoluto_y_cap(self):
        names = ["Keroro 103.avi", "Keroro 002.avi", "Keroro 230.avi"]
        self.assertEqual(run_js_sort(names),
                         ["Keroro 002.avi", "Keroro 103.avi", "Keroro 230.avi"])
        names = ["Serie Cap.402.avi", "Serie Cap.401.avi"]
        self.assertEqual(run_js_sort(names),
                         ["Serie Cap.401.avi", "Serie Cap.402.avi"])


class OrdenEpisodiosBackendTests(unittest.TestCase):
    def test_keroro_orden_numerico(self):
        shuffled = [KERORO[i] for i in (4, 0, 5, 1, 6, 2, 7, 3)]
        self.assertEqual(sorted(shuffled, key=episode_sort_key), KERORO)

    def test_mezcla_formatos_y_multipart(self):
        names = [
            "Mi Serie 1x10.mkv", "Mi Serie S01E02.mkv",
            "Mi Serie 1x02.mp4.002", "Mi Serie 1x02.mp4.001",
            "Mi Serie 1x01.mkv", "Keroro 103.avi", "Serie Cap.401.avi",
        ]
        ordered = sorted(names, key=episode_sort_key)
        self.assertLess(ordered.index("Mi Serie S01E02.mkv"),
                        ordered.index("Mi Serie 1x10.mkv"))
        self.assertLess(ordered.index("Mi Serie 1x02.mp4.001"),
                        ordered.index("Mi Serie 1x02.mp4.002"))
        self.assertLess(ordered.index("Mi Serie 1x02.mp4.002"),
                        ordered.index("Mi Serie 1x10.mkv"))


if __name__ == "__main__":
    unittest.main()
