$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "Logs\server.pid"
$python = Join-Path $root ".venv\Scripts\python.exe"
$keepPidFile = $false

# Pede ao backend para encerrar llama-server de forma controlada.
# HTTP 409 significa que há uma geração em andamento ou aguardando; nesse caso,
# não encerra a API nem força o encerramento do modelo.
try {
    $stopResult = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8765/api/local/stop" -TimeoutSec 8
    if ($stopResult.stopped -ne $true) {
        Write-Warning "O backend não confirmou o encerramento do modelo. Nenhum processo será encerrado."
        exit 1
    }
} catch {
    $statusCode = 0
    if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
        $statusCode = [int]$_.Exception.Response.StatusCode
    }
    if ($_.Exception.Response) {
        if ($statusCode -eq 409) {
            Write-Warning "Há uma geração em andamento ou aguardando na fila. Aguarde a conclusão e tente encerrar novamente."
        } else {
            Write-Warning "O backend respondeu com HTTP $statusCode e não confirmou o encerramento. Nenhum processo será encerrado."
        }
        exit 1
    }
}

if (-not (Test-Path $pidFile)) {
    Write-Host "Nenhum processo da API foi registrado."
    exit 0
}

$raw = (Get-Content $pidFile -Raw).Trim()
$serverPid = 0
if ([int]::TryParse($raw, [ref]$serverPid)) {
    $processInfo = $null
    $inspectionFailed = $false
    try {
        $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $serverPid" -ErrorAction Stop
    } catch {
        $inspectionFailed = $true
        Write-Warning "Não foi possível verificar a identidade do processo $serverPid. Nenhum processo será encerrado."
    }

    if ($inspectionFailed) {
        # Fail closed and retain the PID so shutdown can be retried later.
        $keepPidFile = $true
    } elseif ($null -eq $processInfo) {
        Write-Host "A API ja estava encerrada."
    } else {
        $expectedPython = [System.IO.Path]::GetFullPath($python)
        $actualExecutable = [string]$processInfo.ExecutablePath
        $commandLine = [string]$processInfo.CommandLine
        $isExpectedPython = $false

        if (-not [string]::IsNullOrWhiteSpace($actualExecutable)) {
            try {
                $actualExecutable = [System.IO.Path]::GetFullPath($actualExecutable)
                $isExpectedPython = $actualExecutable -ieq $expectedPython
            } catch {
                $isExpectedPython = $false
            }
        }

        $hasUvicornCommand = $commandLine -match '(?i)(^|\s)-m\s+uvicorn(\s|$)'
        $hasAlexiaApplication = $commandLine -match '(?i)backend\.main:app'
        $hasExpectedPort = $commandLine -match '(?i)--port\s+8765'

        if ($isExpectedPython -and $hasUvicornCommand -and $hasAlexiaApplication -and $hasExpectedPort) {
            Stop-Process -Id $serverPid -Force -ErrorAction SilentlyContinue
            Write-Host "API da AlexIA encerrada."
        } else {
            Write-Warning "O PID registrado pertence a outro processo ou não pôde ser validado. Por segurança, ele não será encerrado."
        }
    }
} else {
    Write-Warning "Identificador de processo invalido. Nenhum processo será encerrado."
}

if (-not $keepPidFile) {
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}
