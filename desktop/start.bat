@echo off
setlocal EnableExtensions

REM Orion Agent Desktop — one-click dev launcher (Windows)
cd /d "%~dp0"
set "DESKTOP=%CD%"
cd ..
set "ROOT=%CD%"
cd /d "%DESKTOP%"

echo.
echo ========================================
echo   Orion Agent Desktop
echo ========================================
echo.

REM --- Virtual environment (repo root) ---
if not exist "%ROOT%\.venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found.
    echo         Run setup.bat from the project root first.
    pause
    exit /b 1
)

set "VIRTUAL_ENV=%ROOT%\.venv"
set "PATH=%VIRTUAL_ENV%\Scripts;%PATH%"

REM --- Python desktop extra ---
python -c "import agent.desktop" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing Python desktop dependencies...
    cd /d "%ROOT%"
    python -m pip install -e ".[desktop]"
    if errorlevel 1 (
        echo [ERROR] pip install -e ".[desktop]" failed.
        pause
        exit /b 1
    )
    cd /d "%~dp0"
)

REM --- Node.js ---
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm not found. Install from https://nodejs.org/
    pause
    exit /b 1
)

if not exist "node_modules" (
    echo [INFO] Installing desktop npm dependencies...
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
echo   UI:   http://localhost:5173
echo   Close this window or press Ctrl+C to stop.
echo.

call npm run dev
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" echo [WARN] Exited with code %EXIT_CODE%
pause
endlocal
exit /b %EXIT_CODE%
