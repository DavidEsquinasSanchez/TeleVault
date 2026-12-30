"""
Manifiesto multipart de TeleVault (lógica pura, sin FastAPI ni Telethon).

Cada parte de un archivo fragmentado lleva en el caption de Telegram una línea
compacta con su manifiesto:

    [tvmp1:<uuid32hex>:<índice>/<total>:<tamaño_parte>:<sha256_parte>:
           <tamaño_total>:<sha256_total>]

Son ~180 caracteres: cabe de sobra en el límite de caption de Telegram
(1024) junto al nombre y al [orig:...]. El mismo manifiesto se guarda en la
caché local (topics_cache.json) como cuarto elemento de cada vídeo, para no
depender de releer captions al descargar/copiar.

Los fragmentados antiguos no tienen manifiesto: se tratan como "sin
verificar" (compatibilidad de lectura), nunca como verificados.
"""
import hashlib
import os
import re
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

try:
    import sevenzip
except ImportError:  # pragma: no cover - ejecución como paquete
    from backend import sevenzip

CAPTION_LIMIT = 1024
_META_RE = re.compile(
    r"\[tvmp1:([0-9a-f]{32}):(\d+)/(\d+):(\d+):([0-9a-f]{64}):(\d+):([0-9a-f]{64})\]"
)


class MultipartError(ValueError):
    """Conjunto de partes inválido, incompleto, ambiguo o corrupto."""


@dataclass(frozen=True)
class PartMeta:
    file_uuid: str          # hex de 32 caracteres, igual en todas las partes
    index: int              # 1..total
    total: int
    size: int               # tamaño de esta parte
    sha256: str             # hash de esta parte
    total_size: int         # tamaño del archivo completo
    total_sha256: str       # hash del archivo completo

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data) -> "PartMeta":
        if not isinstance(data, dict):
            raise MultipartError("Manifiesto de parte no válido (no es un objeto)")
        try:
            meta = cls(
                file_uuid=str(data["file_uuid"]).lower(),
                index=int(data["index"]),
                total=int(data["total"]),
                size=int(data["size"]),
                sha256=str(data["sha256"]).lower(),
                total_size=int(data["total_size"]),
                total_sha256=str(data["total_sha256"]).lower(),
            )
        except (KeyError, TypeError, ValueError) as e:
            raise MultipartError(f"Manifiesto de parte incompleto o corrupto: {e}") from e
        meta.validate_shape()
        return meta

    def validate_shape(self) -> None:
        if not re.fullmatch(r"[0-9a-f]{32}", self.file_uuid):
            raise MultipartError("Manifiesto de parte con UUID no válido")
        if not re.fullmatch(r"[0-9a-f]{64}", self.sha256) or not re.fullmatch(
                r"[0-9a-f]{64}", self.total_sha256):
            raise MultipartError("Manifiesto de parte con hash no válido")
        if self.total < 1 or not (1 <= self.index <= self.total):
            raise MultipartError(
                f"Manifiesto de parte con índice fuera de rango: {self.index}/{self.total}")
        if self.size < 0 or self.total_size < self.size:
            raise MultipartError("Manifiesto de parte con tamaños incoherentes")

    def encode(self) -> str:
        return (f"[tvmp1:{self.file_uuid}:{self.index}/{self.total}:{self.size}:"
                f"{self.sha256}:{self.total_size}:{self.total_sha256}]")


def parse_caption_meta(text) -> "PartMeta | None":
    """Extrae el manifiesto de un caption; None si es un fragmentado antiguo."""
    if not text:
        return None
    m = _META_RE.search(str(text))
    if not m:
        return None
    meta = PartMeta(
        file_uuid=m.group(1), index=int(m.group(2)), total=int(m.group(3)),
        size=int(m.group(4)), sha256=m.group(5),
        total_size=int(m.group(6)), total_sha256=m.group(7),
    )
    meta.validate_shape()
    return meta


def build_caption(name: str, original_name, meta: "PartMeta | None",
                  limit: int = CAPTION_LIMIT) -> str:
    """
    Caption con nombre, [orig:...] opcional y manifiesto si hay parte.
    Si no cabe, se recorta primero el [orig:...] y después el nombre;
    el manifiesto nunca se recorta.
    """
    meta_line = meta.encode() if meta else ""
    orig_line = f"[orig:{original_name}]" if original_name and original_name != name else ""
    lines = [name]
    if orig_line:
        lines.append(orig_line)
    if meta_line:
        lines.append(meta_line)
    caption = "\n".join(lines)
    if len(caption) <= limit:
        return caption
    if orig_line:
        lines = [name] + ([meta_line] if meta_line else [])
        caption = "\n".join(lines)
        if len(caption) <= limit:
            return caption
    keep = limit - (len(meta_line) + 1 if meta_line else 0)
    if keep < 1:
        raise MultipartError("El manifiesto no cabe en el caption de Telegram")
    return name[:keep] + (f"\n{meta_line}" if meta_line else "")


def hash_file(path, chunk_size: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_range(path, start: int, length: int, chunk_size: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    remaining = length
    with open(path, "rb") as f:
        f.seek(start)
        while remaining > 0:
            chunk = f.read(min(chunk_size, remaining))
            if not chunk:
                raise MultipartError(
                    "El archivo se acortó mientras se calculaba el manifiesto")
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()


def compute_split_manifest(path, part_size: int, file_uuid: str = None) -> list:
    """
    Manifiesto completo de un archivo que se va a fragmentar: una sola pasada
    en streaming calcula el hash total y el de cada parte.
    """
    if part_size <= 0:
        raise MultipartError("Tamaño de parte no válido")
    total_size = os.path.getsize(path)
    total = max(1, -(-total_size // part_size))
    file_uuid = (file_uuid or uuid.uuid4().hex).lower()
    total_hash = hashlib.sha256()
    part_hashes = []
    part_sizes = []
    with open(path, "rb") as f:
        for _ in range(total):
            part_hash = hashlib.sha256()
            remaining = part_size
            read = 0
            while remaining > 0:
                chunk = f.read(min(8 * 1024 * 1024, remaining))
                if not chunk:
                    break
                part_hash.update(chunk)
                total_hash.update(chunk)
                remaining -= len(chunk)
                read += len(chunk)
            part_hashes.append(part_hash.hexdigest())
            part_sizes.append(read)
    if sum(part_sizes) != total_size or os.path.getsize(path) != total_size:
        raise MultipartError("El archivo cambió mientras se calculaba el manifiesto")
    total_sha = total_hash.hexdigest()
    return [
        PartMeta(file_uuid=file_uuid, index=i + 1, total=total,
                 size=part_sizes[i], sha256=part_hashes[i],
                 total_size=total_size, total_sha256=total_sha)
        for i in range(total)
    ]


def compute_archive_manifest(path, layout, volume_bytes, file_uuid: str = None) -> list:
    """
    Manifiesto de los volúmenes de un contenedor 7z, en una sola pasada en
    streaming: SHA-256 de cada volumen y del contenedor completo.
    """
    if volume_bytes <= 0:
        raise MultipartError("Tamaño de volumen no válido")
    total_size = layout.total_size
    total = max(1, -(-total_size // volume_bytes))
    file_uuid = (file_uuid or uuid.uuid4().hex).lower()
    total_hash = hashlib.sha256()
    part_hashes = [hashlib.sha256() for _ in range(total)]
    part_sizes = [0] * total
    index = 0
    consumed = 0
    for block in sevenzip.iter_archive(path, layout):
        total_hash.update(block)
        consumed += len(block)
        pos = 0
        while pos < len(block):
            room = volume_bytes - part_sizes[index]
            take = min(room, len(block) - pos)
            part_hashes[index].update(block[pos:pos + take])
            part_sizes[index] += take
            pos += take
            if part_sizes[index] >= volume_bytes and index < total - 1:
                index += 1
    if consumed != total_size:
        raise MultipartError("El archivo cambió mientras se calculaba el manifiesto")
    if sum(part_sizes) != total_size:
        raise MultipartError("El reparto en volúmenes no cubre el archivo completo")
    total_sha = total_hash.hexdigest()
    return [
        PartMeta(file_uuid=file_uuid, index=i + 1, total=total, size=part_sizes[i],
                 sha256=part_hashes[i].hexdigest(), total_size=total_size,
                 total_sha256=total_sha)
        for i in range(total)
    ]


def validate_part_set(metas) -> list:
    """
    Valida un conjunto completo de manifiestos y lo devuelve ordenado.
    Rechaza mezclados (otro UUID/total/hash), duplicados ambiguos y huecos,
    diciendo qué parte falta o sobra.
    """
    metas = list(metas or [])
    if not metas:
        raise MultipartError("No hay manifiesto multipart: conjunto sin verificar")
    for meta in metas:
        meta.validate_shape()
    first = metas[0]
    for meta in metas[1:]:
        if (meta.file_uuid != first.file_uuid or meta.total != first.total
                or meta.total_size != first.total_size
                or meta.total_sha256 != first.total_sha256):
            raise MultipartError(
                "Partes de archivos distintos mezcladas en el mismo conjunto "
                f"(parte {meta.index} no pertenece al archivo {first.file_uuid[:8]}…)")
    by_index = {}
    for meta in metas:
        if meta.index in by_index:
            raise MultipartError(
                f"Parte {meta.index}/{first.total} duplicada: conjunto ambiguo, "
                "no se puede saber cuál es la buena")
        by_index[meta.index] = meta
    missing = [i for i in range(1, first.total + 1) if i not in by_index]
    if missing:
        raise MultipartError(
            f"Falta(n) la(s) parte(s) {', '.join(map(str, missing))} de {first.total}: "
            "descarga/copia cancelada para no producir un archivo corrupto")
    ordered = [by_index[i] for i in range(1, first.total + 1)]
    if sum(m.size for m in ordered) != first.total_size:
        raise MultipartError(
            "La suma de tamaños de las partes no coincide con el tamaño total "
            f"({sum(m.size for m in ordered)} != {first.total_size})")
    return ordered


def verify_part_file(path, meta: PartMeta) -> None:
    """Comprueba tamaño y SHA-256 de una parte ya en disco."""
    actual_size = os.path.getsize(path)
    if actual_size != meta.size:
        raise MultipartError(
            f"Parte {meta.index}/{meta.total} con tamaño incorrecto: "
            f"{actual_size} bytes, esperados {meta.size}")
    actual_hash = hash_file(path)
    if actual_hash != meta.sha256:
        raise MultipartError(
            f"Parte {meta.index}/{meta.total} corrupta: el SHA-256 no coincide "
            "con el manifiesto")


def join_parts(part_paths, metas, out_path) -> None:
    """
    Une partes verificando cada una y el archivo completo. Si algo falla,
    borra la salida parcial y lanza MultipartError diciendo qué parte es.
    """
    ordered = validate_part_set(metas)
    if len(part_paths) != len(ordered):
        raise MultipartError(
            f"Se esperaban {len(ordered)} archivos de parte y hay {len(part_paths)}")
    # part_paths debe venir en el mismo orden que metas; se reordena por índice
    pairs = sorted(zip(metas, part_paths), key=lambda p: p[0].index)
    out_path = Path(out_path)
    total_hash = hashlib.sha256()
    written = 0
    try:
        with open(out_path, "wb") as out:
            for meta, part_path in pairs:
                verify_part_file(part_path, meta)
                with open(part_path, "rb") as f_in:
                    for chunk in iter(lambda: f_in.read(8 * 1024 * 1024), b""):
                        out.write(chunk)
                        total_hash.update(chunk)
                        written += len(chunk)
        if written != ordered[0].total_size or total_hash.hexdigest() != ordered[0].total_sha256:
            raise MultipartError(
                "El archivo unido no coincide con el SHA-256 total del manifiesto")
    except BaseException:
        try:
            out_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise
