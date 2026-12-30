"""
TeleVault - Auditor y Sincronizador de Carpetas Locales.
Compara vídeos descargados en local (eMule, Torrent, descargas directas)
con el catálogo existente en los canales y temas de Telegram.

Fase 5 (Issue 10): matching con límites numéricos exactos, comparación de
tamaño y niveles de confianza ``exacto`` / ``probable`` / ``dudoso``.

Contrato de ``find_telegram_match`` (tupla compatible con versiones previas)::

    (exists, match, suggestion)

- ``exacto``/``probable``: ``exists=True``, ``match`` con la coincidencia y
  ``suggestion=None``.
- ``dudoso``: ``exists=False`` (no cuenta como ya subido), ``match`` con el
  candidato dudoso para revisión y ``suggestion`` con el destino sugerido
  por si finalmente hay que subirlo. En ``audit_local_folder`` estos items
  quedan con ``status="needs_review"``.
- Sin candidato: ``exists=False``, ``match=None``, ``suggestion`` destino.

``match``/``suggestion``/items llevan ``confidence`` (exacto|probable|
dudoso), ``confidence_score`` (0-100) y ``confidence_reasons`` (códigos).
"""
import os
import re
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple, Any

try:
    from titles import movie_display_name
except ImportError:  # pragma: no cover - importación como paquete
    from backend.titles import movie_display_name


class AuditCancelledError(Exception):
    """Excepción lanzada cuando el usuario cancela una auditoría en curso."""
    pass

# Extensiones de vídeo soportadas por TeleVault
VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm",
    ".m4v", ".wmv", ".flv", ".ts", ".mpg", ".mpeg"
}

# Extensiones temporales o descartables de clientes P2P
IGNORE_EXTENSIONS = {
    ".part", ".met", ".tmp", ".crdownload", ".part.met", ".bak",
    ".nfo", ".txt", ".srt", ".sub", ".jpg", ".png", ".torrent"
}

# Tags comunes de ripeos, códecs y resoluciones para limpiar títulos
RELEASE_TAGS_REGEX = re.compile(
    r"\b(1080p|720p|480p|2160p|4k|uhd|bluray|bdrip|brrip|dvdrip|hdtv|web-?dl|webrip|"
    r"x264|x265|hevc|h264|xvid|divx|ac3|dts|aac|mp3|eac3|atmos|truehd|"
    r"spanish|castellano|dual|latino|subtitulado|subs|multi|remux|h264|"
    r"proper|repack|internal|extended|unrated|director'?s\.?cut)\b",
    re.IGNORECASE
)

CONFIDENCE_EXACT = "exacto"
CONFIDENCE_PROBABLE = "probable"
CONFIDENCE_DOUBTFUL = "dudoso"
_CONFIDENCE_RANK = {CONFIDENCE_DOUBTFUL: 0, CONFIDENCE_PROBABLE: 1, CONFIDENCE_EXACT: 2}

# Motivos de omisión del informe de auditoría (report.skipped[].reason)
SKIP_REASONS = (
    "hidden",                # oculto / sistema (empieza por "." o similar)
    "symlink",               # enlace simbólico (no se sigue)
    "too_small",             # vídeo por debajo del tamaño mínimo
    "ignored_extension",     # extensión ignorada (.part, .srt, .nfo...)
    "non_video_extension",   # extensión no vídeo / sin extensión
    "non_recursive_folder",  # subcarpeta no escaneada (recursive=False)
    "unsupported_type",      # ni archivo ni carpeta (fifo, socket...)
)

# Tope de entradas detalladas en el informe; los contadores son exactos.
_REPORT_ENTRY_LIMIT = 1000
_MIN_VIDEO_SIZE = 100 * 1024


# Anos plausibles de estreno (1900-2039); 2049 (Blade Runner 2049) no lo es.
_YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")


def normalize_for_comparison(text: str) -> str:
    """Normaliza texto eliminando tildes, signos de puntuación y espacios extras."""
    if not text:
        return ""
    # Quitar acentos
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower()
    # Cambiar separadores por espacios
    text = re.sub(r"[\._\-\–\—\(\)\[\]\{\}\/\\,;:+]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_title(title: str) -> str:
    """Limpia tags de release, corchetes y caracteres extraños de un título.

    Un número con forma de año al principio se conserva como parte del
    título (``1917``, ``2012 (2009)``, ``2001 Una odisea...``): solo se
    eliminan los años posteriores (año de estreno) y los que van tras el
    título (``Dune 2021`` -> ``Dune``).
    """
    if not title:
        return ""
    # Quitar corchetes, paréntesis y su contenido si contiene tags comunes
    title = re.sub(r"\[.*?\]", " ", title)
    title = re.sub(r"\(.*?\b(1080p|720p|bluray|dvdrip|xvid|x264|x265|spanish|hdtv)\b.*?\)", " ", title, flags=re.I)
    # Año de estreno entre paréntesis, salvo que sea todo el título
    if not re.fullmatch(r"\(\s*(?:19|20)\d{2}\s*\)", title.strip()):
        title = re.sub(r"\(\s*(?:19|20)\d{2}\s*\)", " ", title)
    # Reemplazar puntos y guiones bajos por espacios
    title = re.sub(r"[\._]", " ", title)
    # Quitar tags de release
    title = RELEASE_TAGS_REGEX.sub(" ", title)
    # Años: conservar el primero si abre el título (es el título: 1917/2012),
    # eliminar el resto (año de estreno).
    year_re = _YEAR_RE
    stripped = title.strip(" -_.,")
    leading_year = year_re.match(stripped)
    if leading_year:
        rest = year_re.sub(" ", stripped[leading_year.end():])
        title = f"{leading_year.group(0)} {rest}"
    else:
        title = year_re.sub(" ", title)
    title = re.sub(r"\s+", " ", title).strip(" -_.,")
    return title


def _extract_release_year(raw_title: str) -> Optional[int]:
    """Año de estreno en un título crudo, sin confundirlo con un título-año.

    ``1917 2019`` -> 2019; ``1917`` -> None; ``Dune 2021`` -> 2021.
    """
    if not raw_title:
        return None
    text = re.sub(r"[\._]", " ", str(raw_title))
    text = RELEASE_TAGS_REGEX.sub(" ", text)
    years = [(m.start(), int(m.group(0))) for m in _YEAR_RE.finditer(text)]
    if not years:
        return None
    stripped = text.strip(" -_.,()[]")
    # Si el primer año abre el título es parte del título, no el estreno.
    if years and stripped.startswith(str(years[0][1])):
        years = years[1:]
    return years[-1][1] if years else None


def _strip_season_suffix(norm_text: str) -> str:
    """Quita el sufijo de temporada de un texto ya normalizado."""
    # Solo sufijos de temporada reales: "t2 trainspotting temporada 1" no
    # debe perder el titulo por el "t2" inicial.
    cleaned = re.sub(
        r"\b(?:temporada|season|temp)\s*\d+\b.*$|\b[ts]\d+\s*$",
        "", norm_text, flags=re.I,
    ).strip()
    return cleaned or norm_text


def is_series_title_match(series_a: str, series_b: str) -> bool:
    """
    Comprueba si dos títulos corresponden a la misma serie tolerando diferencias ortográficas,
    erratas menores (ej: Percy Jackson vs Percy Jacson) y sufijos de temporada.
    """
    norm_a = normalize_for_comparison(series_a)
    norm_b = normalize_for_comparison(series_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True

    # Quitar sufijos de temporada de ambos lados si están presentes
    clean_a = re.sub(r"\b(?:temporada|season|temp\.?|t)\s*\d+.*", "", norm_a, flags=re.I).strip()
    clean_b = re.sub(r"\b(?:temporada|season|temp\.?|t)\s*\d+.*", "", norm_b, flags=re.I).strip()

    if clean_a and clean_b:
        if clean_a == clean_b:
            return True
        if len(clean_a) >= 4 and len(clean_b) >= 4:
            if clean_a in clean_b or clean_b in clean_a:
                return True
        # Comparación difusa (SequenceMatcher) para tolerar erratas
        ratio = SequenceMatcher(None, clean_a, clean_b).ratio()
        if ratio >= 0.78:
            return True
        # Comparación por conjunto de palabras significativas
        stop_words = {"los", "las", "del", "por", "para", "con", "una", "uno", "the", "and"}
        words_a = set(w for w in clean_a.split() if len(w) >= 3 and w not in stop_words)
        words_b = set(w for w in clean_b.split() if len(w) >= 3 and w not in stop_words)
        if words_a and words_b:
            overlap = len(words_a & words_b)
            if overlap >= max(len(words_a), len(words_b)) * 0.65:
                return True

    if len(norm_a) >= 4 and len(norm_b) >= 4:
        if norm_a in norm_b or norm_b in norm_a:
            return True
        if SequenceMatcher(None, norm_a, norm_b).ratio() >= 0.78:
            return True

    return False


def is_movie_title_match(movie_a: str, movie_b: str) -> bool:
    """Comprueba si dos títulos corresponden a la misma película."""
    norm_a = normalize_for_comparison(movie_a)
    norm_b = normalize_for_comparison(movie_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    if len(norm_a) >= 4 and len(norm_b) >= 4:
        if norm_a in norm_b or norm_b in norm_a:
            return True
        if SequenceMatcher(None, norm_a, norm_b).ratio() >= 0.82:
            return True
    return False


def _title_similarity(title_a: str, title_b: str, *, strip_season: bool = False) -> Tuple[float, str]:
    """Similitud graduada 0..1 entre títulos y tipo de coincidencia.

    A diferencia de los ``is_*_match`` booleanos, un título contenido en
    otro más largo (``Dark`` en ``Dark Matter``) puntúa como parcial, no
    como exacto, para que la confianza lo refleje.
    """
    norm_a = normalize_for_comparison(title_a)
    norm_b = normalize_for_comparison(title_b)
    if strip_season:
        norm_a = _strip_season_suffix(norm_a)
        norm_b = _strip_season_suffix(norm_b)
    if not norm_a or not norm_b:
        return 0.0, "sin_titulo"
    if norm_a == norm_b:
        return 1.0, "titulo_exacto"
    tokens_a = norm_a.split()
    tokens_b = norm_b.split()
    if set(tokens_a) == set(tokens_b):
        return 0.97, "titulo_exacto"
    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
    set_a, set_b = set(tokens_a), set(tokens_b)
    token_f1 = 2 * len(set_a & set_b) / (len(set_a) + len(set_b)) if (set_a or set_b) else 0.0
    if set_a <= set_b or set_b <= set_a:
        # Título contenido: parcial según cuánto del otro título cubre.
        coverage = min(len(set_a), len(set_b)) / max(len(set_a), len(set_b))
        similarity = min(0.88, 0.62 + 0.30 * coverage)
        return max(similarity, min(seq_ratio, 0.88)), "titulo_parcial"
    similarity = max(seq_ratio, token_f1 * 0.95)
    if similarity >= 0.92:
        kind = "titulo_casi_exacto"
    elif similarity >= 0.78:
        kind = "titulo_similar"
    else:
        kind = "titulo_dudoso"
    return similarity, kind


def _confidence_from_score(score: float, cap: Optional[str] = None) -> str:
    if score >= 90:
        confidence = CONFIDENCE_EXACT
    elif score >= 72:
        confidence = CONFIDENCE_PROBABLE
    else:
        confidence = CONFIDENCE_DOUBTFUL
    if cap and _CONFIDENCE_RANK[cap] < _CONFIDENCE_RANK[confidence]:
        confidence = cap
    return confidence


def _size_assessment(file_size: Any, remote_size: Any, *, multipart: bool = False) -> Dict[str, Any]:
    """Compara tamaños local/remoto cuando ambos existen.

    Devuelve puntos (0..20), ``size_match`` (True/False/None si no se puede
    comparar), diferencia y un tope de confianza: una diferencia grande
    convierte la coincidencia en dudosa (posible otra versión/calidad).
    """
    try:
        local = int(file_size or 0)
    except (TypeError, ValueError):
        local = 0
    try:
        remote = int(remote_size or 0)
    except (TypeError, ValueError):
        remote = 0
    result: Dict[str, Any] = {
        "points": 12.0,
        "size_match": None,
        "size_diff_bytes": None,
        "size_diff_percent": None,
        "reason": "tamano_no_disponible",
        "cap": None,
    }
    if multipart:
        # Una parte .001 no es comparable con el archivo completo.
        result.update(reason="tamano_no_comparable_multiparte", cap=CONFIDENCE_PROBABLE)
        return result
    if local <= 0 or remote <= 0:
        return result
    diff = abs(local - remote)
    diff_percent = round(diff * 100.0 / local, 2)
    result["size_diff_bytes"] = diff
    result["size_diff_percent"] = diff_percent
    if diff == 0:
        result.update(points=20.0, size_match=True, reason="tamano_identico")
    elif diff_percent <= 1:
        result.update(points=18.0, size_match=True, reason="tamano_casi_identico",
                      cap=CONFIDENCE_PROBABLE)
    elif diff_percent <= 5:
        result.update(points=15.0, size_match=True, reason="tamano_similar",
                      cap=CONFIDENCE_PROBABLE)
    elif diff_percent <= 15:
        result.update(points=9.0, size_match=False, reason="tamano_diferente",
                      cap=CONFIDENCE_PROBABLE)
    elif diff_percent <= 30:
        result.update(points=4.0, size_match=False, reason="tamano_muy_diferente",
                      cap=CONFIDENCE_DOUBTFUL)
    else:
        result.update(points=0.0, size_match=False, reason="tamano_muy_diferente",
                      cap=CONFIDENCE_DOUBTFUL)
    return result


_SEASON_FOLDER_RE = re.compile(
    r"^(?:temporada|season|temp\.?|t|s)\s*(\d{1,3})$", re.IGNORECASE
)


def _season_from_folder(folder: str) -> Optional[int]:
    """Temporada si la carpeta es (casi) solo el marcador de temporada."""
    if not folder:
        return None
    name = str(folder).strip()
    m = _SEASON_FOLDER_RE.match(name)
    if m:
        return int(m.group(1))
    if re.fullmatch(r"\d{1,3}", name):
        return int(name)
    return None


def _season_in_text(text: str) -> Optional[int]:
    if not text:
        return None
    # "Temporada N" manda sobre un "T2" que forme parte del titulo.
    m = re.search(r"\b(?:temporada|season|temp\.?)\s*(\d{1,3})\b",
                  str(text), re.IGNORECASE)
    if m:
        return int(m.group(1))
    m = re.search(r"\b[ts](\d{1,3})\b", str(text), re.IGNORECASE)
    return int(m.group(1)) if m else None


def _resolve_series_name(raw_title: str, parent_folder: str, grandparent_folder: str) -> str:
    """Nombre de serie desde el archivo o las carpetas contenedoras.

    Estructura ``Serie/Temporada 1/archivo``: la carpeta padre es la
    temporada y el nombre de la serie está en la abuela.
    """
    name = clean_title(raw_title)
    # Un "título" que solo es el marcador de temporada no es la serie.
    if name and _season_from_folder(name) is None and \
            normalize_for_comparison(name) not in ("temporada", "season", "temp"):
        return name
    if _season_from_folder(parent_folder) is not None:
        return clean_title(grandparent_folder) or "Serie"
    # Padre tipo "Mi Serie - Temporada 1": quedarse con la base.
    parent_base = re.sub(
        r"[-–—]?\s*(?:temporada|season|temp\.?|t|s)\s*\d+\s*$", "",
        str(parent_folder or ""), flags=re.I,
    )
    return clean_title(parent_base) or clean_title(grandparent_folder) or "Serie"


def _series_result(series_name: str, season: int, episodes: List[int],
                   year: Optional[int] = None) -> Dict[str, Any]:
    episodes = sorted(dict.fromkeys(int(e) for e in episodes))
    ep_label = "-".join(f"{e:02d}" for e in episodes)
    return {
        "is_series": True,
        "series_name": series_name,
        "season": season,
        "episode": episodes[0] if episodes else None,
        "episodes": episodes,
        "year": year,
        "clean_title": f"{series_name} {season}x{ep_label}",
    }


def parse_media_filename(filename: str, parent_folder: str = "",
                         grandparent_folder: str = "") -> Dict[str, Any]:
    """
    Analiza el nombre de un archivo local para detectar si es una serie o película,
    extrayendo temporada, episodio(s) y título limpio.

    ``grandparent_folder`` cubre la estructura ``Serie/Temporada/archivo``.
    El resultado incluye siempre ``episodes`` (lista; >1 en episodios
    dobles tipo ``S01E01E02``) y ``year`` (año de estreno o None).
    """
    name_no_ext = os.path.splitext(filename)[0]

    # 1. Patrón S01E05, doble S01E01E02 / S01E01-E02 / rango S01E01-02
    m_se = re.search(
        r"(?:^|[\s._\-\[])s(\d{1,2})((?:[\s._\-]?e\d{1,4})+)(?:[\s._\-\]]|$)",
        name_no_ext, re.IGNORECASE,
    )
    if not m_se:
        m_se = re.search(
            r"(?:^|[\s._\-\[])s(\d{1,2})e(\d{1,4})-(\d{1,4})(?:[\s._\-\]]|$)",
            name_no_ext, re.IGNORECASE,
        )
        if m_se and 0 < int(m_se.group(3)) - int(m_se.group(2)) <= 5:
            season = int(m_se.group(1))
            episodes = list(range(int(m_se.group(2)), int(m_se.group(3)) + 1))
            raw_title = name_no_ext[:m_se.start()].strip(" ._-")
            series_name = _resolve_series_name(raw_title, parent_folder, grandparent_folder)
            return _series_result(series_name, season, episodes,
                                  _extract_release_year(raw_title))
        m_se = None
    if m_se:
        season = int(m_se.group(1))
        episodes = [int(e) for e in re.findall(r"e(\d{1,4})", m_se.group(2), re.IGNORECASE)]
        raw_title = name_no_ext[:m_se.start()].strip(" ._-")
        series_name = _resolve_series_name(raw_title, parent_folder, grandparent_folder)
        return _series_result(series_name, season, episodes,
                              _extract_release_year(raw_title))

    # 2. Patrón 1x05, doble 1x01x02 o rango 1x01-02
    m_x = re.search(
        r"(?:^|[\s._\-\[])(\d{1,2})x(\d{1,4})(?:x(\d{1,4})|-(\d{1,4}))?(?:[\s._\-\]]|$)",
        name_no_ext, re.IGNORECASE,
    )
    if m_x:
        season = int(m_x.group(1))
        first_ep = int(m_x.group(2))
        episodes = [first_ep]
        if m_x.group(3):
            episodes.append(int(m_x.group(3)))
        elif m_x.group(4) and 0 < int(m_x.group(4)) - first_ep <= 5:
            episodes = list(range(first_ep, int(m_x.group(4)) + 1))
        raw_title = name_no_ext[:m_x.start()].strip(" ._-")
        series_name = _resolve_series_name(raw_title, parent_folder, grandparent_folder)
        return _series_result(series_name, season, episodes,
                              _extract_release_year(raw_title))

    # 3. Patrón Cap.105 o Cap105 (Temporada 1, Ep 05); doble Cap101-102
    m_cap_concat = re.search(
        r"(?:capitulo|capítulo|episodio|cap|ep)\.?\s*(\d{1,2})(\d{2})"
        r"(?:\s*-\s*(?:capitulo|capítulo|episodio|cap|ep)?\.?\s*(\d{1,2})(\d{2}))?"
        r"(?:[^0-9a-z]|$)",
        name_no_ext, re.IGNORECASE,
    )
    if m_cap_concat:
        season = int(m_cap_concat.group(1))
        episodes = [int(m_cap_concat.group(2))]
        if m_cap_concat.group(3) and int(m_cap_concat.group(3)) == season:
            episodes.append(int(m_cap_concat.group(4)))
        raw_title = name_no_ext[:m_cap_concat.start()].strip(" ._-")
        series_name = _resolve_series_name(raw_title, parent_folder, grandparent_folder)
        return _series_result(series_name, season, episodes,
                              _extract_release_year(raw_title))

    # 3b. Numeración absoluta: un número suelto de 3 dígitos, con o
    # sin cero inicial, es SIEMPRE el episodio completo, nunca
    # concatenación de temporada ("Keroro 002" -> 1x02, "Keroro 103"
    # -> 1x103, no 1x03; "Serie 401" -> episodio 401). La
    # concatenación solo existe con prefijo explícito Cap/Ep
    # (paso 3: Cap.401 -> 4x01, Cap.104 -> 1x04), igual que en el
    # frontend (copias/subidas). Resoluciones 360/480/720 no cuentan.
    # Si la carpeta dice otra temporada, manda la carpeta (paso 4,
    # que también toma el número completo).
    parent_season_hint = _season_from_folder(parent_folder)
    if parent_season_hint is None:
        m_hint = re.search(
            r"(?:temporada|season|temp\.?)\s*(\d+)",
            parent_folder or "", re.IGNORECASE)
        parent_season_hint = int(m_hint.group(1)) if m_hint else None
    if parent_season_hint in (None, 1):
        for m_abs in re.finditer(
                r"(?:^|[\s._\-\[])(\d{3})(?:[\s._\-\]]|$)", name_no_ext):
            episode_abs = int(m_abs.group(1))
            if episode_abs == 0 or episode_abs in (360, 480, 720):
                continue
            raw_title = name_no_ext[:m_abs.start()].strip(" ._-")
            if raw_title:
                series_name = _resolve_series_name(
                    raw_title, parent_folder, grandparent_folder)
                return _series_result(
                    series_name, 1, [episode_abs],
                    _extract_release_year(raw_title))
            break

    # 4. Carpeta contenedora de temporada (Serie/Temporada 1/07 - título,
    #    Serie/Temporada 1/Capítulo 7, doble 01-02)
    parent_season = _season_from_folder(parent_folder)
    if parent_season is None:
        # Padre tipo "Mi Serie - Temporada 1"
        m_parent = re.search(r"(?:temporada|season|temp\.?)\s*(\d+)", parent_folder or "", re.IGNORECASE)
        parent_season = int(m_parent.group(1)) if m_parent else None
    m_ep_only = re.search(
        r"(?:^|[\s._\-\[])(?:capitulo|capítulo|episodio|cap|ep)?\.?\s*(\d{1,4})"
        r"(?:\s*-\s*(\d{1,4}))?(?:[\s._\-\]]|$)",
        name_no_ext, re.IGNORECASE,
    )
    if parent_season is not None and m_ep_only and int(m_ep_only.group(1)) < 1900:
        episodes = [int(m_ep_only.group(1))]
        if m_ep_only.group(2) and 0 < int(m_ep_only.group(2)) - episodes[0] <= 5:
            episodes = list(range(episodes[0], int(m_ep_only.group(2)) + 1))
        raw_title = name_no_ext[:m_ep_only.start()].strip(" ._-")
        series_name = _resolve_series_name(raw_title, parent_folder, grandparent_folder)
        return _series_result(series_name, parent_season, episodes,
                              _extract_release_year(raw_title))

    # 5. Es una película (1917/2012 se conservan como título)
    movie_title = clean_title(name_no_ext)
    return {
        "is_series": False,
        "series_name": "",
        "season": None,
        "episode": None,
        "episodes": [],
        "year": _extract_release_year(name_no_ext),
        "clean_title": movie_title or name_no_ext,
        "source_name": filename,
    }


def episode_sort_key(name: str):
    """Clave de ordenación por serie, temporada y episodio numéricos.

    1x101 va tras 1x100 (no tras 1x01), S01E02 antes que 1x10,
    «Keroro 103» absoluto es T1E103 y Cap.401 es 4x01. Las partes
    multipart (.001/.002) quedan tras su episodio y en orden. Lo que
    no es episodio se desempata por orden natural del nombre.
    """
    raw = str(name or "")
    part = 0
    m_part = re.search(r"\.(\d{3,4})$", raw)
    base = raw
    if m_part:
        part = int(m_part.group(1))
        base = raw[:m_part.start()]
    info = parse_media_filename(base)
    natural = [int(x) if x.isdigit() else x.lower()
               for x in re.split(r"(\d+)", raw)]
    if info.get("is_series"):
        return (normalize_for_comparison(info.get("series_name") or ""),
                info.get("season") or 0, info.get("episode") or 0,
                part, natural)
    return (normalize_for_comparison(info.get("clean_title") or raw),
            0, 0, part, natural)


def _episode_ref_in_name(video_name: str, season: int,
                         episodes: List[int]) -> Optional[Dict[str, Any]]:
    """Busca la referencia de episodio en el nombre remoto con límites
    numéricos exactos: ``1x1`` no está en ``1x10``, ``cap 1`` no en
    ``cap 10`` y ``s01e01`` no en ``s01e010``/``s11e01``.

    Devuelve None si no hay referencia compatible (incluido cuando hay una
    referencia explícita de otra temporada/episodio).
    """
    base = re.sub(
        r"\.(mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|mpg|mpeg)(?:\.\d{3,4})?$",
        "", str(video_name or ""), flags=re.I,
    )
    norm = normalize_for_comparison(base)
    wanted = set(episodes)

    def _result(kind: str, points: float, matched: List[int],
                has_season: bool, cap: Optional[str] = None) -> Dict[str, Any]:
        matched = sorted(set(matched) & wanted)
        # Episodio doble local cubierto solo en parte: dudoso.
        if matched and set(matched) != wanted:
            cap = CONFIDENCE_DOUBTFUL
            points *= len(matched) / len(wanted)
        return {
            "type": kind,
            "points": points,
            "matched_episodes": matched,
            "has_season": has_season,
            "cap": cap,
        }

    # SxxExx (incluye dobles s01e01e02 / s01e01 e02 y rangos s01e01 02
    # solo si el segundo número sigue inmediatamente al primero).
    for m in re.finditer(r"\bs(\d{1,2})((?:\s?e\d{1,4})+)(?:\s(\d{1,4}))?\b", norm):
        ref_season = int(m.group(1))
        ref_eps = [int(e) for e in re.findall(r"e(\d{1,4})", m.group(2))]
        # Rango S01E01-02 (el "-" se normaliza a espacio)
        if m.group(3) and 0 < int(m.group(3)) - ref_eps[-1] <= 5:
            ref_eps = list(range(ref_eps[0], int(m.group(3)) + 1))
        if ref_season != season:
            return None  # referencia explícita de otra temporada
        if wanted & set(ref_eps):
            return _result("sxxexx", 35.0, ref_eps, True)
        return None  # episodio explícito distinto

    # NxNN (incluye 1x01x02 y 1x01 02 como rango corto tras normalizar "-")
    for m in re.finditer(r"(?<!\d)(\d{1,2})x(\d{1,4})(?:x(\d{1,4})|\s(\d{1,4}))?(?!\d)", norm):
        ref_season = int(m.group(1))
        ref_eps = [int(m.group(2))]
        if m.group(3):
            ref_eps.append(int(m.group(3)))
        elif m.group(4) and 0 < int(m.group(4)) - ref_eps[0] <= 5:
            # Rango 1x01-02 (el "-" se normaliza a espacio)
            ref_eps = list(range(ref_eps[0], int(m.group(4)) + 1))
        if ref_season != season:
            # 1920x1080 y similares no son referencias de episodio.
            if ref_season > 50 or ref_eps[0] > 999:
                continue
            return None
        if wanted & set(ref_eps):
            return _result("nxn", 35.0, ref_eps, True)
        return None

    # Cap/Ep: número exacto (cap 1 != cap 10) o concatenado (cap 105 = 1x05)
    for m in re.finditer(r"\b(?:capitulo|episodio|cap|ep)\s*(\d{1,4})\b", norm):
        digits = m.group(1)
        number = int(digits)
        if number in wanted:
            return _result("cap", 22.0, [number], False)
        if len(digits) >= 3:
            ref_season, ref_ep = int(digits[:-2]), int(digits[-2:])
            if ref_season == season and ref_ep in wanted:
                return _result("cap_concatenado", 28.0, [ref_ep], True)
            if ref_ep in wanted and ref_season != season:
                return None
        # Referencia cap/ep explícita de otro episodio: no es este.
        return None

    # Número suelto / numeración absoluta: señal débil, siempre dudoso.
    tokens = norm.split()
    for idx, token in enumerate(tokens):
        if not token.isdigit():
            continue
        if idx and tokens[idx - 1] in ("temporada", "season", "temp", "t", "s"):
            continue  # es el número de temporada, no el episodio
        number = int(token)
        # Número suelto de 3 dígitos = episodio absoluto completo
        # ("103" es el 103, nunca el 03 de la temporada 1); la
        # concatenación solo vale con prefijo Cap/Ep, arriba.
        if number in wanted and not (1900 <= number <= 2099):
            return _result("numero_suelto", 8.0, [number], False,
                           cap=CONFIDENCE_DOUBTFUL)
    return None


def _channel_affinity(channel_title: str, keywords: Tuple[str, ...]) -> float:
    norm = normalize_for_comparison(channel_title)
    return 20.0 if any(k in norm for k in keywords) else 0.0


def _score_topic(series_name: str, season: int, topic_name: str) -> Dict[str, Any]:
    """Puntuación de un tema como destino/coincidencia para la serie."""
    similarity, kind = _title_similarity(series_name, topic_name, strip_season=True)
    topic_season = _season_in_text(topic_name)
    if topic_season is None:
        season_points, season_reason = 20.0, "tema_sin_temporada"
    elif topic_season == season:
        season_points, season_reason = 40.0, "temporada_exacta"
    else:
        # Serie conocida en otro tema: destino probable creando tema nuevo.
        season_points, season_reason = 15.0, "temporada_distinta"
    score = similarity * 60.0 + season_points
    cap = None
    if similarity < 0.78:
        cap = CONFIDENCE_DOUBTFUL
    elif similarity < 0.97 or topic_season != season:
        cap = CONFIDENCE_PROBABLE
    reasons = []
    if kind == "titulo_exacto":
        reasons.append("serie_exacta")
    elif kind == "titulo_parcial":
        reasons.append("serie_parcial")
    elif similarity >= 0.78:
        reasons.append("serie_similar")
    else:
        reasons.append("serie_dudosa")
    reasons.append(season_reason)
    return {
        "similarity": similarity,
        "topic_season": topic_season,
        "score": score,
        "confidence": _confidence_from_score(score, cap),
        "reasons": reasons,
    }


def _video_parts(v_item: Any) -> Tuple[Any, str, Any]:
    """Normaliza un vídeo del índice: [tema, nombre, tamaño?] o dict."""
    if isinstance(v_item, dict):
        return (
            v_item.get("topic_id"),
            str(v_item.get("name") or v_item.get("video_name") or ""),
            v_item.get("size", 0),
        )
    seq = list(v_item) if isinstance(v_item, (list, tuple)) else []
    topic_id = seq[0] if len(seq) > 0 else None
    name = str(seq[1]) if len(seq) > 1 else ""
    size = seq[2] if len(seq) > 2 else 0
    return topic_id, name, size


def _is_multipart_name(video_name: str) -> bool:
    return bool(re.search(r"\.(?:mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|mpg|mpeg)\.\d{3,4}$",
                          str(video_name or ""), re.I))


def find_telegram_match(
    media_info: Dict[str, Any],
    file_size: int,
    channels_index: Dict[str, Any],
    series_topic_cache: Optional[Dict[Tuple[str, int], Dict[str, Any]]] = None
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    Busca si el archivo ya existe en los canales/temas de Telegram.
    Devuelve (existe: bool, info_telegram: dict, sugerencia_destino: dict).

    Solo ``exacto``/``probable`` cuentan como existente; un candidato
    ``dudoso`` se devuelve en ``info_telegram`` con ``exists=False`` y
    sugerencia de destino, para revisión (``needs_review`` en la auditoría).
    """
    season = media_info.get("season")
    episodes = media_info.get("episodes") or (
        [media_info["episode"]] if media_info.get("episode") is not None else []
    )
    episodes = [int(e) for e in episodes]

    # --- CASO 1: SERIE ---
    if media_info.get("is_series") and season is not None and episodes:
        season = int(season)
        series_name = media_info.get("series_name", "")
        norm_series = normalize_for_comparison(series_name)
        cache_key = (norm_series, season)

        scored_topics: List[Dict[str, Any]] = []
        if series_topic_cache is not None and cache_key in series_topic_cache:
            cached = series_topic_cache[cache_key]
            scored_topics = cached.get("scored_topics") or []
            if not scored_topics and cached.get("candidates"):
                # Caché con el formato antiguo (tuplas sin puntuación).
                for ch, tid_str, tname in cached["candidates"]:
                    scored_topics.append({
                        "channel": ch, "topic_id": tid_str, "topic_name": tname,
                        **_score_topic(series_name, season, tname),
                    })
        else:
            order = 0
            for ch in channels_index.get("forum_channels", []):
                for tid_str, tname in (ch.get("topics") or {}).items():
                    if str(tid_str) == "1" or str(tname).strip().lower() == "general":
                        continue
                    scored = _score_topic(series_name, season, str(tname))
                    if scored["similarity"] >= 0.60:
                        scored_topics.append({
                            "channel": ch,
                            "topic_id": str(tid_str),
                            "topic_name": str(tname),
                            "order": order,
                            **scored,
                        })
                    order += 1
            # Mejor destino primero; empate: el primero encontrado.
            scored_topics.sort(
                key=lambda t: (t["score"], t["similarity"], -t.get("order", 0)),
                reverse=True,
            )
            if series_topic_cache is not None:
                best = scored_topics[0] if scored_topics else None
                reusable = best if best and best["similarity"] >= 0.78 and \
                    best["topic_season"] in (None, season) else None
                series_topic_cache[cache_key] = {
                    "best_channel": (
                        {"id": best["channel"]["id"], "title": best["channel"]["title"]}
                        if best else None
                    ),
                    "best_topic": (
                        {"id": reusable["topic_id"], "name": reusable["topic_name"],
                         "exists": True} if reusable else None
                    ),
                    "candidates": [
                        (t["channel"], t["topic_id"], t["topic_name"])
                        for t in scored_topics
                    ],
                    "scored_topics": scored_topics,
                }

        # Mejor candidato entre todos los temas plausibles (no el primero).
        best_match: Optional[Dict[str, Any]] = None
        for topic in scored_topics:
            ch = topic["channel"]
            videos_by_topic = ch.get("videos_by_topic")
            if videos_by_topic is not None:
                topic_videos = videos_by_topic.get(topic["topic_id"], [])
            else:
                topic_videos = [
                    v for v in (ch.get("videos") or {}).values()
                    if str(_video_parts(v)[0]) == topic["topic_id"]
                ]
            for v_item in topic_videos:
                _, v_name, v_size = _video_parts(v_item)
                if not v_name:
                    continue
                ep_ref = _episode_ref_in_name(v_name, season, episodes)
                if not ep_ref or not ep_ref["matched_episodes"]:
                    continue
                size_info = _size_assessment(
                    file_size, v_size, multipart=_is_multipart_name(v_name))
                series_points = topic["similarity"] * 30.0
                if topic["topic_season"] is None:
                    season_points = 7.0
                elif topic["topic_season"] == season:
                    season_points = 15.0
                else:
                    season_points = 0.0
                score = series_points + season_points + ep_ref["points"] + size_info["points"]
                caps = [c for c in (ep_ref["cap"], size_info["cap"]) if c]
                if topic["similarity"] < 0.78:
                    caps.append(CONFIDENCE_DOUBTFUL)
                elif topic["similarity"] < 0.97:
                    caps.append(CONFIDENCE_PROBABLE)
                if not ep_ref["has_season"] and topic["topic_season"] not in (None, season):
                    # "Cap 5" en el tema de otra temporada es ambiguo.
                    caps.append(CONFIDENCE_DOUBTFUL)
                cap = min(caps, key=lambda c: _CONFIDENCE_RANK[c]) if caps else None
                confidence = _confidence_from_score(score, cap)
                if score < 45:
                    continue
                reasons = list(topic["reasons"])
                reasons.append(f"episodio_{ep_ref['type']}")
                if set(ep_ref["matched_episodes"]) != set(episodes):
                    reasons.append("episodio_doble_parcial")
                reasons.append(size_info["reason"])
                candidate = {
                    "channel_id": ch["id"],
                    "channel_title": ch["title"],
                    "topic_id": topic["topic_id"],
                    "topic_name": topic["topic_name"],
                    "topic_title": topic["topic_name"],
                    "video_name": v_name,
                    "size": v_size,
                    "confidence": confidence,
                    "confidence_score": int(round(min(score, 100.0))),
                    "confidence_reasons": reasons,
                    "matched_episodes": ep_ref["matched_episodes"],
                    "episode_match_type": ep_ref["type"],
                    "series_similarity": round(topic["similarity"], 3),
                    "size_match": size_info["size_match"],
                    "size_diff_bytes": size_info["size_diff_bytes"],
                    "size_diff_percent": size_info["size_diff_percent"],
                }
                if best_match is None or candidate["confidence_score"] > \
                        best_match["confidence_score"]:
                    best_match = candidate

        if best_match and best_match["confidence"] in (
                CONFIDENCE_EXACT, CONFIDENCE_PROBABLE):
            return True, best_match, None

        # Destino sugerido por mejor puntuación de tema/canal.
        topic_series_base = series_name
        best_topic = scored_topics[0] if scored_topics else None
        if best_topic and best_topic["similarity"] >= 0.78:
            t_clean = re.sub(
                r"[-–—]?\s*(?:temporada|season|temp\.?)\s*\d+.*$"
                r"|[-–—]?\s*\b[ts]\d+\s*$",
                "", best_topic["topic_name"], flags=re.I,
            ).strip(" -")
            if t_clean:
                topic_series_base = t_clean
        suggested_topic_name = f"{topic_series_base} - Temporada {season}"
        ep_label = "-".join(f"{e:02d}" for e in episodes)
        suggested_filename = media_info.get("custom_transformed_name") or \
            f"{topic_series_base} {season}x{ep_label}.mp4"

        if best_topic:
            dest_channel = best_topic["channel"]
            reusable = best_topic["similarity"] >= 0.78 and \
                best_topic["topic_season"] in (None, season)
            suggestion = {
                "channel_id": dest_channel["id"],
                "channel_title": dest_channel["title"],
                "topic_id": best_topic["topic_id"] if reusable else None,
                "topic_name": best_topic["topic_name"] if reusable else suggested_topic_name,
                "topic_exists": bool(reusable),
                "suggested_filename": suggested_filename,
                "confidence": best_topic["confidence"],
                "confidence_score": int(round(min(best_topic["score"], 100.0))),
                "confidence_reasons": list(best_topic["reasons"]) + (
                    ["tema_existente"] if reusable else ["tema_nuevo_en_canal_conocido"]
                ),
            }
        else:
            forum_channels = channels_index.get("forum_channels") or []
            dest_channel = max(
                forum_channels,
                key=lambda c: _channel_affinity(
                    c.get("title", ""), ("serie", "series", "show", "tv")),
                default=None,
            )
            suggestion = {
                "channel_id": dest_channel["id"] if dest_channel
                else channels_index.get("default_channel_id"),
                "channel_title": dest_channel["title"] if dest_channel else "Canal Series",
                "topic_id": None,
                "topic_name": suggested_topic_name,
                "topic_exists": False,
                "suggested_filename": suggested_filename,
                "confidence": CONFIDENCE_DOUBTFUL,
                "confidence_score": 30 if dest_channel else 0,
                "confidence_reasons": ["sin_tema_conocido", "tema_nuevo"],
            }
        # best_match aquí solo puede ser dudoso: candidato para revisión.
        return False, best_match, suggestion

    # --- CASO 2: PELÍCULA ---
    else:
        movie_title = media_info.get("clean_title", "")
        local_year = media_info.get("year")

        best_match = None
        for ch in channels_index.get("direct_channels", []):
            for v_item in (ch.get("videos") or {}).values():
                _, v_name, v_size = _video_parts(v_item)
                if not v_name:
                    continue
                base_vname = re.sub(
                    r"\.(mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|mpg|mpeg)(?:\.\d{3,4})?$",
                    "", v_name, flags=re.I,
                )
                remote_title = clean_title(base_vname)
                similarity, kind = _title_similarity(movie_title, remote_title)
                if similarity < 0.70:
                    continue
                remote_year = _extract_release_year(base_vname)
                caps: List[str] = []
                reasons: List[str] = []
                if kind == "titulo_exacto":
                    reasons.append("titulo_exacto")
                elif kind == "titulo_parcial":
                    reasons.append("titulo_parcial")
                    caps.append(CONFIDENCE_PROBABLE if similarity >= 0.80
                                else CONFIDENCE_DOUBTFUL)
                elif similarity >= 0.82:
                    reasons.append("titulo_similar")
                    caps.append(CONFIDENCE_PROBABLE)
                else:
                    reasons.append("titulo_dudoso")
                    caps.append(CONFIDENCE_DOUBTFUL)
                if local_year and remote_year:
                    if int(local_year) == int(remote_year):
                        year_points = 15.0
                        reasons.append("ano_coincide")
                    else:
                        year_points = 0.0
                        reasons.append("ano_distinto")
                        caps.append(CONFIDENCE_DOUBTFUL)
                else:
                    year_points = 8.0
                    reasons.append("ano_no_disponible")
                size_info = _size_assessment(
                    file_size, v_size, multipart=_is_multipart_name(v_name))
                if size_info["cap"]:
                    caps.append(size_info["cap"])
                reasons.append(size_info["reason"])
                score = similarity * 65.0 + year_points + size_info["points"]
                if score < 45:
                    continue
                cap = min(caps, key=lambda c: _CONFIDENCE_RANK[c]) if caps else None
                candidate = {
                    "channel_id": ch["id"],
                    "channel_title": ch["title"],
                    "topic_id": None,
                    "topic_name": None,
                    "topic_title": None,
                    "video_name": v_name,
                    "size": v_size,
                    "confidence": _confidence_from_score(score, cap),
                    "confidence_score": int(round(min(score, 100.0))),
                    "confidence_reasons": reasons,
                    "matched_episodes": [],
                    "episode_match_type": None,
                    "title_similarity": round(similarity, 3),
                    "year": remote_year,
                    "size_match": size_info["size_match"],
                    "size_diff_bytes": size_info["size_diff_bytes"],
                    "size_diff_percent": size_info["size_diff_percent"],
                }
                if best_match is None or candidate["confidence_score"] > \
                        best_match["confidence_score"]:
                    best_match = candidate

        if best_match and best_match["confidence"] in (
                CONFIDENCE_EXACT, CONFIDENCE_PROBABLE):
            return True, best_match, None

        # Destino: canal directo con mejor afinidad (películas/cine).
        direct_channels = channels_index.get("direct_channels") or []
        movie_ch = None
        movie_score = 0.0
        for ch in direct_channels:
            affinity = _channel_affinity(
                ch.get("title", ""), ("pelicula", "cine", "movie", "film"))
            penalty = _channel_affinity(ch.get("title", ""), ("serie", "series"))
            score = 70.0 + affinity - penalty
            if movie_ch is None or score > movie_score:
                movie_ch, movie_score = ch, score
        suggestion = {
            "channel_id": movie_ch["id"] if movie_ch
            else channels_index.get("default_channel_id"),
            "channel_title": movie_ch["title"] if movie_ch else "Canal Películas",
            "topic_id": None,
            "topic_name": None,
            "topic_exists": True,
            "suggested_filename": movie_display_name(
                media_info.get("source_name") or movie_title
                or media_info.get("clean_title", "video")),
            "confidence": _confidence_from_score(movie_score) if movie_ch
            else CONFIDENCE_DOUBTFUL,
            "confidence_score": int(movie_score) if movie_ch else 0,
            "confidence_reasons": ["canal_peliculas"] if movie_ch
            else ["sin_canal_peliculas"],
        }
        return False, best_match, suggestion


def audit_local_folder(
    folder_path: str,
    recursive: bool = True,
    telegram_cache: Optional[Dict[str, Any]] = None,
    channels: Optional[List[Dict[str, Any]]] = None,
    sequential_per_season: bool = False,
    progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None
) -> Dict[str, Any]:
    """
    Ejecuta el análisis completo de una carpeta local frente a los canales de Telegram.
    Usa os.scandir() para máximo rendimiento en unidades locales y de red (SMB/NAS).

    Además de ``items``/``summary``, devuelve ``report`` (también en
    ``summary["report"]``) con errores y omisiones del escaneo:
    ``errors`` (permisos/lectura), ``skipped`` con ``reason`` en
    ``SKIP_REASONS`` y contadores exactos ``*_count``/``skipped_by_reason``
    (las listas de detalle se truncan a 1000 entradas, ver ``*_truncated``).
    Los items dudosos quedan ``status="needs_review"`` y no cuentan ni como
    subidos ni como faltantes: ver ``summary.needs_review_files``.
    """
    folder = Path(folder_path).resolve()
    if not folder.is_dir():
        raise FileNotFoundError(f"La ruta '{folder_path}' no es una carpeta válida o no existe.")

    def _check_cancel():
        if cancel_check and cancel_check():
            raise AuditCancelledError("Auditoría cancelada por el usuario.")

    # 1. Construir índice de Telegram (pre-indexando vídeos por tema)
    cache = telegram_cache or {}
    ch_list = channels or []

    channels_index = {
        "forum_channels": [],
        "direct_channels": [],
        "default_channel_id": ch_list[0]["id"] if ch_list else None
    }

    for ch in ch_list:
        cid_str = str(ch["id"])
        c_entry = cache.get(cid_str, {})
        is_forum = bool(ch.get("forum", False) or c_entry.get("forum", False))
        videos_dict = c_entry.get("videos", {})
        item = {
            "id": ch["id"],
            "title": ch.get("title") or c_entry.get("title") or f"Canal {ch['id']}",
            "forum": is_forum,
            "topics": c_entry.get("topics", {}),
            "videos": videos_dict
        }
        if is_forum:
            videos_by_topic: Dict[str, List[Any]] = {}
            for v_item in videos_dict.values():
                videos_by_topic.setdefault(str(_video_parts(v_item)[0]), []).append(v_item)
            item["videos_by_topic"] = videos_by_topic
            channels_index["forum_channels"].append(item)
        else:
            channels_index["direct_channels"].append(item)

    # 2. Recorrer archivos locales con os.scandir() (mínimas llamadas de red)
    found_videos = []
    str_folder = str(folder)
    folders_scanned = 0
    last_emit = 0.0

    report_errors: List[Dict[str, Any]] = []
    report_skipped: List[Dict[str, Any]] = []
    errors_count = 0
    skipped_by_reason: Dict[str, int] = {reason: 0 for reason in SKIP_REASONS}

    def _rel(path: str) -> str:
        rel = os.path.relpath(path, str_folder)
        return folder.name if rel == "." else rel

    def _add_error(path: str, operation: str, exc: BaseException):
        nonlocal errors_count
        errors_count += 1
        if len(report_errors) < _REPORT_ENTRY_LIMIT:
            report_errors.append({
                "path": path,
                "relative_path": _rel(path),
                "name": os.path.basename(path) or folder.name,
                "operation": operation,
                "error": str(exc),
                "error_type": type(exc).__name__,
            })

    def _add_skipped(path: str, name: str, reason: str, detail: str,
                     *, is_dir: bool = False, size: Optional[int] = None):
        skipped_by_reason[reason] = skipped_by_reason.get(reason, 0) + 1
        if len(report_skipped) < _REPORT_ENTRY_LIMIT:
            report_skipped.append({
                "path": path,
                "relative_path": _rel(path),
                "name": name,
                "reason": reason,
                "detail": detail,
                "extension": os.path.splitext(name)[1].lower() if not is_dir else "",
                "size": size,
                "is_dir": is_dir,
            })

    def _emit_scan(rel_dir: str, force: bool = False):
        nonlocal last_emit
        if not progress_cb:
            return
        now = time.monotonic()
        if force or (now - last_emit) >= 0.15:
            last_emit = now
            progress_cb({
                "phase": "scanning",
                "current_folder": rel_dir or folder.name,
                "folders_scanned": folders_scanned,
                "files_found": len(found_videos),
                "files_skipped": sum(skipped_by_reason.values()),
                "errors_count": errors_count,
                "processed": 0,
                "total": 0,
                "percent": 0
            })

    dirs_to_scan = [str_folder]
    while dirs_to_scan:
        _check_cancel()
        current_dir = dirs_to_scan.pop(0)
        folders_scanned += 1
        rel_dir = _rel(current_dir)
        _emit_scan(rel_dir, force=True)

        parent_name = os.path.basename(current_dir)
        grandparent_name = os.path.basename(os.path.dirname(current_dir))
        subdirs = []
        try:
            with os.scandir(current_dir) as it:
                entries = list(it)
        except AuditCancelledError:
            raise
        except Exception as exc:  # permisos, red caída, carpeta borrada...
            _add_error(current_dir, "scandir", exc)
            entries = []

        for entry in entries:
            _check_cancel()
            name = entry.name
            try:
                is_symlink = entry.is_symlink()
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except AuditCancelledError:
                raise
            except Exception as exc:
                _add_error(entry.path, "stat", exc)
                continue

            if name.startswith((".", "~$", "$RECYCLE", "System Volume Information")):
                _add_skipped(entry.path, name, "hidden",
                             "Oculto o del sistema", is_dir=is_dir)
                continue
            if is_symlink:
                _add_skipped(entry.path, name, "symlink",
                             "Enlace simbólico (no se sigue)", is_dir=is_dir)
                continue
            if is_dir:
                if recursive:
                    subdirs.append(entry.path)
                else:
                    _add_skipped(entry.path, name, "non_recursive_folder",
                                 "Subcarpeta no escaneada (sin recursión)",
                                 is_dir=True)
                continue
            if not is_file:
                _add_skipped(entry.path, name, "unsupported_type",
                             "No es un archivo ni una carpeta")
                continue

            ext = os.path.splitext(name)[1].lower()
            if ext in IGNORE_EXTENSIONS:
                _add_skipped(entry.path, name, "ignored_extension",
                             f"Extensión ignorada ({ext})")
                continue
            if ext not in VIDEO_EXTENSIONS:
                _add_skipped(entry.path, name, "non_video_extension",
                             f"Extensión no vídeo ({ext or 'sin extensión'})")
                continue
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except AuditCancelledError:
                raise
            except Exception as exc:
                _add_error(entry.path, "stat", exc)
                continue
            if size < _MIN_VIDEO_SIZE:
                _add_skipped(entry.path, name, "too_small",
                             f"Vídeo demasiado pequeño ({size} bytes)",
                             size=size)
                continue
            media_info = parse_media_filename(name, parent_name, grandparent_name)
            found_videos.append({
                "full_path": entry.path,
                "filename": name,
                "rel_path": os.path.relpath(entry.path, str_folder),
                "size": size,
                "media_info": media_info
            })
            if len(found_videos) % 20 == 0:
                _emit_scan(rel_dir)

        if subdirs:
            subdirs.sort(key=lambda p: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", os.path.basename(p))])
            # Insertar al principio para recorrer carpetas en orden natural (Temporada 1, 2, 3...)
            dirs_to_scan = subdirs + dirs_to_scan

    _check_cancel()

    # 3. Comparar cada archivo con el catálogo de Telegram
    items = []
    already_count = 0
    missing_count = 0
    needs_review_count = 0
    total_bytes = 0
    uploaded_bytes = 0
    missing_bytes = 0
    needs_review_bytes = 0

    # Ordenar por ruta relativa de forma natural
    def _nat_key(item):
        rel = item["rel_path"].replace("\\", "/")
        folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
        return ([int(text) if text.isdigit() else text.lower()
                 for text in re.split(r"(\d+)", folder)],
                episode_sort_key(os.path.basename(rel)))

    found_videos.sort(key=_nat_key)

    is_shin_chan_root = "shin chan" in normalize_for_comparison(folder.name)
    has_subfolders = folders_scanned > 1

    if is_shin_chan_root and has_subfolders:
        # Regla automática para carpetas de Shin chan con subcarpetas por temporada:
        # Cada subcarpeta define la temporada y sus vídeos se numeran 1..N como "Shin chan - <Temp>x<dd>.mp4"
        videos_by_dir: Dict[str, List[Dict[str, Any]]] = {}
        for vid in found_videos:
            parent_dir = os.path.dirname(vid["full_path"])
            videos_by_dir.setdefault(parent_dir, []).append(vid)

        for parent_dir, dir_videos in videos_by_dir.items():
            if os.path.normcase(os.path.abspath(parent_dir)) == os.path.normcase(str_folder):
                continue
            parent_name = os.path.basename(parent_dir)
            m_season = re.search(r"(?:temporada|temp\.?|season|t)\s*(\d+)", parent_name, re.IGNORECASE)
            if not m_season:
                m_season = re.search(r"\b(\d{1,2})\b", parent_name)
            season_num = int(m_season.group(1)) if m_season else (dir_videos[0]["media_info"].get("season") or 1)

            for ep_num, vid in enumerate(dir_videos, 1):
                mi = vid["media_info"]
                mi["is_series"] = True
                mi["series_name"] = "Shin chan"
                mi["season"] = season_num
                mi["episode"] = ep_num
                mi["episodes"] = [ep_num]
                formatted_title = f"Shin chan - {season_num}x{ep_num:02d}"
                mi["clean_title"] = formatted_title
                mi["custom_transformed_name"] = f"{formatted_title}.mp4"
    elif sequential_per_season:
        season_counters: Dict[Tuple[str, int], int] = {}
        for vid in found_videos:
            mi = vid["media_info"]
            if mi.get("is_series") and mi.get("season") is not None:
                series_key = normalize_for_comparison(mi.get("series_name", ""))
                season_num = int(mi["season"])
                group_key = (series_key, season_num)
                ep_num = season_counters.get(group_key, 0) + 1
                season_counters[group_key] = ep_num
                mi["episode"] = ep_num
                mi["episodes"] = [ep_num]
                s_name = mi.get("series_name", "").strip()
                mi["clean_title"] = f"{s_name} {season_num}x{ep_num:02d}" if s_name else f"{season_num}x{ep_num:02d}"

    total_found = len(found_videos)
    series_topic_cache: Dict[Tuple[str, int], Dict[str, Any]] = {}
    last_compare_emit = 0.0

    for idx, vid in enumerate(found_videos, 1):
        _check_cancel()
        if progress_cb:
            now = time.monotonic()
            if idx == 1 or idx == total_found or (now - last_compare_emit) >= 0.15:
                last_compare_emit = now
                progress_cb({
                    "phase": "comparing",
                    "current_folder": os.path.basename(os.path.dirname(vid["full_path"])),
                    "current_file": vid["filename"],
                    "folders_scanned": folders_scanned,
                    "files_found": total_found,
                    "files_skipped": sum(skipped_by_reason.values()),
                    "errors_count": errors_count,
                    "processed": idx,
                    "total": total_found,
                    "percent": int(idx * 100 / total_found) if total_found else 100
                })

        total_bytes += vid["size"]
        exists, tg_info, suggestion = find_telegram_match(
            vid["media_info"],
            vid["size"],
            channels_index,
            series_topic_cache=series_topic_cache
        )

        needs_review = bool(
            not exists and tg_info
            and tg_info.get("confidence") == CONFIDENCE_DOUBTFUL
        )
        if exists:
            status = "already_uploaded"
            already_count += 1
            uploaded_bytes += vid["size"]
            sugg_trans = (tg_info and tg_info.get("video_name")) or vid["filename"]
            top_id = tg_info.get("topic_id") if tg_info else None
            if top_id is not None and str(top_id).isdigit():
                top_id = int(top_id)
            sugg_dest = {
                "category_id": tg_info.get("channel_id") if tg_info else None,
                "category_name": tg_info.get("channel_title") if tg_info else None,
                "topic_id": top_id,
                "topic_name": (tg_info.get("topic_name") or tg_info.get("topic_title")) if tg_info else None
            }
        else:
            # missing o needs_review: destino/transformado de la sugerencia
            status = "needs_review" if needs_review else "missing"
            if needs_review:
                needs_review_count += 1
                needs_review_bytes += vid["size"]
            else:
                missing_count += 1
                missing_bytes += vid["size"]
            sugg_dest = None
            sugg_trans = vid["filename"]
            if suggestion and suggestion.get("channel_id"):
                top_id = suggestion.get("topic_id")
                if top_id is not None and str(top_id).isdigit():
                    top_id = int(top_id)
                sugg_dest = {
                    "category_id": suggestion["channel_id"],
                    "category_name": suggestion.get("channel_title"),
                    "topic_id": top_id,
                    "topic_name": suggestion.get("topic_name")
                }
                sugg_trans = suggestion.get("suggested_filename") or vid["filename"]

        # Confianza del item: la del match si lo hay; si no, la del destino.
        confidence_source = tg_info if tg_info else suggestion
        items.append({
            "id": re.sub(r"[^a-zA-Z0-9_-]", "_", vid["full_path"]),
            "full_path": vid["full_path"],
            "filename": vid["filename"],
            "relative_path": vid["rel_path"],
            "rel_path": vid["rel_path"],
            "size": vid["size"],
            "is_series": vid["media_info"]["is_series"],
            "series_name": vid["media_info"].get("series_name", ""),
            "season": vid["media_info"].get("season"),
            "episode": vid["media_info"].get("episode"),
            "episodes": vid["media_info"].get("episodes", []),
            "year": vid["media_info"].get("year"),
            "clean_title": vid["media_info"].get("clean_title", vid["filename"]),
            "status": status,
            "needs_review": needs_review,
            "confidence": confidence_source.get("confidence") if confidence_source else None,
            "confidence_score": confidence_source.get("confidence_score") if confidence_source else None,
            "confidence_reasons": confidence_source.get("confidence_reasons", []) if confidence_source else [],
            "match_confidence": tg_info.get("confidence") if tg_info else None,
            "suggestion_confidence": suggestion.get("confidence") if suggestion else None,
            "match": tg_info,
            "telegram_info": tg_info,
            "suggested_destination": sugg_dest,
            "transformed_name": sugg_trans,
            "suggestion": suggestion
        })

    skipped_count = sum(skipped_by_reason.values())
    report = {
        "folders_scanned": folders_scanned,
        "recursive": recursive,
        "errors": report_errors,
        "errors_count": errors_count,
        "errors_truncated": errors_count > len(report_errors),
        "skipped": report_skipped,
        "skipped_count": skipped_count,
        "skipped_by_reason": skipped_by_reason,
        "skipped_truncated": skipped_count > len(report_skipped),
    }

    summary = {
        "total_files": len(items),
        "total_size": total_bytes,
        "uploaded_files": already_count,
        "uploaded_size": uploaded_bytes,
        "missing_files": missing_count,
        "missing_size": missing_bytes,
        "needs_review_files": needs_review_count,
        "needs_review_size": needs_review_bytes,
        "folders_scanned": folders_scanned,
        "errors_count": errors_count,
        "skipped_count": skipped_count,
        "skipped_by_reason": skipped_by_reason,
        "report": report,
    }

    return {
        "folder": str(folder),
        "recursive": recursive,
        "summary": summary,
        "report": report,
        "total_files": len(items),
        "already_uploaded_count": already_count,
        "missing_count": missing_count,
        "missing_bytes": missing_bytes,
        "needs_review_count": needs_review_count,
        "needs_review_bytes": needs_review_bytes,
        "items": items
    }
