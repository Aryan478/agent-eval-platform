import type { RunEvent } from "../types";

type Tone = "ok" | "bad" | "hold" | "skip";

function Stage({ label, result, tone, detail }: { label: string; result: string; tone: Tone; detail?: string }) {
  return (
    <div className={`stage ${tone}`}>
      <div className="k">{label}</div>
      <div className="r"><i /><span>{result}</span></div>
      {detail && <div className="d">{detail}</div>}
    </div>
  );
}

export function groupBySteps(events: RunEvent[]) {
  const by = new Map<number, RunEvent[]>();
  events.forEach((e) => by.set(e.step, [...(by.get(e.step) ?? []), e]));
  return [...by.entries()].filter(([k]) => k > 0).sort((a, b) => a[0] - b[0]);
}

function cleanLog(detail: string) {
  return detail.split(" :: ").slice(1).join(" :: ").replace(/ \| /g, "\n").replace(/^-{20,}\n?/, "");
}

export function Attempt({ step, events }: { step: number; events: RunEvent[] }) {
  const model = events.find((e) => e.kind === "model_call");
  const guard = events.find((e) => e.kind === "guardrail");
  const sandbox = events.find((e) => e.kind === "sandbox");
  const apiErrors = events.filter((e) => e.kind === "provider_error");
  const tokens = model ? /\((\d+) in \/ (\d+) out/.exec(model.detail) : null;
  const outcome = sandbox ? /^(\w+)/.exec(sandbox.detail)?.[1] : undefined;
  const secs = sandbox ? /in ([\d.]+s)/.exec(sandbox.detail)?.[1] : undefined;
  const allowed = guard?.detail === "allowed";

  return (
    <div className="attempt">
      <h3>Attempt {step}</h3>
      <div className="stages">
        {model ? (
          <Stage label="Model" result="Proposed a patch" tone="ok" detail={tokens ? `${tokens[1]} in, ${tokens[2]} out tokens` : ""} />
        ) : (
          <Stage label="Model" result={apiErrors.length ? "API error" : "No reply"} tone={apiErrors.length ? "bad" : "skip"}
                 detail={apiErrors.length ? apiErrors[apiErrors.length - 1].detail : ""} />
        )}
        {guard ? (
          <Stage label="Guardrail" result={allowed ? "Allowed" : "Blocked"} tone={allowed ? "ok" : "bad"}
                 detail={allowed ? "" : guard.detail.replace("BLOCKED before execution: ", "")} />
        ) : (
          <Stage label="Guardrail" result="Not reached" tone="skip" />
        )}
        {sandbox ? (
          <Stage label="Your tests" result={outcome === "PASS" ? "Passed" : outcome === "TIMEOUT" ? "Timed out" : "Failed"}
                 tone={outcome === "PASS" ? "ok" : outcome === "TIMEOUT" ? "hold" : "bad"} detail={secs ? `ran in ${secs}` : ""} />
        ) : (
          <Stage label="Your tests" result="Not run" tone="skip" />
        )}
      </div>
      {sandbox?.detail.includes("::") && (
        <details className="out">
          <summary>Test output</summary>
          <pre className="log">{cleanLog(sandbox.detail)}</pre>
        </details>
      )}
    </div>
  );
}
