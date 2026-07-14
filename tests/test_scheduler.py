"""
Tests for ``scheduler.py``.

The scheduler is never started in these tests. We inspect the built
job graph directly via APScheduler's public ``get_jobs()`` API.
"""

from __future__ import annotations

import pytest

import scheduler


def _noop() -> None:  # pragma: no cover - just a placeholder callable
    return None


# ---------------------------------------------------------------------------
# parse_time
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, expected",
    [
        ("09:00", (9, 0)),
        ("00:00", (0, 0)),
        ("23:59", (23, 59)),
        ("7:05", (7, 5)),
    ],
)
def test_parse_time_accepts_valid_hh_mm(value: str, expected: tuple) -> None:
    assert scheduler.parse_time(value, "TEST_TIME") == expected


def test_parse_time_rejects_invalid_hour() -> None:
    with pytest.raises(ValueError, match="TEST_TIME"):
        scheduler.parse_time("24:00", "TEST_TIME")


def test_parse_time_rejects_invalid_minute() -> None:
    with pytest.raises(ValueError, match="TEST_TIME"):
        scheduler.parse_time("09:60", "TEST_TIME")


@pytest.mark.parametrize("value", ["", "not-a-time", "9-00", "abc:def"])
def test_parse_time_rejects_malformed_input(value: str) -> None:
    with pytest.raises(ValueError, match="TEST_TIME"):
        scheduler.parse_time(value, "TEST_TIME")


# ---------------------------------------------------------------------------
# scheduler_enabled
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes", "on", "  On  "])
def test_scheduler_enabled_recognizes_truthy(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ENABLE_SCHEDULER", value)
    assert scheduler.scheduler_enabled() is True


@pytest.mark.parametrize("value", ["false", "0", "no", "off", "", "maybe"])
def test_scheduler_enabled_recognizes_falsy(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ENABLE_SCHEDULER", value)
    assert scheduler.scheduler_enabled() is False


def test_scheduler_enabled_defaults_to_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ENABLE_SCHEDULER", raising=False)
    assert scheduler.scheduler_enabled() is False


# ---------------------------------------------------------------------------
# create_scheduler
# ---------------------------------------------------------------------------


EXPECTED_JOB_IDS = {
    "daily-standup-start",
    "daily-standup-followup",
    "daily-standup-digest",
}


def test_create_scheduler_registers_three_weekday_jobs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STANDUP_TIME", "09:00")
    monkeypatch.setenv("FOLLOWUP_TIME", "09:45")
    monkeypatch.setenv("DIGEST_TIME", "10:15")
    monkeypatch.setenv("SCHEDULE_TIMEZONE", "America/Los_Angeles")

    sched = scheduler.create_scheduler(_noop, _noop, _noop)

    jobs = sched.get_jobs()
    assert {job.id for job in jobs} == EXPECTED_JOB_IDS

    for job in jobs:
        fields = {f.name: str(f) for f in job.trigger.fields}
        assert fields["day_of_week"] == "mon-fri"

    assert sched.running is False


def test_create_scheduler_uses_configured_hours_and_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STANDUP_TIME", "08:30")
    monkeypatch.setenv("FOLLOWUP_TIME", "09:15")
    monkeypatch.setenv("DIGEST_TIME", "10:45")
    monkeypatch.setenv("SCHEDULE_TIMEZONE", "UTC")

    sched = scheduler.create_scheduler(_noop, _noop, _noop)

    by_id = {job.id: job for job in sched.get_jobs()}

    def _hm(job) -> tuple[str, str]:
        fields = {f.name: str(f) for f in job.trigger.fields}
        return fields["hour"], fields["minute"]

    assert _hm(by_id["daily-standup-start"]) == ("8", "30")
    assert _hm(by_id["daily-standup-followup"]) == ("9", "15")
    assert _hm(by_id["daily-standup-digest"]) == ("10", "45")


def test_create_scheduler_raises_on_bad_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STANDUP_TIME", "99:99")
    monkeypatch.setenv("FOLLOWUP_TIME", "09:45")
    monkeypatch.setenv("DIGEST_TIME", "10:15")

    with pytest.raises(ValueError, match="STANDUP_TIME"):
        scheduler.create_scheduler(_noop, _noop, _noop)
