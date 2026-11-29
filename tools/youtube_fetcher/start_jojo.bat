@echo off
REM Start the JoJo/Tubi download detached so it survives tool-call timeouts.
REM Re-running is safe: yt-dlp's download_archive skips finished episodes.
cd /d "%~dp0"
if not exist "downloads\tubi\logs" mkdir "downloads\tubi\logs"
echo [%date% %time%] starting >> "downloads\tubi\logs\run.log"
(for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HHmmss"`) do set TS=%%i) 2>nul
python -u tubi_jojo.py %* >> "downloads\tubi\logs\latest.log" 2>&1
echo [%date% %time%] finished with code %ERRORLEVEL% >> "downloads\tubi\logs\run.log"
