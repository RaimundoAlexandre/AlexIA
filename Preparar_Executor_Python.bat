@echo off
setlocal
cd /d "%~dp0"
echo [AlexIA] Preparacao opcional do executor Python isolado.
echo Os pacotes serao guardados na pasta Aplicativo\Runtime\PythonWASI.
echo Este recurso experimental permite execucao de codigo solicitado no chat.
echo Feche a AlexIA antes de continuar.
if /i "%~1"=="--offline" (
  python -I scripts\portable_wasi.py enable --offline
) else (
  if not defined CI (
    choice /c SN /m "Autorizar preparacao e habilitacao experimental"
    if errorlevel 2 exit /b 0
  )
  python -I scripts\portable_wasi.py enable
)
if errorlevel 1 goto erro
if not defined CI pause
exit /b 0
:erro
echo Falha no preparo do executor. O chat continua disponivel.
if not defined CI pause
exit /b 1
