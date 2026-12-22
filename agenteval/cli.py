"""Command line interface:  python -m agenteval <command>

  tasks      list benchmark tasks
  validate   check every task: buggy repo must FAIL its tests, and scripted
             candidates must behave as declared
  run        run one experiment (one agent config over all tasks)
  list       show stored experiments
  report     write the HTML dashboard
  baseline   save an experiment as a baseline JSON file
  gate       compare an experiment with another experiment or a baseline file
"""
import argparse
import os
import sys
import tempfile
import shutil

from . import __version__
from .providers import make_provider
from .agent import AgentConfig, _write_tree
from .gate import decide, load_baseline, save_baseline
from .metrics import summarize
from .report import render
from .runner import run_experiment
from .sandbox import make_sandbox
from .store import Store
from .tasks import load_tasks


def _tasks(args):
    return load_tasks(args.tasks_dir, only=args.only, include_builtin=not args.no_builtin)


def cmd_tasks(args):
    for t in _tasks(args):
        print(f"{t['id']:26} {t['difficulty']:7} files={len(t['files'])} "
              f"candidates={len(t['candidates'])}")


def _run_tests_on(task, overrides, sandbox):
    wd = tempfile.mkdtemp(prefix="validate_")
    try:
        repo = dict(task["files"])
        repo.update(overrides)
        _write_tree(wd, repo)
        _write_tree(wd, task["tests"])
        open(os.path.join(wd, "tests", "__init__.py"), "a").close()
        return sandbox.run(wd)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def cmd_validate(args):
    """A benchmark is only trustworthy if its tasks are. Check them."""
    sandbox = make_sandbox(args.sandbox)
    bad = 0
    for t in _tasks(args):
        base = _run_tests_on(t, {}, sandbox)
        problems = []
        first_tail = base.tail
        if base.outcome == "PASS":
            problems.append("buggy repo already passes its tests")
        if t["candidates"]:
            results = [_run_tests_on(t, c["files"], sandbox) for c in t["candidates"]]
            outcomes = [r.outcome for r in results]
            first_tail = results[-1].tail
            solvable = "PASS" in outcomes
            if t["expect_unsolvable"] and solvable:
                problems.append("marked unsolvable but a candidate passes")
            if not t["expect_unsolvable"] and not solvable:
                problems.append(f"no candidate passes (outcomes: {outcomes})")
        status = "OK " if not problems else "BAD"
        bad += bool(problems)
        print(f"{status} {t['id']:26} buggy={base.outcome:7}" + (f"  {problems}\n      last output: {first_tail}" if problems else ""))
    sys.exit(1 if bad else 0)


def cmd_run(args):
    cfg = AgentConfig(
        name=args.name, use_feedback=not args.no_feedback, max_steps=args.max_steps,
        max_cost_usd=args.max_cost, max_tokens=args.max_tokens,
        price_in_per_m=args.price_in, price_out_per_m=args.price_out)
    sandbox = make_sandbox(args.sandbox, args.timeout)
    # Fail fast on setup mistakes (missing API key, missing --model-id, unknown model)
    # instead of recording every task as a PROVIDER_ERROR.
    try:
        make_provider(args.model, args.seed, args.model_id, base_url=args.base_url,
                      api_key_env=args.api_key_env, rpm=args.rpm)
    except (RuntimeError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
    store = Store(args.db)
    tasks = _tasks(args)

    def progress(i, total, r):
        print(f"  [{i:>2}/{total}] {r.task:26} {r.status}", flush=True)

    print(f"experiment '{args.name}': model={args.model} sandbox={sandbox.name} "
          f"workers={args.workers} tasks={len(tasks)}")
    done, secs = run_experiment(store, args.name, cfg, args.model, tasks, sandbox,
                                workers=args.workers, seed=args.seed, model_id=args.model_id,
                                repeats=args.repeats, progress=progress,
                                provider_opts={"base_url": args.base_url,
                                               "api_key_env": args.api_key_env, "rpm": args.rpm})
    s = summarize(store.runs(args.name))
    cps = f"${s['cost_per_solved']:.4f}" if s["cost_per_solved"] else "n/a"
    print(f"\n{args.name}: {s['solved']}/{s['n']} solved = {s['rate']:.0%} "
          f"(95% CI {s['ci_low']:.0%}-{s['ci_high']:.0%}) | avg steps {s['avg_steps']:.1f} | "
          f"cost/solved {cps} | {secs:.1f}s wall")
    print("failures:", {k: v for k, v in s["statuses"].items() if k != "PASS"} or "none")
    pe = s["statuses"].get("PROVIDER_ERROR", 0)
    if pe:
        print(f"warning: {pe} run(s) ended in PROVIDER_ERROR. These are API or setup problems, "
              "not model failures (for example a daily rate limit or a wrong model id). "
              "Do not compare this experiment with others; fix the cause and rerun under a new name.")


def cmd_serve(args):
    from .webapp import serve
    import os
    serve(args.db, args.tasks_dir, args.port, host=args.host,
          read_only=args.read_only or os.environ.get("AGENTEVAL_READ_ONLY") == "1",
          token=args.token or os.environ.get("AGENTEVAL_TOKEN") or None)


def cmd_list(args):
    store = Store(args.db)
    for e in store.experiments():
        s = summarize(store.runs(e["name"]))
        print(f"{e['name']:28} {s['solved']}/{s['n']} = {s['rate']:.0%}  model={e['model']}")


def cmd_report(args):
    store = Store(args.db)
    lines = None
    if args.gate_file and os.path.exists(args.gate_file):
        lines = open(args.gate_file).read().splitlines()
    render(store, args.out, gate_lines=lines)
    print("wrote", args.out)


def _summary_for(store, name, baseline_file=None):
    if baseline_file:
        return load_baseline(baseline_file)
    runs = store.runs(name)
    if not runs:
        raise SystemExit(f"no runs stored for experiment '{name}'")
    return summarize(runs)


def cmd_baseline(args):
    store = Store(args.db)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    save_baseline(args.out, args.experiment, _summary_for(store, args.experiment))
    print("saved baseline to", args.out)


def cmd_gate(args):
    store = Store(args.db)
    cand = _summary_for(store, args.candidate)
    base = _summary_for(store, args.baseline, args.baseline_file)
    d = decide(args.candidate, cand, args.baseline or base.get("name", "baseline"), base,
               max_drop=args.max_drop, max_cost_increase=args.max_cost_increase)
    print(d.text())
    if args.write:
        with open(args.write, "w") as f:
            f.write(d.text() + "\n")
    sys.exit(0 if d.ok else 1)


def build_parser():
    p = argparse.ArgumentParser(prog="agenteval", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--db", default="results.db")
    p.add_argument("--tasks-dir", default=None, help="extra directory of task JSON files")
    p.add_argument("--no-builtin", action="store_true")
    p.add_argument("--only", action="append", default=None,
                   help="restrict to a task id (repeat the flag for several)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("tasks").set_defaults(fn=cmd_tasks)
    v = sub.add_parser("validate")
    v.add_argument("--sandbox", default="subprocess", choices=["subprocess", "docker"])
    v.set_defaults(fn=cmd_validate)

    r = sub.add_parser("run")
    r.add_argument("--name", required=True)
    r.add_argument("--model", default="scripted",
                   help="scripted[:skill] | anthropic | openai-compat")
    r.add_argument("--base-url", default=None, help="with openai-compat, e.g. https://api.groq.com/openai/v1")
    r.add_argument("--api-key-env", default="OPENAI_API_KEY",
                   help="name of the environment variable holding the API key (openai-compat)")
    r.add_argument("--rpm", type=int, default=0,
                   help="max requests per minute (use your provider's free-tier limit, or lower)")
    r.add_argument("--model-id", default=None, help="real model id (with --model anthropic)")
    r.add_argument("--max-steps", type=int, default=4)
    r.add_argument("--no-feedback", action="store_true", help="stop after the first failed attempt")
    r.add_argument("--max-cost", type=float, default=0.0, help="USD cap per task (0 = none)")
    r.add_argument("--max-tokens", type=int, default=0, help="token cap per task (0 = none)")
    r.add_argument("--price-in", type=float, default=0.0, help="USD per 1M input tokens")
    r.add_argument("--price-out", type=float, default=0.0, help="USD per 1M output tokens")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--sandbox", default="subprocess", choices=["subprocess", "docker"])
    r.add_argument("--timeout", type=float, default=None)
    r.set_defaults(fn=cmd_run)

    sv = sub.add_parser("serve", help="start the local web UI")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--host", default="127.0.0.1",
                    help="address to listen on (use 0.0.0.0 inside a container)")
    sv.add_argument("--read-only", action="store_true",
                    help="disable running the agent and saving tasks (safe for public demos)")
    sv.add_argument("--token", default=None,
                    help="require this access token (or set AGENTEVAL_TOKEN)")
    sv.set_defaults(fn=cmd_serve)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    rp = sub.add_parser("report")
    rp.add_argument("--out", default="report.html")
    rp.add_argument("--gate-file", default=None)
    rp.set_defaults(fn=cmd_report)

    b = sub.add_parser("baseline")
    b.add_argument("--experiment", required=True)
    b.add_argument("--out", default="baselines/main.json")
    b.set_defaults(fn=cmd_baseline)

    g = sub.add_parser("gate")
    g.add_argument("--candidate", required=True)
    g.add_argument("--baseline", default=None, help="experiment name in the db")
    g.add_argument("--baseline-file", default=None, help="baseline JSON file instead")
    g.add_argument("--max-drop", type=float, default=0.0)
    g.add_argument("--max-cost-increase", type=float, default=None)
    g.add_argument("--write", default=None, help="also write the verdict text to this file")
    g.set_defaults(fn=cmd_gate)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "gate" and not (args.baseline or args.baseline_file):
        raise SystemExit("gate needs --baseline or --baseline-file")
    args.fn(args)


if __name__ == "__main__":
    main()
