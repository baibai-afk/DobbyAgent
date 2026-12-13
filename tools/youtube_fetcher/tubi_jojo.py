"""Download JoJo's Bizarre Adventure (Tubi series 1823) via yt-dlp.

Series page (verified from https://tubitv.com/sitemaps/tv-shows-1.xml):
    https://tubitv.com/series/1823/jojo-s-bizarre-adventure

Usage:
    python tubi_jojo.py --list                # list episodes only
    python tubi_jojo.py --season 1            # download one season
    python tubi_jojo.py                       # download all
    python tubi_jojo.py --limit 2             # smoke test
"""

import argparse
import os
import sys
import time

import yt_dlp

SERIES_URL = "https://tubitv.com/series/1823/jojo-s-bizarre-adventure"
OUT_DIR = os.path.join("downloads", "tubi", "JoJo's Bizarre Adventure")
ARCHIVE = os.path.join("downloads", "tubi", ".jojo-archive.txt")
EMPTY_RETRIES = 5


def proxy_from_env() -> str | None:
    """Tubi is US-only; the request must leave through a US exit.

    yt-dlp only honours a proxy we hand it explicitly (it does not read
    HTTP(S)_PROXY on this build), so YTF_PROXY - the same variable the service
    uses - is passed straight into both the download and listing options.
    """
    value = (os.environ.get("YTF_PROXY") or "").strip()
    return value or None


def make_opts(limit=None):
    opts = {
        "outtmpl": os.path.join(OUT_DIR, "S%(season_number)02d", "S%(season_number)02dE%(episode_number)02d - %(title)s [%(id)s].%(ext)s"),
        "format": "bv*[height<=720][vcodec^=avc1]+ba/bv*[height<=720]+ba/b",
        "merge_output_format": "mp4",
        # H.264/AAC so the output plays everywhere, matching this repo's YTF_FORMAT policy.
        "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
        "download_archive": ARCHIVE,  # resume-safe: re-running skips finished episodes
        "ignoreerrors": True,
        "concurrent_fragment_downloads": 4,
        "retries": 10,
        "fragment_retries": 10,
        "continuedl": True,
        "quiet": False,
        "no_warnings": False,
        "noprogress": False,
    }
    if limit:
        opts["playlistend"] = limit
    proxy = proxy_from_env()
    if proxy:
        opts["proxy"] = proxy
    return opts


def list_episodes():
    list_opts = {"quiet": True, "no_warnings": True, "extract_flat": True,
                 "skip_download": True}
    proxy = proxy_from_env()
    if proxy:
        list_opts["proxy"] = proxy
    with yt_dlp.YoutubeDL(list_opts) as ydl:
        info = ydl.extract_info(SERIES_URL, download=False)
    entries = info.get("entries") or []
    seasons = {}
    for e in entries:
        seasons.setdefault(e.get("season_number"), []).append(e)
    for s in sorted(seasons, key=lambda k: (k is None, k or 0)):
        print(f"Season {s}: {len(seasons[s])} episodes")
    print(f"Total: {len(entries)} episodes")
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="only list episodes")
    ap.add_argument("--season", type=int, help="download a single season")
    ap.add_argument("--limit", type=int, help="stop after N episodes (smoke test)")
    args = ap.parse_args()

    if args.list:
        list_episodes()
        return

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(ARCHIVE), exist_ok=True)

    opts = make_opts(args.limit)
    url = SERIES_URL
    if args.season is not None:
        url = f"https://tubitv.com/series/1823/jojo-s-bizarre-adventure/season-{args.season}"
    elif args.limit:
        url = SERIES_URL

    # Tubi intermittently serves an empty season list; retry a few times before giving up.
    rc = None
    last_err = None
    for attempt in range(1, EMPTY_RETRIES + 1):
        print(f"Downloading from: {url} (attempt {attempt}/{EMPTY_RETRIES})", flush=True)
        print(f"Into: {os.path.abspath(OUT_DIR)}", flush=True)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                rc = ydl.download([url])
        except Exception as exc:  # yt-dlp can raise on extractor/network errors
            last_err = exc
            print(f"attempt {attempt} raised {type(exc).__name__}: {exc}", flush=True)
            rc = 1
        else:
            if rc == 0 and os.path.exists(ARCHIVE):
                print(f"yt-dlp exit code: {rc}", flush=True)
                return rc
        if attempt < EMPTY_RETRIES:
            time.sleep(15)

    if rc is None:
        print(f"all {EMPTY_RETRIES} attempts failed: {last_err}", flush=True)
        return 1
    print(f"yt-dlp exit code: {rc} (no episodes retrieved after {EMPTY_RETRIES} attempts)", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main() or 0)
