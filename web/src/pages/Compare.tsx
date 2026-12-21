import { useEffect, useState } from "react";
import { get, pct } from "../api";
import { Card, Empty, ErrorBox, StatusTag } from "../components/Ui";
import { useFetch } from "../hooks";
import type { CompareResult, ExperimentSummary } from "../types";

function Side({ title, name, s }: { title: string; name: string; s: ExperimentSummary }) {
  return (
    <Card>
      <div className="mute">{title}</div>
      <h2>{name}</h2>
      <div className="kpi" style={{ border: 0, padding: "8px 0 0" }}>
        <div className="n">{s.solved}/{s.n}  ({pct(s.rate)})</div>
        <div className="l">95% interval {pct(s.ci_low)} to {pct(s.ci_high)}</div>
      </div>
    </Card>
  );
}

export default function Compare() {
  const { data: exps, error } = useFetch<ExperimentSummary[]>("/api/overview");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [drop, setDrop] = useState(0);
  const [res, setRes] = useState<CompareResult | null>(null);
  const [err, setErr] = useState<Error | null>(null);

  useEffect(() => {
    if (exps && exps.length >= 2 && !a) { setA(exps[exps.length - 1].name); setB(exps[0].name); }
  }, [exps, a]);

  if (error) return <ErrorBox error={error} />;
  if (!exps) return <p className="mute">Loading</p>;
  if (exps.length < 2)
    return <Empty><b>You need two experiments.</b><br />Run the agent twice under different names, then compare them here.</Empty>;

  const go = async () => {
    setErr(null);
    try {
      setRes(await get<CompareResult>(`/api/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}&max_drop=${drop / 100}`));
    } catch (e) { setRes(null); setErr(e as Error); }
  };

  const select = (v: string, set: (s: string) => void) => (
    <select className="inp" value={v} onChange={(e) => set(e.target.value)}>
      {exps.map((e) => <option key={e.name}>{e.name}</option>)}
    </select>
  );

  return (
    <>
      <Card title="Regression gate"
            sub="The candidate is the new version. The baseline is what you trust today. The gate blocks the merge if the pass rate drops by more than the allowed amount.">
        <div className="row" style={{ alignItems: "flex-end" }}>
          <div><div className="mute" style={{ fontSize: 12 }}>Candidate</div>{select(a, setA)}</div>
          <div><div className="mute" style={{ fontSize: 12 }}>Baseline</div>{select(b, setB)}</div>
          <div><div className="mute" style={{ fontSize: 12 }}>Allowed drop (points)</div>
            <input className="inp" type="number" min={0} max={100} value={drop} style={{ width: 110 }}
                   onChange={(e) => setDrop(+e.target.value)} /></div>
          <button className="btn primary" onClick={go}>Compare</button>
        </div>
      </Card>
      {err && <ErrorBox error={err} />}
      {res && (
        <>
          <div className={`banner ${res.ok ? "ok" : "err"}`} style={{ fontSize: 16, fontWeight: 700 }}>
            {res.ok ? "Merge allowed" : "Merge blocked"}
          </div>
          <div className="grid2">
            <Side title="Candidate" name={a} s={res.a} />
            <Side title="Baseline" name={b} s={res.b} />
          </div>
          {res.lines.filter((l) => l.startsWith("note:") || l.startsWith("FAIL")).map((l) => (
            <div key={l} className="banner info">{l.replace(/^note: /, "").replace(/^FAIL /, "")}</div>
          ))}
          <Card title="Tasks that changed"
                sub={res.changed.length ? `${res.regressions.length} regressed, ${res.improvements.length} newly solved.` : "No task changed status between these two experiments."}>
            {res.changed.length > 0 && (
              <table>
                <thead><tr><th>Task</th><th>Baseline</th><th>Candidate</th><th>Change</th></tr></thead>
                <tbody>
                  {res.changed.map((x) => (
                    <tr key={x.task}>
                      <td className="mono">{x.task}</td>
                      <td>{x.b ? <StatusTag status={x.b} /> : <span className="mute">not run</span>}</td>
                      <td>{x.a ? <StatusTag status={x.a} /> : <span className="mute">not run</span>}</td>
                      <td>{res.regressions.includes(x.task) ? "Regressed" : res.improvements.includes(x.task) ? "Newly solved" : "Changed"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </>
      )}
    </>
  );
}
