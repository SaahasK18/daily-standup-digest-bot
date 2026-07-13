"""
Local synthetic test harness for the MCP service layer.

WARNING: SYNTHETIC / LOCAL TESTING ONLY.

- Uses the SQLite database on disk (``standup.db``) and the real
  OpenRouter client, but drives only the shared business-logic
  service functions in ``standup_service``.
- Does NOT connect to Slack, does NOT start the MCP server, and
  does NOT contact any real customer or production system.
- Sample Slack user IDs (``SAMPLE_U0*``) are synthetic.
- Do not run this against real workspaces or real customer data.
"""

from db import add_member, init_db
from standup_service import (
    create_standup_run,
    create_today_digest,
    get_team_members,
    get_today_nonresponders,
    record_reply,
    reset_today_synthetic_run,
)


SAMPLE_MEMBERS = [
    ("SAMPLE_U01", "Saahas"),
    ("SAMPLE_U02", "Maya"),
    ("SAMPLE_U03", "Arjun"),
]

SAMPLE_REPLY = (
    "Yesterday I finished the synthetic test harness. "
    "Today I'm reviewing MCP tool schemas. "
    "No blockers."
)


def _seed_members() -> None:
    """
    Insert the synthetic sample members. ``add_member`` uses
    ``INSERT OR IGNORE`` so repeated runs are safe.
    """
    for slack_user_id, name in SAMPLE_MEMBERS:
        add_member(slack_user_id, name)


def _print_header(title: str) -> None:
    print()
    print(f"=== {title} ===")


def main() -> None:
    """
    Exercise the service layer end-to-end against synthetic data.
    """
    init_db()

    _print_header("Reset today's synthetic run")
    reset_result = reset_today_synthetic_run(confirm=True)
    print(reset_result)

    _seed_members()

    _print_header("list_team_members")
    members_result = get_team_members()
    print(f"count={members_result['count']}")
    for member in members_result["members"]:
        print(f"  - {member['name']} ({member['slack_user_id']})")
    assert members_result["ok"], "get_team_members failed"
    assert members_result["count"] >= 1, "expected at least one member"

    _print_header("create_standup_run")
    run_result = create_standup_run()
    print(run_result)
    assert run_result["ok"], "create_standup_run failed"
    assert run_result["member_count"] == members_result["count"]

    _print_header("record_reply (one synthetic reply)")
    reply_target = members_result["members"][0]["slack_user_id"]
    reply_result = record_reply(reply_target, SAMPLE_REPLY)
    print(
        f"ok={reply_result.get('ok')} "
        f"run_id={reply_result.get('run_id')} "
        f"error={reply_result.get('error')}"
    )
    assert reply_result["ok"], "record_reply failed"

    _print_header("list_nonresponders")
    nonresponders_result = get_today_nonresponders()
    print(f"count={nonresponders_result['count']}")
    for nr in nonresponders_result["nonresponders"]:
        print(f"  - {nr['name']} ({nr['slack_user_id']})")
    assert nonresponders_result["ok"], "get_today_nonresponders failed"
    remaining = members_result["count"] - 1
    assert nonresponders_result["count"] == remaining, (
        f"expected {remaining} nonresponders, got "
        f"{nonresponders_result['count']}"
    )

    _print_header("generate_standup_digest")
    digest_result = create_today_digest()
    print(
        f"ok={digest_result.get('ok')} "
        f"responder_count={digest_result.get('responder_count')} "
        f"nonresponder_count={digest_result.get('nonresponder_count')}"
    )
    if digest_result.get("ok"):
        digest_text = digest_result["digest"]
        preview_lines = digest_text.splitlines()[:6]
        print("--- digest preview (first 6 lines) ---")
        for line in preview_lines:
            print(line)
        print("--- end preview ---")
    else:
        print(f"digest error: {digest_result.get('error')}")

    _print_header("Done")
    print("All service checks executed against synthetic data only.")


if __name__ == "__main__":
    main()
