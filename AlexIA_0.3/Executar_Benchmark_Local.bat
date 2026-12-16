@echo off
setlocal
cd /d "%~dp0"
title AlexIA - Benchmark de desempenho local

if not exist ".venv\Scripts\python.exe" (
  echo [AlexIA] Ambiente Python nao encontrado.
  echo Execute Iniciar_AlexIA.bat ao menos uma vez antes do benchmark.
  pause
  exit /b 1
)

echo.
echo Este teste usa o modelo Qwen local e a GPU/CPU deste computador.
echo Faz 1 aquecimento e 40 geracoes medidas por padrao.
echo Nao consulta Tavily, Google ou YouTube e nao altera configuracoes.
echo Feche tarefas pesadas e nao envie mensagens pela interface durante o teste.
echo.
".venv\Scripts\python.exe" "scripts\benchmark_local_hardware.py" --repeats 10
if errorlevel 1 (
  echo.
  echo O benchmark encontrou uma falha. Consulte a mensagem acima.
  pause
  exit /b 1
)
echo.
echo Relatorio salvo na pasta Logs.
pause
exit /b 0
