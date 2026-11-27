#!/usr/bin/env python3
"""批量重建字幕:清洗滚动重复 -> 重新内嵌 -> 刷新外挂 srt。

用于修正「YouTube 自动字幕每条都重复上一句」的历史文件。
原内嵌轨会被剥掉,换成清洗后的版本;外挂 .srt 与 bilibili字幕/ 同步更新。

用法:
  py -3.12 rebuild_subs.py            # 全部
  py -3.12 rebuild_subs.py valorant   # 指定文件夹
"""
import importlib.util
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))


def _load(name: str, fname: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(BASE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


d5 = _load("d5", "daily_top5.py")
cs = _load("cs", "clean_srt.py")
ROOT = d5.ROOT


def strip_subs(path: str, ff: str) -> bool:
    tmp = path + ".nosub.mp4"
    p = subprocess.run([ff, "-y", "-loglevel", "error", "-i", path,
                        "-map", "0:v", "-map", "0:a", "-c", "copy",
                        "-movflags", "+faststart", tmp],
                       capture_output=True, text=True, timeout=1800)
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
    ff = d5._ffmpeg()
    if not ff:
        print("找不到 ffmpeg")
        return 2
    bil = os.path.join(ROOT, "bilibili字幕")
    os.makedirs(bil, exist_ok=True)
    total_in = total_out = 0
    done = 0
    for kw in sorted(os.listdir(ROOT)):
        folder = os.path.join(ROOT, kw)
        if not os.path.isdir(folder) or (only and kw not in only):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".mp4") or re.search(r"\.f\d+", name):
                continue
            path = os.path.join(folder, name)
            side = path[:-4] + ".srt"
            info = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True,
                                  text=True, errors="replace").stderr
            has = "Subtitle:" in info
            if os.path.exists(side):
                src = side
            elif has:                                   # 没有外挂文件,从内嵌轨抽出来
                tmp = path[:-4] + ".__extract.srt"
                subprocess.run([ff, "-y", "-loglevel", "error", "-i", path,
                                "-map", "0:s:0", "-f", "srt", tmp],
                               capture_output=True)
                src = tmp
            else:
                print(f"跳过(无字幕): {name[:50]}", flush=True)
                continue
            cues = cs.parse(src)
            cleaned = cs.clean(cues)
            total_in += len(cues)
            total_out += len(cleaned)
            if len(cleaned) >= len(cues) * 0.98:
                print(f"无需处理: {name[:50]} ({len(cues)} 条)", flush=True)
                if src != side:
                    os.replace(src, side)
                continue
            tmp_srt = path[:-4] + ".__clean.srt"
            cs.dump(cleaned, tmp_srt)
            if has and not strip_subs(path, ff):
                continue
            if d5.embed_one(path, tmp_srt, ff):          # 内部会写同名 .srt(带 BOM)
                data = open(tmp_srt, "rb").read()
                open(os.path.join(bil, name[:-4] + ".srt"), "wb").write(data)
                done += 1
                print(f"✅ {kw}: {name[:46]} {len(cues)} -> {len(cleaned)} 条", flush=True)
            for f in (tmp_srt, src if src != side else None):
                if f and os.path.exists(f) and f != side:
                    try:
                        os.remove(f)
                    except OSError:
                        pass
    print(f"\n重建 {done} 个;字幕条数 {total_in} -> {total_out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
