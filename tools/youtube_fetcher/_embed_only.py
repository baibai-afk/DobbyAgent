"""只做内嵌:利用已抓到的 srt,不做任何批量删除。"""
import importlib.util, os
spec = importlib.util.spec_from_file_location('d5', r'D:/AGENT/tools/youtube_fetcher/daily_top5.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
ff = m._ffmpeg()
for kw in sorted(os.listdir(m.ROOT)):
    folder = os.path.join(m.ROOT, kw)
    if os.path.isdir(folder) and any(n.endswith(".mp4") for n in os.listdir(folder)) \
       and any(n.endswith(".srt") for n in os.listdir(folder)):
        print(f"--- {kw} ---", flush=True)
        m.embed_subs(folder, ff, kw)
print("DONE", flush=True)
