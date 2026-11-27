@echo off
REM ============================================================
REM  download-now.bat  -  manually trigger the daily top-5 download
REM
REM  Usage:
REM    download-now.bat                       download all keywords
REM    download-now.bat minecraft valorant    download specific keywords only
REM    download-now.bat --dry                 dry run: show picks and skipped reasons, no download
REM ============================================================
setlocal
cd /d "%~dp0"

REM ---- refuse to run if another instance is already downloading ----
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*daily_top5*' }) { exit 1 }" >nul 2>&1
if errorlevel 1 (
    echo [!] Another daily_top5 download is already running. Please wait for it to finish.
    if not defined YTF_NO_PAUSE pause
    exit /b 1
)

REM ---- run the downloader (all keywords, or only the ones passed as args) ----
echo Starting download... this can take a long time. Log: downloads\daily_top5\last_run.log
echo.
py -3.12 daily_top5.py %*
set RC=%errorlevel%

echo.
echo ===== last_run.log (tail) =====
powershell -NoProfile -Command "if (Test-Path 'downloads\daily_top5\last_run.log') { Get-Content 'downloads\daily_top5\last_run.log' -Tail 30 }"

echo.
if %RC%==0 (
    echo Done.
) else (
    echo Finished with errors (exit code %RC%). Check the log above.
)

if not defined YTF_NO_PAUSE pause
exit /b %RC%
