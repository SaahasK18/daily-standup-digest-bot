"""
Local synthetic test harness for the Daily Standup Digest scheduler.

WARNING: This file is for LOCAL SYNTHETIC TESTING ONLY.

- It uses the real Slack app, database, and OpenRouter client, but
  drives them on a compressed timeline so a developer can verify the
  standup -> follow-up -> digest flow in about 90 seconds without
  waiting for the real weekday cron schedule.
- Only run this against a synthetic/test Slack workspace and the
  bundled sample data. Do NOT run against real users or a production
  channel.
- No production cron settings are modified.
- Never prints Slack tokens, API keys, or raw standup message
  contents.
"""

import time

from app import (
    post_digest,
    send_followups,
    start_standup,
)
from db import init_db
from scheduler import create_interval_test_scheduler


TEST_RUNTIME_SECONDS = 90


def main() -> None:
    """
    Boot the interval test scheduler and keep the process alive long
    enough for the three staged jobs to fire.
    """
    init_db()

    scheduler = create_interval_test_scheduler(
        start_standup,
        send_followups,
        post_digest,
    )
    scheduler.start()

    print("🧪 Local synthetic test schedule started.")
    print("   Standup starts in ~15 seconds.")
    print("   Follow-up runs in ~45 seconds.")
    print("   Digest posts in ~75 seconds.")
    print(f"   Process will exit after ~{TEST_RUNTIME_SECONDS} seconds.")

    try:
        time.sleep(TEST_RUNTIME_SECONDS)
    except KeyboardInterrupt:
        print("🧪 Interrupted; shutting down scheduler.")
    finally:
        scheduler.shutdown(wait=False)
        print("🧪 Test scheduler shut down cleanly.")


if __name__ == "__main__":
    main()
