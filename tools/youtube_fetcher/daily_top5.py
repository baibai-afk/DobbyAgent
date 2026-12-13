#!/usr/bin/env python3
"""每日热门视频自动下载(多关键词,每关键词一个文件夹,每次运行前清空旧视频)。

YouTube 官方 Trending 已下线,用「搜索 + 播放量排序 + 本周上传」模拟热门榜:
  https://www.youtube.com/results?search_query=<query>&sp=CAMSBAgDEAE

文件夹结构(每个关键词一个文件夹):
  downloads/daily_top5/科技/   downloads/daily_top5/游戏/   ...

用法:
  py -3.12 daily_top5.py               # 按下面的 KEYWORDS 全量跑
  py -3.12 daily_top5.py 科技 游戏    # 临时只跑指定关键词
  py -3.12 daily_top5.py --dry         # 只列出每个关键词的榜单前 5,不下载

每次下载会先删掉对应文件夹里的旧视频(程序自己管理的目录,放心)。
"""
import importlib.util
import os
import re
import shutil
import time
import subprocess
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

# ===== 在这里改每天要下载的关键词 =====
KEYWORDS = ["minecraft", "valorant", "Roblox", "League of Legends", "Counter-Strike 2"]

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import bili_channels as bili   # noqa: E402  频道是否已有 B 站号
ROOT = os.environ.get("YTF_ROOT") or os.path.join(BASE, "downloads", "daily_top5")
LOG = os.path.join(ROOT, "last_run.log")
COOKIES = os.path.join(BASE, "cookies.txt")
PROXY = os.environ.get("YTF_PROXY", "http://127.0.0.1:7897")
DRY = "--dry" in sys.argv
MAX_ITEMS = int(os.environ.get("YTF_MAX_ITEMS", "5"))
MAX_SECONDS = 900      # 单条视频最长 15 分钟
SCAN_LIMIT = 40        # 榜单往下扫多少条来凑满 5 个合规视频
# 失败重试:没凑满目标数量的关键词,每隔 RETRY_WAIT 分钟再来一轮,共 RETRY_ROUNDS 轮
RETRY_ROUNDS = int(os.environ.get("YTF_RETRY_ROUNDS", "4"))
RETRY_WAIT = int(os.environ.get("YTF_RETRY_WAIT", "15"))
# 只下载该语言的原声视频(取视频自动字幕的原始轨语言);留空则不限语言
LANGUAGE = os.environ.get("YTF_LANG", "en")


def _ffmpeg() -> str | None:
    if p := shutil.which("ffmpeg"):
        return p
    try:  # py3.12 环境自带 imageio-ffmpeg 的二进制
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def search_url(query: str) -> str:
    return (
        "https://www.youtube.com/results?search_query="
        + urllib.parse.quote_plus(query)
        + "&sp=CAMSBAgDEAE"  # 播放量排序 + 本周上传
    )


def clear_folder(path: str) -> int:
    """删除文件夹里的所有文件,返回删除数量。单个文件失败不拖垮整体。"""
    n = 0
    if os.path.isdir(path):
        for name in os.listdir(path):
            p = os.path.join(path, name)
            try:
                if os.path.isfile(p) or os.path.islink(p):
                    os.remove(p)
                    n += 1
                elif os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                    n += 1
            except OSError as e:
                log(f"  清理失败(跳过) {name[:60]}: {e}")
    return n


def run_yt_dlp(args: list[str], env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "yt_dlp", *args],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env, timeout=3600 * 3,
    )


def fetch_subs(folder: str, query: str, env: dict, base_args: list[str]) -> None:
    """为已下载的视频抓字幕。单独一轮温和进行:429 不致命,字幕失败只少字幕不废视频。"""
    import re
    ids = []
    for name in os.listdir(folder):
        if not name.endswith(".mp4") or re.search(r"\.f\d+", name) or name.endswith(".tmp.mp4"):
            continue
        m = re.search(r"\[([A-Za-z0-9_-]{11})\]\.mp4$", name)
        if m:
            ids.append(m.group(1))
    if not ids:
        return
    batch = os.path.join(folder, "_subs_batch.txt")
    with open(batch, "w", encoding="utf-8") as f:
        f.write("\n".join(f"https://www.youtube.com/watch?v={i}" for i in ids))
    cmd = [
        *base_args, "--skip-download", "--no-overwrites",
        "--write-subs", "--write-auto-subs",
        # 自动翻译轨道命名是「目标-来源」(zh-Hans-en / zh-Hans-ko...),
        # 只列常见来源语言,避免 zh.* 把 20 多个变体全抓一遍触发 429
        "--sub-langs", ("zh-Hans-en,zh-Hans-ko,zh-Hans-ja,zh-Hans-id,zh-Hans-pt,"
                        "zh-Hans-es,zh-Hans-ru,zh-Hans-hi,zh-Hans,zh,en"),
        "--convert-subs", "srt",
        "--sleep-requests", "1",      # timedtext 接口对 429 很敏感,放慢点
        "-o", os.path.join(folder, "%(title)s [%(id)s].%(ext)s"),
        "-a", batch,
    ]
    proc = run_yt_dlp(cmd, env)
    try:
        os.remove(batch)
    except OSError:
        pass
    n_srt = len([n for n in os.listdir(folder) if n.endswith(".srt")])
    if proc.returncode:
        log(f"[{query}] 字幕抓取部分失败(rc={proc.returncode}),已取到 {n_srt} 个 srt")
    else:
        log(f"[{query}] 字幕抓取完成: {n_srt} 个 srt")


def normalize_srt(path: str) -> str:
    """清洗滚动式自动字幕(同一句重复 2~3 次),返回清洗后的 srt 路径。

    YouTube 的自动字幕是「上一条 + 新增」甚至「滚动窗口」形态,直接内嵌
    会出现每句重复两遍、还夹着 10 毫秒空壳条。清洗逻辑在 clean_srt.py。
    """
    try:
        spec = importlib.util.spec_from_file_location(
            "clean_srt", os.path.join(BASE, "clean_srt.py"))
        cs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cs)
        cues = cs.parse(path)
        cleaned = cs.clean(cues)
    except Exception as exc:                       # 清洗失败不影响正常出片
        log(f"字幕清洗跳过({exc.__class__.__name__}): {os.path.basename(path)[:50]}")
        return path
    if len(cleaned) >= len(cues) * 0.98 or not cleaned:
        return path
    out = path[:-4] + ".__clean.srt"
    cs.dump(cleaned, out)
    return out


def write_sidecar(video: str, srt: str) -> None:
    """在视频旁边写一份同名 .srt(带 BOM),并同步一份到 bilibili字幕/(无 BOM)。

    mov_text 是软字幕,Windows 自带播放器不认,而「视频同名.srt」几乎所有
    播放器都会自动加载,所以两条路一起给。B 站上传字幕要求 UTF-8 无 BOM,
    单独放一份省得用户自己转。
    """
    try:
        data = open(srt, "rb").read()
    except OSError:
        return
    plain = data[3:] if data.startswith(b"\xef\xbb\xbf") else data
    try:
        with open(video[:-4] + ".srt", "wb") as f:
            f.write(data if data.startswith(b"\xef\xbb\xbf") else b"\xef\xbb\xbf" + data)
    except OSError:
        pass
    try:
        bil = os.path.join(ROOT, "bilibili字幕")
        os.makedirs(bil, exist_ok=True)
        with open(os.path.join(bil, os.path.basename(video)[:-4] + ".srt"), "wb") as f:
            f.write(plain)
    except OSError:
        pass


def srt_lang(srt: str) -> str:
    """按字幕正文判断语言:有汉字就是中文。

    不能只看文件名——清洗后的临时文件叫 xxx.__clean.srt,名字里没有 zh,
    之前就是这样把中文字幕标成了 eng。
    """
    if "zh" in os.path.basename(srt).lower():
        return "chi"
    try:
        body = open(srt, encoding="utf-8", errors="ignore").read(4000)
    except OSError:
        return "eng"
    return "chi" if re.search(r"[\u4e00-\u9fff]", body) else "eng"


def embed_one(video: str, srt: str, ff: str) -> bool:
    """把一条字幕软封装进单个 mp4。成功返回 True。"""
    if "Subtitle:" in subprocess.run([ff, "-i", video], capture_output=True, text=True,
                                     encoding="utf-8", errors="replace").stderr:
        return False  # 已经有字幕轨,不重复叠加
    lang = srt_lang(srt)
    tmp = video + ".tmp.mp4"
    proc = subprocess.run(
        [ff, "-y", "-loglevel", "error", "-i", video, "-i", srt,
         "-map", "0", "-map", "1:0", "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text",
         "-metadata:s:s:0", f"language={lang}", tmp],
        capture_output=True, text=True, timeout=600)
    if proc.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 0:
        os.replace(tmp, video)
        write_sidecar(video, srt)   # 同时放一份同名 .srt,给不认 mov_text 的播放器兜底
        return True
    if os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    log(f"字幕内嵌失败: {os.path.basename(video)[:60]} {proc.stderr.strip()[:150]}")
    return False


def embed_subs(folder: str, ff: str | None, query: str) -> None:
    """把中文字幕(没有就用英文)软封装进 mp4。"""
    if not ff:
        return
    import re
    for name in os.listdir(folder):
        if not name.endswith(".mp4") or re.search(r"\.f\d+", name) or name.endswith(".tmp.mp4"):
            continue
        stem = name[:-4]
        video = os.path.join(folder, name)
        if not os.path.isfile(video):
            continue
        srt_zh = srt_en = None
        zh_cands: list[str] = []
        for cand in os.listdir(folder):
            if not cand.startswith(stem) or not cand.endswith(".srt"):
                continue
            low = cand.lower()
            if "zh" in low or ".chi" in low:
                zh_cands.append(os.path.join(folder, cand))
            elif ".en" in low:
                srt_en = srt_en or os.path.join(folder, cand)
        if zh_cands:
            # 优先简体(zh-Hans),其次其它中文,最后繁体;避免抓到 zh-Hant 或翻译轨的杂乱版本
            def _prio(p: str) -> int:
                low = os.path.basename(p).lower()
                return 0 if "zh-hans" in low else (2 if "zh-hant" in low else 1)
            srt_zh = sorted(zh_cands, key=_prio)[0]
        srt = srt_zh or srt_en
        if not srt:
            continue
        srt = normalize_srt(srt)      # 压掉自动字幕的滚动重复
        if embed_one(video, srt, ff):
            log(f"[{query}] 已内嵌{'中文' if srt_zh else '英文'}字幕: {name[:60]}")
            for f in (srt_zh, srt_en):
                if f and os.path.exists(f):
                    try:
                        os.remove(f)
                    except OSError:
                        pass


def clean_subs(folder: str) -> int:
    """删掉文件夹里所有字幕中间文件(vtt/srt),内嵌完成后调用。

    「与视频同名的 .srt」是要留给播放器的外挂字幕,不能删。
    """
    keep = {n[:-4] + ".srt" for n in os.listdir(folder) if n.endswith(".mp4")}
    n = 0
    for name in os.listdir(folder):
        if name.endswith((".srt", ".vtt")) and name not in keep:
            try:
                os.remove(os.path.join(folder, name))
                n += 1
            except OSError:
                pass
    return n


def blocked_channels() -> tuple[list[str], list[str]]:
    """手动黑名单:blocked_channels.txt,一行一个。

    "xxx"  -> 频道名包含 xxx 就跳过
    "=xxx" -> 频道名完全等于 xxx 才跳过(用于容易误伤的高频词)
    """
    path = os.path.join(BASE, "blocked_channels.txt")
    subs, exact = [], []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                if s.startswith("="):
                    exact.append(s[1:].strip().lower())
                else:
                    subs.append(s.lower())
    return subs, exact


def scan(query: str, env: dict, base_args: list[str]) -> list[dict]:
    """扫榜单前 40 条(id/频道/时长/播放量/标题),不下载。"""
    cmd = [
        *base_args, "--flat-playlist", "--playlist-items", f"1-{SCAN_LIMIT}",
        "--print", "CAND|%(id)s|%(uploader)s|%(duration)s|%(view_count)s|%(title)s",
        search_url(query),
    ]
    proc = run_yt_dlp(cmd, env)
    out = []
    for line in (proc.stdout or "").splitlines():
        if not line.startswith("CAND|"):
            continue
        parts = line.split("|", 5)
        if len(parts) < 6:
            continue
        _, vid, uploader, dur, views, title = parts
        try:
            dur = int(float(dur))
        except ValueError:
            dur = 0
        out.append({"id": vid, "uploader": uploader.strip(), "dur": dur,
                    "views": views.strip(), "title": title.strip()})
    return out


_DETECT = None


def _detect_lang(text: str) -> str | None:
    """离线语言识别(langdetect),失败返回 None。"""
    global _DETECT
    if _DETECT is None:
        try:
            from langdetect import DetectorFactory, detect
            DetectorFactory.seed = 0        # 固定随机种子,结果可复现
            _DETECT = detect
        except ImportError:
            return None
    try:
        return _DETECT(text)
    except Exception:
        return None


def video_lang(vid: str) -> str | None:
    """判断视频的原声语言,返回两位语言代码(en/zh/id/es/...),判定不了返回 None。

    YouTube 各客户端的音轨元数据基本都拿不到 language,自动字幕又混着
    全量翻译语种(翻译轨也带 -orig),唯一可靠的免费信号是标题+简介的
    文本语言。langdetect 纯离线,不增加对 YouTube 的请求。
    """
    try:
        import yt_dlp
        from yt_dlp.networking.impersonate import ImpersonateTarget
    except ImportError:
        return None
    opts = {
        "quiet": True, "no_warnings": True, "skip_download": True,
        "proxy": PROXY, "cookiefile": COOKIES,
        "impersonate": ImpersonateTarget("chrome"),
        "extractor_args": {"youtube": {"fetch_pot": ["always"]}},
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}",
                                    download=False, process=False)
    except Exception:
        return None
    if not info:
        return None
    lang = info.get("language")
    if lang:
        return str(lang)[:2]
    # 标题权重加倍,简介截前 1200 字符(再长基本是标签和链接,反而添乱)
    title = str(info.get("title") or "")
    desc = str(info.get("description") or "")[:1200]
    text = " ".join([title, title, desc]).strip().lower()
    if len(text) < 20:
        return None
    code = _detect_lang(text)
    if not code:
        return None
    return code.split("-")[0]


def pick_targets(cands: list[dict], query: str) -> list[dict]:
    """按时长/语言/B站是否已有号/黑名单筛,凑满 MAX_ITEMS 个就停。"""
    blocked, blocked_exact = blocked_channels()
    picked = []
    for c in cands:
        if len(picked) >= MAX_ITEMS:
            break
        label = f"{c['title'][:50]} | {c['uploader']}"
        if c["dur"] and c["dur"] > MAX_SECONDS:
            log(f"[{query}] 跳过(超过{MAX_SECONDS // 60}分钟 {c['dur'] // 60}分): {label}")
            continue
        low = c["uploader"].lower().strip()
        if low in blocked_exact or any(b in low for b in blocked):
            log(f"[{query}] 跳过(手动黑名单): {label}")
            continue
        hit, why = bili.check(c["uploader"])
        if hit:
            log(f"[{query}] 跳过(作者已有B站号,{why}): {label}")
            continue
        if LANGUAGE:
            lang = video_lang(c["id"])
            if lang and lang.lower() != LANGUAGE:
                log(f"[{query}] 跳过(非{LANGUAGE}视频,原声{lang}): {label}")
                continue
            if lang is None:
                log(f"[{query}] 提示: 语言判定不了,保留 {c['title'][:40]}")
        picked.append(c)
    if len(picked) < MAX_ITEMS:
        log(f"[{query}] 提示: 只筛出 {len(picked)} 个合规视频(扫了 {len(cands)} 条榜单)")
    return picked


_BOT_BLOCKED = False   # 一旦被判定机器人,本轮其余关键词直接跳过,别白跑半小时


def process_keyword(query: str, ff: str | None, env: dict) -> tuple[int, int]:
    """处理单个关键词:扫榜 -> 筛选 -> 下载 -> 清理旧文件。返回 (下载成功数, 失败视频数)。"""
    global _BOT_BLOCKED
    if _BOT_BLOCKED:
        log(f"[{query}] 跳过: 本轮已确认被 YouTube 判定机器人,其余关键词不再尝试")
        return 0, 0, None
    folder = os.path.join(ROOT, query)
    os.makedirs(folder, exist_ok=True)

    out_tmpl = os.path.join(folder, "%(title)s [%(id)s].%(ext)s")
    base_args = [
        "--proxy", PROXY,
        "--cookies", COOKIES,
        "--impersonate", "chrome",   # 伪装 Chrome TLS 指纹,绕过数据中心 IP 的 bot check
        "--js-runtimes", "node",
        "--extractor-args", "youtube:fetch_pot=always",  # 强制附带 PO Token(bgutil)
        # 走 HTTP 服务取 PO Token:script 模式下 yt-dlp 拉起 generate_once.js 会 15s 超时
        # (实测手动跑正常,被 yt-dlp 调起来就卡),HTTP 模式复用常驻服务,稳定得多
        "--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416",
    ]
    if ff:
        base_args += ["--ffmpeg-location", ff]

    cands = scan(query, env, base_args)
    picked = pick_targets(cands, query)
    for i, c in enumerate(picked, 1):
        log(f"[{query}] 榜单 {i}. {c['id']} {c['views']} 播放 | {c['title'][:60]} | {c['uploader']}")

    if DRY:
        return 0, 0, None
    if not picked:
        log(f"[{query}] 没有符合条件的新视频,跳过下载")
        return 0, 0, 0

    # 先下后清:先记下现有旧文件,等真的有新视频落地再删,
    # 避免「清空文件夹 → 全部下载失败 → 什么都不剩」
    old_files = []
    for name in os.listdir(folder):
        p = os.path.join(folder, name)
        if os.path.isfile(p) or os.path.islink(p):
            old_files.append(p)
    started = time.time()

    cmd = [
        *base_args,
        # 只下不超过 MAX_SECONDS 的非直播视频(扫榜时已过滤,这里兜底)
        "--match-filters", f"!is_live & duration<={MAX_SECONDS}",
        # 720p30fps 封顶:60fps 游戏视频码率翻倍(单文件 200MB+),30fps 直接省一半
        # 优先 avc1 编码(播放兼容性最好),其次任意 DASH
        "-f", "bv*[height<=720][fps<=30][vcodec^=avc1][protocol!=m3u8_native]+ba[protocol!=m3u8_native]"
              "/bv*[height<=720][fps<=30][protocol!=m3u8_native]+ba[protocol!=m3u8_native]"
              "/bv*[height<=720][protocol!=m3u8_native]+ba[protocol!=m3u8_native]"
              "/b[protocol!=m3u8_native]",
        "-N", "8",  # 并发分片:YouTube 对机房 IP 按连接限速,多连接可叠加带宽
        "--merge-output-format", "mp4",
        # 字幕不在这轮下:并行跑时 timedtext 接口会被 429 限流,
        # 且字幕下载失败默认致命,会把整个视频连带废掉。字幕在 fetch_subs 里单独抓
        # --no-mtime:不让 yt-dlp 把文件 mtime 写成 YouTube 原上传时间。
        # 否则「按 mtime 删旧视频」(下方)和 folder_new 计数都会把刚下载的
        # 新视频误判成旧文件删掉(2026-11-30 实际发生过,新视频进了回收站)
        "--no-overwrites", "--no-mtime", "--retries", "3",
        "--print", "after_move:DOWNLOAD|%(title)s",
        "-o", out_tmpl,
        *[f"https://www.youtube.com/watch?v={c['id']}" for c in picked],
    ]

    proc = run_yt_dlp(cmd, env)
    out, err = proc.stdout, proc.stderr or ""

    n_down = 0
    for line in out.splitlines():
        if line.startswith("DOWNLOAD|"):
            n_down += 1
            log(f"[{query}] 已下载 {n_down}. {line.split('|', 1)[1]}")

    fail = sum(1 for line in err.splitlines()
               if "ERROR:" in line
               and "Unable to download video subtitles" not in line)  # 字幕错误不致命,不计失败
    for line in err.splitlines():
        if "ERROR:" in line:
            log(f"[{query}] ERROR {line.strip()[:200]}")

    if n_down:
        removed = 0
        for p in old_files:
            try:
                # 比本次开始时间旧的才算旧文件;同名文件被 --no-overwrites 保留下来的不动
                if os.path.exists(p) and os.path.getmtime(p) < started - 1:
                    os.remove(p)
                    removed += 1
            except OSError:
                pass
        if removed:
            log(f"[{query}] 已删除旧视频 {removed} 个")
        fetch_subs(folder, query, env, base_args)
        embed_subs(folder, ff, query)
        clean_subs(folder)

    if n_down == 0 and "Sign in to confirm you" in err:
        _BOT_BLOCKED = True
        log(f"[{query}] 被 YouTube 判定为机器人:代理节点出口 IP 已被标记,请换节点后重跑"
            "(cookie 失效也会导致同样提示,可先跑 make-cookies.bat)")
    if proc.returncode != 0 or n_down < len(picked):
        tail = [l.strip() for l in err.splitlines() if l.strip()][-3:]
        for l in tail:
            log(f"[{query}] 诊断: rc={proc.returncode} {l[:200]}")
    log(f"[{query}] 完成: 新下载 {n_down}/{len(picked)}, 失败 {fail}")
    return n_down, fail, len(picked)


def _ensure_pot_server() -> None:
    """确保 bgutil HTTP POT 服务在 127.0.0.1:4416,不在就拉起一个(后台常驻)。"""
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:4416/ping", timeout=3):
            return  # 已经在跑
    except Exception:
        pass
    script = os.path.expanduser("~/bgutil-ytdlp-pot-provider/server/build/main.js")
    node = shutil.which("node") or r"C:\Users\baijinhua150\.workbuddy\binaries\node\versions\22.22.2-6\node.exe"
    if not (node and os.path.isfile(script)):
        log("提示: bgutil HTTP 服务不可用,将退回 script 模式取 PO Token")
        return
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([node, script, "--port", "4416", "--host", "127.0.0.1"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, start_new_session=os.name != "nt")
    for _ in range(10):
        try:
            with urllib.request.urlopen("http://127.0.0.1:4416/ping", timeout=2):
                log("已拉起 bgutil HTTP POT 服务 (127.0.0.1:4416)")
                return
        except Exception:
            __import__("time").sleep(1)
    log("提示: bgutil HTTP 服务启动失败,将退回 script 模式取 PO Token")


def prune_bilibili_subs(keywords: list[str]) -> int:
    """清掉 bilibili字幕/ 里已经没有对应视频的字幕,免得越攒越乱。"""
    bil = os.path.join(ROOT, "bilibili字幕")
    if not os.path.isdir(bil):
        return 0
    alive = set()
    for kw in os.listdir(ROOT):
        folder = os.path.join(ROOT, kw)
        if os.path.isdir(folder) and folder != bil:
            for n in os.listdir(folder):
                if n.endswith(".mp4"):
                    alive.add(n[:-4] + ".srt")
    n = 0
    for name in os.listdir(bil):
        if name.endswith(".srt") and name not in alive:
            try:
                os.remove(os.path.join(bil, name))
                n += 1
            except OSError:
                pass
    if n:
        log(f"清理过期 B 站字幕 {n} 个")
    return n


def main() -> int:
    keywords = [a for a in sys.argv[1:] if not a.startswith("--")] or KEYWORDS
    os.makedirs(ROOT, exist_ok=True)
    if not os.path.exists(COOKIES):
        log(f"ERROR cookies 不存在: {COOKIES} (请先运行 make-cookies.bat)")
        return 2

    env = dict(os.environ)
    env.pop("NODE_OPTIONS", None)  # 防 n-sig 求解 ERR_ACCESS_DENIED
    ff = _ffmpeg()
    if not DRY:
        _ensure_pot_server()

    log(f"=== 开始,关键词={keywords} 模式={'dry' if DRY else 'download'} ===")

    def work(kw: str) -> tuple[str, int, int, int | None]:
        try:
            d, f, picked_n = process_keyword(kw, ff, env)
            return kw, d, f, picked_n
        except subprocess.TimeoutExpired:
            log(f"[{kw}] ERROR 超时,跳过")
            return kw, 0, 1, None
        except Exception as e:
            log(f"[{kw}] ERROR {e}")
            return kw, 0, 1, None

    def folder_new(kw: str, since: float) -> int:
        """本轮开始之后落地的视频数(--no-overwrites 保留下来的同名旧文件不算)。"""
        fol = os.path.join(ROOT, kw)
        if not os.path.isdir(fol):
            return 0
        return sum(1 for n in os.listdir(fol) if n.endswith(".mp4")
                   and os.path.getmtime(os.path.join(fol, n)) >= since - 5)

    def run_round(pool, kws: list[str], targets: dict) -> None:
        """跑一轮下载,更新 targets(每个关键词本轮筛出的目标数量)。"""
        nonlocal total_down, total_fail
        for kw, d, f, picked_n in pool.map(work, kws):
            log(f"[{kw}] >>> 小计: 下载 {d}, 失败 {f}")
            if picked_n is not None:
                targets[kw] = picked_n
            total_down += d
            total_fail += f

    # 并行下载:YouTube 对机房 IP 按连接限速,多关键词同时跑可叠加带宽
    total_down = total_fail = 0
    targets: dict = {}
    started = time.time()
    with ThreadPoolExecutor(max_workers=min(3, len(keywords))) as pool:
        run_round(pool, keywords, targets)
        if not DRY:
            # 重试:没凑满目标数量的关键词,每隔 RETRY_WAIT 分钟再来一轮。
            # 节点被临时限流/代理抖动/中途换节点,都可能让下一轮成功
            rnd = 1
            while rnd <= RETRY_ROUNDS:
                pending = [kw for kw in keywords
                           if folder_new(kw, started) < targets.get(kw, MAX_ITEMS)]
                if not pending:
                    break
                log(f"=== 第 {rnd + 1} 轮重试,{RETRY_WAIT} 分钟后开始: {pending} ===")
                globals()["_BOT_BLOCKED"] = False   # 说不定期间节点已换/限制已解除
                time.sleep(RETRY_WAIT * 60)
                run_round(pool, pending, targets)
                rnd += 1

    if DRY:
        log("=== dry 完成 ===")
        return 0
    if not DRY:
        prune_bilibili_subs(keywords)
        unfinished = [kw for kw in keywords
                      if folder_new(kw, started) < targets.get(kw, MAX_ITEMS)]
        if unfinished:
            log(f"提示: 重试 {RETRY_ROUNDS} 轮后仍未凑满: {unfinished} "
                f"(节点被标记或本周合规视频不足)")
    log(f"=== 全部完成: 共下载 {total_down}, 失败 {total_fail} ===")
    return 1 if (total_down == 0 and total_fail > 0) else 0


if __name__ == "__main__":
    sys.exit(main())
