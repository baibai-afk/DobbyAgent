"""Search and download YouTube videos headlessly.

The whole module talks to yt-dlp's Python API — no ``subprocess`` and no
browser. yt-dlp's own HTTP stack (``requests``-style transports plus its JS
challenge solver) does the work, which keeps the container small and makes it
safe to run inside a pod that has no GUI libraries.
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError, UnsupportedError

from . import options
from .settings import Settings, get_settings

log = logging.getLogger(__name__)

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

#: Anything yt-dlp can fetch is an http(s) URL; a bare id is YouTube-only.
_URL_RE = re.compile(r"^https?://", re.IGNORECASE)

#: Characters that are safe in a filesystem name on every platform we ship to.
_UNSAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")

#: Scratch directory prefix for an in-flight download. It is kept when the
#: caller pauses, so a resume continues from the bytes already fetched.
_SCRATCH_PREFIX = ".ytf-part-"

#: Statuses after which a download cannot be paused, resumed or cancelled.
_TERMINAL_STATES = ("done", "error", "cancelled")


class _Abort(Exception):
    """Base class for exceptions raised from a progress hook to stop yt-dlp.

    Deliberately **not** a ``DownloadError``. yt-dlp treats a DownloadError as
    "this format failed" and carries on with the next one, then merges whatever
    it managed to fetch — which is how an aborted download ended up publishing
    a truncated MP4. A plain Exception unwinds the whole call instead.
    """


class _Interrupt(_Abort):
    """A deliberate stop (pause / cancel) requested over the HTTP API."""

    def __init__(self, kind: str) -> None:
        super().__init__(f"download {kind}")
        self.kind = kind


class _Timeout(_Abort):
    """The download ran past ``YTF_DOWNLOAD_TIMEOUT`` and was aborted."""


class FetchError(RuntimeError):
    """Raised when a search or download cannot be completed."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable

@dataclass
class VideoResult:
    video_id: str
    title: str
    url: str
    duration_s: int | None = None
    channel: str | None = None
    thumbnail: str | None = None
    upload_date: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

@dataclass
class DownloadResult:
    video_id: str
    title: str
    path: str
    filename: str
    size_bytes: int
    duration_s: int | None
    container: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    vcodec: str | None = None
    acodec: str | None = None
    channel: str | None = None
    webpage_url: str | None = None
    elapsed_s: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

@dataclass
class InterruptedResult:
    """Outcome of a download the caller stopped on purpose (pause / cancel).

    Returned instead of :class:`DownloadResult` so the HTTP layer can answer
    with "paused"/"cancelled" rather than turning a deliberate stop into an
    error the client would retry.
    """

    video_id: str
    status: str                 # "paused" | "cancelled"
    message: str
    partial_bytes: int = 0
    percent: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)

def normalize_video_id(value: str) -> str:
    """Accept a bare ID or any YouTube URL form and return the 11-char ID."""
    raw = value.strip()
    if _VIDEO_ID_RE.match(raw):
        return raw
    for key in ("v", "video_id", "vi"):
        match = re.search(rf"[?&]{key}=([A-Za-z0-9_-]{{11}})", raw)
        if match:
            return match.group(1)
    for pattern in (
        r"youtu\.be/([A-Za-z0-9_-]{11})",
        r"/(?:shorts|embed|live|v)/([A-Za-z0-9_-]{11})",
    ):
        match = re.search(pattern, raw)
        if match:
            return match.group(1)
    raise FetchError(f"'{value}' is not a YouTube video id or URL")


@dataclass(frozen=True)
class Target:
    """One video to fetch, on any site yt-dlp supports.

    ``key`` is the storage key: the stem of the output file, the dict key for
    progress and pause/cancel state, and the id used by ``/v1/files``. A
    YouTube target's key is bare 11-char id, matching the files written before
    multi-site support landed, so existing downloads stay addressable.
    """

    key: str
    url: str
    site: str

    @property
    def is_youtube(self) -> bool:
        return self.site == "youtube"


def _slug(value: str) -> str:
    """Filesystem-safe, lowercase, collision-resistant-enough key component."""
    return _UNSAFE_SLUG_RE.sub("-", value).strip("-.").lower()


def resolve_target(value: str) -> Target:
    """Turn user input into a fetchable :class:`Target`.

    Accepts a YouTube id/URL (all the forms :func:`normalize_video_id` knows)
    or, for every other supported site, a full http(s) URL. YouTube keeps its
    historical bare key; other sites get ``<site>-<id>`` so a Tubi episode and
    a Bilibili video can never overwrite each other in the downloads folder.
    """
    raw = value.strip()
    if not raw:
        raise FetchError("video id or URL must not be empty")

    # A bare id or a youtube.com/youtu.be URL is YouTube - preserve the old
    # key so already-downloaded files keep resolving.
    if _VIDEO_ID_RE.match(raw) or not _URL_RE.match(raw):
        vid = normalize_video_id(raw)
        return Target(key=vid, url=f"https://www.youtube.com/watch?v={vid}",
                      site="youtube")

    # Any other URL: let yt-dlp decide whether it supports the site. Network
    # is avoided here on purpose - resolution must stay cheap and offline.
    site = _site_from_url(raw)
    if site == "youtube":
        return Target(key=normalize_video_id(raw), url=raw, site="youtube")
    return Target(key=f"{site}-{_site_key(raw)}", url=raw, site=site)


def _site_from_url(url: str) -> str:
    """Best-effort host -> site name without touching the network."""
    host = re.sub(r"^https?://", "", url, flags=re.IGNORECASE).split("/")[0]
    host = host.split(":")[0].lower()
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    mapping = (
        ("youtube.com", "youtube"), ("youtu.be", "youtube"),
        ("tubitv.com", "tubi"),
        ("bilibili.com", "bilibili"), ("b23.tv", "bilibili"),
        ("vimeo.com", "vimeo"), ("dailymotion.com", "dailymotion"),
        ("nicovideo.jp", "niconico"), ("youku.com", "youku"),
        ("iqiyi.com", "iqiyi"), ("tiktok.com", "tiktok"),
        ("douyin.com", "douyin"), ("twitter.com", "twitter"), ("x.com", "twitter"),
    )
    for suffix, name in mapping:
        if host == suffix or host.endswith("." + suffix):
            return name
    # Unmapped site: use the registrable-ish label so the key still says where
    # the file came from.
    parts = [p for p in host.split(".") if p]
    return _slug(parts[-2]) if len(parts) >= 2 else (_slug(host) or "video")


def _site_key(url: str) -> str:
    """Stable per-video key component taken from the URL itself."""
    path = re.sub(r"^https?://[^/]+", "", url, flags=re.IGNORECASE)
    path = path.split("?")[0].split("#")[0].strip("/")
    # Bilibili ids (BV1xx..., av123, ep456) are the meaningful part.
    match = re.search(r"(BV[0-9A-Za-z]{10}|av\d+|ep\d+|ss\d+)", path)
    if match:
        return match.group(1)
    segments = [s for s in path.split("/") if s]
    if not segments:
        return _slug(url)[-40:] or "video"
    return _slug(segments[-1])[:60] or "video"


def _parse_upload_date(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y%m%d").date().isoformat()
    except ValueError:
        return None

def _as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None

def _as_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None

def _phase_fraction(ph: dict) -> float | None:
    """How far one file of a download has got, 0..1, or None if unknowable.

    ``total_bytes`` is the honest number but DASH downloads never get one, so
    fall back to ``total_bytes_estimate`` — ignoring it while it still equals
    the bytes received so far (the first event reports ~1 KiB of a 5 MB file)
    and capping it below 100% because the estimate is only a guess.
    """
    dl = ph["bytes"]
    if ph["total"]:
        return min(1.0, dl / ph["total"])
    est = ph["est"]
    if est and dl and est >= dl * 1.2 and est > 65536:
        return min(0.99, dl / est)
    if ph["frag_c"]:
        return min(1.0, ph["frag_i"] / ph["frag_c"])
    return None

def _thumb(info: dict) -> str | None:
    if info.get("thumbnail"):
        return info["thumbnail"]
    thumbs = info.get("thumbnails") or []
    for candidate in reversed(thumbs):
        if candidate.get("url"):
            return candidate["url"]
    return None

class YouTubeService:
    """Search, download, and list videos. One instance per process is enough."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.ensure_dirs()
        self._pool = ThreadPoolExecutor(
            max_workers=max(1, settings.concurrent_downloads),
            thread_name_prefix="ytdl",
        )
        self._progress: dict[str, dict] = {}
        self._progress_lock = threading.Lock()
        # Per-video bookkeeping for multi-file downloads (see _progress_hook):
        # vid -> {"files": {filename: {...}}, "best": float | None}
        self._progress_files: dict[str, dict] = {}
        # One lock per video id: concurrent in-process requests for the same video
        # queue up instead of duplicating egress. It is process-local, which is
        # enough because the image runs a single uvicorn worker (see Dockerfile);
        # cross-process safety comes from the unique part name in _download_locked.
        self._vid_locks: dict[str, threading.Lock] = {}
        self._vid_locks_guard = threading.Lock()
        # Deliberate stops. Keyed by a per-attempt run id so a click that lands
        # just after one attempt finished cannot pause the next one:
        #   vid -> (run_id, "pause" | "cancel"), vid -> current run_id.
        self._controls: dict[str, tuple[str, str]] = {}
        self._runs: dict[str, str] = {}
        self._control_lock = threading.Lock()
        # Partial downloads parked by a pause: vid -> scratch directory. Only
        # this process knows about them, so they are swept on startup.
        self._partials: dict[str, Path] = {}
        self._partials_lock = threading.Lock()
        self._sweep_partials()

    def _sweep_partials(self) -> None:
        """Drop scratch dirs and orphaned *.part files left by a killed process.

        Covers the current ``.ytf-part-*`` scratch dirs and the ``.ytf-*``
        temporary dirs older releases used; a killed download can leave
        hundreds of megabytes behind. Also removes stray yt-dlp ``*.part``
        files (and yt-dlp format-suffixed variants like ``*.f136.mp4.part``):
        this runs before any download starts, so every such file is dead.
        Nothing else in the download dir uses that prefix.
        """
        try:
            for leftover in self.settings.download_dir.glob(".ytf-*"):
                if leftover.is_dir():
                    log.info("removing stale partial download %s", leftover)
                    shutil.rmtree(leftover, ignore_errors=True)
            # Only reaches here at startup, before any worker is running —
            # a *.part file at this moment cannot belong to a live download.
            for part in self.settings.download_dir.rglob("*.part"):
                if part.is_file():
                    log.info("removing orphaned partial file %s", part)
                    part.unlink(missing_ok=True)
        except OSError as exc:  # pragma: no cover - unreadable dir
            log.warning("could not clean stale partial downloads: %s", exc)

    # -- lifecycle ---------------------------------------------------------
    def shutdown(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=False)

    # -- search ------------------------------------------------------------
    def search(self, term: str, length_s: int | None = None, limit: int = 10) -> list[VideoResult]:
        """Search YouTube and return MP4-downloadable results.

        ``length_s`` filters on duration with a 10% tolerance: a "60 second"
        request matches anything between 54s and 66s. Videos whose length is
        unknown (live, premieres) are dropped when a length is requested.
        """
        if limit < 1:
            raise FetchError("limit must be >= 1")
        if limit > self.settings.max_results_cap:
            raise FetchError(
                f"limit {limit} exceeds cap {self.settings.max_results_cap} "
                "(raise YTF_MAX_RESULTS_CAP to allow more)"
            )
        # Over-fetch when filtering so the caller still gets `limit` rows: a
        # duration filter keeps only a small share of hits, so searching for
        # exactly `limit` candidates often came up short.
        fetch_n = limit
        if length_s is not None:
            wanted = limit * self.settings.search_oversample_factor
            fetch_n = min(wanted, self.settings.max_results_cap)
            if fetch_n < wanted:
                log.debug(
                    "over-fetch clipped by cap: wanted %s candidates for limit=%s "
                    "(factor=%s, cap=%s)",
                    wanted,
                    limit,
                    self.settings.search_oversample_factor,
                    self.settings.max_results_cap,
                )
        query = options.search_query(term, fetch_n)

        try:
            with yt_dlp.YoutubeDL(options.search_options(self.settings)) as ydl:
                info = ydl.extract_info(query, download=False)
        except (DownloadError, UnsupportedError, ExtractorError) as exc:
            raise FetchError(f"search failed: {_clean_error(exc)}", retryable=True) from exc

        entries = [e for e in (info or {}).get("entries") or [] if e]
        results: list[VideoResult] = []
        for entry in entries:
            vid = entry.get("id")
            if not vid or not _VIDEO_ID_RE.match(str(vid)):
                continue
            results.append(
                VideoResult(
                    video_id=str(vid),
                    title=entry.get("title") or "",
                    url=f"https://www.youtube.com/watch?v={vid}",
                    duration_s=_as_int(entry.get("duration")),
                    channel=entry.get("channel") or entry.get("uploader"),
                    thumbnail=_thumb(entry),
                    upload_date=_parse_upload_date(entry.get("upload_date")),
                )
            )

        if length_s is None:
            return results[:limit]

        filtered = [r for r in results if _duration_matches(r.duration_s, length_s)]
        if filtered or not results:
            return filtered[:limit]

        # Reached only when `filtered` is empty (and `results` is not), so every
        # match below is new. Flat search entries from some clients omit
        # duration; probe the candidates (bounded) rather than returning nothing.
        # Already-probed candidates keep their (possibly wrong) known duration.
        probes = results[: self.settings.duration_probe_limit]
        for result in probes:
            if result.duration_s is None:
                dur = self._probe_duration(result.video_id)
                if dur is not None:
                    result.duration_s = dur
            if _duration_matches(result.duration_s, length_s):
                filtered.append(result)
        return filtered[:limit]

    def _probe_duration(self, video_id: str) -> int | None:
        opts = options.search_options(self.settings)
        opts["extract_flat"] = False
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
        except (DownloadError, UnsupportedError, ExtractorError) as exc:
            log.warning("duration probe failed for %s: %s", video_id, _clean_error(exc))
            return None
        return _as_int((info or {}).get("duration"))

    # -- progress ----------------------------------------------------------
    def get_progress(self, video_id: str) -> dict | None:
        """Latest progress snapshot for a download, or None if not running."""
        return self._snapshot(resolve_target(video_id).key)

    def _snapshot(self, vid: str) -> dict | None:
        """Snapshot by resolved key - internal callers must not re-resolve."""
        with self._progress_lock:
            snap = self._progress.get(vid)
            return dict(snap) if snap else None

    def _progress_hook(self, vid: str):
        """yt-dlp progress hook recording bytes/speed/eta for /v1/progress.

        yt-dlp reports one file at a time, and the raw numbers on their own make
        a bad progress bar:

        * a merged download is two files (video stream, then audio stream), each
          reported as its own 0→100%, so a naive bar drops to zero halfway
          through;
        * a DASH download never gets a ``total_bytes`` (no Content-Length), only
          ``total_bytes_estimate``, which is derived from the fragments seen so
          far and therefore swings up and down (5.4 MB → 8.5 MB → 5.6 MB …) —
          that is what makes the bar walk backwards mid-download;
        * the very first estimate is ~1 KiB, which reads as "100%".

        So: keep per-file state, turn each file into a 0..1 fraction of its own
        (real size when known, else the estimate, else fragment count), weight
        the files by size and never report a lower percentage than before.
        """
        def hook(d: dict) -> None:
            info = d.get("info_dict") or {}
            key = (d.get("filename") or info.get("_filename")
                   or f"{info.get('format_id') or 'file'}.{info.get('ext') or 'bin'}")
            status = d.get("status") or "downloading"
            dl = _as_int(d.get("downloaded_bytes")) or 0
            total = _as_int(d.get("total_bytes"))
            est = _as_int(d.get("total_bytes_estimate"))
            frag_i = _as_int(d.get("fragment_index"))
            frag_c = _as_int(d.get("fragment_count"))
            duration = _as_float(info.get("duration"))
            video_only = (info.get("vcodec") not in (None, "none")
                          and info.get("acodec") in (None, "none"))

            with self._progress_lock:
                state = self._progress_files.setdefault(
                    vid, {"files": {}, "best": None, "hint": 0})
                files = state["files"]
                ph = files.setdefault(
                    key, {"total": None, "est": None, "bytes": 0, "done": False,
                          "frag_i": 0, "frag_c": 0})
                ph["bytes"] = dl
                if total:
                    ph["total"] = total
                if est:
                    ph["est"] = est
                if frag_i is not None:
                    ph["frag_i"] = frag_i
                if frag_c:
                    ph["frag_c"] = frag_c
                if status == "finished":
                    ph["done"] = True
                    ph["bytes"] = ph["total"] or dl

                # Budget the audio stream that has to follow a video-only
                # download (~128 kbit/s). Remembered on the state because the
                # audio event itself carries no video codec.
                if video_only and duration:
                    state["hint"] = int(duration * 16000)
                hint = state["hint"]

                done_bytes = 0
                weighted = 0.0
                planned = 0.0
                for f in files.values():
                    done_bytes += f["bytes"]
                    size = f["total"] or f["est"] or (f["bytes"] if f["done"] else 0) or hint
                    frac = 1.0 if f["done"] else _phase_fraction(f)
                    planned += size
                    weighted += size * (0.0 if frac is None else frac)
                # The audio file has not shown up yet: reserve room for it now,
                # otherwise the video stream alone drives the bar to 100%.
                if video_only and hint and len(files) < 2:
                    planned += hint

                percent = state["best"]
                if planned > 0 and weighted > 0:
                    fresh = round(min(99.9, weighted * 100.0 / planned), 1)
                    if percent is None or fresh > percent:
                        percent = fresh
                        state["best"] = fresh

                files_done = sum(1 for f in files.values() if f["done"])
                files_total = max(len(files), 2) if video_only else max(1, len(files))
                # "finished" means "this file is done", which for a merged
                # download is the halfway point. Only report it once the last
                # file is in, otherwise the UI flashes "merging…" and then
                # drops back to a partial bar.
                public_status = status
                if status == "finished" and files_done < files_total:
                    public_status = "downloading"

                self._progress[vid] = {
                    "video_id": vid,
                    "status": public_status,
                    "downloaded_bytes": done_bytes,
                    "total_bytes": int(planned) or None,
                    "percent": percent,
                    "speed": _as_float(d.get("speed")),
                    "eta": _as_int(d.get("eta")),
                    "files_done": files_done,
                    "files_total": files_total,
                }
        return hook

    def _set_progress(self, vid: str, **fields) -> None:
        with self._progress_lock:
            entry = self._progress.setdefault(vid, {"video_id": vid})
            entry.update(fields)

    # -- pause / resume / cancel -------------------------------------------
    def _current_run(self, vid: str) -> str | None:
        with self._control_lock:
            return self._runs.get(vid)

    def _control_kind(self, vid: str, run: str) -> str | None:
        """Pending stop request for *this* run, or None.

        Keyed by run id so a click that lands just after a download finished
        cannot pause the next attempt for the same video.
        """
        with self._control_lock:
            pending = self._controls.get(vid)
            return pending[1] if pending and pending[0] == run else None

    def _drop_control(self, vid: str, run: str) -> None:
        with self._control_lock:
            pending = self._controls.get(vid)
            if pending and pending[0] == run:
                self._controls.pop(vid, None)

    def pause(self, video_id: str) -> dict:
        """Ask a running download to stop at the next progress callback.

        Bytes already fetched stay on disk, so :meth:`resume` continues instead
        of starting over.
        """
        vid = resolve_target(video_id).key
        status = (self._snapshot(vid) or {}).get("status")
        if status == "paused":
            return {"video_id": vid, "status": "paused",
                    "message": "already paused - POST .../resume to continue"}
        if status is None or status in _TERMINAL_STATES:
            raise FetchError(f"{vid} is not downloading (status: {status or 'idle'})")
        run = self._current_run(vid)
        if run is None:
            raise FetchError(f"{vid} is not downloading (nothing is running)")
        with self._control_lock:
            self._controls[vid] = (run, "pause")
        # It might have finished between the two reads above. A flag nobody
        # will ever poll would leave the UI stuck on "pausing", so take it back.
        if (self._snapshot(vid) or {}).get("status") in _TERMINAL_STATES:
            self._drop_control(vid, run)
            raise FetchError(f"{vid} finished before the pause arrived")
        self._set_progress(vid, status="pausing")
        return {"video_id": vid, "status": "pausing",
                "message": "stopping after the current chunk"}

    def resume(self, video_id: str) -> dict:
        """Restart a paused download in the pool, reusing its partial file."""
        vid = resolve_target(video_id).key
        status = (self._snapshot(vid) or {}).get("status")
        if status != "paused":
            raise FetchError(f"{vid} is not paused (status: {status or 'idle'})")
        if self._current_run(vid) is not None:
            raise FetchError(f"{vid} is already downloading")
        self._set_progress(vid, status="queued", speed=None, eta=None)
        self._pool.submit(self._resume_worker, vid)
        return {"video_id": vid, "status": "queued",
                "message": "resuming - continues from the partial file where it can"}

    def _resume_worker(self, vid: str) -> None:
        """Run a resumed download off the request thread."""
        try:
            self.download(vid)
        except Exception:  # noqa: BLE001 - the failure is already on /v1/progress
            log.exception("resumed download of %s failed", vid)

    def cancel(self, video_id: str) -> dict:
        """Stop a download (paused or running) and throw its partial data away."""
        vid = resolve_target(video_id).key
        status = (self._snapshot(vid) or {}).get("status")
        if status == "cancelled":
            return {"video_id": vid, "status": "cancelled",
                    "message": "already cancelled"}
        if status == "paused":
            self._discard_partials(vid)
            self._set_progress(vid, status="cancelled", speed=None, eta=None)
            return {"video_id": vid, "status": "cancelled",
                    "message": "cancelled; partial data removed"}
        if status is None or status in ("done", "error"):
            raise FetchError(f"{vid} is not downloading (status: {status or 'idle'})")
        run = self._current_run(vid)
        if run is None:
            self._discard_partials(vid)
            self._set_progress(vid, status="cancelled", speed=None, eta=None)
            return {"video_id": vid, "status": "cancelled",
                    "message": "cancelled; partial data removed"}
        with self._control_lock:
            self._controls[vid] = (run, "cancel")
        self._set_progress(vid, status="cancelling")
        return {"video_id": vid, "status": "cancelling",
                "message": "stopping and removing partial data"}

    def _discard_partials(self, vid: str) -> bool:
        with self._partials_lock:
            scratch = self._partials.pop(vid, None)
        if scratch is None:
            return False
        self._remove_dir(scratch)
        return True

    def _remove_dir(self, path: Path, *, attempts: int = 4) -> bool:
        """Delete a scratch dir, retrying while Windows still holds its files.

        yt-dlp keeps the ``.part`` file object alive through the exception
        traceback of an aborted download, and Windows refuses to unlink an open
        file. The traceback goes away as soon as the caller unwinds, so retry a
        few times and then hand the job to a helper thread rather than leaving
        hundreds of megabytes behind.
        """
        for attempt in range(attempts):
            shutil.rmtree(path, ignore_errors=True)
            if not path.exists():
                return True
            time.sleep(0.1 * (attempt + 1))
        threading.Thread(target=_remove_dir_later, args=(path,), daemon=True).start()
        return False

    def _begin_run(self, vid: str) -> str:
        run = uuid.uuid4().hex
        with self._control_lock:
            self._runs[vid] = run
        return run

    def _end_run(self, vid: str, run: str) -> None:
        with self._control_lock:
            if self._runs.get(vid) == run:
                self._runs.pop(vid, None)
            pending = self._controls.get(vid)
            if pending and pending[0] == run:
                self._controls.pop(vid, None)

    def _interrupt_hook(self, vid: str, run: str):
        """Progress hook that aborts the download on a pause/cancel request."""
        def hook(d: dict) -> None:
            kind = self._control_kind(vid, run)
            if kind in ("pause", "cancel"):
                raise _Interrupt(kind)
        return hook

    def _finish_interrupted(self, vid: str, kind: str, run: str,
                            scratch: Path | None = None) -> InterruptedResult:
        self._drop_control(vid, run)
        snap = self._snapshot(vid) or {}
        if kind == "cancel":
            if scratch is not None:
                self._remove_dir(scratch)
            self._discard_partials(vid)
            self._set_progress(vid, status="cancelled", speed=None, eta=None)
            return InterruptedResult(
                vid, "cancelled", "cancelled; partial data removed",
                partial_bytes=_as_int(snap.get("downloaded_bytes")) or 0,
                percent=snap.get("percent"),
            )
        if scratch is not None:
            with self._partials_lock:
                self._partials[vid] = scratch
        self._set_progress(vid, status="paused", speed=None, eta=None)
        return InterruptedResult(
            vid, "paused", "paused; the bytes fetched so far are kept on disk",
            partial_bytes=_as_int(snap.get("downloaded_bytes")) or 0,
            percent=snap.get("percent"),
        )

    # -- download ----------------------------------------------------------
    def _vid_lock(self, vid: str) -> threading.Lock:
        """Return the per-video download lock, creating it on first use."""
        with self._vid_locks_guard:
            return self._vid_locks.setdefault(vid, threading.Lock())

    def download(self, video_id: str) -> DownloadResult | InterruptedResult:
        """Download one video to ``download_dir`` as ``<id>.mp4``.

        Concurrent requests for the same id are serialized on a per-video lock,
        so they share one download instead of racing on the same part file.
        A pause or cancel returns an :class:`InterruptedResult` instead of
        raising: it is not a failure.
        """
        resolved = resolve_target(video_id)
        vid = resolved.key
        target = self.settings.download_dir
        target.mkdir(parents=True, exist_ok=True)
        run = self._begin_run(vid)
        # A new attempt must not inherit the last one's status: a stale
        # "cancelled" or "done" makes the UI stop polling before the download
        # even starts. Leave a running attempt's own status alone.
        if (self._snapshot(vid) or {}).get("status") in (
                None, "done", "error", "cancelled", "paused"):
            self._set_progress(vid, status="queued", downloaded_bytes=0,
                               total_bytes=None, percent=None, speed=None, eta=None)
        try:
            with self._vid_lock(vid):
                return self._download_locked(vid, target, run, resolved.url)
        finally:
            self._end_run(vid, run)

    def _download_locked(self, vid: str, target: Path, run: str,
                         url: str | None = None) -> DownloadResult | InterruptedResult:
        start = time.monotonic()

        # A pause/cancel may have landed while this job sat in the queue.
        pending = self._control_kind(vid, run)
        if pending in ("pause", "cancel"):
            return self._finish_interrupted(vid, pending, run)

        with self._partials_lock:
            scratch = self._partials.pop(vid, None)
        if scratch is not None and not scratch.is_dir():
            scratch = None
        resumed = scratch is not None and any(scratch.iterdir())
        if scratch is None:
            scratch = target / f"{_SCRATCH_PREFIX}{vid}-{uuid.uuid4().hex[:8]}"
            scratch.mkdir(parents=True, exist_ok=True)

        with self._progress_lock:
            # Recompute the bar for this attempt. A resumed download keeps
            # counting from its .part file, so this is not a step backwards.
            self._progress_files.pop(vid, None)
            self._progress.pop(vid, None)
        self._set_progress(vid, status="preparing", downloaded_bytes=0,
                           total_bytes=None, percent=None, speed=None, eta=None,
                           resumed=resumed)

        opts = options.download_options(self.settings, scratch)

        # Callers that already resolved a target pass its URL; the default keeps
        # direct `(vid, dir, run)` calls (and old tests) on YouTube.
        if url is None:
            url = f"https://www.youtube.com/watch?v={vid}"

        # Enforce YTF_DOWNLOAD_TIMEOUT: yt-dlp has no total-timeout option, so
        # abort via a progress hook (fires on every chunk/fragment). The
        # interrupt hook sits in front of the recorder so a paused download
        # does not overwrite "paused" with one last "downloading".
        deadline = start + self.settings.download_timeout_s
        opts["progress_hooks"] = [
            _deadline_hook(deadline, self.settings.download_timeout_s),
            self._interrupt_hook(vid, run),
            self._progress_hook(vid),
        ]

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except Exception as exc:  # noqa: BLE001 - re-raised unless it was a stop
            kind = self._control_kind(vid, run)
            if kind in ("pause", "cancel"):
                # The traceback keeps yt-dlp's downloader (and its open .part
                # file) alive; Windows refuses to delete an open file, so let
                # go of it before the cleanup tries.
                exc.__traceback__ = None
                return self._finish_interrupted(vid, kind, run, scratch)
            self._remove_dir(scratch)
            if isinstance(exc, _Timeout):
                self._set_progress(vid, status="error", error=str(exc))
                raise FetchError(str(exc), retryable=True) from exc
            if isinstance(exc, (DownloadError, UnsupportedError, ExtractorError)):
                self._set_progress(vid, status="error", error=_clean_error(exc))
                raise FetchError(_classify_error(exc, vid),
                                 retryable=_is_retryable(exc)) from exc
            raise

        if self._control_kind(vid, run) == "cancel":
            return self._finish_interrupted(vid, "cancel", run, scratch)

        if not info:
            self._remove_dir(scratch)
            self._set_progress(vid, status="error",
                               error="yt-dlp returned no info")
            raise FetchError(f"yt-dlp returned no info for {vid}", retryable=True)

        # A finished download cleans up after itself. Any .part left behind
        # means one of the streams did not make it, and publishing now would
        # hand out a truncated MP4 that looks like a success.
        leftovers = [p for p in scratch.rglob("*.part*") if p.is_file()]
        if leftovers:
            self._remove_dir(scratch)
            message = (f"download of {vid} stopped before every stream finished "
                       f"({leftovers[0].name}); try again")
            self._set_progress(vid, status="error", error=message)
            raise FetchError(message)

        produced = _pick_output(scratch, vid)
        if produced is None:
            self._remove_dir(scratch)
            self._set_progress(vid, status="error", error="no output file")
            raise FetchError(f"download of {vid} produced no file")

        final = target / f"{vid}.mp4"
        partial = target / f".{vid}.{uuid.uuid4().hex}.part"
        # Unique name: two processes (or a stale part from a killed one) can
        # never write the same file. The .part suffix keeps it out of /v1/files.
        try:
            # Same filesystem, so this move is a cheap rename.
            shutil.move(str(produced), str(partial))
            # Atomic publish: readers never see a half-written MP4 at the final path.
            partial.replace(final)
        finally:
            # No-op after a successful replace; cleans up if the move/rename failed.
            partial.unlink(missing_ok=True)

        size = final.stat().st_size
        self._remove_dir(scratch)
        # A pause that arrives during ffmpeg's merge is too late to be useful:
        # every byte is here, so the honest answer is "done".
        self._drop_control(vid, run)

        elapsed = round(time.monotonic() - start, 2)
        with self._progress_lock:
            self._progress_files.pop(vid, None)
        self._set_progress(vid, status="done", downloaded_bytes=size,
                           total_bytes=size, percent=100.0, speed=None, eta=None)

        return DownloadResult(
            video_id=vid,
            title=info.get("title") or "",
            path=str(final),
            filename=final.name,
            size_bytes=size,
            duration_s=_as_int(info.get("duration")),
            container=final.suffix.lstrip("."),
            width=_as_int(info.get("width")),
            height=_as_int(info.get("height")),
            fps=_as_float(info.get("fps")),
            vcodec=info.get("vcodec"),
            acodec=info.get("acodec"),
            channel=info.get("channel") or info.get("uploader"),
            webpage_url=info.get("webpage_url") or url,
            elapsed_s=elapsed,
        )

    def download_queued(self, video_id: str) -> DownloadResult | InterruptedResult:
        """Route a single download through the worker pool.

        Without this, ``POST /v1/download`` runs yt-dlp on the FastAPI
        threadpool (up to ~40 threads), so ``YTF_CONCURRENT_DOWNLOADS``
        would never actually cap concurrency — a fast way to get the egress
        IP rate-limited. Queuing serializes every download path (single and
        batch) through the same bounded pool.
        """
        return self._pool.submit(self.download, video_id).result()

    def download_many(self, video_ids: list[str]) -> list[dict]:
        """Download several videos concurrently, isolating per-item failures.

        Each item is raw user input (id or URL) and is resolved by
        :meth:`download`, so mixed sites in one batch are fine.
        """
        futures = [(vid, self._pool.submit(self.download, vid)) for vid in video_ids]
        out: list[dict] = []
        for vid, future in futures:
            # Failures must report the same key the success path uses, or the
            # caller cannot look up progress / files for the item that failed.
            try:
                key = resolve_target(vid).key
            except (FetchError, ValueError):
                key = vid
            try:
                result = future.result()
            except FetchError as exc:
                out.append({"ok": False, "video_id": key, "error": str(exc),
                            "retryable": exc.retryable})
                continue
            if isinstance(result, InterruptedResult):
                out.append({"ok": False, "video_id": key,
                            "error": f"download {result.status}",
                            "retryable": True, "status": result.status})
            else:
                out.append({"ok": True, **result.to_dict()})
        return out

    # -- files -------------------------------------------------------------
    def get_file(self, video_id: str) -> Path:
        """Locate the stored MP4 for an id, URL, or the file's own key.

        The key produced by ``resolve_target`` (e.g. ``bilibili-BV1GJ411x7h7``)
        is not parseable back into a target - it is neither a YouTube id nor a
        URL - so delete/list clients handing that key back used to fail with
        "not a YouTube video id or URL" even though the file was right there.
        Accept the key directly when such a file exists.
        """
        existing = self.settings.download_dir / f"{_slug(video_id)}.mp4"
        if existing.is_file():
            return existing
        vid = resolve_target(video_id).key
        path = self.settings.download_dir / f"{vid}.mp4"
        if not path.is_file():
            raise FetchError(f"{vid} has not been downloaded")
        return path

    def list_downloads(self) -> list[dict]:
        items = []
        for path in sorted(self.settings.download_dir.glob("*.mp4")):
            stat = path.stat()
            items.append(
                {
                    "video_id": path.stem,
                    "filename": path.name,
                    "size_bytes": stat.st_size,
                    "modified": datetime.fromtimestamp(
                        stat.st_mtime, tz=timezone.utc
                    ).isoformat(),
                }
            )
        return items

    def delete(self, video_id: str) -> bool:
        if not self.settings.allow_delete:
            raise FetchError("deleting is disabled (set YTF_ALLOW_DELETE=1 to enable)")
        path = self.get_file(video_id)
        path.unlink()
        return True

def ffmpeg_health(settings: Settings | None = None) -> tuple[bool, str | None]:
    """Report whether yt-dlp can find ffmpeg, and its version.

    ffmpeg is what turns separate video/audio streams into a single MP4, so a
    missing binary is worth reporting on ``/healthz``.
    """
    import yt_dlp
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

    opts = options.common_options(settings or get_settings())
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            versions = FFmpegPostProcessor.get_versions(ydl)
    except Exception as exc:  # noqa: BLE001 - probe must never crash the health check
        log.warning("could not probe ffmpeg: %s", exc)
        return False, None
    version = versions.get("ffmpeg")
    return bool(version), version or None

def _remove_dir_later(path: Path) -> None:
    """Second chance for a scratch dir whose files were still open.

    A cancelled download can leave yt-dlp holding the ``.part`` file until the
    garbage collector collects its objects, so retry for a while and collect
    between attempts. Falls back to nothing worse than an empty-ish directory,
    which the startup sweep removes anyway.
    """
    import gc

    for _ in range(30):
        time.sleep(1.0)
        gc.collect()
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
    log.warning("could not remove stale download directory %s "
                "(it will be swept on the next start)", path)

def _deadline_hook(deadline: float, timeout_s: int):
    """yt-dlp progress hook that aborts a download past its deadline.

    Raises ``_Timeout`` rather than a DownloadError for the reason spelled out
    on ``_Abort``: a DownloadError only drops the current format, and yt-dlp
    would then publish a half-downloaded merge as if it had succeeded.
    """
    def hook(d: dict) -> None:
        if time.monotonic() > deadline:
            raise _Timeout(
                f"download exceeded YTF_DOWNLOAD_TIMEOUT ({timeout_s}s); aborted"
            )
    return hook

def _duration_matches(duration_s: int | None, length_s: int) -> bool:
    if duration_s is None or length_s <= 0:
        return False
    tolerance = max(2, round(length_s * 0.1))
    return abs(duration_s - length_s) <= tolerance

def _pick_output(tmp: Path, video_id: str) -> Path | None:
    """Choose the best candidate file yt-dlp left in the temp dir."""
    candidates = [p for p in tmp.iterdir() if p.is_file() and p.suffix != ".part"]
    mp4s = [p for p in candidates if p.suffix.lower() == ".mp4"]
    if mp4s:
        return max(mp4s, key=lambda p: p.stat().st_size)
    exact = [p for p in candidates if p.stem == video_id]
    if exact:
        return max(exact, key=lambda p: p.stat().st_size)
    return max(candidates, key=lambda p: p.stat().st_size) if candidates else None

def _clean_error(exc: BaseException) -> str:
    text = str(exc)
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    text = re.sub(r"^ERROR:\s*", "", text)
    return text.strip().splitlines()[0][:500] if text.strip() else type(exc).__name__

def _is_retryable(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "timed out",
            "timeout",
            "connection",
            "temporarily",
            "http error 5",
            "rate limit",
            "too many requests",
            "429",
        )
    )

def _classify_error(exc: BaseException, video_id: str) -> str:
    """Turn yt-dlp's free-text errors into an actionable message."""
    raw = _clean_error(exc)
    low = raw.lower()
    if "sign in to confirm" in low or "not a bot" in low:
        return (
            f"{video_id}: YouTube asked for bot verification. Mount a cookies "
            "file (YTF_COOKIE_FILE) from a throwaway account, or deploy the BgUtil "
            "PO-token provider and set YTF_POT_BASE_URL. Original: " + raw
        )
    if "private video" in low or "video unavailable" in low or "removed" in low:
        return f"{video_id}: video is unavailable/private/removed ({raw})"
    if "members-only" in low or "join this channel" in low:
        return f"{video_id}: members-only video ({raw})"
    if "age" in low and "confirm" in low:
        return f"{video_id}: age-restricted, needs an authenticated cookies file ({raw})"
    return f"{video_id}: {raw}"
