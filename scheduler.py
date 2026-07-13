"""
APScheduler wiring for the Daily Standup Digest Bot.

This module is intentionally independent of Slack, the database, and
the LLM. It only knows how to build cron / interval schedules that
invoke callables the application supplies.
"""

import os
from datetime import datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from dotenv import load_dotenv


load_dotenv()

DEFAULT_STANDUP_TIME = "09:00"
DEFAULT_FOLLOWUP_TIME = "09:45"
DEFAULT_DIGEST_TIME = "10:15"
DEFAULT_TIMEZONE = "America/Los_Angeles"

MISFIRE_GRACE_SECONDS = 300

_TRUTHY = {"true", "1", "yes", "on"}


def parse_time(value: str, variable_name: str) -> tuple[int, int]:
    """
    Parse an ``HH:MM`` 24-hour string into ``(hour, minute)``.

    Raises ``ValueError`` with a clear message when the input is not a
    valid time or the environment variable is empty.
    """
    if not value or ":" not in value:
        raise ValueError(
            f"{variable_name} must be in HH:MM 24-hour format "
            f"(got: {value!r})"
        )

    hour_str, _, minute_str = value.partition(":")

    try:
        hour = int(hour_str)
        minute = int(minute_str)
    except ValueError as error:
        raise ValueError(
            f"{variable_name} must contain integer hour and minute "
            f"(got: {value!r})"
        ) from error

    if not 0 <= hour <= 23:
        raise ValueError(
            f"{variable_name} hour must be between 0 and 23 "
            f"(got: {hour})"
        )

    if not 0 <= minute <= 59:
        raise ValueError(
            f"{variable_name} minute must be between 0 and 59 "
            f"(got: {minute})"
        )

    return hour, minute


def scheduler_enabled() -> bool:
    """
    Return True when ``ENABLE_SCHEDULER`` is set to a truthy value.
    Defaults to disabled.
    """
    raw = os.getenv("ENABLE_SCHEDULER", "").strip().lower()
    return raw in _TRUTHY


def get_schedule_config() -> dict:
    """
    Return the configured schedule times and timezone. Useful for
    status commands and startup logging. Never returns secrets.
    """
    return {
        "standup_time": os.getenv("STANDUP_TIME", DEFAULT_STANDUP_TIME),
        "followup_time": os.getenv("FOLLOWUP_TIME", DEFAULT_FOLLOWUP_TIME),
        "digest_time": os.getenv("DIGEST_TIME", DEFAULT_DIGEST_TIME),
        "timezone": os.getenv("SCHEDULE_TIMEZONE", DEFAULT_TIMEZONE),
    }


def create_scheduler(
    start_standup_job: Callable[[], None],
    followup_job: Callable[[], None],
    digest_job: Callable[[], None],
) -> BackgroundScheduler:
    """
    Build a weekday cron scheduler that invokes the three provided
    callables. The scheduler is returned unstarted; the caller is
    responsible for ``start()`` and ``shutdown()``.
    """
    config = get_schedule_config()

    standup_hour, standup_minute = parse_time(
        config["standup_time"], "STANDUP_TIME"
    )
    followup_hour, followup_minute = parse_time(
        config["followup_time"], "FOLLOWUP_TIME"
    )
    digest_hour, digest_minute = parse_time(
        config["digest_time"], "DIGEST_TIME"
    )

    tz = ZoneInfo(config["timezone"])
    scheduler = BackgroundScheduler(timezone=tz)

    scheduler.add_job(
        start_standup_job,
        trigger=CronTrigger(
            day_of_week="mon-fri",
            hour=standup_hour,
            minute=standup_minute,
            timezone=tz,
        ),
        id="daily-standup-start",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
    )

    scheduler.add_job(
        followup_job,
        trigger=CronTrigger(
            day_of_week="mon-fri",
            hour=followup_hour,
            minute=followup_minute,
            timezone=tz,
        ),
        id="daily-standup-followup",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
    )

    scheduler.add_job(
        digest_job,
        trigger=CronTrigger(
            day_of_week="mon-fri",
            hour=digest_hour,
            minute=digest_minute,
            timezone=tz,
        ),
        id="daily-standup-digest",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
    )

    return scheduler


def create_interval_test_scheduler(
    start_standup_job: Callable[[], None],
    followup_job: Callable[[], None],
    digest_job: Callable[[], None],
) -> BackgroundScheduler:
    """
    Local-only fast test scheduler.

    Fires each job once, shortly after startup, using one-shot date
    triggers so it never affects the production cron schedule. Not
    invoked automatically; call it from a manual test script.
    """
    tz = ZoneInfo(get_schedule_config()["timezone"])
    scheduler = BackgroundScheduler(timezone=tz)

    now = datetime.now(tz)

    scheduler.add_job(
        start_standup_job,
        trigger=DateTrigger(run_date=now + timedelta(seconds=15)),
        id="test-standup-start",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
    )

    scheduler.add_job(
        followup_job,
        trigger=DateTrigger(run_date=now + timedelta(seconds=45)),
        id="test-standup-followup",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
    )

    scheduler.add_job(
        digest_job,
        trigger=DateTrigger(run_date=now + timedelta(seconds=75)),
        id="test-standup-digest",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
    )

    return scheduler
