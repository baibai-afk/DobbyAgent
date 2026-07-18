@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

REM ---------------------------------------------------------------------------
REM  push-github.bat — 提交并推送到 GitHub（不含个人痕迹、不含 Co-authored-by）
REM  用法:
REM    push-github.bat "提交说明"
REM    push-github.bat "提交说明" --force   （远程分叉时用 force-with-lease）
REM ---------------------------------------------------------------------------

set "GIT=C:\Program Files\Git\cmd\git.exe"
if not exist "%GIT%" set "GIT=git"

set "MSG=%~1"
set "FORCE=0"
if /i "%~2"=="--force" set "FORCE=1"
if /i "%~2"=="-f" set "FORCE=1"

if "%MSG%"=="" (
  echo Usage: push-github.bat "commit message" [--force]
  exit /b 1
)

REM --- 暂存变更，排除个人/本地痕迹 ---
"%GIT%" add -A
"%GIT%" reset -- desktop/frontend/tsconfig.tsbuildinfo 2>nul
"%GIT%" reset -- desktop/reference_video.png 2>nul
"%GIT%" reset -- .commitmsg.tmp 2>nul
"%GIT%" reset -- .env 2>nul
"%GIT%" reset -- .agent 2>nul

"%GIT%" diff --cached --quiet
if %ERRORLEVEL%==0 (
  echo Nothing to commit.
  exit /b 0
)

echo Staged changes:
"%GIT%" diff --cached --stat

REM --- 作者信息：沿用仓库最近一次提交（不修改 git config）---
set "AUTHOR_NAME="
set "AUTHOR_EMAIL="
for /f "usebackq tokens=1,2 delims=|" %%a in (`"%GIT%" log -1 --format^="%%an^|%%ae" 2^>nul`) do (
  set "AUTHOR_NAME=%%a"
  set "AUTHOR_EMAIL=%%b"
)
if not defined AUTHOR_NAME (
  echo Cannot read author from git log. Set git user.name / user.email first.
  exit /b 1
)

set "GIT_AUTHOR_NAME=!AUTHOR_NAME!"
set "GIT_AUTHOR_EMAIL=!AUTHOR_EMAIL!"
set "GIT_COMMITTER_NAME=!AUTHOR_NAME!"
set "GIT_COMMITTER_EMAIL=!AUTHOR_EMAIL!"

REM --- 用 commit-tree 提交，绕过 Cursor 自动追加 Co-authored-by ---
set "MSG_FILE=%TEMP%\orion-commit-msg-%RANDOM%.txt"
> "!MSG_FILE!" echo %MSG%

for /f %%t in ('"%GIT%" write-tree') do set "TREE=%%t"
for /f %%p in ('"%GIT%" rev-parse HEAD 2^>nul') do set "PARENT=%%p"

for /f %%b in (`"%GIT%" rev-parse --abbrev-ref HEAD`) do set "BRANCH=%%b"

if defined PARENT (
  for /f %%c in ('"%GIT%" commit-tree !TREE! -p !PARENT! -F "!MSG_FILE!"') do set "NEW=%%c"
) else (
  for /f %%c in ('"%GIT%" commit-tree !TREE! -F "!MSG_FILE!"') do set "NEW=%%c"
)

del "!MSG_FILE!" 2>nul

if not defined NEW (
  echo commit-tree failed.
  exit /b 1
)

for /f %%h in (`"%GIT%" rev-parse HEAD 2^>nul`) do set "OLD=%%h"
if defined OLD (
  "%GIT%" update-ref refs/heads/!BRANCH! !NEW! !OLD!
) else (
  "%GIT%" update-ref refs/heads/!BRANCH! !NEW!
)

echo.
echo Created commit !NEW! on !BRANCH!
"%GIT%" log -1 --oneline

REM --- 推送 ---
if "!FORCE!"=="1" (
  echo Pushing with --force-with-lease to origin !BRANCH! ...
  "%GIT%" push --force-with-lease origin !BRANCH!
) else (
  echo Pushing to origin !BRANCH! ...
  "%GIT%" push -u origin !BRANCH!
)

if %ERRORLEVEL% neq 0 (
  echo.
  echo Push failed. If remote diverged ^(e.g. old Co-authored-by commit^), retry:
  echo   push-github.bat "%MSG%" --force
  exit /b 1
)

echo.
echo Done: pushed to GitHub without Co-authored-by trailer.
endlocal
exit /b 0
