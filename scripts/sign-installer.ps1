# Sign Orion Agent Windows installer (requires code signing certificate).
# Usage:
#   $env:SIGNTOOL_CERT = "MyCertThumbprintOrPath"
#   .\scripts\sign-installer.ps1 -InstallerPath "release\Orion Agent Setup 0.2.0.exe"

param(
  [string]$InstallerPath = "release\Orion Agent Setup 0.2.0.exe"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root $InstallerPath
if (-not (Test-Path $exe)) {
  throw "Installer not found: $exe"
}

$cert = $env:SIGNTOOL_CERT
if (-not $cert) {
  throw "Set SIGNTOOL_CERT to your Authenticode certificate thumbprint or PFX path before signing."
}

$signtool = Get-Command signtool.exe -ErrorAction SilentlyContinue
if (-not $signtool) {
  throw "signtool.exe not found. Install Windows SDK or Visual Studio Build Tools."
}

& $signtool.Source sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a /f $cert $exe
Write-Host "Signed: $exe"
