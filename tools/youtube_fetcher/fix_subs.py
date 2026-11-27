#!/usr/bin/env python3
"""补字幕工具:只给「没有字幕轨」的视频补中文字幕并内嵌。

YouTube 的 timedtext 接口对机房 IP 会 429 限流,脚本对每个视频单独抓、
遇到 429 自动退避重试(默认 3 轮,每轮间隔 5 分钟),失败的跳过不阻塞。

用法:
  py -3.12 fix_subs.py            # 给所有缺字幕的视频补字幕
  py -3.12 fix_subs.py minecraft  # 只处理指定文件夹
"""
import importlib.util
import os
import re
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("d5", os.path.join(BASE, "daily_top5.py"))
d5 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d5)

LANGS = ("zh-Hans-en,zh-Hans-ko,zh-Hans-ja,zh-Hans-id,zh-Hans-pt,"
         "zh-Hans-es,zh-Hans-ru,zh-Hans-hi,zh-Hans,zh,en")
RETRIES = 3
BACKOFF = 300  # 秒


def has_sub(path: str, ff: str) -> bool:
    p = subprocess.run([ff, "-i", path], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return "Subtitle:" in p.stderr


def to_srt(vtt: str, ff: str) -> str | None:
    """vtt -> srt(yt-dlp 的 --convert-subs 在 429 中断时可能没跑)。"""
    srt = vtt[:-4] + ".srt"
    if os.path.exists(srt):
        return srt
    r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", vtt, srt],
                       capture_output=True, text=True, timeout=300)
    return srt if r.returncode == 0 and os.path.exists(srt) else None


def rank(name: str) -> int:
    """字幕文件优先级:简体中文 > 其它中文 > 繁体中文 > 英文 > 其它。越小越优先。"""
    low = name.lower()
    if "zh-hans" in low or ".chi" in low:
        return 0
    if "zh" in low:
        return 1
    if "zh-hant" in low:
        return 2
    if ".en" in low:
        return 3
    return 4


def fetch_one(vid: str, folder: str, env: dict, base: list[str], ff: str) -> str | None:
    """抓一个视频的字幕,返回可用的 srt 路径(可能为 None)。优先返回中文。"""
    for attempt in range(RETRIES):
        r = subprocess.run(
            [sys.executable, "-m", "yt_dlp", *base, "--skip-download", "--no-overwrites",
             "--write-subs", "--write-auto-subs", "--sub-langs", LANGS,
             "--convert-subs", "srt", "--sleep-requests", "2",
             "-o", os.path.join(folder, "%(title)s [%(id)s].%(ext)s"),
             f"https://www.youtube.com/watch?v={vid}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        if "429" in (r.stderr or "") and attempt + 1 < RETRIES:
            print(f"   429 限流,{BACKOFF // 60} 分钟后重试({attempt + 1}/{RETRIES})", flush=True)
            time.sleep(BACKOFF)
            continue
        break

    srts = [n for n in os.listdir(folder) if n.endswith(".srt") and f"[{vid}]" in n]
    if not srts:  # 只在转换失败时兜底:自己把 vtt 转 srt,同样按优先级挑
        vtts = sorted((n for n in os.listdir(folder) if n.endswith(".vtt") and f"[{vid}]" in n),
                      key=rank)
        for n in vtts:
            if to_srt(os.path.join(folder, n), ff):
                srts = [n[:-4] + ".srt"]
                break
    if not srts:
        return None
    srts.sort(key=rank)
    return os.path.join(folder, srts[0])


def main() -> int:
    only = [a for a in sys.argv[1:] if not a.startswith("-")]
    env = dict(os.environ)
    env.pop("NODE_OPTIONS", None)
    ff = d5._ffmpeg()
    if not ff:
        print("找不到 ffmpeg")
        return 2
    d5._ensure_pot_server()
    base = ["--proxy", d5.PROXY, "--cookies", d5.COOKIES, "--impersonate", "chrome",
            "--js-runtimes", "node", "--extractor-args", "youtube:fetch_pot=always",
            "--ffmpeg-location", ff]

    ok = bad = 0
    for kw in sorted(os.listdir(d5.ROOT)):
        folder = os.path.join(d5.ROOT, kw)
        if not os.path.isdir(folder) or (only and kw not in only):
            continue
        vids = []
        for n in sorted(os.listdir(folder)):
            if n.endswith(".mp4") and not re.search(r"\.f\d+", n):
                m = re.search(r"\[([A-Za-z0-9_-]{11})\]\.mp4$", n)
                if m and not has_sub(os.path.join(folder, n), ff):
                    vids.append((m.group(1), os.path.join(folder, n)))
        if not vids:
            continue
        print(f"== {kw}: {len(vids)} 个视频缺字幕", flush=True)
        for vid, path in vids:
            print(f"  抓 {vid} ...", flush=True)
            srt = fetch_one(vid, folder, env, base, ff)
            if srt:
                d5.embed_one(path, srt, ff)
                ok += 1
            else:
                print(f"   失败(跳过):{os.path.basename(path)[:60]}", flush=True)
                bad += 1
    print(f"完成: 成功 {ok}, 失败 {bad}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
