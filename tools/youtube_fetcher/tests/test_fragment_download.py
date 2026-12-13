"""HLS/DASH fragment downloads must not crawl.

Tubi ships an episode as ~300+ short fragments. Fetching them one at a time,
with the politeness delay applied per fragment, made a download look hung:
0.27 fragments/s, a 9 minute ETA for a 58 MiB episode. These tests pin the
options that fixed it (``concurrent_fragments``, ``keep_fragments``).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from youtube_fetcher.options import download_options  # noqa: E402
from youtube_fetcher.settings import get_settings  # noqa: E402


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    return get_settings(refresh=True)


def test_fragments_download_in_parallel(settings):
    opts = download_options(settings, str(settings.download_dir))
    assert opts["concurrent_fragments"] == 8
    assert opts["concurrent_fragments"] > 1


def test_concurrent_fragments_is_env_tunable(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setenv("YTF_CONCURRENT_FRAGMENTS", "16")
    opts = download_options(get_settings(refresh=True), str(tmp_path))
    assert opts["concurrent_fragments"] == 16


def test_partial_fragments_survive_a_killed_download(settings):
    """A timeout/kill must resume, not restart from zero."""
    opts = download_options(settings, str(settings.download_dir))
    assert opts["keep_fragments"] is True
    assert opts["continuedl"] is True


def test_politeness_delay_does_not_apply_per_fragment(settings):
    opts = download_options(settings, str(settings.download_dir))
    # sleep_interval_requests is retained for whole-video requests, but the
    # per-fragment interval must stay at zero (0.75 s x 433 fragments = 5 min).
    assert opts["sleep_interval"] == 0
