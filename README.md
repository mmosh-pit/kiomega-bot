# Kimega's Omega runner

This repository lets **Kimega**, Kiduna's AI Actor for Omega, give
[Omega](https://github.com/singnet/Omega) one small, bounded task at a time and
get one checked answer back.

It is a small private web service in one Docker container. Only Ki (the
`kinship-agent-be` server) calls it. People never call it directly.

**Ki's half** (the Kimega System Actor, its `omega_run` tool, and this repository
as Ki's `omega/` submodule) is on the `feature/omega` branch of
`kinship-agent-be`. It is not merged into Ki's `dev` branch yet.

> **Before 1 Dec 2026 this repository held a Telegram bot.** Kiduna no longer uses it.
> Its last version is commit [`8ed6162`](https://github.com/mmosh-pit/kiomega-bot/tree/8ed6162).
> The `website/` folder (kimega.bot) did not change.

---

## In one minute

| Question | Answer |
|---|---|
| Who uses it? | Ki's server only. Ki runs it as a private container next to itself. |
| When is it used? | A person asks Ki, the Hive Mind Guide or the Dunathon Guide to "use Omega". Ki starts the Kimega System Actor, and Kimega sends Omega one task through this runner. |
| What can Omega do in a task? | Think through the evidence it was given. Look things up in, and add to, that person's own notebook. In the weigh mode, run Omega's logic engine. |
| What can Omega never do? | Use a shell, files, the web or messages. Call Ki. Read anyone else's notebook. See the model key. |
| What comes back? | Omega's answer, the evidence it cited, the logic engine's own numbers (weigh mode), and the facts of the run: status, model calls, seconds. |
| Where does the data stay? | Each person's notebook is a folder in the container's `/data` volume. Nothing else is kept. |

---

## How it fits together

```mermaid
flowchart LR
    P["Person"] -->|"Use Omega to ..."| K["Ki, or the Hive Mind / Dunathon Guide"]
    K -->|starts| A["Kimega<br/>(System Actor in Ki)"]
    A -->|"POST /jobs<br/>one task + evidence"| R["This runner"]
    R -->|"one Omega process<br/>per task"| O["Omega v0.1.23"]
    O -->|"model calls through<br/>Omega's key proxy"| M["OpenAI model"]
    O -->|answer| R
    R -->|result| A
    A -->|"checked answer"| K
    K --> P
```

---

## A real example

This ran on a laptop on 1 Dec 2026. A member typed in the Ki chat:

> Use Omega to weigh this: should we show the new Alliance page at Friday's
> demo? 3 of 4 team testers liked it, but 2 of 6 outside members could not find
> the Join button.

What happened:

1. Ki saw "use Omega" and started Kimega. The chat showed a waiting line:
   *"Kimega: should we show the new Alliance page at… 1 of 3"*.
2. Kimega sent this runner one task: the question, the evidence, the mode
   `weigh`, and the id of this member's notebook.
3. Omega looked in the member's notebook for earlier notes.
4. Omega wrote each piece of evidence as a statement with a strength and a
   confidence: 3 of 4 became `(stv 0.75 0.4)` and 4 of 6 became `(stv 0.667 0.4)`.
5. Omega's logic engine merged them:
   **"the Alliance page is ready for Friday's demo": strength 0.71, confidence 0.57.**
6. Omega wrote its answer and kept one short lesson in the member's notebook.
7. Kimega checked the answer. Ki told the member what the evidence supports,
   what is only a guess, and the next step. Kimega's advice: *"Don't show the
   Alliance page unchanged."* The next step: *"Make Join easier to spot, then
   ask a few outside members to find it without guidance before Friday."*

It took 42 seconds and 5 model calls.

---

## The two modes

| Mode | Use it when | What Omega may do | Model calls (default / most) |
|---|---|---|---|
| `think` | Comparing options, explaining, planning from evidence | Answer; use the notebook | 4 / 8 |
| `weigh` | The evidence points different ways and the person asks "how sure can we be?" | Answer; use the notebook; run the logic engine | 6 / 8 |

In the weigh mode, the logic engine always answers before Omega may write its
answer. Every number the engine returns is recorded by the runner and sent back
next to the answer. Kimega is told to show only those recorded numbers, and
never to present a number from Omega's own text as the engine's.

If the two statements are about different things, the engine has nothing to
merge, and Omega must say so. That is a correct answer, not an error.

---

## The notebook

- **One notebook per person per place.** A member's Ki chat, their Hive Mind
  chat and their Dunathon chat each have their own notebook, kept between visits.
- **Ki chooses the notebook, not the model.** Ki sends a 64-character id made
  from the person and the place. Omega's model cannot pick or open another one.
- **What goes in:** Omega's history with that person, and short lessons such as
  what was decided and why, what failed, and what to check next. Omega is told
  never to keep personal details, contact details or secrets.
- **Where it lives:** `/data/notebooks/<id>` in the container's volume.
  **Deleting the volume deletes everyone's notebooks.**
- **A task with no notebook** (`"notebook": null`) gets a fresh folder that is
  deleted when the task ends. Nothing is kept.
- **One task at a time per notebook.** A second task for the same notebook gets
  `busy` until the first one ends.

---

## What a task can and cannot do

Omega's model answers with commands. The runner checks every command before
Omega runs anything. Only these four exist:

| Command | What it does | When it is allowed |
|---|---|---|
| `kiduna {"text": ..., "source_refs": [...]}` | The answer. Ends the task. | Always. In the weigh mode, only after the engine has answered. |
| `query <short phrase>` | Search the person's notebook | Only when the task has a notebook |
| `remember <short lesson>` | Keep a lesson in the person's notebook | Only when the task has a notebook |
| `weigh <expression>` | Run the logic engine on two statements | Only in the weigh mode |

Anything else in the model's reply is dropped and never run. There is no shell,
file, web, message or Ki command. Omega may cite only the evidence ids it was given.

## How it is kept safe

- **One checkpoint.** `plugin/boundary.py` checks every reply from the model
  before Omega acts on it. A `weigh` expression must follow a strict grammar:
  one `|-` (NAL) or `|~` (PLN) expression over statements that carry
  `(stv frequency confidence)`. No other MeTTa can be written.
- **One process per task.** Each task runs as its own Omega process, as the
  user `nobody`, in its own folder. Omega's file policy (Landlock) lets it write
  only there.
- **No key in the task.** The model key lives only inside Omega's local key
  proxy (nginx). The runner removes it from its own environment at start-up.
  No task process ever holds it.
- **Hard limits.** Model calls, reply size, time and evidence size are capped
  per task (see Limits).
- **Quiet logs.** The runner logs only the method, path and status of each
  request, never the task text. The `OMEGA_KEEP_LOGS=on` setting keeps full
  Omega output for testing; it holds task text, so keep it off on servers.
- **Private.** It has no public address. Ki reaches it on its Docker network
  (dev server) or on 127.0.0.1 (a laptop), with a secret key.

## Limits

| What | Default | Most allowed |
|---|---|---|
| Model calls per task | think 4, weigh 6 | 8 |
| Reply size per model call (reasoning and reply share it) | 4,000 tokens | 4,000 tokens |
| Time per task | 110 s (Ki asks for 75 s) | 170 s, plus 40 s for Omega to start |
| Task text | | 8,000 characters |
| Evidence | | 20 items; 16,000 characters each; 24,000 in total |
| Unusable replies before a task fails | think 2, weigh 3 | |
| Tasks at the same time | 2 (`OMEGA_MAX_JOBS`) | |

When a limit is reached, the task ends with the status `limited` or `failed`,
and the runner says why. A weighing done before the limit is still returned.

---

## Run it on your computer

You need Docker (the Omega base image is about 6 GB) and an OpenAI API key.

**1. Make your settings file**

```sh
cp .env.example .env
chmod 600 .env
openssl rand -hex 32      # copy this into OMEGA_RUNNER_KEY
```

Open `.env` and fill in `OPENAI_API_KEY` and `OMEGA_RUNNER_KEY`.

**2. Build the image**

```sh
docker build -t kimega/omega-runner:dev .
```

**3. Start it**

```sh
docker run -d --name kimega-omega --restart unless-stopped \
  -p 127.0.0.1:8030:8030 \
  -v kimega-omega-data:/data \
  --env-file .env \
  kimega/omega-runner:dev
```

**4. Check that it is up**

```sh
KEY=$(grep '^OMEGA_RUNNER_KEY=' .env | cut -d= -f2)
curl -s -H "Authorization: Bearer $KEY" http://127.0.0.1:8030/health
```

You should see:

```json
{"ok": true, "engine": "Omega/v0.1.23", "provider": "OpenAI", "model": "gpt-6-luna",
 "embeddings": "OpenAI", "running": 0, "max_jobs": 2}
```

**5. Send one test task**

```sh
curl -s -X POST http://127.0.0.1:8030/jobs \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"run_id": "omega:00000000000000000000000000000001", "mode": "think", "notebook": null,
       "task": "Which matching idea should we test first, and why?",
       "contexts": [
         {"ref": "note:1", "revision": "1", "text": "Idea A: match people by skills. 3 of 5 testers liked it."},
         {"ref": "note:2", "revision": "1", "text": "Idea B: match people by interests. Testers said it felt vague."}]}'
```

The real answer (7 seconds, 1 model call):

```json
{
  "status": "completed",
  "text": "Test Idea A first: 3 of 5 testers liked matching by skills, while testers said interest matching felt vague. This is a small sample, so it suggests a starting point rather than proving A is better. Next, run a focused test of skill-based matching with a larger group and compare feedback against a clearly defined interest-based version.",
  "source_refs": ["note:1", "note:2"],
  "calls": 1,
  "engine": "Omega/v0.1.23",
  "evidence_kind": "model-output",
  "seconds": 7.1,
  "run_id": "omega:00000000000000000000000000000001"
}
```

**6. Connect Ki**

Add these to `kinship-agent-be/.env`, then restart Ki:

```sh
OMEGA_RUNNER_URL=http://127.0.0.1:8030
OMEGA_RUNNER_KEY=<the same key as in this .env>
```

Now ask Ki: *"Use Omega to compare our two matching ideas: ..."*.

**Stop it:** `docker rm -f kimega-omega`. The notebooks stay in the
`kimega-omega-data` volume.

---

## The API

Every call needs the header `Authorization: Bearer <OMEGA_RUNNER_KEY>`.
Without it the answer is `401 {"error": "unauthorized"}`.

### `POST /jobs`: run one task

The call waits until the task ends, then returns its result.

| Field | Needed | What it is |
|---|---|---|
| `run_id` | yes | `"omega:"` plus 32 lowercase hex characters. Unique while it runs. Ki makes it. |
| `task` | yes | The question, why Omega is asked, and what a useful answer looks like. 1 to 8,000 characters. |
| `contexts` | no | The evidence: up to 20 items `{"ref", "revision", "text"}`. `ref` is a short id Omega cites, such as `note:1`. Omega may use only these. |
| `mode` | no | `"think"` (default) or `"weigh"`. |
| `notebook` | no | `null` (nothing kept) or the person's 64-hex notebook id. |
| `max_calls` | no | 1 to 8. Default: think 4, weigh 6. |
| `max_output_tokens` | no | 128 to 4,000. Default 4,000. |
| `timeout_seconds` | no | 10 to 170. Default 110. |

Any other field is refused.

**The result:**

| Field | When | What it is |
|---|---|---|
| `status` | always | See the table below. |
| `text` | completed | Omega's answer in plain words. It is model output: Kimega checks it. |
| `source_refs` | completed | The evidence ids Omega used. |
| `calls`, `seconds` | always | Model calls made, and how long the task took. |
| `engine` | always | `Omega/v0.1.23`. |
| `evidence_kind` | always | `model-output`, or `model-output-with-engine-results` when the engine answered. |
| `notebook` | with a notebook | `{"queries": n, "lessons": n}`: look-ups made and lessons kept. |
| `weighing` | weigh mode | Each engine call: `{"expression", "result"}`, exactly as the engine returned it. |
| `reason` | not completed | Why it did not complete, for example `limit`, `timeout`, `provider`, `reply:weigh_first`. |
| `notebook_may_have_changed` | sometimes | `true` when a task with a notebook was stopped mid-way. |

One `weighing` entry from the real example above (the engine's answer is
shortened here):

```json
{"expression": "(|- ((--> alliance_page ready_for_friday_demo) (stv 0.75 0.4)) ((--> alliance_page ready_for_friday_demo) (stv 0.667 0.4)))",
 "result": "((((--> alliance_page ready_for_friday_demo) (stv 0.7085 0.5714285714285715)) ...))"}
```

**Statuses:**

| `status` | HTTP | Meaning |
|---|---|---|
| `completed` | 200 | Omega wrote its answer. |
| `limited` | 200 | Omega used all its calls or time before an answer. |
| `failed` | 200 | The model could not be reached, its replies were unusable, or Omega stopped. |
| `unknown` | 200 | The task ran past its time and was stopped. |
| `cancelled` | 200 | Stopped by `DELETE /jobs/<run_id>` (the person pressed Stop). |
| `refused` | 400 or 409 | The request broke a rule (`reason` says which). Nothing ran. |
| `busy` | 503 | All workers are busy, or this notebook is in another task. Try again later. |

### `DELETE /jobs/<run_id>`: stop a task

Returns `202 {"status": "cancel_requested"}`, or `404 {"status": "not_running"}`.

### `GET /health`: is it up?

Returns the engine, provider, model, embeddings, running tasks and the most
tasks at once (see step 4 above).

---

## Settings

**This runner** (its `.env`, see `.env.example`):

| Name | Needed | Example | What it does |
|---|---|---|---|
| `OPENAI_API_KEY` | yes | `sk-...` | The model key. It stays inside Omega's key proxy. |
| `OMEGA_RUNNER_KEY` | yes | 64 hex characters | Ki sends it with every call. |
| `OMEGA_MODEL` | yes | `gpt-6-luna` | The model Omega uses. |
| `OMEGA_PROVIDER` | no | `OpenAI` | Omega's model provider. |
| `EMBEDDING_PROVIDER` | no | `OpenAI` | Notebook search. Keep the same choice once notebooks exist. |
| `OMEGA_MAX_JOBS` | no | `2` | Tasks at the same time. |
| `OMEGA_KEEP_LOGS` | no | `off` | `on` keeps each task's Omega output in `/data/logs`. It holds task text: testing only. |
| `OMEGA_STARTUP_SECONDS` | no | `40` | Extra time for Omega to start, on top of each task's time. |

**Ki** (`kinship-agent-be/.env`):

| Name | Example | What it does |
|---|---|---|
| `OMEGA_RUNNER_URL` | `http://127.0.0.1:8030` on a laptop, `http://kinship-omega:8030` on dev | Where the runner is. Without it, Kimega says Omega is not connected. |
| `OMEGA_RUNNER_KEY` | the same key | Sent with every call. |
| `KIMEGA_WEIGH` | not set | The weigh mode is on. Set `off` to take it away. |

---

## On the dev server

To start the runner manually on Ki's dev server, create a private `.env` from
`.env.example` and fill in the OpenAI and runner keys. Ki's Docker network must
already exist as `kinship-network`. From this repository, run:

```sh
chmod 600 .env
docker compose up -d --build
docker compose ps
```

`compose.yaml` starts `kinship-omega` on Ki's Docker network and publishes port
8030 on the server. Restrict access to that port with the server firewall.
Its notebooks stay in the named
`kinship-omega-data` volume. To stop the runner, use `docker compose stop`;
do not remove the volume. Ki needs
`OMEGA_RUNNER_URL=http://kinship-omega:8030` and the matching
`OMEGA_RUNNER_KEY` in its environment, then a restart.

Nothing runs on the dev server yet: Ki's half is on `feature/omega`, and Ki's
dev deploy runs only from Ki's `dev` branch.

Once `feature/omega` is merged into Ki's `dev`, Ki's deploy (`kinship-agent-be`,
`.github/workflows/cd.yml`, job `deploy-dev`) runs this runner only when the
GitHub repository variable **`OMEGA_RUNNER=on`** is set in `kinship-agent-be`.
It is off by default, because the Omega base image needs about 6 GB of disk on
the dev server.

When it is on, each dev deploy:

1. checks out this repository as Ki's `omega/` submodule;
2. builds the image on the dev server;
3. starts the `kinship-omega` container on Ki's Docker network, with no public
   port and the notebooks in the `kinship-omega-data` volume;
4. gives it Ki's OpenAI key and a new random runner key, and gives Ki the
   matching `OMEGA_RUNNER_URL` and `OMEGA_RUNNER_KEY`.

If this step fails, Ki still deploys, and Kimega says Omega is not connected.
The model is `gpt-6-luna` unless the variable `OMEGA_MODEL` says otherwise.
Production does not run it.

---

## Checks

```sh
python3 -m unittest discover -s tests
```

No keys and no Docker needed. The tests cover the command checks
(`tests/test_boundary.py`) and the task rules (`tests/test_jobs.py`).

---

## What is in this repository

| Path | What it holds |
|---|---|
| `runner/server.py` | The private web service: `POST /jobs`, `DELETE /jobs/<id>`, `GET /health`. |
| `runner/jobs.py` | Checks a task, prepares its folder, runs one Omega process as `nobody`, reads the result. |
| `runner/memory_scope.py` | Patches Omega at build time so each task's memory lives in its own folder. |
| `runner/start.sh` | Starts Omega's key proxy, removes the key from the environment, starts the service. |
| `plugin/boundary.py` | The one checkpoint: which commands the model may give. |
| `plugin/kiduna_plugin.py` | The task's channel and model provider: counts calls, applies the limits, records engine results, writes the result. |
| `plugin/job_state.py` | The task's counters. |
| `plugin/kiduna_skill.metta` | The two MeTTa skills: `kiduna` (the answer) and `weigh` (the logic engine). |
| `plugin/prompt-*.txt` | What Omega is told: the base rules, the notebook rules, the weigh rules. |
| `config/job.yaml` | Omega's settings for one task. |
| `config/plugins.yaml` | Loads only the Kiduna plugin. |
| `tests/` | The unit tests. |
| `website/` | The kimega.bot content site. Separate: Vercel deploys it from this folder. |
| `Dockerfile` | Builds on `singularitynet/omega:v0.1.23`. |
| `LICENSE` | The Apache License, Version 2.0. |

---

## Rules for changing it

- **Keep Omega at v0.1.23.** The plugin and the memory patch are written for it.
  Omega v0.2 changed its model-provider interface (`chat(LLMRequest)`); port the
  plugin before moving up.
- **`plugin/boundary.py` is the only door** for the model's commands. Add a
  test there for every new command.
- **Never print or commit keys.** They belong in the private `.env` only.
- **Never delete the `/data` volume.** It holds people's notebooks.
- **Keep `OMEGA_KEEP_LOGS` off** on servers.

---

## When something goes wrong

| You see | Why | What to do |
|---|---|---|
| `{"error": "unauthorized"}` | Wrong or missing runner key | Send `Authorization: Bearer <OMEGA_RUNNER_KEY>`. |
| The container stops at start | `OMEGA_RUNNER_KEY` or `OMEGA_MODEL` is missing | Set both in `.env`. |
| Ki says "Omega is not connected here" | Ki has no `OMEGA_RUNNER_URL` or `OMEGA_RUNNER_KEY` | Set both in Ki's `.env` and restart Ki. |
| `busy`, reason `notebook_in_use` | The same notebook is in another task | Wait for it to end. |
| `limited` | Omega used all its calls or time | Ask a smaller question, or raise `max_calls` (up to 8). |
| `failed`, reason `provider` | The model could not be reached | Check `OPENAI_API_KEY` and `OMEGA_MODEL`. |
| Ki says the weigh mode is not switched on | Ki has `KIMEGA_WEIGH=off` | Remove that line from Ki's `.env`. |

To see what Omega did in a task, start the container with `OMEGA_KEEP_LOGS=on`,
run the task, and read `/data/logs/<run id>.log` inside the container. Turn it
off again afterwards.

---

## License

This repository is licensed under the **Apache License, Version 2.0**. See
[LICENSE](LICENSE). That covers everything in it, including `website/`.

It builds on [Omega](https://github.com/singnet/Omega) by the SingularityNET
Foundation, which is also Apache 2.0. The Docker image starts from Omega's own
image (`singularitynet/omega:v0.1.23`). At build time, `runner/memory_scope.py`
changes where Omega keeps each task's memory. Everything inside Omega's image
keeps its own license.

