$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "Logs\server.pid"

# Pede ao backend para encerrar llama-server de forma controlada.
try {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8765/api/local/stop" -TimeoutSec 8 | Out-Null
} catch {}

if (-not (Test-Path $pidFile)) {
    Write-Host "Nenhum processo da API foi registrado."
    exit 0
}
$raw = (Get-Content $pidFile -Raw).Trim()
$serverPid = 0
if ([int]::TryParse($raw, [ref]$serverPid)) {
    $process = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
    if ($null -ne $process) {
        Stop-Process -Id $serverPid -Force -ErrorAction SilentlyContinue
        Write-Host "API da AlexIA encerrada."
    } else {
        Write-Host "A API ja estava encerrada."
    }
} else {
    Write-Host "Identificador de processo invalido."
}
Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
