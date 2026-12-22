export type Status =
  | "PASS" | "TEST_FAIL" | "NO_PATCH" | "TIMEOUT" | "BLOCKED_BY_GUARDRAIL"
  | "STEP_LIMIT" | "BUDGET_EXHAUSTED" | "PROVIDER_ERROR";

export const STATUSES: Status[] = [
  "PASS", "TEST_FAIL", "NO_PATCH", "TIMEOUT", "BLOCKED_BY_GUARDRAIL",
  "STEP_LIMIT", "BUDGET_EXHAUSTED", "PROVIDER_ERROR",
];

export const STATUS_LABEL: Record<string, string> = {
  PASS: "Passed", TEST_FAIL: "Tests failed", NO_PATCH: "No usable patch", TIMEOUT: "Timed out",
  BLOCKED_BY_GUARDRAIL: "Blocked by guardrail", STEP_LIMIT: "Out of attempts",
  BUDGET_EXHAUSTED: "Budget reached", PROVIDER_ERROR: "API error",
};

export interface ServerStatus { key_set: boolean; docker: boolean; read_only: boolean }

export interface ExperimentSummary {
  name: string; model: string; sandbox: string;
  n: number; solved: number; rate: number; ci_low: number; ci_high: number;
  avg_steps: number; cost: number; tokens: number; p50: number; p95: number;
  statuses: Record<string, number>; injection_flagged: number;
}

export interface TaskRun { task: string; status: Status; steps: number; tokens: number; latency: number }

export interface TaskInfo {
  id: string; category: string; difficulty: string; issue: string;
  files: Record<string, string>; tests: Record<string, string>;
  passed: number; attempted: number;
}

export interface RunEvent { step: number; kind: string; detail: string }

export interface RunResult {
  status: Status; steps: number; tokens_in: number; tokens_out: number; latency: number;
  injection_flagged: boolean; events: RunEvent[]; model: string;
  baseline_output: string; final_files: Record<string, string>;
}

export interface CompareResult {
  ok: boolean; lines: string[]; regressions: string[]; improvements: string[];
  changed: { task: string; a: Status | null; b: Status | null }[];
  a: ExperimentSummary; b: ExperimentSummary;
}

export interface HistoryRow { task: string; status: Status; steps: number; tokens: number; latency: number }

export interface Form {
  issue: string; fname: string; code: string; tname: string; tests: string;
  modelId: string; steps: number; sandbox: "subprocess" | "docker"; taskId: string;
}
