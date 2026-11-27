#!/usr/bin/env python3
"""修正字幕轨的语言标记(不改内容,只改 metadata)。

内嵌时若字幕被标成 eng/und,播放器字幕菜单里会显示英文,看起来就像
"没有中文字幕"。这里只做无损重封装:-c copy + language=chi,几秒一个。

用法:py -3.12 retag_subs.py
"""
import glob
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import importlib.util


def _load(name: str, fname: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(BASE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


d5 = _load("d5", "daily_top5.py")


def main() -> int:
    ff = d5._ffmpeg()
    fixed = 0
    for path in sorted(glob.glob(os.path.join(d5.ROOT, "*", "*.mp4"))):
        if re.search(r"\.f\d+", os.path.basename(path)):
            continue
        info = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True,
                              text=True, encoding="utf-8", errors="replace").stderr
        m = re.search(r"\((\w+)\): Subtitle", info)
        if not m:
            continue
        if m.group(1) == "chi":
            continue
        side = path[:-4] + ".srt"
        if not (os.path.exists(side) and d5.srt_lang(side) == "chi"):
            continue                      # 内容本来就不是中文,不动
        tmp = path + ".tag.mp4"
        p = subprocess.run([ff, "-y", "-loglevel", "error", "-i", path,
                            "-map", "0", "-c", "copy",
                            "-metadata:s:s:0", "language=chi",
                            "-movflags", "+faststart", tmp],
                           capture_output=True, text=True, timeout=1800)
        if p.returncode == 0 and os.path.getsize(tmp) > 0:
            os.replace(tmp, path)
            fixed += 1
            print(f"✅ {os.path.basename(path)[:56]} {m.group(1)} -> chi", flush=True)
        else:
            print(f"❌ {os.path.basename(path)[:56]} {p.stderr.strip()[:100]}", flush=True)
            if os.path.exists(tmp):
                os.remove(tmp)
    print(f"\n改标 {fixed} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())
