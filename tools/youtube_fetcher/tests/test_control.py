"""Pause / resume / cancel: the state machine around a running download.

Nothing here touches the network. The yt-dlp call is either short-circuited by
the control flag (``_download_locked`` checks it before extracting) or replaced
by the real progress hook, so the tests stay fast and deterministic.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from youtube_fetcher.service import (  # noqa: E402
    FetchError,
    InterruptedResult,
    YouTubeService,
    _Interrupt,
)
from youtube_fetcher.settings import Settings  # noqa: E402

VID = "abcdefghijk"


@pytest.fixture()
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    service = YouTubeService(Settings())
    yield service
    service.shutdown()


def _pretend_running(svc, vid=VID, status="downloading"):
    """Put the service in the state it has while yt-dlp is fetching bytes."""
    run = svc._begin_run(vid)
    svc._set_progress(vid, status=status, downloaded_bytes=400, total_bytes=1000,
                      percent=40.0, speed=10.0, eta=60)
    return run


def test_pause_without_a_download_is_rejected(svc):
    with pytest.raises(FetchError):
        svc.pause(VID)
    with pytest.raises(FetchError):
        svc.cancel(VID)
    with pytest.raises(FetchError):
        svc.resume(VID)


def test_pause_marks_the_run_and_the_hook_interrupts(svc):
    run = _pretend_running(svc)

    reply = svc.pause(VID)
    assert reply["status"] == "pausing"
    assert svc.get_progress(VID)["status"] == "pausing"
    assert svc._control_kind(VID, run) == "pause"

    hook = svc._interrupt_hook(VID, run)
    with pytest.raises(_Interrupt) as excinfo:
        hook({"status": "downloading"})
    assert excinfo.value.kind == "pause"


def test_control_from_one_attempt_never_leaks_into_the_next(svc):
    old_run = _pretend_running(svc)
    svc.pause(VID)
    # A later attempt gets a fresh run id; the stale flag must not apply.
    assert svc._control_kind(VID, "some-other-run") is None
    hook = svc._interrupt_hook(VID, "some-other-run")
    hook({"status": "downloading"})  # must not raise
    assert svc._control_kind(VID, old_run) == "pause"


def test_pausing_a_queued_job_stops_it_before_any_traffic(svc, tmp_path):
    run = svc._begin_run(VID)
    svc._set_progress(VID, status="queued", downloaded_bytes=0, percent=None)
    svc._controls[VID] = (run, "pause")

    result = svc._download_locked(VID, tmp_path, run)

    assert isinstance(result, InterruptedResult)
    assert result.status == "paused"
    assert svc.get_progress(VID)["status"] == "paused"
    assert not list(tmp_path.glob("*.mp4"))


def test_resume_requeues_the_download(svc, monkeypatch):
    # "paused" means no attempt is running any more, so there is no run id.
    svc._set_progress(VID, status="paused", downloaded_bytes=400, percent=40.0)
    submitted: list[tuple] = []

    class FakePool:
        def submit(self, fn, *args):
            submitted.append((fn, args))

        def shutdown(self, wait=True, cancel_futures=False):
            pass

    monkeypatch.setattr(svc, "_pool", FakePool())

    reply = svc.resume(VID)
    assert reply["status"] == "queued"
    assert svc.get_progress(VID)["status"] == "queued"
    assert submitted and submitted[0][0] == svc._resume_worker
    assert submitted[0][1] == (VID,)


def test_resume_is_refused_while_the_download_is_still_running(svc):
    _pretend_running(svc)  # status "downloading"
    with pytest.raises(FetchError):
        svc.resume(VID)


def test_pause_keeps_the_partial_dir_for_a_later_resume(svc, tmp_path):
    scratch = tmp_path / ".ytf-part-abcdefghijk-deadbeef"
    scratch.mkdir()
    (scratch / "abcdefghijk.f137.mp4.part").write_bytes(b"x" * 512)
    run = _pretend_running(svc)

    result = svc._finish_interrupted(VID, "pause", run, scratch)

    assert result.status == "paused"
    assert result.partial_bytes == 400
    assert svc._partials[VID] == scratch
    assert scratch.is_dir(), "a paused download must keep its bytes"
    assert (scratch / "abcdefghijk.f137.mp4.part").exists()
    assert svc.get_progress(VID)["status"] == "paused"


def test_resume_continues_in_the_same_scratch_dir(svc, tmp_path, monkeypatch):
    """The point of pause: the resumed attempt reuses the bytes on disk."""
    scratch = tmp_path / ".ytf-part-abcdefghijk-deadbeef"
    scratch.mkdir()
    (scratch / "abcdefghijk.f137.mp4.part").write_bytes(b"x" * 512)
    svc._partials[VID] = scratch
    svc._set_progress(VID, status="paused", downloaded_bytes=512, percent=30.0)

    seen: list[dict] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            seen.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            outdir = Path(self.opts["outtmpl"]["default"]).parent
            # A finished yt-dlp leaves no .part files behind.
            for leftover in outdir.rglob("*.part*"):
                leftover.unlink()
            (outdir / f"{VID}.mp4").write_bytes(b"m" * 1024)
            return {"id": VID, "title": "t", "duration": 5, "ext": "mp4"}

    import types

    import youtube_fetcher.service as service_module

    monkeypatch.setattr(service_module, "yt_dlp",
                        types.SimpleNamespace(YoutubeDL=FakeYDL))

    result = svc.download(VID)

    assert result.filename == f"{VID}.mp4"
    assert f"{scratch}" in seen[0]["outtmpl"]["default"], "must resume in place"
    assert (svc.settings.download_dir / f"{VID}.mp4").stat().st_size == 1024
    assert not scratch.exists(), "scratch dir is cleaned up after publishing"
    assert svc.get_progress(VID)["status"] == "done"


def test_cancel_of_a_running_download_marks_it_and_keeps_nothing(svc, tmp_path):
    scratch = tmp_path / ".ytf-part-abcdefghijk-cafe0000"
    scratch.mkdir()
    (scratch / "abcdefghijk.f137.mp4.part").write_bytes(b"x")
    svc._partials[VID] = scratch

    run = _pretend_running(svc)
    svc._controls[VID] = (run, "cancel")

    result = svc._download_locked(VID, tmp_path, run)

    assert result.status == "cancelled"
    assert svc.get_progress(VID)["status"] == "cancelled"
    assert not scratch.exists()
    assert VID not in svc._partials


def test_cancel_of_a_paused_download_drops_the_partial_dir(svc, tmp_path):
    scratch = tmp_path / ".ytf-part-abcdefghijk-12345678"
    scratch.mkdir()
    (scratch / "abcdefghijk.f137.mp4.part").write_bytes(b"x")
    svc._partials[VID] = scratch
    svc._set_progress(VID, status="paused", downloaded_bytes=512, percent=30.0)

    reply = svc.cancel(VID)

    assert reply["status"] == "cancelled"
    assert not scratch.exists()
    assert svc.get_progress(VID)["status"] == "cancelled"


def test_cancel_is_idempotent_and_pause_is_not(svc):
    _pretend_running(svc)
    svc._controls[VID] = (svc._current_run(VID), "cancel")
    svc._set_progress(VID, status="cancelled")
    assert svc.cancel(VID)["status"] == "cancelled"  # no exception

    svc._set_progress(VID, status="paused")
    assert svc.pause(VID)["status"] == "paused"  # already paused, no exception


def test_stale_partials_are_swept_on_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    leftover = tmp_path / "downloads" / ".ytf-part-abcdefghijk-00000000"
    leftover.mkdir(parents=True)
    (leftover / "x.part").write_bytes(b"junk")
    legacy = tmp_path / "downloads" / ".ytf-80obzsv2"   # older release prefix
    legacy.mkdir(parents=True)
    (legacy / "y.mp4.part").write_bytes(b"junk")
    keep = tmp_path / "downloads" / "abcdefghijk.mp4"
    keep.write_bytes(b"real download")

    service = YouTubeService(Settings())
    try:
        assert not leftover.exists()
        assert not legacy.exists()
        assert keep.exists(), "finished downloads must survive the sweep"
    finally:
        service.shutdown()


def test_library_files_are_not_listed_while_a_download_is_in_flight(svc, tmp_path):
    scratch = svc.settings.download_dir / ".ytf-part-abcdefghijk-99999999"
    scratch.mkdir(parents=True)
    (scratch / "abcdefghijk.f137.mp4.part").write_bytes(b"x")
    assert svc.list_downloads() == []


def test_interrupt_is_deliberately_not_a_download_error():
    """Regression guard.

    DownloadError tells yt-dlp "this format failed, try the next one", so an
    aborted download used to carry on and publish a truncated MP4. The abort
    exception must stay outside that hierarchy.
    """
    from yt_dlp.utils import DownloadError

    assert not issubclass(_Interrupt, DownloadError)
    assert not issubclass(_Interrupt, Exception.__mro__[1] and DownloadError)


def test_a_leftover_part_file_blocks_publishing(svc, tmp_path, monkeypatch):
    """If a stream did not finish, the MP4 must not be published as a success."""
    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            outdir = Path(self.opts["outtmpl"]["default"]).parent
            (outdir / f"{VID}.mp4").write_bytes(b"m" * 1024)
            (outdir / f"{VID}.mp4.part").write_bytes(b"x" * 64)   # still in flight
            return {"id": VID, "title": "t", "duration": 5, "ext": "mp4"}

    import types

    import youtube_fetcher.service as service_module

    monkeypatch.setattr(service_module, "yt_dlp",
                        types.SimpleNamespace(YoutubeDL=FakeYDL))

    with pytest.raises(FetchError, match="before every stream finished"):
        svc.download(VID)

    assert not (svc.settings.download_dir / f"{VID}.mp4").exists()
    assert svc.get_progress(VID)["status"] == "error"


def test_a_new_attempt_does_not_inherit_the_old_status(svc, monkeypatch):
    """A stale "cancelled" would stop the UI's poller before the new run starts."""
    seen: dict = {}

    def fake_locked(vid, target, run, url=None):
        seen["status"] = (svc.get_progress(vid) or {}).get("status")
        raise FetchError("stop here")

    monkeypatch.setattr(svc, "_download_locked", fake_locked)
    svc._set_progress(VID, status="cancelled", downloaded_bytes=100, percent=10.0)

    with pytest.raises(FetchError):
        svc.download(VID)

    assert seen["status"] == "queued"
