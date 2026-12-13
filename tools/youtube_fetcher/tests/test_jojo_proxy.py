"""The JoJo download scripts must route through YTF_PROXY.

Tubi is US-only, and on this yt-dlp build HTTP(S)_PROXY is ignored, so the
proxy has to be handed to yt-dlp explicitly. Without it every episode fails
with "not available in your area" and nothing points at the proxy.

No network calls: the modules are imported and their options are inspected.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ["fetch_jojo.py", "tubi_jojo.py"]
PROXY = "http://127.0.0.1:7897"


def _load(name: str):
    path = ROOT / name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("script", SCRIPTS)
def test_proxy_is_passed_to_ytdlp(script, monkeypatch):
    monkeypatch.setenv("YTF_PROXY", PROXY)
    assert _load(script).make_opts()["proxy"] == PROXY


@pytest.mark.parametrize("script", SCRIPTS)
def test_no_proxy_when_unset(script, monkeypatch):
    monkeypatch.delenv("YTF_PROXY", raising=False)
    assert "proxy" not in _load(script).make_opts()


@pytest.mark.parametrize("script", SCRIPTS)
def test_blank_proxy_is_ignored(script, monkeypatch):
    # `set YTF_PROXY=` leaves an empty variable behind; that is not a proxy.
    monkeypatch.setenv("YTF_PROXY", "   ")
    assert "proxy" not in _load(script).make_opts()


def test_tubi_listing_uses_proxy(monkeypatch):
    monkeypatch.setenv("YTF_PROXY", PROXY)
    seen = {}

    class FakeYoutubeDL:
        def __init__(self, opts):
            seen.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            return {"entries": [{"season_number": 1, "episode_number": 1,
                                 "id": "330866", "title": "Ep1"}]}

    module = _load("tubi_jojo.py")
    monkeypatch.setattr(module.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    module.list_episodes()
    assert seen["proxy"] == PROXY
