# Security policy

## No real secrets or customer data

This is a synthetic-data-only demo project. **Do not** submit any of
the following in issues, pull requests, discussions, screenshots, or
log excerpts:

- Real Slack bot tokens (any string beginning with `xoxb-`).
- Real Slack app-level tokens (any string beginning with `xapp-`).
- Real OpenRouter or OpenAI API keys (`sk-or-…`, `sk-…`).
- Real Slack workspace user IDs, channel IDs, or team IDs.
- Real customer names, standup replies, or messages.

The sample data in this repository is fake by design (sample IDs are
prefixed `SAMPLE_`). Please keep it that way in any contribution.

## If a secret is committed by accident

If you (or someone else) accidentally commit a real credential to this
repository:

1. **Rotate the credential immediately** at the source (Slack app
   admin panel, OpenRouter dashboard, etc.). Treat the leaked value as
   compromised — rewriting git history is **not** a substitute for
   rotation.
2. Remove the value from the working tree and open a follow-up commit
   that scrubs it. If needed, use `git filter-repo` (or
   `git filter-branch`) to purge it from history and force-push, then
   coordinate with anyone who has clones so they can re-fetch.
3. Open a private note (or a low-visibility issue that omits the
   secret itself) describing what leaked and confirming rotation.

## Reporting a vulnerability

If you discover a security issue in this codebase — for example an
information-disclosure bug, an SQL injection surface, a way to trick
the bot into DM-ing real users with unintended content, or a way to
bypass the synthetic-data safeguards — please **do not** open a public
GitHub issue.

Instead, contact the maintainer privately (e.g. via the email listed
on the GitHub profile of the repository owner) with:

- A short description of the issue.
- Steps or a proof-of-concept that reproduces it (use synthetic data).
- Any suggested remediation.

I will confirm receipt, work on a fix, and credit reporters who wish
to be named once the fix ships.

## Supported versions

Only the `main` branch is supported for security fixes. Older tags are
provided as-is and will not receive back-ported patches.
