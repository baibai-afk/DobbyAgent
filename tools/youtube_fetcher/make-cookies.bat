@echo off
rem ---------------------------------------------------------------------------
rem  make-cookies.bat - one-stop cookies.txt exporter for the YouTube fetcher.
rem
rem  Why not "yt-dlp --cookies-from-browser"? Because Chrome / Edge now use
rem  App-Bound Encryption: another process can no longer read the cookie store,
rem  so that route always fails (and older builds could even damage the profile).
rem
rem  What this does instead:
rem    1. asks which browser you want (Edge or Chrome)
rem    2. opens a DEDICATED profile of it, so your daily browser is untouched
rem    3. you sign in to YouTube once in that window
rem    4. cookies are read out through the browser's own DevTools protocol
rem       (the browser itself decrypts them) and written to cookies.txt
rem
rem  start.bat calls this script when cookies.txt is missing. When called that
rem  way (YTF_FROM_START=1) it never stops for a key press and never asks for a
rem  restart - startup just continues with the fresh cookies.
rem ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

set "PORT=9336"

rem ---- already have a usable session? ---------------------------------------
rem The dedicated profile starts empty, so a returning user would be asked to
rem sign in again even though cookies.txt is perfectly good. Check the file
rem first; only re-export when it is missing, unreadable, or on request.
if not exist "%~dp0cookies.txt" goto :no_existing
node "%~dp0cookies_ok.js" "%~dp0cookies.txt" >nul 2>nul
if errorlevel 1 goto :no_existing

echo.
echo [ok] cookies.txt already holds a signed-in YouTube session - nothing to do.
set "REEXPORT="
set /p "REEXPORT=Re-export anyway (e.g. it expired)? [y/N]: "
if /i "%REEXPORT%"=="y" goto :no_existing
echo.
if defined YTF_FROM_START goto :existing_from_start
echo Using the existing cookies.txt. Restart start.bat if the service is already
echo running, then check http://127.0.0.1:8080/healthz for "cookies": true.
echo.
call :hold
exit /b 0

:existing_from_start
echo [ok] using the existing cookies.txt - continuing startup (no restart needed).
echo.
exit /b 0

:no_existing

rem ---- locate the two supported browsers ------------------------------------
rem  No parenthesised blocks here on purpose: %ProgramFiles(x86)% contains a
rem  closing paren and would break batch parsing inside one.
set "EDGE="
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined EDGE if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not defined EDGE if exist "%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe" set "EDGE=%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"

set "CHROME="
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined CHROME if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not defined CHROME if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"

if not defined EDGE if not defined CHROME goto :nobrowser

rem ---- pick a browser ------------------------------------------------------
if defined EDGE if not defined CHROME set "PICK=1"
if not defined EDGE if defined CHROME set "PICK=2"

if not defined PICK (
    echo ============================================================
    echo   Which browser do you want to sign in with?
    echo ============================================================
    echo    [1] Microsoft Edge
    echo    [2] Google Chrome
    echo.
    set /p "PICK=Choose 1 or 2 [default 1]: "
    if not defined PICK set "PICK=1"
)

if "%PICK%"=="2" goto :use_chrome
if "%PICK%"=="1" goto :use_edge

echo.
echo [ERROR] "%PICK%" is not a valid choice - run the script again and pick 1 or 2.
call :hold
exit /b 1

:use_edge
if not defined EDGE goto :missing_that_browser
set "BNAME=Microsoft Edge"
set "BEXE=%EDGE%"
set "PROFILE=%LOCALAPPDATA%\ytf-browser-profile-edge"
goto :launch

:use_chrome
if not defined CHROME goto :missing_that_browser
set "BNAME=Google Chrome"
set "BEXE=%CHROME%"
set "PROFILE=%LOCALAPPDATA%\ytf-browser-profile-chrome"
goto :launch

:missing_that_browser
echo.
echo [ERROR] That browser is not installed in a standard location.
call :hold
exit /b 1

:launch
where node >nul 2>nul
if errorlevel 1 goto :nonode

echo.
echo ============================================================
echo   Browser : %BNAME%
echo   Profile : %PROFILE%
echo ------------------------------------------------------------
echo   1. A dedicated %BNAME% window opens (separate profile, safe).
echo   2. Sign in to YouTube in that window.
echo   3. Come back here and press any key.
echo      (skipped entirely if this profile is already signed in)
echo   4. Cookies are written to cookies.txt; the window closes.
echo ============================================================
if exist "cookies.txt" echo   NOTE: an existing cookies.txt will be replaced.
echo.

rem --remote-allow-origins=* is required by Chrome 111+ before it accepts a
rem DevTools WebSocket from a non-browser client (harmless for Edge).
start "" "%BEXE%" --user-data-dir="%PROFILE%" --remote-debugging-port=%PORT% --remote-allow-origins=* --no-first-run --no-default-browser-check https://www.youtube.com/

echo Waiting for %BNAME% to come up ...
ping -n 7 127.0.0.1 >nul 2>nul

echo.
echo Checking whether this profile is already signed in ...
node "%~dp0export_cookies.js" %PORT% "%~dp0cookies.txt" --probe
if not errorlevel 1 goto :exportok
if errorlevel 10 goto :need_signin
echo [warn] could not read the cookie store - falling back to the manual step.

:need_signin
echo.
echo Sign in to YouTube in the window that just opened.
echo Press any key here when you are done ...
pause >nul
echo.

node "%~dp0export_cookies.js" %PORT% "%~dp0cookies.txt"

if errorlevel 1 goto :exportfailed

:exportok
echo.
if defined YTF_FROM_START goto :exportok_from_start
echo Next: restart the service (start.bat). It picks up cookies.txt by itself.
echo Verify: http://127.0.0.1:8080/healthz  should now show  "cookies": true
echo.
echo Keep cookies.txt private - it is equivalent to your Google password.
echo.
call :hold
exit /b 0

:exportok_from_start
echo [ok] cookies.txt is ready - continuing startup (no restart needed).
echo Keep cookies.txt private - it is equivalent to your Google password.
echo.
exit /b 0

:exportfailed
echo.
echo Export failed. Just run this script again - the profile keeps your login,
echo so the second attempt is instant. If it keeps failing, try the other
echo browser, or export manually with the "Get cookies.txt LOCALLY" extension.
call :hold
exit /b 1

:nonode
echo.
echo [ERROR] node.exe not found on PATH. Install Node.js, or export cookies
echo         manually with the "Get cookies.txt LOCALLY" extension and save
echo         the file here as cookies.txt.
call :hold
exit /b 1

:nobrowser
echo.
echo [ERROR] Neither Microsoft Edge nor Google Chrome found in the standard
echo         install locations.
echo         Fallback: install the "Get cookies.txt LOCALLY" browser extension,
echo         export on youtube.com, and save the file here as cookies.txt.
call :hold
exit /b 1

rem ---- helper: wait for a key only when run by the user, not from start.bat ---
:hold
if defined YTF_FROM_START goto :eof
pause
goto :eof
