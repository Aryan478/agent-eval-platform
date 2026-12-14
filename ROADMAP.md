# 7-day plan (Thu 10 Dec to Wed 16 Dec)

Scope is deliberately cut so it can finish in a week. PostgreSQL, Redis and Kubernetes are
optional extras: skip them unless every day below is done. Never cut the sandbox, scoring,
tracing, the gate, or the write-up.

| Day | Goal | Done when |
|---|---|---|
| **1 Thu** | Foundation | DONE: pipeline, 14 validated tasks, guardrail, sandbox, parallel runner, store, metrics, gate, dashboard, 55 tests, CI file |
| **2 Fri** | First real numbers | On your machine: install Docker, run `validate --sandbox docker`, then run a real model (`--model anthropic`). Fix prompt or parsing issues the live API reveals. You have a first real pass rate, cost and failure breakdown. |
| **3 Sat** | Real tasks | Grow to 30-40 tasks. Best source: real bug-fix commits from small open-source Python libraries. For each, the parent commit is the buggy repo, the tests added by the fix are the hidden tests, the issue or commit message is the issue text. Write a small importer that emits the JSON schema in the README, and check every task with `validate`. |
| **4 Sun** | Ablations | Run each variant with `--repeats 3` to see variance: feedback on/off, step budget 1/2/4, retrieval (`rank_files`) vs showing all files, two prompt variants, two models if you can afford it. Record pass rate with CI, cost per solved, tokens. |
| **5 Mon** | Hardening | Make Docker the default for real-model runs. Add 5 to 8 prompt-injection tasks (issue text with hidden instructions) and report how often the guardrail catches them. Add flaky-test detection (run passing patches twice). |
| **6 Tue** | CI and publish | Commit a baseline from a real run, switch the CI job to the real model on a small cached subset, push to GitHub, confirm the gate blocks a deliberately worse change. Polish the dashboard. |
| **7 Wed** | Write-up | 1,000-word technical post with the ablation table and an honest failure analysis, a 3-minute demo recording, final README pass, resume bullets, interview story bank (below). |

## Interview story bank (fill in with your real numbers)

- **Sandboxing:** why a subprocess is not a security boundary, what Docker flags you used
  (no network, read-only mount, memory/CPU/pids limits, non-root, dropped capabilities) and what
  still could go wrong.
- **Prompt injection:** the three layers (untrusted-data fencing, flagging, AST guardrail) and
  one injection the guardrail missed, if you find one.
- **Measurement honesty:** why 13/14 vs 12/14 is not a real difference, what the confidence
  interval says, how many repeats you ran and why.
- **Cost control:** per-task budgets, cost per solved task, what the retry loop costs versus buys.
- **Failure handling:** what happens when the model API is down (retry, then `PROVIDER_ERROR`),
  when the tests hang (hard timeout), when the model returns nothing (`NO_PATCH`).
- **A regression the gate caught:** screenshot and explanation.

## Resume bullet template

> Built a sandboxed evaluation pipeline for coding agents (Python, Docker, SQLite, GitHub Actions):
> parallel runs on N real bug-fix tasks, AST guardrails against prompt injection, per-task
> regression gate with confidence intervals. Measured X% resolve rate at $Y per fix; ablations
> showed the test-feedback loop added Z points.

Only use numbers you actually measured.
