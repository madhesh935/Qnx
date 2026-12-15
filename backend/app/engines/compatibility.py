"""Source compatibility scanner.

Scoring rules (documented, deterministic - the score is only ever derived from the findings shown to the user):

    score = max(0, 100 - sum(penalties))
    penalty per finding = STATUS_WEIGHT[status] + (MANUAL_EXTRA if manual_review and status != 'supported')
    STATUS_WEIGHT: supported 0, supported_with_adapter 1, unknown 3, driver_required 5, unsupported 8
    An unrecognised header is an 'unknown' finding with weight 1.
    Repeated identical (api, status) findings count at most MAX_REPEAT (3) times, so one API used 100 times
    does not zero the score; every occurrence is still listed.
    Grades: >= 85 high, 60..84 moderate, < 60 low.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from . import capability_mapper as cm
from . import rules as R
from . import source_parser as sp

STATUS_WEIGHT = {"supported": 0, "supported_with_adapter": 1, "unknown": 3, "driver_required": 5, "unsupported": 8}
MANUAL_EXTRA = 1
MAX_REPEAT = 3
STD_HEADERS = set("""assert.h ctype.h errno.h float.h limits.h math.h setjmp.h signal.h stdarg.h stdbool.h stddef.h stdint.h stdio.h stdlib.h
string.h time.h inttypes.h unistd.h fcntl.h pthread.h sched.h semaphore.h termios.h poll.h dirent.h netdb.h stdatomic.h
sys/types.h sys/stat.h sys/time.h sys/select.h sys/socket.h sys/mman.h sys/wait.h sys/ioctl.h sys/utsname.h sys/neutrino.h sys/iomsg.h sys/syspage.h
sys/netmgr.h sys/dispatch.h sys/procmgr.h sys/slog2.h sys/resmgr.h hw/inout.h arpa/inet.h netinet/in.h mqueue.h
iostream string vector map cstdint cstdio cstdlib cstring cmath thread mutex chrono atomic algorithm memory functional array""".split())
SLEEP_BLOCKING = {"sleep": "blocking sleep", "usleep": "blocking sleep", "scanf": "blocking stdin read", "getchar": "blocking stdin read", "gets": "unsafe blocking read", "fgets": "potentially blocking read"}


def detect_platform(ex: sp.Extracted) -> str:
    inc = " ".join(i["path"].lower() for i in ex.includes)
    names = {c["name"] for c in ex.calls}
    if "arduino.h" in inc or {"setup", "loop"} <= {f["name"] for f in ex.functions}:
        return "arduino"
    if "freertos" in inc or "task.h" in inc or names & {"xTaskCreate", "vTaskDelay"}:
        return "freertos"
    if "esp_" in inc or "driver/gpio" in inc or "esp_log" in inc:
        return "esp-idf"
    if "neutrino" in inc:
        return "qnx"
    if "pthread" in inc or "unistd" in inc:
        return "posix"
    return "generic"


def _target_status(rule: dict, cap_status: str | None, qnx_target: bool) -> tuple[str, str]:
    """Combine the rule's own status with the selected target's capability. Returns (status, extra_note)."""
    rs = rule["status"]
    if not qnx_target:
        # Rules describe migration *to QNX*; for other targets only the capability statement is meaningful.
        if cap_status:
            return cap_status, "Rules are written for QNX destinations; status reflects the target capability only."
        return "unknown", "No migration rules exist for this destination; verify manually."
    if not cap_status:
        return rs, ""
    if rule["strategy"] == "hal":
        mapped = {"supported": "supported_with_adapter", "supported_with_adapter": "supported_with_adapter"}.get(cap_status, cap_status)
        return mapped, f"Target capability '{rule['requires'][0]}' is {cap_status.replace('_', ' ')}."
    return cm.worse(rs, cap_status), (f"Target capability '{rule['requires'][0]}' is {cap_status.replace('_', ' ')}." if cap_status != "supported" else "")


def scan_text(source: str, filename: str, profile: dict, platform: str = "auto", runtime: dict | None = None) -> tuple[list[dict], dict]:
    ident_names = {r["api"] for r in R.all_rules() if r["kind"] == "identifier"}
    ex = sp.extract(source, filename, ident_names)
    plat = detect_platform(ex) if platform == "auto" else platform
    rules = R.rules_for(plat if plat in ("arduino", "freertos", "esp-idf") else ("auto" if plat == "generic" else plat))
    # arduino/freertos mix is common (ESP32): when auto-detected as esp-idf use both
    if plat in ("posix", "qnx"):
        rules = R.rules_for("generic")
    by_call: dict[str, dict] = {}
    by_inc: dict[str, dict] = {}
    by_id: dict[str, dict] = {}
    for r in rules:
        (by_inc if r["kind"] == "include" else by_id if r["kind"] == "identifier" else by_call)[r["api"]] = r
    qnx_target = profile.get("toolchain_adapter") == "qnx"
    caps = profile["capabilities"]
    cpp = sp.is_cpp(filename)
    findings: list[dict] = []

    def add(line: int, col: int, api: str, rule: dict | None, status: str, severity: str, expl: str, sugg: str | None,
            conf: float, manual: bool, requires: list[str], kind: str, category: str, adapter: str | None = None):
        findings.append({"file": filename, "line": line, "col": col, "api": api, "kind": kind, "category": category,
                         "severity": severity, "status": status, "explanation": expl, "suggestion": sugg,
                         "adapter": adapter, "confidence": conf, "manual_review": manual, "requires": requires})

    def from_rule(line, col, api, rule, kind):
        req = rule.get("requires", [])
        cap_status = caps.get(req[0], {}).get("status", "unknown") if req else None
        if req and cap_status is None:
            cap_status = "unknown"
        status, note = _target_status(rule, cap_status, qnx_target)
        manual = rule["manual_review"] or status in ("unsupported", "driver_required", "unknown")
        expl = rule["explanation"] + (f" {note}" if note else "")
        sugg = rule.get("suggestion") or (f"Replace with {rule['replacement']}()" if rule["strategy"] in ("helper", "hal") and rule["replacement"] != api else
                                           ("Included via generated pl_compat.h helper" if rule["strategy"] in ("helper", "hal") else None))
        sev = rule["severity"]
        if status == "unsupported" and sev != "error":
            sev = "error"
        if rule.get("cpp_only") and not cpp:
            status, manual, sev = "unsupported", True, "error"
            expl += " This construct needs C++ (rename the file to .cpp)."
        adapter = rule["adapter"] if rule["strategy"] in ("helper", "hal") and qnx_target else None
        add(line, col, api, rule, status, sev, expl, sugg, rule["confidence"], manual, req, kind, rule["category"], adapter)

    for inc in ex.includes:
        p = inc["path"]
        rule = by_inc.get(p) or by_inc.get(os.path.basename(p))
        if rule:
            from_rule(inc["line"], inc["col"], p, rule, "include")
        elif inc["system"] and p not in STD_HEADERS and os.path.basename(p) not in STD_HEADERS:
            add(inc["line"], inc["col"], p, None, "unknown", "info", "Header not recognised by PocketLink; verify it exists in the QNX target sysroot.", None, 0.5, True, [], "include", "header")
    for c in ex.calls:
        rule = by_call.get(c["name"])
        if rule:
            from_rule(c["line"], c["col"], c["name"], rule, "call")
        elif c["name"] in SLEEP_BLOCKING:
            add(c["line"], c["col"], c["name"], None, "supported", "info", f"{SLEEP_BLOCKING[c['name']]}: acceptable on QNX but not deterministic in hard real-time paths.", None, 0.8, False, [], "call", "blocking")
    for t in ex.idents:
        rule = by_id.get(t["name"])
        if rule:
            from_rule(t["line"], t["col"], t["name"], rule, "identifier")
    # Constructs found by the masked-source pass
    for m in ex.macros:
        k = m["kind"]
        req = ["direct_register_access"] if k in ("avr_register", "stm32_register", "esp_register", "volatile_address") else (["interrupts"] if k == "isr" else [])
        cs = caps.get(req[0], {}).get("status", "unknown") if req else "unsupported"
        if k == "inline_asm":
            status, sev, expl = "unsupported", "error", "Inline assembly is architecture specific; rewrite portably or provide per-architecture variants."
        elif k == "progmem":
            status, sev, expl = "supported_with_adapter", "warning", "AVR flash-resident data access: PROGMEM is a no-op on QNX; pgm_read_* must become plain reads."
        elif k == "isr":
            status, sev, expl = "unsupported", "error", "Interrupt handlers do not exist as a language construct in user-space QNX; use InterruptAttachEvent() with a thread/pulse."
        else:
            status = "unsupported" if cs in ("unsupported", "unknown") else cs
            sev = "error"
            expl = f"{m['description']}: MCU register maps do not exist on {profile['board']}. Requires a rewrite behind the HAL, not a migration."
        add(m["line"], m["col"], m["text"][:60], None, status, sev, expl, "Move into a HAL adapter (pl_hal.h) or use mmap_device_io() on a verified QNX target", 0.8, True, req, "construct", k)
    # dynamic allocation in C++ (new/delete are not call_expressions)
    for m in re.finditer(r"\bnew\s+[A-Za-z_]", sp.mask_comments_strings(source)):
        line = source.count("\n", 0, m.start()) + 1
        add(line, 1, "new", None, "supported", "info", "Dynamic allocation: available, but non-deterministic in hard real-time paths.", None, 0.7, False, [], "construct", "dynamic_memory")
    # Arduino structure
    names = {f["name"] for f in ex.functions}
    if {"setup", "loop"} <= names and "main" not in names:
        f = next(f for f in ex.functions if f["name"] == "setup")
        add(f["line"], 1, "setup()/loop()", None, "supported_with_adapter", "warning", "Arduino entry points have no main(); the migration engine generates one.", "Generated int main(){ setup(); for(;;) loop(); }", 0.95, False, [], "construct", "entry", "migration")
    findings.sort(key=lambda f: (f["file"], f["line"], f["col"]))
    return findings, {"parser": ex.parser, "platform": plat, "parse_errors": ex.parse_errors, "includes": [i["path"] for i in ex.includes],
                      "defines": ex.defines}


def score(findings: list[dict]) -> dict[str, Any]:
    seen: dict[tuple[str, str], int] = {}
    total = 0.0
    breakdown = []
    for f in findings:
        w = STATUS_WEIGHT.get(f["status"], 3)
        if f["kind"] == "include" and f["status"] == "unknown":
            w = 1
        if f["manual_review"] and f["status"] != "supported":
            w += MANUAL_EXTRA
        key = (f["api"], f["status"])
        seen[key] = seen.get(key, 0) + 1
        counted = seen[key] <= MAX_REPEAT
        pen = w if counted else 0
        total += pen
        if pen:
            breakdown.append({"file": f["file"], "line": f["line"], "api": f["api"], "status": f["status"], "penalty": pen})
    sc = max(0, round(100 - total))
    return {"score": sc, "grade": "high" if sc >= 85 else "moderate" if sc >= 60 else "low", "total_penalty": total,
            "breakdown": breakdown,
            "rules": {"status_weight": STATUS_WEIGHT, "manual_review_extra": MANUAL_EXTRA, "max_repeat_per_api_status": MAX_REPEAT,
                      "unknown_header_weight": 1, "formula": "score = max(0, 100 - sum(penalties))"}}


def scan_project(project_dir: Path, files: list[str], profile: dict, platform: str = "auto", runtime: dict | None = None) -> dict[str, Any]:
    all_findings: list[dict] = []
    per_file = []
    for rel in files:
        p = project_dir / rel
        try:
            text = p.read_text(errors="replace")
        except OSError as e:
            per_file.append({"file": rel, "error": str(e)})
            continue
        f, meta = scan_text(text, rel, profile, platform, runtime)
        all_findings += f
        per_file.append({"file": rel, "findings": len(f), **meta})
    reqs = sorted({r for f in all_findings for r in f["requires"]})
    comp = cm.compare(profile["id"], reqs, runtime) if reqs else {"rows": [], "summary": {}, "all_supported": True}
    counts = {s: sum(f["status"] == s for f in all_findings) for s in cm.STATUSES}
    return {"profile_id": profile["id"], "board": profile["board"], "files": per_file, "findings": all_findings, "counts": counts,
            "required_capabilities": comp, "score": score(all_findings),
            "manual_review_count": sum(f["manual_review"] for f in all_findings),
            "provenance": "static-analysis", "notes": ["Static analysis of source text. Capability statuses are static reference data unless marked runtime-evidence."]}
