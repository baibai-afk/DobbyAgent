"""只给没有字幕轨的视频补字幕并内嵌。"""
import importlib.util, os, re, subprocess
spec = importlib.util.spec_from_file_location('d5', r'D:/AGENT/tools/youtube_fetcher/daily_top5.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
env = dict(os.environ); env.pop("NODE_OPTIONS", None)
ff = m._ffmpeg()
base = ["--proxy", m.PROXY, "--cookies", m.COOKIES, "--impersonate", "chrome", "--js-runtimes", "node",
        "--extractor-args", "youtube:fetch_pot=always", "--ffmpeg-location", ff]
LANGS = "zh-Hans-en,zh-Hans-ko,zh-Hans-ja,zh-Hans-id,zh-Hans-pt,zh-Hans-es,zh-Hans-ru,zh-Hans-hi,zh-Hans,zh,en"
for kw in sorted(os.listdir(m.ROOT)):
    folder = os.path.join(m.ROOT, kw)
    if not os.path.isdir(folder): continue
    missing = []
    for n in sorted(os.listdir(folder)):
        if not n.endswith(".mp4") or re.search(r"\.f\d+", n): continue
        p = subprocess.run([ff, "-i", os.path.join(folder, n)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if "Subtitle:" not in p.stderr:
            mm = re.search(r"\[([A-Za-z0-9_-]{11})\]\.mp4$", n)
            if mm: missing.append(mm.group(1))
    if not missing: continue
    print(f"--- {kw}: 缺字幕 {len(missing)} 个 -> {missing}", flush=True)
    batch = os.path.join(folder, "_b.txt")
    open(batch, "w", encoding="utf-8").write("\n".join(f"https://www.youtube.com/watch?v={i}" for i in missing))
    r = subprocess.run([m.sys.executable, "-m", "yt_dlp", *base, "--skip-download", "--no-overwrites",
                        "--write-subs", "--write-auto-subs", "--sub-langs", LANGS, "--convert-subs", "srt",
                        "--sleep-requests", "1", "-o", os.path.join(folder, "%(title)s [%(id)s].%(ext)s"),
                        "-a", batch], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    try: os.remove(batch)
    except OSError: pass
    print(f"    rc={r.returncode} srt={len([x for x in os.listdir(folder) if x.endswith('.srt')])}", flush=True)
    m.embed_subs(folder, ff, kw)
print("DONE", flush=True)
