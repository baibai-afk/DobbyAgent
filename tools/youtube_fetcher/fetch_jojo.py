"""Download every JoJo episode on Tubi, one tv-shows/<id> URL at a time.

Why per-episode: the series playlist endpoint intermittently returns an empty
list ("Downloading 0 items"), while individual tv-shows/<id> URLs are stable.
Episode IDs are read from downloads/tubi/episodes.json, which is produced from
https://tubitv.com/series/1823/jojo-s-bizarre-adventure.

    python fetch_jojo.py              # download everything not yet done
    python fetch_jojo.py --limit 3    # smoke test
    python fetch_jojo.py --season 2   # one season only
"""

import argparse
import json
import os
import sys
import time

import yt_dlp

HERE = os.path.dirname(os.path.abspath(__file__))
EPISODES = os.path.join(HERE, "downloads", "tubi", "episodes.json")
OUT_DIR = os.path.join(HERE, "downloads", "tubi", "JoJo's Bizarre Adventure")
ARCHIVE = os.path.join(HERE, "downloads", "tubi", ".jojo-archive.txt")

FMT = "bv*[height<=720][vcodec^=avc1]+ba/bv*[height<=720]+ba/b"


def proxy_from_env() -> str | None:
    """Tubi is US-only; the request must leave through a US exit.

    yt-dlp only honours a proxy we hand it explicitly (it does not read
    HTTP(S)_PROXY on this build), so YTF_PROXY - the same variable the service
    uses - is passed straight into the options below.
    """
    value = (os.environ.get("YTF_PROXY") or "").strip()
    return value or None


def load_episodes():
    with open(EPISODES, encoding="utf-8") as fh:
        return json.load(fh)


def make_opts():
    opts = {
        "outtmpl": os.path.join(
            OUT_DIR, "S%(season_number)02d",
            "S%(season_number)02dE%(episode_number)02d - %(title)s [%(id)s].%(ext)s"),
        "format": FMT,
        "merge_output_format": "mp4",
        # This build of yt-dlp reports ffmpeg as missing; remuxing would fail, so
        # the H.264 HLS rendition is written as-is (.mp4 container already).
        "download_archive": ARCHIVE,
        "concurrent_fragment_downloads": 4,
        "retries": 10,
        "fragment_retries": 10,
        "continuedl": True,
        "ignoreerrors": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": False,
    }
    proxy = proxy_from_env()
    if proxy:
        opts["proxy"] = proxy
    return opts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="stop after N downloads (smoke test)")
    ap.add_argument("--season", type=int, help="only this season")
    args = ap.parse_args()

    eps = load_episodes()
    if args.season is not None:
        eps = [e for e in eps if e["season"] == args.season]
    if args.limit:
        eps = eps[: args.limit]

    os.makedirs(OUT_DIR, exist_ok=True)
    print(f"{len(eps)} episodes queued into {OUT_DIR}", flush=True)

    ok = skipped = failed = 0
    for i, ep in enumerate(eps, 1):
        tag = f"S{ep['season']:02d}E{ep['episode']:02d} [{ep['id']}]"
        before = os.path.getmtime(ARCHIVE) if os.path.exists(ARCHIVE) else 0
        t0 = time.time()
        try:
            with yt_dlp.YoutubeDL(make_opts()) as ydl:
                ydl.download([ep["url"]])
        except Exception as exc:  # yt-dlp surfaces extractor/download errors here
            failed += 1
            print(f"[{i}/{len(eps)}] {tag} FAILED: {exc}", flush=True)
            continue
        after = os.path.getmtime(ARCHIVE) if os.path.exists(ARCHIVE) else 0
        if after != before:
            ok += 1
            print(f"[{i}/{len(eps)}] {tag} done in {time.time() - t0:.0f}s", flush=True)
        else:
            skipped += 1
            print(f"[{i}/{len(eps)}] {tag} already archived", flush=True)

    print(f"finished: {ok} new, {skipped} skipped, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
