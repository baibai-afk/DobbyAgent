"""Configuration for the fetcher, all overridable through environment variables.

Every setting is read from the environment so the same container image can be
configured per AKS deployment (ConfigMap / Secret) without a rebuild.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

TRUTHY = {"1", "true", "yes", "on"}


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name)
    if raw is None:
        return default
    return raw.lower() in TRUTHY


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:  # a typo in a manifest should fail loudly at startup
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


def _env_list(name: str) -> list[str]:
    raw = _env(name)
    if raw is None:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def _extractor_args() -> dict[str, list[str]]:
    """Build ``extractor_args`` for yt-dlp from the environment.

    ``YTF_PLAYER_CLIENTS=web,android`` picks the YouTube client list and
    ``YTF_POT_BASE_URL`` points at a running BgUtil PO-token provider.
    """
    args: dict[str, list[str]] = {}
    clients = _env_list("YTF_PLAYER_CLIENTS")
    if clients:
        args["youtube"] = [f"player_client={','.join(clients)}"]
    pot = _env("YTF_POT_BASE_URL")
    if pot:
        # PO tokens come from the bgutil provider plugin, which fetches them
        # from a local HTTP server. Point that plugin at the server here; the
        # token plumbing itself is handled by the plugin.
        args.setdefault("youtubepot-bgutilhttp", []).append(f"base_url={pot}")
    return args


def _js_runtimes() -> dict[str, dict]:
    """JavaScript runtimes yt-dlp may use to solve YouTube's n-sig challenge.

    yt-dlp defaults to ``deno``, which almost nobody has installed. When no
    runtime is usable the signature challenge cannot be solved, YouTube then
    withholds the format URLs ("No video formats found" / SABR streaming), so
    every download fails even with valid cookies. ``node`` is the sane default
    because the cookies exporter already requires it.
    """
    names = _env_list("YTF_JS_RUNTIMES") or ["node"]
    return {name: {} for name in names}


def resolve_ffmpeg() -> Path | None:
    """Locate an ffmpeg binary for yt-dlp.

    Resolution order: ``YTF_FFMPEG`` -> ``ffmpeg`` on PATH -> the
    ``imageio-ffmpeg`` bundled build. Returns the path to the *binary* because
    yt-dlp only discovers the sibling ``ffprobe`` when given a file;
    ``imageio-ffmpeg`` ships no ffprobe, which only costs us ffmpeg-based
    duration checks, not merging.
    """
    explicit = _env("YTF_FFMPEG")
    if explicit:
        path = Path(explicit).resolve()
        if not path.exists():
            raise ValueError(f"YTF_FFMPEG points at a missing file: {path}")
        return path

    on_path = shutil.which("ffmpeg")
    if on_path:
        return Path(on_path).resolve()

    try:
        import imageio_ffmpeg
    except ImportError:
        return None
    return Path(imageio_ffmpeg.get_ffmpeg_exe()).resolve()


@dataclass(frozen=True)
class Settings:
    """Runtime settings for search, download, and the HTTP API."""

    # --- storage -----------------------------------------------------------
    download_dir: Path = field(
        default_factory=lambda: Path(_env("YTF_DOWNLOAD_DIR", "/data/downloads"))
    )
    #: Master switch for deleting files. Off by default so a stray DELETE
    #: cannot wipe a mounted volume.
    allow_delete: bool = field(default_factory=lambda: _env_bool("YTF_ALLOW_DELETE", False))

    # --- searching ---------------------------------------------------------
    max_results_cap: int = field(default_factory=lambda: _env_int("YTF_MAX_RESULTS_CAP", 50))
    #: How many search hits to probe for duration metadata. Probing costs one
    #: extra request per video, so it is bounded.
    duration_probe_limit: int = field(
        default_factory=lambda: _env_int("YTF_DURATION_PROBE_LIMIT", 25)
    )
    #: Over-fetch factor applied to `limit` when a target length is given. Only a
    #: small share of hits fall inside a duration window, so we search for
    #: `factor * limit` candidates and filter down; 2 came up short too often.
    search_oversample_factor: int = field(
        default_factory=lambda: _env_int("YTF_SEARCH_OVERSAMPLE_FACTOR", 3)
    )

    # --- downloading -------------------------------------------------------
    #: Candidate format strings, tried in order. The first one that produces a
    #: result wins; see youtube_fetcher.downloader for the fallbacks.
    format: str = field(default_factory=lambda: _env("YTF_FORMAT", "bv*[vcodec^=avc1]+ba[acodec^=mp4a]/bv*+ba/b"))
    merge_output_format: str = field(default_factory=lambda: _env("YTF_MERGE_FORMAT", "mp4"))
    #: Re-encode (rather than only remux) when the chosen streams cannot be
    #: dropped into MP4. Costs CPU but guarantees a playable H.264/AAC MP4.
    recode_video: str = field(default_factory=lambda: _env("YTF_RECODE_VIDEO", "mp4"))
    remux_video: str = field(default_factory=lambda: _env("YTF_REMUX_VIDEO", "mp4"))
    max_height: int = field(default_factory=lambda: _env_int("YTF_MAX_HEIGHT", 1080))
    #: Hard cap on a single video, so one huge upload cannot fill the volume.
    max_filesize_mb: int = field(default_factory=lambda: _env_int("YTF_MAX_FILESIZE_MB", 2048))
    socket_timeout: int = field(default_factory=lambda: _env_int("YTF_SOCKET_TIMEOUT", 30))
    retries: int = field(default_factory=lambda: _env_int("YTF_RETRIES", 5))
    #: Server-side politeness delay; datacenter IPs get throttled quickly.
    sleep_requests: float = field(default_factory=lambda: _env_float("YTF_SLEEP_REQUESTS", 0.75))
    concurrent_downloads: int = field(default_factory=lambda: _env_int("YTF_CONCURRENT_DOWNLOADS", 2))
    #: HLS/DASH videos arrive as hundreds of fragments. Fetching them one at a
    #: time over a slow proxy is what made Tubi look "stuck" (433 fragments at
    #: ~1 fragment/s, and any stall blocks the whole download).
    concurrent_fragments: int = field(default_factory=lambda: _env_int("YTF_CONCURRENT_FRAGMENTS", 8))
    download_timeout_s: int = field(default_factory=lambda: _env_int("YTF_DOWNLOAD_TIMEOUT", 1800))
    #: Explicit ffmpeg binary. yt-dlp needs it to merge MP4 streams; when unset
    #: we fall back to PATH and then to the bundled imageio-ffmpeg build.
    ffmpeg_location: Path | None = field(default_factory=resolve_ffmpeg)

    # --- authentication / egress ------------------------------------------
    #: Netscape-format cookie file (exported once from a throwaway Google
    #: account). YouTube serves "Sign in to confirm you're not a bot" to most
    #: datacenter IPs without it. Mount it from a Secret.
    cookie_file: Path | None = field(
        default_factory=lambda: (
            Path(p).resolve() if (p := _env("YTF_COOKIE_FILE")) else None
        )
    )
    #: Proxy URL applied to every request (helps with IP-level throttling).
    proxy: str | None = field(default_factory=lambda: _env("YTF_PROXY"))
    #: PO Token provider (BgUtil) base URL -> extra yt-dlp extractor args.
    extractor_args: dict[str, list[str]] = field(default_factory=_extractor_args)
    #: Runtimes used for the n-sig challenge (see :func:`_js_runtimes`).
    js_runtimes: dict[str, dict] = field(default_factory=_js_runtimes)

    # --- HTTP API ----------------------------------------------------------
    api_token: str | None = field(default_factory=lambda: _env("YTF_API_TOKEN"))
    bind_host: str = field(default_factory=lambda: _env("YTF_HOST", "0.0.0.0"))
    bind_port: int = field(default_factory=lambda: _env_int("YTF_PORT", 8080))
    cors_origins: list[str] = field(default_factory=lambda: _env_list("YTF_CORS_ORIGINS"))

    def ensure_dirs(self) -> None:
        self.download_dir.mkdir(parents=True, exist_ok=True)

    def __post_init__(self) -> None:
        # An over-fetch factor below 1 would search for fewer candidates than
        # `limit` and guarantee a short result page; reject it loudly.
        if self.search_oversample_factor < 1:
            raise ValueError(
                "YTF_SEARCH_OVERSAMPLE_FACTOR must be >= 1, "
                f"got {self.search_oversample_factor}"
            )


_singleton: Settings | None = None


def get_settings(refresh: bool = False) -> Settings:
    """Return the process-wide settings object (re-read on ``refresh``)."""
    global _singleton
    if _singleton is None or refresh:
        _singleton = Settings()
    return _singleton
