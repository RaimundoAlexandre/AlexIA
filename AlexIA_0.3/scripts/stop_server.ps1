# Encerra o modelo e depois a API, verificando a identidade do processo da porta 8765.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "Logs\server.pid"
$python = Join-Path $root ".venv\Scripts\python.exe"
$url = "http://127.0.0.1:8765"

$health = $null
try {
    $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 2
} catch {}

if ($health -and $health.status -eq "ok") {
    try {
        $stopResult = Invoke-RestMethod -Method Post -Uri "$url/api/local/stop" -TimeoutSec 15
        if ($stopResult.stopped -ne $true) {
            Write-Warning "O backend nao confirmou o encerramento do modelo. Nenhum processo da API sera terminado."
            exit 1
        }
    } catch {
        $statusCode = 0
        if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
            $statusCode = [int]$_.Exception.Response.StatusCode
        }
        if ($statusCode -eq 409) {
            Write-Warning "Ha uma geracao em andamento. Aguarde a resposta terminar e tente novamente."
        } else {
            Write-Warning "O backend nao confirmou a parada segura do modelo (HTTP $statusCode). Nenhum processo sera terminado."
        }
        exit 1
    }
}

try {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort 8765 -ErrorAction Stop |
        Select-Object -ExpandProperty OwningProcess -Unique)
} catch {
    Write-Warning "Nao foi possivel identificar o processo que escuta a porta 8765. Nenhum processo sera terminado."
    exit 1
}

if ($listeners.Count -eq 0) {
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
    Write-Host "A API da AlexIA ja estava encerrada."
    exit 0
}
if ($listeners.Count -ne 1) {
    Write-Warning "Mais de um PID foi associado a porta 8765. Nenhum processo sera terminado."
    exit 1
}

if (-not $health -or $health.status -ne "ok") {
    Write-Warning "A API nao respondeu. A parada do modelo nao pode ser confirmada; o processo da aplicacao sera preservado para evitar deixar o llama-server ativo."
    exit 1
}

$serverPid = [int]$listeners[0]
$processInfo = $null
try {
    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $serverPid" -ErrorAction Stop
} catch {
    Write-Warning "Nao foi possivel inspecionar o PID $serverPid. Nenhum processo sera terminado."
    exit 1
}
if ($null -eq $processInfo) {
    Write-Warning "O processo que possuia a porta 8765 desapareceu durante a verificacao."
    exit 1
}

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

$isRunner = $commandLine -match '(?i)(^|\s)-m\s+backend\.runner(\s|$)'
$isLegacyUvicorn = (
    $commandLine -match '(?i)(^|\s)-m\s+uvicorn(\s|$)' -and
    $commandLine -match '(?i)backend\.main:app' -and
    $commandLine -match '(?i)--port\s+8765'
)

if (-not $isExpectedPython -or (-not $isRunner -and -not $isLegacyUvicorn)) {
    Write-Warning "O PID da porta 8765 nao corresponde ao Python e ao comando da AlexIA. Nenhum processo sera terminado."
    exit 1
}

$recordedPid = 0
if (Test-Path $pidFile) {
    $rawPid = (Get-Content $pidFile -Raw).Trim()
    if ([int]::TryParse($rawPid, [ref]$recordedPid) -and $recordedPid -ne $serverPid) {
        Write-Warning "O PID registrado ($recordedPid) diverge do PID real da porta ($serverPid); sera usado somente o PID validado da porta."
    }
}

try {
    Stop-Process -Id $serverPid -Force -ErrorAction Stop
} catch {
    Write-Warning "Nao foi possivel encerrar o processo validado da API: $($_.Exception.Message)"
    exit 1
}

$stopped = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 250
    $stillRunning = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
    if ($null -eq $stillRunning) {
        $stopped = $true
        break
    }
}
if (-not $stopped) {
    Write-Warning "O processo $serverPid continua ativo. O arquivo PID foi preservado para nova tentativa."
    exit 1
}

Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
Write-Host "API da AlexIA encerrada."
