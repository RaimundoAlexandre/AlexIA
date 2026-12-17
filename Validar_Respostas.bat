@echo off
setlocal
cd /d "%~dp0"
echo [AlexIA] Teste local de respostas. Feche a AlexIA antes de iniciar.
echo O teste usa conversas temporarias e salva as respostas de teste em Logs.
if not exist ".venv\Scripts\python.exe" (
  echo Execute Iniciar_AlexIA.bat antes do primeiro teste.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 scripts\validate_answers.py
if errorlevel 1 (
  echo O teste nao foi concluido.
  pause
  exit /b 1
)
pause
