@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM Orion Agent - install schedule daemon as Windows service (NSSM)
cd /d "%~dp0\.."

echo.
echo ========================================
echo   Orion Agent - Schedule Daemon Install
echo ========================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found. Run cli\setup.bat first.
    pause
    exit /b 1
)

set "NSSM="
where nssm >nul 2>&1 && set "NSSM=nssm"

if not defined NSSM (
    echo [ERROR] NSSM not found in PATH.
    echo.
    echo Download NSSM from https://nssm.cc/download
    echo Add nssm.exe to PATH, then re-run this script.
    echo.
    echo Manual run without service:
    echo   .venv\Scripts\activate
    echo   agent schedule daemon
    pause
    exit /b 1
)

if not exist ".agent\logs" mkdir ".agent\logs"

set "ROOT=%CD%"
set "PY=%ROOT%\.venv\Scripts\python.exe"
set "AGENT=%ROOT%\.venv\Scripts\agent.exe"
set "SVC=TaskAgentSchedule"
set "LOG_OUT=%ROOT%\.agent\logs\schedule-stdout.log"
set "LOG_ERR=%ROOT%\.agent\logs\schedule-stderr.log"
set "SRC=%ROOT%\src"

if not exist "%AGENT%" (
    echo [ERROR] agent.exe not found. Run cli\setup.bat or: pip install -e .
    pause
    exit /b 1
)

REM Stop existing service so agent.exe is not locked during repair
nssm stop "%SVC%" >nul 2>&1

echo Verifying agent CLI ...
set "PYTHONPATH=%SRC%"
"%AGENT%" schedule --help >nul 2>&1
if errorlevel 1 (
    echo [ERROR] agent schedule failed. Repairing editable install ...
    "%PY%" -m pip install -e "%ROOT%" >nul 2>&1
    "%AGENT%" schedule --help >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Still failing. Try:
        echo   nssm stop %SVC%
        echo   pip install -e .
        echo   install-daemon.bat
        pause
        exit /b 1
    )
)

echo Installing service "%SVC%" ...
echo   Agent:  %AGENT%
echo   Args:   schedule daemon
echo   CWD:    %ROOT%
echo   PYTHONPATH=%SRC%
echo   Logs:   .agent\logs\
echo.

nssm remove "%SVC%" confirm >nul 2>&1

nssm install "%SVC%" "%AGENT%" "schedule" "daemon"
if errorlevel 1 (
    echo [ERROR] nssm install failed.
    pause
    exit /b 1
)

nssm set "%SVC%" AppDirectory "%ROOT%"
nssm set "%SVC%" AppStdout "%LOG_OUT%"
nssm set "%SVC%" AppStderr "%LOG_ERR%"
nssm set "%SVC%" AppRotateFiles 1
nssm set "%SVC%" AppRotateBytes 1048576
nssm set "%SVC%" DisplayName "Orion Agent Schedule Daemon"
nssm set "%SVC%" Description "Runs agent schedule daemon for cron jobs"
nssm set "%SVC%" Start SERVICE_AUTO_START
nssm set "%SVC%" AppEnvironmentExtra "PYTHONPATH=%SRC%"

nssm start "%SVC%"
if errorlevel 1 (
    echo [WARN] Service installed but start failed. Check logs in .agent\logs\
) else (
    echo Service started successfully.
)

echo.
echo Commands:
echo   nssm status %SVC%
echo   nssm stop %SVC%
echo   nssm restart %SVC%
echo.
pause
