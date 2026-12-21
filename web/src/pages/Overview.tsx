import { useMemo, useState } from "react";
import { pct } from "../api";
import { RateChart, StatusChart } from "../components/Charts";
import { Card, Empty, ErrorBox, Legend, StatusTag, statusColor } from "../components/Ui";
import { useFetch } from "../hooks";
import type { ExperimentSummary, TaskRun } from "../types";

function Kpi({ n, label }: { n: string | number; label: string }) {
  return <div className="kpi"><div className="n">{n}</div><div className="l">{label}</div></div>;
}

function ExperimentDetail({ name }: { name: string }) {
  const { data, error } = useFetch<TaskRun[]>(`/api/experiment?name=${encodeURIComponent(name)}`);
  const ordered = useMemo(
    () => (data ?? []).slice().sort((a, b) => Number(a.status === "PASS") - Number(b.status === "PASS") || a.task.localeCompare(b.task)),
    [data],
  );
  return (
    <Card title={`Tasks in ${name}`}
          sub={data ? `${data.filter((r) => r.status === "PASS").length} of ${data.length} passed. Failed tasks are listed first.` : "Loading"}>
      {error && <ErrorBox error={error} />}
      <div className="tiles">
        {ordered.map((r) => (
          <div className="tile" key={r.task} title={`${r.task}: ${r.status}, ${r.steps} attempt(s)`}>
            <i style={{ background: statusColor(r.status) }} />
            <span>{r.task}</span>
            {r.status !== "PASS" && <span style={{ marginLeft: "auto" }}><StatusTag status={r.status} /></span>}
          </div>
        ))}
      </div>
    </Card>
  );
}

export default function Overview() {
  const { data, error } = useFetch<ExperimentSummary[]>("/api/overview");
  const [picked, setPicked] = useState<string | null>(null);

  const rows = useMemo(
    () => (data ?? []).slice().sort((a, b) => b.rate - a.rate || a.name.localeCompare(b.name)),
    [data],
  );

  if (error) return <ErrorBox error={error} />;
  if (!data) return <p className="mute">Loading</p>;
  if (!rows.length)
    return (
      <Empty>
        <b>No experiments yet.</b><br />Run one from a terminal, for example:<br />
        <code>python3 -m agenteval run --name my-first --model scripted</code><br />It will appear here.
      </Empty>
    );

  const best = rows[0];
  const current = picked && rows.some((r) => r.name === picked) ? picked : best.name;

  return (
    <>
      <div className="kpis">
        <Kpi n={rows.length} label="experiments" />
        <Kpi n={pct(best.rate)} label={`best pass rate (${best.name})`} />
        <Kpi n={rows.reduce((a, r) => a + r.n, 0)} label="task runs recorded" />
        <Kpi n={`${Math.round(rows.reduce((a, r) => a + r.tokens, 0) / 1000)}k`} label="tokens used" />
      </div>
      <Card title="Pass rate by experiment"
            sub="Bar is the pass rate. The whisker is the 95% confidence interval, so overlapping whiskers mean the difference may be noise. Click a row to see its tasks.">
        <RateChart rows={rows} onPick={setPicked} />
      </Card>
      <Card title="How runs ended" sub="Each bar is one experiment, split by final status.">
        <StatusChart rows={rows} />
        <Legend />
      </Card>
      <ExperimentDetail name={current} />
      <Card title="All experiments">
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>
                <th>Experiment</th><th>Model</th><th>Sandbox</th>
                <th className="num">Solved</th><th className="num">Pass rate</th><th className="num">95% CI</th>
                <th className="num">Avg attempts</th><th className="num">Tokens</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.name} className="click" onClick={() => { setPicked(r.name); window.scrollTo({ top: 0, behavior: "smooth" }); }}>
                  <td>{r.name}</td><td className="mono mute">{r.model}</td><td>{r.sandbox}</td>
                  <td className="num">{r.solved}/{r.n}</td><td className="num">{pct(r.rate)}</td>
                  <td className="num">{pct(r.ci_low)} to {pct(r.ci_high)}</td>
                  <td className="num">{r.avg_steps.toFixed(1)}</td><td className="num">{r.tokens.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
