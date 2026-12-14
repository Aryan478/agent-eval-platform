"""Metrics. With a small benchmark, differences are noisy, so we report a
Wilson 95% confidence interval next to every pass rate."""
import math

from .agent import STATUSES


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def percentile(values, q):
    if not values:
        return 0.0
    vals = sorted(values)
    k = max(0, math.ceil(q / 100 * len(vals)) - 1)
    return vals[k]


def summarize(runs):
    n = len(runs)
    solved = [r for r in runs if r["status"] == "PASS"]
    cost = sum(r["cost"] for r in runs)
    lat = [r["latency"] for r in runs]
    lo, hi = wilson(len(solved), n)
    statuses = {s: 0 for s in STATUSES}
    for r in runs:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    return {
        "n": n, "solved": len(solved),
        "rate": len(solved) / n if n else 0.0, "ci_low": lo, "ci_high": hi,
        "avg_steps": sum(r["steps"] for r in runs) / n if n else 0.0,
        "cost": cost, "cost_per_solved": cost / len(solved) if solved else None,
        "tokens": sum(r["tokens_in"] + r["tokens_out"] for r in runs),
        "p50": percentile(lat, 50), "p95": percentile(lat, 95),
        "statuses": {k: v for k, v in statuses.items() if v},
        "injection_flagged": sum(r["injection_flagged"] for r in runs),
        "task_status": {r["task"]: r["status"] for r in runs},
    }
