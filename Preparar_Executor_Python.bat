@echo off
setlocal
cd /d "%~dp0"
echo [AlexIA] Preparacao opcional do CPython WASI. Nao inicia o chat.
echo A primeira compilacao pode levar alguns minutos. O cache nativo fica no perfil do Windows.
if not exist ".venv-wasi\Scripts\python.exe" (
  python -m venv .venv-wasi
  if errorlevel 1 goto erro
)
".venv-wasi\Scripts\python.exe" -I scripts\prepare_wasi.py --installed
if errorlevel 1 (
  ".venv-wasi\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements-wasi-lab.txt
  if errorlevel 1 goto erro
)
".venv-wasi\Scripts\python.exe" -I scripts\prepare_wasi.py
if errorlevel 1 goto erro
if not defined CI pause
exit /b 0
:erro
echo Falha no preparo. Verifique o Python 3.11 ou superior e as dependencias.
if not defined CI pause
exit /b 1
