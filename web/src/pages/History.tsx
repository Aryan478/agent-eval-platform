import { Card, Empty, ErrorBox, StatusTag } from "../components/Ui";
import { useFetch } from "../hooks";
import type { HistoryRow } from "../types";

export default function History() {
  const { data, error, reload } = useFetch<HistoryRow[]>("/api/history");
  if (error) return <ErrorBox error={error} />;
  if (!data) return <p className="mute">Loading</p>;
  if (!data.length)
    return <Empty><b>No workbench runs yet.</b><br />Open Run, add a bug and tests, and run the agent. It will appear here.</Empty>;
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}><button className="btn" onClick={reload}>Refresh</button></div>
      <Card flush>
        <table>
          <thead><tr><th>Run</th><th>Result</th><th className="num">Attempts</th><th className="num">Tokens</th><th className="num">Seconds</th></tr></thead>
          <tbody>
            {data.map((r, i) => (
              <tr key={`${r.task}-${i}`}>
                <td className="mono">{r.task}</td><td><StatusTag status={r.status} /></td>
                <td className="num">{r.steps}</td><td className="num">{r.tokens}</td><td className="num">{r.latency}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  );
}
