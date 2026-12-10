#!/bin/bash
set -e

cd "$(dirname "$0")"

echo "============================================================"
echo "  Compresor Documental Universal Pro - Arranque local"
echo "============================================================"

if ! command -v uv >/dev/null 2>&1; then
  echo "[ERROR] No se encontro 'uv'. Instalalo desde: https://docs.astral.sh/uv/"
  read -r -p "Presiona Enter para cerrar..."
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo "[INFO] Primera ejecucion: instalando dependencias..."
  uv sync --extra compression --extra api
fi

echo "[INFO] Iniciando servidor local en http://127.0.0.1:8000 ..."
(sleep 2 && open "http://127.0.0.1:8000") &

uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000
