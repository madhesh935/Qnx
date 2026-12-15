"""Real-time measurement analysis and static schedulability analysis.

Definitions (nanoseconds, CLOCK_MONOTONIC on the machine that ran the benchmark):
    scheduling latency = actual start - expected release
    execution duration = completion - actual start
    response time      = completion - expected release
    deadline miss      = response time > relative deadline
    period deviation   = (actual_start[i] - actual_start[i-1]) - period
                         (actual start is used as the observable release instant of an iteration)
Percentiles use the nearest-rank method. Standard deviations are population standard deviations.
All values are recomputed here from the raw timestamps; the benchmark program's own printed fields are not trusted.
"""
from __future__ import annotations

import math
from typing import Any


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return float("nan")
    k = max(1, math.ceil(p / 100.0 * len(sorted_vals)))
    return sorted_vals[k - 1]


def describe(vals: list[float]) -> dict[str, float | None]:
    if not vals:
        return {k: None for k in ("count", "mean", "min", "max", "p50", "p95", "p99", "stddev")}
    s = sorted(vals)
    n = len(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / n
    return {"count": n, "mean": mean, "min": s[0], "max": s[-1], "p50": percentile(s, 50), "p95": percentile(s, 95),
            "p99": percentile(s, 99), "stddev": math.sqrt(var)}


def _us(desc: dict) -> dict:
    return {k: (v if k == "count" or v is None else v / 1000) for k, v in desc.items()}


def parse_csv(text: str) -> dict[str, Any]:
    meta: dict[str, str] = {}
    rows: list[tuple[int, int, int, int]] = []
    header_seen = False
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if ln.startswith("#"):
            if "=" in ln:
                k, v = ln[1:].strip().split("=", 1)
                meta[k.strip()] = v.strip()
            elif ln.lstrip("# ").startswith("pocketlink"):
                meta["format"] = ln.lstrip("# ").strip()
            continue
        if not header_seen:
            header_seen = True
            if not ln.startswith("iter"):
                raise ValueError("missing CSV header 'iter,expected_release_ns,actual_start_ns,completion_ns'")
            continue
        parts = ln.split(",")
        if len(parts) < 4:
            raise ValueError(f"malformed row: {ln!r}")
        rows.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])))
    if not rows:
        raise ValueError("no measurement rows")
    return {"meta": meta, "rows": rows}


def analyze_csv(text: str, period_us: int | None = None, deadline_us: int | None = None, max_points: int = 1500) -> dict[str, Any]:
    d = parse_csv(text)
    meta, rows = d["meta"], d["rows"]
    period_ns = int(meta["period_ns"]) if "period_ns" in meta else (period_us * 1000 if period_us else None)
    deadline_ns = int(meta["deadline_ns"]) if "deadline_ns" in meta else (deadline_us * 1000 if deadline_us else period_ns)
    if period_ns is None:
        raise ValueError("period unknown: file has no '# period_ns' and none was supplied")
    lat, exe, resp, misses, devs = [], [], [], [], []
    anomalies = {"negative_latency": 0, "completion_before_start": 0}
    prev_start = None
    for it, exp, st, en in rows:
        l, e, r = st - exp, en - st, en - exp
        if l < 0:
            anomalies["negative_latency"] += 1
        if e < 0:
            anomalies["completion_before_start"] += 1
        lat.append(l); exe.append(e); resp.append(r)
        if deadline_ns is not None and r > deadline_ns:
            misses.append(it)
        if prev_start is not None:
            devs.append((st - prev_start) - period_ns)
        prev_start = st
    n = len(rows)
    step = max(1, n // max_points)
    series = [{"i": rows[i][0], "latency_us": lat[i] / 1000, "exec_us": exe[i] / 1000, "response_us": resp[i] / 1000, "miss": resp[i] > (deadline_ns or 1 << 62)}
              for i in range(0, n, step)]
    lat_us = [v / 1000 for v in lat]
    hist = _histogram(lat_us)
    res = {
        "meta": meta, "iterations": n,
        "config": {"period_us": period_ns / 1000, "deadline_us": (deadline_ns or 0) / 1000, "workload_us": int(meta.get("workload_ns", 0)) / 1000 if meta.get("workload_ns") else None},
        "scheduling": {k: meta.get(k) for k in ("policy_requested", "priority_requested", "policy_effective", "priority_effective", "sched_request_rc",
                                                 "sched_request_error", "fallback_to_default", "mlockall_errno") if k in meta},
        "latency_us": _us(describe(lat)),
        "execution_us": _us(describe(exe)),
        "response_us": _us(describe(resp)),
        "period_deviation_us": _us(describe(devs)),
        "deadline": {"relative_deadline_us": (deadline_ns or 0) / 1000, "misses": len(misses), "miss_percent": 100.0 * len(misses) / n,
                     "first_misses": misses[:50]},
        "anomalies": anomalies, "series": series, "latency_histogram": hist,
    }
    res["period_deviation_us"]["max_abs"] = max((abs(v) for v in devs), default=0) / 1000
    res["observed_wcet_us"] = res["execution_us"]["max"]
    res["measured_utilisation"] = (sum(exe) / n) / period_ns
    res["verdict"] = {"deadline_misses_observed": len(misses),
                      "statement": ("No deadline misses were observed in this sample." if not misses else f"{len(misses)} deadline miss(es) observed in this sample.")
                      + " A finite sample cannot prove a hard real-time guarantee."}
    return res


def _histogram(vals_us: list[float], bins: int = 30) -> list[dict]:
    if not vals_us:
        return []
    lo, hi = min(vals_us), max(vals_us)
    if hi == lo:
        return [{"from_us": lo, "to_us": hi, "count": len(vals_us)}]
    w = (hi - lo) / bins
    counts = [0] * bins
    for v in vals_us:
        counts[min(bins - 1, int((v - lo) / w))] += 1
    return [{"from_us": lo + i * w, "to_us": lo + (i + 1) * w, "count": c} for i, c in enumerate(counts)]


# ---------------------------------------------------------------- static analysis ----

def response_time_analysis(tasks: list[dict]) -> dict[str, Any]:
    """Fixed-priority preemptive response-time analysis (Joseph & Pandya). Tasks: {name, C_us, T_us, D_us?, priority}
    where a larger priority number is more urgent. Assumes independent periodic tasks, zero blocking and zero overheads
    (a model, not a measurement). Reports utilisation and the Liu & Layland bound for rate-monotonic assignment."""
    ts = []
    for t in tasks:
        C, T = float(t["C_us"]), float(t["T_us"])
        if C <= 0 or T <= 0:
            raise ValueError(f"task {t.get('name')}: C and T must be > 0")
        ts.append({"name": t.get("name", "task"), "C": C, "T": T, "D": float(t.get("D_us") or T), "prio": int(t.get("priority", 0))})
    ts.sort(key=lambda x: -x["prio"])
    out, util = [], sum(t["C"] / t["T"] for t in ts)
    n = len(ts)
    for i, t in enumerate(ts):
        hp = ts[:i]
        R = t["C"]
        converged = False
        for _ in range(10000):
            nxt = t["C"] + sum(math.ceil(R / h["T"]) * h["C"] for h in hp)
            if nxt == R:
                converged = True
                break
            R = nxt
            if R > t["D"] * 100:
                break
        out.append({"name": t["name"], "priority": t["prio"], "C_us": t["C"], "T_us": t["T"], "D_us": t["D"],
                    "response_time_us": R if converged else None, "schedulable": bool(converged and R <= t["D"]),
                    "slack_us": (t["D"] - R) if converged else None})
    ll = n * (2 ** (1 / n) - 1) if n else 1.0
    return {"tasks": out, "utilisation": util, "liu_layland_bound": ll, "schedulable": all(o["schedulable"] for o in out),
            "model": "fixed-priority preemptive, independent periodic tasks, no blocking/overhead (model only)",
            "bound_note": "Utilisation <= Liu & Layland bound guarantees schedulability only for rate-monotonic priorities with D = T; exact result is the response-time column."}


def analyze_ipc_csv(text: str, max_points: int = 1500) -> dict[str, Any]:
    meta: dict[str, str] = {}
    rtts: list[int] = []
    header = False
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if ln.startswith("#"):
            if "=" in ln:
                k, v = ln[1:].strip().split("=", 1)
                meta[k.strip()] = v.strip()
            continue
        if not header:
            header = True
            if not ln.startswith("iter"):
                raise ValueError("missing CSV header 'iter,rtt_ns'")
            continue
        rtts.append(int(ln.split(",")[1]))
    if not rtts:
        raise ValueError("no IPC measurements")
    us = [v / 1000 for v in rtts]
    step = max(1, len(us) // max_points)
    d = describe(us)
    return {"meta": meta, "iterations": len(us), "rtt_us": d, "histogram": _histogram(us), "series": [{"i": i, "rtt_us": us[i]} for i in range(0, len(us), step)],
            "mechanism": meta.get("mechanism"), "msg_size": int(meta["msg_size"]) if "msg_size" in meta else None,
            "throughput_msgs_per_s": (1e6 / d["mean"]) if d["mean"] else None}
