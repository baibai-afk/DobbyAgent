@echo off
cd /d "%~dp0\.."

if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
) else (
    echo Virtual environment not found. Run cli\setup.bat first.
    pause
    exit /b 1
)

agent chat
