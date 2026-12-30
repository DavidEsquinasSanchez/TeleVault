"""Planificación del fraccionado en volúmenes 7z (modo guardar).

Un archivo que supera el límite de Telegram se convierte en un ``.7z`` sin
comprimir y se parte en volúmenes ``Peli.7z.001``, ``Peli.7z.002``… así lo
detectan los reproductores que admiten conjuntos multiparte (TeveFlipe) y
sigue siendo verificable con el manifiesto SHA-256 de siempre.

Los volúmenes son un corte de bytes del ``.7z`` completo, así que el tamaño
del contenedor es siempre ``32 + tamaño del archivo + cabecera final``. La
cabecera final depende solo del nombre interior, por eso el número de
volúmenes se puede calcular al seleccionar el archivo (antes de conocer el
nombre definitivo) usando un nombre de holgura máxima: nunca se planifican
menos volúmenes de los necesarios.
"""
import math
import os
import re
import uuid

try:
    import sevenzip
except ImportError:  # pragma: no cover - ejecución como paquete
    from backend import sevenzip

# Volumen de 1900 MiB: por debajo del umbral de 1950 MiB con margen suficiente
# para que Telegram no rechace el mensaje y para no volver a fraccionar la parte.
VOLUME_BYTES = 1900 * 1024 * 1024

# Nombre de holgura para planificar (sanitize_filename recorta a 200 caracteres).
PLAN_INNER_NAME = ("x" * 200) + ".mkv"

_VOLUME_RE = re.compile(r"^(?P<base>.*)\.7z\.(?P<index>\d{3,4})$", re.IGNORECASE)


def is_volume_name(name: str) -> bool:
    """¿El nombre es un volumen 7z (``Peli.7z.001``)?"""
    return bool(_VOLUME_RE.match(str(name or "").strip()))


def volume_base(name: str):
    """Devuelve la base de un volumen 7z (``Peli.7z.001`` -> ``Peli``) o None."""
    m = _VOLUME_RE.match(str(name or "").strip())
    return m.group("base") if m else None


def inner_name_for(part_name: str, extension: str = ".mkv") -> str:
    """Nombre del archivo dentro del contenedor a partir del nombre del volumen."""
    base = volume_base(part_name)
    if base is None:
        base = os.path.splitext(str(part_name or "video"))[0]
    if not base:
        base = "video"
    extension = extension if str(extension).startswith(".") else f".{extension}"
    return f"{base}{extension}"


def planned_archive_size(file_size: int) -> int:
    """Tamaño máximo del contenedor para un archivo de tamaño dado."""
    return (int(file_size) + sevenzip.SIGNATURE_HEADER_SIZE
            + sevenzip.next_header_size(PLAN_INNER_NAME))


def plan_parts(file_size: int, volume_bytes: int = VOLUME_BYTES) -> dict:
    """
    Plan de volúmenes para un archivo: número, tramos estimados y tamaño del
    contenedor. Los tramos son estimaciones (el tamaño real depende del nombre
    interior); en la subida se recalculan con la disposición definitiva.
    """
    archive_size = planned_archive_size(file_size)
    total = max(1, math.ceil(archive_size / volume_bytes))
    starts, sizes = [], []
    for index in range(total):
        start = index * volume_bytes
        starts.append(start)
        sizes.append(min(volume_bytes, max(0, archive_size - start)))
    return {
        "parts": total,
        "starts": starts,
        "sizes": sizes,
        "archive_size": archive_size,
        "volume_bytes": volume_bytes,
    }


def parts_for_layout(layout, volume_bytes: int = VOLUME_BYTES):
    """Tramos reales del contenedor: [(índice, inicio, longitud), …]."""
    total = max(1, math.ceil(layout.total_size / volume_bytes))
    bounds = []
    for index in range(total):
        start = index * volume_bytes
        length = min(volume_bytes, layout.total_size - start)
        bounds.append((index + 1, start, length))
    return bounds


def build_parts(file_path: str, filename: str, size: int, name_no_ext: str,
                group_key: str = None, volume_bytes: int = VOLUME_BYTES):
    """
    Entradas de un archivo fraccionado en volúmenes 7z.

    Devuelve una lista de {"part_id", "info", "ui"}: ``info`` es lo que se
    guarda en ``selected_files`` y ``ui`` lo que ve el frontend. Los tramos son
    estimaciones; la subida los recalcula con la disposición real del
    contenedor.
    """
    plan = plan_parts(size, volume_bytes)
    group_key = group_key or uuid.uuid4().hex
    parts = []
    for index in range(1, plan["parts"] + 1):
        part_id = uuid.uuid4().hex
        start = plan["starts"][index - 1]
        length = plan["sizes"][index - 1]
        parts.append({
            "part_id": part_id,
            "info": {
                "group_key": group_key,
                "path": file_path,
                "name": filename,
                "size": length,
                "is_part": True,
                "archive": True,
                "part_index": index,
                "total_parts": plan["parts"],
                "start_byte": start,
                "length_bytes": length,
                "source_size": int(size),
            },
            "ui": {
                "id": part_id,
                "name": filename,
                "size": length,
                "totalFileSize": size,
                "isPart": True,
                "partIndex": index,
                "totalParts": plan["parts"],
                "originalBase": name_no_ext,
            },
        })
    return parts
