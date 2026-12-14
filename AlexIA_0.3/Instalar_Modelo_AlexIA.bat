@echo off
cd /d "%~dp0"
title Instalar motor e modelo local da AlexIA
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_local_model.ps1"
echo.
pause
