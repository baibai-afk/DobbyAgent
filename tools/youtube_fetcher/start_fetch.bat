@echo off
REM Detached per-episode JoJo download. Safe to re-run: the archive skips finished episodes.
cd /d "%~dp0"
if not exist "downloads\tubi\logs" mkdir "downloads\tubi\logs"
echo ==== start %date% %time% ==== >> "downloads\tubi\logs\fetch.log"
python -u fetch_jojo.py %* >> "downloads\tubi\logs\fetch.log" 2>&1
echo ==== exit %errorlevel% %date% %time% ==== >> "downloads\tubi\logs\fetch.log"
