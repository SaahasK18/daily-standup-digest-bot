import os

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from db import (
    add_member,
    create_pending_response,
    get_active_members,
    get_or_create_today_run,
    init_db,
    save_response,
)


load_dotenv()

bot_token = os.getenv("SLACK_BOT_TOKEN")
app_token = os.getenv("SLACK_APP_TOKEN")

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


@app.command("/start-standup")
def handle_start_standup(ack, respond):
    """
    Create today's standup run and DM every active test member.
    """
    ack()

    run_id = get_or_create_today_run()
    members = get_active_members()

    if not members:
        respond(
            "No test members are registered yet. "
            "Run `/join-standup` first."
        )
        return

    successful_messages = 0
    failed_messages = []

    for slack_user_id, name in members:
        try:
            create_pending_response(run_id, slack_user_id)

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

    response_text = (
        f"✅ Started today's test standup and sent "
        f"{successful_messages} DM(s)."
    )

    if failed_messages:
        response_text += (
            "\n⚠️ Could not message: "
            + ", ".join(failed_messages)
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


if __name__ == "__main__":
    init_db()

    print("⚡ Daily Standup Digest Bot is connecting to Slack...")

    SocketModeHandler(app, app_token).start()