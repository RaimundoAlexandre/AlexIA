@echo off
cd /d "%~dp0"
title Encerrar AlexIA 0.3
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop_server.ps1"
pause
