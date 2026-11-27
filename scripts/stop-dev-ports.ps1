# Stop processes listening on Orion dev ports (8770 API, 8780 Vite).
param(
    [int[]] $Ports = @(8770, 8780)
)

$ErrorActionPreference = "SilentlyContinue"
$stopped = New-Object System.Collections.Generic.HashSet[int]

foreach ($port in $Ports) {
    $listeners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($conn in $listeners) {
        $processId = [int]$conn.OwningProcess
        if ($processId -le 0 -or $stopped.Contains($processId)) { continue }
        $proc = Get-Process -Id $processId -ErrorAction SilentlyContinue
        if (-not $proc) { continue }
        $name = $proc.ProcessName
        if ($name -notin @("node", "electron", "python")) {
            Write-Host "[WARN] Port $port is used by $name (PID $processId); not stopping."
            continue
        }
        Write-Host "[INFO] Stopping $name (PID $processId) on port $port..."
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
        [void]$stopped.Add($processId)
    }
}

if ($stopped.Count -gt 0) {
    Start-Sleep -Milliseconds 400
}
