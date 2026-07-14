"""
Shared pytest fixtures.

All tests use a fresh temporary SQLite database (via ``STANDUP_DB_PATH``)
and stub out any environment variables that could accidentally cause
tests to reach out to Slack, OpenRouter, or the real production DB.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def _no_network_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Ensure tests never accidentally hit real integrations.

    - Slack tokens are wiped so anything importing ``app.py`` would
      surface a clear failure instead of silently using real creds.
    - The OpenRouter key is cleared so accidental LLM calls fail
      loudly rather than making real network requests.
    """
    for var in (
        "SLACK_BOT_TOKEN",
        "SLACK_APP_TOKEN",
        "TEAM_CHANNEL_ID",
        "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL",
        "ENABLE_SCHEDULER",
        "ALLOW_TEST_RESET",
    ):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture()
def temp_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """
    Point the app at a fresh SQLite DB under ``tmp_path`` and create
    the schema. Every test that requests this fixture starts with an
    empty database.
    """
    db_path = tmp_path / "standup_test.db"
    monkeypatch.setenv("STANDUP_DB_PATH", str(db_path))

    import db  # imported lazily so the env var above is in effect

    db.init_db()
    return db_path


@pytest.fixture()
def frozen_llm(monkeypatch: pytest.MonkeyPatch):
    """
    Replace ``agent.call_llm`` with a controllable stub so tests
    never reach OpenRouter.

    Yields a helper you call with the JSON/text string the fake model
    should return on the next invocation. Successive calls can also
    provide a list of scripted responses.
    """
    import agent

    scripted: list[str] = []

    def _fake_call_llm(system_prompt: str, user_prompt: str) -> str:
        if not scripted:
            return '{"yesterday": "n/a", "today": "n/a", "blockers": "None"}'
        return scripted.pop(0)

    monkeypatch.setattr(agent, "call_llm", _fake_call_llm)

    class _Controller:
        def set(self, response: str) -> None:
            scripted.clear()
            scripted.append(response)

        def queue(self, *responses: str) -> None:
            scripted.extend(responses)

    return _Controller()
