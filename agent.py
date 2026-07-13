"""
AI behavior for the Daily Standup Digest Bot.

Loads Markdown skill files, calls the OpenRouter LLM to summarize
individual standup replies, and assembles the final Slack digest.

This module intentionally contains no Slack API calls and no database
queries; it only transforms data.
"""

import json
import os
from typing import Iterable

from openrouter_client import call_llm


SKILLS_DIR = os.path.join(os.path.dirname(__file__), "skills")

NOT_A_BLOCKER = {"none", "none.", "no blockers", "no blockers.", "not stated", "not stated."}


def load_skill(filename: str) -> str:
    """
    Load a Markdown skill file from the local ``skills`` directory.
    """
    path = os.path.join(SKILLS_DIR, filename)
    with open(path, "r", encoding="utf-8") as skill_file:
        return skill_file.read().strip()


def _strip_code_fences(text: str) -> str:
    """
    Remove Markdown code fences a model may wrap JSON in.
    """
    cleaned = text.strip()

    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[: -3]

    return cleaned.strip()


def _fallback_summary(raw_text: str) -> dict:
    """
    Deterministic fallback when the LLM call or JSON parsing fails.
    """
    return {
        "yesterday": raw_text,
        "today": "Not stated",
        "blockers": "Not stated",
    }


def summarize_update(name: str, raw_text: str) -> dict:
    """
    Ask the LLM to turn one raw standup reply into a structured summary
    with ``yesterday``, ``today``, and ``blockers`` fields.

    On any error, return a safe fallback so digest generation never
    blocks on a single bad reply.
    """
    try:
        summarize_skill = load_skill("summarize_standup.md")
        blockers_skill = load_skill("detect_blockers.md")

        system_prompt = (
            "You are a precise standup summarization assistant.\n\n"
            f"{summarize_skill}\n\n"
            f"{blockers_skill}\n\n"
            "Return ONLY valid JSON with exactly these keys: "
            '"yesterday", "today", "blockers". '
            "Do not invent information not present in the reply. "
            "Do not include Markdown, prose, or code fences."
        )

        user_prompt = (
            f"Team member: {name}\n"
            f"Raw standup reply:\n{raw_text}\n\n"
            "Respond with JSON only."
        )

        raw_output = call_llm(system_prompt, user_prompt)
        cleaned = _strip_code_fences(raw_output)
        parsed = json.loads(cleaned)

        return {
            "yesterday": str(parsed.get("yesterday", "Not stated")).strip() or "Not stated",
            "today": str(parsed.get("today", "Not stated")).strip() or "Not stated",
            "blockers": str(parsed.get("blockers", "None")).strip() or "None",
        }

    except Exception as error:
        print(f"summarize_update fallback for {name}: {error}")
        return _fallback_summary(raw_text)


def _is_real_blocker(value: str) -> bool:
    """
    Return True only when ``value`` looks like an actual blocker.
    """
    if not value:
        return False
    return value.strip().lower() not in NOT_A_BLOCKER


def build_digest(rows: Iterable[tuple]) -> str:
    """
    Turn ``(name, slack_user_id, raw_text)`` rows into a single Slack
    formatted digest string.

    - Real blockers are surfaced at the top.
    - Each responder's summary is grouped by person.
    - Nonresponders are listed at the bottom.
    - Missing replies never trigger an LLM call.
    """
    summaries: list[tuple[str, dict]] = []
    nonresponders: list[str] = []

    for row in rows:
        name, _slack_user_id, raw_text = row

        if not raw_text or not str(raw_text).strip():
            nonresponders.append(name)
            continue

        summary = summarize_update(name, str(raw_text).strip())
        summaries.append((name, summary))

    lines: list[str] = ["*Daily Standup Digest*"]

    blockers_block: list[str] = []
    for name, summary in summaries:
        blockers = summary.get("blockers", "").strip()
        if _is_real_blocker(blockers):
            blockers_block.append(f"• *{name}*: {blockers}")

    if blockers_block:
        lines.append("")
        lines.append("*🚧 Blockers*")
        lines.extend(blockers_block)

    if summaries:
        lines.append("")
        lines.append("*📝 Updates*")
        for name, summary in summaries:
            lines.append(f"*{name}*")
            lines.append(f"• Yesterday: {summary.get('yesterday', 'Not stated')}")
            lines.append(f"• Today: {summary.get('today', 'Not stated')}")
            lines.append(f"• Blockers: {summary.get('blockers', 'None')}")
            lines.append("")

        if lines[-1] == "":
            lines.pop()

    if nonresponders:
        lines.append("")
        lines.append("*🕓 No response yet*")
        lines.append(", ".join(nonresponders))

    return "\n".join(lines).strip()
