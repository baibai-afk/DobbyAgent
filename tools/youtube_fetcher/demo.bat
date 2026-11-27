@echo off
rem Feature demo for youtube-fetcher. Requires the service running on :8080.
setlocal
cd /d "%~dp0"
set "BASE=http://localhost:8080"
set "CURL=curl -s --noproxy *"

echo ==============================================
echo  [1/6] Health check  (GET /healthz)
echo ==============================================
%CURL% "%BASE%/healthz"
rem Auto-start the service if it is not running yet (adjust YTF_PROXY to your
rem proxy tool's port - the service needs it to reach YouTube).
if not defined YTF_PROXY set "YTF_PROXY=http://127.0.0.1:7897"
%CURL% "%BASE%/healthz" | findstr "ok" >nul && goto service_up
echo    Service not running - starting it (minimized window) ...
rem Headless: no cookie prompt, and if a stale instance still holds the port,
rem take the port back instead of asking (this window is minimised, so a
rem question would just hang there). start.bat never opens a browser.
set "YTF_NO_COOKIES=1"
set "YTF_ASSUME_YES=1"
set "DEMO_STARTED=1"
start "yt-fetcher-service" /min "%~dp0start.bat"
set /a TRIES=0
:wait_svc
ping -n 3 127.0.0.1 >nul
%CURL% "%BASE%/healthz" | findstr "ok" >nul && goto service_up
set /a TRIES+=1
if %TRIES% lss 10 (
    echo    waiting for service ... %TRIES%/10
    goto wait_svc
)
echo    [!] Service did not come up within ~30s. Run start.bat manually and retry.
pause
exit /b 1
:service_up
echo    --^> service is up (auto-started if it was not running).
ping -n 3 127.0.0.1 >nul

echo.
echo ==============================================
echo  [2/6] Search "big buck bunny trailer" targeting a 33s video
echo ==============================================
%CURL% -X POST "%BASE%/v1/search" -H "content-type: application/json" -d @demo_search.json > demo_result.json
type demo_result.json
echo.
python -c "import json; open('demo_vid.txt','w').write(json.load(open('demo_result.json'))['results'][0]['video_id'])"
set /p VID=<demo_vid.txt
echo.
echo    --^> picked video id: %VID% (duration matched within +-10%% of 33s)
ping -n 4 127.0.0.1 >nul

echo.
echo ==============================================
echo  [3/6] Download it, watching GET /v1/progress/%VID%
echo ==============================================
(echo {"video_id":"%VID%"}) > demo_download.json
start "" /b cmd /c demo_dl_helper.bat
for /l %%i in (1,1,60) do (
    %CURL% "%BASE%/v1/progress/%VID%"
    echo.
    %CURL% "%BASE%/v1/progress/%VID%" | findstr "done" >nul && goto dl_done
    ping -n 3 127.0.0.1 >nul
)
echo    (still not done after ~3 minutes - check the UI log)
:dl_done
type demo_dl.json 2>nul
echo.

echo.
echo ==============================================
echo  [4/6] List stored MP4s  (GET /v1/files)
echo ==============================================
%CURL% "%BASE%/v1/files"
echo.
ping -n 3 127.0.0.1 >nul

echo.
echo ==============================================
echo  [5/6] Stream the MP4 out of the pod  (GET /v1/files/%VID%)
echo ==============================================
%CURL% -OJ "%BASE%/v1/files/%VID%"
dir /b *.mp4 2>nul
echo    --^> saved next to this script (it IS the demo - play it with any player)
ping -n 4 127.0.0.1 >nul

echo.
echo ==============================================
echo  [6/6] Delete it from the server  (DELETE /v1/files/%VID%)
echo ==============================================
%CURL% -X DELETE "%BASE%/v1/files/%VID%"
echo.
%CURL% "%BASE%/v1/files"
echo.

del demo_vid.txt demo_result.json demo_dl.json demo_download.json 2>nul
echo.

if defined DEMO_STARTED if not defined YTF_DEMO_KEEP (
    echo Stopping the service this demo started, so port 8080 is free again ...
    call "%~dp0stop.bat" --quiet
)

echo Demo finished. The mp4 remains on disk as %VID%.mp4.
pause
