@echo off
setlocal
cd /d "%~dp0"
echo [AlexIA] Comparacao com e sem SINAPSE. Use com a AlexIA fechada.
echo O teste coleta RAM e VRAM, inicia o modelo local e fecha o servidor que iniciou.
if not exist ".venv\Scripts\python.exe" (
  echo Execute Iniciar_AlexIA.bat antes do primeiro teste.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\benchmark_sinapse_hardware.py
if errorlevel 1 (
  echo O teste nao foi concluido.
  pause
  exit /b 1
)
pause
