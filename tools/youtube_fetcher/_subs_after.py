"""等 last_run.log 出现本轮(16:27 之后)的「=== 全部完成」后,为已下载视频补字幕并内嵌。"""
import importlib.util, os, subprocess, sys, time
spec = importlib.util.spec_from_file_location('d5', r'D:/AGENT/tools/youtube_fetcher/daily_top5.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
LOG = m.LOG
start_line = None
print("等待本轮下载结束(盯 last_run.log)...", flush=True)
deadline = time.time() + 90 * 60
while time.time() < deadline:
    try:
        with open(LOG, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        time.sleep(60); continue
    starts = [i for i, l in enumerate(lines) if "=== 开始" in l]
    done = [i for i, l in enumerate(lines) if "=== 全部完成" in l]
    if starts and done and done[-1] > starts[-1]:
        print("检测到本轮下载已结束", flush=True)
        break
    time.sleep(60)
else:
    print("等待超时,退出", flush=True); sys.exit(1)
time.sleep(30)  # 留给日志落盘
env = dict(os.environ); env.pop("NODE_OPTIONS", None)
ff = m._ffmpeg()
m._ensure_pot_server()
base = ["--proxy", m.PROXY, "--cookies", m.COOKIES, "--impersonate", "chrome", "--js-runtimes", "node",
        "--extractor-args", "youtube:fetch_pot=always", "--ffmpeg-location", ff]
for kw in os.listdir(m.ROOT):
    folder = os.path.join(m.ROOT, kw)
    if os.path.isdir(folder) and any(n.endswith(".mp4") for n in os.listdir(folder)):
        print(f"--- {kw} ---", flush=True)
        m.fetch_subs(folder, kw, env, base)
        m.embed_subs(folder, ff, kw)
print("DONE", flush=True)
