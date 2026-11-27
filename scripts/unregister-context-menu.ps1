$ErrorActionPreference = "Stop"

function Get-ContextMenuManifestPath {
    return Join-Path $env:APPDATA "Orion Agent\context-menu-ids.json"
}

function Get-StaticContextMenuIds {
    return @(
        "OrionAgent.Quick",
        "OrionAgent.CodeAudit",
        "OrionAgent.Readme",
        "OrionAgent.BatchSummary",
        "OrionAgent.KbPick"
    )
}

function Read-RegisteredContextMenuIds {
    $ids = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($id in Get-StaticContextMenuIds) { [void]$ids.Add($id) }
    $manifest = Get-ContextMenuManifestPath
    if (Test-Path $manifest) {
        try {
            $loaded = Get-Content $manifest -Raw | ConvertFrom-Json
            foreach ($id in @($loaded)) {
                if ($id) { [void]$ids.Add([string]$id) }
            }
        } catch {
            Write-Warning "Failed to read context menu manifest: $_"
        }
    }
    return @($ids)
}

$targets = @(
    "HKCU:\Software\Classes\*\shell\OrionAgent",
    "HKCU:\Software\Classes\Directory\shell\OrionAgent"
)

foreach ($t in $targets) {
    $regPath = ($t -replace '^HKCU:\\', 'HKCU\')
    cmd /c "reg delete `"$regPath`" /f" | Out-Null
}

$store = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\CommandStore\shell"
foreach ($id in Read-RegisteredContextMenuIds) {
    $key = Join-Path $store $id
    if (Test-Path $key) {
        Remove-Item -Path $key -Recurse -Force -ErrorAction SilentlyContinue
    }
    cmd /c "reg delete `"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\CommandStore\shell\$id`" /f" | Out-Null
}

$manifest = Get-ContextMenuManifestPath
if (Test-Path $manifest) {
    Remove-Item -Path $manifest -Force -ErrorAction SilentlyContinue
}

Write-Host "Unregistered Orion Agent context menu."
