#!/usr/bin/env bash
# TeleVault - arranque Linux/macOS (equivalente a iniciar.bat)
set -euo pipefail
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ] || ! "$PY" -c "import sys" >/dev/null 2>&1; then
    echo "Creando entorno virtual..."
    rm -rf .venv
    BASE_PY=""
    for cand in python3.13 python3.12 python3.11 python3.10 python3 python; do
        if command -v "$cand" >/dev/null 2>&1 && \
           "$cand" -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] < (3,14) else 1)"; then
            BASE_PY="$cand"; break
        fi
    done
    if [ -z "$BASE_PY" ]; then
        echo "[ERROR] No se encontró Python 3.10-3.13. Instálalo y reintenta." >&2
        exit 1
    fi
    "$BASE_PY" -m venv .venv
fi

"$PY" --version
if "$PY" tools/check_lock.py >/dev/null 2>&1; then
    "$PY" -m pip install -q --require-hashes -r requirements.lock
else
    echo "[AVISO] requirements.lock no está al día; instalando requirements.txt"
    "$PY" -m pip install -q -r requirements.txt
fi

# Comprobación de salud: arranca en segundo plano, espera a /api/health
# y solo entonces abre el navegador.
"$PY" backend/main.py &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null || true' INT TERM
for _ in $(seq 1 30); do
    if "$PY" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/api/health', timeout=2)" >/dev/null 2>&1; then
        echo "TeleVault listo en http://127.0.0.1:3000"
        if command -v xdg-open >/dev/null 2>&1; then xdg-open "http://127.0.0.1:3000" >/dev/null 2>&1 || true;
        elif command -v open >/dev/null 2>&1; then open "http://127.0.0.1:3000" || true; fi
        break
    fi
    sleep 1
done
wait $SERVER_PID
