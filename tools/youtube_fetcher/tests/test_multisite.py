"""Any yt-dlp site (Tubi, Bilibili, Vimeo, ...) must work, not just YouTube.

No network calls: yt-dlp is stubbed out and the tests assert on what the
service would have handed it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from youtube_fetcher import service  # noqa: E402
from youtube_fetcher.api import app, get_service  # noqa: E402
from youtube_fetcher.service import (  # noqa: E402
    DownloadResult,
    FetchError,
    Target,
    resolve_target,
)
from youtube_fetcher.settings import Settings, get_settings  # noqa: E402

YT_ID = "dQw4w9WgXcQ"


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.delenv("YTF_API_TOKEN", raising=False)
    return get_settings(refresh=True)


# -- resolve_target --------------------------------------------------------

@pytest.mark.parametrize("value", [YT_ID, f"https://youtu.be/{YT_ID}",
                                   f"https://www.youtube.com/watch?v={YT_ID}"])
def test_youtube_keys_stay_bare_ids_so_old_files_still_resolve(value):
    target = resolve_target(value)
    assert target.key == YT_ID
    assert target.site == "youtube"


@pytest.mark.parametrize("value, key, site", [
    ("https://www.bilibili.com/video/BV1GJ411x7h7/?spm_id_from=333", "bilibili-BV1GJ411x7h7", "bilibili"),
    ("https://b23.tv/abc123", "bilibili-abc123", "bilibili"),
    ("https://tubitv.com/tv-shows/330866/", "tubi-330866", "tubi"),
    ("https://vimeo.com/76979871", "vimeo-76979871", "vimeo"),
])
def test_non_youtube_urls_become_site_prefixed_keys(value, key, site):
    target = resolve_target(value)
    assert (target.key, target.site) == (key, site)
    assert target.url  # normalised, fetchable URL


def test_unknown_hosts_are_accepted_rather_than_rejected():
    """The point of the upgrade: yt-dlp knows 1700+ sites, we do not list them."""
    target = resolve_target("https://example.org/some/path/clip.mp4")
    assert target.site == "example"
    assert target.key.startswith("example-")


def test_bare_ids_are_youtube_only():
    """A bare non-YouTube id has no site to fetch from - it must be rejected
    with a clear error rather than guessed at."""
    with pytest.raises(FetchError):
        resolve_target("330866")


def test_site_keys_never_collide_with_youtube_ids():
    assert resolve_target("https://tubitv.com/tv-shows/330866/").key != YT_ID


def test_keys_never_contain_separators_or_traversal():
    for raw in ("https://evil.example/../../etc/passwd",
                "https://evil.example/a/b?c=d",
                "https://evil.example/%2e%2e%2f%2e%2e"):
        key = resolve_target(raw).key
        assert "/" not in key and ".." not in key and "\\" not in key


def test_garbage_input_still_raises_fetch_error():
    with pytest.raises(FetchError):
        resolve_target("   ")


# -- download reaches yt-dlp with the resolved URL -------------------------

class _FakeYDL:
    """Records the URL it is asked to fetch, then stops before any network."""

    def __init__(self, seen: list, opts=None, **kwargs):
        self.seen = seen
        self.opts = opts if isinstance(opts, dict) else kwargs

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        self.seen.append(url)
        raise FetchError("stop after capturing the URL")


@pytest.mark.parametrize("raw, expected", [
    ("https://www.bilibili.com/video/BV1GJ411x7h7/", "https://www.bilibili.com/video/BV1GJ411x7h7/"),
    ("https://tubitv.com/tv-shows/330866/", "https://tubitv.com/tv-shows/330866/"),
])
def test_download_passes_the_site_url_to_ytdlp(settings, monkeypatch, raw, expected):
    seen: list = []
    monkeypatch.setattr(service.yt_dlp, "YoutubeDL",
                        lambda opts=None, **kw: _FakeYDL(seen, opts, **kw))
    svc = service.YouTubeService(settings)

    with pytest.raises(FetchError):
        svc.download(raw)

    assert expected in seen, f"yt-dlp never saw {expected}: {seen}"


def test_download_uses_the_key_as_output_stem(settings, monkeypatch):
    captured: dict = {}

    class _YDL(_FakeYDL):
        def extract_info(self, url, download=False):
            captured["url"] = url
            captured["outtmpl"] = self.opts.get("outtmpl")
            raise FetchError("stop")

    monkeypatch.setattr(service.yt_dlp, "YoutubeDL",
                        lambda opts=None, **kw: _YDL([], opts, **kw))
    svc = service.YouTubeService(settings)

    with pytest.raises(FetchError):
        svc.download("https://www.bilibili.com/video/BV1GJ411x7h7/")

    assert captured["url"].startswith("https://www.bilibili.com/video/")
    # The output stem is the resolved key, so it must not be the raw URL.
    if captured["outtmpl"]:
        assert "bilibili-BV1GJ411x7h7" in str(captured["outtmpl"])


def test_get_file_accepts_the_key_it_returned(settings):
    """A stored file's key must be usable to fetch/delete it again.

    ``bilibili-BV1GJ411x7h7`` is not a YouTube id nor a URL, so resolving it
    raised "not a YouTube video id or URL" and the delete button never worked
    for any non-YouTube video.
    """
    settings.ensure_dirs()
    vid = "bilibili-BV1GJ411x7h7"
    path = settings.download_dir / f"{vid}.mp4"
    path.write_bytes(b"x" * 32)
    svc = service.YouTubeService(settings)

    assert svc.get_file(vid) == path
    # The original URL keeps working and lands on the same file.
    assert svc.get_file("https://www.bilibili.com/video/BV1GJ411x7h7/") == path


def test_delete_removes_a_non_youtube_file(settings, monkeypatch):
    monkeypatch.setenv("YTF_ALLOW_DELETE", "1")
    settings = get_settings(refresh=True)
    settings.ensure_dirs()
    path = settings.download_dir / "bilibili-BV1GJ411x7h7.mp4"
    path.write_bytes(b"x")
    svc = service.YouTubeService(settings)

    assert svc.delete("bilibili-BV1GJ411x7h7") is True
    assert not path.exists()


def test_delete_endpoint_accepts_a_site_key(settings, monkeypatch):
    monkeypatch.setenv("YTF_ALLOW_DELETE", "1")
    settings = get_settings(refresh=True)
    settings.ensure_dirs()
    path = settings.download_dir / "bilibili-BV1GJ411x7h7.mp4"
    path.write_bytes(b"x")
    closed = object()
    app.dependency_overrides[get_service] = lambda: service.YouTubeService(settings)
    try:
        with TestClient(app) as c:
            r = c.delete("/v1/files/bilibili-BV1GJ411x7h7")
        assert r.status_code == 200, r.text
        assert r.json() == {"deleted": "bilibili-BV1GJ411x7h7"}
        assert not path.exists()
    finally:
        app.dependency_overrides.clear()


# -- HTTP surface ----------------------------------------------------------

class _RecordingService:
    def __init__(self) -> None:
        self.seen: list = []
        self.ids: list = []

    def download_queued(self, video_id):
        return self.download(video_id)

    def download(self, video_id):
        self.seen.append(video_id)
        resolved = resolve_target(video_id)
        return DownloadResult(
            video_id=resolved.key, title="t", path=f"/x/{resolved.key}.mp4",
            filename=f"{resolved.key}.mp4", size_bytes=1, duration_s=None,
            container="mp4", elapsed_s=0.1,
        )

    def download_many(self, ids):
        # Mirrors the real service: raw input in, resolved keys out.
        self.ids.extend(ids)
        return [{"ok": True, "video_id": resolve_target(i).key, "title": "t",
                 "filename": f"{resolve_target(i).key}.mp4", "size_bytes": 1}
                for i in ids]


@pytest.fixture()
def client(settings):
    rec = _RecordingService()
    app.dependency_overrides[get_service] = lambda: rec
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c, rec
    app.dependency_overrides.clear()


def test_download_endpoint_accepts_a_bilibili_url(client):
    c, rec = client
    r = c.post("/v1/download", json={"video_id": "https://www.bilibili.com/video/BV1GJ411x7h7/"})
    assert r.status_code == 200, r.text
    assert r.json()["video_id"] == "bilibili-BV1GJ411x7h7"
    assert rec.seen == ["https://www.bilibili.com/video/BV1GJ411x7h7/"]


def test_batch_endpoint_resolves_mixed_sites(client):
    c, rec = client
    r = c.post("/v1/download/batch", json={"video_ids": [
        YT_ID, "https://tubitv.com/tv-shows/330866/",
    ]})
    assert r.status_code == 200, r.text
    assert rec.ids == [YT_ID, "https://tubitv.com/tv-shows/330866/"]
    assert [i["video_id"] for i in r.json()["results"]] == [YT_ID, "tubi-330866"]


def test_batch_endpoint_rejects_blank_ids(client):
    c, _ = client
    r = c.post("/v1/download/batch", json={"video_ids": ["  "]})
    assert r.status_code == 422
