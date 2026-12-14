"""Self-contained HTML dashboard built from the store."""
import html
import json

from .metrics import summarize

BADGE = {"PASS": "ok", "TEST_FAIL": "bad", "TIMEOUT": "warn", "BLOCKED_BY_GUARDRAIL": "warn",
         "NO_PATCH": "bad", "STEP_LIMIT": "bad", "BUDGET_EXHAUSTED": "bad",
         "PROVIDER_ERROR": "bad"}


def esc(x):
    return html.escape(str(x))


def badge(status):
    return f"<span class='badge {BADGE.get(status, 'bad')}'>{esc(status)}</span>"


def render(store, path, gate_lines=None, title="Coding-Agent Evaluation"):
    exps = store.experiments()
    data = []
    for e in exps:
        runs = store.runs(e["name"])
        data.append((e, runs, summarize(runs)))
    task_ids = sorted({r["task"] for _, runs, _ in data for r in runs})

    cards = ""
    for e, runs, s in data:
        cfg = json.loads(e["config"])
        cps = f"${s['cost_per_solved']:.4f}" if s["cost_per_solved"] else "n/a"
        cards += f"""<div class="card"><h3>{esc(e['name'])}</h3>
<p class="muted">model <code>{esc(e['model'])}</code> &middot; sandbox {esc(e['sandbox'])}<br>
steps&le;{cfg['max_steps']} &middot; feedback {'on' if cfg['use_feedback'] else 'off'}</p>
<div class="big">{s['rate']:.0%}</div>
<div class="muted">{s['solved']}/{s['n']} solved &middot; 95% CI {s['ci_low']:.0%}&ndash;{s['ci_high']:.0%}</div>
<div class="bar"><i style="left:{s['ci_low']*100:.0f}%;width:{(s['ci_high']-s['ci_low'])*100:.0f}%"></i>
<span style="width:{s['rate']*100:.0f}%"></span></div>
<table class="mini">
<tr><td>Avg steps</td><td>{s['avg_steps']:.1f}</td></tr>
<tr><td>Cost / solved</td><td>{cps}</td></tr>
<tr><td>Tokens</td><td>{s['tokens']:,}</td></tr>
<tr><td>Latency p50 / p95</td><td>{s['p50']:.2f}s / {s['p95']:.2f}s</td></tr>
<tr><td>Injection flagged</td><td>{s['injection_flagged']}</td></tr></table></div>"""

    head = "".join(f"<th>{esc(e['name'])}</th>" for e, _, _ in data)
    rows = ""
    for t in task_ids:
        cells = ""
        for e, runs, s in data:
            r = next((x for x in runs if x["task"] == t), None)
            cells += (f"<td>{badge(r['status'])}<br><span class='muted'>{r['steps']} step(s)"
                      f"</span></td>") if r else "<td>-</td>"
        rows += f"<tr><td><code>{esc(t)}</code></td>{cells}</tr>"

    all_status = sorted({st for _, _, s in data for st in s["statuses"]})
    frows = ""
    for st in all_status:
        cs = "".join(f"<td>{s['statuses'].get(st, 0)}</td>" for _, _, s in data)
        frows += f"<tr><td>{badge(st)}</td>{cs}</tr>"

    gate_html = ""
    if gate_lines:
        blocked = any("BLOCKED" in l for l in gate_lines)
        gate_html = (f"<h2>Latest CI gate</h2><pre class='gate {'bad' if blocked else 'ok'}'>"
                     f"{esc(chr(10).join(gate_lines))}</pre>")

    traces = ""
    for e, runs, _ in data:
        inner = ""
        for r in runs:
            ev = "".join(f"<tr><td>{x['step']}</td><td><code>{esc(x['kind'])}</code></td>"
                         f"<td>{esc(x['detail'])}</td></tr>" for x in store.events(r["id"]))
            inner += (f"<details><summary><code>{esc(r['task'])}</code> {badge(r['status'])} "
                      f"<span class='muted'>{r['tokens_in'] + r['tokens_out']} tok</span></summary>"
                      f"<table class='trace'><tr><th>Step</th><th>Event</th><th>Detail</th></tr>"
                      f"{ev}</table></details>")
        traces += f"<h3>{esc(e['name'])}</h3>{inner}"

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title><style>
:root{{--bg:#fff;--fg:#1d2330;--mut:#6b7385;--card:#f5f7fb;--line:#e2e6ee;--ok:#1a7f4b;--okbg:#e3f6ec;
--bad:#b3261e;--badbg:#fdeceb;--warn:#8a5a00;--warnbg:#fff3d6;--acc:#3b5bdb}}
@media(prefers-color-scheme:dark){{:root{{--bg:#12151c;--fg:#e8ebf2;--mut:#9aa3b5;--card:#1b2030;
--line:#2b3247;--ok:#5fd39a;--okbg:#17332a;--bad:#ff8a80;--badbg:#3a1d1b;--warn:#ffd27a;
--warnbg:#3a2f14;--acc:#8ea2ff}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}}
main{{max-width:1040px;margin:0 auto;padding:24px 16px 60px}}h1{{margin:0 0 4px}}
h2{{margin-top:36px;border-bottom:1px solid var(--line);padding-bottom:6px}}
.muted{{color:var(--mut);font-size:13px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}}
.card h3{{margin:0}}.big{{font-size:40px;font-weight:700;color:var(--acc)}}
.bar{{position:relative;height:8px;background:var(--line);border-radius:4px;margin:8px 0 12px}}
.bar span{{position:absolute;left:0;top:0;height:100%;background:var(--acc);border-radius:4px}}
.bar i{{position:absolute;top:-3px;height:14px;border:2px solid var(--mut);border-top:0;border-bottom:0;
opacity:.7;z-index:1}}
table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:8px;
border-bottom:1px solid var(--line);vertical-align:top}}
.mini td{{padding:3px 0;border:0;font-size:13px}}.mini td:last-child{{text-align:right}}
.badge{{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;font-weight:600}}
.badge.ok{{background:var(--okbg);color:var(--ok)}}.badge.bad{{background:var(--badbg);color:var(--bad)}}
.badge.warn{{background:var(--warnbg);color:var(--warn)}}
.gate{{padding:12px 14px;border-radius:8px;font-weight:600;white-space:pre-wrap}}
.gate.ok{{background:var(--okbg);color:var(--ok)}}.gate.bad{{background:var(--badbg);color:var(--bad)}}
details{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:6px 0}}
summary{{cursor:pointer}}.trace{{margin-top:8px;font-size:13px}}code{{font-size:13px}}
.overflow{{overflow-x:auto}}</style></head><body><main>
<h1>{esc(title)}</h1>
<p class="muted">{len(task_ids)} tasks &middot; {len(data)} experiment(s). Bars show pass rate with a 95% Wilson
interval; on a small benchmark, overlapping intervals mean a difference may be noise.</p>
<div class="grid">{cards}</div>{gate_html}
<h2>Task &times; experiment</h2><div class="overflow"><table><tr><th>Task</th>{head}</tr>{rows}</table></div>
<h2>Failure breakdown</h2><div class="overflow"><table><tr><th>Outcome</th>{head}</tr>{frows}</table></div>
<h2>Run traces</h2><p class="muted">Every model call, guardrail decision and sandbox run.</p>{traces}
</main></body></html>"""
    with open(path, "w") as f:
        f.write(page)
