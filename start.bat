@echo off&setlocal EnableExtensions

REM Orion Agent Desktop - one-click dev launcher (Windows)
cd /d "%~dp0"
set "ROOT=%CD%"

echo.
echo ========================================
echo   Orion Agent Desktop
echo ========================================
echo.

REM --- Virtual environment ---
if not exist "%ROOT%\.venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found.
    echo         Run cli\setup.bat first.
    pause
    exit /b 1
)

set "VIRTUAL_ENV=%ROOT%\.venv"
set "PATH=%VIRTUAL_ENV%\Scripts;%PATH%"

REM --- Python desktop extra ---
python -c "import agent.desktop" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing Python desktop dependencies...
    python -m pip install -e ".[desktop]"
    if errorlevel 1 (
        echo [ERROR] pip install -e ".[desktop]" failed.
        pause
        exit /b 1
    )
)

REM --- Node.js ---
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm not found. Install from https://nodejs.org/
    pause
    exit /b 1
)

if not exist "node_modules" (
    echo [INFO] Installing npm dependencies...
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install failed.
        pause
        exit /b 1
    )
)

if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend npm dependencies...
    call npm install --prefix frontend
    if errorlevel 1 (
        echo [ERROR] frontend npm install failed.
        pause
        exit /b 1
    )
)

if not exist "electron\dist\main.js" (
    echo [INFO] Building Electron main process...
    call npm run build:electron
    if errorlevel 1 (
        echo [ERROR] Electron build failed.
        pause
        exit /b 1
    )
)

echo.
echo Starting API + Vite + Electron...
echo   API:  http://127.0.0.1:8770
echo   UI:   http://localhost:8780
echo   Close this window or press Ctrl+C to stop.
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\stop-dev-ports.ps1"

call npm run dev
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" echo [WARN] Exited with code %EXIT_CODE%
pause
endlocal
exit /b %EXIT_CODE%
