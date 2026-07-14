"""
Tests for the low-level SQLite layer in ``db.py``.

Every test runs against a temporary database (see ``temp_db`` in
conftest). No Slack or OpenRouter calls are made.
"""

from __future__ import annotations

import sqlite3


def test_init_db_creates_expected_tables(temp_db) -> None:
    """
    ``init_db`` should create the three core tables idempotently.
    """
    import db

    conn = sqlite3.connect(str(temp_db))
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    finally:
        conn.close()

    table_names = {row[0] for row in rows}
    assert {"team_members", "standup_runs", "responses"} <= table_names

    db.init_db()
    conn = sqlite3.connect(str(temp_db))
    try:
        again = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    finally:
        conn.close()
    assert {row[0] for row in again} == table_names


def test_add_member_persists_active_row(temp_db) -> None:
    import db

    db.add_member("SAMPLE_U01", "Saahas")

    members = db.get_active_members()
    assert ("SAMPLE_U01", "Saahas") in members


def test_add_member_is_idempotent_on_duplicate(temp_db) -> None:
    import db

    db.add_member("SAMPLE_U01", "Saahas")
    db.add_member("SAMPLE_U01", "Saahas Duplicated")

    members = db.get_active_members()
    assert len(members) == 1
    assert members[0][0] == "SAMPLE_U01"
    assert members[0][1] == "Saahas"


def test_get_or_create_today_run_is_stable(temp_db) -> None:
    import db

    first = db.get_or_create_today_run()
    second = db.get_or_create_today_run()
    assert first == second
    assert isinstance(first, int)


def test_create_pending_response_creates_null_row(temp_db) -> None:
    import db

    db.add_member("SAMPLE_U01", "Saahas")
    run_id = db.get_or_create_today_run()

    db.create_pending_response(run_id, "SAMPLE_U01")
    db.create_pending_response(run_id, "SAMPLE_U01")

    rows = db.get_all_responses(run_id)
    assert len(rows) == 1
    name, user_id, raw_text = rows[0]
    assert name == "Saahas"
    assert user_id == "SAMPLE_U01"
    assert raw_text is None


def test_save_response_updates_row(temp_db) -> None:
    import db

    db.add_member("SAMPLE_U01", "Saahas")
    run_id = db.get_or_create_today_run()
    db.create_pending_response(run_id, "SAMPLE_U01")

    db.save_response(run_id, "SAMPLE_U01", "yesterday: shipped tests")

    rows = db.get_all_responses(run_id)
    assert rows[0][2] == "yesterday: shipped tests"


def test_get_nonresponders_filters_correctly(temp_db) -> None:
    """
    Only active members with a NULL ``raw_text`` and no follow-up
    already sent should appear in the nonresponder list.
    """
    import db

    db.add_member("SAMPLE_U01", "Saahas")
    db.add_member("SAMPLE_U02", "Maya")
    db.add_member("SAMPLE_U03", "Arjun")

    run_id = db.get_or_create_today_run()
    for uid in ("SAMPLE_U01", "SAMPLE_U02", "SAMPLE_U03"):
        db.create_pending_response(run_id, uid)

    db.save_response(run_id, "SAMPLE_U01", "reply from Saahas")

    pending = {uid for uid, _ in db.get_nonresponders(run_id)}
    assert pending == {"SAMPLE_U02", "SAMPLE_U03"}


def test_one_time_followup_tracking(temp_db) -> None:
    """
    After a follow-up is marked as sent for a user, that user must
    no longer appear in ``get_nonresponders`` even though they still
    have a NULL ``raw_text``.
    """
    import db

    db.add_member("SAMPLE_U02", "Maya")
    run_id = db.get_or_create_today_run()
    db.create_pending_response(run_id, "SAMPLE_U02")

    assert {uid for uid, _ in db.get_nonresponders(run_id)} == {"SAMPLE_U02"}

    db.mark_followup_sent(run_id, "SAMPLE_U02")
    assert db.get_nonresponders(run_id) == []


def test_reset_today_standup_preserves_members(temp_db) -> None:
    import db

    db.add_member("SAMPLE_U01", "Saahas")
    run_id = db.get_or_create_today_run()
    db.create_pending_response(run_id, "SAMPLE_U01")
    db.save_response(run_id, "SAMPLE_U01", "some reply")

    result = db.reset_today_standup()
    assert result["reset"] is True
    assert result["deleted_responses"] == 1
    assert result["deleted_runs"] == 1

    assert db.get_all_responses(run_id) == []
    assert db.get_active_members() == [("SAMPLE_U01", "Saahas")]


def test_reset_today_standup_when_no_run_returns_reset_false(temp_db) -> None:
    import db

    db.add_member("SAMPLE_U01", "Saahas")
    result = db.reset_today_standup()
    assert result == {
        "reset": False,
        "deleted_responses": 0,
        "deleted_runs": 0,
    }
