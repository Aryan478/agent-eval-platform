import { useEffect, useMemo, useState } from "react";
import { get, post } from "../api";
import { Attempt, groupBySteps } from "../components/Attempt";
import { Diff } from "../components/Diff";
import { Empty } from "../components/Ui";
import type { Form, RunResult, ServerStatus, TaskInfo } from "../types";

const LABEL: Record<string, string> = {
  PASS: "Fixed", TEST_FAIL: "Tests still fail", TIMEOUT: "Timed out", BLOCKED_BY_GUARDRAIL: "Blocked by guardrail",
  NO_PATCH: "No usable patch", STEP_LIMIT: "Out of attempts", BUDGET_EXHAUSTED: "Budget reached", PROVIDER_ERROR: "Model API error",
};

const cleanOutput = (s: string) => s.replace(/ \| /g, "\n").replace(/^-{20,}\n?/, "");

function Result({ r, original }: { r: RunResult; original: Record<string, string> }) {
  const tone = r.status === "PASS" ? "PASS" : ["TIMEOUT", "STEP_LIMIT", "BUDGET_EXHAUSTED"].includes(r.status) ? "hold" : "bad";
  return (
    <>
      <div className={`verdict ${tone}`}><span className="v">{LABEL[r.status] ?? r.status}</span><span className="mute">{r.status}</span></div>
      <div className="meta">
        {r.steps} {r.steps === 1 ? "attempt" : "attempts"} · {r.tokens_in + r.tokens_out} tokens · {r.latency} s · {r.model}
        {r.injection_flagged && " · injection pattern flagged in the bug report"}
      </div>
      {groupBySteps(r.events).map(([step, ev]) => <Attempt key={step} step={step} events={ev} />)}
      {Object.entries(r.final_files).map(([name, src]) => (
        <div key={name}>
          <div className="sec">{r.status === "PASS" ? "Agent fix" : "Last attempt"}</div>
          <Diff name={name} before={original[name] ?? ""} after={src} />
        </div>
      ))}
      <div className="sec">Your tests on the original code</div>
      <details className="out"><summary>Show output (these should fail)</summary><pre className="log">{cleanOutput(r.baseline_output)}</pre></details>
    </>
  );
}

export default function Run({ form, setForm }: { form: Form; setForm: (p: Partial<Form>) => void }) {
  const [examples, setExamples] = useState<TaskInfo[]>([]);
  const [readOnly, setReadOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "info" | "err" | "ok"; text: string } | null>(null);
  const [result, setResult] = useState<RunResult | null>(null);
  const [original, setOriginal] = useState<Record<string, string>>({});

  useEffect(() => {
    get<TaskInfo[]>("/api/tasks").then(setExamples).catch(() => undefined);
    get<ServerStatus>("/api/status").then((s) => setReadOnly(s.read_only)).catch(() => undefined);
  }, []);

  const body = useMemo(() => ({
    issue: form.issue, files: { [form.fname.trim()]: form.code }, tests: { [form.tname.trim()]: form.tests },
    model: "groq", model_id: form.modelId, max_steps: form.steps, sandbox: form.sandbox, id: form.taskId,
  }), [form]);

  const run = async () => {
    if (busy || readOnly) return;
    setBusy(true);
    setMsg({ kind: "info", text: "Running. This can take up to a minute." });
    try {
      const r = await post<RunResult>("/api/run", body);
      setOriginal(body.files);
      setResult(r);
      setMsg(null);
    } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
    setBusy(false);
  };

  const save = async () => {
    try {
      const r = await post<{ saved: string }>("/api/save", body);
      setMsg({ kind: "ok", text: `Saved to ${r.saved}. Commit it to add it to the benchmark.` });
    } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); void run(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const tab = (e: React.KeyboardEvent<HTMLTextAreaElement>, key: "code" | "tests") => {
    if (e.key !== "Tab") return;
    e.preventDefault();
    const t = e.currentTarget, s = t.selectionStart;
    setForm({ [key]: t.value.slice(0, s) + "    " + t.value.slice(t.selectionEnd) });
    requestAnimationFrame(() => { t.selectionStart = t.selectionEnd = s + 4; });
  };

  const loadExample = (id: string) => {
    const t = examples.find((x) => x.id === id);
    if (!t) return;
    const f = Object.keys(t.files)[0], g = Object.keys(t.tests)[0];
    setForm({ issue: t.issue, fname: f, code: t.files[f], tname: g, tests: t.tests[g] });
  };

  return (
    <div className="wb">
      <div>
        <div className="row" style={{ marginBottom: 12 }}>
          <select className="inp" style={{ maxWidth: 260 }} value="" onChange={(e) => loadExample(e.target.value)} aria-label="Load an example task">
            <option value="">Load an example task...</option>
            {examples.map((t) => <option key={t.id} value={t.id}>{t.id}</option>)}
          </select>
        </div>
        <div className="file prose">
          <div className="t"><label htmlFor="issue">Bug report</label></div>
          <textarea id="issue" rows={4} value={form.issue} onChange={(e) => setForm({ issue: e.target.value })} />
        </div>
        <p className="note">This is the only text the agent reads. Say what is wrong and what you expect.</p>
        <div className="file">
          <div className="t"><label htmlFor="fname">Buggy code</label>
            <input id="fname" value={form.fname} spellCheck={false} onChange={(e) => setForm({ fname: e.target.value })} /></div>
          <textarea rows={8} spellCheck={false} value={form.code} onKeyDown={(e) => tab(e, "code")} onChange={(e) => setForm({ code: e.target.value })} />
        </div>
        <div className="file">
          <div className="t"><label htmlFor="tname">Test cases</label>
            <input id="tname" value={form.tname} spellCheck={false} onChange={(e) => setForm({ tname: e.target.value })} /></div>
          <textarea rows={11} spellCheck={false} value={form.tests} onKeyDown={(e) => tab(e, "tests")} onChange={(e) => setForm({ tests: e.target.value })} />
        </div>
        <p className="note">The agent never sees these. They must fail on the buggy code, and file names start with <code>tests/</code>.</p>
        <div className="row">
          <button className="btn" disabled={readOnly} onClick={save}>Save as benchmark task</button>
          <input className="inp" style={{ minWidth: 220 }} placeholder="task id, e.g. add-wrong-op" aria-label="Task id for saving"
                 value={form.taskId} onChange={(e) => setForm({ taskId: e.target.value })} />
        </div>
      </div>
      <div>
        <div className="set">
          <div><label htmlFor="mid">Groq model id</label>
            <input id="mid" className="inp" value={form.modelId} spellCheck={false} onChange={(e) => setForm({ modelId: e.target.value })} /></div>
          <div><label htmlFor="steps">Attempts</label>
            <input id="steps" className="inp" type="number" min={1} max={6} value={form.steps} onChange={(e) => setForm({ steps: +e.target.value })} /></div>
          <div><label htmlFor="sb">Sandbox</label>
            <select id="sb" className="inp" value={form.sandbox} onChange={(e) => setForm({ sandbox: e.target.value as Form["sandbox"] })}>
              <option value="subprocess">subprocess</option><option value="docker">docker</option>
            </select></div>
        </div>
        <div className="row" style={{ marginBottom: 16 }}>
          <button className="btn primary" disabled={busy || readOnly} onClick={run}>
            {busy && <span className="spin" />}Run agent <span className="kbd">Ctrl+Enter</span>
          </button>
        </div>
        {readOnly && (
          <div className="banner info">
            This is a read-only demo, so running the agent is disabled here. Clone the repository to run it on your own bug and tests.
          </div>
        )}
        {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
        {result ? <Result r={result} original={original} /> : (
          <Empty><b>No run yet.</b><br />Add a bug report and test cases, then run the agent. Each attempt shows what the model proposed, what the guardrail decided, and what your tests said.</Empty>
        )}
      </div>
    </div>
  );
}
