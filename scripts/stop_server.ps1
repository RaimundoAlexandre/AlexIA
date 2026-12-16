# Encerra o modelo e depois a API, verificando a identidade do processo da porta 8765.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root "Logs\server.pid"
$python = Join-Path $root ".venv\Scripts\python.exe"
$venvConfig = Join-Path $root ".venv\pyvenv.cfg"
$url = "http://127.0.0.1:8765"

# Em alguns Windows, o CIM informa o executável-base do Python, embora a
# linha de comando preserve o caminho do python.exe da .venv. Valida os dois
# caminhos usando o pyvenv.cfg, sem relaxar a identificação do processo.
$expectedPython = [System.IO.Path]::GetFullPath($python)
$expectedBasePython = $null
try {
    if (-not (Test-Path -LiteralPath $venvConfig -PathType Leaf)) {
        throw "Arquivo .venv\pyvenv.cfg nao encontrado."
    }

    $configLines = @(Get-Content -LiteralPath $venvConfig -ErrorAction Stop)
    $executableSetting = $configLines |
        Where-Object { $_ -match '^\s*executable\s*=' } |
        Select-Object -First 1

    if ($executableSetting -and
        $executableSetting -match '^\s*executable\s*=\s*(.+?)\s*$') {
        $expectedBasePython = $Matches[1].Trim()
    } else {
        $homeSetting = $configLines |
            Where-Object { $_ -match '^\s*home\s*=' } |
            Select-Object -First 1

        if ($homeSetting -and
            $homeSetting -match '^\s*home\s*=\s*(.+?)\s*$') {
            $expectedBasePython = Join-Path $Matches[1].Trim() "python.exe"
        }
    }

    if ([string]::IsNullOrWhiteSpace($expectedBasePython)) {
        throw "O pyvenv.cfg nao informa o executavel-base do ambiente virtual."
    }
    if (-not [System.IO.Path]::IsPathRooted($expectedBasePython)) {
        throw "O caminho do executavel-base no pyvenv.cfg nao e absoluto."
    }

    $expectedBasePython = [System.IO.Path]::GetFullPath($expectedBasePython)
} catch {
    Write-Warning "Nao foi possivel validar o ambiente Python da AlexIA: $($_.Exception.Message). Nenhum processo sera terminado."
    exit 1
}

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

$actualExecutable = [string]$processInfo.ExecutablePath
$commandLine = [string]$processInfo.CommandLine
$isExpectedBasePython = $false
if (-not [string]::IsNullOrWhiteSpace($actualExecutable)) {
    try {
        $actualExecutable = [System.IO.Path]::GetFullPath($actualExecutable.Trim('"'))
        $isExpectedBasePython = $actualExecutable -ieq $expectedBasePython
    } catch {
        $isExpectedBasePython = $false
    }
}

# Confirma que o primeiro argumento da linha de comando e exatamente o
# interpretador da .venv. O executavel-base sozinho nao identifica a AlexIA.
$pythonArguments = $null
$isExpectedInvocation = $false
if (-not [string]::IsNullOrWhiteSpace($commandLine)) {
    $trimmedCommandLine = $commandLine.TrimStart()
    $quotedExpectedPython = '"' + $expectedPython + '"'

    if ($trimmedCommandLine.StartsWith(
        $quotedExpectedPython,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        $pythonArguments = $trimmedCommandLine.Substring($quotedExpectedPython.Length).TrimStart()
        $isExpectedInvocation = $true
    } elseif ($trimmedCommandLine.StartsWith(
        $expectedPython,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        $nextIndex = $expectedPython.Length
        if (
            $trimmedCommandLine.Length -gt $nextIndex -and
            [char]::IsWhiteSpace($trimmedCommandLine[$nextIndex])
        ) {
            $pythonArguments = $trimmedCommandLine.Substring($nextIndex).TrimStart()
            $isExpectedInvocation = $true
        }
    }
}

$isExpectedPython = $isExpectedBasePython -and $isExpectedInvocation
$isRunner = $pythonArguments -match '(?i)^-m\s+backend\.runner(\s|$)'
$isLegacyUvicorn = (
    $pythonArguments -match '(?i)^-m\s+uvicorn(\s|$)' -and
    $pythonArguments -match '(?i)(^|\s)backend\.main:app(\s|$)' -and
    $pythonArguments -match '(?i)(^|\s)--port\s+8765(\s|$)'
)

if (-not $isExpectedPython -or (-not $isRunner -and -not $isLegacyUvicorn)) {
    Write-Warning "O PID da porta 8765 nao corresponde ao Python-base, ao interpretador da .venv e ao comando da AlexIA. Nenhum processo sera terminado."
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
