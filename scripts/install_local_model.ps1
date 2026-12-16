$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$root = Split-Path -Parent $PSScriptRoot
$runtimeDir = Join-Path $root "Aplicativo\Runtime\llama.cpp"
$modelDir = Join-Path $root "Modelos\Geral"
$tempDir = Join-Path $root "data\cache\llama-install"
$modelPath = Join-Path $modelDir "Qwen3-8B-Q4_K_M.gguf"
$modelPartial = "$modelPath.partial"
$modelUrl = "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf?download=true"
$modelSha256 = "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"

function Download-Resumable([string]$Url, [string]$Destination) {
    $curl = Get-Command "curl.exe" -ErrorAction SilentlyContinue
    if ($null -eq $curl) { throw "curl.exe não foi encontrado. No Windows 10/11 ele normalmente já está disponível." }
    & $curl.Source --location --fail --retry 5 --retry-delay 3 --continue-at - --output $Destination $Url
    if ($LASTEXITCODE -ne 0) {
        throw "Download interrompido (código $LASTEXITCODE). O arquivo parcial foi mantido. Execute o instalador novamente para continuar."
    }
}

function Verify-AssetDigest($Asset, [string]$Path) {
    if ($Asset.digest -and $Asset.digest.StartsWith("sha256:")) {
        $actual = (Get-FileHash -Path $Path -Algorithm SHA256).Hash.ToLowerInvariant()
        $expected = $Asset.digest.Substring(7).ToLowerInvariant()
        if ($actual -ne $expected) { throw "A verificação SHA-256 falhou para $($Asset.name)." }
    }
}

function Download-ReleaseAsset($Asset, [string]$Destination) {
    if (Test-Path $Destination) { Remove-Item $Destination -Force }
    Write-Host "Baixando $($Asset.name)..."
    Download-Resumable $Asset.browser_download_url $Destination
    Verify-AssetDigest $Asset $Destination
}

New-Item -ItemType Directory -Force -Path $runtimeDir,$modelDir,$tempDir | Out-Null

# Verifica espaço e sistema de arquivos antes dos downloads grandes.
$driveRoot = [System.IO.Path]::GetPathRoot($root)
$driveLetter = $driveRoot.Substring(0,1)
try {
    $volume = Get-Volume -DriveLetter $driveLetter
    if ($volume.FileSystem -eq "FAT32") {
        throw "A unidade $driveLetter usa FAT32, que não aceita o GGUF com mais de 4 GB. Use NTFS ou exFAT. O instalador não formata unidades."
    }
    if ($volume.SizeRemaining -lt 8GB) {
        throw "Espaço livre insuficiente. Libere pelo menos 8 GB antes da instalação."
    }
} catch {
    if ($_.Exception.Message -like "*FAT32*" -or $_.Exception.Message -like "*Espaço livre*") { throw }
    Write-Warning "Não foi possível verificar o volume automaticamente. Confirme que há pelo menos 8 GB livres."
}

# 1) Encontra a release oficial mais recente que publica os dois ZIPs necessários.
$runtimeMarker = Join-Path $runtimeDir "runtime-version.txt"
$serverExe = Get-ChildItem -Path $runtimeDir -Filter "llama-server.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $serverExe -or -not (Test-Path $runtimeMarker)) {
    Write-Host "[1/2] Consultando releases oficiais do llama.cpp..."
    $releases = Invoke-RestMethod -Uri "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30" -Headers @{ "User-Agent" = "AlexIA-Installer" }
    $selectedRelease = $null
    $mainAsset = $null
    $cudartAsset = $null

    foreach ($release in $releases) {
        $candidateMain = $release.assets | Where-Object { $_.name -match '^llama-b\d+-bin-win-cuda-12\.4-x64\.zip$' } | Select-Object -First 1
        $candidateCuda = $release.assets | Where-Object { $_.name -match '^cudart-llama-bin-win-cuda-12\.4-x64\.zip$' } | Select-Object -First 1
        if ($null -ne $candidateMain -and $null -ne $candidateCuda) {
            $selectedRelease = $release
            $mainAsset = $candidateMain
            $cudartAsset = $candidateCuda
            break
        }
    }

    if ($null -eq $selectedRelease) {
        throw "Não encontrei uma release oficial com os pacotes Windows x64 CUDA 12.4 e cudart. Consulte https://github.com/ggml-org/llama.cpp/releases."
    }

    Write-Host "Release selecionada: $($selectedRelease.tag_name)"
    $mainZip = Join-Path $tempDir $mainAsset.name
    $cudaZip = Join-Path $tempDir $cudartAsset.name
    $mainExtract = Join-Path $tempDir "runtime-main"
    $cudaExtract = Join-Path $tempDir "runtime-cudart"

    Download-ReleaseAsset $mainAsset $mainZip
    Download-ReleaseAsset $cudartAsset $cudaZip

    if (Test-Path $mainExtract) { Remove-Item $mainExtract -Recurse -Force }
    if (Test-Path $cudaExtract) { Remove-Item $cudaExtract -Recurse -Force }
    Expand-Archive -Path $mainZip -DestinationPath $mainExtract -Force
    Expand-Archive -Path $cudaZip -DestinationPath $cudaExtract -Force

    $foundServer = Get-ChildItem -Path $mainExtract -Filter "llama-server.exe" -Recurse | Select-Object -First 1
    if ($null -eq $foundServer) { throw "O pacote principal não contém llama-server.exe." }

    # Mantém os arquivos e subpastas que acompanham o executável.
    Get-ChildItem -Path $foundServer.Directory.FullName -Force |
        Copy-Item -Destination $runtimeDir -Recurse -Force

    # O release separa as DLLs CUDA em outro ZIP; elas precisam estar acessíveis ao executável.
    $cudaDlls = Get-ChildItem -Path $cudaExtract -Filter "*.dll" -Recurse -File
    if (-not $cudaDlls) { throw "O pacote cudart não contém DLLs." }
    foreach ($dll in $cudaDlls) {
        Copy-Item -Path $dll.FullName -Destination $runtimeDir -Force
    }

    Set-Content -Path (Join-Path $runtimeDir "runtime-version.txt") -Value $selectedRelease.tag_name -Encoding UTF8
    Remove-Item $mainExtract,$cudaExtract -Recurse -Force
    Remove-Item $mainZip,$cudaZip -Force
}

# 2) Baixa o GGUF oficial. curl --continue-at preserva o download parcial entre tentativas.
$validModel = $false
if (Test-Path $modelPath) {
    $currentModel = Get-Item $modelPath
    if ($currentModel.Length -ge 4500000000) {
        $actualModelHash = (Get-FileHash -Path $modelPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actualModelHash -eq $modelSha256) { $validModel = $true }
        else { throw "O modelo existente não passou na verificação SHA-256. Faça uma cópia antes de remover o arquivo e execute o instalador novamente." }
    } else {
        throw "Existe um arquivo de modelo incompleto em $modelPath. Faça uma cópia dele, remova-o manualmente e execute novamente."
    }
}

if (-not $validModel) {
    Write-Host "[2/2] Baixando Qwen3 8B Q4_K_M (5,03 GB). O download pode demorar."
    Download-Resumable $modelUrl $modelPartial
    if ((Get-Item $modelPartial).Length -lt 4500000000) {
        throw "O arquivo baixado ficou menor que o esperado. O parcial foi preservado para nova tentativa."
    }
    $actualModelHash = (Get-FileHash -Path $modelPartial -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualModelHash -ne $modelSha256) {
        Remove-Item $modelPartial -Force
        throw "O SHA-256 do modelo não corresponde ao arquivo oficial. O parcial foi descartado; execute novamente o instalador para baixar outra cópia."
    }
    Move-Item -Path $modelPartial -Destination $modelPath -Force
}

$serverExe = Get-ChildItem -Path $runtimeDir -Filter "llama-server.exe" -Recurse | Select-Object -First 1
if ($null -eq $serverExe) { throw "llama-server.exe não foi localizado depois da instalação." }

Write-Host ""
Write-Host "Instalação concluída:"
Write-Host "Runtime: $($serverExe.FullName)"
Write-Host "Modelo: $modelPath"
Write-Host "Execute Iniciar_AlexIA.bat, selecione Modelo local nas Configurações e envie uma mensagem."
