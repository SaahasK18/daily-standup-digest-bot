import os

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from db import (
    add_member,
    get_nonresponders,
    get_or_create_today_run,
    init_db,
    mark_followup_sent,
    reset_today_standup,
    save_response,
)
from scheduler import (
    create_scheduler,
    get_schedule_config,
    scheduler_enabled,
)
from standup_service import (
    create_standup_run,
    create_today_digest,
    get_team_members,
)


load_dotenv()

bot_token = os.getenv("SLACK_BOT_TOKEN")
app_token = os.getenv("SLACK_APP_TOKEN")
team_channel_id = os.getenv("TEAM_CHANNEL_ID")

if not bot_token:
    raise RuntimeError("SLACK_BOT_TOKEN is missing from .env")

if not app_token:
    raise RuntimeError("SLACK_APP_TOKEN is missing from .env")


app = App(token=bot_token)


@app.command("/join-standup")
def handle_join_standup(ack, command, respond):
    """
    Add the person who ran the command to the test standup team.
    """
    ack()

    slack_user_id = command["user_id"]
    display_name = command.get("user_name", "Test User")

    add_member(slack_user_id, display_name)

    respond(
        f"✅ {display_name} was added to the test standup team."
    )


def start_standup() -> dict:
    """
    Create today's standup run (via the shared service) and DM every
    active test member.

    Returns a dictionary with the number of successful DMs, any failed
    member names, and optional error information. Safe to call both
    from Slack command handlers and from the scheduler.
    """
    run_info = create_standup_run()
    members = get_team_members()["members"]

    if not members:
        return {
            "sent": 0,
            "failed": [],
            "error": "no_members",
            "run_id": run_info.get("run_id"),
        }

    successful_messages = 0
    failed_messages: list[str] = []

    for member in members:
        slack_user_id = member["slack_user_id"]
        name = member["name"]
        try:
            dm_result = app.client.conversations_open(
                users=[slack_user_id]
            )

            dm_channel_id = dm_result["channel"]["id"]

            app.client.chat_postMessage(
                channel=dm_channel_id,
                text=(
                    f"Good morning, {name}! 👋\n\n"
                    "Please reply with your test standup update:\n"
                    "1. What did you work on yesterday?\n"
                    "2. What are you working on today?\n"
                    "3. Do you have any blockers?"
                ),
            )

            successful_messages += 1

        except Exception as error:
            print(
                f"Could not message {name} "
                f"({slack_user_id}): {error}"
            )
            failed_messages.append(name)

    return {
        "sent": successful_messages,
        "failed": failed_messages,
        "error": None,
        "run_id": run_info.get("run_id"),
    }


@app.command("/start-standup")
def handle_start_standup(ack, respond):
    """
    Slash-command wrapper around ``start_standup``.
    """
    ack()

    result = start_standup()

    if result.get("error") == "no_members":
        respond(
            "No test members are registered yet. "
            "Run `/join-standup` first."
        )
        return

    response_text = (
        f"✅ Started today's test standup and sent "
        f"{result['sent']} DM(s)."
    )

    if result["failed"]:
        response_text += (
            "\n⚠️ Could not message: "
            + ", ".join(result["failed"])
        )

    respond(response_text)


@app.event("message")
def handle_dm_reply(event, say):
    """
    Capture direct message replies as standup responses.
    """
    if event.get("channel_type") != "im":
        return

    if event.get("bot_id"):
        return

    if event.get("subtype"):
        return

    slack_user_id = event.get("user")
    raw_text = event.get("text", "").strip()

    if not slack_user_id or not raw_text:
        return

    run_id = get_or_create_today_run()
    save_response(run_id, slack_user_id, raw_text)

    say("✅ Thanks! Your test standup update was saved.")

    print(f"Saved standup reply from {slack_user_id} for run {run_id}.")


def send_followups():
    """
    Send a single follow-up DM to every active team member who has not
    yet replied to today's standup and has not already been reminded.

    Returns a dict with the number of reminders sent and the names of
    any members we failed to message.
    """
    print("[debug][followups] send_followups() invoked")

    run_id = get_or_create_today_run()
    print(f"[debug][followups] today's run_id={run_id}")

    nonresponders = get_nonresponders(run_id)
    print(
        f"[debug][followups] nonresponders count={len(nonresponders)} "
        f"payload={nonresponders}"
    )

    sent_count = 0
    failed_names = []

    for slack_user_id, name in nonresponders:
        print(
            f"[debug][followups] attempting conversations_open for "
            f"user={slack_user_id} name={name}"
        )
        try:
            dm_result = app.client.conversations_open(
                users=[slack_user_id]
            )
            dm_channel_id = dm_result["channel"]["id"]
            print(
                f"[debug][followups] conversations_open ok for "
                f"user={slack_user_id} channel={dm_channel_id}"
            )

            app.client.chat_postMessage(
                channel=dm_channel_id,
                text=(
                    f"Quick reminder, {name} 👋 "
                    "Please send your test standup update "
                    "when you get a chance."
                ),
            )
            print(
                f"[debug][followups] chat_postMessage ok for "
                f"user={slack_user_id}"
            )

            mark_followup_sent(run_id, slack_user_id)
            sent_count += 1
            print(
                f"[debug][followups] mark_followup_sent ok for "
                f"user={slack_user_id} (running sent_count={sent_count})"
            )

        except Exception as error:
            print(
                f"[debug][followups] EXCEPTION for user={slack_user_id} "
                f"name={name} type={type(error).__name__} message={error!r}"
            )
            failed_names.append(name)

    print(
        f"[debug][followups] send_followups done: "
        f"sent={sent_count} failed={len(failed_names)} "
        f"failed_names={failed_names}"
    )
    return {"sent": sent_count, "failed": failed_names}


@app.command("/send-standup-followups")
def handle_send_standup_followups(ack, respond):
    """
    Send one follow-up reminder to every nonresponder for today's run.
    """
    ack()

    result = send_followups()

    response_text = (
        f"✅ Sent {result['sent']} follow-up reminder(s)."
    )

    if result["failed"]:
        response_text += (
            "\n⚠️ Could not message: "
            + ", ".join(result["failed"])
        )

    respond(response_text)


def post_digest() -> dict:
    """
    Build today's AI-assisted standup digest via the shared service
    and post it to the configured team channel.

    Returns a dictionary describing whether the post succeeded, which
    channel it went to, and any error message. All Slack and model
    errors are caught so the bot process does not crash.
    """
    if not team_channel_id:
        return {
            "ok": False,
            "channel": None,
            "error": "TEAM_CHANNEL_ID is not configured.",
        }

    try:
        digest_result = create_today_digest()
        if not digest_result["ok"]:
            return {
                "ok": False,
                "channel": team_channel_id,
                "error": digest_result.get("error", "digest_failed"),
            }

        app.client.chat_postMessage(
            channel=team_channel_id,
            text=digest_result["digest"],
        )

        return {
            "ok": True,
            "channel": team_channel_id,
            "error": None,
        }

    except Exception as error:
        print(f"post_digest failed: {error}")
        return {
            "ok": False,
            "channel": team_channel_id,
            "error": str(error),
        }


@app.command("/post-standup-digest")
def handle_post_standup_digest(ack, respond):
    """
    Build and post today's standup digest to the team channel.
    """
    ack()

    result = post_digest()

    if result["ok"]:
        respond("✅ Posted today's standup digest.")
        return

    if not team_channel_id:
        respond(
            "⚠️ Could not post digest: TEAM_CHANNEL_ID is not set."
        )
        return

    respond(
        "⚠️ Could not post today's standup digest. "
        "Check the server logs for details."
    )


def scheduled_start_standup() -> None:
    """
    Scheduler-safe wrapper for :func:`start_standup`.
    """
    try:
        result = start_standup()
        print(
            "[scheduler] start_standup: "
            f"sent={result['sent']} "
            f"failed={len(result['failed'])} "
            f"error={result.get('error')}"
        )
    except Exception as error:
        print(f"[scheduler] start_standup crashed: {error}")


def scheduled_send_followups() -> None:
    """
    Scheduler-safe wrapper for :func:`send_followups`.
    """
    print("[debug][scheduler] scheduled_send_followups job STARTED")
    try:
        result = send_followups()
        print(
            "[scheduler] send_followups: "
            f"sent={result['sent']} "
            f"failed={len(result['failed'])}"
        )
        print(
            "[debug][scheduler] scheduled_send_followups job FINISHED "
            f"sent={result['sent']}"
        )
    except Exception as error:
        print(
            "[debug][scheduler] scheduled_send_followups CRASHED "
            f"type={type(error).__name__} message={error!r}"
        )


def scheduled_post_digest() -> None:
    """
    Scheduler-safe wrapper for :func:`post_digest`.
    """
    try:
        result = post_digest()
        if result["ok"]:
            print("[scheduler] post_digest: ok")
        else:
            print(
                "[scheduler] post_digest failed: "
                f"{result.get('error')}"
            )
    except Exception as error:
        print(f"[scheduler] post_digest crashed: {error}")


@app.command("/schedule-status")
def handle_schedule_status(ack, respond):
    """
    Report whether automatic scheduling is enabled and show the
    configured job times and timezone. Never reveals secrets.
    """
    ack()

    config = get_schedule_config()
    enabled = scheduler_enabled()
    status_word = "enabled" if enabled else "disabled"

    respond(
        f"*Automatic scheduling: {status_word}*\n"
        f"• Standup time: `{config['standup_time']}`\n"
        f"• Follow-up time: `{config['followup_time']}`\n"
        f"• Digest time: `{config['digest_time']}`\n"
        f"• Timezone: `{config['timezone']}`\n"
        "_Weekdays only (Mon–Fri)._"
    )


_TEST_RESET_TRUTHY = {"true", "1", "yes", "on"}


def _test_reset_enabled() -> bool:
    """
    Return True when ``ALLOW_TEST_RESET`` is set to a truthy value.
    Guards the local synthetic reset command from being invoked in
    non-test environments.
    """
    raw = os.getenv("ALLOW_TEST_RESET", "").strip().lower()
    return raw in _TEST_RESET_TRUTHY


@app.command("/reset-test-standup")
def handle_reset_test_standup(ack, respond):
    """
    LOCAL SYNTHETIC TESTING ONLY.

    Delete today's standup run and its responses so the daily flow
    can be re-exercised against sample data. Team members are
    preserved. Guarded by the ``ALLOW_TEST_RESET`` environment
    variable so this cannot be triggered by accident.
    """
    ack()

    if not _test_reset_enabled():
        respond("⛔ Test reset is disabled.")
        return

    result = reset_today_standup()
    print(
        "[reset] reset_today_standup: "
        f"reset={result['reset']} "
        f"deleted_responses={result['deleted_responses']} "
        f"deleted_runs={result['deleted_runs']}"
    )

    respond(
        "✅ Today's synthetic standup data was reset. "
        "Team members were preserved."
    )


if __name__ == "__main__":
    init_db()

    scheduler = None

    if scheduler_enabled():
        config = get_schedule_config()
        scheduler = create_scheduler(
            scheduled_start_standup,
            scheduled_send_followups,
            scheduled_post_digest,
        )
        scheduler.start()
        print("⏰ Automatic scheduling is ENABLED (Mon–Fri).")
        print(f"   Timezone: {config['timezone']}")
        print(f"   Standup:    {config['standup_time']}")
        print(f"   Follow-up:  {config['followup_time']}")
        print(f"   Digest:     {config['digest_time']}")
    else:
        print(
            "⏰ Automatic scheduling is DISABLED. "
            "Set ENABLE_SCHEDULER=true to turn it on."
        )

    print("⚡ Daily Standup Digest Bot is connecting to Slack...")

    try:
        SocketModeHandler(app, app_token).start()
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)
            print("⏰ Scheduler shut down cleanly.")