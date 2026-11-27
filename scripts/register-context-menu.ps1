param(
    [Parameter(Mandatory = $true)][string]$InstallDir,
    [string]$ConfigPath = "",
    [switch]$SkipUnregister
)

$ErrorActionPreference = "Stop"

$launchScript = Join-Path $PSScriptRoot "orion-context-launch.ps1"
if (-not (Test-Path $launchScript)) {
    throw "Missing launch script: $launchScript"
}

$contextHelperCandidates = @(
    (Join-Path $InstallDir "orion-context.exe"),
    (Join-Path $PSScriptRoot "orion-context.exe")
)
$contextHelper = $contextHelperCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $SkipUnregister) {
    & (Join-Path $PSScriptRoot "unregister-context-menu.ps1")
}

$config = @{
    enabled = $true
    builtIn = @{
        quick = $true
        code_audit = $true
        readme = $true
        batch_summary = $true
        kb_pick = $true
    }
    pinnedTemplates = @()
    kbCollections = @()
}

if ($ConfigPath -and (Test-Path $ConfigPath)) {
    try {
        $loaded = Get-Content $ConfigPath -Raw | ConvertFrom-Json
        if ($null -ne $loaded.enabled) { $config.enabled = [bool]$loaded.enabled }
        if ($loaded.builtIn) {
            foreach ($key in @("quick", "code_audit", "readme", "batch_summary", "kb_pick")) {
                if ($null -ne $loaded.builtIn.$key) {
                    $config.builtIn[$key] = [bool]$loaded.builtIn.$key
                }
            }
        }
        if ($loaded.pinnedTemplates) { $config.pinnedTemplates = @($loaded.pinnedTemplates) }
        if ($loaded.kbCollections) { $config.kbCollections = @($loaded.kbCollections) }
    } catch {
        Write-Warning "Failed to read config: $_"
    }
}

if (-not $config.enabled) {
    Write-Host "Context menu disabled in config."
    exit 0
}

$exeCandidates = @(
    (Join-Path $InstallDir "Orion Agent.exe"),
    (Join-Path $InstallDir "orion-agent-desktop.exe")
)
$icon = $exeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
$menuCmd = Join-Path $InstallDir "orion-context-menu.cmd"
$menuTemplate = Join-Path $PSScriptRoot "orion-context-menu.cmd"
if (-not (Test-Path $menuTemplate)) {
    throw "Missing menu launcher template: $menuTemplate"
}
Copy-Item -Path $menuTemplate -Destination $menuCmd -Force
if (-not (Test-Path $menuCmd)) {
    throw "Failed to install menu launcher: $menuCmd"
}
$iconPath = $null
if ($icon) {
    $iconPath = "$icon,0"
}

function New-LaunchCommand {
    param(
        [string]$Action,
        [string]$KbCollection = "",
        [string]$TemplateId = "",
        [switch]$Multi
    )
    $pathArg = if ($Multi) { '%*' } else { '"%1"' }

    if ($contextHelper) {
        $helperParts = @(
            "`"$contextHelper`"",
            "--install-dir", "`"$InstallDir`"",
            "--action", $Action
        )
        if ($KbCollection) {
            $helperParts += @("--kb-collection", "`"$KbCollection`"")
        }
        if ($TemplateId) {
            $helperParts += @("--template-id", "`"$TemplateId`"")
        }
        if ($Multi) {
            $helperParts += $pathArg
        } elseif ($pathArg) {
            $helperParts += $pathArg
        }
        return $helperParts -join ' '
    }

    if ($KbCollection) {
        return "`"$menuCmd`" kb `"$KbCollection`" $pathArg"
    }
    if ($TemplateId) {
        return "`"$menuCmd`" skill `"$TemplateId`" $pathArg"
    }
    return "`"$menuCmd`" $Action $pathArg"
}

function Register-ParentMenu {
    param([string]$TargetKey)
    if (Test-Path $TargetKey) {
        Remove-Item -Path $TargetKey -Recurse -Force
    }
    New-Item -Path $TargetKey -Force | Out-Null
    Set-ItemProperty -Path $TargetKey -Name "MUIVerb" -Value "Orion Agent" -Type String
    if ($iconPath) {
        Set-ItemProperty -Path $TargetKey -Name "Icon" -Value $iconPath -Type String
    }
}

function Register-NestedMenuItem {
    param(
        [string]$ParentKey,
        [string]$ShellName,
        [string]$Label,
        [string]$Command
    )
    $itemKey = Join-Path $ParentKey "shell\$ShellName"
    New-Item -Path $itemKey -Force | Out-Null
    Set-ItemProperty -Path $itemKey -Name "(Default)" -Value $Label -Type String
    if ($iconPath) {
        Set-ItemProperty -Path $itemKey -Name "Icon" -Value $iconPath -Type String
    }
    New-Item -Path "$itemKey\command" -Force | Out-Null
    Set-ItemProperty -Path "$itemKey\command" -Name "(Default)" -Value $Command -Type String
}

$menuItems = @()

if ($config.builtIn.quick) {
    $menuItems += @{
        ShellName = "OrionQuick"
        Label = "快速分析"
        Command = (New-LaunchCommand -Action "quick")
    }
}
if ($config.builtIn.code_audit) {
    $menuItems += @{
        ShellName = "OrionCodeAudit"
        Label = "代码审计"
        Command = (New-LaunchCommand -Action "code_audit" -Multi)
    }
}
if ($config.builtIn.readme) {
    $menuItems += @{
        ShellName = "OrionReadme"
        Label = "生成文档/Readme"
        Command = (New-LaunchCommand -Action "readme")
    }
}
if ($config.builtIn.batch_summary) {
    $menuItems += @{
        ShellName = "OrionBatchSummary"
        Label = "批量提取摘要"
        Command = (New-LaunchCommand -Action "batch_summary" -Multi)
    }
}
if ($config.builtIn.kb_pick) {
    $menuItems += @{
        ShellName = "OrionKbPick"
        Label = "使用知识库集合分析…"
        Command = (New-LaunchCommand -Action "kb_pick" -Multi)
    }
}

foreach ($coll in @($config.kbCollections)) {
    $name = [string]$coll
    if (-not $name.Trim()) { continue }
    $safe = ($name -replace '[^a-zA-Z0-9._-]', '_')
    $menuItems += @{
        ShellName = "OrionKb_$safe"
        Label = ("KB: " + $name)
        Command = (New-LaunchCommand -Action "kb" -KbCollection $name -Multi)
    }
}

foreach ($tpl in @($config.pinnedTemplates)) {
    if ($tpl.PSObject.Properties.Name -contains "enabled" -and -not $tpl.enabled) { continue }
    $tid = [string]$tpl.id
    $label = [string]$tpl.label
    if (-not $tid -or -not $label) { continue }
    $safe = ($tid -replace '[^a-zA-Z0-9._-]', '_')
    $menuItems += @{
        ShellName = "OrionSkill_$safe"
        Label = $label
        Command = (New-LaunchCommand -Action "skill" -TemplateId $tid -Multi)
    }
}

if (-not $menuItems.Count) {
    Write-Warning "No context menu items enabled."
    exit 0
}

$parentTargets = @(
    "HKCU:\Software\Classes\*\shell\OrionAgent",
    "HKCU:\Software\Classes\Directory\shell\OrionAgent"
)

foreach ($parent in $parentTargets) {
    Register-ParentMenu -TargetKey $parent
    foreach ($item in $menuItems) {
        Register-NestedMenuItem `
            -ParentKey $parent `
            -ShellName $item.ShellName `
            -Label $item.Label `
            -Command $item.Command
    }
}

$manifestDir = Join-Path $env:APPDATA "Orion Agent"
New-Item -ItemType Directory -Force -Path $manifestDir | Out-Null
$manifestPath = Join-Path $manifestDir "context-menu-ids.json"
@($menuItems | ForEach-Object { $_.ShellName }) | ConvertTo-Json | Set-Content -Path $manifestPath -Encoding UTF8

Write-Host "Registered Orion Agent context menu ($($menuItems.Count) nested items)."
