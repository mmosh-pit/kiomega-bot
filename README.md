# Kimega's Omega runner

Repository: [mmosh-pit/kiomega-bot](https://github.com/mmosh-pit/kiomega-bot), branch `dev`.
Used by kinship-agent-be (Ki) as the submodule `omega/`.

Kimega is Kiduna's Omega System Actor. Ki, the Hive Mind Guide and the Dunathon
Guide hand it a bounded job; Kimega sends Omega one task through this runner and
gets one result back. The first experiment here (a public Telegram bot that
drove Ki through its external API) is on `main`; it is not used any more.

## What a job can do

One native [Omega](https://github.com/singnet/Omega) v0.1.23 process per job, as
the `nobody` user, with its own folder. Omega's model may only:

- return the result (`kiduna`): text and the evidence ids it used;
- with a notebook: `query` it and `remember` a short lesson (the person's own
  Omega notebook in one place, kept between jobs);
- in the weigh mode: run the logic engine (`weigh`, one NAL `|-` or PLN `|~`
  expression over statements with `(stv frequency confidence)`). The engine's
  own results are recorded and returned beside the answer.

No shell, files, web, messages or Ki calls. Every command is checked in
`plugin/boundary.py` before Omega runs it. The model key stays inside Omega's
local proxy; no job process holds it.

## API (private: Ki's Docker network, or 127.0.0.1 locally)

All calls need `Authorization: Bearer $OMEGA_RUNNER_KEY`.

- `POST /jobs` `{run_id: "omega:<32 hex>", task, contexts: [{ref, revision, text}],
  mode: "think"|"weigh", notebook: <64 hex>|null, max_calls?, max_output_tokens?, timeout_seconds?}`
  runs one job and answers with `{status, text, source_refs, calls, seconds,
  notebook?, weighing?, reason?}`. Status: completed, failed, limited, unknown,
  cancelled, busy, refused.
- `DELETE /jobs/<run_id>` stops a running job.
- `GET /health` engine, model, running jobs.

## Run it

```sh
docker build -t kimega/omega-runner:dev .
docker run -d --name kimega-omega -p 127.0.0.1:8030:8030 -v kimega-omega-data:/data \
  -e OPENAI_API_KEY -e OMEGA_RUNNER_KEY -e OMEGA_MODEL=gpt-6-luna -e EMBEDDING_PROVIDER=OpenAI \
  kimega/omega-runner:dev
```

Ki needs `OMEGA_RUNNER_URL` and `OMEGA_RUNNER_KEY` in its `.env`. Notebooks
live in the `/data` volume; keep the same embedding provider once they exist.

## Checks

`python3 -m unittest discover -s tests` (no credentials, no Docker).

The `website/` folder is the Kimega content site (kimega.bot), unchanged.
