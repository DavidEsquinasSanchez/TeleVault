"""Contenedor 7z en modo guardar para archivos grandes (sin comprimir).

Telegram no admite archivos de más de ~2 GB, así que TeleVault parte las
películas grandes. Hasta la v3.18.1 las partes eran un corte crudo de bytes
(``Peli.mkv.001``): ningún reproductor sabe que existen las demás, y algunos
clientes (TeveFlipe) solo reproducen conjuntos que se declaran como volúmenes
de un archivo comprimido.

Aquí se genera un ``.7z`` en modo guardar (codificador *Copy*, sin comprimir)
con un único archivo dentro, que es justo lo que produce 7-Zip con «Sin
compresión», y se parte en volúmenes ``Peli.7z.001``, ``.002``…

Los volúmenes de 7-Zip son un corte de bytes del ``.7z`` completo (verificado:
concatenarlos devuelve el mismo SHA-256), así que no hace falta escribir el
archivo entero en disco: se compone al vuelo con tres tramos: cabecera (32
bytes), los bytes del archivo original y la cabecera final (la del índice).

Formato (7zFormat.txt): cabecera de firma de 32 bytes, datos empaquetados y
cabecera «next» al final. Con un solo archivo y codificador Copy los datos
empiezan justo en el byte 32 y ocupan exactamente el tamaño del archivo.
"""
import binascii
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"7z\xbc\xaf\x27\x1c"
SIGNATURE_HEADER_SIZE = 32
CHUNK = 8 * 1024 * 1024


class SevenZipError(ValueError):
    """Contenedor 7z no válido, comprimido o con más de un archivo."""


def encode_uint64(value: int) -> bytes:
    """Codifica un entero con el formato REAL_UINT64 de 7z."""
    if value < 0:
        raise SevenZipError("Número negativo en la cabecera 7z")
    for extra in range(0, 8):
        if value < (1 << (8 * extra + (7 - extra))):
            first = (((0xFF << (8 - extra)) & 0xFF) | (value >> (8 * extra))) & 0xFF
            if extra == 0:
                return bytes([first])
            return bytes([first]) + (value & ((1 << (8 * extra)) - 1)).to_bytes(extra, "little")
    return b"\xff" + value.to_bytes(8, "little")


def _decode_uint64(data: bytes, pos: int):
    """Lee un REAL_UINT64 (bytes bajos primero) y devuelve (valor, nueva_posición)."""
    if pos >= len(data):
        raise SevenZipError("Cabecera 7z truncada")
    first = data[pos]
    pos += 1
    mask = 0x80
    value = 0
    for index in range(8):
        if not (first & mask):
            value |= (first & (mask - 1)) << (8 * index)
            return value, pos
        if pos >= len(data):
            raise SevenZipError("Cabecera 7z truncada")
        value |= data[pos] << (8 * index)
        pos += 1
        mask >>= 1
    return value, pos


def _streams_info(pack_size: int, crc32_value: int) -> bytes:
    """MainStreamsInfo de un archivo único en modo guardar."""
    out = bytearray()
    out += b"\x06"                       # kPackInfo
    out += encode_uint64(0)              # PackPos
    out += encode_uint64(1)              # NumPackStreams
    out += b"\x09" + encode_uint64(pack_size)   # kSize
    out += b"\x00"                       # kEnd PackInfo
    out += b"\x07"                       # kUnPackInfo
    out += b"\x0b" + encode_uint64(1) + b"\x00"  # kFolder, NumFolders, External
    out += encode_uint64(1)              # NumCoders
    out += b"\x01\x00"                   # flags (idSize=1), id 0x00 = Copy (sin comprimir)
    out += b"\x0c" + encode_uint64(pack_size)   # kCodersUnPackSize
    out += b"\x00"                       # kEnd UnPackInfo
    out += b"\x08"                       # kSubStreamsInfo
    out += b"\x0a\x01" + crc32_value.to_bytes(4, "little")  # kCRC, AllAreDefined, CRC32
    out += b"\x00"                       # kEnd SubStreamsInfo
    out += b"\x00"                       # kEnd StreamsInfo
    return bytes(out)


def _files_info(inner_name: str) -> bytes:
    """FilesInfo con un único nombre de archivo en UTF-16LE."""
    encoded = inner_name.encode("utf-16-le") + b"\x00\x00"
    out = bytearray()
    out += b"\x05"                       # kFilesInfo
    out += encode_uint64(1)              # NumFiles
    out += b"\x11"                       # kName
    out += encode_uint64(len(encoded) + 1)   # tamaño de la propiedad (incluye External)
    out += b"\x00"                       # External = 0
    out += encoded
    out += b"\x00"                       # kEnd FilesInfo
    return bytes(out)


def build_next_header(inner_name: str, pack_size: int, crc32_value: int) -> bytes:
    """Cabecera final (índice) del archivo 7z."""
    return (b"\x01" + b"\x04" + _streams_info(pack_size, crc32_value)
            + _files_info(inner_name) + b"\x00")


@dataclass(frozen=True)
class Layout:
    """Disposición del .7z: cabecera inicial, datos del archivo y cabecera final."""
    inner_name: str
    data_size: int
    crc32: int
    next_header: bytes

    @property
    def total_size(self) -> int:
        return SIGNATURE_HEADER_SIZE + self.data_size + len(self.next_header)

    def signature_header(self) -> bytes:
        next_header_crc = binascii.crc32(self.next_header) & 0xFFFFFFFF
        start = (struct.pack("<Q", self.data_size)
                 + struct.pack("<Q", len(self.next_header))
                 + struct.pack("<I", next_header_crc))
        return (MAGIC + bytes([0, 4])
                + struct.pack("<I", binascii.crc32(start) & 0xFFFFFFFF)
                + start)


def next_header_size(inner_name: str) -> int:
    """Tamaño de la cabecera final para un nombre dado (para planificar volúmenes)."""
    return len(build_next_header(inner_name, 0, 0))


def plan_layout(file_size: int, inner_name: str, crc32_value: int = 0) -> Layout:
    """Disposición del archivo para un tamaño y un nombre interior dados."""
    return Layout(inner_name=inner_name, data_size=int(file_size),
                  crc32=int(crc32_value),
                  next_header=build_next_header(inner_name, int(file_size), int(crc32_value)))


def build_layout(file_size: int, inner_name: str, crc32_value: int) -> Layout:
    return plan_layout(file_size, inner_name, crc32_value)


def iter_archive(path, layout: Layout, chunk: int = CHUNK):
    """Recorre el .7z virtual: cabecera, archivo original y cabecera final."""
    yield layout.signature_header()
    remaining = layout.data_size
    with open(path, "rb") as f:
        while remaining > 0:
            block = f.read(min(chunk, remaining))
            if not block:
                raise SevenZipError("El archivo original se acortó durante la lectura")
            remaining -= len(block)
            yield block
    yield layout.next_header


def copy_range(path, layout: Layout, start: int, length: int, out_path,
               cancel_check=None) -> None:
    """Escribe en ``out_path`` el tramo [start, start+length) del .7z virtual."""
    total = layout.total_size
    if start < 0 or length < 0 or start + length > total:
        raise SevenZipError(
            f"Tramo fuera del archivo 7z ({start}+{length} > {total})")
    header = layout.signature_header()
    remaining = int(length)
    pos = int(start)
    out = open(out_path, "wb")
    try:
        # Tramo de la cabecera inicial
        if pos < len(header) and remaining > 0:
            take = min(len(header) - pos, remaining)
            out.write(header[pos:pos + take])
            pos += take
            remaining -= take
        # Tramo de los datos del archivo original
        if remaining > 0 and pos < SIGNATURE_HEADER_SIZE + layout.data_size:
            file_start = pos - SIGNATURE_HEADER_SIZE
            file_take = min(remaining, layout.data_size - file_start)
            with open(path, "rb") as f:
                f.seek(file_start)
                left = file_take
                while left > 0:
                    if cancel_check is not None and cancel_check():
                        raise InterruptedError("Copia del volumen cancelada")
                    block = f.read(min(CHUNK, left))
                    if not block:
                        raise SevenZipError("El archivo original se acortó durante la lectura")
                    out.write(block)
                    left -= len(block)
            pos += file_take
            remaining -= file_take
        # Tramo de la cabecera final
        if remaining > 0:
            offset = pos - SIGNATURE_HEADER_SIZE - layout.data_size
            take = min(remaining, len(layout.next_header) - offset)
            out.write(layout.next_header[offset:offset + take])
            remaining -= take
    finally:
        out.close()
    if remaining != 0:
        raise SevenZipError("No se pudo completar el tramo solicitado del archivo 7z")


def crc32_file(path, chunk: int = CHUNK) -> int:
    """CRC32 de un archivo completo (rápido, sin cargarlo en memoria)."""
    value = 0
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            value = binascii.crc32(block, value)
    return value & 0xFFFFFFFF


def is_sevenzip(path) -> bool:
    """Comprueba la firma 7z de un archivo."""
    try:
        with open(path, "rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def read_archive_info(path) -> dict:
    """
    Lee la cabecera de un 7z en modo guardar con un solo archivo.

    Devuelve {"name", "size", "data_offset", "crc32"}. Lanza SevenZipError si el
    archivo no es un 7z, está comprimido o contiene más de un elemento.
    """
    path = Path(path)
    size_on_disk = path.stat().st_size
    with open(path, "rb") as f:
        head = f.read(SIGNATURE_HEADER_SIZE)
        if len(head) < SIGNATURE_HEADER_SIZE or head[:len(MAGIC)] != MAGIC:
            raise SevenZipError("El archivo no es un 7z válido")
        next_offset, next_size, next_crc = struct.unpack("<QQI", head[12:32])
        if next_offset + next_size > size_on_disk:
            raise SevenZipError("Cabecera 7z fuera del archivo (archivo incompleto)")
        f.seek(SIGNATURE_HEADER_SIZE + next_offset)
        header = f.read(next_size)
    if len(header) != next_size:
        raise SevenZipError("Cabecera 7z truncada")
    if (binascii.crc32(header) & 0xFFFFFFFF) != next_crc:
        raise SevenZipError("La cabecera 7z no supera su CRC")

    pos = 0
    if not header or header[pos] != 0x01:
        raise SevenZipError("Cabecera 7z desconocida")
    pos += 1

    pack_size = None
    crc32_value = None
    inner_name = None
    while pos < len(header):
        prop = header[pos]
        pos += 1
        if prop == 0x00:                 # kEnd
            break
        if prop == 0x04:                 # kMainStreamsInfo
            while pos < len(header):
                sub = header[pos]
                pos += 1
                if sub == 0x00:
                    break
                if sub == 0x06:          # kPackInfo
                    _, pos = _decode_uint64(header, pos)      # PackPos
                    num_streams, pos = _decode_uint64(header, pos)
                    while pos < len(header):
                        item = header[pos]
                        pos += 1
                        if item == 0x00:
                            break
                        if item == 0x09:  # kSize
                            for _ in range(num_streams):
                                pack_size, pos = _decode_uint64(header, pos)
                        elif item == 0x0A:  # kCRC
                            pos = _skip_crc(header, pos, num_streams)
                        else:
                            raise SevenZipError("Propiedad 7z no soportada (PackInfo)")
                elif sub == 0x07:        # kUnPackInfo
                    num_folders, external = 0, 0
                    coders = []
                    while pos < len(header):
                        item = header[pos]
                        pos += 1
                        if item == 0x00:
                            break
                        if item == 0x0B:  # kFolder
                            num_folders, pos = _decode_uint64(header, pos)
                            external = header[pos]
                            pos += 1
                            if external:
                                raise SevenZipError("Cabecera 7z con carpetas externas no soportada")
                            for _ in range(num_folders):
                                num_coders, pos = _decode_uint64(header, pos)
                                folder_ids = []
                                for _ in range(num_coders):
                                    flags = header[pos]
                                    pos += 1
                                    id_size = flags & 0x0F
                                    coder_id = header[pos:pos + id_size]
                                    pos += id_size
                                    if flags & 0x10:
                                        _, pos = _decode_uint64(header, pos)   # in streams
                                        _, pos = _decode_uint64(header, pos)   # out streams
                                    if flags & 0x20:
                                        props_size, pos = _decode_uint64(header, pos)
                                        pos += props_size
                                    folder_ids.append(coder_id)
                                coders.append(folder_ids)
                        elif item == 0x0C:  # kCodersUnPackSize
                            sizes = []
                            for folder_ids in coders:
                                for _ in folder_ids:
                                    value, pos = _decode_uint64(header, pos)
                                    sizes.append(value)
                        else:
                            raise SevenZipError("Propiedad 7z no soportada (UnPackInfo)")
                    if len(coders) != 1 or len(coders[0]) != 1:
                        raise SevenZipError("El 7z tiene más de un bloque de datos: no se puede extraer")
                    if coders[0][0] != b"\x00":
                        raise SevenZipError("El 7z está comprimido: no se puede extraer al vuelo")
                elif sub == 0x08:        # kSubStreamsInfo
                    num_unpack = 1
                    while pos < len(header):
                        item = header[pos]
                        pos += 1
                        if item == 0x00:
                            break
                        if item == 0x0D:  # kNumUnPackStream
                            num_unpack, pos = _decode_uint64(header, pos)
                        elif item == 0x09:  # kSize
                            for _ in range(max(0, num_unpack - 1)):
                                _, pos = _decode_uint64(header, pos)
                        elif item == 0x0A:  # kCRC
                            defined = header[pos]
                            pos += 1
                            if defined & 1:
                                crc32_value = struct.unpack("<I", header[pos:pos + 4])[0]
                            pos += 4
                        else:
                            raise SevenZipError("Propiedad 7z no soportada (SubStreamsInfo)")
                else:
                    raise SevenZipError("Propiedad 7z no soportada (StreamsInfo)")
        elif prop == 0x05:               # kFilesInfo
            num_files, pos = _decode_uint64(header, pos)
            if num_files != 1:
                raise SevenZipError(
                    f"El 7z contiene {num_files} archivos: solo se admite uno")
            while pos < len(header):
                item = header[pos]
                pos += 1
                if item == 0x00:
                    break
                prop_size, pos = _decode_uint64(header, pos)
                if item == 0x11:         # kName
                    external = header[pos]
                    pos += 1
                    if external:
                        raise SevenZipError("Nombres externos en el 7z no soportados")
                    raw = header[pos:pos + prop_size - 1]
                    inner_name = raw.decode("utf-16-le", "replace").rstrip("\x00")
                pos += prop_size - (1 if item == 0x11 else 0)
        else:
            raise SevenZipError("Propiedad 7z no soportada (cabecera)")

    if pack_size is None:
        raise SevenZipError("El 7z no declara el tamaño de los datos")
    if inner_name is None:
        raise SevenZipError("El 7z no declara el nombre del archivo")
    return {
        "name": inner_name,
        "size": pack_size,
        "data_offset": SIGNATURE_HEADER_SIZE,
        "crc32": crc32_value,
    }


def _skip_crc(header: bytes, pos: int, count: int) -> int:
    """Salta una lista de CRC (todas definidas) y devuelve la posición."""
    defined = header[pos]
    pos += 1
    for _ in range(count):
        pos += 4
    return pos


def extract_single(src_path, out_path) -> dict:
    """
    Extrae el único archivo de un 7z en modo guardar, verificando su CRC32.

    Devuelve {"name", "size"}. Si algo no cuadra lanza SevenZipError y no deja
    el archivo de salida a medias.
    """
    info = read_archive_info(src_path)
    out_path = Path(out_path)
    crc = 0
    written = 0
    try:
        with open(src_path, "rb") as f_in, open(out_path, "wb") as f_out:
            f_in.seek(info["data_offset"])
            remaining = info["size"]
            while remaining > 0:
                block = f_in.read(min(CHUNK, remaining))
                if not block:
                    raise SevenZipError("El 7z se cortó antes de terminar los datos")
                f_out.write(block)
                crc = binascii.crc32(block, crc)
                written += len(block)
                remaining -= len(block)
        if written != info["size"]:
            raise SevenZipError("El tamaño extraído no coincide con la cabecera 7z")
        if info["crc32"] is not None and (crc & 0xFFFFFFFF) != info["crc32"]:
            raise SevenZipError("El CRC32 del archivo extraído no coincide")
    except BaseException:
        try:
            out_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    return {"name": info["name"], "size": info["size"]}
