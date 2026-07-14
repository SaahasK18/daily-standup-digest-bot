# Daily Standup Digest Bot

A synthetic-data-only standup bot that:

- collects standup replies via Slack DMs,
- persists them in SQLite,
- summarizes each reply with an LLM via OpenRouter,
- posts a formatted digest to a Slack channel,
- runs on a weekday cron schedule with APScheduler,
- and now also exposes its capabilities over the **Model Context Protocol (MCP)** using the official MCP Python SDK v1.

> ⚠️ **Synthetic-data-only warning.** Every piece of this project is
> designed for local testing against synthetic team members and sample
> replies. Do not point it at a real customer workspace or production
> data. Sample Slack user IDs are prefixed `SAMPLE_` to make this
> explicit.

---

## Project layout

| File | Purpose |
| --- | --- |
| `app.py` | Slack Bolt app: slash commands, DM listener, scheduler wiring. |
| `db.py` | SQLite schema and low-level queries. |
| `agent.py` | LLM summarization + Slack-formatted digest builder. |
| `openrouter_client.py` | Thin OpenRouter chat-completions client. |
| `scheduler.py` | APScheduler weekday cron + local interval test scheduler. |
| `standup_service.py` | **Shared business logic reused by both Slack and MCP.** |
| `mcp_server.py` | MCP server exposing tools, a resource, and a prompt. |
| `test_schedule.py` | Local synthetic test harness for the scheduler. |
| `test_mcp_tools.py` | Local synthetic test harness for the service / MCP tools. |
| `test_mcp_client.py` | Local Streamable-HTTP connectivity test for the MCP server. |
| `mcp_agent.py` | OpenRouter-powered agent that dynamically uses MCP tools. |
| `skills/*.md` | Markdown instruction files loaded by the agent and by MCP. |
| `sample_data/*.json` | Synthetic team members and sample replies. |

---

## MCP architecture

Slack, the scheduler, and MCP all talk to the same business-logic layer:

```text
┌────────────┐    ┌────────────┐    ┌───────────────┐
│  Slack app │    │  Scheduler │    │  MCP server   │
│  (app.py)  │    │  (cron)    │    │ (mcp_server)  │
└─────┬──────┘    └─────┬──────┘    └───────┬───────┘
      │                 │                   │
      └────────┬────────┴────────┬──────────┘
               ▼                 ▼
        ┌────────────────────────────┐
        │      standup_service       │
        │  (Slack-free business logic) │
        └────┬──────────────┬────────┘
             ▼              ▼
          db.py          agent.py
             ▼              ▼
          SQLite       OpenRouter
```

- `standup_service.py` is the single source of truth for standup
  workflows and knows nothing about Slack Bolt.
- MCP tools never post to Slack channels or DMs.
- The MCP server never starts APScheduler and never launches the
  Slack app.

---

## MCP tools

All tools are exposed via the MCP server (`http://localhost:8000/mcp`)
and delegate to `standup_service`.

| Tool | Description |
| --- | --- |
| `list_team_members` | Return active synthetic team members. |
| `start_standup_run` | Create today's run and pending response rows. Does **not** send Slack DMs. |
| `record_standup_reply` | Save a synthetic standup reply. Validates non-empty inputs and that the user is registered. Raw text is not logged. |
| `list_nonresponders` | Return today's nonresponders who have not already received a follow-up. Does **not** send Slack DMs. |
| `generate_standup_digest` | Build today's AI-assisted digest using the existing OpenRouter client and skill files. Does **not** post to Slack. |
| `reset_synthetic_standup` | Local-only test reset. Requires `confirm=true`. Preserves team members. |

## MCP resource

| URI | Description |
| --- | --- |
| `standup://skills` | Read-only combined view of `skills/summarize_standup.md`, `skills/detect_blockers.md`, and `skills/format_digest.md`. Loaded from paths derived from `__file__`. |

## MCP prompt

| Name | Purpose |
| --- | --- |
| `standup_manager` | Reusable prompt that instructs an agent to (1) inspect the team, (2) create or inspect today's run, (3) identify nonresponders, (4) generate the final digest, (5) never invent updates, (6) work with synthetic data only, and (7) require explicit confirmation before resets. |

---

## How to run the MCP server

Install dependencies (once) into your virtualenv:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Configure `.env` from `.env.example`. The MCP server does not require
Slack tokens, but it does need `OPENROUTER_API_KEY` if you plan to
call `generate_standup_digest`.

Start the MCP server:

```bash
python3 mcp_server.py
```

The server listens at:

```text
http://localhost:8000/mcp
```

This uses the `streamable-http` transport from the official MCP
Python SDK v1. The Slack app and APScheduler are **not** started by
`mcp_server.py`.

---

## How to test with MCP Inspector

In a second terminal:

```bash
npx -y @modelcontextprotocol/inspector
```

When Inspector opens:

1. Set the transport to **Streamable HTTP**.
2. Point it at `http://localhost:8000/mcp`.
3. Click **Connect**.
4. Explore the **Tools**, **Resources**, and **Prompts** tabs to
   exercise `list_team_members`, `start_standup_run`,
   `record_standup_reply`, `list_nonresponders`,
   `generate_standup_digest`, and `reset_synthetic_standup`.

You can also drive the service layer directly (no MCP or Slack
required) with the local synthetic test harness:

```bash
python3 test_mcp_tools.py
```

This seeds sample team members, creates a run, records one synthetic
reply, lists nonresponders, and generates a digest — all against
synthetic data.

---

## MCP agent

`mcp_agent.py` is an OpenRouter-powered client that plans MCP tool
calls on your behalf:

- The **MCP server** (`mcp_server.py`) exposes the standup capabilities
  as standardized, well-typed MCP tools.
- The **MCP agent** (`mcp_agent.py`) connects to that server, calls
  `list_tools()`, and converts every tool it finds into an
  OpenAI-compatible tool schema **dynamically** — nothing is
  hardcoded.
- **OpenRouter** (the same free `OPENROUTER_MODEL` already configured
  in `.env`) receives the user request plus those tool schemas and
  chooses which tool(s) to call and with what arguments.
- The agent **executes the chosen tool via `session.call_tool(...)`**,
  feeds the result back into the conversation, and asks the model
  for a final natural-language answer. Up to five tool-call rounds
  are supported.
- **MCP tools do not send Slack messages.** The agent will never
  DM a user or post to a channel; the closest it can do is call
  `generate_standup_digest` to build the digest string.

The MCP server URL is read from `MCP_SERVER_URL` (defaults to
`http://localhost:8000/mcp`).

### Try it end to end

Terminal 1 — start the MCP server:

```bash
python3 mcp_server.py
```

Terminal 2 — sanity-check connectivity and list tools:

```bash
python3 test_mcp_client.py
```

Terminal 2 — ask the agent something in plain English:

```bash
python3 mcp_agent.py "List the synthetic standup team."
```

If you omit the argument, the agent prompts `Enter an agent request:`
interactively.

---

## Slack commands (unchanged)

| Command | Behavior |
| --- | --- |
| `/join-standup` | Add the invoking user to the synthetic team. |
| `/start-standup` | Create today's run and DM every active member. |
| `/send-standup-followups` | Send one follow-up DM per nonresponder. |
| `/post-standup-digest` | Build and post today's digest to `TEAM_CHANNEL_ID`. |
| `/schedule-status` | Show whether automatic scheduling is enabled and the configured times / timezone. |
| `/reset-test-standup` | **Synthetic-only.** Delete today's run and responses (team members preserved). Guarded by `ALLOW_TEST_RESET`. |

Automatic weekday scheduling is enabled via `ENABLE_SCHEDULER=true`
in `.env` (defaults to disabled) and driven by `STANDUP_TIME`,
`FOLLOWUP_TIME`, `DIGEST_TIME`, and `SCHEDULE_TIMEZONE`.

---

## Compile check

After making changes, verify every module compiles:

```bash
python3 -m py_compile app.py db.py agent.py scheduler.py standup_service.py mcp_server.py test_mcp_tools.py test_mcp_client.py mcp_agent.py
```
