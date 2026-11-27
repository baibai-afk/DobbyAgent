@echo off

setlocal EnableExtensions



REM Build Orion Agent Windows installer (NSIS)

cd /d "%~dp0"

set "ROOT=%CD%"



echo.

echo ========================================

echo   Orion Agent - Windows Pack

echo ========================================

echo.



where npm >nul 2>&1

if errorlevel 1 (

    echo [ERROR] Node.js / npm not found. Install from https://nodejs.org/

    pause

    exit /b 1

)



where python >nul 2>&1

if errorlevel 1 (

    where py >nul 2>&1

    if errorlevel 1 (

        echo [ERROR] Python 3.11+ not found.

        pause

        exit /b 1

    )

)



if not exist "node_modules" (

    echo [INFO] npm install...

    call npm install

    if errorlevel 1 exit /b 1

)



if not exist "frontend\node_modules" (

    echo [INFO] frontend npm install...

    call npm install --prefix frontend

    if errorlevel 1 exit /b 1

)



echo [INFO] Building UI + Electron...

call npm run build

if errorlevel 1 (

    echo [ERROR] npm run build failed.

    pause

    exit /b 1

)



echo [INFO] Building bundled Python backend (may take a few minutes)...

powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\build-python-env.ps1"

if errorlevel 1 (

    echo [ERROR] Python env build failed.

    pause

    exit /b 1

)



echo [INFO] Building orion-context helper (optional, requires .NET SDK)...

powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\build-orion-context.ps1"



echo [INFO] Running electron-builder...

set CSC_IDENTITY_AUTO_DISCOVERY=false

call npx electron-builder --win --publish never

set "EXIT_CODE=%ERRORLEVEL%"



echo.

if "%EXIT_CODE%"=="0" (

    echo [OK] Output folder: %ROOT%\release\

    echo       - Orion Agent Setup *.exe  ^(installer^)

) else (

    echo [ERROR] electron-builder failed with code %EXIT_CODE%

)

pause

exit /b %EXIT_CODE%

