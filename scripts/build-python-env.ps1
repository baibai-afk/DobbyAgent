# Build a portable Python venv bundled with the Windows desktop installer.
param(
  [switch]$Fresh
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$OutDir = Join-Path $Root "build\python-env"
$HashFile = Join-Path $OutDir ".build-hash"

function Get-SourceHash {
  $parts = @(
    (Get-FileHash (Join-Path $Root "pyproject.toml") -Algorithm SHA256).Hash
  )
  Get-ChildItem -Path (Join-Path $Root "src\agent") -Filter "*.py" -Recurse -File |
    Sort-Object FullName |
    ForEach-Object { $parts += (Get-FileHash $_.FullName -Algorithm SHA256).Hash }
  $combined = ($parts -join "`n")
  return [BitConverter]::ToString(
    [System.Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($combined))
  ).Replace("-", "").ToLowerInvariant()
}

$sourceHash = Get-SourceHash
$venvPython = Join-Path $OutDir "Scripts\python.exe"

if (-not $Fresh -and (Test-Path $venvPython) -and (Test-Path $HashFile)) {
  $savedHash = (Get-Content $HashFile -Raw).Trim()
  if ($savedHash -eq $sourceHash) {
    Write-Host "==> Python environment cache hit ($OutDir)"
    Push-Location $Root
    try {
      & $venvPython -m pip install -e ".[desktop,web]" -q
      if ($LASTEXITCODE -ne 0) { throw "pip install -e failed on cache hit" }
      & $venvPython -c "import agent.desktop.serve; print('agent.desktop OK')"
      if ($LASTEXITCODE -ne 0) { throw "agent.desktop import check failed" }
      Write-Host "==> Python environment ready (cached)"
      exit 0
    } finally {
      Pop-Location
    }
  }
}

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
    & (Join-Path $OutDir "Scripts\pip.exe") install ".[desktop,web]"
  } else {
    & python -m venv $OutDir
    & (Join-Path $OutDir "Scripts\python.exe") -m pip install --upgrade pip wheel
    & (Join-Path $OutDir "Scripts\pip.exe") install ".[desktop,web]"
  }

  if ($LASTEXITCODE -ne 0) {
    throw "pip install failed"
  }

  Write-Host "==> Installing Playwright Chromium (may download ~150MB)..."
  $BrowsersPath = Join-Path $OutDir "playwright-browsers"
  New-Item -ItemType Directory -Force -Path $BrowsersPath | Out-Null
  $env:PLAYWRIGHT_BROWSERS_PATH = $BrowsersPath
  & (Join-Path $OutDir "Scripts\python.exe") -m playwright install chromium
  Remove-Item Env:PLAYWRIGHT_BROWSERS_PATH -ErrorAction SilentlyContinue
  if ($LASTEXITCODE -ne 0) {
    Write-Warning "Playwright chromium install failed; run 'python -m playwright install chromium' manually"
  }

  & (Join-Path $OutDir "Scripts\python.exe") -c "import agent.desktop.serve; print('agent.desktop OK')"
  if ($LASTEXITCODE -ne 0) {
    throw "agent.desktop import check failed"
  }

  Set-Content -Path $HashFile -Value $sourceHash -NoNewline
  Write-Host "==> Python environment ready"
} finally {
  Pop-Location
}
