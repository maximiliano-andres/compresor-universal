@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Compresor Documental Universal Pro - Arranque local
echo ============================================================

where uv >nul 2>nul
if errorlevel 1 (
  echo [ERROR] No se encontro 'uv'. Instalalo desde: https://docs.astral.sh/uv/
  pause
  exit /b 1
)

if not exist ".venv" (
  echo [INFO] Primera ejecucion: instalando dependencias...
  uv sync --extra compression --extra api
)

echo [INFO] Abriendo http://127.0.0.1:8000 en tu navegador...
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"

uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000
pause
