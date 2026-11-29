"""Unit tests for the HTTP surface. No network calls: yt-dlp is stubbed out."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from youtube_fetcher import options, service  # noqa: E402
from youtube_fetcher.api import app, get_service  # noqa: E402
from youtube_fetcher.service import (  # noqa: E402
    DownloadResult,
    FetchError,
    InterruptedResult,
    VideoResult,
)
from youtube_fetcher.settings import Settings, get_settings, resolve_ffmpeg  # noqa: E402


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.delenv("YTF_API_TOKEN", raising=False)
    return get_settings(refresh=True)


class FakeService:
    def __init__(self) -> None:
        self.fail_next = False
        self.retryable = True
        self.control_error: str | None = None
        self.interrupt_next: str | None = None

    def search(self, term, length_s=None, limit=10):
        return [VideoResult(video_id="abc12345678", title=term, url="u", duration_s=length_s)]

    def download(self, video_id):
        if self.fail_next:
            self.fail_next = False
            raise FetchError("token expired", retryable=self.retryable)
        return DownloadResult(
            video_id="abc12345678", title="t", path="/x/abc12345678.mp4",
            filename="abc12345678.mp4", size_bytes=10, duration_s=5, container="mp4",
        )

    def download_queued(self, video_id):
        if self.interrupt_next:
            status = self.interrupt_next
            self.interrupt_next = None
            return InterruptedResult(video_id="abc12345678", status=status,
                                     message=f"{status} on purpose",
                                     partial_bytes=500, percent=50.0)
        return self.download(video_id)

    def pause(self, video_id):
        if self.control_error:
            raise FetchError(self.control_error)
        return {"video_id": video_id, "status": "pausing",
                "message": "stopping after the current chunk"}

    def resume(self, video_id):
        if self.control_error:
            raise FetchError(self.control_error)
        return {"video_id": video_id, "status": "queued",
                "message": "resuming from the bytes already on disk"}

    def cancel(self, video_id):
        if self.control_error:
            raise FetchError(self.control_error)
        return {"video_id": video_id, "status": "cancelling",
                "message": "stopping and removing partial data"}

    def get_progress(self, video_id):
        if video_id != "abc12345678":
            return None
        return {"video_id": video_id, "status": "downloading",
                "downloaded_bytes": 500, "total_bytes": 1000,
                "speed": 100.0, "eta": 5}

    def download_many(self, ids):
        return [{"ok": True, "video_id": i, "title": "t", "filename": f"{i}.mp4",
                 "size_bytes": 1, "download_url": f"/v1/files/{i}"} for i in ids]

    def list_downloads(self):
        return []

    def get_file(self, video_id):
        raise FetchError(f"{video_id} has not been downloaded")

    def delete(self, video_id):
        raise FetchError("deleting is disabled (set YTF_ALLOW_DELETE=1 to enable)")


@pytest.fixture()
def client(settings):
    fake = FakeService()
    app.dependency_overrides[get_service] = lambda: fake
    with TestClient(app) as c:
        c.fake = fake  # type: ignore[attr-defined]
        yield c
    app.dependency_overrides.clear()


def test_download_options_target_ffmpeg_and_mp4(settings):
    opts = options.download_options(settings, "/tmp/out")
    assert opts["merge_output_format"] == "mp4"
    assert opts["remuxvideo"] == "mp4"
    assert opts["recodevideo"] == "mp4"
    assert opts["outtmpl"]["default"] == "/tmp/out/%(id)s.%(ext)s"
    assert opts["format_sort"][1] == "vcodec:h264"
    # ffmpeg must be pinned explicitly when configured, otherwise yt-dlp only
    # searches PATH and merging fails inside a minimal container.
    if settings.ffmpeg_location is not None:
        assert opts["ffmpeg_location"] == str(settings.ffmpeg_location)


def test_search_query_and_validation():
    assert options.search_query("  cats ", 3) == "ytsearch3:cats"
    with pytest.raises(ValueError):
        options.search_query("   ", 3)


def test_resolve_ffmpeg_returns_binary_not_directory():
    found = resolve_ffmpeg()
    assert found is None or found.is_file()


def test_healthz_reports_ffmpeg(client):
    body = client.get("/healthz").json()
    assert body["status"] in {"ok", "degraded"}
    assert body["ffmpeg"] is True
    assert body["ffmpeg_version"]
    assert body["download_dir"]


def test_search_returns_videos(client):
    r = client.post("/v1/search", json={"query": "cats", "length_s": 60, "limit": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    assert body["results"][0]["video_id"] == "abc12345678"


def test_download_returns_mp4_url(client):
    r = client.post("/v1/download", json={"video_id": "abc12345678"})
    assert r.status_code == 200
    body = r.json()
    assert body["container"] == "mp4"
    assert body["filename"].endswith(".mp4")
    assert body["download_url"] == "/v1/files/abc12345678"


def test_download_retryable_failure_is_503(client):
    client.fake.fail_next = True  # type: ignore[attr-defined]
    r = client.post("/v1/download", json={"video_id": "abc12345678"})
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert detail["retryable"] is True
    assert "token expired" in detail["error"]


def test_download_fatal_failure_is_422(client):
    client.fake.fail_next = True  # type: ignore[attr-defined]
    client.fake.retryable = False  # type: ignore[attr-defined]
    r = client.post("/v1/download", json={"video_id": "abc12345678"})
    assert r.status_code == 422
    assert r.json()["detail"]["retryable"] is False


def test_batch_download(client):
    r = client.post("/v1/download/batch", json={"video_ids": ["abc12345678"]})
    assert r.status_code == 200
    assert r.json()["succeeded"] == 1


def test_missing_file_is_404(client):
    assert client.get("/v1/files/abc12345678").status_code == 404


def test_delete_disabled_is_403(client):
    r = client.delete("/v1/files/abc12345678")
    assert r.status_code == 403


def test_token_enforced_when_configured(settings, monkeypatch):
    monkeypatch.setenv("YTF_API_TOKEN", "s3cret")
    fresh = get_settings(refresh=True)
    app.dependency_overrides[get_service] = lambda: FakeService()
    try:
        with TestClient(app) as c:
            assert c.get("/healthz").status_code == 200  # probes stay open
            assert c.get("/v1/files").status_code == 401
            assert c.get("/v1/files", headers={"Authorization": "Bearer nope"}).status_code == 401
            assert c.get("/v1/files", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    finally:
        app.dependency_overrides.clear()
        monkeypatch.delenv("YTF_API_TOKEN")
        get_settings(refresh=True)
    assert fresh.api_token == "s3cret"


class _StubYDL:
    """Records the search query yt-dlp was asked to run."""

    calls: list[str] = []
    entries: list[dict] = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def extract_info(self, query, download=False):
        _StubYDL.calls.append(query)
        return {'entries': [dict(e) for e in _StubYDL.entries]}


def _flat_entries(n: int, in_range_at: set[int]) -> list[dict]:
    """Flat search hits: only the listed indexes have an in-range duration."""
    out = []
    for i in range(n):
        out.append({
            "id": f"vid{i:08d}",
            "title": f"hit {i}",
            "duration": (60 if i in in_range_at else 500),
        })
    return out


def test_search_overfetches_with_factor_three(settings, monkeypatch):
    # limit=4 with factor 3 -> ytsearch12. The only in-range hits sit past the
    # 8th slot, so a factor-2 (ytsearch8) search would return nothing and the
    # default factor must still fill the page.
    _StubYDL.calls = []
    _StubYDL.entries = _flat_entries(12, in_range_at={8, 9, 10, 11})
    monkeypatch.setattr(service.yt_dlp, "YoutubeDL", _StubYDL)

    found = service.YouTubeService(settings).search("cats", length_s=60, limit=4)

    assert _StubYDL.calls == ["ytsearch12:cats"]
    assert len(found) == 4
    assert [r.video_id for r in found] == [f"vid{i:08d}" for i in (8, 9, 10, 11)]


def test_search_probes_when_flat_entries_have_no_duration(settings, monkeypatch):
    # Shorts/API clients can omit duration on flat entries: every candidate
    # looks unknown, so the duration is probed (bounded) and the in-range hit
    # must still be found and returned exactly once.
    _StubYDL.calls = []
    _StubYDL.entries = [
        {"id": f"vid{i:08d}", "title": f"hit {i}", "duration": None} for i in range(3)
    ]
    monkeypatch.setattr(service.yt_dlp, "YoutubeDL", _StubYDL)

    probed: list[str] = []

    def fake_probe(self, video_id):
        probed.append(video_id)
        return 60 if video_id == "vid00000002" else 500

    monkeypatch.setattr(service.YouTubeService, "_probe_duration", fake_probe)

    found = service.YouTubeService(settings).search("cats", length_s=60, limit=4)

    assert probed == ["vid00000000", "vid00000001", "vid00000002"]
    assert [r.video_id for r in found] == ["vid00000002"]


def test_search_does_not_probe_when_flat_filter_already_matched(settings, monkeypatch):
    # Fast path: a flat match means no probing at all.
    _StubYDL.calls = []
    _StubYDL.entries = _flat_entries(6, in_range_at={1})
    monkeypatch.setattr(service.yt_dlp, "YoutubeDL", _StubYDL)

    def boom(self, video_id):  # pragma: no cover - must never run
        raise AssertionError("_probe_duration called on the fast path")

    monkeypatch.setattr(service.YouTubeService, "_probe_duration", boom)

    found = service.YouTubeService(settings).search("cats", length_s=60, limit=2)

    assert [r.video_id for r in found] == ["vid00000001"]


def test_search_without_length_still_fetches_exactly_limit(settings, monkeypatch):
    _StubYDL.calls = []
    _StubYDL.entries = _flat_entries(12, in_range_at=set())
    monkeypatch.setattr(service.yt_dlp, "YoutubeDL", _StubYDL)

    found = service.YouTubeService(settings).search("cats", limit=4)

    assert _StubYDL.calls == ["ytsearch4:cats"]
    assert len(found) == 4


def test_search_overfetch_is_clipped_by_cap(settings, monkeypatch):
    _StubYDL.calls = []
    _StubYDL.entries = _flat_entries(settings.max_results_cap, in_range_at=set())
    monkeypatch.setattr(service.yt_dlp, "YoutubeDL", _StubYDL)

    service.YouTubeService(settings).search("cats", length_s=60, limit=40)

    assert _StubYDL.calls == [f"ytsearch{settings.max_results_cap}:cats"]


def test_oversample_factor_from_env(monkeypatch):
    monkeypatch.setenv("YTF_SEARCH_OVERSAMPLE_FACTOR", "4")
    assert Settings().search_oversample_factor == 4


@pytest.mark.parametrize("raw", ["0", "-2"])
def test_oversample_factor_rejects_below_one(monkeypatch, raw):
    monkeypatch.setenv("YTF_SEARCH_OVERSAMPLE_FACTOR", raw)
    with pytest.raises(ValueError, match="YTF_SEARCH_OVERSAMPLE_FACTOR"):
        Settings()


def test_oversample_default_is_three(monkeypatch):
    monkeypatch.delenv("YTF_SEARCH_OVERSAMPLE_FACTOR", raising=False)
    assert Settings().search_oversample_factor == 3

def test_progress_endpoint(client):
    r = client.get("/v1/progress/abc12345678")
    assert r.status_code == 200
    body = r.json()
    assert body["percent"] == 50.0
    assert client.get("/v1/progress/zzz99999999").status_code == 404


def test_progress_rejects_unparseable_id(settings):
    """Garbage in the path is a client error, not a 500 (seen in the wild:
    a slug that is neither a video id nor a URL blew up inside resolve_target).

    Uses the real service - the FakeService never resolves ids at all, so it
    would happily return 404 for input that would 500 in production.
    """
    real = service.YouTubeService(settings)
    app.dependency_overrides[get_service] = lambda: real
    try:
        with TestClient(app) as c:
            for bad in ("bilibili%20test", "notaurl", "BV1GJ411x7h7"):
                r = c.get(f"/v1/progress/{bad}")
                assert r.status_code == 422, bad
                assert "not a YouTube video id or URL" in r.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_index_page_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "YouTube Fetcher" in r.text


def test_index_page_has_paste_url_entry(client):
    """Non-YouTube sites are only reachable by pasting a link - keep the box."""
    html = client.get("/").text
    assert 'id="urls"' in html
    assert "downloadUrls()" in html
    assert "bilibili.com/video/BV" in html


def test_index_page_is_not_heuristically_cached(client):
    """Browsers were serving a stale UI after every deploy because the response
    carried ETag/Last-Modified but no Cache-Control. Keep no-cache on it."""
    r = client.get("/")
    assert "no-cache" in r.headers.get("cache-control", "").lower()


def test_settings_reject_bad_int(monkeypatch):
    monkeypatch.setenv("YTF_RETRIES", "many")
    with pytest.raises(ValueError):
        Settings()


def test_pause_resume_cancel_endpoints(client):
    r = client.post("/v1/download/abc12345678/pause")
    assert r.status_code == 200
    assert r.json() == {"video_id": "abc12345678", "status": "pausing",
                        "message": "stopping after the current chunk"}

    r = client.post("/v1/download/abc12345678/resume")
    assert r.status_code == 200
    assert r.json()["status"] == "queued"

    r = client.post("/v1/download/abc12345678/cancel")
    assert r.status_code == 200
    assert r.json()["status"] == "cancelling"


def test_pause_conflict_when_nothing_is_running(client):
    client.fake.control_error = "abc12345678 is not downloading (status: idle)"
    r = client.post("/v1/download/abc12345678/pause")
    assert r.status_code == 409
    assert "is not downloading" in r.json()["detail"]


def test_pause_rejects_a_bogus_id_with_422(client):
    client.fake.control_error = "'nope' is not a YouTube video id or URL"
    r = client.post("/v1/download/nope/pause")
    assert r.status_code == 422


def test_download_reports_a_deliberate_pause_as_200(client):
    client.fake.interrupt_next = "paused"
    r = client.post("/v1/download", json={"video_id": "abc12345678"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "paused"
    assert body["partial_bytes"] == 500
    assert body["percent"] == 50.0


def test_download_reports_a_cancel_as_200(client):
    client.fake.interrupt_next = "cancelled"
    r = client.post("/v1/download", json={"video_id": "abc12345678"})
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"
