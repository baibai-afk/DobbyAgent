# Build a portable Python venv bundled with the Windows desktop installer.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$OutDir = Join-Path $Root "build\python-env"

Write-Host "==> Preparing bundled Python environment"
Write-Host "    Output: $OutDir"

if (Test-Path $OutDir) {
    Remove-Item -Recurse -Force $OutDir
}
New-Item -ItemType Directory -Force -Path (Split-Path $OutDir) | Out-Null

$Py = $null
foreach ($candidate in @("python", "py -3.11", "py -3.12", "py -3")) {
    try {
        if ($candidate -like "py*") {
            & py -3 -c "import sys; print(sys.executable)" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
                $Py = "py -3"
                break
            }
        } else {
            & python -c "import sys; print(sys.version)" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
                $Py = "python"
                break
            }
        }
    } catch {
        continue
    }
}

if (-not $Py) {
    Write-Error "Python 3.11+ not found. Install from https://www.python.org/downloads/"
}

Push-Location $Root
try {
    if ($Py -eq "py -3") {
        & py -3 -m venv $OutDir
        & (Join-Path $OutDir "Scripts\python.exe") -m pip install --upgrade pip wheel
        & (Join-Path $OutDir "Scripts\pip.exe") install ".[desktop]"
    } else {
        & python -m venv $OutDir
        & (Join-Path $OutDir "Scripts\python.exe") -m pip install --upgrade pip wheel
        & (Join-Path $OutDir "Scripts\pip.exe") install ".[desktop]"
    }

    if ($LASTEXITCODE -ne 0) {
        throw "pip install failed"
    }

    & (Join-Path $OutDir "Scripts\python.exe") -c "import agent.desktop.serve; print('agent.desktop OK')"
    if ($LASTEXITCODE -ne 0) {
        throw "agent.desktop import check failed"
    }

    Write-Host "==> Python environment ready"
} finally {
    Pop-Location
}
