import { pct } from "../api";
import { STATUSES, STATUS_LABEL, type ExperimentSummary } from "../types";
import { statusColor } from "./Ui";

interface ChartProps { rows: ExperimentSummary[]; onPick?: (name: string) => void }

export function RateChart({ rows, onPick }: ChartProps) {
  const W = 860, L = 190, R = 70, RH = 34, H = rows.length * RH + 8, bw = W - L - R;
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Pass rate by experiment">
      {rows.map((r, i) => {
        const y = i * RH + 4;
        const x1 = L + bw * r.ci_low, x2 = L + bw * r.ci_high;
        return (
          <g key={r.name} className="pick-g" tabIndex={0} onClick={() => onPick?.(r.name)}
             onKeyDown={(e) => e.key === "Enter" && onPick?.(r.name)}>
            <rect x={0} y={y - 2} width={W} height={RH - 2} fill="transparent" />
            <text x={L - 12} y={y + RH / 2} textAnchor="end" dominantBaseline="middle">{r.name}</text>
            <rect className="track" x={L} y={y + 8} width={bw} height={12} rx={3} />
            <rect x={L} y={y + 8} width={Math.max(2, bw * r.rate)} height={12} rx={3} fill="var(--accent)" />
            <line x1={x1} x2={x2} y1={y + 14} y2={y + 14} stroke="var(--ink)" strokeWidth={1.5} />
            <line x1={x1} x2={x1} y1={y + 9} y2={y + 19} stroke="var(--ink)" strokeWidth={1.5} />
            <line x1={x2} x2={x2} y1={y + 9} y2={y + 19} stroke="var(--ink)" strokeWidth={1.5} />
            <text x={L + bw + 10} y={y + RH / 2} dominantBaseline="middle" style={{ fontWeight: 700 }}>{pct(r.rate)}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function StatusChart({ rows }: ChartProps) {
  const W = 860, L = 190, R = 20, RH = 30, H = rows.length * RH + 8, bw = W - L - R;
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Run outcomes by experiment">
      {rows.map((r, i) => {
        const y = i * RH + 4;
        let x = L;
        return (
          <g key={r.name}>
            <text x={L - 12} y={y + RH / 2} textAnchor="end" dominantBaseline="middle">{r.name}</text>
            {STATUSES.map((st) => {
              const n = r.statuses[st] ?? 0;
              if (!n) return null;
              const w = (bw * n) / r.n;
              const rect = (
                <rect key={st} x={x} y={y + 5} width={Math.max(w - 1, 1)} height={16} fill={statusColor(st)}>
                  <title>{`${STATUS_LABEL[st]}: ${n} of ${r.n}`}</title>
                </rect>
              );
              x += w;
              return rect;
            })}
          </g>
        );
      })}
    </svg>
  );
}
