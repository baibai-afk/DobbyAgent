@echo off
rem Force-stop the YouTube Fetcher server.
rem
rem Why this exists: closing the server window with the X button does not always
rem kill uvicorn's python child. The socket then stays bound and the next start
rem fails with
rem   [Errno 10048] error while attempting to bind on address ('0.0.0.0', 8080)
rem Double-click this script to take the port back, or call
rem   stop.bat --quiet
rem from another script (demo.bat does that for the instance it auto-started).
setlocal
cd /d "%~dp0"
if not defined YTF_PORT set "YTF_PORT=8080"
set "QUIET="
if /i "%~1"=="--quiet" set "QUIET=1"

call :kill_port
call :kill_by_cmdline

rem A killed listener releases the socket almost immediately, but give Windows a
rem moment rather than racing the next bind.
set /a STOP_TRY=0
:stop_wait
ping -n 2 127.0.0.1 >nul
set "BUSY="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /i "LISTENING" ^| findstr /c:":%YTF_PORT% "') do if not defined BUSY set "BUSY=%%P"
if not defined BUSY goto stop_done
set /a STOP_TRY+=1
if %STOP_TRY% lss 5 goto stop_wait
echo [fail] port %YTF_PORT% is still held by PID %BUSY%.
echo        Try: taskkill /f /t /pid %BUSY%
echo        Or start on another port:   set YTF_PORT=8081 ^&^& start.bat
if not defined QUIET pause
exit /b 1

:stop_done
echo [ok] port %YTF_PORT% is free - no youtube-fetcher process left running.
if not defined QUIET (
    echo.
    echo You can close this window, then start the server again with start.bat.
    pause
)
exit /b 0

rem ---------------------------------------------------------------------------
:kill_port
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /i "LISTENING" ^| findstr /c:":%YTF_PORT% "') do (
    echo [stop] killing PID %%P ^(listener on port %YTF_PORT%^) ...
    taskkill /f /t /pid %%P >nul 2>nul
)
goto :eof

rem Anything python still running our app module, even if /t missed it because
rem the listener had already been torn down but the process kept going.
:kill_by_cmdline
for /f "tokens=*" %%P in ('powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like python* -and $_.CommandLine -match uvicorn } | Select-Object -ExpandProperty ProcessId" 2^>nul') do (
    echo [stop] killing PID %%P ^(youtube_fetcher process^) ...
    taskkill /f /t /pid %%P >nul 2>nul
)
goto :eof
