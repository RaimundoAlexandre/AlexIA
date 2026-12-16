@echo off
setlocal
cd /d "%~dp0"
title Instalar motor e modelo local da AlexIA
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 ou superior nao foi encontrado no PATH.
  pause
  exit /b 1
)
echo [AlexIA] Verificando a migracao da pasta antiga...
python "scripts\migrate_legacy_layout.py"
if errorlevel 1 (
  echo.
  echo A migracao nao foi concluida. Nenhum download sera iniciado.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_local_model.ps1"
if errorlevel 1 (
  echo.
  echo A instalacao encontrou uma falha. Consulte as mensagens acima.
  pause
  exit /b 1
)
echo.
pause
