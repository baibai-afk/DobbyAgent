#!/usr/bin/env python3
"""30 秒体检:当前代理节点能不能真正下载 YouTube。

依次检查三层,哪一层断了一眼就能看出来:
  1. 代理连通   —— 能不能打开 youtube.com
  2. 榜单可读   —— 搜索页能不能解析出视频列表(cookie 是否还有效)
  3. 播放接口   —— 能不能拿到某个视频的下载地址(被判定机器人就挂在这里)

用法:
  py -3.12 check_youtube.py              # 用 KEYWORDS 的第一个词做样本
  py -3.12 check_youtube.py minecraft    # 指定关键词
"""
import os
import subprocess
import sys
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import daily_top5 as d5  # noqa: E402  复用代理/参数/cookie 配置


def ping_proxy() -> tuple[bool, str]:
    try:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": d5.PROXY, "https": d5.PROXY}))
        with opener.open("https://www.youtube.com/", timeout=20) as r:
            status = r.status
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:80]}"
    # 顺便报出口 IP 归属地,方便判断换的是不是同一批被标记的机房 IP
    place = ""
    try:
        r = subprocess.run(["curl", "-s", "--max-time", "12", "-x", d5.PROXY,
                            "https://www.cloudflare.com/cdn-cgi/trace"],
                           capture_output=True, text=True, timeout=15)
        kv = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
        if kv.get("ip"):
            place = f" 出口 {kv['ip']} ({kv.get('loc', '?')})"
    except Exception:
        pass
    return status == 200, f"HTTP {status}{place}"


def run(args: list[str], env: dict, timeout: int = 90) -> tuple[int, str, str]:
    try:
        p = subprocess.run([sys.executable, "-m", "yt_dlp", *args],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def main() -> int:
    keyword = (sys.argv[1:] or ["minecraft"])[0]
    env = dict(os.environ)
    env.pop("NODE_OPTIONS", None)

    print("[1/3] 代理连通性 ...", end=" ", flush=True)
    ok, detail = ping_proxy()
    print(detail if ok else f"FAIL ({detail})")
    if not ok:
        print("\n结论:代理节点不通。换一个节点再试。")
        return 1

    base = [
        "--proxy", d5.PROXY, "--cookies", d5.COOKIES,
        "--impersonate", "chrome", "--js-runtimes", "node",
        "--extractor-args", "youtube:fetch_pot=always",
        "--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416",
    ]

    print("[2/3] 榜单可读性 ...", end=" ", flush=True)
    rc, out, err = run([*base, "--flat-playlist", "--playlist-items", "1-3",
                        "--print", "%(id)s|%(title).40s", d5.search_url(keyword)], env)
    ids = [l.split("|", 1)[0] for l in out.splitlines() if "|" in l]
    if not ids:
        print("FAIL")
        print(f"  错误: {(err.strip().splitlines() or ['(无输出)'])[-1][:160]}")
        print("\n结论:cookie 可能失效,运行 make-cookies.bat 重新登录。")
        return 2
    print(f"OK ({len(ids)} 条)")

    print("[3/3] 播放接口 ...", end=" ", flush=True)
    rc, out, err = run([*base, "--skip-download",
                        "--print", "%(title).40s|%(duration)s",
                        f"https://www.youtube.com/watch?v={ids[0]}"], env)
    if rc == 0 and out.strip():
        print(f"OK  {out.strip().splitlines()[-1]}")
        print("\n结论:节点可用,可以开始下载。")
        return 0

    low = err.lower()
    if "not a bot" in low:
        print("FAIL (被判定机器人)")
        print("\n结论:这个节点的出口 IP 已被 YouTube 标记。换节点;换了还不行就重新导出 cookie。")
    elif "403" in err:
        print("FAIL (403 Forbidden)")
        print("\n结论:节点出口被限流或拒绝。换节点。")
    elif "tls" in low or "ssl" in low:
        print("FAIL (TLS 握手失败)")
        print("\n结论:节点不稳定,换节点。")
    else:
        print("FAIL")
        print(f"  错误: {(err.strip().splitlines() or ['(无输出)'])[-1][:160]}")
    return 3


if __name__ == "__main__":
    sys.exit(main())
