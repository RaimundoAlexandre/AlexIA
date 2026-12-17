param([switch]$Replace)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$project = Join-Path $root "Aplicativo\Launcher\AlexIA.Launcher.csproj"
$destination = Join-Path $root "AlexIA.exe"
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    throw "Instale o SDK .NET 10 somente na maquina de compilacao."
}
if ((Test-Path -LiteralPath $destination) -and -not $Replace) {
    throw "AlexIA.exe ja existe. Use -Replace somente para substituir o executavel."
}
$stage = Join-Path ([System.IO.Path]::GetTempPath()) ("alexia-launcher-" + [guid]::NewGuid().ToString("N"))
try {
    & dotnet publish $project -c Release -r win-x64 --self-contained true -o $stage
    if ($LASTEXITCODE -ne 0) { throw "Compilacao falhou." }
    $exe = Join-Path $stage "AlexIA.exe"
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Executavel ausente." }
    Copy-Item -LiteralPath $exe -Destination $destination -Force
    Get-FileHash -LiteralPath $destination -Algorithm SHA256
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
}
