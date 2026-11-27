#!/usr/bin/env python3
"""B 站游戏排行榜 -> YouTube 对应视频(报告 + 下载 + 字幕)。

流程:
  1. 拉 B 站游戏榜(ranking/v2?rid=4;tname=类型子分区,title=内容,stat.view=B站播放量)
  2. 对每条:从标题提取游戏名(内容),读热评/回复推断风格(搞笑/高燃/恐怖/教程/剧情/速通/挑战/评测/实况)
  3. 组合搜索词「游戏名英文 + 风格英文」去 YouTube 搜
  4. 过滤播放量 >= YTF_MIN_VIEWS(默认 50 万),跳过游戏官方号/发行商(和 B 站是同一个视频),
     取相关度最高的非官方创作者视频
  5. 产出报告(CSV + Markdown),并下载匹配到的视频 + 抓字幕内嵌(复用 daily_top5 管线)

用法:
  py -3.12 bili_to_youtube.py                 # 处理榜单前 YTF_BILI_TOP_N(默认 30)条
  py -3.12 bili_to_youtube.py --dry           # 只匹配 + 出报告,不下载、不抓字幕
  py -3.12 bili_to_youtube.py --limit=10      # 只处理前 10 条

下载目录:downloads/bili_to_yt/(文件名带 [视频id],不同条目命中同一视频时只下一次)。
"""

import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import bili_channels as bc  # noqa: E402  B 站鉴权(代理 + buvid 指纹)
import daily_top5 as d5     # noqa: E402  复用下载/字幕/后处理管线

# Windows 控制台默认 GBK,emoji(✅/⚠️)会触发 UnicodeEncodeError;统一按 UTF-8 输出
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

# ===== 可调参数(环境变量可覆盖)=====
ROOT = os.environ.get("YTF_ROOT") or os.path.join(BASE, "downloads", "bili_to_yt")
TOP_N = int(os.environ.get("YTF_BILI_TOP_N", "30"))
MIN_VIEWS = int(os.environ.get("YTF_MIN_VIEWS", "500000"))   # YouTube 播放量门槛:50 万
SEARCH_N = 20          # 每个搜索词在 YouTube 搜多少条(相关度排序)
DRY = "--dry" in sys.argv
LIMIT = next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--limit=")), TOP_N)

PROXY = d5.PROXY
COOKIES = d5.COOKIES
# 复用 daily_top5 的下载目录/日志,让 fetch_subs/embed_subs/write_sidecar 落到本脚本的 ROOT
d5.ROOT = ROOT
d5.LOG = os.path.join(ROOT, "last_run.log")
log = d5.log

# ===== 中文游戏名 -> 英文搜索词(长键优先匹配,避免「我的世界」被「世界」截胡)=====
# 覆盖:米哈游/国区二次元手游、主流手游、电竞、单机/主机、桌游棋牌。按需继续追加。
GAME_ALIASES = {
    # --- 米哈游 / 国区二次元手游 ---
    "崩坏：星穹铁道": "Honkai Star Rail",
    "崩坏星穹铁道": "Honkai Star Rail",
    "崩坏3rd": "Honkai Impact 3rd",
    "崩坏3": "Honkai Impact 3rd",
    "崩坏三": "Honkai Impact 3rd",
    "崩坏学园2": "Honkai Gakuen 2",
    "原神": "Genshin Impact",
    "绝区零": "Zenless Zone Zero",
    "未定事件簿": "Tears of Themis",
    "鸣潮": "Wuthering Waves",
    "明日方舟": "Arknights",
    "碧蓝航线": "Azur Lane",
    "少女前线": "Girls' Frontline",
    "尘白禁区": "Snowbreak: Containment Zone",
    "战双帕弥什": "Punishing: Gray Raven",
    "重返未来1999": "Reverse: 1999",
    "第五人格": "Identity V",
    "阴阳师": "Onmyoji",
    "幻塔": "Tower of Fantasy",
    "光遇": "Sky: Children of the Light",
    "无限暖暖": "Infinity Nikki",
    "恋与深空": "Love and Deepspace",
    # --- 主流手游 ---
    "王者荣耀": "Honor of Kings",
    "和平精英": "PUBG Mobile",
    "使命召唤手游": "Call of Duty Mobile",
    "英雄联盟手游": "League of Legends: Wild Rift",
    "金铲铲之战": "Teamfight Tactics",
    "云顶之弈": "Teamfight Tactics",
    "暗区突围": "Arena Breakout",
    "逆水寒": "Justice Online",
    "蛋仔派对": "Eggy Party",
    "迷你世界": "Mini World",
    # --- 电竞 ---
    "英雄联盟": "League of Legends",
    "无畏契约": "Valorant",
    "守望先锋2": "Overwatch 2",
    "守望先锋": "Overwatch",
    "穿越火线": "CrossFire",
    "绝地求生": "PUBG",
    "永劫无间": "Naraka: Bladepoint",
    "DOTA2": "Dota 2",
    "dota2": "Dota 2",
    "星际争霸2": "StarCraft 2",
    "星际争霸": "StarCraft",
    "炉石传说": "Hearthstone",
    "魔兽世界": "World of Warcraft",
    "风暴英雄": "Heroes of the Storm",
    "彩虹六号": "Rainbow Six Siege",
    "街头霸王": "Street Fighter",
    "街霸": "Street Fighter",
    "拳皇": "The King of Fighters",
    "铁拳": "Tekken",
    "真人快打": "Mortal Kombat",
    "CS2": "Counter-Strike 2",
    "CSGO": "Counter-Strike",
    "csgo": "Counter-Strike",
    "apex": "Apex Legends",
    "Apex": "Apex Legends",
    # --- 单机 / 主机 ---
    "黑神话：悟空": "Black Myth: Wukong",
    "黑神话悟空": "Black Myth: Wukong",
    "艾尔登法环": "Elden Ring",
    "只狼": "Sekiro",
    "黑暗之魂": "Dark Souls",
    "黑魂": "Dark Souls",
    "血源诅咒": "Bloodborne",
    "血源": "Bloodborne",
    "荒野大镖客": "Red Dead Redemption",
    "赛博朋克2077": "Cyberpunk 2077",
    "赛博朋克": "Cyberpunk 2077",
    "博德之门3": "Baldur's Gate 3",
    "博德之门": "Baldur's Gate 3",
    "怪物猎人": "Monster Hunter",
    "最终幻想": "Final Fantasy",
    "生化危机": "Resident Evil",
    "寂静岭": "Silent Hill",
    "暗黑破坏神": "Diablo",
    "上古卷轴": "Skyrim",
    "老滚": "Skyrim",
    "塞尔达": "Zelda",
    "王国之泪": "Zelda: Tears of the Kingdom",
    "宝可梦": "Pokemon",
    "口袋妖怪": "Pokemon",
    "马里奥": "Mario",
    "战神": "God of War",
    "最后生还者": "The Last of Us",
    "神秘海域": "Uncharted",
    "对马岛之魂": "Ghost of Tsushima",
    "蜘蛛侠": "Spider-Man",
    "巫师3": "The Witcher 3",
    "巫师": "The Witcher 3",
    "刺客信条": "Assassin's Creed",
    "孤岛惊魂": "Far Cry",
    "看门狗": "Watch Dogs",
    "辐射": "Fallout",
    "战地": "Battlefield",
    "使命召唤": "Call of Duty",
    "堡垒之夜": "Fortnite",
    "模拟人生": "The Sims",
    "动物森友会": "Animal Crossing",
    "空洞骑士": "Hollow Knight",
    "奥日": "Ori",
    "死亡细胞": "Dead Cells",
    "哈迪斯": "Hades",
    "以撒的结合": "Binding of Isaac",
    "杀戮尖塔": "Slay the Spire",
    "吸血鬼幸存者": "Vampire Survivors",
    "潜水员戴夫": "Dave the Diver",
    "消逝的光芒": "Dying Light",
    "求生之路": "Left 4 Dead",
    "我的世界": "Minecraft",
    "泰拉瑞亚": "Terraria",
    "星露谷物语": "Stardew Valley",
    "星露谷": "Stardew Valley",
    "英灵神殿": "Valheim",
    "僵尸毁灭工程": "Project Zomboid",
    "饥荒": "Don't Starve",
    "方舟": "ARK Survival",
    "双人成行": "It Takes Two",
    "逃离塔科夫": "Escape from Tarkov",
    "幻兽帕鲁": "Palworld",
    "如龙": "Yakuza",
    "人中之龙": "Yakuza",
    "GTA5": "GTA V",
    "GTA6": "GTA VI",
    "gta5": "GTA V",
    "gta6": "GTA VI",
    # --- 桌游棋牌(非电子游戏,手动补映射) ---
    "海龟汤": "situation puzzle",
    "三国杀": "Sanguosha",
    "狼人杀": "Werewolf",
    "剧本杀": "murder mystery game",
    "谁是卧底": "Spyfall",
    "游戏王": "Yu-Gi-Oh!",
    "万智牌": "Magic: The Gathering",
    "大富翁": "Monopoly",
    "密室逃脱": "escape room",
    "UNO": "UNO",
}

# ===== 风格: (中文标签, 英文搜索后缀, 命中关键词)=====
STYLES = [
    ("搞笑", "funny moments", ["哈哈", "笑死", "好笑", "搞笑", "沙雕", "整活", "绷不住",
                               "乐死", "鬼畜", "抽象", "节目效果", "综艺"]),
    ("高燃", "highlights", ["燃", "热血", "高燃", "名场面", "集锦", "精彩操作", "神操作",
                            "太强", "帅炸", "操作", "极限反杀"]),
    ("恐怖", "horror", ["恐怖", "吓死", "害怕", "惊悚", "细思极恐", "不敢看", "高能",
                        "san值", "背后发凉", "阴间"]),
    ("教程", "tutorial", ["教程", "教学", "攻略", "怎么", "如何", "新手", "技巧", "干货",
                          "入门", "保姆级", "配置", "解析", "思路"]),
    ("剧情", "story", ["剧情", "催泪", "感人", "泪目", "刀子", "刀我", "哭", "故事",
                       "结局", "意难平"]),
    ("速通", "speedrun", ["速通", "世界纪录", "最快", "竞速", "秒杀", "跳关"]),
    ("挑战", "challenge", ["挑战", "极限", "一命", "无伤", "通关", "地狱难度", "生存"]),
    ("评测", "review", ["评测", "测评", "分析", "锐评", "值不值", "盘点", "排名", "对比"]),
    ("实况", "gameplay", ["实况", "录播", "第一视角", "开荒", "流程", "通关实录", "直播"]),
]

# 只下 1080p 封顶、优先 avc1、禁 HLS(和 daily_top5 一致,播放兼容性最好)
FORMAT = ("bv*[height<=1080][vcodec^=avc1][protocol!=m3u8_native]+ba[protocol!=m3u8_native]"
          "/bv*[height<=1080][protocol!=m3u8_native]+ba[protocol!=m3u8_native]"
          "/b[protocol!=m3u8_native]")

# 官方/发行商号黑名单:这类号发的内容和 B 站官方号是同一个视频,匹配出来没有意义
PUBLISHERS = ("hoyoverse", "mihoyo", "米哈游", "riotgames", "tencentgames", "neteasegames",
              "网易游戏", "腾讯游戏", "blizzard", "epicgames", "ubisoft", "electronicarts",
              "activision", "konami", "capcom", "squareenix", "bandainamco", "sega", "nintendo")


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z一-鿿]", "", (s or "").lower())


def _is_official(channel: str, game: str) -> bool:
    """判断一个 YouTube 频道是不是该游戏的官方号(名字≈游戏名,或发行商号)。"""
    cn, gn = _norm(channel), _norm(game)
    if not cn or not gn:
        return False
    if cn == gn:
        return True
    if len(gn) >= 5 and (gn in cn or cn in gn):
        return True
    return any(_norm(p) in cn for p in PUBLISHERS)


def bili_get(url: str, referer: str):
    """带代理 + buvid 指纹 + UA 的 B 站 JSON 请求;彻底失败返回 None。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": bc._UA,
        "Referer": referer,
        "Accept": "application/json, text/plain, */*",
        "Cookie": bc._buvid(),
    })
    for attempt in range(3):
        try:
            with bc._opener().open(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 412:            # 风控:换指纹重来
                bc._BUVID["ts"] = 0
                time.sleep(1.5 + attempt)
                continue
            return None
        except Exception:
            return None
    return None


def fetch_ranking() -> list[dict]:
    """B 站游戏排行榜(rid=4)。返回 data.list,失败返回 []。"""
    d = bili_get("https://api.bilibili.com/x/web-interface/ranking/v2?rid=4&type=all",
                 "https://www.bilibili.com/v/popular/rank/game")
    if not d or d.get("code") != 0:
        log("拉取 B 站游戏榜失败: %s" % ((d or {}).get("message") or "无响应"))
        return []
    return (d.get("data") or {}).get("list") or []


def fetch_comments(aid, bvid: str) -> list[str]:
    """拉热评(mode=3),置顶评论(UP 主自述)放最前。返回评论正文列表。"""
    d = bili_get(f"https://api.bilibili.com/x/v2/reply/main?type=1&oid={aid}&mode=3&next=0",
                 f"https://www.bilibili.com/video/{bvid}")
    if not d or d.get("code") != 0:
        return []
    data = d.get("data") or {}
    msgs = []
    top = data.get("top") or {}
    tm = (top.get("content") or {}).get("message")
    if tm:
        msgs.append(tm)
    for r in data.get("replies") or []:
        m = (r.get("content") or {}).get("message")
        if m:
            msgs.append(m)
    return msgs


def extract_game(title: str, owner: str = "") -> str | None:
    """从标题 + UP 主名提取游戏名,返回英文搜索词;识别不出返回 None。

    官方号上传的动画/PV 常把动画名写进标题(如「ARK no NIGHTS」实为明日方舟),
    此时 UP 主名(官方号名≈游戏名)才是真正的游戏,所以 owner 的映射优先级高于标题。
    """
    # 1) 映射表,长键优先;先查 UP 主名,再查标题
    for source in (owner, title):
        t = source or ""
        for k in sorted(GAME_ALIASES, key=len, reverse=True):
            if k.lower() in t.lower():
                return GAME_ALIASES[k]
    t = title or ""
    # 2) 括号里的游戏名:【原神】《我的世界》[CS2]
    m = re.search(r"[【\[《「]([^】\]》」]{1,20})[】\]》」]", t)
    if m:
        return m.group(1).strip()
    # 3) 冒号/竖线/空格前的引导段
    for sep in ("：", ":", "｜", "|", " "):
        if sep in t:
            head = t.split(sep, 1)[0].strip()
            head = re.sub(r"[^\w一-鿿 \-]", "", head)
            if 2 <= len(head) <= 20:
                return head
    # 4) 识别不出:不再用整段标题兜底(点击党/非游戏条目会产生垃圾匹配)
    return None


def detect_style(msgs: list[str], title: str) -> str | None:
    """按评论(主)+ 标题(辅,×2 权重)推断风格,返回英文后缀或 None。"""
    text = "\n".join(msgs)
    votes = {}
    for _zh, en, kws in STYLES:
        n = sum(text.count(kw) for kw in kws)
        n += 2 * sum(title.count(kw) for kw in kws)
        if n:
            votes[en] = n
    if not votes:
        return None
    return max(votes, key=votes.get)


def build_query(game: str, style: str | None) -> str:
    return f"{game} {style}".strip() if style else game


def run_ytdlp(args: list[str], env: dict, timeout: int = 180):
    try:
        return subprocess.run([sys.executable, "-m", "yt_dlp", *args],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "timeout")


def base_args() -> list[str]:
    args = ["--proxy", PROXY, "--cookies", COOKIES, "--impersonate", "chrome",
            "--js-runtimes", "node",
            "--extractor-args", "youtube:fetch_pot=always",
            "--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"]
    ff = d5._ffmpeg()
    if ff:
        args += ["--ffmpeg-location", ff]
    return args


def search_youtube(query: str, game: str, env: dict) -> tuple[dict | None, bool]:
    """YouTube 搜相关度排序的前 SEARCH_N 条,返回 (最佳视频, 是否>=100万)。

    结果本身按 YouTube 相关度排序;先跳过游戏官方号/发行商的视频(那和 B 站
    官方号发的是同一个视频,没有意义),再取「相关度最高且播放量达标」的那条。
    没有达标的则返回最高播放量那条,但 met=False。
    """
    cmd = [*base_args(), "--flat-playlist", "--playlist-items", f"1-{SEARCH_N}",
           "--print", "RES|%(id)s|%(title)s|%(view_count)s|%(uploader)s|%(duration)s",
           f"ytsearch{SEARCH_N}:{query}"]
    proc = run_ytdlp(cmd, env, timeout=180)
    results = []
    for line in (proc.stdout or "").splitlines():
        if not line.startswith("RES|"):
            continue
        parts = line.split("|", 5)
        if len(parts) < 6:
            continue
        _, vid, title, views, channel, dur = parts
        try:
            views = int(float(views or 0))
        except ValueError:
            views = 0
        results.append({"id": vid, "title": title.strip(), "views": views,
                        "channel": channel.strip(), "duration": dur.strip()})
    if not results:
        return None, False
    non_official = [r for r in results if not _is_official(r["channel"], game)]
    pool = non_official or results   # 若全被当成官方号(极少见),退回全部,避免漏报
    for r in pool:
        if r["views"] >= MIN_VIEWS:
            return r, True
    return max(pool, key=lambda x: x["views"]), False


def process_one(entry: dict) -> dict:
    bvid = entry.get("bvid") or ""
    aid = entry.get("aid")
    title = entry.get("title") or ""
    owner = (entry.get("owner") or {}).get("name") or ""
    game = extract_game(title, owner)
    base = {
        "bvid": bvid, "aid": aid, "title": title,
        "tname": entry.get("tname") or "",
        "owner": owner,
        "bili_views": (entry.get("stat") or {}).get("view") or 0,
    }
    if not game:
        return {**base, "game": "", "style": None, "query": "", "skip": True}
    msgs = fetch_comments(aid, bvid) if aid else []
    style = detect_style(msgs, title)
    query = build_query(game, style)
    return {**base, "game": game, "style": style, "query": query, "skip": False}


def write_report(rows: list[dict]) -> None:
    csv_path = os.path.join(ROOT, "bili_to_youtube.csv")
    cols = ["rank", "bvid", "bili_title", "bili_type", "bili_owner", "bili_views",
            "game", "style", "query", "yt_id", "yt_title", "yt_views", "yt_channel",
            "yt_url", "met_1m"]
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            yt = r.get("yt") or {}
            w.writerow({
                "rank": r["rank"], "bvid": r["bvid"], "bili_title": r["title"],
                "bili_type": r["tname"], "bili_owner": r["owner"],
                "bili_views": r["bili_views"], "game": r.get("game") or "无法识别",
                "style": r["style"] or "", "query": r.get("query") or "",
                "yt_id": yt.get("id", ""), "yt_title": yt.get("title", ""),
                "yt_views": yt.get("views", ""), "yt_channel": yt.get("channel", ""),
                "yt_url": ("https://www.youtube.com/watch?v=" + yt["id"]) if yt.get("id") else "",
                "met_1m": "是" if r.get("met") else "否",
            })

    md_path = os.path.join(ROOT, "bili_to_youtube.md")
    lines = [f"# B 站游戏榜 -> YouTube 对应视频(生成于 {datetime.now():%Y-%m-%d %H:%M})",
             "",
             f"- 门槛:YouTube 播放量 >= {MIN_VIEWS:,}",
             f"- 命中达标 {sum(1 for r in rows if r.get('met'))} / 共 {len(rows)} 条",
             "",
             "| # | B站视频 | 类型 | 游戏/搜索词 | 匹配 YouTube 视频 | 播放量 | 达标 |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        yt = r.get("yt") or {}
        bili = f"[{r['title'][:30]}](https://www.bilibili.com/video/{r['bvid']})"
        yt_cell = (f"[{yt.get('title', '')[:40]}](https://www.youtube.com/watch?v={yt.get('id')})"
                   if yt.get("id") else "未匹配")
        lines.append(
            f"| {r['rank']} | {bili} | {r['tname']} | {r.get('game') or '无法识别'} + {r['style'] or '-'} | "
            f"{yt_cell} | {yt.get('views', 0):,} | {'✅' if r.get('met') else '❌'} |")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    log(f"报告 -> {csv_path} 和 {md_path}")


def main() -> int:
    os.makedirs(ROOT, exist_ok=True)
    env = dict(os.environ)
    env.pop("NODE_OPTIONS", None)   # 防 n-sig 求解 ERR_ACCESS_DENIED
    ff = d5._ffmpeg()

    log(f"=== 开始 模式={'dry' if DRY else 'download'} 前 {LIMIT} 条 门槛 {MIN_VIEWS:,} ===")
    entries = fetch_ranking()
    if not entries:
        return 2
    entries = entries[:LIMIT]
    log(f"B 站游戏榜拉取 {len(entries)} 条")

    d5._ensure_pot_server()   # 搜索/下载都要 PO Token,先确保 HTTP 服务在跑

    rows = []
    for i, entry in enumerate(entries, 1):
        r = process_one(entry)
        r["rank"] = i
        if r.get("skip"):
            r["yt"], r["met"] = None, False
            rows.append(r)
            log(f"[{i}] 无法识别游戏名,跳过: {r['title'][:40]}")
            continue
        yt, met = search_youtube(r["query"], r["game"], env)
        r["yt"], r["met"] = yt, met
        rows.append(r)
        if yt:
            flag = "✅" if met else "⚠️未达标"
            log(f"[{i}] {r['game']} + {r['style'] or '-'} -> [{yt['channel']}] "
                f"{yt['title'][:45]} ({yt['views']:,} 播放) {flag}")
        else:
            log(f"[{i}] {r['game']} + {r['style'] or '-'} -> 未匹配到 YouTube 视频")
        time.sleep(0.5)   # 别把 B 站 / YouTube 风控惹毛

    write_report(rows)

    # 下载 + 字幕(只下达标 >= MIN_VIEWS 的;去重:不同条目命中同一视频只下一次)
    if not DRY:
        seen, ok, fail = set(), 0, 0
        for r in rows:
            yt = r.get("yt")
            if not r.get("met") or not yt or not yt.get("id") or yt["id"] in seen:
                continue
            seen.add(yt["id"])
            log(f"下载 {yt['id']} ({yt['title'][:50]}) ...")
            cmd = [*base_args(), "--format", FORMAT, "--merge-output-format", "mp4",
                   "--no-overwrites", "--retries", "3",
                   "--print", "after_move:DOWNLOAD|%(title)s",
                   "-o", os.path.join(ROOT, "%(title)s [%(id)s].%(ext)s"),
                   f"https://www.youtube.com/watch?v={yt['id']}"]
            proc = run_ytdlp(cmd, env, timeout=3600 * 2)
            if proc.returncode == 0:
                ok += 1
            else:
                fail += 1
                tail = [l.strip() for l in (proc.stderr or "").splitlines() if l.strip()][-2:]
                for l in tail:
                    log(f"  下载失败 {yt['id']}: {l[:200]}")
        log(f"下载完成: 成功 {ok}, 失败 {fail}")
        if ok:
            log("抓取并内嵌字幕 ...")
            d5.fetch_subs(ROOT, "bili_to_yt", env, base_args())
            d5.embed_subs(ROOT, ff, "bili_to_yt")
            d5.clean_subs(ROOT)

    log("=== 全部完成 ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
