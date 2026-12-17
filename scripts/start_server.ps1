# Inicia a AlexIA usando o runner que controla o ciclo de vida das abas.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$logs = Join-Path $root "Logs"
$url = "http://127.0.0.1:8765"
$stopScript = Join-Path $PSScriptRoot "stop_server.ps1"

New-Item -ItemType Directory -Force -Path $logs | Out-Null

function Get-AlexIAHealth {
    # Evita aguardar o timeout de conexao do Windows quando a porta ainda nao abriu.
    try {
        $network = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties()
        if ($network.GetActiveTcpListeners().Port -notcontains 8765) { return $null }
    } catch {
        # Sem a lista de portas, consultar a API diretamente.
    }
    try {
        return Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 2
    } catch {
        return $null
    }
}

$existingHealth = Get-AlexIAHealth
if ($existingHealth -and $existingHealth.app -ne "AlexIA") {
    Write-Error "A porta 8765 esta ocupada por outro aplicativo."
    exit 1
}

if ($existingHealth -and $existingHealth.status -eq "ok") {
    if ($existingHealth.lifecycle_protocol -eq "tabs-v1") {
        Start-Process $url
        Write-Host "AlexIA ja esta em execucao."
        exit 0
    }

    Write-Host "Servidor antigo da AlexIA detectado. Encerrando antes de iniciar a nova versao..."
    $stopProcess = Start-Process -FilePath "powershell.exe" `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $stopScript) `
        -WindowStyle Hidden -Wait -PassThru
    if ($stopProcess.ExitCode -ne 0) {
        Write-Error "O servidor antigo nao foi encerrado com seguranca. Nenhuma nova instancia sera iniciada."
        exit 1
    }

    $portReleased = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $listenersAfterStop = @(Get-NetTCPConnection -State Listen -LocalPort 8765 -ErrorAction Stop)
            if ($listenersAfterStop.Count -eq 0) {
                $portReleased = $true
                break
            }
        } catch {
            # Falha na inspeção não é interpretada como porta livre.
        }
    }
    if (-not $portReleased) {
        Write-Error "A porta 8765 continua respondendo. Verifique o processo antes de iniciar outra instancia."
        exit 1
    }
}

if (-not (Test-Path $python)) {
    Write-Error "Ambiente Python nao encontrado. Execute Iniciar_AlexIA.bat."
    exit 1
}

$proc = Start-Process -FilePath $python `
    -ArgumentList @("-m", "backend.runner") `
    -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $logs "server-output.log") `
    -RedirectStandardError (Join-Path $logs "server-error.log")

$ready = $false
$clock = [System.Diagnostics.Stopwatch]::StartNew()
while ($clock.Elapsed.TotalSeconds -lt 25) {
    Start-Sleep -Milliseconds 100
    if ($proc.HasExited) { break }
    try {
        $health = Get-AlexIAHealth
        if ($health.app -eq "AlexIA" -and $health.status -eq "ok" -and $health.lifecycle_protocol -eq "tabs-v1") {
            $ready = $true
            break
        }
    } catch {}
}

if ($ready) {
    if ($env:ALEXIA_TEST_NO_BROWSER -ne "1") { Start-Process $url }
    Write-Host "AlexIA iniciada em $url"
    exit 0
}

if (-not $proc.HasExited) {
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
}
Write-Error "O servidor nao confirmou o protocolo de ciclo de vida. Verifique Logs\server-error.log."
exit 1
