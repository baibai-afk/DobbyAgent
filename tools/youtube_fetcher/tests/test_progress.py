"""The progress bar must never move backwards.

yt-dlp reports one file at a time. A YouTube download that needs a merge is
two files (video stream, then audio stream), so naively mirroring
``downloaded_bytes / total_bytes`` gives: video 0→100%, then audio 0→100%
again — the bar falls back to zero halfway through. YouTube's early
``total_bytes_estimate`` (about 1 KiB) adds a second false 100% at the start.

These tests drive the real progress hook with synthetic events and assert the
percentage only ever grows, plus that the numbers stay sensible.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from youtube_fetcher.service import YouTubeService  # noqa: E402
from youtube_fetcher.settings import Settings  # noqa: E402

VID = "abcdefghijk"
VIDEO = {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "duration": 60}
AUDIO = {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "duration": 60}
PROGRESSIVE = {"format_id": "18", "vcodec": "avc1.42001E", "acodec": "mp4a.40.2", "duration": 33}


@pytest.fixture()
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("YTF_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    s = YouTubeService(Settings())
    yield s
    s.shutdown()


def _events(svc):
    hook = svc._progress_hook(VID)

    def emit(**kw):
        hook(kw)
        return svc.get_progress(VID)

    return emit


def test_merged_download_percentage_is_monotonic(svc):
    emit = _events(svc)
    video_total, audio_total = 10_000_000, 1_000_000
    seen = []

    # YouTube often announces ~1 KiB as the "estimate" before the real size.
    seen.append(emit(status="downloading", downloaded_bytes=1024,
                     total_bytes_estimate=1024, filename="v.f137.mp4", info_dict=VIDEO))
    for frac in (0.05, 0.3, 0.6, 0.99):
        seen.append(emit(status="downloading", downloaded_bytes=int(video_total * frac),
                         total_bytes=video_total, filename="v.f137.mp4", info_dict=VIDEO))
    seen.append(emit(status="finished", downloaded_bytes=video_total, total_bytes=video_total,
                     filename="v.f137.mp4", info_dict=VIDEO))
    # Audio starts: no total for the first chunk, then the real one.
    seen.append(emit(status="downloading", downloaded_bytes=0, total_bytes=None,
                     filename="a.f140.m4a", info_dict=AUDIO))
    for frac in (0.02, 0.5, 1.0):
        seen.append(emit(status="downloading", downloaded_bytes=int(audio_total * frac),
                         total_bytes=audio_total, filename="a.f140.m4a", info_dict=AUDIO))

    pcts = [s["percent"] for s in seen if s["percent"] is not None]
    assert pcts == sorted(pcts), f"progress went backwards: {pcts}"
    # The 1 KiB estimate must not be mistaken for a finished download.
    assert seen[0]["percent"] is None
    assert seen[1]["percent"] < 5
    # Video alone must not reach the ceiling: the audio file is still to come.
    assert seen[4]["percent"] < 96
    assert seen[-1]["percent"] > 99


def test_progressive_download_reports_plain_ratio(svc):
    emit = _events(svc)
    total = 5_000_000
    first = emit(status="downloading", downloaded_bytes=1024, total_bytes_estimate=1024,
                 filename="p.mp4", info_dict=PROGRESSIVE)
    assert first["percent"] is None, "an estimate that equals the bytes so far is not progress"
    assert first["files_total"] == 1

    half = emit(status="downloading", downloaded_bytes=total // 2, total_bytes=total,
                filename="p.mp4", info_dict=PROGRESSIVE)
    assert half["percent"] == pytest.approx(50.0, abs=0.2)
    assert half["downloaded_bytes"] == total // 2
    assert half["total_bytes"] == total


def test_retry_does_not_rewind_the_bar(svc):
    emit = _events(svc)
    total = 5_000_000
    before = emit(status="downloading", downloaded_bytes=4_000_000, total_bytes=total,
                  filename="p.mp4", info_dict=PROGRESSIVE)
    after = emit(status="downloading", downloaded_bytes=0, total_bytes=total,
                 filename="p.mp4", info_dict=PROGRESSIVE)
    assert after["percent"] == before["percent"] == pytest.approx(80.0, abs=0.2)
    assert after["downloaded_bytes"] == 0, "the byte counter itself may reset"


def test_swinging_estimate_does_not_rewind(svc):
    """DASH downloads only have total_bytes_estimate, and it oscillates.

    Real capture from a 5.6 MB video: the estimate went 1.8 MB → 5.0 MB →
    8.5 MB → 5.5 MB, so ``downloaded / estimate`` alone gives 29% → 46% → 58%
    → 46%. The bar must keep climbing through that.
    """
    emit = _events(svc)
    events = [
        (1024, 1024), (31744, 107_520), (523_264, 1_827_840), (1_156_472, 4_044_068),
        (1_678_712, 4_957_988), (2_097_392, 4_889_136), (2_942_952, 6_107_696),
        (3_070_000, 5_263_062), (3_908_896, 8_530_970), (4_170_016, 5_654_521),
        (5_016_216, 8_572_950), (5_277_336, 6_003_974), (5_586_128, 5_586_128),
    ]
    seen = [emit(status="downloading", downloaded_bytes=dl, total_bytes_estimate=est,
                 fragment_index=i, fragment_count=7, filename="v.mp4", info_dict=PROGRESSIVE)
            for i, (dl, est) in enumerate(events)]

    pcts = [s["percent"] for s in seen if s["percent"] is not None]
    assert pcts == sorted(pcts), f"progress went backwards: {pcts}"
    assert seen[0]["percent"] is None, "1 KiB of estimate is not progress"
    assert pcts[0] < 40, "the bar must not start near the end"
    assert pcts[-1] < 100, "the estimate is not proof of completion"
    assert pcts[-1] > 80, f"the bar should be near the end, not stuck: {pcts[-1]}"
    assert len(pcts) >= 8, "the bar must keep moving, not freeze"


def test_finished_file_without_any_size_is_counted_as_complete(svc):
    emit = _events(svc)
    hook_out = emit(status="downloading", downloaded_bytes=1_000_000,
                    total_bytes_estimate=2_000_000, filename="v.mp4", info_dict=PROGRESSIVE)
    assert hook_out["percent"] is not None
    end = emit(status="finished", downloaded_bytes=1_500_000, total_bytes=None,
               filename="v.mp4", info_dict=PROGRESSIVE)
    assert end["status"] == "finished"



def test_finishing_one_file_is_not_reported_as_finished(svc):
    emit = _events(svc)
    total = 10_000_000
    emit(status="downloading", downloaded_bytes=total, total_bytes=total,
         filename="v.f137.mp4", info_dict=VIDEO)
    mid = emit(status="finished", downloaded_bytes=total, total_bytes=total,
               filename="v.f137.mp4", info_dict=VIDEO)
    assert mid["status"] == "downloading", "audio is still to come"
    assert (mid["files_done"], mid["files_total"]) == (1, 2)

    audio = 1_000_000
    emit(status="downloading", downloaded_bytes=audio, total_bytes=audio,
         filename="a.f140.m4a", info_dict=AUDIO)
    end = emit(status="finished", downloaded_bytes=audio, total_bytes=audio,
               filename="a.f140.m4a", info_dict=AUDIO)
    assert end["status"] == "finished"
    assert (end["files_done"], end["files_total"]) == (2, 2)
