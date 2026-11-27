"""Same-video concurrent downloads must not corrupt the published MP4.

Two callers asking for the same id at the same time used to share one fixed
`.<id>.mp4.part` path, so the second `move()` could publish a truncated file.
The service now serializes on a per-video lock and uses a unique part name.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from youtube_fetcher import service  # noqa: E402
from youtube_fetcher.service import YouTubeService  # noqa: E402
from youtube_fetcher.settings import get_settings  # noqa: E402

PAYLOAD = b"0123456789" * 5000

# One lock shared by every YouTubeService instance in the process.
_DOWNLOAD_LOCKS: dict[str, threading.Lock] = {}
_DOWNLOAD_LOCKS_GUARD = threading.Lock()


def _process_wide_vid_lock(self, vid):
    with _DOWNLOAD_LOCKS_GUARD:
        return _DOWNLOAD_LOCKS.setdefault(vid, threading.Lock())


class _SlowYDL:
    """Fake yt-dlp that writes an MP4 and lingers before returning."""

    calls = 0
    concurrent = 0
    max_concurrent = 0
    lock = threading.Lock()

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def extract_info(self, url, download=False):
        with _SlowYDL.lock:
            _SlowYDL.calls += 1
            _SlowYDL.concurrent += 1
            _SlowYDL.max_concurrent = max(_SlowYDL.max_concurrent, _SlowYDL.concurrent)
        try:
            return self._extract(url)
        finally:
            with _SlowYDL.lock:
                _SlowYDL.concurrent -= 1

    def _extract(self, url):
        import re as _re
        outtmpl = self.opts["outtmpl"]["default"]
        _vid = _re.search(r"v=([A-Za-z0-9_-]{11})", url).group(1)
        path = outtmpl.replace("%(id)s", _vid).replace("%(ext)s", "mp4")
        Path(path).write_bytes(PAYLOAD)
        # Keep yt-dlp "busy" so a second caller would overlap if it were allowed.
        time.sleep(0.3)
        return {"id": _vid, "title": "t", "duration": 60, "ext": "mp4"}


@pytest.fixture()
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.delenv("YTF_API_TOKEN", raising=False)
    settings = get_settings(refresh=True)
    monkeypatch.setattr(service.yt_dlp, "YoutubeDL", _SlowYDL)
    _SlowYDL.calls = 0
    _SlowYDL.concurrent = 0
    _SlowYDL.max_concurrent = 0
    monkeypatch.setattr(YouTubeService, "_vid_lock", _process_wide_vid_lock)
    s = YouTubeService(settings)
    yield s
    s.shutdown()


def test_concurrent_same_video_downloads_are_serialized_and_intact(svc):
    """A second caller waits for the in-flight download instead of re-downloading."""
    results: list[service.DownloadResult] = []
    errors: list[BaseException] = []

    def run(id):
        try:
            results.append(svc.download(id))
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=("abc12345678",)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert not errors
    assert len(results) == 4
    # Serialized: requests queue on the per-video lock, so yt-dlp never runs
    # twice at once and every caller sees one complete file.
    assert _SlowYDL.max_concurrent == 1, "same-video downloads must not overlap"
    assert _SlowYDL.calls == 4
    final = Path(results[0].path)
    assert final.name == "abc12345678.mp4"
    assert final.read_bytes() == PAYLOAD
    assert all(r.path == str(final) and r.size_bytes == len(PAYLOAD) for r in results)
    assert list(final.parent.glob("*.part")) == []
    assert list(final.parent.glob(".*.part")) == []


def test_unique_part_name_per_attempt(svc, monkeypatch):
    """Each attempt renames through its own .<id>.<uuid>.part path."""
    seen: list[Path] = []
    real_move = service.shutil.move

    def spy(src, dst):
        seen.append(Path(dst))
        return real_move(src, dst)

    monkeypatch.setattr(service.shutil, "move", spy)
    svc.download("abc12345678")
    svc.download("abc12345678")

    assert len(seen) == 2
    assert len(set(seen)) == 2, "part paths must be unique per attempt"
    assert all(p.name.startswith(".abc12345678.") and p.suffix == ".part" for p in seen)

def test_concurrent_different_videos_do_not_share_a_part_path(svc):
    seen: set[Path] = set()
    real_move = service.shutil.move

    def spy(src, dst):
        seen.add(Path(dst))
        return real_move(src, dst)

    service.shutil.move = spy
    try:
        threads = [
            threading.Thread(target=svc.download, args=(vid,))
            for vid in ("aaaaaaaaaaa", "bbbbbbbbbbb")
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
    finally:
        service.shutil.move = real_move

    assert len(seen) == 2, "each download must use its own part file"
    assert all(".part" in p.suffixes or p.suffix == ".part" for p in seen)


def test_startup_sweeps_orphaned_part_files(tmp_path, monkeypatch):
    """A killed process leaves *.part files behind; the next startup must drop them.

    Regression for the 2026-11-22 run: ``The Best Ragdoll...f136.mp4.part``
    survived because the sweep only covered ``.ytf-*`` directories.
    """
    download_dir = tmp_path / "downloads"
    sub = download_dir / "Roblox"
    sub.mkdir(parents=True)
    orphan = sub / "video.f136.mp4.part"
    orphan.write_bytes(b"partial bytes")
    plain = download_dir / "plain.mp4.part"
    plain.write_bytes(b"partial")
    live = download_dir / "keep.mp4"
    live.write_bytes(b"done")

    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(download_dir))
    monkeypatch.delenv("YTF_API_TOKEN", raising=False)
    settings = get_settings(refresh=True)
    YouTubeService(settings)

    assert not orphan.exists()
    assert not plain.exists()
    assert live.exists()
