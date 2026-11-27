"""立即为已下载视频补字幕并内嵌(不等待),含清理与残留中间流合并。"""
import importlib.util, os, re, subprocess
spec = importlib.util.spec_from_file_location('d5', r'D:/AGENT/tools/youtube_fetcher/daily_top5.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
env = dict(os.environ); env.pop("NODE_OPTIONS", None)
ff = m._ffmpeg()
m._ensure_pot_server()
base = ["--proxy", m.PROXY, "--cookies", m.COOKIES, "--impersonate", "chrome", "--js-runtimes", "node",
        "--extractor-args", "youtube:fetch_pot=always", "--ffmpeg-location", ff]

# 1) 清理上次被杀留下的分离流(成品 .mp4 已存在时,删除 .f###.* 中间文件)
for kw in os.listdir(m.ROOT):
    folder = os.path.join(m.ROOT, kw)
    if not os.path.isdir(folder):
        continue
    finals = {n[:-4] for n in os.listdir(folder) if n.endswith(".mp4") and not re.search(r"\.f\d+", n)}
    for n in list(os.listdir(folder)):
        if re.search(r"\.f\d+\.(mp4|webm|m4a)$", n) and n.rsplit(".f", 1)[0] in finals:
            try: os.remove(os.path.join(folder, n))
            except OSError: pass
        elif n in {p + ".f251.webm" for p in ()}:
            pass

# 2) 补字幕 + 内嵌 + 清理
for kw in sorted(os.listdir(m.ROOT)):
    folder = os.path.join(m.ROOT, kw)
    if os.path.isdir(folder) and any(n.endswith(".mp4") for n in os.listdir(folder)):
        print(f"--- {kw} ---", flush=True)
        m.fetch_subs(folder, kw, env, base)
        m.embed_subs(folder, ff, kw)
        print(f"  清理字幕中间文件 {m.clean_subs(folder)} 个", flush=True)
print("DONE", flush=True)
