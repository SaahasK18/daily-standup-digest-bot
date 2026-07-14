"""
Tests for ``agent.py``.

The LLM (``call_llm``) is mocked in every test via the ``frozen_llm``
fixture. No network calls occur.
"""

from __future__ import annotations

import agent


def test_summarize_update_parses_valid_json(frozen_llm) -> None:
    frozen_llm.set(
        '{"yesterday": "Shipped X", "today": "Reviewing Y", '
        '"blockers": "None"}'
    )

    result = agent.summarize_update("Saahas", "raw reply")

    assert result == {
        "yesterday": "Shipped X",
        "today": "Reviewing Y",
        "blockers": "None",
    }


def test_summarize_update_strips_markdown_code_fences(frozen_llm) -> None:
    frozen_llm.set(
        "```json\n"
        '{"yesterday": "A", "today": "B", "blockers": "None"}\n'
        "```"
    )

    result = agent.summarize_update("Maya", "raw reply")

    assert result["yesterday"] == "A"
    assert result["today"] == "B"
    assert result["blockers"] == "None"


def test_summarize_update_falls_back_on_malformed_output(frozen_llm) -> None:
    """
    When the model returns junk, ``summarize_update`` must return the
    deterministic fallback (raw text as ``yesterday``, ``"Not stated"``
    for the other fields) rather than raising.
    """
    frozen_llm.set("not JSON at all: <<<>>>")

    result = agent.summarize_update("Arjun", "the raw text")

    assert result == {
        "yesterday": "the raw text",
        "today": "Not stated",
        "blockers": "Not stated",
    }


def test_build_digest_handles_missing_replies_without_calling_llm(
    monkeypatch,
) -> None:
    """
    Rows with an empty or missing ``raw_text`` must never trigger an
    LLM call and must land in the nonresponder section.
    """

    def _fail_if_called(*_args, **_kwargs) -> str:  # pragma: no cover
        raise AssertionError(
            "build_digest should not call call_llm for missing replies"
        )

    monkeypatch.setattr(agent, "call_llm", _fail_if_called)

    rows = [
        ("Maya", "SAMPLE_U02", None),
        ("Arjun", "SAMPLE_U03", "   "),
    ]

    digest = agent.build_digest(rows)

    assert "*🕓 No response yet*" in digest
    assert "Maya" in digest
    assert "Arjun" in digest


def test_build_digest_puts_real_blockers_at_the_top(frozen_llm) -> None:
    """
    The blockers block must appear before the per-person updates.
    Members whose blockers value is a no-op word must NOT show up in
    the blockers block.
    """
    frozen_llm.queue(
        '{"yesterday": "did X", "today": "will Y", '
        '"blockers": "Waiting on prod DB access"}',
        '{"yesterday": "did A", "today": "will B", '
        '"blockers": "None"}',
    )

    rows = [
        ("Saahas", "SAMPLE_U01", "prod db access blocking me"),
        ("Maya", "SAMPLE_U02", "cruising along"),
    ]

    digest = agent.build_digest(rows)

    blockers_pos = digest.find("*🚧 Blockers*")
    updates_pos = digest.find("*📝 Updates*")
    assert blockers_pos != -1, "Expected blockers section"
    assert updates_pos != -1, "Expected updates section"
    assert blockers_pos < updates_pos

    assert "Waiting on prod DB access" in digest
    blockers_block = digest[blockers_pos:updates_pos]
    assert "Maya" not in blockers_block


def test_build_digest_lists_nonresponders_at_the_bottom(frozen_llm) -> None:
    """
    Nonresponders must appear at the end, after any summaries.
    """
    frozen_llm.set(
        '{"yesterday": "Shipped tests", "today": "Docs", '
        '"blockers": "None"}'
    )

    rows = [
        ("Saahas", "SAMPLE_U01", "raw reply"),
        ("Maya", "SAMPLE_U02", None),
    ]

    digest = agent.build_digest(rows)

    updates_pos = digest.find("*📝 Updates*")
    nonresponders_pos = digest.find("*🕓 No response yet*")
    assert updates_pos != -1
    assert nonresponders_pos != -1
    assert updates_pos < nonresponders_pos
    assert digest.rfind("Maya") > updates_pos


def test_build_digest_handles_empty_input_safely(monkeypatch) -> None:
    """
    An empty rows iterable must not crash and must not call the LLM.
    """

    def _fail_if_called(*_args, **_kwargs) -> str:  # pragma: no cover
        raise AssertionError("call_llm should not be called for empty rows")

    monkeypatch.setattr(agent, "call_llm", _fail_if_called)

    digest = agent.build_digest([])

    assert "*Daily Standup Digest*" in digest
    assert "*🚧 Blockers*" not in digest
    assert "*📝 Updates*" not in digest
    assert "*🕓 No response yet*" not in digest
