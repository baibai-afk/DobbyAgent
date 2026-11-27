$ErrorActionPreference = "Stop"

Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

public static class ForegroundWindowNative
{
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowTextW(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
}
"@

$hwnd = [ForegroundWindowNative]::GetForegroundWindow()
if ($hwnd -eq [IntPtr]::Zero) {
    Write-Error "No foreground window"
    exit 1
}

$sb = New-Object System.Text.StringBuilder 2048
[void][ForegroundWindowNative]::GetWindowTextW($hwnd, $sb, $sb.Capacity)
$title = $sb.ToString()

$windowPid = 0
[void][ForegroundWindowNative]::GetWindowThreadProcessId($hwnd, [ref]$windowPid)
if ($windowPid -le 0) {
    Write-Error "Could not resolve foreground process id"
    exit 1
}

$processName = ""
$exePath = ""
try {
    $proc = Get-Process -Id $windowPid -ErrorAction Stop
    $processName = [string]$proc.ProcessName
    if ($proc.Path) {
        $exePath = [string]$proc.Path
    }
} catch {
    $processName = ""
}

$result = [ordered]@{
    windowTitle = $title
    processName = $processName
    exePath       = $exePath
    pid           = [int]$windowPid
}

$result | ConvertTo-Json -Compress
