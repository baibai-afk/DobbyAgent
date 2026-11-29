"""Stop the background JoJo downloader.

Two launchers can start downloads: start_fetch.bat (fetch_jojo.py, the current
per-episode downloader) and start_jojo.bat (tubi_jojo.py, the older whole-series
one). Both match TARGETS so this stops whichever is running.
"""

import json
import os
import subprocess
import sys

ME = str(os.getpid())

# Script names that start a download; keep in sync with the .bat launchers.
TARGETS = ("fetch_jojo", "tubi_jojo")


def main():
    # wmic is removed on Windows 11; use CIM via PowerShell instead.
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" "
        "| Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    q = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True, text=True,
    )
    if q.returncode != 0:
        print(f"powershell query failed: {(q.stderr or '').strip()[:300]}")
        return 1
    raw = (q.stdout or "").strip()
    try:
        procs = json.loads(raw) if raw else []
    except json.JSONDecodeError as exc:
        print(f"could not parse process list: {exc}; raw={raw[:200]}")
        return 1
    if isinstance(procs, dict):
        procs = [procs]
    killed = 0
    for p in procs:
        cmd = p.get("CommandLine") or ""
        if not any(t in cmd for t in TARGETS):
            continue
        pid = str(p.get("ProcessId") or "")
        if not pid.isdigit() or pid == ME:
            continue
        r = subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True, text=True)
        print(f"killed {pid} (rc={r.returncode}): {cmd.strip()[:90]}")
        killed += 1
    print(f"killed {killed} process(es)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
