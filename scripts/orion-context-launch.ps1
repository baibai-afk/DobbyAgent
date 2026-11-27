param(
    [Parameter(Mandatory = $true)][string]$InstallDir,
    [Parameter(Mandatory = $true)][string]$Action,
    [string]$KbCollection = "",
    [string]$TemplateId = "",
    [string[]]$TargetPaths = @()
)

$ErrorActionPreference = "Stop"

function Write-LaunchLog {
    param([string]$Message)
    try {
        $log = Join-Path $env:TEMP "orion-context-launch.log"
        Add-Content -Path $log -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message)
    } catch {
        /* ignore logging failures */
    }
}

function Get-OrionExe {
    param([string]$Dir)
    $candidates = @(
        (Join-Path $Dir "Orion Agent.exe"),
        (Join-Path $Dir "orion-agent-desktop.exe")
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    throw "Orion Agent executable not found under: $Dir"
}

function Encode-PathsBase64Url {
    param([string[]]$InputPaths)
    $clean = @($InputPaths | Where-Object { $_ } | ForEach-Object { $_.Trim('"').Trim() } | Where-Object { $_ })
    if (-not $clean.Count) { throw "No paths provided" }
    $json = ConvertTo-Json -InputObject @($clean) -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($json)
    $b64 = [Convert]::ToBase64String($bytes)
    $b64.TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Quote-ProcessArg {
    param([string]$Value)
    if ($null -eq $Value) { return '""' }
    if ($Value -notmatch '[\s"]') { return $Value }
    return '"' + ($Value -replace '"', '\"') + '"'
}

try {
    $paths = @($TargetPaths | Where-Object { $_ } | ForEach-Object { $_.Trim('"').Trim() } | Where-Object { $_ })
    if (-not $paths.Count -and $Action -ne "kb_pick") {
        throw "No paths provided for action $Action"
    }

    $exe = Get-OrionExe -Dir $InstallDir
    $args = @("--context-action", $Action)
    if ($paths.Count) {
        $args += @("--context-paths", (Encode-PathsBase64Url -InputPaths $paths))
    }
    if ($KbCollection) {
        $args += @("--context-kb-collection", $KbCollection)
    }
    if ($TemplateId) {
        $args += @("--context-template-id", $TemplateId)
    }

    $argLine = ($args | ForEach-Object { Quote-ProcessArg $_ }) -join ' '
    Start-Process -FilePath $exe -ArgumentList $argLine -WindowStyle Normal | Out-Null
} catch {
    Write-LaunchLog $_.Exception.Message
    exit 1
}
