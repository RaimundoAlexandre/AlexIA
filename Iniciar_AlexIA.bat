@echo off
setlocal
cd /d "%~dp0"
title AlexIA
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 ou superior nao foi encontrado no PATH.
  echo Instale Python e marque "Add Python to PATH".
  pause
  exit /b 1
)
echo [AlexIA] Verificando a migracao da pasta antiga...
python "scripts\migrate_legacy_layout.py"
if errorlevel 1 goto erro
if not exist ".venv\Scripts\python.exe" (
  echo [AlexIA] Criando ambiente Python...
  python -m venv .venv
  if errorlevel 1 goto erro
)
echo [AlexIA] Instalando/verificando dependencias...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto erro
if not exist "data" mkdir data
if not exist "Logs" mkdir Logs
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_server.ps1"
if errorlevel 1 goto erro
exit /b 0
:erro
echo.
echo Nao foi possivel iniciar a AlexIA. Consulte a pasta Logs.
pause
exit /b 1
