@echo off
rem Fire-and-forget download POST; result lands in demo_dl.json.
cd /d "%~dp0"
curl -s --noproxy * -X POST http://localhost:8080/v1/download -H "content-type: application/json" -d @demo_download.json > demo_dl.json 2>&1
