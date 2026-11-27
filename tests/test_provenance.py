"""The delivery audit must catch fabricated ids — and stay quiet otherwise.

Context: a real session delivered a CSV of 20 job links where only 5 matched the
scrape it claimed to be based on.  Every existing gate passed, because the
project's own tests were green and nothing compared the deliverable with the
data the session had actually seen.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from agent.provenance import audit_deliverables, format_audit_caveat

REAL_IDS = [f"01234567890123456789{i}" for i in range(5)]
FAKE_IDS = [f"09876543210987654321{i}" for i in range(2)]


def _event(kind: str, content: str) -> SimpleNamespace:
    return SimpleNamespace(type=kind, content=content)


def _url(job_id: str) -> str:
    return f"https://www.upwork.com/jobs/~{job_id}/"


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_flags_ids_absent_from_every_source(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    _write(raw, json.dumps([{"url": _url(i)} for i in REAL_IDS]))

    out = tmp_path / "jobs.csv"
    rows = ["title,url"] + [
        f"job {n},{_url(job_id)}" for n, job_id in enumerate(REAL_IDS + FAKE_IDS)
    ]
    _write(out, "\n".join(rows))

    mem = SimpleNamespace(
        events=[_event("tool_result", "fetched 5 listings")],
        files_changed={"raw.json", "jobs.csv"},
    )

    report = audit_deliverables(mem, tmp_path)

    assert report.checked_files == ["jobs.csv"]
    assert report.total == len(REAL_IDS) + len(FAKE_IDS)
    assert report.traced == len(REAL_IDS)
    assert report.missing == len(FAKE_IDS)
    assert report.worth_reporting
    caveat = format_audit_caveat(report)
    assert "来源核对未通过" in caveat
    assert FAKE_IDS[0] in caveat


def test_silent_when_every_id_is_traceable(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    _write(raw, json.dumps([{"url": _url(i)} for i in REAL_IDS]))

    out = tmp_path / "jobs.csv"
    _write(out, "\n".join([f"job {n},{_url(i)}" for n, i in enumerate(REAL_IDS)]))

    mem = SimpleNamespace(
        events=[],
        files_changed={"raw.json", "jobs.csv"},
    )

    report = audit_deliverables(mem, tmp_path)

    assert report.missing == 0
    assert not report.worth_reporting
    assert format_audit_caveat(report) == ""


def test_silent_without_any_retrieved_data(tmp_path: Path) -> None:
    """A writing task citing links is not a fabrication; nothing to compare to."""
    out = tmp_path / "notes.md"
    _write(out, "\n".join(f"- see {_url(i)}" for i in FAKE_IDS))

    mem = SimpleNamespace(events=[], files_changed={"notes.md"})

    assert not audit_deliverables(mem, tmp_path).worth_reporting


def test_silent_for_small_deliverables(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    _write(raw, json.dumps([{"url": _url(i)} for i in REAL_IDS]))

    out = tmp_path / "notes.md"
    _write(out, f"- only one link: {_url(FAKE_IDS[0])}")

    mem = SimpleNamespace(events=[], files_changed={"raw.json", "notes.md"})

    assert not audit_deliverables(mem, tmp_path).worth_reporting


def test_missing_files_do_not_crash(tmp_path: Path) -> None:
    mem = SimpleNamespace(events=[], files_changed={"nope.csv"})
    assert not audit_deliverables(mem, tmp_path).worth_reporting


def test_fabricated_soft_fields_are_flagged(tmp_path: Path) -> None:
    """Soft values (budget, posted time) absent from the source must surface."""
    source = [
        {"title": f"Real Job {i}", "budget": f"Hourly: ${i}0.00-${i}5.00",
         "posted": "2 hours ago", "id": str(10**21 + i)}
        for i in range(3)
    ]
    _write(tmp_path / "source.json", json.dumps(source, ensure_ascii=False))

    rows = ["title,budget,posted"]
    rows += [f'"Real Job {i}",Hourly: ${i}0.00-${i}5.00,2 hours ago' for i in range(3)]
    rows += [f'"Fake Job {i}",Hourly: $9{i}.00-$9{i}.50,5 minutes ago' for i in range(8)]
    target = tmp_path / "jobs.csv"
    _write(target, "\n".join(rows))

    mem = SimpleNamespace(
        events=[_event("tool_result", json.dumps(source))],
        messages=[],
        files_changed={"source.json", "jobs.csv"},
    )
    report = audit_deliverables(mem, tmp_path)
    assert report.field_total >= 20
    assert report.field_worth_reporting
    assert "Fake Job" in report.field_samples[0]
    assert "字段级核对" in format_audit_caveat(report)


def test_user_supplied_values_are_not_flagged(tmp_path: Path) -> None:
    """Values the user dictated in messages are legitimate sources."""
    rows = ["title,budget"]
    rows += [f'"Job {i}",Hourly: $6{i}.00-$6{i}.50' for i in range(12)]
    target = tmp_path / "jobs.csv"
    _write(target, "\n".join(rows))

    mem = SimpleNamespace(
        events=[_event("tool_result", "wrote 12 rows")],
        # The user dictated these values; the file matches them exactly.
        messages=[{"role": "user", "content": "\n".join(rows)}],
        files_changed={"jobs.csv"},
    )
    report = audit_deliverables(mem, tmp_path)
    assert not report.field_worth_reporting
