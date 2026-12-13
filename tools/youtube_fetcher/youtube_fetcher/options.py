"""Translate :class:`Settings` into yt-dlp option dicts.

Kept separate from the service so the option mapping can be unit-tested
without touching the network.
"""

from __future__ import annotations

from .settings import Settings


def common_options(settings: Settings) -> dict:
    opts: dict = {
        "socket_timeout": settings.socket_timeout,
        "retries": settings.retries,
        "fragment_retries": settings.retries,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ignoreerrors": False,
        "geo_bypass": True,
        "extractor_args": settings.extractor_args,
        # Without a usable JS runtime yt-dlp cannot solve the n-sig challenge
        # and YouTube returns no format URLs at all.
        "js_runtimes": settings.js_runtimes,
    }
    if settings.proxy:
        opts["proxy"] = settings.proxy
    if settings.cookie_file is not None and settings.cookie_file.is_file():
        opts["cookiefile"] = str(settings.cookie_file)
    if settings.ffmpeg_location is not None:
        opts["ffmpeg_location"] = str(settings.ffmpeg_location)
    return opts


def search_options(settings: Settings) -> dict:
    """Options for ``ytsearchN:`` — no downloads, no playlist expansion."""
    opts = common_options(settings)
    opts.update({"skip_download": True, "extract_flat": "in_playlist"})
    return opts


def download_options(settings: Settings, target: str) -> dict:
    """Options that guarantee an MP4 lands in ``target`` or the call fails.

    ``merge_output_format`` handles the normal case (separate video/audio
    streams, both MP4-compatible). ``remux_video`` covers streams that are
    MP4-compatible but shipped in another container, and ``recode_video`` is the
    last resort for codecs MP4 cannot carry (e.g. VP9/Opus webm-only uploads),
    so the ``.mp4`` promise holds for every successful download.
    """
    opts = common_options(settings)
    opts.update(
        {
            "format": settings.format,
            "merge_output_format": settings.merge_output_format,
            "remuxvideo": settings.remux_video,
            "recodevideo": settings.recode_video,
            "outtmpl": {"default": f"{target}/%(id)s.%(ext)s"},
            "restrictfilenames": False,
            "windowsfilenames": False,
            "overwrites": False,
            "continuedl": True,
            # Keep partial fragments so a killed/timeout download resumes
            # instead of restarting from zero.
            "keep_fragments": True,
            "concurrent_fragments": settings.concurrent_fragments,
            "writeinfojson": False,
            "writethumbnail": False,
            "postprocessors": [],
            # Politeness delay applies between *video* requests. It must not
            # apply to HLS/DASH fragments: 433 fragments x 0.75 s is 5+ minutes
            # of pure sleeping, which reads as "stuck" in the UI.
            "sleep_interval_requests": settings.sleep_requests,
            "sleep_interval": 0,
            "max_filesize": settings.max_filesize_mb * 1024 * 1024,
            # Prefer H.264/AAC (plays everywhere, including QuickTime and
            # PowerBI/Office preview) but never at the cost of a missing video.
            "format_sort": [f"res:{settings.max_height}", "vcodec:h264", "acodec:aac"],
            "format_sort_force": True,
        }
    )
    return opts


def search_query(term: str, limit: int) -> str:
    """Build the ``ytsearch`` pseudo-URL for a free-text query."""
    cleaned = term.strip()
    if not cleaned:
        raise ValueError("search term must not be empty")
    return f"ytsearch{limit}:{cleaned}"
