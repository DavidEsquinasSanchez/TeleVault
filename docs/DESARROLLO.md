# Desarrollo: tests, CI y dependencias

## Ejecutar los tests

Requisitos: Python 3.10-3.13 y Node 20+ (solo para comprobar la sintaxis JS).

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows:     .venv\Scripts\activate
pip install --require-hashes -r requirements.lock
python -m unittest discover -s tests -v
python -m compileall -q backend tools tests
for f in js/*.js; do node --check "$f"; done   # Windows: node --check js\app.js etc.
```

Los tests no necesitan Telegram ni red: usan lógica pura, claves temporales
y directorios temporales. Hay dos tests marcados `expectedFailure` en
`tests/test_audit_parser.py` que documentan el falso positivo de auditoría
`1x1` dentro de `1x10`; su corrección completa es la Fase 5 y, cuando se
corrija, unittest avisará de "unexpected success" para retirar el decorador.

## Integración continua

`.github/workflows/ci.yml` ejecuta en cada push a `main` y en cada PR:
matriz Windows/Linux × Python 3.10-3.13, instalación desde el lock con
hashes, `compileall`, `node --check`, ruff con reglas básicas
(`E9,F63,F7,F82`, ver `pyproject.toml`) y la suite unittest completa.

## Dependencias reproducibles

- `requirements.txt`: dependencias directas con rangos acotados (espejo de
  `pyproject.toml`; mantener ambos sincronizados).
- `requirements.lock`: **versionado**, con versiones exactas y hashes
  SHA-256 de todos los artefactos, generado como lock universal para
  Python >= 3.10. Es lo que instalan `iniciar.bat` y CI con
  `--require-hashes`, para que todas las instalaciones sean idénticas.
- La cabecera del lock lleva el hash de `requirements.txt`
  (`# televault-requirements-sha256: ...`). `tools/check_lock.py` lo verifica:
  si `requirements.txt` cambia sin regenerar el lock, `iniciar.bat` avisa e
  instala los rangos, y el test `test_lock_versionado_al_dia_y_con_hashes`
  falla en CI. Nunca se genera un lock local silencioso como antes.

### Regenerar el lock

Al cambiar `requirements.txt` o aceptar un PR de Dependabot:

```bash
pip install uv   # o usar uvx
uv pip compile requirements.txt --universal --generate-hashes \
    --python-version 3.10 --output-file requirements.lock
python tools/check_lock.py --stamp
python tools/check_lock.py
python -m unittest discover -s tests
```

Alternativa con pip-tools: `pip-compile --generate-hashes requirements.txt
-o requirements.lock`, teniendo en cuenta que pip-compile resuelve para la
plataforma/Python actuales y el lock puede no servir en otros entornos; por
eso el lock oficial se genera con `uv --universal`.

Limitación conocida: el lock fija también dependencias transitivas con
marcadores por versión de Python (p. ej. dos versiones de FastAPI según
`<3.11`/`>=3.11`). Con Python 3.14+ habrá que regenerarlo y ampliar
`requires-python` y la matriz de CI tras validar compatibilidad.

## Dependabot

`.github/dependabot.yml` propone semanalmente actualizaciones de pip y de
GitHub Actions. Antes de mergear un PR de dependencias: regenerar el lock
como arriba y dejar que CI valide la matriz completa.
