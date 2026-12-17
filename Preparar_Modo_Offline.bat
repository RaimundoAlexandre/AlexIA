@echo off
setlocal
cd /d "%~dp0"
echo [AlexIA] Preparando pacotes para esta versao e arquitetura do Python.
python -I "scripts\bootstrap.py" --prepare-offline
if errorlevel 1 (
  echo Falha ao baixar os pacotes.
  if not defined CI pause
  exit /b 1
)
echo Pacotes prontos. Para impedir downloads na inicializacao use Iniciar_AlexIA.bat --offline
if not defined CI pause
