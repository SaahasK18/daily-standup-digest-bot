import sqlite3
from datetime import date, datetime

DB_NAME = "standup.db"


def connect():
    return sqlite3.connect(DB_NAME)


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