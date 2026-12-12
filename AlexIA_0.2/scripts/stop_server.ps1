$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "Logs\server.pid"
if (-not (Test-Path $pidFile)) {
    Write-Host "Nenhum processo registrado para a AlexIA."
    exit 0
}
$raw = (Get-Content $pidFile -Raw).Trim()
$serverPid = 0
if ([int]::TryParse($raw, [ref]$serverPid)) {
    $process = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
    if ($null -ne $process) {
        Stop-Process -Id $serverPid -Force -ErrorAction SilentlyContinue
        Write-Host "Servidor AlexIA encerrado."
    } else {
        Write-Host "O servidor ja estava encerrado."
    }
} else {
    Write-Host "Identificador de processo invalido."
}
Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
