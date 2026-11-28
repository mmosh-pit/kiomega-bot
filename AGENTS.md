# Standalone Kiduna Omega bot

This is a separate repository. Omega/Telegram stay in this repository;
the external API belongs in the existing kinship-agent-be application.
Do not recreate a separate gateway repository or move Omega into Ki.

- Pin Omega to v0.1.23; verify against that image/tag, not main.
- Keep credentials in private, gitignored .env only. Never print resolved
  Compose configuration, bearer tokens, Telegram tokens or internal keys.
- .archive preserves previous work, including a private legacy POC. Do not
  commit, build, mount or delete it. The original mmosh experiment is untouched.
- Never delete Docker volumes. New state and Omega memory have separate volumes.
- One Telegram poller per token. Run doctor before up; a remote poller cannot
  be ruled out by local Docker inspection. A Telegram 409 must stop the poller.
- Backend Actions are proposals, not permission or proof of execution. Only
  cached backend proposals may be published; the backend rechecks its rules.
- Never simulate human taps, forge confirmations, mark a proposed effect done,
  or turn model text/memory into account authority. Unsupported effects wait.
- Keep synthetic tests distinct from live Telegram/model/backend results.
- TG_PUBLIC=on accepts all human private DMs through one central Telegram poller.
  Each chat has a separate ledger, native process, history and Chroma directory.
  Never start a Telegram poller per model worker or route one chat to another.
  Public mode is a shared QA-account demo; Ki's backend account context remains
  shared and must be disclosed. The model-call daily cap is global across chats.
- Public memory adapters must match pinned v0.1.23 exactly and fail closed on
  source drift. Run scripts/public_smoke.py with the isolated test image after
  changes to native session startup, history, sandbox or Chroma paths.
- Keep scheduled checks running quietly. Notify on material backend changes,
  approval requirements or a new problem needing attention; never on rewritten
  waiting prose. Deduplication must survive restarts. Unchanged waiting checks
  use read-only calls and no model budget; preserve the existing model caps.
- Show best-effort Telegram typing only during foreground owner requests.
  Stop it on reply/wait/pause/failure and bound its lifetime; background checks
  must not show activity. A denied model request needs honest quota feedback.

Checks: `python3 -m unittest discover -s tests -v`, `python3 bot.py check`,
`python3 bot.py doctor`. No credentials are needed for unit tests.
