"""Tests del parser de episodios y del matching de auditoria (backend/audit.py).

El falso positivo 1x1 dentro de 1x10 esta documentado como expectedFailure:
la correccion completa de auditoria es la Fase 5; cuando se corrija, estos
tests empezaran a pasar y unittest avisara de "unexpected success", momento
de quitar el decorador.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from audit import (  # noqa: E402
    clean_title,
    find_telegram_match,
    is_movie_title_match,
    is_series_title_match,
    normalize_for_comparison,
    parse_media_filename,
)


def _forum_index(topic_name, video_names):
    return {
        "forum_channels": [{
            "id": -1001,
            "title": "Series",
            "topics": {"10": topic_name},
            "videos_by_topic": {"10": [(10, name, 1000) for name in video_names]},
        }],
        "direct_channels": [],
        "default_channel_id": -1001,
    }


class ParseMediaFilenameTests(unittest.TestCase):
    def test_sxxexx(self):
        info = parse_media_filename("Mi Serie S01E05 1080p.mkv")
        self.assertTrue(info["is_series"])
        self.assertEqual((info["season"], info["episode"]), (1, 5))
        self.assertEqual(info["series_name"], "Mi Serie")

    def test_nxn(self):
        info = parse_media_filename("Mi.Serie.2x07.WEB-DL.mp4")
        self.assertTrue(info["is_series"])
        self.assertEqual((info["season"], info["episode"]), (2, 7))

    def test_cap_concatenado(self):
        info = parse_media_filename("Mi Serie Cap105.mp4")
        self.assertTrue(info["is_series"])
        self.assertEqual((info["season"], info["episode"]), (1, 5))

    def test_carpeta_temporada(self):
        info = parse_media_filename("07 - El regreso.mp4", parent_folder="Temporada 2")
        self.assertTrue(info["is_series"])
        self.assertEqual((info["season"], info["episode"]), (2, 7))

    def test_pelicula(self):
        info = parse_media_filename("Una Pelicula 2021 1080p BluRay.mkv")
        self.assertFalse(info["is_series"])
        self.assertEqual(info["clean_title"], "Una Pelicula")

    def test_sin_titulo_usa_carpeta(self):
        info = parse_media_filename("S03E01.mp4", parent_folder="Mi Serie")
        self.assertEqual(info["series_name"], "Mi Serie")


class NormalizeAndTitleTests(unittest.TestCase):
    def test_normalize_quita_tildes_y_separadores(self):
        self.assertEqual(normalize_for_comparison("La_Casa.de-Papel"), "la casa de papel")

    def test_clean_title_quita_tags_y_ano(self):
        self.assertEqual(clean_title("Dune 2021 2160p WEB-DL x265"), "Dune")

    def test_series_match_exacta_y_con_temporada(self):
        self.assertTrue(is_series_title_match("Dark", "Dark - Temporada 1"))
        self.assertFalse(is_series_title_match("Dark", "Fringe"))

    def test_movie_match(self):
        self.assertTrue(is_movie_title_match("Dune", "Dune"))
        self.assertFalse(is_movie_title_match("Dune", "Avatar"))


class FindTelegramMatchTests(unittest.TestCase):
    def test_episodio_existente(self):
        index = _forum_index("Mi Serie - Temporada 1", ["Mi Serie 1x05.mp4"])
        info = parse_media_filename("Mi Serie S01E05.mkv")
        exists, match, _ = find_telegram_match(info, 1000, index)
        self.assertTrue(exists)
        self.assertEqual(match["video_name"], "Mi Serie 1x05.mp4")

    def test_episodio_ausente_sugiere_destino(self):
        index = _forum_index("Mi Serie - Temporada 1", ["Mi Serie 1x05.mp4"])
        info = parse_media_filename("Mi Serie S01E06.mkv")
        exists, match, suggestion = find_telegram_match(info, 1000, index)
        self.assertFalse(exists)
        self.assertIsNone(match)
        self.assertEqual(suggestion["topic_name"], "Mi Serie - Temporada 1")

    @unittest.expectedFailure
    def test_1x1_no_debe_coincidir_con_1x10(self):
        # Falso positivo conocido (Fase 5): la subcadena "1x1" esta dentro
        # de "1x10" y el episodio 1 se marca como ya subido sin estarlo.
        index = _forum_index("Mi Serie - Temporada 1", ["Mi Serie 1x10.mp4"])
        info = parse_media_filename("Mi Serie S01E01.mkv")
        exists, _, _ = find_telegram_match(info, 1000, index)
        self.assertFalse(exists)

    @unittest.expectedFailure
    def test_cap_1_no_debe_coincidir_con_cap_10(self):
        index = _forum_index("Mi Serie - Temporada 1", ["Mi Serie Cap 10.mp4"])
        info = parse_media_filename("Mi Serie S01E01.mkv")
        exists, _, _ = find_telegram_match(info, 1000, index)
        self.assertFalse(exists)


if __name__ == "__main__":
    unittest.main()
