"""Engineering report generation from persisted evidence (Markdown + self-contained HTML)."""
from __future__ import annotations

import html
import time
from typing import Any

from ..database import db
from . import environment as envsvc
from . import workspace as ws


def _fmt(v: Any, nd: int = 2) -> str:
    return "n/a" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def generate(project_id: int | None, title: str) -> dict:
    env = envsvc.diagnostics()
    proj = ws.get_project(project_id) if project_id else None
    builds = db.list_records("build", project_id, 10)
    scans = db.list_records("scan", project_id, 3)
    migs = db.list_records("migration", project_id, 3)
    execs = db.list_records("execution", project_id, 10)
    rts = db.list_records("rt_run", None, 5)
    ipcs = db.list_records("ipc_run", None, 5)
    L: list[str] = [f"# {title}", "", f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S %z')}  ", f"Project: {proj.name if proj else 'all projects'}  ",
                    f"PocketLink version: {env['app_version']}", "",
                    "> **Provenance legend** - `qnx-device`: measured/executed on a target that identified itself as QNX. `host-linux`: produced on the "
                    "machine running PocketLink (pipeline test, NOT QNX). `static-analysis`: derived from source and static reference data. "
                    "`toolchain`: produced by a real compiler invocation. Nothing in this report is simulated unless labelled.", ""]
    L += ["## 1. Environment", "", "| Tool | Found | Version |", "|---|---|---|"]
    for t in env["tools"]:
        L.append(f"| {t['name']} | {'yes' if t['found'] else 'no'} | {t['version'] or '-'} |")
    q = env["toolchains"]["qnx"]
    L += ["", f"**QNX SDP:** {'found' if q['found'] else 'NOT FOUND'}" + (f" - {q['version']} ({q['sdp_root']})" if q["found"] else ""), ""]
    if env["blockers"]:
        L += ["**Blockers / unverified capabilities**", ""] + [f"- {b['message']}" for b in env["blockers"]] + [""]
    L += ["## 2. Builds", ""]
    if builds:
        L += ["| # | Toolchain | Arch | Status | Exit | Duration (s) | Artifact SHA-256 |", "|---|---|---|---|---|---|---|"]
        for b in builds:
            d = b["data"]
            L.append(f"| {b['id']} | {d.get('toolchain')} | {d.get('arch')} | {b['status']} | {_fmt(d.get('exit_code'))} | {_fmt(d.get('duration_s'), 3)} | `{(d.get('artifact_sha256') or '-')[:16]}` |")
    else:
        L.append("_No builds recorded._")
    L += ["", "## 3. Compatibility scan", ""]
    if scans:
        d = scans[0]["data"]
        sc = d["score"]
        L += [f"Target profile: **{d['board']}** - score **{sc['score']}/100** ({sc['grade']}), {len(d['findings'])} findings, {d['manual_review_count']} need manual review.", "",
              "Score rule: `100 - sum(penalties)`; weights " + ", ".join(f"{k}={v}" for k, v in sc['rules']['status_weight'].items()) + ".", "",
              "| File | Line | API | Status | Severity | Explanation |", "|---|---|---|---|---|---|"]
        for f in d["findings"][:60]:
            L.append(f"| {f['file']} | {f['line']} | `{f['api']}` | {f['status']} | {f['severity']} | {f['explanation'][:110]} |")
    else:
        L.append("_No scans recorded._")
    L += ["", "## 4. Migration", ""]
    if migs:
        for m in migs:
            d = m["data"]
            L.append(f"- `{d.get('file')}` ({d.get('source_platform')} -> QNX): {len(d.get('applied', []))} changes applied, {d.get('unresolved_count', 0)} unresolved, helpers: {', '.join(d.get('helpers', [])) or 'none'}; compile check: {d.get('compile', {}).get('summary', 'not run')}. Deterministic rules, no AI.")
    else:
        L.append("_No migrations recorded._")
    L += ["", "## 5. Target executions", ""]
    if execs:
        for e in execs:
            d = e["data"]
            L += [f"### Execution {e['id']} - provenance `{e['provenance'] or 'unknown'}` - {e['status']}", "",
                  f"Target: {d.get('target')} | exit status: {_fmt(d.get('exit_code'))} | duration: {_fmt(d.get('duration_s'), 3)} s", "", "```", (d.get("stdout") or "")[:1500], (d.get("stderr") or "")[:500], "```", ""]
    else:
        L.append("_No target executions recorded. No claim of QNX execution is made._")
    L += ["", "## 6. Real-time analysis", ""]
    for r in rts:
        d = r["data"]
        a = d.get("analysis")
        if not a:
            L.append(f"- Run {r['id']}: {r['status']} - {d.get('error', '')}")
            continue
        lat = a["latency_us"]
        L += [f"### Run {r['id']} - provenance `{r['provenance']}`", "", f"_{d.get('label', '')}_", "",
              f"Period {a['config']['period_us']} us, deadline {a['config']['deadline_us']} us, {a['iterations']} iterations. Effective scheduling: {a['scheduling'].get('policy_effective')} prio {a['scheduling'].get('priority_effective')} (requested {a['scheduling'].get('policy_requested')} prio {a['scheduling'].get('priority_requested')}).", "",
              f"Latency us: mean {_fmt(lat['mean'])}, min {_fmt(lat['min'])}, max {_fmt(lat['max'])}, p95 {_fmt(lat['p95'])}, p99 {_fmt(lat['p99'])}, sd {_fmt(lat['stddev'])}. Deadline misses: {a['deadline']['misses']} ({_fmt(a['deadline']['miss_percent'])}%).", ""]
    if not rts:
        L.append("_No real-time runs recorded._")
    L += ["", "## 7. IPC", ""]
    for r in ipcs:
        a = r["data"].get("analysis")
        if a:
            rt = a["rtt_us"]
            L.append(f"- Run {r['id']} (`{r['provenance']}`, mechanism `{a.get('mechanism')}`, {a['msg_size']} B): RTT mean {_fmt(rt['mean'])} us, p99 {_fmt(rt['p99'])} us, max {_fmt(rt['max'])} us over {a['iterations']} round trips.")
        else:
            L.append(f"- Run {r['id']}: {r['status']} - {r['data'].get('error', '')}")
    if not ipcs:
        L.append("_No IPC runs recorded._")
    md = "\n".join(L) + "\n"
    body = html.escape(md)
    doc = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + html.escape(title) + "</title><style>body{font:14px/1.5 system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;background:#0b1220;color:#d6deeb}"
           "pre{white-space:pre-wrap;background:#111a2e;padding:1rem;border:1px solid #223;border-radius:6px}</style></head><body><pre>" + body + "</pre></body></html>")
    rec = db.add_record("report", {"title": title, "markdown": md, "html": doc, "project": proj.name if proj else None}, project_id=project_id, status="ready", provenance="static-analysis")
    return rec
