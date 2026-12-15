"""Deterministic rule-based migration engine (Arduino / FreeRTOS / generic embedded C -> QNX/POSIX).

No AI is involved. Every change is derived from a documented rule in migration_rules/*.json. Hardware calls are
routed through the explicit PocketLink HAL (which returns explicit errors) or marked MANUAL; nothing is silently
turned into a no-op. The original source is never modified here - callers receive new text.
"""
from __future__ import annotations

import difflib
import os
import re
from typing import Any

from . import capability_mapper as cm
from . import rules as R
from . import source_parser as sp
from .compatibility import _target_status

HAL_FILES = ["pl_hal.h", "pl_hal_posix.c"]


def _rules_index(platform: str) -> tuple[dict, dict, dict]:
    calls, incs, ids = {}, {}, {}
    for r in R.rules_for(platform):
        (incs if r["kind"] == "include" else ids if r["kind"] == "identifier" else calls)[r["api"]] = r
    return calls, incs, ids


def _tick_rate(src: str, ex: sp.Extracted, requested: int | None) -> dict:
    """Tick rate is only taken from an explicit user value or a literal configTICK_RATE_HZ define in the scanned source."""
    if requested:
        return {"value": requested, "source": "user-supplied"}
    v = ex.defines.get("configTICK_RATE_HZ")
    if v:
        nums = re.findall(r"\b(\d+)\b", v)
        if len(nums) >= 1:
            return {"value": int(nums[-1]), "source": "configTICK_RATE_HZ in source"}
    return {"value": None, "source": "unknown"}


def analyze(source: str, filename: str, source_platform: str, profile: dict, tick_rate_hz: int | None = None) -> dict[str, Any]:
    calls, incs, ids = _rules_index(source_platform)
    ex = sp.extract(source, filename, set(ids))
    cpp = sp.is_cpp(filename)
    qnx = profile.get("toolchain_adapter") == "qnx"
    caps = profile["capabilities"]
    changes: list[dict] = []
    ls = [0]
    for m in re.finditer("\n", source):
        ls.append(m.end())

    def line_start(off: int) -> int:
        import bisect
        return ls[bisect.bisect_right(ls, off) - 1]

    def target(rule: dict) -> tuple[str, str]:
        req = rule.get("requires", [])
        cs = caps.get(req[0], {}).get("status", "unknown") if req else None
        return _target_status(rule, cs, qnx)

    for inc in ex.includes:
        rule = incs.get(inc["path"]) or incs.get(os.path.basename(inc["path"]))
        if not rule:
            continue
        status, note = target(rule)
        if rule["strategy"] == "include":
            changes.append({"kind": "replace", "start": inc["start"], "end": inc["end"], "line": inc["line"], "col": inc["col"], "api": inc["path"],
                            "original": source[inc["start"]:inc["end"]],
                            "replacement": f"/* PocketLink: removed #include {'<' if inc['system'] else chr(34)}{inc['path']}{'>' if inc['system'] else chr(34)} - replaced by pl_compat.h */",
                            "helpers": rule["helpers"], "status": status, "manual": False, "explanation": rule["explanation"], "rule_confidence": rule["confidence"]})
        else:
            changes.append({"kind": "manual", "start": line_start(inc["start"]), "end": line_start(inc["start"]), "line": inc["line"], "col": inc["col"], "api": inc["path"],
                            "original": source[inc["start"]:inc["end"]],
                            "replacement": f"/* POCKETLINK-MANUAL({inc['path']}): {rule['explanation']} */\n",
                            "helpers": [], "status": status, "manual": True, "explanation": rule["explanation"] + (f" {note}" if note else ""),
                            "rule_confidence": rule["confidence"], "suggestion": rule.get("suggestion")})
    for c in ex.calls:
        rule = calls.get(c["name"])
        if not rule:
            continue
        status, note = target(rule)
        expl = rule["explanation"] + (f" {note}" if note else "")
        if rule.get("cpp_only") and not cpp:
            changes.append({"kind": "manual", "start": line_start(c["start"]), "end": line_start(c["start"]), "line": c["line"], "col": c["col"], "api": c["name"],
                            "original": c["name"], "replacement": f"/* POCKETLINK-MANUAL({c['name']}): requires C++; rename the file to .cpp */\n",
                            "helpers": [], "status": "unsupported", "manual": True, "explanation": expl + " This construct needs C++.", "rule_confidence": rule["confidence"]})
            continue
        if rule["strategy"] == "manual":
            changes.append({"kind": "manual", "start": line_start(c["start"]), "end": line_start(c["start"]), "line": c["line"], "col": c["col"], "api": c["name"],
                            "original": c["name"], "replacement": f"/* POCKETLINK-MANUAL({c['name']}): {rule['explanation']} */\n",
                            "helpers": [], "status": status, "manual": True, "explanation": expl, "rule_confidence": rule["confidence"],
                            "suggestion": rule.get("suggestion")})
        elif rule["strategy"] in ("helper", "hal", "rename"):
            repl = rule["replacement"]
            kind = "replace" if repl != c["name"] else "adapter"
            changes.append({"kind": kind, "start": c["func_start"], "end": c["func_end"], "line": c["line"], "col": c["col"], "api": c["name"],
                            "original": c["name"], "replacement": repl, "helpers": rule["helpers"], "status": status,
                            "manual": rule["manual_review"] or status in ("unsupported", "driver_required", "unknown"),
                            "explanation": expl, "rule_confidence": rule["confidence"], "requires": rule.get("requires", [])})
    for t in ex.idents:
        rule = ids.get(t["name"])
        if not rule:
            continue
        status, note = target(rule)
        expl = rule["explanation"] + (f" {note}" if note else "")
        if rule["strategy"] == "manual":
            changes.append({"kind": "manual", "start": line_start(t["start"]), "end": line_start(t["start"]), "line": t["line"], "col": t["col"], "api": t["name"],
                            "original": t["name"], "replacement": f"/* POCKETLINK-MANUAL({t['name']}): {rule['explanation']} */\n", "helpers": [], "status": status,
                            "manual": True, "explanation": expl, "rule_confidence": rule["confidence"]})
        else:
            changes.append({"kind": "adapter", "start": t["start"], "end": t["end"], "line": t["line"], "col": t["col"], "api": t["name"], "original": t["name"],
                            "replacement": rule["replacement"], "helpers": rule["helpers"], "status": status, "manual": True, "explanation": expl,
                            "rule_confidence": rule["confidence"], "requires": rule.get("requires", [])})
    # Constructs with no rule-driven rewrite: surface them (never silently drop)
    unresolved_constructs = []
    for m in ex.macros:
        if m["kind"] in ("avr_register", "stm32_register", "esp_register", "volatile_address", "isr", "inline_asm"):
            unresolved_constructs.append({"line": m["line"], "kind": m["kind"], "text": m["text"], "explanation": m["description"] + " - cannot be migrated mechanically."})
            changes.append({"kind": "manual", "start": line_start(m["start"]), "end": line_start(m["start"]), "line": m["line"], "col": m["col"], "api": m["text"][:40],
                            "original": m["text"], "replacement": f"/* POCKETLINK-MANUAL({m['kind']}): {m['description']} - rewrite behind the HAL */\n",
                            "helpers": [], "status": "unsupported", "manual": True, "explanation": m["description"], "rule_confidence": 0.8})
    # Arduino sketch entry point + prototypes
    names = {f["name"] for f in ex.functions}
    arduino_entry = source_platform == "arduino" and {"setup", "loop"} <= names and "main" not in names
    if arduino_entry:
        protos = []
        for f in ex.functions:
            if f["top_level"] and not f["static"] and f["name"] not in ("main",) and "::" not in f["name"]:
                protos.append(f["proto"].rstrip() + ";")
        first_fn = min(f["start"] for f in ex.functions)
        changes.append({"kind": "insert", "start": line_start(first_fn), "end": line_start(first_fn), "line": 1, "col": 1, "api": "forward declarations",
                        "original": "", "replacement": "/* PocketLink: forward declarations (Arduino IDE generated these implicitly) */\n" + "\n".join(protos) + "\n\n",
                        "helpers": [], "status": "supported_with_adapter", "manual": False, "explanation": "Arduino sketches may call functions before they are defined.", "rule_confidence": 0.9})
        changes.append({"kind": "append", "start": len(source), "end": len(source), "line": source.count("\n") + 1, "col": 1, "api": "main()",
                        "original": "", "replacement": '\n/* PocketLink: generated entry point for an Arduino sketch */\nint main(void) {\n    setup();\n    for (;;) { loop(); }\n    return 0;\n}\n',
                        "helpers": [], "status": "supported_with_adapter", "manual": False, "explanation": "Arduino runtime provides main(); on QNX it must be explicit.", "rule_confidence": 0.95})
    changes.sort(key=lambda c: (c["start"], c["end"], c["api"]))
    for i, c in enumerate(changes):
        c["id"] = f"c{i + 1}"
        c["auto"] = c["kind"] != "manual"
        c["default_accept"] = True
    tick = _tick_rate(source, ex, tick_rate_hz)
    needs_tick = any(h in ("freertos_core", "freertos_tasks", "freertos_queue", "freertos_sem") for c in changes for h in c["helpers"])
    unresolved = [c for c in changes if c["kind"] == "manual"]
    notes = []
    if needs_tick and tick["value"] is None:
        notes.append("FreeRTOS tick rate (configTICK_RATE_HZ) could not be determined. Supply it; until PL_TICK_RATE_HZ is defined the generated header stops compilation with #error (ticks are never assumed to be milliseconds).")
    if source_platform == "freertos":
        notes.append("FreeRTOS and POSIX synchronisation primitives differ in semantics (binary semaphore saturation, mutex ownership, timeout clock). Each mapped primitive is flagged for review.")
    if not qnx:
        notes.append(f"Selected target '{profile['board']}' is not a QNX target; migration rules produce QNX/POSIX code regardless.")
    return {"changes": changes, "unresolved": unresolved, "tick_rate": tick, "needs_tick_rate": needs_tick, "notes": notes,
            "parser": ex.parser, "filename": filename, "source_platform": source_platform, "constructs": unresolved_constructs,
            "helpers_available": sorted(R.load_all()["helpers"])}


def _collect_helpers(ids: list[str]) -> list[str]:
    meta = R.load_all()["helpers"]
    order: list[str] = []

    def visit(h: str) -> None:
        if h in order:
            return
        for d in meta[h]["deps"]:
            visit(d)
        order.append(h)
    visit("common")
    for h in ids:
        visit(h)
    return order


def build_header(helper_ids: list[str], tick_rate: int | None, rule_info: str = "") -> str:
    meta = R.load_all()["helpers"]
    order = _collect_helpers(helper_ids)
    parts = ["/* pl_compat.h - generated by PocketLink migration engine (deterministic, rule-based; no AI).",
             " * Contains ONLY the helpers needed by the accepted changes. Review the SEMANTIC NOTES in each section. */",
             "#ifndef PL_COMPAT_H", "#define PL_COMPAT_H", ""]
    if any(meta[h].get("needs_tick_rate") for h in order) and tick_rate:
        parts += [f"#define PL_TICK_RATE_HZ {tick_rate} /* from configTICK_RATE_HZ - verify against your FreeRTOSConfig.h */", ""]
    for h in order:
        parts.append(f"/* ===== helper: {h} - {meta[h]['description']} ===== */")
        parts.append(R.helper_text(h).rstrip())
        parts.append("")
    parts.append("#endif /* PL_COMPAT_H */")
    return "\n".join(parts) + "\n"


def apply(source: str, filename: str, analysis: dict, accepted: list[str] | None, profile: dict) -> dict[str, Any]:
    chosen = [c for c in analysis["changes"] if (accepted is None and c["default_accept"]) or (accepted is not None and c["id"] in accepted)]
    applied, skipped = [], []
    last_start = len(source) + 1
    edits = []
    for c in sorted(chosen, key=lambda c: (c["start"], c["end"]), reverse=True):
        if c["end"] > last_start and c["start"] != c["end"]:
            skipped.append({"id": c["id"], "reason": "overlaps another accepted change"})
            continue
        edits.append(c)
        if c["start"] != c["end"]:
            last_start = c["start"]
    out = source
    for c in edits:
        out = out[:c["start"]] + c["replacement"] + out[c["end"]:]
        applied.append(c["id"])
    helpers = sorted({h for c in chosen if c["id"] in applied for h in c["helpers"]})
    need_compat = bool(helpers)
    if need_compat:
        out = '#include "pl_compat.h"\n' + out
    files: dict[str, str] = {}
    stem, ext = os.path.splitext(filename)
    new_name = stem + (".cpp" if ext.lower() == ".ino" else ext)
    files[new_name] = out
    meta = R.load_all()["helpers"]
    needs_hal = any(meta[h].get("needs_hal") for h in _collect_helpers(helpers))
    if need_compat:
        files["pl_compat.h"] = build_header(helpers, analysis["tick_rate"]["value"])
    hal_sources = []
    if needs_hal:
        from ..config import QNX_SRC_DIR
        for hf in HAL_FILES:
            p = QNX_SRC_DIR / "hal" / hf
            if p.is_file():
                files[hf] = p.read_text()
        hal_sources = ["pl_hal_posix.c"]
    diff = "".join(difflib.unified_diff(source.splitlines(True), out.splitlines(True), f"a/{filename}", f"b/{new_name}"))
    unresolved_left = [c for c in analysis["unresolved"] if c["id"] in applied or True]
    return {"files": files, "main_file": new_name, "original": source, "migrated": out, "diff": diff, "applied": applied, "skipped": skipped,
            "helpers": _collect_helpers(helpers) if need_compat else [], "hal_sources": hal_sources,
            "unresolved_count": len(unresolved_left), "needs_cpp": any(meta[h].get("cpp_only") for h in helpers),
            "tick_rate": analysis["tick_rate"], "labels": {"generated_by": "PocketLink deterministic migration engine", "ai_generated": False}}


def unified_stats(diff: str) -> dict:
    add = sum(1 for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++"))
    rem = sum(1 for l in diff.splitlines() if l.startswith("-") and not l.startswith("---"))
    return {"added": add, "removed": rem}
