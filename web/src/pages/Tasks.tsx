import { Fragment, useMemo, useState } from "react";
import { Card, Empty, ErrorBox } from "../components/Ui";
import { useFetch } from "../hooks";
import { goto } from "../routes";
import type { Form, TaskInfo } from "../types";

export default function Tasks({ onOpen }: { onOpen: (patch: Partial<Form>) => void }) {
  const { data, error } = useFetch<TaskInfo[]>("/api/tasks");
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [diff, setDiff] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const cats = useMemo(() => [...new Set((data ?? []).map((t) => t.category))].sort(), [data]);
  const diffs = useMemo(() => [...new Set((data ?? []).map((t) => t.difficulty))].sort(), [data]);
  const rows = useMemo(
    () => (data ?? []).filter((t) =>
      (!cat || t.category === cat) && (!diff || t.difficulty === diff) &&
      (!q || `${t.id} ${t.issue}`.toLowerCase().includes(q.toLowerCase()))),
    [data, q, cat, diff],
  );

  if (error) return <ErrorBox error={error} />;
  if (!data) return <p className="mute">Loading</p>;

  const load = (t: TaskInfo) => {
    const f = Object.keys(t.files)[0], g = Object.keys(t.tests)[0];
    onOpen({ issue: t.issue, fname: f, code: t.files[f], tname: g, tests: t.tests[g] });
    goto("run");
  };

  return (
    <>
      <div className="row" style={{ marginBottom: 14 }}>
        <input className="inp" style={{ minWidth: 240 }} placeholder="Search tasks" aria-label="Search tasks"
               value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="inp" value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Category">
          <option value="">All categories</option>{cats.map((c) => <option key={c}>{c}</option>)}
        </select>
        <select className="inp" value={diff} onChange={(e) => setDiff(e.target.value)} aria-label="Difficulty">
          <option value="">All difficulties</option>{diffs.map((c) => <option key={c}>{c}</option>)}
        </select>
        <span className="mute">{rows.length} of {data.length} tasks</span>
      </div>
      <Card flush>
        {!rows.length ? <Empty>No tasks match. Clear the search or filters.</Empty> : (
          <table>
            <thead><tr><th>Task</th><th>Category</th><th>Difficulty</th><th>Solved by</th></tr></thead>
            <tbody>
              {rows.map((t) => (
                <Fragment key={t.id}>
                  <tr className="click" tabIndex={0} onClick={() => setOpen(open === t.id ? null : t.id)}
                      onKeyDown={(e) => e.key === "Enter" && setOpen(open === t.id ? null : t.id)}>
                    <td className="mono">{t.id}</td><td>{t.category}</td><td>{t.difficulty}</td>
                    <td>{t.attempted ? `${t.passed} of ${t.attempted} experiments` : "not run yet"}</td>
                  </tr>
                  {open === t.id && (
                    <tr>
                      <td colSpan={4} style={{ background: "var(--sunk)" }}>
                        <div>{t.issue}</div>
                        <button className="btn primary" style={{ marginTop: 10 }} onClick={() => load(t)}>Open in Run</button>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
