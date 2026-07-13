"""
MCP server for the Daily Standup Digest Bot.

Uses the official MCP Python SDK v1 (`from mcp.server.fastmcp import
FastMCP`). This surface is intentionally thin: every tool delegates
to :mod:`standup_service` so there is a single source of truth for
business logic across Slack, the scheduler, and MCP.

WARNING: This project uses SYNTHETIC/TEST data only. No Slack DMs or
channel messages are sent from this server. Do not point it at real
customer data.

Run:
    python3 mcp_server.py

The server will be reachable at:
    http://localhost:8000/mcp
"""

import os

from mcp.server.fastmcp import FastMCP

from db import init_db
from standup_service import (
    create_standup_run,
    create_today_digest,
    get_team_members,
    get_today_nonresponders,
    record_reply,
    reset_today_synthetic_run,
)


SKILLS_DIR = os.path.join(os.path.dirname(__file__), "skills")

mcp = FastMCP(
    "Daily Standup Digest",
    json_response=True,
)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def list_team_members() -> dict:
    """
    List active synthetic team members.

    NOTE: This project uses SYNTHETIC test data. The returned Slack
    user IDs are sample identifiers (e.g. ``SAMPLE_U01``) — not real
    workspace users.
    """
    return get_team_members()


@mcp.tool()
def start_standup_run() -> dict:
    """
    Create today's standup run and create pending response records
    for every active team member.

    Does NOT send Slack DMs. Slack messaging is handled exclusively
    from the Slack app; MCP callers only manage state.
    """
    result = create_standup_run()
    return {
        "ok": result["ok"],
        "run_id": result["run_id"],
        "member_count": result["member_count"],
    }


@mcp.tool()
def record_standup_reply(slack_user_id: str, raw_text: str) -> dict:
    """
    Save a synthetic standup reply for the given user.

    The user must be a registered team member. The raw reply text is
    persisted to SQLite but is never echoed back in logs.
    """
    slack_user_id = (slack_user_id or "").strip()
    raw_text = (raw_text or "").strip()

    if not slack_user_id:
        return {"ok": False, "error": "missing_slack_user_id"}
    if not raw_text:
        return {"ok": False, "error": "missing_raw_text"}

    return record_reply(slack_user_id, raw_text)


@mcp.tool()
def list_nonresponders() -> dict:
    """
    Return today's synthetic nonresponders — active members with no
    reply yet who have also not already received a follow-up.

    Does NOT send Slack follow-up DMs.
    """
    return get_today_nonresponders()


@mcp.tool()
def generate_standup_digest() -> dict:
    """
    Generate today's AI-assisted standup digest string.

    Uses the existing OpenRouter client and the Markdown skill files
    in ``skills/``. Does NOT post the digest to Slack.
    """
    return create_today_digest()


@mcp.tool()
def reset_synthetic_standup(confirm: bool) -> dict:
    """
    LOCAL SYNTHETIC TESTING ONLY.

    Delete today's synthetic standup run and its responses so the
    daily flow can be re-exercised. Team members are always preserved.

    Requires ``confirm=True`` — without confirmation this tool is a
    safe no-op and returns a guidance message.
    """
    return reset_today_synthetic_run(confirm=confirm)


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------


@mcp.resource("standup://skills")
def skills_resource() -> str:
    """
    Read-only combined view of the standup skill files. Exposes
    ``summarize_standup.md``, ``detect_blockers.md``, and
    ``format_digest.md`` so an agent can understand how the bot
    reasons without hitting the filesystem itself.
    """
    filenames = [
        "summarize_standup.md",
        "detect_blockers.md",
        "format_digest.md",
    ]
    sections: list[str] = [
        "# Daily Standup Digest — Skill Library",
        "",
        "This resource is read-only and used for synthetic testing.",
        "",
    ]

    for filename in filenames:
        path = os.path.join(SKILLS_DIR, filename)
        sections.append(f"## {filename}")
        try:
            with open(path, "r", encoding="utf-8") as skill_file:
                sections.append(skill_file.read().strip())
        except FileNotFoundError:
            sections.append("_(missing)_")
        sections.append("")

    return "\n".join(sections).strip()


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------


@mcp.prompt()
def standup_manager() -> str:
    """
    Reusable prompt that instructs an agent to run the daily standup
    workflow end-to-end using the tools exposed by this server.
    """
    return (
        "You are the standup manager for the Daily Standup Digest "
        "Bot. All data in this environment is SYNTHETIC test data.\n\n"
        "Follow these steps, using the available MCP tools:\n"
        "1. Call `list_team_members` to inspect the active team.\n"
        "2. Call `start_standup_run` to create or refresh today's "
        "standup run and pending response rows.\n"
        "3. Call `list_nonresponders` to identify who has not yet "
        "replied.\n"
        "4. Call `generate_standup_digest` to build the final digest "
        "string. Do not post it to Slack — that is not your job.\n\n"
        "Rules:\n"
        "- Never invent standup updates or fabricate replies.\n"
        "- Only work with synthetic data exposed by these tools.\n"
        "- Before calling `reset_synthetic_standup`, obtain explicit "
        "user confirmation and pass `confirm=true`.\n"
        "- Do not attempt to read tokens, API keys, or channel IDs; "
        "they are not exposed by MCP.\n"
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    init_db()
    mcp.run(transport="streamable-http")
