import os
import sqlite3
from datetime import date, datetime

DB_NAME = "standup.db"


def _db_path() -> str:
    """
    Return the SQLite path to use for this call.

    Honors the ``STANDUP_DB_PATH`` environment variable so tests
    (and other tools) can point the app at a temporary database
    without mutating production data. Defaults to ``standup.db``.
    """
    override = os.getenv("STANDUP_DB_PATH", "").strip()
    return override or DB_NAME


def connect():
    return sqlite3.connect(_db_path())


def init_db():
    conn = connect()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS team_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        slack_user_id TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        active INTEGER DEFAULT 1
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS standup_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_date TEXT UNIQUE NOT NULL,
        status TEXT DEFAULT 'active',
        created_at TEXT NOT NULL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS responses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL,
        slack_user_id TEXT NOT NULL,
        raw_text TEXT,
        replied_at TEXT,
        followup_sent INTEGER DEFAULT 0,
        UNIQUE(run_id, slack_user_id)
    )
    """)

    conn.commit()
    conn.close()


def add_member(slack_user_id, name):
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO team_members (slack_user_id, name) VALUES (?, ?)",
        (slack_user_id, name)
    )
    conn.commit()
    conn.close()


def get_active_members():
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT slack_user_id, name FROM team_members WHERE active = 1")
    rows = cur.fetchall()
    conn.close()
    return rows


def get_or_create_today_run():
    today = str(date.today())
    conn = connect()
    cur = conn.cursor()

    cur.execute("SELECT id FROM standup_runs WHERE run_date = ?", (today,))
    row = cur.fetchone()

    if row:
        conn.close()
        return row[0]

    cur.execute(
        "INSERT INTO standup_runs (run_date, created_at) VALUES (?, ?)",
        (today, datetime.now().isoformat())
    )
    conn.commit()
    run_id = cur.lastrowid
    conn.close()
    return run_id


def create_pending_response(run_id, slack_user_id):
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO responses (run_id, slack_user_id) VALUES (?, ?)",
        (run_id, slack_user_id)
    )
    conn.commit()
    conn.close()


def save_response(run_id, slack_user_id, raw_text):
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        UPDATE responses
        SET raw_text = ?, replied_at = ?
        WHERE run_id = ? AND slack_user_id = ?
    """, (raw_text, datetime.now().isoformat(), run_id, slack_user_id))
    conn.commit()
    conn.close()


def get_nonresponders(run_id):
    """
    Return active team members who have not replied to the given run
    and have not yet received a follow-up reminder.
    """
    print(f"[debug][db] get_nonresponders(run_id={run_id}) called")
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT tm.slack_user_id, tm.name
        FROM team_members tm
        JOIN responses r ON tm.slack_user_id = r.slack_user_id
        WHERE r.run_id = ?
          AND r.raw_text IS NULL
          AND r.followup_sent = 0
          AND tm.active = 1
    """, (run_id,))
    rows = cur.fetchall()
    conn.close()
    print(
        f"[debug][db] get_nonresponders returned {len(rows)} row(s): "
        f"{[uid for uid, _ in rows]}"
    )
    return rows


def mark_followup_sent(run_id, slack_user_id):
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        UPDATE responses
        SET followup_sent = 1
        WHERE run_id = ? AND slack_user_id = ?
    """, (run_id, slack_user_id))
    conn.commit()
    conn.close()


def reset_today_standup() -> dict:
    """
    LOCAL SYNTHETIC TESTING ONLY.

    Delete today's standup run and all of its response rows so the
    daily flow can be exercised repeatedly against sample data.
    Team members are intentionally preserved.

    Returns a dict describing what was deleted, e.g.
    ``{"reset": True, "deleted_responses": 3, "deleted_runs": 1}``.
    """
    today = str(date.today())
    conn = connect()
    try:
        cur = conn.cursor()

        cur.execute(
            "SELECT id FROM standup_runs WHERE run_date = ?",
            (today,),
        )
        row = cur.fetchone()

        if row is None:
            return {
                "reset": False,
                "deleted_responses": 0,
                "deleted_runs": 0,
            }

        run_id = row[0]

        cur.execute(
            "DELETE FROM responses WHERE run_id = ?",
            (run_id,),
        )
        deleted_responses = cur.rowcount

        cur.execute(
            "DELETE FROM standup_runs WHERE id = ?",
            (run_id,),
        )
        deleted_runs = cur.rowcount

        conn.commit()

        return {
            "reset": True,
            "deleted_responses": deleted_responses,
            "deleted_runs": deleted_runs,
        }
    finally:
        conn.close()


def get_all_responses(run_id):
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT tm.name, tm.slack_user_id, r.raw_text
        FROM team_members tm
        JOIN responses r ON tm.slack_user_id = r.slack_user_id
        WHERE r.run_id = ?
    """, (run_id,))
    rows = cur.fetchall()
    conn.close()
    return rows