@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--python" goto console
echo [AlexIA] Preparando pacotes para esta versao e arquitetura do Python.
python -I "scripts\bootstrap.py" --prepare-offline
if errorlevel 1 goto erro
:console
echo [AlexIA] Verificando os arquivos do console Python local.
python -I "backend\tools\browser_python.py"
if errorlevel 1 goto erro
if /i not "%~1"=="--python" echo Pacotes prontos. Para impedir downloads na inicializacao use Iniciar_AlexIA.bat --offline
if not defined CI pause
exit /b 0
:erro
echo Falha na preparacao. Confira a mensagem acima.
if not defined CI pause
exit /b 1
