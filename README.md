# Kiduna Omega Telegram POC

Repository: [mmosh-pit/kiomega-bot](https://github.com/mmosh-pit/kiomega-bot).

A **standalone repository** for an Omega Telegram bot that works through
Kiduna's APIs. Omega, Telegram, its bridge and its memory stay here. The
external API is served by the existing **kinship-agent-be** application;
no separate API repository/service is needed.

Status (28 November 2026): the existing local **@eliomg_test_bot** configuration
reuses the previous POC's Telegram credentials and owner authentication, with
its memory/state volumes preserved. It points to local Ki on port 8001 using
a synthetic account with Guest standing in `the-big-kiduna`. Normal login,
real Ki model response and live-Guide decision retrieval were verified locally.
QA's external Ki API and backend were checked on 27 November: their health,
integration switches, migrations and recent security fixes were present.
Authenticated QA/Telegram testing is pending a QA test integration key.
Publication remains off. Credentials, archives and runtime state are not
included in this repository; a fresh clone requires its own setup.

Quick Telegram checks:

```text
/dunas
Ask Ki: introduce yourself in one sentence
/goal the-big-kiduna Help me understand the next allowed step for this local test account. Ask Ki for guidance, retrieve Guide decisions, explain any missing membership or approval, and wait without publishing.
/status
/pause
```

For the synthetic local account, the first command should list `the-big-kiduna`.
On QA it lists the configured account's authorized DUNAs. A decision with no Actions is
a valid hold; this fixture does not grant a paid membership or Mage authority.
`/status` now includes `goal.progress`: successful empty checks have an
`observation_count` and `last_observed_at`, Ki chat has `last_ki_request`, and
Guide decisions have `last_decision` plus `decision_count`. The separate
`recommended_next_step` describes the saved stage. Three consecutive checks
with unchanged results and no intervening decision/wait pause the goal; this
prevents an inspect loop from spending the remaining model budget. `/resume`
keeps the saved goal and counters, resetting only the repeated-check streak.

Live local check on 26 November: an owner-created goal was found repeating
Action reads without requesting a decision. After the progress/prompt fix and
a runtime rebuild, the same saved goal resumed, requested one actual live-Guide
decision, received zero Actions, and entered a 15-minute wait. No Actions were
published. This verifies a real decision and wait after restart; it does not
verify execution or a human approval flow. The loop/metadata regressions are
covered by the bot's unit tests.

Background notifications compare stable backend facts, not the model's waiting
text. Unchanged results, record order and routine check timestamps stay quiet;
notification fingerprints survive restarts. New/changed Actions, confirmation
requirements, blockers and connection failures/recovery can notify the owner.
Explicit owner commands and questions still receive replies. `/status` includes
the latest waiting reason without sending it as an unsolicited message.

During a wait the bridge performs read-only backend checks every 15 minutes
through Omega v0.1.23's normal channel polling loop. Unchanged checks need no
model calls and continue even when its model-call quota is exhausted. Changed
facts can wake Omega to replan within the existing daily/goal budgets. No
credentials, quotas or publication permissions are changed by this behavior.
`/pause` still stops the goal's automatic checks.
After deployment, a real scheduled check completed with the same active goal,
no automatic notification, and unchanged counters at 20 goal calls and 24
daily model calls. Sixty unit tests cover the bridge, notifications and typing;
approval/change alerts use synthetic records in those tests.

Telegram shows its native typing indicator while an accepted owner request is
being processed by Omega/Ki, including slow API calls. It refreshes every four
seconds, ends on the reply/wait/pause/error, and expires after at most three
minutes. Typing failures do not prevent the real response. Background checks
stay quiet and never show typing. When a model-call limit prevents processing,
the bot replies once with the limit instead of showing a misleading indicator;
use `/status` to see usage. Slow `/dunas` and `/reconcile` commands also show
activity while fetching their result.
See [Ki's local test instructions](https://github.com/mmosh-pit/kinship-agent-be/blob/dev/docs/EXTERNAL-AGENT-API.md#prepared-local-test-25-november-2026)
for service startup, login refresh, test evidence and limitations. Stop model
calls/polling with `python3 bot.py down`; this preserves all Docker volumes.

## What this bot does

Give it a goal in a private Telegram DM:

```text
/goal lunchbreakers Find suitable next steps for preparing a local chapter
```

The DUNA is an argument, not a hard-coded integration. A later goal can name
another DUNA. The configured Kiduna account's permissions still apply.
`KIDUNA_ALLOWED_DUNAS` can optionally narrow the bot to a comma-separated list;
empty means any DUNA the backend authorizes. One owner and one open goal per
bot instance, with no automatic account/DUNA switching by the model.

Omega can inspect current Action receipts, keep/revise a plan, ask the DUNA's
Guide for Actions, select supported proposals, publish them to Kiduna's
existing Action Center, and check their real status on scheduled wakes.
It keeps native history and Chroma memory, and can remember/retrieve fallible
lessons. Goals, plans, call counts and write receipts also live in a separate
durable ledger, so recovery does not depend on the model remembering correctly.

**The existing decisions API proposes Actions; it does not execute them.**
The first supported write adapter is `POST /internal/guide-steps`: an actual
Action record is created in Kiduna, with the backend's fresh rule check and
confirmation request. Binding work waits for the person/role in Kiduna. The
bot never calls approve/accept/control as if it were a human tap. It does not
implement arbitrary effect executors, send from user accounts, join chapters,
grant roles or pay money. Once the app's existing flows carry out a step, Omega
can observe that receipt and adapt. Publishing is never reported as performing
the proposed payload. Further executors must be added explicitly against their
actual backend contracts.

This is an external agent interface to Kiduna. It does not replace or change
Ki chat. Telegram is the interaction surface for this experiment.

## Set up and start

Recommended remote connection: `kinship-agent-be` now serves the versioned
external API in its existing Ki deployment. See the
[API setup guide](https://github.com/mmosh-pit/kinship-agent-be/blob/dev/docs/EXTERNAL-AGENT-API.md).
There is no separate gateway
repository or API service. Configure only these values on the bot:

```dotenv
KIDUNA_API_URL=https://your-existing-ki-origin.example
KIDUNA_TOKEN=your-own-scoped-kiduna-integration-key
KIDUNA_WRITES=off
KIDUNA_INTERNAL_KEY=
```

The internal key stays on the API host. `KIDUNA_API_URL` takes precedence over
the legacy direct connection below. The new `kiduna ask` operation sends an
actual authenticated Ki chat turn and returns its answer and Action cards.
It can be used for a current owner question without a goal. Ki chat applies
its normal billing, memory and existing workflow rules; the bot's write switch
controls explicit Action publication, not the effects of a separate Ki chat
turn. The API host has independent chat/publish switches. It needs configured,
running backend services; no real connection is claimed from static tests.

QA origins are `https://api.agent.kiduna.dev` for `KIDUNA_API_URL` and
`https://api-backend.kiduna.dev` for account login and integration-key management.
Issue a key using the existing backend's
[private CLI](https://github.com/mmosh-pit/kinship-backend/blob/dev/scripts/integration_keys.py).
The usual test scopes are `dunas.read`, `actions.read`, `decisions.request`,
`requests.read` and optionally `chat.send`. Keep `actions.publish` excluded for
the initial experiment. Chat requires an unrestricted key and follows normal
Ki workflows. A normal login token is also supported. Integration keys remain
limited by their owner's current backend permissions and any DUNA restriction.

Requirements: Python 3.10+, Docker Desktop/Compose, your own Telegram bot and
a provider API account. Python tooling and the bridge use the standard library.

```sh
git clone https://github.com/mmosh-pit/kiomega-bot.git
cd kiomega-bot
python3 bot.py setup
```

Setup asks for the provider, exact model ID, bot token, API key and your numeric
Telegram user ID. Only that ID's **private DMs** are accepted; usernames,
groups, forwarded identity claims and other people do not grant access.
There is no auth secret to paste into a Telegram conversation. Setup creates
private `.env` and `.local/bridge-key`, and never overwrites existing credentials.

When available, edit `.env` locally:

```dotenv
KIDUNA_BACKEND_URL=https://your-test-backend.example
KIDUNA_KI_URL=https://your-test-ki.example
KIDUNA_TOKEN=your-dedicated-test-person-bearer-token
KIDUNA_INTERNAL_KEY=your-test-backend-graph-internal-key
KIDUNA_WRITES=off
KIDUNA_ALLOWED_DUNAS=
```

URLs are origins without paths, queries or credentials. A backend on your Mac
is reached inside Docker at `http://host.docker.internal:<port>`, not localhost.
Use HTTPS for remote services. Ki resolves integration keys through the backend's
private resolver; normal login tokens are validated through `GET /is-auth`.
A Telegram identity is never a Kiduna login. A changed Kiduna
account cannot inherit an existing goal. Token refresh for the same account
is supported by editing `.env` and recreating the containers.

For legacy direct mode only, the internal key is the existing backend's broad server credential. It is
needed only to publish/reconcile Guide steps and stays in the isolated bridge;
Omega gets neither this key nor the Kiduna token. Use a test deployment and
test account. No new backend authentication route is introduced.

```sh
python3 bot.py check
python3 bot.py doctor
python3 bot.py up
python3 bot.py status
```

`doctor` checks private files, provider/model configuration, active local Docker
token/volume conflicts and the bot's Telegram webhook. It does not delete a
webhook or stop another deployment automatically. Stop any remote/non-Docker
poller using this token too. A Telegram 409 stops this POC's polling.
Run `up` through this launcher so the preflight checks are not skipped.

## Test it in Telegram

1. Send `/start`, then an ordinary greeting. The deterministic help should
   appear, then Omega should answer the greeting. Model startup/local embeddings
   can take time on the first launch.
2. Send `/dunas` to check which DUNAs the configured test account can use.
3. Start `/goal <duna-id> <objective>`. With writes off, inspect the returned
   proposals and `/status`. Missing configuration should hold the goal with
   an explanation rather than fabricate backend results.
4. To exercise the write path, set `KIDUNA_WRITES=on` locally and run
   `python3 bot.py up` again. Resume with `/resume`. Verify the exact resulting
   Action/card in the test account's Kiduna Action Center.
5. Use an Action that needs confirmation. Confirm it **in Kiduna**, after
   reviewing it. The bot should wait while the backend says it is pending,
   then observe the changed status. It cannot approve itself in Telegram.
6. Stop/restart the POC between steps. `/status` should retain the goal, plan,
   counters and receipt IDs. Test `/pause`, `/resume` and `/cancel`; they are
   deterministic bridge controls, not requests the model can ignore.

`/status` reports goal state, plan, cached proposals, observed backend receipts
and usage counters. `/reconcile` only reads an interrupted publish's exact
idempotency receipt; it never repeats the write. A missing receipt stays held.
Cancelling does not undo an Action already accepted by the backend. An in-flight
HTTP call may finish after pause/cancel; its receipt is retained and the goal is
not automatically resumed. An unresolved write must be reconciled before a new
goal can replace it.

Scheduled review is every 15 minutes. Defaults: at most **24 model calls per
UTC day, 40 per goal, 6 decisions requests and 8 published Actions per goal**.
Provider retries are disabled; each model call has a 40-second timeout and
1,400-output-token cap. Decision API calls incur their own server model usage;
these limits are not a dollar cap. Reaching a cap stops additional calls; inspect
`/status`. Paused/uncertain/ended goals and future waits spend no scheduled model
calls. A short owner conversation can use up to four bounded continuation calls.
Repeated unchanged backend status does not generate periodic notifications.

```sh
python3 bot.py logs    # bridge logs only; no message bodies or credentials
python3 bot.py down    # stops both services; preserves containers and volumes
```

Stop between experiments to stop model calls. Never run `down -v`, volume prune
or the old POC concurrently with the same Telegram token.

## Architecture

```mermaid
flowchart LR
  T[Owner's Telegram DM] <--> B[Private bridge]
  O[Omega v0.1.23 loop and Chroma] <--> B
  B <--> L[(Persistent goal and receipt ledger)]
  B --> K[Existing Ki /v1 API]
  K --> A[Existing backend Actions API]
  B -. Legacy direct mode only .-> A
  A --> C[Kiduna Action Center and confirmations]
```

- `omega/`: v0.1.23 channel/provider/MeTTa skill plugin. The provider wrapper
  permits only `kiduna`, `remember` and `query`, one command per iteration.
  All application HTTP routes, identity, proposal contents and publish keys
  are selected by bridge code, never a model-supplied URL or payload.
- `bot_bridge/`: private Telegram transport, fixed API adapters, durable SQLite
  state and usage limits. It authenticates application calls as the configured
  test person; the internal write is fixed to that person's current goal scope.
- Separate Compose project `kiduna-omega-bot`; no published bridge ports,
  Docker socket, application DB or existing POC memory mount. The bridge is
  authenticated by a local capability secret; no general HTTP/proxy endpoint.
- Separate volumes: `kiduna-omega-bot_memory` and `kiduna-omega-bot_state`.
  These are single-owner experimental data stores, not application storage.

The long-term behavior being evaluated is persistent goal pursuit, plan
revision from real receipts, continued work after restart and experience recall.
The ledger provides authoritative durability; Omega supplies its native loop,
planning and retrieval memory. This does not train model weights or let a
remembered lesson rewrite application rules.

## Verification and current limits

```sh
python3 -m unittest discover -s tests -v
python3 bot.py check
docker build --target omega -t kiduna/omega-telegram-poc:v0.1.23 .
python3 scripts/native_smoke.py
docker build --target bridge -t kiduna/omega-kiduna-bridge:poc .
python3 scripts/bridge_smoke.py
```

Unit/contract tests use synthetic Kiduna and Telegram transports, real SQLite,
restart/failure injection, quotas and account/approval checks. The offline
native smoke runs the real pinned Omega/MeTTa loop and plugin with scripted
commands through `kiduna`, `remember`, `query` and reply. It has no external
network, real credentials, app data or persistent Docker volumes. It verifies
plumbing, including native REMEMBER-SUCCESS and retrieval of the saved marker,
not model autonomy or live backend compatibility. Fresh memory startup creates
the Chroma target directory and sets CHROMA_DB_PATH explicitly (the image's
default `/PeTTa/chroma_db` symlink otherwise dangles on an empty memory mount).
The separate bridge smoke checks the packaged HTTP authentication, readiness
and operation allowlist offline. Both Docker stages
have been built. Local Telegram/model and Ki tests are recorded above;
QA end-to-end testing remains pending a QA test integration key.

The original direct-mode contracts were checked against:

- `kinship-agent-be` commit `684c45ba6ae6f7ec24c2f82f795d86bcc7697baa`:
  `app/api/decision_actions.py`, `app/core/auth.py`,
  `app/services/guide_join.py`, `docs/DECISION-ACTIONS.md`.
- `kinship-backend` commit `eed418593355145e84874978908baa27e9903309`:
  `src/routes/guide-steps.ts`, `activity-actions.ts`, `dunas.ts`,
  `src/services/guide-steps.ts` and `activity-actions-internal.ts`.
- The locally cached `singularitynet/omega:v0.1.23` image, digest
  `sha256:a258d30a92b58b8b4bc104605ee57f20b2c2527b2a9ac3532186057098619f3b`,
  including its actual plugin API, loop, skill parser, provider registry and
  sandboxed entrypoint. See the [tagged upstream plugin reference](https://github.com/singnet/Omega/blob/v0.1.23/docs/reference-plugin-api.md).

The earlier embedded backend/web experiment was rolled back before this
standalone bot was built. Its POC files and patches remain in the original
developer's private `.archive/`, excluded from Git and Docker builds. The old
POC container was stopped and its memory volume preserved. The original
experiment was left intact. The current external API and integration-key
implementation live in the existing Ki and backend repositories; this
repository contains only the bot, bridge, Omega plugin and synthetic tests.
