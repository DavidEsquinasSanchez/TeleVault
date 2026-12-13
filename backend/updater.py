"""
TeleVault Updater Module (Fase 2, v3.7.2): actualizador firmado y transaccional.

Modelo de confianza:
- El repositorio está fijado en el código y las URL de descarga se construyen
  internamente; el cliente solo puede pedir "actualizar", nunca aporta una
  URL ni un tag arbitrario.
- Cada release de GitHub publica tres assets: ``TeleVault-vX.Y.Z.zip``,
  ``manifest.json`` y ``manifest.json.sig``. El manifiesto contiene versión,
  tag, nombre del zip, SHA-256 y tamaño. La firma es Ed25519 sobre los bytes
  exactos de ``manifest.json`` y se verifica con la clave pública instalada en
  ``backend/release_public_key.pem``.
- Si no hay clave pública instalada, la instalación automática queda bloqueada
  (la comprobación de nuevas versiones sigue funcionando).
- Solo se instalan versiones semver estrictamente superiores a la instalada:
  nada de downgrades ni de prereleases (salvo que ya estés en una prerelease).
- La extracción se valida (Zip Slip, symlinks, límites de tamaño/entradas/
  ratio) y se hace a un directorio de staging; el intercambio sobre la
  instalación guarda backup de cada archivo reemplazado y revierte todo si
  algo falla, incluido un ``pip install`` con código de salida distinto de 0.
- Nunca se sobrescriben datos del usuario (config, sesiones, canales, .env,
  .venv, .git, data, logs, ...) y no se borran archivos obsoletos.
"""

import hashlib
import io
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Tuple

log = logging.getLogger("televault.updater")
if not log.handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

APP_DIR = Path(__file__).resolve().parent.parent
# Nombre histórico usado por el resto del código/tests.
FRONTEND_DIR = APP_DIR

GITHUB_REPO = "DavidEsquinasSanchez/TeleVault"
GITHUB_LATEST_RELEASE_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASE_DOWNLOAD = f"https://github.com/{GITHUB_REPO}/releases/download"
_ALLOWED_DOWNLOAD_HOSTS = {
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}

PUBLIC_KEY_PATH = Path(__file__).resolve().parent / "release_public_key.pem"

# Límites defensivos de descarga y descompresión.
MAX_ZIP_BYTES = 64 * 1024 * 1024          # 64 MiB comprimido
MAX_EXTRACTED_BYTES = 256 * 1024 * 1024   # 256 MiB descomprimido en total
MAX_FILE_BYTES = 64 * 1024 * 1024         # 64 MiB por archivo
MAX_ENTRIES = 5000
MAX_COMPRESSION_RATIO = 100
MAX_MANIFEST_BYTES = 64 * 1024
MAX_SIGNATURE_BYTES = 1024

REQUIRED_PACKAGE_FILES = {
    "VERSION",
    "backend/main.py",
    "backend/updater.py",
    "index.html",
    "requirements.txt",
    "js/app.js",
}

PROTECTED_ROOT_DIRS = {
    "data",
    "logs",
    ".git",
    ".venv",
    "temp_uploads",
}

PROTECTED_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    "config.json",
    "channels.json",
    "topics_cache.json",
    "sidebar_order.json",
    ".api_token",
    ".restart_televault",
    ".tmp_update.zip",
    "requirements.lock",
}

PROTECTED_SUFFIXES = (".session", ".session-journal", ".pem", ".key")

_cached_update_check: Optional[Dict[str, Any]] = None
_last_check_timestamp: float = 0.0


class UpdateError(RuntimeError):
    """Error de actualización seguro de mostrar al usuario."""


class UpdateBlockedError(UpdateError):
    """Instalación bloqueada por política (sin clave pública, trabajos activos...)."""


# ---------------------------------------------------------------------------
# Versiones (semver)
# ---------------------------------------------------------------------------

_SEMVER_RE = re.compile(
    r"^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)


def parse_semver(value: str) -> Optional[Tuple[Tuple[int, int, int], Optional[Tuple[str, ...]]]]:
    """Devuelve ((mayor, menor, parche), prerelease|None) o None si no es semver."""
    if not value:
        return None
    match = _SEMVER_RE.match(str(value).strip())
    if not match:
        return None
    core = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    prerelease = tuple(match.group(4).split(".")) if match.group(4) else None
    if prerelease and any(part == "" for part in prerelease):
        return None
    return core, prerelease


def parse_version_tuple(v_str: str) -> Tuple[int, int, int]:
    """Compatibilidad: tupla (mayor, menor, parche) de una versión."""
    parsed = parse_semver(v_str)
    return parsed[0] if parsed else (0, 0, 0)


def _prerelease_key(prerelease: Optional[Tuple[str, ...]]):
    # Una release final es mayor que cualquier prerelease de la misma versión.
    if prerelease is None:
        return (1,)
    parts = []
    for ident in prerelease:
        if ident.isdigit():
            parts.append((0, int(ident), ""))
        else:
            parts.append((1, 0, ident))
    return (0, tuple(parts))


def compare_versions(a: str, b: str) -> int:
    """-1 si a<b, 0 si a==b, 1 si a>b. Lanza UpdateError si alguna no es semver."""
    pa, pb = parse_semver(a), parse_semver(b)
    if pa is None or pb is None:
        raise UpdateError(f"Versión no válida: {a!r} / {b!r}")
    if pa[0] != pb[0]:
        return 1 if pa[0] > pb[0] else -1
    ka, kb = _prerelease_key(pa[1]), _prerelease_key(pb[1])
    if ka == kb:
        return 0
    return 1 if ka > kb else -1


def assert_installable_version(candidate: str, current: str) -> None:
    """Exige candidate > current y aplica la política de prereleases."""
    pc, pu = parse_semver(candidate), parse_semver(current)
    if pc is None:
        raise UpdateError(f"La versión de la release no es semver válida: {candidate!r}")
    if pu is None:
        raise UpdateError(f"La versión instalada no es semver válida: {current!r}")
    if pc[1] is not None and pu[1] is None:
        raise UpdateBlockedError(
            "La última release es una prerelease y no se instala automáticamente "
            "sobre una versión estable."
        )
    if compare_versions(candidate, current) <= 0:
        raise UpdateBlockedError(
            f"No se instala {candidate}: no es superior a la versión instalada "
            f"{current} (downgrade prohibido)."
        )


def get_current_app_version(app_dir: Optional[Path] = None) -> str:
    vfile = (app_dir or APP_DIR) / "VERSION"
    try:
        val = vfile.read_text(encoding="utf-8").strip()
    except Exception:
        val = ""
    if val and parse_semver(val):
        return val if val.startswith("v") else f"v{val}"
    return "v0.0.0"


def is_protected(rel_path: str) -> bool:
    normalized = rel_path.replace("\\", "/").strip("/")
    if not normalized:
        return True
    parts = normalized.split("/")
    first = parts[0].lower()
    filename = parts[-1].lower()
    if first in PROTECTED_ROOT_DIRS:
        return True
    # backend/temp_uploads y backend/logs también son datos del usuario.
    if len(parts) >= 2 and parts[0].lower() == "backend" and parts[1].lower() in {
        "temp_uploads", "logs",
    }:
        return True
    if filename in PROTECTED_FILENAMES:
        return True
    if filename.endswith(PROTECTED_SUFFIXES):
        return True
    return False


# ---------------------------------------------------------------------------
# Clave pública y verificación de firma
# ---------------------------------------------------------------------------

def public_key_available(public_key_path: Optional[Path] = None) -> bool:
    path = public_key_path or PUBLIC_KEY_PATH
    try:
        return path.is_file() and path.stat().st_size > 0
    except Exception:
        return False


def _load_public_key(public_key_path: Optional[Path] = None):
    path = public_key_path or PUBLIC_KEY_PATH
    if not public_key_available(path):
        raise UpdateBlockedError(
            "La instalación automática está bloqueada: no hay clave pública de "
            "firma instalada (backend/release_public_key.pem). Genera el par de "
            "claves con tools/sign_release.py e instala la clave pública; "
            "mientras tanto actualiza manualmente desde GitHub Releases."
        )
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
    except ImportError:
        raise UpdateBlockedError(
            "La instalación automática está bloqueada: falta la dependencia "
            "'cryptography' necesaria para verificar la firma de la release."
        )
    try:
        key = load_pem_public_key(path.read_bytes())
    except Exception as exc:
        raise UpdateBlockedError(f"La clave pública instalada no es válida: {exc}")
    if not isinstance(key, Ed25519PublicKey):
        raise UpdateBlockedError("La clave pública instalada no es Ed25519.")
    return key


def verify_manifest_signature(manifest_bytes: bytes, signature: bytes,
                              public_key_path: Optional[Path] = None) -> None:
    """Verifica la firma Ed25519 sobre los bytes exactos del manifiesto."""
    if not signature or len(signature) > MAX_SIGNATURE_BYTES:
        raise UpdateError("La firma de la release está ausente o tiene un tamaño no válido.")
    key = _load_public_key(public_key_path)
    from cryptography.exceptions import InvalidSignature
    try:
        key.verify(signature, manifest_bytes)
    except InvalidSignature:
        raise UpdateError(
            "La firma del manifiesto no es válida: la release no está firmada "
            "con la clave esperada. Instalación rechazada."
        )


def parse_and_validate_manifest(manifest_bytes: bytes, zip_bytes: bytes,
                                current_version: str) -> Dict[str, Any]:
    """Valida el manifiesto (ya firmado) contra el zip descargado."""
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise UpdateError("El manifiesto de la release es demasiado grande.")
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except Exception:
        raise UpdateError("El manifiesto de la release no es JSON válido.")
    if not isinstance(manifest, dict):
        raise UpdateError("El manifiesto de la release no es un objeto JSON.")

    version = str(manifest.get("version", "")).strip().lstrip("v")
    tag = str(manifest.get("tag", "")).strip()
    filename = str(manifest.get("file", "")).strip()
    sha256 = str(manifest.get("sha256", "")).strip().lower()
    size = manifest.get("size")

    if parse_semver(version) is None:
        raise UpdateError("El manifiesto no declara una versión semver válida.")
    if tag != f"v{version}":
        raise UpdateError("El tag del manifiesto no coincide con su versión.")
    if filename != f"TeleVault-v{version}.zip":
        raise UpdateError("El nombre del zip del manifiesto no es el esperado.")
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise UpdateError("El manifiesto no declara un SHA-256 válido.")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise UpdateError("El manifiesto no declara un tamaño válido.")
    if size > MAX_ZIP_BYTES:
        raise UpdateError("El paquete de actualización supera el tamaño máximo permitido.")
    if size != len(zip_bytes):
        raise UpdateError("El tamaño del zip descargado no coincide con el manifiesto.")
    if hashlib.sha256(zip_bytes).hexdigest() != sha256:
        raise UpdateError(
            "El SHA-256 del zip descargado no coincide con el manifiesto firmado. "
            "Instalación rechazada."
        )
    assert_installable_version(version, current_version)
    return manifest


# ---------------------------------------------------------------------------
# Descarga (solo URLs construidas internamente)
# ---------------------------------------------------------------------------

def _validate_download_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_DOWNLOAD_HOSTS:
        raise UpdateError(f"URL de descarga no permitida: {parsed.hostname!r}")


def _download(url: str, max_bytes: int, timeout: float = 60.0) -> bytes:
    _validate_download_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "TeleVault-Updater"})
    chunks: List[bytes] = []
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        _validate_download_url(resp.geturl())
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise UpdateError("La descarga supera el tamaño máximo permitido.")
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise UpdateError("La descarga supera el tamaño máximo permitido.")
            chunks.append(chunk)
    return b"".join(chunks)


def _fetch_latest_release() -> Dict[str, Any]:
    req = urllib.request.Request(
        GITHUB_LATEST_RELEASE_URL,
        headers={"User-Agent": "TeleVault-App", "Accept": "application/vnd.github.v3+json"},
    )
    with urllib.request.urlopen(req, timeout=10.0) as resp:
        if resp.status != 200:
            raise UpdateError(f"GitHub respondió HTTP {resp.status} al buscar actualizaciones.")
        return json.loads(resp.read(MAX_MANIFEST_BYTES * 16).decode("utf-8"))


def check_github_update(current_version: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
    """Comprueba si hay una versión posterior. Nunca devuelve URLs instalables."""
    global _cached_update_check, _last_check_timestamp
    now = time.time()
    curr_ver = current_version or get_current_app_version()

    if not force and _cached_update_check and (now - _last_check_timestamp < 300.0):
        cached = dict(_cached_update_check)
        cached["current_version"] = curr_ver
        cached["update_available"] = _is_update_available(cached.get("latest_version", ""), curr_ver)
        cached["install_available"] = bool(
            cached["update_available"] and cached.get("signed_assets") and public_key_available()
        )
        return cached

    try:
        data = _fetch_latest_release()
    except Exception as exc:
        log.warning("Error al comprobar actualizaciones de GitHub: %s", exc)
        return {"ok": False, "error": str(exc), "current_version": curr_ver,
                "update_available": False, "install_available": False}

    tag_name = str(data.get("tag_name", "")).strip()
    version = tag_name.lstrip("v")
    asset_names = {
        str(a.get("name", "")) for a in (data.get("assets") or []) if isinstance(a, dict)
    }
    signed_assets = {
        f"TeleVault-v{version}.zip", "manifest.json", "manifest.json.sig",
    }.issubset(asset_names)
    update_available = _is_update_available(tag_name, curr_ver)
    result = {
        "ok": True,
        "update_available": update_available,
        "install_available": bool(update_available and signed_assets and public_key_available()),
        "signing_configured": public_key_available(),
        "signed_assets": signed_assets,
        "current_version": curr_ver,
        "latest_version": tag_name,
        "release_name": data.get("name") or tag_name,
        "release_notes": str(data.get("body", "")).strip(),
        "published_at": data.get("published_at", ""),
        "html_url": data.get("html_url", f"https://github.com/{GITHUB_REPO}/releases"),
    }
    _cached_update_check = result
    _last_check_timestamp = now
    return result


def _is_update_available(latest: str, current: str) -> bool:
    try:
        assert_installable_version(str(latest).lstrip("v"), current)
        return True
    except UpdateError:
        return False


# ---------------------------------------------------------------------------
# Extracción segura a staging
# ---------------------------------------------------------------------------

def _safe_rel_path(name: str) -> Optional[str]:
    """Normaliza una entrada del zip o devuelve None si es insegura."""
    if not name:
        return None
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        return None
    parts = []
    for part in PurePosixPath(normalized).parts:
        if part in ("", "."):
            continue
        if part == "..":
            return None
        parts.append(part)
    if not parts:
        return None
    return "/".join(parts)


def _entry_is_symlink_or_special(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    if mode == 0:
        return False  # zip creado en Windows sin modo unix
    file_type = stat.S_IFMT(mode)
    # 0 = sin tipo unix (p. ej. zip creado con writestr o en Windows): regular.
    return file_type not in (0, stat.S_IFREG, stat.S_IFDIR)


def _extract_to_staging(zip_bytes: bytes, staging: Path, expected_version: str) -> Dict[str, Any]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except Exception as exc:
        raise UpdateError(f"El paquete descargado no es un ZIP válido: {exc}")

    infos = zf.infolist()
    if not infos:
        raise UpdateError("El paquete de actualización está vacío.")
    if len(infos) > MAX_ENTRIES:
        raise UpdateError("El paquete de actualización tiene demasiadas entradas.")

    # Determinar prefijo raíz opcional (carpeta única que contiene VERSION).
    safe_names: Dict[zipfile.ZipInfo, str] = {}
    for info in infos:
        rel = _safe_rel_path(info.filename)
        if rel is None:
            raise UpdateError(f"Entrada insegura en el paquete: {info.filename!r}")
        safe_names[info] = rel

    root_prefix = ""
    top_levels = {rel.split("/")[0] for rel in safe_names.values()}
    if len(top_levels) == 1:
        only = next(iter(top_levels))
        if f"{only}/VERSION" in safe_names.values() and "VERSION" not in safe_names.values():
            root_prefix = only + "/"

    files: List[str] = []
    seen = set()
    skipped_protected = 0
    total_extracted = 0

    for info in infos:
        rel = safe_names[info]
        if root_prefix and rel.startswith(root_prefix):
            rel = rel[len(root_prefix):]
        if not rel or info.is_dir():
            continue
        if _entry_is_symlink_or_special(info):
            raise UpdateError(f"El paquete contiene un enlace o archivo especial: {info.filename!r}")
        if rel in seen:
            raise UpdateError(f"El paquete contiene entradas duplicadas: {rel!r}")
        seen.add(rel)
        if info.file_size > MAX_FILE_BYTES:
            raise UpdateError(f"Archivo demasiado grande en el paquete: {rel!r}")
        total_extracted += info.file_size
        if total_extracted > MAX_EXTRACTED_BYTES:
            raise UpdateError("El paquete descomprimido supera el tamaño máximo permitido.")
        if info.compress_size > 0 and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
            raise UpdateError(f"Ratio de compresión sospechoso en: {rel!r}")
        if is_protected(rel):
            skipped_protected += 1
            continue
        dest = staging.joinpath(*rel.split("/"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        with zf.open(info) as src, open(dest, "wb") as out:
            while True:
                chunk = src.read(256 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > info.file_size or written > MAX_FILE_BYTES:
                    raise UpdateError(f"Tamaño inesperado al extraer: {rel!r}")
                out.write(chunk)
        if written != info.file_size:
            raise UpdateError(f"Extracción incompleta de: {rel!r}")
        files.append(rel)

    if total_extracted and len(zip_bytes) and total_extracted / len(zip_bytes) > MAX_COMPRESSION_RATIO:
        raise UpdateError("Ratio de compresión global sospechoso en el paquete.")

    missing = REQUIRED_PACKAGE_FILES - set(files)
    if missing:
        raise UpdateError(
            "El paquete no tiene la estructura mínima de TeleVault; faltan: "
            + ", ".join(sorted(missing))
        )
    staged_version = (staging / "VERSION").read_text(encoding="utf-8").strip().lstrip("v")
    if staged_version != expected_version:
        raise UpdateError(
            f"La VERSION del paquete ({staged_version}) no coincide con el "
            f"manifiesto firmado ({expected_version})."
        )
    return {"files": files, "skipped_protected": skipped_protected}


# ---------------------------------------------------------------------------
# Intercambio transaccional con rollback
# ---------------------------------------------------------------------------

def _requirements_hash(app_dir: Path) -> str:
    req = app_dir / "requirements.txt"
    try:
        return hashlib.sha256(req.read_bytes()).hexdigest() if req.is_file() else ""
    except Exception:
        return ""


def _default_pip_runner(app_dir: Path) -> None:
    req = app_dir / "requirements.txt"
    if not req.is_file():
        return
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", str(req),
         "--quiet", "--disable-pip-version-check", "--no-warn-script-location"],
        cwd=str(app_dir), capture_output=True, text=True, timeout=600,
    )
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip()[-2000:]
        raise UpdateError(f"pip install falló (código {result.returncode}): {tail}")


def _apply_staged_files(staging: Path, app_dir: Path, files: List[str],
                        pip_runner: Optional[Callable[[Path], None]] = None) -> int:
    """Intercambia los archivos con backup previo; revierte todo si algo falla."""
    req_hash_before = _requirements_hash(app_dir)
    backup_dir = Path(tempfile.mkdtemp(prefix=".update-backup-", dir=str(app_dir)))
    replaced: List[str] = []   # existían antes (hay backup)
    created: List[str] = []    # no existían antes
    created_dirs: List[Path] = []

    def ensure_parent(dest: Path) -> None:
        missing = []
        parent = dest.parent
        while not parent.exists() and parent != app_dir:
            missing.append(parent)
            parent = parent.parent
        # Ningún ancestro existente puede ser un symlink.
        cursor = app_dir
        for part in dest.parent.relative_to(app_dir).parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise UpdateError(f"Ruta de destino con enlace simbólico: {cursor}")
        for directory in reversed(missing):
            directory.mkdir()
            created_dirs.append(directory)

    try:
        for rel in files:
            dest = app_dir.joinpath(*rel.split("/"))
            if dest.is_symlink() or (dest.exists() and not dest.is_file()):
                raise UpdateError(f"Destino no válido para actualizar: {rel!r}")
            ensure_parent(dest)
            if dest.exists():
                backup = backup_dir.joinpath(*rel.split("/"))
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, backup)
                replaced.append(rel)
            else:
                created.append(rel)
            os.replace(staging.joinpath(*rel.split("/")), dest)

        req_hash_after = _requirements_hash(app_dir)
        if req_hash_after and req_hash_after != req_hash_before:
            log.info("requirements.txt cambió; instalando dependencias...")
            (pip_runner or _default_pip_runner)(app_dir)
    except Exception:
        log.warning("Fallo durante la instalación; revirtiendo cambios...")
        for rel in replaced:
            try:
                os.replace(backup_dir.joinpath(*rel.split("/")),
                           app_dir.joinpath(*rel.split("/")))
            except Exception as exc:
                log.error("No se pudo restaurar %s: %s", rel, exc)
        for rel in created:
            try:
                app_dir.joinpath(*rel.split("/")).unlink(missing_ok=True)
            except Exception as exc:
                log.error("No se pudo eliminar %s al revertir: %s", rel, exc)
        for directory in sorted(created_dirs, key=lambda p: len(p.parts), reverse=True):
            try:
                directory.rmdir()
            except Exception:
                pass
        raise
    finally:
        shutil.rmtree(backup_dir, ignore_errors=True)
    return len(files)


def install_from_package(zip_bytes: bytes, manifest_bytes: bytes, signature: bytes,
                         app_dir: Optional[Path] = None,
                         public_key_path: Optional[Path] = None,
                         current_version: Optional[str] = None,
                         pip_runner: Optional[Callable[[Path], None]] = None,
                         progress_callback: Optional[Callable[[str, int], None]] = None
                         ) -> Dict[str, Any]:
    """Núcleo instalador: verifica firma/manifiesto/hash e instala con rollback."""
    app_dir = Path(app_dir or APP_DIR)
    current = current_version or get_current_app_version(app_dir)

    def progress(msg: str, pct: int) -> None:
        if progress_callback:
            progress_callback(msg, pct)

    if len(zip_bytes) > MAX_ZIP_BYTES:
        raise UpdateError("El paquete de actualización supera el tamaño máximo permitido.")

    progress("Verificando firma de la release...", 30)
    verify_manifest_signature(manifest_bytes, signature, public_key_path)
    manifest = parse_and_validate_manifest(manifest_bytes, zip_bytes, current)
    version = str(manifest["version"]).lstrip("v")

    progress("Extrayendo paquete en staging...", 55)
    staging = Path(tempfile.mkdtemp(prefix=".update-staging-", dir=str(app_dir)))
    try:
        extracted = _extract_to_staging(zip_bytes, staging, version)
        progress("Instalando archivos (con backup y rollback)...", 75)
        updated = _apply_staged_files(staging, app_dir, extracted["files"], pip_runner)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    progress("Actualización instalada. Reinicia TeleVault para usar la nueva versión.", 100)
    return {
        "ok": True,
        "version": f"v{version}",
        "updated_files": updated,
        "skipped_protected": extracted["skipped_protected"],
        "restart_required": True,
        "message": f"TeleVault se ha actualizado correctamente a la versión v{version}.",
    }


def install_latest_update(progress_callback: Optional[Callable[[str, int], None]] = None,
                          app_dir: Optional[Path] = None,
                          public_key_path: Optional[Path] = None) -> Dict[str, Any]:
    """Descarga la última release oficial firmada y la instala.

    No acepta URL ni tag del cliente: todo se construye desde el repo fijado.
    """
    app_dir = Path(app_dir or APP_DIR)
    if not public_key_available(public_key_path):
        # Falla pronto y con mensaje claro, antes de descargar nada.
        _load_public_key(public_key_path)

    def progress(msg: str, pct: int) -> None:
        if progress_callback:
            progress_callback(msg, pct)

    progress("Comprobando última release oficial...", 5)
    release = _fetch_latest_release()
    tag = str(release.get("tag_name", "")).strip()
    version = tag.lstrip("v")
    if parse_semver(version) is None or tag != f"v{version}":
        raise UpdateError(f"El tag de la última release no es válido: {tag!r}")
    assert_installable_version(version, get_current_app_version(app_dir))

    asset_names = {
        str(a.get("name", "")) for a in (release.get("assets") or []) if isinstance(a, dict)
    }
    zip_name = f"TeleVault-v{version}.zip"
    for required in (zip_name, "manifest.json", "manifest.json.sig"):
        if required not in asset_names:
            raise UpdateBlockedError(
                f"La release {tag} no publica el asset firmado {required}; "
                "instalación automática bloqueada. Actualiza manualmente."
            )

    base = f"{GITHUB_RELEASE_DOWNLOAD}/{tag}"
    progress(f"Descargando TeleVault {tag}...", 15)
    manifest_bytes = _download(f"{base}/manifest.json", MAX_MANIFEST_BYTES)
    signature = _download(f"{base}/manifest.json.sig", MAX_SIGNATURE_BYTES)
    zip_bytes = _download(f"{base}/{zip_name}", MAX_ZIP_BYTES, timeout=180.0)
    return install_from_package(
        zip_bytes, manifest_bytes, signature,
        app_dir=app_dir, public_key_path=public_key_path,
        progress_callback=progress_callback,
    )


# Compatibilidad con el nombre anterior: ya no acepta URL/tag del llamador.
def download_and_extract_update(progress_callback=None, **_ignored) -> Dict[str, Any]:
    return install_latest_update(progress_callback=progress_callback)


def cli_main() -> int:
    """Ejecutor en línea de comandos para utilizar desde actualizar.bat."""
    print("=" * 60)
    print("  TeleVault - Actualizador firmado oficial")
    print("=" * 60)
    current = get_current_app_version()
    print(f"Versión instalada actualmente: {current}")
    info = check_github_update(current, force=True)
    if not info.get("ok"):
        print(f"\n[ERROR] No se pudo verificar la actualización: {info.get('error')}")
        return 1
    latest = info.get("latest_version")
    if not info.get("update_available"):
        print(f"\n[OK] Ya tienes la versión más reciente instalada ({current}).")
        return 0
    print(f"\nNueva versión disponible: {latest}")
    if not info.get("install_available"):
        if not info.get("signing_configured"):
            print("La instalación automática está bloqueada: falta la clave pública "
                  "de firma (backend/release_public_key.pem).")
        else:
            print("La release no publica assets firmados; instalación automática bloqueada.")
        print(f"Actualiza manualmente desde {info.get('html_url')}")
        return 1
    ans = input(f"¿Descargar e instalar {latest} ahora? (S/N): ").strip().lower()
    if ans not in ("s", "si", "y", "yes"):
        print("Operación cancelada por el usuario.")
        return 0
    try:
        res = install_latest_update(
            progress_callback=lambda msg, pct: print(f"[{pct}%] {msg}"))
        print(f"\n[ÉXITO] {res.get('message')}")
        print("Reinicia TeleVault para usar la nueva versión.")
        return 0
    except UpdateError as exc:
        print(f"\n[ERROR] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(cli_main())
