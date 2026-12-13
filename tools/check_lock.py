"""Comprueba que requirements.lock corresponde al requirements.txt actual.

El lock versionado lleva en su cabecera una linea:
    # televault-requirements-sha256: <hash>
con el SHA-256 de requirements.txt (normalizando saltos de linea a LF para
que el checkout en Windows con CRLF no lo invalide). iniciar.bat usa este
script para decidir si instala desde el lock con hashes o, si el lock esta
desactualizado, desde requirements.txt avisando de que hay que regenerarlo.

Uso:
    python tools/check_lock.py [--requirements RUTA] [--lock RUTA]
    python tools/check_lock.py --stamp   # inserta/actualiza la cabecera

Codigos de salida: 0 = lock al dia, 1 = no hay lock, 2 = lock desactualizado.
"""
import argparse
import hashlib
import re
import sys
from pathlib import Path

HEADER_RE = re.compile(r"^# televault-requirements-sha256: ([0-9a-f]{64})\s*$", re.MULTILINE)


def requirements_hash(path: Path) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(data).hexdigest()


def lock_header_hash(lock_path: Path):
    if not lock_path.exists():
        return None
    match = HEADER_RE.search(lock_path.read_text(encoding="utf-8", errors="replace"))
    return match.group(1) if match else None


def check(requirements_path: Path, lock_path: Path) -> int:
    if not lock_path.exists():
        print("SIN LOCK: no existe requirements.lock")
        return 1
    header = lock_header_hash(lock_path)
    current = requirements_hash(requirements_path)
    if header is None:
        print("LOCK SIN CABECERA: no se puede verificar contra requirements.txt")
        return 2
    if header != current:
        print("LOCK DESACTUALIZADO: requirements.txt cambio desde que se genero el lock")
        return 2
    print("LOCK OK: requirements.lock corresponde a requirements.txt")
    return 0


def stamp(requirements_path: Path, lock_path: Path) -> int:
    if not lock_path.exists():
        print("No existe requirements.lock; generalo primero (ver docs/DESARROLLO.md)")
        return 1
    header_line = f"# televault-requirements-sha256: {requirements_hash(requirements_path)}"
    text = lock_path.read_text(encoding="utf-8")
    if HEADER_RE.search(text):
        text = HEADER_RE.sub(header_line, text, count=1)
    else:
        text = header_line + "\n" + text
    lock_path.write_text(text, encoding="utf-8", newline="\n")
    print(f"Cabecera actualizada en {lock_path}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements", default="requirements.txt")
    parser.add_argument("--lock", default="requirements.lock")
    parser.add_argument("--stamp", action="store_true", help="inserta/actualiza la cabecera del lock")
    args = parser.parse_args(argv)
    req, lock = Path(args.requirements), Path(args.lock)
    if args.stamp:
        return stamp(req, lock)
    return check(req, lock)


if __name__ == "__main__":
    sys.exit(main())
