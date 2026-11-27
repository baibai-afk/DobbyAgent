@echo off
rem Start the YouTube Fetcher service locally (double-click or run from terminal).
rem Pre-set YTF_PROXY / YTF_API_TOKEN etc. before running to customize.
cd /d "%~dp0"

if not defined YTF_PORT set YTF_PORT=8080
if not defined YTF_DOWNLOAD_DIR set YTF_DOWNLOAD_DIR=%~dp0downloads
if not exist "%YTF_DOWNLOAD_DIR%" mkdir "%YTF_DOWNLOAD_DIR%"

rem Guard against stray HTTP(S)_PROXY env vars: yt-dlp honors them silently and
rem a dead/stale proxy turns every search into ProxyError. The service only
rem proxies when YTF_PROXY is set (yt-dlp's "proxy" option).
rem
rem Most local proxy clients (Clash / V2Ray / Sing-box) listen on 7897 or 7890.
rem Use whichever is up when the caller did not say, so double-clicking works.
if not defined YTF_PROXY (
    netstat -ano | findstr /c:"127.0.0.1:7897" | findstr /i LISTENING >nul 2>nul && set "YTF_PROXY=http://127.0.0.1:7897"
)
if not defined YTF_PROXY (
    netstat -ano | findstr /c:"127.0.0.1:7890" | findstr /i LISTENING >nul 2>nul && set "YTF_PROXY=http://127.0.0.1:7890"
)
if not defined YTF_PROXY (
    set "HTTP_PROXY="
    set "HTTPS_PROXY="
    set "http_proxy="
    set "https_proxy="
)

rem yt-dlp spawns node to solve YouTube's n-sig challenge. A parent NODE_OPTIONS
rem (e.g. an injected --require shim) makes that child die with ERR_ACCESS_DENIED
rem and the download fails with "No video formats found". Drop it here.
set "NODE_OPTIONS="

rem Without a JS runtime yt-dlp gets no format URLs back at all; default to node.
if not defined YTF_JS_RUNTIMES set YTF_JS_RUNTIMES=node

rem Pick the first Python that actually has uvicorn installed. Machines often
rem have several Pythons (store stubs, tool-bundled builds), so probe candidates.
rem Enable DELETE /v1/files/{id} (remove or set to 0 to lock deletion down)
if not defined YTF_ALLOW_DELETE set "YTF_ALLOW_DELETE=1"

set "PYCMD="
for %%C in ("python" "py -3.12" "py -3.13" "py -3.11" "py -3.14" "py -3") do (
    if not defined PYCMD (
        %%~C -c "import uvicorn, fastapi, yt_dlp" >nul 2>nul && set "PYCMD=%%~C"
    )
)
if not defined PYCMD (
    echo [ERROR] No Python with uvicorn/fastapi found.
    echo Fix with: pip install -e "%~dp0."
    pause
    exit /b 1
)

rem ---------------------------------------------------------------------------
rem YouTube cookies: cookies.txt defeats "Sign in to confirm you're not a bot",
rem which YouTube throws at flagged proxy / datacenter IPs.
rem
rem This script deliberately does NOT try "yt-dlp --cookies-from-browser":
rem current Chrome/Edge use App-Bound Encryption, so that route always fails and
rem can even make the browser discard cookies it cannot decrypt. Run
rem make-cookies.bat once instead - it opens a dedicated profile, you sign in,
rem and the browser itself exports cookies.txt.
rem Set YTF_NO_COOKIES=1 to skip this step entirely.
rem
rem When we do have to run it, YTF_FROM_START=1 tells it not to stop for a key
rem press and not to ask for a restart: this script carries straight on with the
rem cookie file it just produced.
rem ---------------------------------------------------------------------------
if defined YTF_NO_COOKIES goto cookies_done
if exist "%~dp0cookies.txt" goto cookies_use
if not exist "%~dp0make-cookies.bat" goto cookies_skip

echo [cookies] cookies.txt not found - YouTube answers datacenter IPs with
echo [cookies]   "Sign in to confirm you're not a bot". A one-time cookie
echo [cookies]   export fixes that.
set "WANTCOOK="
set /p "WANTCOOK=Run make-cookies.bat now? [Y/n]: "
if /i "%WANTCOOK%"=="n" goto cookies_skip
echo.
set "YTF_FROM_START=1"
call "%~dp0make-cookies.bat"
set "YTF_FROM_START="
if exist "%~dp0cookies.txt" goto cookies_use
echo [cookies] still no cookies.txt - continuing without cookies.

:cookies_skip
echo [cookies] continuing without cookies - YouTube may ask for a bot check.
goto cookies_done

:cookies_use
set "YTF_COOKIE_FILE=%~dp0cookies.txt"
echo [cookies] using cookies.txt
:cookies_done

rem Node is a hard dependency now (n-sig solver), so say something useful early.
if /i "%YTF_JS_RUNTIMES%"=="node" (
    where node >nul 2>nul
    if errorlevel 1 (
        echo [warn] node.exe not found on PATH. yt-dlp needs it to solve YouTube's
        echo [warn]   signature challenge; without it every download fails with
        echo [warn]   "No video formats found". Install Node.js 18+ and re-run.
    )
)

rem ---------------------------------------------------------------------------
rem Port guard. Closing a server window with the X button does not always kill
rem the python child, so the socket stays bound and the next run dies with
rem   [Errno 10048] error while attempting to bind on address ('0.0.0.0', 8080)
rem Look for the current owner first and offer to take the port back.
rem YTF_ASSUME_YES=1 (set by demo.bat) takes it back without asking.
rem ---------------------------------------------------------------------------
set "PORT_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /i "LISTENING" ^| findstr /c:":%YTF_PORT% "') do if not defined PORT_PID set "PORT_PID=%%P"
if not defined PORT_PID goto port_ready

echo [port] port %YTF_PORT% is already in use by PID %PORT_PID%:
tasklist /fi "pid eq %PORT_PID%" /fo table /nh 2>nul
echo [port] If that is an earlier instance of this server: closing its window
echo [port]   does not always kill the python child, so the socket stays bound.
if defined YTF_ASSUME_YES goto port_kill
set "KILLPORT="
set /p "KILLPORT=Stop it and continue? [Y/n]: "
if /i "%KILLPORT%"=="n" goto port_busy
:port_kill
taskkill /f /t /pid %PORT_PID% >nul 2>nul
set /a PORT_TRY=0
:port_wait
ping -n 2 127.0.0.1 >nul
set "PORT_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /i "LISTENING" ^| findstr /c:":%YTF_PORT% "') do if not defined PORT_PID set "PORT_PID=%%P"
if not defined PORT_PID (
    echo [port] port %YTF_PORT% is free again.
    goto port_ready
)
set /a PORT_TRY+=1
if %PORT_TRY% lss 6 goto port_wait
echo [port] port %YTF_PORT% is still held by PID %PORT_PID%.

:port_busy
echo.
echo [ERROR] Port %YTF_PORT% is taken - uvicorn would fail with "Errno 10048".
echo         Free it with stop.bat, close the stale window, or use another port:
echo             set YTF_PORT=8081 ^&^& start.bat
if not defined YTF_ASSUME_YES pause
exit /b 1

:port_ready

echo ============================================
echo  YouTube Fetcher : http://localhost:%YTF_PORT%/
echo  Downloads dir   : %YTF_DOWNLOAD_DIR%
echo  Python          : %PYCMD%
if defined YTF_PROXY echo  Proxy           : %YTF_PROXY%
if defined YTF_COOKIE_FILE echo  Cookies         : enabled
echo  Stop with Ctrl+C
echo ============================================
echo.
echo  Open http://localhost:%YTF_PORT%/ in your browser when you need the UI.
echo  This script never launches a browser - the API alone is enough.
echo.

rem No browser launch here on purpose. Opening the page automatically is
rem surprising when the service is started from a script or a scheduled task
rem (and an earlier "if defined YTF_OPEN_BROWSER" check also fired for the
rem value 0 that demo.bat passed in). If you want the UI, click the URL above.

%PYCMD% -m uvicorn youtube_fetcher.api:app --host 0.0.0.0 --port %YTF_PORT%

echo.
echo Server stopped.
if not defined YTF_ASSUME_YES if not defined YTF_NO_PAUSE pause
