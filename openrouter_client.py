"""
Thin OpenRouter client for the Daily Standup Digest Bot.

Keeps all LLM calls in one place so Slack and database code do not
need to know about model providers.
"""

import os

from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openrouter/free"

_api_key = os.getenv("OPENROUTER_API_KEY")
_model = os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL)

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    """
    Lazily build a singleton OpenAI client pointed at OpenRouter.
    Raises a clear error when the API key is not configured.
    """
    global _client

    if not _api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY is missing from .env"
        )

    if _client is None:
        _client = OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=_api_key,
        )

    return _client


def call_llm(system_prompt: str, user_prompt: str) -> str:
    """
    Send a single chat completion to OpenRouter and return the
    assistant's text content.
    """
    client = _get_client()

    completion = client.chat.completions.create(
        model=_model,
        temperature=0.1,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )

    content = completion.choices[0].message.content or ""
    return content.strip()
