"""
Tests for the Slack-free business-logic service in
``standup_service.py``.

Every test uses the temp DB fixture; LLM calls are stubbed.
"""

from __future__ import annotations


def _seed_members() -> None:
    import db

    db.add_member("SAMPLE_U01", "Saahas")
    db.add_member("SAMPLE_U02", "Maya")
    db.add_member("SAMPLE_U03", "Arjun")


def test_get_team_members_returns_active_members(temp_db) -> None:
    import standup_service

    _seed_members()

    result = standup_service.get_team_members()

    assert result["ok"] is True
    assert result["count"] == 3
    ids = {m["slack_user_id"] for m in result["members"]}
    assert ids == {"SAMPLE_U01", "SAMPLE_U02", "SAMPLE_U03"}


def test_create_standup_run_creates_pending_rows(temp_db) -> None:
    import db
    import standup_service

    _seed_members()

    result = standup_service.create_standup_run()

    assert result["ok"] is True
    assert isinstance(result["run_id"], int)
    assert result["member_count"] == 3

    rows = db.get_all_responses(result["run_id"])
    assert len(rows) == 3
    for _name, _uid, raw_text in rows:
        assert raw_text is None


def test_record_reply_saves_valid_synthetic_reply(temp_db) -> None:
    import db
    import standup_service

    _seed_members()
    standup_service.create_standup_run()

    result = standup_service.record_reply(
        "SAMPLE_U01", "yesterday: shipped tests"
    )

    assert result["ok"] is True
    run_id = result["run_id"]

    rows = {row[1]: row[2] for row in db.get_all_responses(run_id)}
    assert rows["SAMPLE_U01"] == "yesterday: shipped tests"
    assert rows["SAMPLE_U02"] is None


def test_record_reply_rejects_blank_text(temp_db) -> None:
    import standup_service

    _seed_members()

    result = standup_service.record_reply("SAMPLE_U01", "   ")

    assert result["ok"] is False
    assert result["error"] == "missing_raw_text"


def test_record_reply_rejects_blank_user(temp_db) -> None:
    import standup_service

    _seed_members()

    result = standup_service.record_reply("", "some reply")

    assert result["ok"] is False
    assert result["error"] == "missing_slack_user_id"


def test_record_reply_rejects_unknown_member(temp_db) -> None:
    import standup_service

    _seed_members()

    result = standup_service.record_reply(
        "SAMPLE_UNKNOWN", "yesterday: nothing"
    )

    assert result["ok"] is False
    assert result["error"] == "user_not_registered"


def test_get_today_nonresponders_excludes_responders(temp_db) -> None:
    import standup_service

    _seed_members()
    standup_service.create_standup_run()
    standup_service.record_reply("SAMPLE_U01", "raw reply from Saahas")

    result = standup_service.get_today_nonresponders()

    assert result["ok"] is True
    assert result["count"] == 2
    ids = {nr["slack_user_id"] for nr in result["nonresponders"]}
    assert ids == {"SAMPLE_U02", "SAMPLE_U03"}


def test_create_today_digest_returns_error_when_no_responses(
    temp_db, frozen_llm
) -> None:
    """
    With no ``responses`` rows at all, the service must not call the
    LLM and must return a clean ``no_responses`` error.
    """
    import standup_service

    _seed_members()  # members exist, but no run has been created

    result = standup_service.create_today_digest()

    assert result["ok"] is False
    assert result["error"] == "no_responses"


def test_create_today_digest_returns_digest_and_counts(
    temp_db, frozen_llm
) -> None:
    import standup_service

    _seed_members()
    standup_service.create_standup_run()
    standup_service.record_reply("SAMPLE_U01", "raw reply from Saahas")

    frozen_llm.set(
        '{"yesterday": "shipped tests", "today": "docs", '
        '"blockers": "None"}'
    )

    result = standup_service.create_today_digest()

    assert result["ok"] is True
    assert result["responder_count"] == 1
    assert result["nonresponder_count"] == 2
    assert "Daily Standup Digest" in result["digest"]
    assert "Saahas" in result["digest"]


def test_reset_today_synthetic_run_requires_confirmation(temp_db) -> None:
    import standup_service

    _seed_members()
    standup_service.create_standup_run()

    result = standup_service.reset_today_synthetic_run(confirm=False)

    assert result["ok"] is False
    assert result["error"] == "confirmation_required"


def test_reset_today_synthetic_run_preserves_members(temp_db) -> None:
    import db
    import standup_service

    _seed_members()
    standup_service.create_standup_run()
    standup_service.record_reply("SAMPLE_U01", "reply from Saahas")

    result = standup_service.reset_today_synthetic_run(confirm=True)

    assert result["ok"] is True
    assert result["reset"] is True
    assert result["deleted_responses"] >= 1
    assert result["deleted_runs"] == 1

    remaining = {uid for uid, _ in db.get_active_members()}
    assert remaining == {"SAMPLE_U01", "SAMPLE_U02", "SAMPLE_U03"}
