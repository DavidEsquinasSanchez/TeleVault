#!/usr/bin/env python3
"""Herramienta local de firma de releases de TeleVault (Fase 2).

Se ejecuta SOLO en el equipo del propietario, donde vive la clave privada
(idealmente en una carpeta aislada de internet). Nunca subas la clave privada
al repositorio, a GitHub, a Telegram ni a ningún servicio en la nube.

Comandos:
  generate-key   Genera un par Ed25519. La privada se guarda cifrada (PKCS8)
                 con una frase de paso pedida por getpass, en la ruta que
                 indiques. La pública se escribe en un .pem listo para
                 instalar como backend/release_public_key.pem.
  sign           Crea manifest.json para un zip de release y lo firma,
                 generando manifest.json.sig junto al zip.

Ejemplos:
  python tools/sign_release.py generate-key \
      --private-key "D:\\claves\\televault_release_private.pem" \
      --public-key backend/release_public_key.pem

  python tools/sign_release.py sign \
      --zip TeleVault-v3.7.2.zip --version 3.7.2 \
      --private-key "D:\\claves\\televault_release_private.pem"

Requiere: pip install "cryptography>=42,<46"
"""
import argparse
import getpass
import hashlib
import json
import re
import sys
from pathlib import Path


def _require_cryptography():
    try:
        import cryptography  # noqa: F401
    except ImportError:
        sys.exit("Falta la dependencia 'cryptography'. Instálala con: "
                 'pip install "cryptography>=42,<46"')


def _ask_passphrase(confirm: bool = False) -> bytes:
    phrase = getpass.getpass("Frase de paso de la clave privada: ")
    if len(phrase) < 12:
        sys.exit("La frase de paso debe tener al menos 12 caracteres "
                 "(mejor una frase larga de varias palabras).")
    if confirm:
        again = getpass.getpass("Repite la frase de paso: ")
        if phrase != again:
            sys.exit("Las frases de paso no coinciden. No se ha generado nada.")
    return phrase.encode("utf-8")


def cmd_generate_key(args) -> int:
    _require_cryptography()
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private_path = Path(args.private_key).expanduser()
    public_path = Path(args.public_key).expanduser()
    if private_path.exists() and not args.force:
        sys.exit(f"Ya existe {private_path}. Usa --force solo si quieres rotar la clave "
                 "(las instalaciones con la pública antigua dejarán de aceptar releases).")
    if private_path.resolve() == public_path.resolve():
        sys.exit("La clave privada y la pública no pueden ser el mismo archivo.")

    passphrase = _ask_passphrase(confirm=True)
    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(passphrase),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    private_path.parent.mkdir(parents=True, exist_ok=True)
    private_path.write_bytes(private_pem)
    try:
        private_path.chmod(0o600)
    except Exception:
        pass
    public_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.write_bytes(public_pem)

    print(f"Clave privada cifrada guardada en: {private_path}")
    print(f"Clave pública guardada en:         {public_path}")
    print()
    print("Siguientes pasos:")
    print("  1. Anota la frase de paso en tu gestor de contraseñas AHORA.")
    print("  2. Haz una copia de la clave privada cifrada fuera de línea")
    print("     (p. ej. USB cifrado). Sin ella no podrás firmar más releases.")
    print("  3. Sube SOLO la clave pública al repositorio como")
    print("     backend/release_public_key.pem.")
    print("  4. Nunca subas la clave privada a GitHub, Telegram ni a la nube.")
    return 0


def _load_private_key(path: Path):
    from cryptography.hazmat.primitives import serialization
    if not path.is_file():
        sys.exit(f"No existe la clave privada: {path}")
    passphrase = _ask_passphrase()
    try:
        return serialization.load_pem_private_key(path.read_bytes(), password=passphrase)
    except Exception:
        sys.exit("No se pudo abrir la clave privada: frase de paso incorrecta o archivo dañado.")


def build_manifest(zip_path: Path, version: str) -> dict:
    version = version.strip().lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", version):
        sys.exit(f"Versión no válida: {version!r} (esperado X.Y.Z)")
    expected_name = f"TeleVault-v{version}.zip"
    if zip_path.name != expected_name:
        sys.exit(f"El zip debe llamarse {expected_name} (se llama {zip_path.name}).")
    data = zip_path.read_bytes()
    return {
        "version": version,
        "tag": f"v{version}",
        "file": expected_name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }


def cmd_sign(args) -> int:
    _require_cryptography()
    zip_path = Path(args.zip).expanduser()
    if not zip_path.is_file():
        sys.exit(f"No existe el zip: {zip_path}")
    manifest = build_manifest(zip_path, args.version)
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    private_key = _load_private_key(Path(args.private_key).expanduser())
    signature = private_key.sign(manifest_bytes)

    out_dir = Path(args.out_dir).expanduser() if args.out_dir else zip_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_bytes(manifest_bytes)
    (out_dir / "manifest.json.sig").write_bytes(signature)
    print(f"Manifiesto: {out_dir / 'manifest.json'}")
    print(f"Firma:      {out_dir / 'manifest.json.sig'}")
    print(f"SHA-256 del zip: {manifest['sha256']}")
    print()
    print("Sube a la release de GitHub estos tres assets:")
    print(f"  - {zip_path.name}")
    print("  - manifest.json")
    print("  - manifest.json.sig")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate-key", help="Genera el par de claves Ed25519")
    gen.add_argument("--private-key", required=True,
                     help="Ruta donde guardar la clave privada CIFRADA (carpeta aislada)")
    gen.add_argument("--public-key", default="backend/release_public_key.pem",
                     help="Ruta de la clave pública (por defecto backend/release_public_key.pem)")
    gen.add_argument("--force", action="store_true",
                     help="Sobrescribe la clave privada si ya existe (rotación)")
    gen.set_defaults(func=cmd_generate_key)

    sign = sub.add_parser("sign", help="Crea y firma manifest.json para un zip de release")
    sign.add_argument("--zip", required=True, help="Ruta del TeleVault-vX.Y.Z.zip")
    sign.add_argument("--version", required=True, help="Versión X.Y.Z de la release")
    sign.add_argument("--private-key", required=True, help="Ruta de la clave privada cifrada")
    sign.add_argument("--out-dir", default=None,
                      help="Carpeta de salida de manifest.json/.sig (por defecto, la del zip)")
    sign.set_defaults(func=cmd_sign)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
