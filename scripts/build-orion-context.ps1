param(
    [string]$OutputDir = ""
)

$ErrorActionPreference = "Stop"

$project = Join-Path $PSScriptRoot "..\tools\orion-context\OrionContext.csproj"
if (-not (Test-Path $project)) {
    Write-Warning "Missing project: $project"
    exit 0
}

if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Write-Host "dotnet SDK not found; skipping orion-context.exe build (PowerShell launcher remains available)."
    exit 0
}

try {
    & dotnet --version *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "dotnet SDK not usable; skipping orion-context.exe build (PowerShell launcher remains available)."
        exit 0
    }
} catch {
    Write-Host "dotnet SDK not usable; skipping orion-context.exe build (PowerShell launcher remains available)."
    exit 0
}

if (-not $OutputDir) {
    $OutputDir = Join-Path $PSScriptRoot "..\tools\orion-context\out"
}

dotnet publish $project -c Release -r win-x64 --self-contained false -o $OutputDir
if ($LASTEXITCODE -ne 0) {
    throw "dotnet publish failed with exit code $LASTEXITCODE"
}

$exe = Join-Path $OutputDir "orion-context.exe"
if (-not (Test-Path $exe)) {
    throw "Expected output missing: $exe"
}

Copy-Item $exe (Join-Path $PSScriptRoot "orion-context.exe") -Force
Write-Host "Built orion-context.exe -> $exe"
