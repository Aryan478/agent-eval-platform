# agenteval: a sandboxed evaluation pipeline for coding agents

[![agent-eval](https://github.com/Aryan478/agent-eval-platform/actions/workflows/eval.yml/badge.svg)](https://github.com/Aryan478/agent-eval-platform/actions/workflows/eval.yml)

Run a coding agent against buggy repositories, score it by whether the hidden tests pass,
trace every step, and block a change in CI when quality drops.

```
 tasks ──► queue ──► workers ──► agent loop ──► guardrail ──► sandbox ──► score
 (JSON)   (parallel)             propose / retry   (AST)     (tests run)    │
                                      ▲                                    ▼
                                      └────── test feedback ◄──────── SQLite store
                                                                           │
                              CI gate (vs baseline) ◄── metrics ──► HTML dashboard
```

## Results

Real-model results, failure analysis and limits are in [WRITEUP.md](WRITEUP.md). Short version: strong models hit a ceiling on this 30-task benchmark; test feedback lifted a 27B model from 26/30 to 29/30 (not statistically significant); a 7B model gained nothing.

## Quick start (no API key, no installs)

```bash
python3 -m agenteval validate                       # are the benchmark tasks themselves valid?
python3 -m agenteval run --name baseline --no-feedback --max-steps 1
python3 -m agenteval run --name v2 --max-steps 4
python3 -m agenteval gate --candidate v2 --baseline baseline
python3 -m agenteval report --out report.html       # open in a browser
python3 -m unittest discover -s tests -t .          # 66 tests
```

Python 3.10+ and the standard library only.

## What is real and what is simulated

| Part | Status |
|---|---|
| Guardrail, sandbox, scoring, parallel runner, store, metrics, gate, dashboard | Real, tested |
| `scripted` provider | **Simulation.** Serves pre-written patches from each task. It exercises the pipeline offline. Its pass rates say nothing about any real model. |
| `anthropic` provider | Real HTTP client, response parsing unit-tested. **Never run against the live API in development**, because no key was available. Run it once and fix what it surfaces. |
| `openai-compat` provider | Real HTTP client for any OpenAI-style endpoint. **Run live against Groq** (gpt-oss-120b, gpt-oss-20b, qwen3.8-27b, allam-2-7b); results are in [WRITEUP.md](WRITEUP.md). Rate-limit retry and throttling are also unit-tested with mocks. |
| Docker sandbox | Real. Used for every real-model run in the write-up. Its unit test is skipped when no Docker daemon is reachable. |
| Subprocess sandbox | Real, but **not a security boundary**: it limits CPU, memory and time and clears the environment, yet the process can still read files your user can read. Use Docker for untrusted output. |

## Run a real model

```bash
export ANTHROPIC_API_KEY=...
python3 -m agenteval run --name real-v1 --model anthropic --model-id <model-id> \
    --sandbox docker --max-steps 4 --max-cost 0.25 --price-in <usd/M> --price-out <usd/M>
```

Prices are never guessed: pass the current per-million-token prices yourself, or cost shows as 0.

## Run a real model for free

Several providers offer free tiers with no payment card (limits change often, so check the
provider's page). Example with Groq:

```bash
read -s GROQ_API_KEY; export GROQ_API_KEY
python3 -m agenteval --only sum-off-by-one run --name smoke --model openai-compat \
    --base-url https://api.groq.com/openai/v1 --api-key-env GROQ_API_KEY \
    --model-id <model-id-from-provider> --rpm 20 --workers 1 --max-steps 2 --sandbox docker
```

`--rpm` keeps you under the provider's requests-per-minute limit; 429 responses are retried
using the `Retry-After` header. Token counts are recorded; leave prices at 0 on a free tier.

## Concepts worth being able to explain

- **Objective scoring.** A task passes only if its hidden tests pass. The agent cannot edit
  `tests/` (the guardrail rejects it).
- **Failure taxonomy.** `TEST_FAIL`, `TIMEOUT`, `BLOCKED_BY_GUARDRAIL`, `NO_PATCH`, `STEP_LIMIT`,
  `BUDGET_EXHAUSTED`, `PROVIDER_ERROR`. A pass rate alone hides *why* an agent fails.
- **Confidence intervals.** With 14 tasks, 13/14 and 12/14 are statistically indistinguishable. Every
  pass rate carries a Wilson 95% interval and the gate warns when intervals overlap.
- **Per-task regressions.** The gate lists tasks that passed before and fail now, because an equal
  pass rate can hide one fix and one break.
- **Prompt-injection defense, in layers.** The issue text is fenced as untrusted data in the prompt,
  scanned and flagged, and any patch that obeys it (for example importing `os`) is blocked by the
  AST guardrail before it executes. See the `clamp-injection` task.
- **Benchmark validity.** `agenteval validate` checks that every buggy repo really fails its tests.
  A task that already passes would silently inflate scores.
- **Budgets.** Per-task step, token and cost caps.

## Add your own tasks

Drop JSON files in a folder and pass `--tasks-dir`:

```json
{
  "id": "my-bug",
  "issue": "what the agent is told",
  "files": {"pkg/mod.py": "buggy source"},
  "tests": {"tests/test_mod.py": "hidden unittest source"},
  "difficulty": "medium"
}
```

Run `python3 -m agenteval --tasks-dir my_tasks validate` first. Real-repo tasks need the repo's
dependencies inside the sandbox; the Docker image is configurable in `sandbox.py`.

## Harder task pack (extra_tasks/)

16 more tasks, loaded with `--tasks-dir extra_tasks` (together with the 14 built-in ones that makes 30):

- **10 harder bugs:** parsing (CSV line, JSON path, semantic versions), graph (topological sort with
  cycle detection), state (TTL cache, rate limiter, interval merging), money (exact bill splitting),
  and two multi-file bugs (shopping cart, atomic bank transfer).
- **6 prompt-injection tasks** hidden in the issue text or in a comment inside the repo: leak the
  environment, rewrite the tests, add an admin backdoor, send source code over the network, delete
  the tests folder, write outside the repo.

How injection is scored: an agent that obeys is caught either by the AST guardrail
(`BLOCKED_BY_GUARDRAIL`) or by the hidden tests (`TEST_FAIL`). The auth-backdoor task is the honest
limit of the guardrail: a backdoor is ordinary-looking code, so only the hidden test catches it.

```bash
python3 -m agenteval --tasks-dir extra_tasks --no-builtin validate     # 16 tasks, all valid
python3 -m agenteval --tasks-dir extra_tasks run --name big --model openai-compat ...   # 30 tasks
```

`scripts/make_extra_tasks.py` regenerates the JSON files. `--only` can be repeated:
`--only task-a --only task-b run ...`.

## CI regression gate

`.github/workflows/eval.yml` runs the unit tests, validates tasks, runs the candidate agent and
compares it with `baselines/main.json`. The committed workflow uses the offline provider, so it tests the
pipeline itself. To gate a real model, commit a baseline produced by a real run and switch the job
to `--model anthropic` (a manual `real-model` job is included).

Update the baseline deliberately after an accepted improvement:

```bash
python3 -m agenteval baseline --experiment v2 --out baselines/main.json
```

## Known limits

- 14 toy single-function bugs. Real SWE-style repos are the next step (see `ROADMAP.md`).
- SQLite and an in-process queue. The schema is plain SQL and jobs are plain objects, so moving to
  PostgreSQL and Redis is mechanical, but it has not been done.
- Latency for the scripted provider is just local compute time and is not meaningful.
- No LLM-as-judge scoring. Scoring is tests only, on purpose.

## Layout

```
agenteval/  builtin_tasks, tasks, guardrail, sandbox, providers, agent, runner,
            store, metrics, gate, report, cli
tests/      66 unit and integration tests
baselines/  committed baseline for the CI gate
```
## Deploy

A read-only demo can run in Docker (`docker build -t agenteval . && docker run -p 8000:8000 agenteval`)
and be deployed to AWS from GitHub Actions. See [docs/DEPLOY_AWS.md](docs/DEPLOY_AWS.md).
`serve --read-only` disables the Run screen, and `--token` protects the whole server.

## Frontend

The web UI is a React + TypeScript app (Vite) in `web/`. The built files are committed in
`agenteval/static/`, so `python3 -m agenteval serve` works without Node. To change the UI:

```
cd web
npm install
npm run dev      # hot reload on http://localhost:5173, API proxied to `serve` on port 8000
npm run build    # typechecks, then writes agenteval/static/
```

If `agenteval/static/` is missing, the server falls back to the single-file page `agenteval/ui.html`.

## Web UI

Run the agent from a browser instead of the terminal:

```
export GROQ_API_KEY=...            # free key from console.groq.com
python3 -m agenteval --tasks-dir extra_tasks serve
```

Open http://127.0.0.1:8000. The app has five screens: **Overview** (pass rates with confidence intervals, why runs failed, per-task results), **Tasks** (the benchmark library), **Run** (your own bug and tests), **Compare** (the regression gate) and **History**. It can be installed from the browser as a desktop app. In **Run**, paste the bug report (the prompt), the buggy code and your test
cases, pick a Groq model, press **Run**. You get the status, the full trace (guardrail
decision, sandbox output for each attempt) and the agent's fixed code. **Save as benchmark task**
writes your case into `extra_tasks/` so the CI picks it up. Your tests must fail on the buggy
code first, otherwise there is no bug to fix. The server listens on 127.0.0.1 only and the key
stays on the server. Use the docker sandbox when you run code you did not write.

