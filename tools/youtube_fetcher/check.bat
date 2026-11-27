@echo off
rem  check.bat - 30 秒体检：换完代理节点后先跑这个，确认真的能下载再跑正式任务。
rem     check.bat              用默认关键词（minecraft）做样本
rem     check.bat valorant     指定关键词
rem
rem  依次检查三层：代理连通(含出口 IP 归属地) -> 榜单可读(cookie 是否有效)
rem  -> 播放接口(节点 IP 有没有被 YouTube 标记)，哪一层断了一眼就能看出来。
rem  具体逻辑在 check_youtube.py。
setlocal
cd /d "%~dp0"
rem 父 shell 里残留的代理变量会盖掉脚本里的显式设置
set HTTP_PROXY=
set HTTPS_PROXY=
set http_proxy=
set https_proxy=
rem 父进程的 NODE_OPTIONS 会弄坏 yt-dlp 拉起的 node 子进程(n-sig 求解)
set "NODE_OPTIONS="
py -3.12 check_youtube.py %*
if not defined YTF_NO_PAUSE pause
