#!/usr/bin/env python3
"""判断某个 YouTube 频道在 B 站是不是已经有号。

思路:拿频道名去 B 站用户搜索,只有「名字对得上 且 看起来是真人运营」才算有号,
避免同名小号误伤(比如有人抢注了 maizen,只有 3 个粉丝,那不是本尊)。

判定门槛(满足其一):
  - 投稿数 >= 3
  - 粉丝数 >= 1000
  - 官方认证 / 大会员认证
名字比对会去掉空格、标点,以及 official / 官方 / 频道 / TV 这类后缀。

结果缓存 7 天在 channel_cache.json,命令行可单独跑:
  py -3.12 bili_channels.py "Maizen" "Dagar"
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(BASE, "channel_cache.json")
PROXY = os.environ.get("YTF_PROXY", "http://127.0.0.1:7897")
TTL = 7 * 86400
MIN_VIDEOS = 3
MIN_FANS = 1000
# 机构号在 B 站常见的后缀,短名字(如 T1)只认这些
_ORG_SUFFIX = {"官方", "官方频道", "频道", "电子竞技俱乐部", "电竞俱乐部",
               "俱乐部", "战队", "工作室", "游戏", "games", "gaming", "esports"}

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
_NOISE = ("official", "offical", "officiel", "channel", "yt", "tv",
          "官方", "频道", "頻道", "工作室", "studio", "games", "gaming")


def norm(name: str) -> str:
    """归一化频道名,便于跨平台比对。"""
    s = name.lower()
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", s)
    for w in _NOISE:
        s = s.replace(w, "")
    return s


def _load_cache() -> dict:
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cache(cache: dict) -> None:
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


_BUVID = {"ck": "", "ts": 0}


def _opener():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))


def _buvid() -> str:
    """B 站的搜索接口没有 buvid3 指纹会直接 412 风控,这里现场领一个。"""
    if _BUVID["ck"] and time.time() - _BUVID["ts"] < 3600:
        return _BUVID["ck"]
    req = urllib.request.Request("https://api.bilibili.com/x/frontend/finger/spi",
                                 headers={"User-Agent": _UA})
    try:
        with _opener().open(req, timeout=20) as r:
            d = (json.loads(r.read().decode("utf-8", "replace")).get("data") or {})
        _BUVID["ck"] = f"buvid3={d.get('b_3')}; buvid4={d.get('b_4')}"
        _BUVID["ts"] = time.time()
    except Exception:
        _BUVID["ck"] = ""
    return _BUVID["ck"]


def _search(name: str) -> list[dict] | None:
    """B 站用户搜索,返回 result 列表;彻底失败返回 None。"""
    url = ("https://api.bilibili.com/x/web-interface/search/type"
           "?search_type=bili_user&page=1&keyword=" + urllib.parse.quote(name))
    for attempt in range(3):
        req = urllib.request.Request(url, headers={
            "User-Agent": _UA,
            "Referer": "https://search.bilibili.com/",
            "Accept": "application/json, text/plain, */*",
            "Cookie": _buvid(),
        })
        try:
            with _opener().open(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 412:            # 风控:换指纹重来
                _BUVID["ts"] = 0
                time.sleep(1.5 + attempt)
                continue
            return None
        except Exception:
            return None
        if data.get("code") != 0:
            return None
        return (data.get("data") or {}).get("result") or []
    return None


def lead(nu: str) -> str:
    """归一化名字开头的英文数字段,"t1电子竞技俱乐部" -> "t1"。"""
    m = re.match(r"[0-9a-z]+", nu)
    return m.group(0) if m else ""


def _judge(users: list[dict], target: str, head: str = "") -> str:
    """在搜索结果里挑一个「确实是本尊」的账号,返回说明;没有返回空串。

    head 是频道名的第一个词(归一化后),用于机构号匹配:
    YouTube 叫 "T1 VALORANT",B 站叫 "T1电子竞技俱乐部"。
    """
    best = ""
    lead_target = head or lead(target)
    for u in users[:20]:
        uname = str(u.get("uname") or "")
        nu = norm(uname)
        if not nu:
            continue
        fans = int(u.get("fans") or 0)
        videos = int(u.get("videos") or 0)
        verified = u.get("official_verify", {}).get("type") in (0, 1)  # 0=个人 1=机构认证
        same = nu == target
        # 一方包含另一方(处理「Maizen官方」/「Maizen TV」这类差异),短名字要求是实名包含
        contains = bool(target) and (target in nu or nu in target) \
            and min(len(nu), len(target)) >= 4
        # 机构号常见情况:YouTube 叫 "T1 VALORANT",B 站叫 "T1电子竞技俱乐部";
        # 开头那段英文数字一致且是认证号才认,避免 "Oxy" 命中 "OxyGen" 这种误伤。
        # 短名字还要看后缀:去掉开头那截之后必须就是机构后缀,否则
        # "JJ and Mikey" 会撞上 "JJ斗地主官方"。
        rest = nu[len(lead(nu)):]
        prefix_org = bool(verified and len(lead_target) >= 2
                          and lead(nu) == lead_target
                          and lead_target != target
                          and (len(lead_target) >= 4 or rest in _ORG_SUFFIX))
        if not (same or contains or prefix_org):
            continue
        # 真人运营:认证号 / 粉丝够多 / 投稿不少且有一定粉丝;纯抢注小号不算
        if not (verified or fans >= MIN_FANS or (videos >= 10 and fans >= 100)):
            continue
        desc = f"B站「{uname}」粉丝{fans} 投稿{videos} mid={u.get('mid')}"
        if not best:
            best = desc
        if same:
            return desc
    return best


def check(name: str, use_cache: bool = True) -> tuple[bool, str]:
    """返回 (是否有 B 站号, 依据说明)。"""
    if not name or not norm(name):
        return False, ""
    cache = _load_cache()
    hit = cache.get(name)
    if use_cache and hit and time.time() - hit.get("ts", 0) < TTL:
        return hit["hit"], hit["why"]

    target = norm(name)
    queries = [name]
    # 机构号常常只叫第一个词(T1 VALORANT -> T1),搜全名搜不到就退一步
    head = re.split(r"[\s\-_|/]+", name.strip())[0]
    head_norm = norm(head)
    if len(head) >= 2 and head_norm != target:
        queries.append(head)

    ok, why, answered = False, "", False
    for q in queries:
        users = _search(q)
        time.sleep(0.8)                    # 别把 B 站风控惹毛
        if users is None:
            continue
        answered = True
        best = _judge(users, target, head_norm)
        if best:
            ok, why = True, best
            break
    if not answered:
        return False, "查询失败"            # 不写缓存,下次再查
    if not why:
        why = "B站无对应账号"

    cache[name] = {"ts": time.time(), "hit": ok, "why": why}
    _save_cache(cache)
    return ok, why


if __name__ == "__main__":
    for kw in sys.argv[1:] or ["Maizen", "Dagar", "TenZ"]:
        ok, why = check(kw, use_cache=False)
        print(f"{'❌ 有号 ' if ok else '✅ 没号 '} {kw:24} {why}")
