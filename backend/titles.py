"""Limpieza del nombre de una película para subirla a Telegram.

De un nombre de release (``Encanto.(Jared.Bush,2021).(Spanish.English.Subs).
WEBDL.1080p.x264-AC3.(filibusteros.com).mp4``) saca ``Encanto (2021)``:
título y, como mucho, el año entre paréntesis si venía en el nombre original.

La misma lógica está en ``js/titles.js`` (la cola de subidas calcula allí los
nombres); ``tests/test_fase16_nombres.py`` comprueba con Node que las dos
versiones dan exactamente el mismo resultado.

Reglas:
- Se quitan dominios y grupos de release, corchetes, tags de calidad, fuente,
  códec, audio, idioma y edición.
- Los paréntesis que solo llevan ficha técnica o el año se descartan; los que
  son parte del título se conservan.
- Se conservan las marcas de versión ``(V.E.)``, ``(V.O.)``, ``(V.O.S.)`` y
  ``(V.O.S.E.)``, que David usa para distinguir versiones.
- El año es el último número de cuatro cifras con forma de año de estreno; si
  ese número es el propio título (1917, 2012) o es futuro (Blade Runner 2049),
  se queda como parte del título.
- Sin año en el nombre, no se inventa: el nombre sale sin paréntesis.
"""
import os
import re

ANIO_MAX = 2027          # por encima de esto el número no es año de estreno
ANIO_MIN = 1900

TLD = r"(?:com|org|net|tv|cc|me|info|es|io|to|ws|biz|link|site|xyz|nz|se|li|am)"
GRUPO_DOMINIO = re.compile(r"(^|[\s(\[])[\w-]+\.(?:%s)(?=$|[\s)\].,])" % TLD, re.I)

RESOLUCION = r"(?:2160p|1080p|1080i|720p|576p|480p|4k|uhd|hdr10\+?|hdr|dv|dolby\.?vision|sdr)"
FUENTE = (r"(?:web[-. ]?dl|webrip|web|bluray|blu[-. ]?ray|bdrip|brrip|bdremux|remux|dvdrip|"
          r"dvdscr|dvd|hdtv|hdrip|pdtv|camrip|cam|telesync|ts|tc|scr|screener|vhsrip)")
CODEC = r"(?:x264|x265|h\.?264|h\.?265|hevc|avc|xvid|divx|av1|vp9|10bit|8bit|hi10p)"
AUDIO = (r"(?:ac3|eac3|aac|dts(?:[-. ]?hd)?|truehd|atmos|ddp?[0-9.]*|flac|mp3|opus)")
IDIOMA = (r"(?:spanish|english|ingles|inglés|castellano|latino|español|espanol|dual|vose|vosi|"
          r"vo|ve|v\.o\.|v\.e\.|subs?|subtitulad[oa]s?|subtitles?|multi|lat|latin|"
          r"es|esp|eng|ita|fra|ger|jap|kor|chi|rus|por|forzados?|forced)")
EXTRA = (r"(?:proper|repack|internal|extended|unrated|remastered|director'?s\.?cut|imax|"
         r"criterion|limited|complete|fullbluray|completa|microhd|v2|v3|dubbed|"
         r"reencoded|hqrip)")

JUNK_TOKEN = re.compile(
    r"^(?:%s|%s|%s|%s|%s|%s)$" % (RESOLUCION, FUENTE, CODEC, AUDIO, IDIOMA, EXTRA), re.I)
ANIO = re.compile(r"\b(19\d{2}|20[0-4]\d)\b")
CANALES = re.compile(r"\b[257][.\s][01]\b")
COMPUESTOS = re.compile(
    r"\b(?:ddp?|ac3|eac3|aac|dts(?:[-. ]?hd)?|truehd|atmos|mp3)[\s._-]*[257][.\s]?[01]\b"
    r"|\b(?:x264|x265|h\.?264|h\.?265|hevc|avc|xvid)[-.]([A-Za-z0-9]{2,12})\b",
    re.I)
# (V.E.), (V.O.), (V.O.S.), (V.O.S.E.) y sus variantes sin puntos
VERSION_TAG = re.compile(r"\(\s*(v\.?\s?[eo]\.?(?:\s?s\.?)?(?:\s?e\.?)?)\s*\)", re.I)
VERSION_CANONICA = {"ve": "(V.E.)", "vo": "(V.O.)", "vos": "(V.O.S.)",
                    "vose": "(V.O.S.E.)"}
MARCA = "\x01"
SEPARADOR = re.compile(r"^[-–—]$")
EXT_VIDEO = re.compile(r"\.(?:mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|m2ts|mpg|mpeg|ogv)$", re.I)


def _es_basura(token: str) -> bool:
    if SEPARADOR.match(token):
        return False
    t = token.strip("-–—.,()[]")
    if not t:
        return True
    if JUNK_TOKEN.match(t):
        return True
    partes = [p for p in re.split(r"[-–—]", t) if p]
    return bool(partes) and all(JUNK_TOKEN.match(p) for p in partes)


def _limpiar_grupo(contenido: str):
    """Devuelve (texto_que_se_queda, año_detectado) de un grupo entre paréntesis."""
    tokens = [t for t in re.split(r"[\s,]+", contenido) if t]
    if not tokens:
        return "", None
    if all(len(t) <= 2 and t.isupper() for t in tokens):
        return "", None          # siglas sueltas tipo (V E) ya tratadas aparte
    anio = None
    quedan = []
    for token in tokens:
        m = ANIO.fullmatch(token.strip("()"))
        if m and ANIO_MIN <= int(m.group(1)) <= ANIO_MAX:
            anio = m.group(1)
            continue
        if _es_basura(token):
            continue
        quedan.append(token)
    if not quedan or anio:
        # grupo solo de basura, o ficha técnica con año: se descarta entero
        return "", anio
    return "(" + " ".join(quedan) + ")", anio


def movie_title(nombre: str) -> str:
    """Título limpio de una película: ``Título`` o ``Título (Año)``."""
    base = str(nombre or "").strip()
    base = os.path.basename(base)
    if EXT_VIDEO.search(base):
        base = base[:EXT_VIDEO.search(base).start()]

    versiones = []

    def _guardar_version(m):
        letras = re.sub(r"[.\s]", "", m.group(1)).lower()
        canonica = VERSION_CANONICA.get(letras)
        if not canonica:
            return m.group(0)
        versiones.append(canonica)
        return f" {MARCA} "

    texto = VERSION_TAG.sub(_guardar_version, base)

    # 1) Dominios/grupos con extensión web, 2) corchetes, 3) separadores
    texto = GRUPO_DOMINIO.sub(r"\1", texto)
    texto = re.sub(r"\[[^\]]*\]", " ", texto)
    texto = re.sub(r"[._]+", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    # 4) tags compuestos (DDP5.1, AC3 5.1, x264-GRUPO) y canales sueltos
    texto = CANALES.sub(" ", texto)
    texto = COMPUESTOS.sub(" ", texto)

    # 5) grupos entre paréntesis
    anio = [None]

    def _grupo(m):
        queda, a = _limpiar_grupo(m.group(1))
        if a and not anio[0]:
            anio[0] = a
        return f" {queda} " if queda else " "
    texto = re.sub(r"\(([^()]*)\)", _grupo, texto)

    # 6) año suelto (el último con forma de año de estreno)
    sueltos = [m for m in ANIO.finditer(texto)
               if ANIO_MIN <= int(m.group(1)) <= ANIO_MAX]
    if sueltos and not anio[0]:
        ultimo = sueltos[-1]
        resto = (texto[:ultimo.start()] + " " + texto[ultimo.end():]).strip(" -–—.,")
        if resto:                # si el año era todo el título (1917), se queda
            anio[0] = ultimo.group(1)
            texto = resto

    # 7) tags sueltos y grupos de release pegados a ellos
    tokens = [t for t in re.split(r"\s+", texto) if t]
    limpios = []
    basura_previa = False
    for token in tokens:
        if MARCA in token:
            basura_previa = False      # marca de versión: se recompone al final
            continue
        if _es_basura(token):
            basura_previa = True
            continue
        partes = [x for x in re.split(r"[-–—]", token) if x]
        if len(partes) > 1 and _es_basura(partes[0]) and \
                re.fullmatch(r"[A-Z0-9]{2,12}", partes[-1]):
            basura_previa = False
            continue
        if basura_previa and re.fullmatch(r"-?[A-Z0-9]{2,12}", token):
            basura_previa = False      # grupo de release tras un tag
            continue
        limpios.append(token)
        basura_previa = False
    texto = " ".join(limpios)

    # 8) separadores: los guiones dentro de una palabra se respetan
    texto = re.sub(r"(?<=\w)[-–—](?=\w)", "\x00", texto)
    texto = re.sub(r"\s*[-–—]\s*", " - ", texto)
    texto = re.sub(r"(?:\s*-\s*)+", " - ", texto)
    texto = texto.replace("\x00", "-")
    texto = re.sub(r"\s+", " ", texto).strip(" -–—.,")

    if not texto and anio[0]:
        texto, anio[0] = anio[0], None      # 1917, 2012: el número era el título

    titulo = f"{texto} ({anio[0]})" if anio[0] else texto
    if versiones:
        titulo = f"{titulo} {' '.join(versiones)}"
    return re.sub(r"\s+", " ", titulo).strip()


def movie_display_name(nombre: str, extension: str = ".mkv") -> str:
    """Nombre final de una película: ``Título (Año).mkv``."""
    titulo = movie_title(nombre)
    return f"{titulo}{extension}"
