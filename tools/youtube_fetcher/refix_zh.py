#!/usr/bin/env python3
"""把「内嵌了英文字幕」的视频改成内嵌中文字幕。

背景:早期 fix_subs.py 没传 --convert-subs srt,只落了 vtt,回退逻辑随机挑了
en.vtt 转 srt 并按文件名判定成 eng,于是英文字幕占了位。本脚本:
  1. 找出「首条字幕轨不是 chi」的视频
  2. 重新抓中文轨(优先 zh-Hans)
  3. 剥掉旧字幕轨 -> 内嵌中文

用法:
  py -3.12 refix_zh.py            # 全部文件夹
  py -3.12 refix_zh.py valorant   # 只处理指定文件夹
"""
import importlib.util
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fx", os.path.join(BASE, "fix_subs.py"))
fx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fx)
d5 = fx.d5


def sub_langs(path: str, ff: str) -> list[str]:
    info = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True,
                          text=True, encoding="utf-8", errors="replace").stderr
    return re.findall(r"\((\w+)\): Subtitle", info)


def strip_subs(path: str, ff: str) -> bool:
    """丢掉全部字幕轨,只留视频+音频。"""
    tmp = path + ".nosub.mp4"
    p = subprocess.run([ff, "-y", "-loglevel", "error", "-i", path,
                        "-map", "0:v", "-map", "0:a", "-c", "copy",
                        "-movflags", "+faststart", tmp],
                       capture_output=True, text=True, timeout=900)
    if p.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 0:
        os.replace(tmp, path)
        return True
    print(f"   剥字幕失败: {p.stderr.strip()[:120]}", flush=True)
    if os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    return False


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

    fixed = kept = 0
    for kw in sorted(os.listdir(d5.ROOT)):
        folder = os.path.join(d5.ROOT, kw)
        if not os.path.isdir(folder) or (only and kw not in only):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".mp4") or re.search(r"\.f\d+", name):
                continue
            path = os.path.join(folder, name)
            langs = sub_langs(path, ff)
            if "chi" in langs:
                continue
            m = re.search(r"\[([A-Za-z0-9_-]{11})\]\.mp4$", name)
            if not m:
                continue
            print(f"[{kw}] {name[:50]} 现字幕={langs or '无'} -> 重抓中文", flush=True)
            srt = fx.fetch_one(m.group(1), folder, env, base, ff)
            if not srt or fx.rank(os.path.basename(srt)) > 1:
                print(f"   该视频没有中文轨,保留原样({os.path.basename(srt) if srt else '无字幕'})",
                      flush=True)
                kept += 1
            else:
                if langs and not strip_subs(path, ff):
                    kept += 1
                    continue
                if d5.embed_one(path, srt, ff):
                    fixed += 1
                    print(f"   已换成中文: {os.path.basename(srt)}", flush=True)
                else:
                    kept += 1
            for n in os.listdir(folder):
                if n.endswith((".srt", ".vtt")) and f"[{m.group(1)}]" in n:
                    try:
                        os.remove(os.path.join(folder, n))
                    except OSError:
                        pass
    print(f"完成: 改为中文 {fixed}, 无法改进 {kept}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
