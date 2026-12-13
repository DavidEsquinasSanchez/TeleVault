"""Tests Fase 5 / Issue 10: auditoria con confianza e informe de omisiones.

Cubre limites numericos de episodio, comparacion de tamano, niveles de
confianza exacto/probable/dudoso (dudoso = needs_review, no cuenta como
subido), destino por mejor puntuacion, episodios dobles, titulos-ano,
estructura Serie/Temporada/archivo y el report de errores/omisiones.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from audit import (  # noqa: E402
    audit_local_folder,
    clean_title,
    find_telegram_match,
    parse_media_filename,
)

SIZE = 200_000


def _forum_channel(channel_id=-1001, title="Series", topics=None, videos=None):
    """topics: {tid: nombre}; videos: {tid: [(nombre, tamano), ...]}"""
    topics = topics or {"10": "Mi Serie - Temporada 1"}
    videos = videos or {}
    return {
        "id": channel_id,
        "title": title,
        "topics": topics,
        "videos_by_topic": {
            tid: [(int(tid), name, size) for name, size in vids]
            for tid, vids in videos.items()
        },
    }


def _index(forum=None, direct=None):
    return {
        "forum_channels": forum or [],
        "direct_channels": direct or [],
        "default_channel_id": -1001,
    }


def _series_index(video_names_sizes, topic="Mi Serie - Temporada 1"):
    return _index(forum=[_forum_channel(
        topics={"10": topic}, videos={"10": video_names_sizes})])


def _match(filename, index, size=SIZE):
    return find_telegram_match(parse_media_filename(filename), size, index)


class NumericBoundaryTests(unittest.TestCase):
    def test_1x1_no_en_1x10_ni_cap10_ni_s01e10(self):
        for remote in ("Mi Serie 1x10.mp4", "Mi Serie Cap 10.mp4",
                       "Mi Serie Capitulo 10.mp4", "Mi Serie S01E10.mp4",
                       "Mi Serie 11x01.mp4", "Mi Serie S11E01.mp4"):
            with self.subTest(remote=remote):
                exists, match, _ = _match(
                    "Mi Serie S01E01.mkv", _series_index([(remote, SIZE)]))
                self.assertFalse(exists)
                self.assertIsNone(match)

    def test_1x10_no_coincide_con_1x01_remoto(self):
        exists, match, _ = _match(
            "Mi Serie S01E10.mkv",
            _series_index([("Mi Serie 1x01.mp4", SIZE)]))
        self.assertFalse(exists)
        self.assertIsNone(match)

    def test_formatos_exactos_coinciden(self):
        for remote in ("Mi Serie S1E1.mp4", "Mi Serie 01x01.mp4",
                       "Mi Serie 1x01.mp4", "Mi Serie Cap 01.mp4",
                       "Mi Serie Cap101.mp4"):
            with self.subTest(remote=remote):
                exists, match, _ = _match(
                    "Mi Serie S01E01.mkv", _series_index([(remote, SIZE)]))
                self.assertTrue(exists)
                self.assertEqual(match["matched_episodes"], [1])


class SizeAndConfidenceTests(unittest.TestCase):
    def test_tamano_identico_exacto(self):
        exists, match, suggestion = _match(
            "Mi Serie S01E01.mkv",
            _series_index([("Mi Serie 1x01.mp4", SIZE)]))
        self.assertTrue(exists)
        self.assertIsNone(suggestion)
        self.assertEqual(match["confidence"], "exacto")
        self.assertEqual(match["confidence_score"], 100)
        self.assertTrue(match["size_match"])
        self.assertEqual(match["size_diff_bytes"], 0)
        self.assertIn("tamano_identico", match["confidence_reasons"])

    def test_sin_tamano_remoto_no_penaliza(self):
        exists, match, _ = _match(
            "Mi Serie S01E01.mkv",
            _series_index([("Mi Serie 1x01.mp4", 0)]))
        self.assertTrue(exists)
        self.assertIsNone(match["size_match"])
        self.assertIn("tamano_no_disponible", match["confidence_reasons"])

    def test_tamano_similar_probable(self):
        exists, match, _ = _match(
            "Mi Serie S01E01.mkv",
            _series_index([("Mi Serie 1x01.mp4", int(SIZE * 1.03))]))
        self.assertTrue(exists)
        self.assertEqual(match["confidence"], "probable")
        self.assertTrue(match["size_match"])

    def test_tamano_muy_distinto_dudoso_no_cuenta_como_subido(self):
        exists, match, suggestion = _match(
            "Mi Serie S01E01.mkv",
            _series_index([("Mi Serie 1x01.mp4", SIZE // 2)]))
        self.assertFalse(exists)
        self.assertIsNotNone(match)  # candidato para revision
        self.assertEqual(match["confidence"], "dudoso")
        self.assertFalse(match["size_match"])
        self.assertIsNotNone(suggestion)  # destino por si hay que subirlo
        self.assertIn("confidence", suggestion)

    def test_elige_el_mejor_candidato_no_el_primero(self):
        exists, match, _ = _match(
            "Mi Serie S01E01.mkv",
            _series_index([("Mi Serie 1x01 [otra version].mp4", SIZE // 2),
                           ("Mi Serie 1x01.mp4", SIZE)]))
        self.assertTrue(exists)
        self.assertEqual(match["confidence"], "exacto")
        self.assertEqual(match["video_name"], "Mi Serie 1x01.mp4")

    def test_cap_sin_temporada_probable_y_numero_suelto_dudoso(self):
        exists, match, _ = _match(
            "Mi Serie S01E01.mkv",
            _series_index([("Mi Serie Cap 1.mp4", SIZE)]))
        self.assertTrue(exists)
        self.assertEqual(match["confidence"], "probable")
        self.assertEqual(match["episode_match_type"], "cap")

        exists, match, _ = _match(
            "Mi Serie S01E01.mkv",
            _series_index([("Mi Serie 01.mp4", SIZE)]))
        self.assertFalse(exists)
        self.assertEqual(match["confidence"], "dudoso")

    def test_serie_similar_probable_o_dudosa(self):
        # Errata menor en el tema: probable, sigue contando como subido.
        exists, match, _ = _match(
            "Percy Jackson S01E01.mkv",
            _series_index([("Percy Jacson 1x01.mp4", SIZE)],
                          topic="Percy Jacson - Temporada 1"))
        self.assertTrue(exists)
        self.assertEqual(match["confidence"], "probable")

        # Titulo contenido en otro mas largo: dudoso.
        exists, match, _ = _match(
            "Dark S01E01.mkv",
            _series_index([("Dark Matter 1x01.mp4", SIZE)],
                          topic="Dark Matter - Temporada 1"))
        self.assertFalse(exists)
        self.assertEqual(match["confidence"], "dudoso")


class BestDestinationTests(unittest.TestCase):
    def test_destino_tema_exacto_aunque_no_sea_el_primero(self):
        index = _index(forum=[
            _forum_channel(-1001, "Series A",
                           topics={"10": "Mi Serie - Temporada 2"}),
            _forum_channel(-1002, "Series B",
                           topics={"20": "Mi Serie - Temporada 1"}),
        ])
        exists, _, suggestion = _match("Mi Serie S01E03.mkv", index)
        self.assertFalse(exists)
        self.assertEqual(suggestion["channel_id"], -1002)
        self.assertEqual(suggestion["topic_id"], "20")
        self.assertTrue(suggestion["topic_exists"])
        self.assertEqual(suggestion["confidence"], "exacto")

    def test_destino_tema_nuevo_en_canal_de_la_serie(self):
        index = _index(forum=[
            _forum_channel(-1001, "Series",
                           topics={"10": "Mi Serie - Temporada 2"}),
            _forum_channel(-1002, "Otro canal", topics={"20": "Otra Cosa"}),
        ])
        _, _, suggestion = _match("Mi Serie S01E03.mkv", index)
        self.assertEqual(suggestion["channel_id"], -1001)
        self.assertIsNone(suggestion["topic_id"])
        self.assertFalse(suggestion["topic_exists"])
        self.assertEqual(suggestion["topic_name"], "Mi Serie - Temporada 1")
        self.assertEqual(suggestion["confidence"], "probable")

    def test_sin_tema_conocido_dudoso_y_canal_de_series(self):
        index = _index(forum=[
            _forum_channel(-1001, "General", topics={"10": "Otra Cosa"}),
            _forum_channel(-1002, "Series TV", topics={"20": "Nada Que Ver"}),
        ])
        _, match, suggestion = _match("Mi Serie S01E03.mkv", index)
        self.assertIsNone(match)
        self.assertEqual(suggestion["channel_id"], -1002)
        self.assertEqual(suggestion["confidence"], "dudoso")
        self.assertFalse(suggestion["topic_exists"])

    def test_destino_pelicula_canal_con_mejor_afinidad(self):
        index = _index(direct=[
            {"id": -2001, "title": "Series Directas", "videos": {}},
            {"id": -2002, "title": "Películas", "videos": {}},
        ])
        exists, _, suggestion = _match("Una Pelicula 2021.mkv", index)
        self.assertFalse(exists)
        self.assertEqual(suggestion["channel_id"], -2002)
        self.assertIn(suggestion["confidence"], ("exacto", "probable"))


class DoubleEpisodeTests(unittest.TestCase):
    def test_parser_dobles(self):
        for filename in ("Mi Serie S01E01E02.mkv", "Mi Serie S01E01-E02.mkv",
                         "Mi Serie 1x01x02.mkv", "Mi Serie 1x01-02.mkv"):
            with self.subTest(filename=filename):
                info = parse_media_filename(filename)
                self.assertTrue(info["is_series"])
                self.assertEqual(info["episodes"], [1, 2])
                self.assertEqual(info["episode"], 1)
                self.assertIn("1x01-02", info["clean_title"])

    def test_doble_remoto_cubre_simple_local(self):
        exists, match, _ = _match(
            "Mi Serie S01E02.mkv",
            _series_index([("Mi Serie S01E01E02.mp4", SIZE)]))
        self.assertTrue(exists)
        self.assertEqual(match["matched_episodes"], [2])

    def test_doble_local_cubierto_en_parte_dudoso(self):
        exists, match, suggestion = _match(
            "Mi Serie S01E01E02.mkv",
            _series_index([("Mi Serie 1x01.mp4", SIZE)]))
        self.assertFalse(exists)
        self.assertEqual(match["confidence"], "dudoso")
        self.assertEqual(match["matched_episodes"], [1])
        self.assertIn("episodio_doble_parcial", match["confidence_reasons"])
        self.assertEqual(suggestion["suggested_filename"],
                         "Mi Serie 1x01-02.mp4")

    def test_doble_completo_exacto(self):
        for remote in ("Mi Serie S01E01E02.mp4", "Mi Serie 1x01-02.mp4"):
            with self.subTest(remote=remote):
                exists, match, _ = _match(
                    "Mi Serie S01E01E02.mkv", _series_index([(remote, SIZE)]))
                self.assertTrue(exists)
                self.assertEqual(match["confidence"], "exacto")
                self.assertEqual(match["matched_episodes"], [1, 2])


class YearTitleTests(unittest.TestCase):
    def test_clean_title_no_mutila_titulos_ano(self):
        self.assertEqual(clean_title("1917"), "1917")
        self.assertEqual(clean_title("1917 (2019)"), "1917")
        self.assertEqual(clean_title("2012 (2009) 1080p"), "2012")
        self.assertEqual(clean_title("2001 Una odisea del espacio (1968)"),
                         "2001 Una odisea del espacio")
        self.assertEqual(clean_title("Blade Runner 2049 (2017)"),
                         "Blade Runner 2049")
        self.assertEqual(clean_title("Dune 2021"), "Dune")

    def test_parser_titulo_ano_y_ano_estreno(self):
        info = parse_media_filename("1917 2019 1080p BluRay.mkv")
        self.assertFalse(info["is_series"])
        self.assertEqual(info["clean_title"], "1917")
        self.assertEqual(info["year"], 2019)
        self.assertEqual(info["episodes"], [])

        info = parse_media_filename("2012 (2009).mkv")
        self.assertEqual(info["clean_title"], "2012")
        self.assertEqual(info["year"], 2009)

    def test_match_pelicula_titulo_ano(self):
        index = _index(direct=[{
            "id": -2001, "title": "Películas",
            "videos": {"1": [None, "1917 (2019).mp4", SIZE]},
        }])
        exists, match, _ = _match("1917 2019 1080p.mkv", index)
        self.assertTrue(exists)
        self.assertEqual(match["confidence"], "exacto")

    def test_mismo_titulo_otro_ano_dudoso(self):
        index = _index(direct=[{
            "id": -2001, "title": "Películas",
            "videos": {"1": [None, "Dune (1984).mp4", SIZE]},
        }])
        exists, match, _ = _match("Dune 2021 1080p.mkv", index)
        self.assertFalse(exists)
        self.assertEqual(match["confidence"], "dudoso")
        self.assertIn("ano_distinto", match["confidence_reasons"])

    def test_titulo_parcial_pelicula_dudoso(self):
        index = _index(direct=[{
            "id": -2001, "title": "Películas",
            "videos": {"1": [None, "Dune Parte Dos (2024).mp4", SIZE]},
        }])
        exists, match, _ = _match("Dune 2021.mkv", index)
        self.assertFalse(exists)
        self.assertEqual(match["confidence"], "dudoso")


class GrandparentFolderTests(unittest.TestCase):
    def test_serie_temporada_archivo(self):
        info = parse_media_filename(
            "07 - El regreso.mp4",
            parent_folder="Temporada 2", grandparent_folder="Mi Serie")
        self.assertTrue(info["is_series"])
        self.assertEqual(info["series_name"], "Mi Serie")
        self.assertEqual((info["season"], info["episode"]), (2, 7))
        self.assertEqual(info["episodes"], [7])

    def test_archivo_sin_titulo_con_abuela(self):
        for filename in ("S02E07.mp4", "Capítulo 7.mp4"):
            with self.subTest(filename=filename):
                info = parse_media_filename(
                    filename, parent_folder="Temporada 2",
                    grandparent_folder="Mi Serie")
                self.assertEqual(info["series_name"], "Mi Serie")
                self.assertEqual((info["season"], info["episode"]), (2, 7))


def _write(path: Path, size: int = SIZE):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def _channels_and_cache():
    channels = [
        {"id": -1001, "title": "Series", "forum": True},
        {"id": -1002, "title": "Películas", "forum": False},
    ]
    cache = {
        "-1001": {
            "forum": True,
            "topics": {"10": "Mi Serie - Temporada 1"},
            "videos": {
                "1": [10, "Mi Serie 1x01.mp4", SIZE],
                "2": [10, "Mi Serie 1x02.mp4", SIZE // 2],
            },
        },
        "-1002": {"forum": False, "topics": {}, "videos": {}},
    }
    return channels, cache


class AuditFolderReportTests(unittest.TestCase):
    def test_estados_confianza_e_informe_omisiones(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "Mi Serie S01E01.mkv")
            _write(root / "Mi Serie S01E02.mkv")   # remoto mitad de tamano
            _write(root / "Una Pelicula 2021.mkv")
            _write(root / ".oculto.mkv")
            _write(root / "pequeno.mkv", size=10)
            _write(root / "notas.txt", size=10)
            _write(root / "subs.srt", size=10)
            _write(root / "documento.pdf", size=10)
            _write(root / "sin_extension", size=10)
            _write(root / "Subcarpeta" / "otro.mkv")
            try:
                os.symlink(root / "Mi Serie S01E01.mkv", root / "enlace.mkv")
                has_symlink = True
            except OSError:
                has_symlink = False

            channels, cache = _channels_and_cache()
            result = audit_local_folder(
                str(root), recursive=False,
                telegram_cache=cache, channels=channels)

            summary = result["summary"]
            self.assertEqual(summary["total_files"], 3)
            self.assertEqual(summary["uploaded_files"], 1)
            self.assertEqual(summary["missing_files"], 1)
            self.assertEqual(summary["needs_review_files"], 1)
            self.assertEqual(result["needs_review_count"], 1)

            by_name = {i["filename"]: i for i in result["items"]}
            uploaded = by_name["Mi Serie S01E01.mkv"]
            self.assertEqual(uploaded["status"], "already_uploaded")
            self.assertEqual(uploaded["confidence"], "exacto")
            self.assertEqual(uploaded["episodes"], [1])

            review = by_name["Mi Serie S01E02.mkv"]
            self.assertEqual(review["status"], "needs_review")
            self.assertTrue(review["needs_review"])
            self.assertEqual(review["confidence"], "dudoso")
            self.assertEqual(review["match_confidence"], "dudoso")
            self.assertIsNotNone(review["match"])
            self.assertIsNotNone(review["suggestion"])
            self.assertIsNotNone(review["suggested_destination"])

            missing = by_name["Una Pelicula 2021.mkv"]
            self.assertEqual(missing["status"], "missing")
            self.assertEqual(missing["year"], 2021)
            self.assertIn(missing["suggestion_confidence"],
                          ("exacto", "probable"))

            report = result["report"]
            self.assertIs(summary["report"], report)
            self.assertEqual(report["errors_count"], 0)
            reasons = report["skipped_by_reason"]
            self.assertEqual(reasons["hidden"], 1)
            self.assertEqual(reasons["too_small"], 1)
            self.assertEqual(reasons["ignored_extension"], 2)
            self.assertEqual(reasons["non_video_extension"], 2)
            self.assertEqual(reasons["non_recursive_folder"], 1)
            self.assertEqual(reasons["symlink"], 1 if has_symlink else 0)
            self.assertEqual(report["skipped_count"],
                             sum(reasons.values()))
            self.assertEqual(len(report["skipped"]), report["skipped_count"])
            skipped_names = {s["name"] for s in report["skipped"]}
            self.assertIn("Subcarpeta", skipped_names)
            self.assertIn("pequeno.mkv", skipped_names)

    def test_estructura_serie_temporada_en_auditoria(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "Mi Serie" / "Temporada 1" / "01 - Piloto.mkv")
            channels, cache = _channels_and_cache()
            result = audit_local_folder(
                str(root), recursive=True,
                telegram_cache=cache, channels=channels)
            self.assertEqual(len(result["items"]), 1)
            item = result["items"][0]
            self.assertEqual(item["series_name"], "Mi Serie")
            self.assertEqual((item["season"], item["episode"]), (1, 1))
            self.assertEqual(item["status"], "already_uploaded")
            self.assertEqual(item["confidence"], "exacto")
            self.assertEqual(result["report"]["folders_scanned"], 3)

    def test_error_de_permisos_en_informe(self):
        # Mock de scandir: determinista tambien ejecutando como root.
        real_scandir = os.scandir

        def fake_scandir(path):
            if os.path.basename(str(path)) == "secreta":
                raise PermissionError(13, "Permission denied", str(path))
            return real_scandir(path)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "Mi Serie S01E01.mkv")
            _write(root / "secreta" / "oculto.mkv")
            channels, cache = _channels_and_cache()
            with mock.patch("os.scandir", fake_scandir):
                result = audit_local_folder(
                    str(root), recursive=True,
                    telegram_cache=cache, channels=channels)
            report = result["report"]
            self.assertGreaterEqual(report["errors_count"], 1)
            self.assertEqual(report["errors"][0]["operation"], "scandir")
            self.assertEqual(report["errors"][0]["name"], "secreta")
            self.assertEqual(report["errors"][0]["error_type"],
                             "PermissionError")
            # El resto de la auditoria sigue adelante.
            self.assertEqual(result["summary"]["uploaded_files"], 1)

if __name__ == "__main__":
    unittest.main()
