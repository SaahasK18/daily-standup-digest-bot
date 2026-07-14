"""
Local synthetic MCP connectivity test.

Purpose:
    Verify that the Daily Standup Digest MCP server started via
    ``python3 mcp_server.py`` is reachable over the Streamable HTTP
    transport, that its tool catalog is discoverable, and that the
    ``list_team_members`` tool responds with synthetic data.

Notes:
    - This script talks ONLY to a local MCP server at
      ``http://localhost:8000/mcp``. It never contacts Slack, real
      customer data, or any production system.
    - All data returned by the server is synthetic (sample Slack user
      IDs prefixed ``SAMPLE_``).
    - Secrets, tokens, and API keys are neither read nor printed by
      this script.
    - The official MCP Python SDK v1 exposes the streamable-http
      client entry point as ``streamablehttp_client`` (one word) in
      ``mcp.client.streamable_http``. It is imported below with an
      alias so the local name matches the requested
      ``streamable_http_client`` identifier.
"""

import asyncio
import os
import sys

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import (
    streamablehttp_client as streamable_http_client,
)


load_dotenv()

DEFAULT_MCP_URL = "http://localhost:8000/mcp"
MCP_URL = os.getenv("MCP_SERVER_URL", DEFAULT_MCP_URL)


def _format_tool_result(result: object) -> str:
    """
    Render a ``CallToolResult`` in a compact, secret-free way.
    """
    lines: list[str] = []

    is_error = getattr(result, "isError", False)
    if is_error:
        lines.append("  [tool reported error]")

    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        lines.append(f"  structured: {structured}")

    content = getattr(result, "content", None) or []
    for block in content:
        text = getattr(block, "text", None)
        if text is not None:
            for text_line in text.splitlines() or [""]:
                lines.append(f"  {text_line}")

    if not lines:
        lines.append(f"  {result!r}")

    return "\n".join(lines)


async def main() -> int:
    """
    Connect to the local MCP server, list tools, and call
    ``list_team_members`` once. Returns a process exit code.
    """
    print(f"🔌 Connecting to MCP server at {MCP_URL} ...")

    try:
        async with streamable_http_client(MCP_URL) as transport:
            read_stream, write_stream = transport[0], transport[1]

            async with ClientSession(read_stream, write_stream) as session:
                try:
                    await session.initialize()
                except Exception as init_error:
                    print(
                        "❌ MCP initialize() failed: "
                        f"{type(init_error).__name__}: {init_error}"
                    )
                    return 2

                print("✅ Session initialized.")

                try:
                    tools_response = await session.list_tools()
                except Exception as list_error:
                    print(
                        "❌ list_tools() failed: "
                        f"{type(list_error).__name__}: {list_error}"
                    )
                    return 3

                tools = getattr(tools_response, "tools", []) or []
                print(f"🧰 Discovered {len(tools)} tool(s):")
                for tool in tools:
                    description = (tool.description or "").strip()
                    first_line = description.splitlines()[0] if description else ""
                    print(f"  - {tool.name}: {first_line}")

                print()
                print("📞 Calling tool: list_team_members({}) ...")
                try:
                    result = await session.call_tool(
                        "list_team_members", {}
                    )
                except Exception as tool_error:
                    print(
                        "❌ call_tool('list_team_members') failed: "
                        f"{type(tool_error).__name__}: {tool_error}"
                    )
                    return 4

                print("📦 Result:")
                print(_format_tool_result(result))

    except ConnectionRefusedError as error:
        print(
            "❌ Connection refused. Is the MCP server running?\n"
            f"   Start it with: python3 mcp_server.py\n"
            f"   Details: {error}"
        )
        return 10
    except OSError as error:
        print(
            "❌ Network/OS error while contacting the MCP server: "
            f"{type(error).__name__}: {error}"
        )
        return 11
    except Exception as error:
        print(
            "❌ Unexpected error talking to the MCP server: "
            f"{type(error).__name__}: {error}"
        )
        return 12

    print()
    print("✅ Local MCP connectivity test completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
