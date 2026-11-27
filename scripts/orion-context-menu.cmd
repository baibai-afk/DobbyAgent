@echo off
setlocal EnableExtensions
REM Installed at app root; INSTALL_DIR derived from this file (avoids extra quoted arg in registry).
set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"
set "ACTION=%~1"
shift
set "EXTRA="
if /I "%ACTION%"=="kb" (
  set "KBCOLL=%~1"
  shift
  set "EXTRA=-KbCollection \"%KBCOLL%\""
)
if /I "%ACTION%"=="skill" (
  set "TID=%~1"
  shift
  set "EXTRA=-TemplateId \"%TID%\""
)
set "SCRIPT_DIR=%INSTALL_DIR%\resources\scripts\"
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
"%PS%" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%SCRIPT_DIR%orion-context-launch.ps1" -InstallDir "%INSTALL_DIR%" -Action %ACTION% %EXTRA% -TargetPaths %*
exit /b %ERRORLEVEL%
