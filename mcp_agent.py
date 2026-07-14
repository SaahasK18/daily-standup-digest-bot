"""
LLM-powered MCP agent client for the Daily Standup Digest project.

Accepts a natural-language request, connects to the local MCP server
over Streamable HTTP, exposes the server's tools to an OpenRouter
model as OpenAI-compatible function tools, and lets the model plan
tool calls to answer the request.

Constraints:
    - Uses the installed official MCP Python SDK v1.
    - Reuses the project's existing OpenRouter client / model
      configuration.
    - Never starts the Slack app, the scheduler, or the MCP server
      itself.
    - Never posts to Slack; MCP tools in this project do not send
      Slack messages.
    - All data is synthetic/test data (sample Slack IDs prefixed
      ``SAMPLE_``).
"""

import asyncio
import json
import os
import sys
from typing import Any

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import (
    streamablehttp_client as streamable_http_client,
)

import openrouter_client


load_dotenv()

DEFAULT_MCP_URL = "http://localhost:8000/mcp"
MAX_TOOL_ROUNDS = 5

SYSTEM_PROMPT = (
    "You are the Daily Standup Digest MCP agent.\n\n"
    "Operating context:\n"
    "- This is a SYNTHETIC standup-development environment. All team\n"
    "  members, replies, and IDs are test data.\n"
    "- The MCP tools available to you do NOT send Slack messages and\n"
    "  do NOT contact any real user. Never claim a Slack message was\n"
    "  sent; you only manipulate local state and generate text.\n\n"
    "Rules:\n"
    "- Never invent standup updates or fabricate replies.\n"
    "- Only call `record_standup_reply` when the user explicitly\n"
    "  supplies both the reply text and the intended synthetic\n"
    "  member's Slack user ID.\n"
    "- Never call `reset_synthetic_standup` unless the user explicitly\n"
    "  asks for a reset, and only with `confirm=true` when they do.\n"
    "- When the request is ambiguous, prefer read-only tools\n"
    "  (`list_team_members`, `list_nonresponders`,\n"
    "  `generate_standup_digest`) over any tool that changes state.\n"
    "- Clearly distinguish GENERATING a digest from POSTING a digest.\n"
    "  `generate_standup_digest` only builds and returns the digest\n"
    "  text; it does NOT post to Slack. There is no MCP tool that\n"
    "  posts a digest — posting is exclusively a Slack-side action\n"
    "  performed by `/post-standup-digest`, which is not available\n"
    "  from here. If the user asks you to post, explain the\n"
    "  distinction and offer to generate the digest instead.\n"
    "- If the requested action is not available as a tool, explain\n"
    "  that instead of guessing.\n"
    "- Do not expose API keys, tokens, or channel IDs. They are not\n"
    "  provided to you.\n"
)


def _get_openrouter_client_and_model() -> tuple[Any, str]:
    """
    Reuse the project's existing OpenRouter singleton client and
    configured model so we don't create a second client instance and
    don't hardcode a paid model.
    """
    client = openrouter_client._get_client()
    model = openrouter_client._model or openrouter_client.DEFAULT_MODEL
    return client, model


def _mcp_tools_to_openai_schema(mcp_tools: list) -> list[dict]:
    """
    Convert MCP tool definitions into OpenAI-compatible function
    tools, preserving name, description, and JSON input schema.
    """
    schemas: list[dict] = []
    for tool in mcp_tools:
        input_schema = getattr(tool, "inputSchema", None) or {
            "type": "object",
            "properties": {},
        }
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": (tool.description or "").strip(),
                    "parameters": input_schema,
                },
            }
        )
    return schemas


def _render_tool_result(result: Any) -> str:
    """
    Turn an MCP ``CallToolResult`` into a string the LLM can read.

    Prefers ``structuredContent`` when present, otherwise concatenates
    any text content blocks. Never includes secrets — only whatever
    the MCP server itself returned.
    """
    if getattr(result, "structuredContent", None) is not None:
        try:
            return json.dumps(result.structuredContent)
        except (TypeError, ValueError):
            return str(result.structuredContent)

    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)

    rendered = "\n".join(parts).strip()
    if not rendered:
        return "(tool returned no textual content)"

    if getattr(result, "isError", False):
        rendered = f"[tool reported error]\n{rendered}"

    return rendered


def _safe_parse_arguments(raw_arguments: str | None) -> dict:
    """
    Safely parse the JSON arguments string produced by the LLM into a
    Python dict. Empty / malformed inputs become an empty dict rather
    than blowing up the agent loop.
    """
    if not raw_arguments:
        return {}
    if isinstance(raw_arguments, dict):
        return raw_arguments
    try:
        parsed = json.loads(raw_arguments)
    except (json.JSONDecodeError, TypeError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return parsed


def _serialize_assistant_message(message: Any) -> dict:
    """
    Serialize an OpenAI SDK assistant message (which may include
    ``tool_calls``) back into a plain dict suitable for appending to
    ``messages`` on the next request.
    """
    serialized: dict[str, Any] = {
        "role": "assistant",
        "content": message.content or "",
    }
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        serialized["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments or "{}",
                },
            }
            for tc in tool_calls
        ]
    return serialized


async def _chat_completion(
    client: Any,
    model: str,
    messages: list[dict],
    tools: list[dict],
) -> Any:
    """
    Run a single OpenRouter chat completion off the event loop.
    """
    def _call() -> Any:
        return client.chat.completions.create(
            model=model,
            temperature=0.1,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )

    return await asyncio.to_thread(_call)


async def run_agent(user_request: str) -> str:
    """
    Answer ``user_request`` by letting the OpenRouter model plan MCP
    tool calls against the local Daily Standup Digest MCP server.
    """
    if not user_request or not user_request.strip():
        return "❌ Empty request. Please provide a natural-language question."

    request = user_request.strip()
    mcp_url = os.getenv("MCP_SERVER_URL", DEFAULT_MCP_URL)

    try:
        client, model = _get_openrouter_client_and_model()
    except Exception as error:
        return (
            f"❌ OpenRouter configuration error: "
            f"{type(error).__name__}: {error}"
        )

    print(f"🔌 Connecting to MCP server at {mcp_url} ...")

    try:
        async with streamable_http_client(mcp_url) as transport:
            read_stream, write_stream = transport[0], transport[1]

            async with ClientSession(read_stream, write_stream) as session:
                try:
                    await session.initialize()
                except Exception as init_error:
                    return (
                        "❌ MCP initialize() failed: "
                        f"{type(init_error).__name__}: {init_error}"
                    )

                try:
                    tools_response = await session.list_tools()
                except Exception as list_error:
                    return (
                        "❌ MCP list_tools() failed: "
                        f"{type(list_error).__name__}: {list_error}"
                    )

                mcp_tools = list(getattr(tools_response, "tools", []) or [])
                tool_names = {tool.name for tool in mcp_tools}
                openai_tools = _mcp_tools_to_openai_schema(mcp_tools)

                print(
                    f"🧰 {len(mcp_tools)} tool(s) available: "
                    f"{sorted(tool_names)}"
                )

                messages: list[dict] = [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": request},
                ]

                for round_number in range(1, MAX_TOOL_ROUNDS + 1):
                    try:
                        completion = await _chat_completion(
                            client, model, messages, openai_tools
                        )
                    except Exception as llm_error:
                        return (
                            "❌ OpenRouter chat completion failed: "
                            f"{type(llm_error).__name__}: {llm_error}"
                        )

                    choice = completion.choices[0]
                    message = choice.message
                    tool_calls = getattr(message, "tool_calls", None) or []

                    messages.append(_serialize_assistant_message(message))

                    if not tool_calls:
                        return (message.content or "").strip() or (
                            "(model returned an empty response)"
                        )

                    print(
                        f"🤖 Round {round_number}: model requested "
                        f"{len(tool_calls)} tool call(s)."
                    )

                    for tool_call in tool_calls:
                        tool_name = tool_call.function.name
                        tool_args = _safe_parse_arguments(
                            tool_call.function.arguments
                        )

                        print(f"   → {tool_name}({sorted(tool_args)})")

                        if tool_name not in tool_names:
                            tool_output = (
                                f"[error] Unknown MCP tool '{tool_name}'. "
                                f"Available tools: {sorted(tool_names)}."
                            )
                        else:
                            try:
                                result = await session.call_tool(
                                    tool_name, tool_args
                                )
                                tool_output = _render_tool_result(result)
                            except Exception as call_error:
                                tool_output = (
                                    f"[error] call_tool('{tool_name}') "
                                    f"failed: {type(call_error).__name__}: "
                                    f"{call_error}"
                                )

                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_call.id,
                                "content": tool_output,
                            }
                        )

                return (
                    "⚠️ Agent hit the tool-call limit "
                    f"({MAX_TOOL_ROUNDS} rounds) without producing a "
                    "final answer."
                )

    except ConnectionRefusedError as error:
        return (
            "❌ Connection refused. Is the MCP server running?\n"
            f"   Start it with: python3 mcp_server.py\n"
            f"   Details: {error}"
        )
    except OSError as error:
        return (
            "❌ Network/OS error while contacting the MCP server: "
            f"{type(error).__name__}: {error}"
        )
    except Exception as error:
        return (
            "❌ Unexpected error running the agent: "
            f"{type(error).__name__}: {error}"
        )


async def main() -> None:
    """
    Command-line entry point. Accepts the request as the CLI args or
    prompts for one interactively.
    """
    if len(sys.argv) > 1:
        user_request = " ".join(sys.argv[1:]).strip()
    else:
        user_request = input("Enter an agent request: ").strip()

    answer = await run_agent(user_request)
    print()
    print(answer)


if __name__ == "__main__":
    asyncio.run(main())
