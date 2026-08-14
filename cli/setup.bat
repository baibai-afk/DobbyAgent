@echo off

setlocal EnableExtensions EnableDelayedExpansion



REM Orion Agent — one-click environment setup (Windows)

cd /d "%~dp0\.."



REM --- Parse flags and optional extras (kb, dashboard, docs) ---

set "EXTRAS=web"

set "SKIP_PAUSE=0"

set "SKIP_PLAYWRIGHT=0"

set "SKIP_CONFIGURE=0"

set "CONFIGURE_NONINTERACTIVE=0"



if /i "%SETUP_NOPAUSE%"=="1" set "SKIP_PAUSE=1"



:parse_args

if "%~1"=="" goto args_done

if /i "%~1"=="/nopause" set "SKIP_PAUSE=1" & shift & goto parse_args

if /i "%~1"=="/ci" (

    set "SKIP_PAUSE=1"

    set "SKIP_PLAYWRIGHT=1"

    set "CONFIGURE_NONINTERACTIVE=1"

    shift

    goto parse_args

)

if /i "%~1"=="/skip-playwright" set "SKIP_PLAYWRIGHT=1" & shift & goto parse_args

if /i "%~1"=="/skip-configure" set "SKIP_CONFIGURE=1" & shift & goto parse_args

if /i "%~1"=="kb" call :append_extra kb & shift & goto parse_args

if /i "%~1"=="dashboard" call :append_extra dashboard & shift & goto parse_args

if /i "%~1"=="docs" call :append_extra docs & shift & goto parse_args

echo [WARN] Unknown argument: %~1

shift

goto parse_args



:args_done



echo.

echo ========================================

echo   Orion Agent - Environment Setup

echo ========================================

echo   Project: %CD%

echo   Extras: [%EXTRAS%]

echo.



REM --- Python 3.11+ ---

set "PY="

where py >nul 2>&1 && (

    for %%V in (3.13 3.12 3.11) do (

        if not defined PY py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"

    )

)

if not defined PY (

    where python >nul 2>&1 && set "PY=python"

)

if not defined PY (

    echo [ERROR] Python 3.11+ not found. Install from https://www.python.org/downloads/

    echo         Check "Add python.exe to PATH" during installation.

    if "%SKIP_PAUSE%"=="0" pause

    exit /b 1

)



echo [1/7] Python: %PY%

%PY% -c "import sys; assert sys.version_info[:2] >= (3, 11), 'need 3.11+'" 2>nul

if errorlevel 1 (

    echo [ERROR] Python 3.11 or newer is required.

    if "%SKIP_PAUSE%"=="0" pause

    exit /b 1

)



REM --- Virtual environment ---

echo [2/7] Virtual environment (.venv)...

if not exist ".venv\Scripts\python.exe" (

    %PY% -m venv .venv

    if errorlevel 1 (

        echo [ERROR] Failed to create virtual environment.

        if "%SKIP_PAUSE%"=="0" pause

        exit /b 1

    )

)

call ".venv\Scripts\activate.bat"

if errorlevel 1 (

    echo [ERROR] Failed to activate virtual environment.

    if "%SKIP_PAUSE%"=="0" pause

    exit /b 1

)



REM --- Dependencies ---

echo [3/7] Installing dependencies (pip install -e ".[%EXTRAS%]")...

python -m pip install -U pip wheel setuptools >nul

python -m pip install -e ".[%EXTRAS%]"

if errorlevel 1 (

    echo [ERROR] pip install failed.

    if "%SKIP_PAUSE%"=="0" pause

    exit /b 1

)



REM --- .env ---

echo [4/7] Configuration (.env)...

set "ENV_NEW=0"

if not exist ".env" (

    if not exist ".env.example" (

        echo [ERROR] .env.example not found.

        if "%SKIP_PAUSE%"=="0" pause

        exit /b 1

    )

    copy /Y ".env.example" ".env" >nul

    set "ENV_NEW=1"

    echo       Created .env from .env.example

) else (

    echo       .env already exists, skipped copy

)



REM Set WORKSPACE_ROOT to this project folder

powershell -NoProfile -Command ^

    "$p='%CD%'; $c=Get-Content -LiteralPath '.env' -Encoding UTF8; " ^

    "$c = $c -replace '^WORKSPACE_ROOT=.*', ('WORKSPACE_ROOT=' + $p); " ^

    "Set-Content -LiteralPath '.env' -Value $c -Encoding UTF8"

echo       WORKSPACE_ROOT=%CD%

powershell -NoProfile -Command ^
    "$c=Get-Content -LiteralPath '.env' -Encoding UTF8; " ^
    "if ($c -match '^CODER_CLI_ENABLED=') { $c = $c -replace '^CODER_CLI_ENABLED=.*', 'CODER_CLI_ENABLED=true' } else { $c += 'CODER_CLI_ENABLED=true' }; " ^
    "Set-Content -LiteralPath '.env' -Value $c -Encoding UTF8"

echo       CODER_CLI_ENABLED=true



if "%SKIP_CONFIGURE%"=="0" (

    echo       Running configure_env.py ...

    if "%CONFIGURE_NONINTERACTIVE%"=="1" (

        python "%~dp0..\scripts\configure_env.py" --non-interactive

    ) else (

        python "%~dp0..\scripts\configure_env.py"

    )

)



REM --- Workspace dirs ---

echo [5/7] Workspace directories...

if not exist ".agent" mkdir ".agent"

if not exist ".agent\skills" mkdir ".agent\skills"

if not exist ".agent\schedules" mkdir ".agent\schedules"



echo [6/7] Coder CLI (opencode-ai via npm)...

where npm >nul 2>&1

if not errorlevel 1 (

    call npm install -g opencode-ai

    if errorlevel 1 (

        echo [WARN] npm install opencode-ai failed. Retry: npm install -g opencode-ai

    ) else (

        echo       Coder CLI installed

    )

) else (

    echo [WARN] npm not found. Install Node.js or run: npm install -g opencode-ai

)



if "%SKIP_CONFIGURE%"=="0" if exist "scripts\configure_env.py" (

    python -c "import sys; sys.path.insert(0, 'src'); from agent.config import reset_settings, get_settings; reset_settings(); get_settings(); print('       API keys synced to coder CLI')" 2>nul

)



REM --- Playwright Chromium (optional, for browser / web search) ---

if "%SKIP_PLAYWRIGHT%"=="0" (

    echo !EXTRAS! | findstr /i /c:"web" >nul

    if not errorlevel 1 (

        echo [7/7] Playwright Chromium (browser / web features)...

        python -m playwright install chromium

        if errorlevel 1 (

            echo [WARN] Playwright install failed. Web/browser tools may be limited.

            echo        Retry later: .venv\Scripts\activate ^&^& agent browser install

        ) else (

            echo       Chromium ready

        )

    ) else (

        echo [7/7] Playwright skipped (web extra not installed^)

    )

) else (

    echo [7/7] Playwright skipped (/skip-playwright or /ci^)

)



echo.

echo ========================================

echo   Setup complete

echo ========================================

echo.

if "%ENV_NEW%"=="1" (

    echo [IMPORTANT] Edit .env and set at least one API key:

    echo   DEEPSEEK_API_KEY=sk-...

    echo   or OPENAI_API_KEY / ANTHROPIC_API_KEY

    echo.

    echo   Or run after editing:

    echo   agent config set --deepseek-api-key sk-... --default-model deepseek/deepseek-chat

    echo.

)

echo Quick start:

echo   start.bat          Desktop app (Electron^)

echo   cli\chat.bat       interactive chat (TUI^)

echo   agent chat         same

echo   agent config show  verify settings

echo   agent coder check

echo.

if "%SKIP_PAUSE%"=="0" pause

endlocal

exit /b 0



:append_extra

set "TOKEN=%~1"

echo !EXTRAS! | findstr /i /c:"!TOKEN!" >nul

if errorlevel 1 set "EXTRAS=!EXTRAS!,!TOKEN!"

exit /b 0

