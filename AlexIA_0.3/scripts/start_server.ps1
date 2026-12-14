$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$logs = Join-Path $root "Logs"
$pidFile = Join-Path $logs "server.pid"
$url = "http://127.0.0.1:8765"
New-Item -ItemType Directory -Force -Path $logs | Out-Null

try {
    $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 2
    if ($health.status -eq "ok") {
        Start-Process $url
        Write-Host "AlexIA ja estava em execucao."
        exit 0
    }
} catch {}

if (-not (Test-Path $python)) {
    Write-Error "Ambiente Python nao encontrado. Execute Iniciar_AlexIA.bat."
    exit 1
}
$proc = Start-Process -FilePath $python `
    -ArgumentList @("-m","uvicorn","backend.main:app","--host","127.0.0.1","--port","8765") `
    -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $logs "server-output.log") `
    -RedirectStandardError (Join-Path $logs "server-error.log")
Set-Content -Path $pidFile -Value $proc.Id -Encoding ASCII

$ready = $false
for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep -Milliseconds 500
    if ($proc.HasExited) { break }
    try {
        $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 2
        if ($health.status -eq "ok") { $ready = $true; break }
    } catch {}
}
if ($ready) {
    Start-Process $url
    Write-Host "AlexIA iniciada em $url"
    exit 0
}
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
Write-Error "O servidor nao respondeu. Verifique Logs\server-error.log."
exit 1
