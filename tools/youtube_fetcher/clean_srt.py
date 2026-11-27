#!/usr/bin/env python3
"""把 YouTube 滚动式自动字幕压成正常字幕。

自动字幕的形态是「上一条 + 新增」逐条累积,于是同一句会重复 2~3 次,
还夹着一堆只有 10 毫秒的空壳条。本脚本按「前缀增量」还原:
  "A" -> "A\\nB" -> "B\\nC"   ==>   "A"(0-2s) "B"(2-5s) "C"(5-9s)

用法:
  py -3.12 clean_srt.py --preview 文件.srt    # 只看前后对比
  py -3.12 clean_srt.py --inplace 文件.srt    # 直接覆盖
"""
import re
import sys

TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})")


def parse(path: str) -> list[tuple[float, float, str]]:
    raw = open(path, "rb").read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", text):
        lines = [l for l in block.split("\n") if l.strip()]
        if len(lines) < 2:
            continue
        idx = 0
        if lines[0].strip().isdigit():
            idx = 1
        if idx >= len(lines):
            continue
        m = TS.search(lines[idx])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = " ".join(l.strip() for l in lines[idx + 1:]).strip()
        if body:
            cues.append((start, end, body))
    return cues


def fmt(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def key(text: str) -> str:
    """比对用的键:去掉所有空白,避免换行/多空格导致同一句对不上。"""
    return re.sub(r"\s+", "", text)


def tail_chars(text: str, n: int) -> str:
    """取 text 末尾 n 个非空白字符(原样保留中间空格)。"""
    out = []
    for ch in reversed(text):
        if ch.isspace():
            continue
        out.append(ch)
        if len(out) == n:
            break
    return "".join(reversed(out))


def clean(cues: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """还原滚动字幕。

    自动字幕有两种形态,这里统一用「最长后缀重合」处理:
      追加式    acc="A"        text="A B"   -> 新增 "B"
      滚动式    acc="A B"      text="B C"   -> 新增 "C"(A 已经滚出画面)
      纯重复    acc="A B"      text="B"     -> 无新增,只拉长显示时间
    """
    out: list[list] = []          # [start, end, text]
    acc = ""                      # 上一屏文本(去空白)
    for start, end, text in cues:
        text = re.sub(r"[ \t]+", " ", text.replace("\n", " ")).strip()
        k = key(text)
        if not k:
            continue
        # 找出 acc 的后缀与 k 的前缀最长的重合长度 L
        L = 0
        for n in range(min(len(acc), len(k)), 0, -1):
            if acc[-n:] == k[:n]:
                L = n
                break
        new_chars = len(k) - L
        if new_chars <= 0:                       # 纯重复:延长上一条
            if out:
                out[-1][1] = max(out[-1][1], end)
            continue
        delta = tail_chars(text, new_chars)
        if not re.sub(r"[\W_]+", "", delta):      # 新增的只是标点
            if out:
                out[-1][1] = max(out[-1][1], end)
            acc = k
            continue
        if out and out[-1][1] > start:            # 修掉时间轴重叠
            out[-1][1] = start
        out.append([start, end, delta])
        acc = k

    # 4. 太短(纯标点/单字)且紧邻的尾巴,并进上一条
    merged: list[list] = []
    for s, e, t in out:
        if merged and len(t) <= 2 and e - s < 1.2 and re.fullmatch(r"[\W_]+", t):
            merged[-1][1] = max(merged[-1][1], e)
            continue
        if merged and e - s < 0.4 and len(t) <= 3:
            prev = merged[-1]
            if e - prev[1] < 0.5:
                prev[2] = prev[2] + t
                prev[1] = max(prev[1], e)
                continue
        merged.append([s, e, t])

    # 5. 过短显示时长:能从下一条抢时间就抢,抢不到(下一条紧贴着开始)
    #    就把这句话并到下一条前面,否则那句字幕等于没显示
    i = 0
    while i < len(merged):
        c = merged[i]
        if c[1] - c[0] < 0.6:
            nxt = merged[i + 1] if i + 1 < len(merged) else None
            room = (nxt[0] - c[0]) if nxt else 2.0
            if room >= 0.8:
                c[1] = c[0] + min(1.4, room)
            elif nxt:
                nxt[2] = c[2] + nxt[2]
                nxt[0] = c[0]
                merged.pop(i)
                continue
        i += 1
    return [(s, e, t) for s, e, t in merged if e > s]


def dump(cues, path: str, bom: bool = False) -> None:
    lines = []
    for i, (s, e, t) in enumerate(cues, 1):
        lines.append(f"{i}\n{fmt(s)} --> {fmt(e)}\n{t}\n")
    data = "\n".join(lines).encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    open(path, "wb").write(data)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    path = args[0]
    cues = parse(path)
    out = clean(cues)
    print(f"{path}\n  {len(cues)} 条 -> {len(out)} 条")
    if "--preview" in sys.argv:
        print("\n--- 前 12 条 ---")
        for i, (s, e, t) in enumerate(out[:12], 1):
            print(f"{i}  {fmt(s)} --> {fmt(e)}  {t}")
    if "--inplace" in sys.argv:
        dump(out, path, bom=True)
        print("已覆盖写回(带 BOM)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
