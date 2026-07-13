"""
Slack-independent business logic for the Daily Standup Digest Bot.

This module is the single source of truth for standup workflows that
do not depend on Slack. It is imported by both the Slack app
(``app.py``) and the MCP server (``mcp_server.py``) so those surfaces
never duplicate database or AI logic.

Rules:
- No imports from ``slack_bolt`` or ``slack_sdk``.
- No direct posting to Slack channels or DMs.
- Every public function returns a structured ``dict`` result.
- All data is synthetic/test data by design.
"""

from agent import build_digest
from db import (
    create_pending_response,
    get_active_members,
    get_all_responses,
    get_nonresponders,
    get_or_create_today_run,
    reset_today_standup,
    save_response,
)


def get_team_members() -> dict:
    """
    Return the active synthetic team members as a list of dicts.

    Never returns tokens, API keys, or any Slack secrets. Slack user
    IDs are included because they are the primary key our synthetic
    data set uses, and the sample IDs are prefixed ``SAMPLE_`` so
    they are not real workspace identifiers.
    """
    rows = get_active_members()
    members = [
        {"slack_user_id": slack_user_id, "name": name}
        for slack_user_id, name in rows
    ]
    return {
        "ok": True,
        "count": len(members),
        "members": members,
    }


def create_standup_run() -> dict:
    """
    Get or create today's standup run and create a pending response
    row for every active team member. Does not send Slack messages.
    """
    run_id = get_or_create_today_run()
    members = get_active_members()

    for slack_user_id, _name in members:
        create_pending_response(run_id, slack_user_id)

    return {
        "ok": True,
        "run_id": run_id,
        "member_count": len(members),
    }


def _is_registered(slack_user_id: str) -> bool:
    """
    Return True when the given Slack user ID matches an active member.
    """
    for uid, _name in get_active_members():
        if uid == slack_user_id:
            return True
    return False


def record_reply(slack_user_id: str, raw_text: str) -> dict:
    """
    Save a synthetic standup reply for the given user.

    Verifies the user is a registered team member, ensures a pending
    response row exists for today's run, then persists the raw reply
    text. Reply contents are never logged.
    """
    if not slack_user_id or not slack_user_id.strip():
        return {"ok": False, "error": "missing_slack_user_id"}

    if not raw_text or not raw_text.strip():
        return {"ok": False, "error": "missing_raw_text"}

    if not _is_registered(slack_user_id):
        return {"ok": False, "error": "user_not_registered"}

    run_id = get_or_create_today_run()
    create_pending_response(run_id, slack_user_id)
    save_response(run_id, slack_user_id, raw_text.strip())

    print(
        f"[service] record_reply saved for user={slack_user_id[:4]}*** "
        f"run_id={run_id}"
    )

    return {
        "ok": True,
        "run_id": run_id,
        "slack_user_id": slack_user_id,
    }


def get_today_nonresponders() -> dict:
    """
    Return today's nonresponders (active members with no reply yet
    who have not already received a follow-up). Returned as a list
    of dicts so consumers do not need to know about SQLite tuples.
    """
    run_id = get_or_create_today_run()
    rows = get_nonresponders(run_id)

    nonresponders = [
        {"slack_user_id": slack_user_id, "name": name}
        for slack_user_id, name in rows
    ]

    return {
        "ok": True,
        "run_id": run_id,
        "count": len(nonresponders),
        "nonresponders": nonresponders,
    }


def create_today_digest() -> dict:
    """
    Build today's AI-assisted standup digest string without posting
    it anywhere. Returns an error when there are no response rows
    for today.
    """
    run_id = get_or_create_today_run()
    rows = get_all_responses(run_id)

    if not rows:
        return {
            "ok": False,
            "error": "no_responses",
            "run_id": run_id,
        }

    responder_count = 0
    nonresponder_count = 0
    for _name, _uid, raw_text in rows:
        if raw_text and str(raw_text).strip():
            responder_count += 1
        else:
            nonresponder_count += 1

    digest_text = build_digest(rows)

    return {
        "ok": True,
        "run_id": run_id,
        "digest": digest_text,
        "responder_count": responder_count,
        "nonresponder_count": nonresponder_count,
    }


def reset_today_synthetic_run(confirm: bool = False) -> dict:
    """
    LOCAL SYNTHETIC TESTING ONLY.

    Wrap ``db.reset_today_standup`` with an explicit ``confirm`` flag
    so external callers (like the MCP server) cannot delete today's
    run by accident. Team members are always preserved.
    """
    if not confirm:
        return {
            "ok": False,
            "reset": False,
            "error": "confirmation_required",
            "message": (
                "Pass confirm=true to reset today's synthetic "
                "standup data."
            ),
        }

    result = reset_today_standup()
    return {
        "ok": True,
        "reset": result["reset"],
        "deleted_responses": result["deleted_responses"],
        "deleted_runs": result["deleted_runs"],
    }


__all__ = [
    "get_team_members",
    "create_standup_run",
    "record_reply",
    "get_today_nonresponders",
    "create_today_digest",
    "reset_today_synthetic_run",
]
