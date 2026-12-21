import type { ReactNode } from "react";
import { STATUS_LABEL, STATUSES } from "../types";

const HOLD = ["TIMEOUT", "STEP_LIMIT", "BUDGET_EXHAUSTED"];

export const statusColor = (s: string) => `var(--s-${s})`;

export function StatusTag({ status }: { status: string }) {
  const cls = status === "PASS" ? "PASS" : HOLD.includes(status) ? "hold" : "bad";
  return <span className={`tag ${cls}`}>{STATUS_LABEL[status] ?? status}</span>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function ErrorBox({ error }: { error: Error | string }) {
  return <div className="banner err">{typeof error === "string" ? error : error.message}</div>;
}

export function Card({ title, sub, children, flush }: { title?: string; sub?: string; children: ReactNode; flush?: boolean }) {
  return (
    <div className="card" style={flush ? { padding: 0 } : undefined}>
      {title && <h2>{title}</h2>}
      {sub && <p className="sub">{sub}</p>}
      {children}
    </div>
  );
}

export function Legend() {
  return (
    <div className="legend">
      {STATUSES.map((s) => (
        <span key={s}>
          <i style={{ background: statusColor(s) }} />
          {STATUS_LABEL[s]}
        </span>
      ))}
    </div>
  );
}
