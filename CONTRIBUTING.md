# Contributing

Thanks for your interest in the Daily Standup Digest Bot! This is a
personal/portfolio project, but contributions and suggestions are
welcome.

## Ground rules

- **Synthetic data only.** Do not add real Slack workspaces, real user
  IDs, or real customer standup content in commits, tests, or issues.
  The bundled sample data uses `SAMPLE_U01`, `SAMPLE_U02`, … IDs on
  purpose.
- **Never commit real secrets.** Slack tokens, OpenRouter API keys,
  and channel IDs live in `.env` (which is gitignored). Use
  `.env.example` as the source of truth for variable names.
- **No production integrations from tests.** Tests must stay offline —
  no live Slack calls, no live OpenRouter calls, no scheduler starts.
- **Follow the existing structure.** Slack-specific code lives in
  `app.py`, shared business logic in `standup_service.py`, LLM
  behavior in `agent.py`, DB in `db.py`, cron in `scheduler.py`, MCP
  surface in `mcp_server.py`.

## Local setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# fill in .env with your own dev credentials, never anyone else's
```

## Before opening a pull request

Please run the standard checks locally:

```bash
python -m py_compile app.py db.py agent.py openrouter_client.py scheduler.py standup_service.py mcp_server.py mcp_agent.py
pytest -q
```

CI (`.github/workflows/test.yml`) runs the same checks on Python 3.12
and 3.13.

## Filing issues

Please include:

- What you were trying to do.
- What actually happened (stack traces, log lines).
- Which Python version and OS you're on.
- **Redact any secrets, tokens, or real user identifiers** before
  attaching logs. If you accidentally paste one, rotate it immediately
  and reach out per `SECURITY.md`.

## Style notes

- Type-hint public functions and return structured dicts with clear
  keys (`ok`, `error`, counts, IDs).
- Keep docstrings concise. Comment only non-obvious intent.
- Prefer adding tests in `tests/` for any new behavior.
- Do not introduce a second SQLite schema; extend the existing one.
