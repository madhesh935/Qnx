"""Hardware capability database + comparison engine.

Profiles under hardware_profiles/*.json are STATIC REFERENCE data. Runtime evidence (e.g. device nodes found
over SSH on a registered target) is kept separately and shown as 'runtime-evidence'; it never silently upgrades
a static status.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from ..config import PROFILES_DIR

STATUSES = ["supported", "supported_with_adapter", "driver_required", "unsupported", "unknown"]
BADNESS = {"supported": 0, "supported_with_adapter": 1, "driver_required": 2, "unknown": 2.5, "unsupported": 3}

CAPABILITY_LABELS = {
    "gpio": "GPIO", "adc": "ADC", "pwm": "PWM", "uart": "UART", "spi": "SPI", "i2c": "I2C", "timers": "Timers",
    "threads": "Threads", "ipc_native": "Native IPC", "real_time_sched": "Real-time scheduling", "interrupts": "Interrupts",
    "network": "Network", "filesystem": "Filesystem", "dynamic_memory": "Dynamic memory", "direct_register_access": "Direct register access",
}


@lru_cache(maxsize=1)
def _load() -> dict[str, dict]:
    out = {}
    for p in sorted(PROFILES_DIR.glob("*.json")):
        try:
            d = json.loads(p.read_text())
            out[d["id"]] = d
        except (OSError, ValueError, KeyError):
            continue
    return out


def reload() -> None:
    _load.cache_clear()


def list_profiles() -> list[dict]:
    return [{"id": p["id"], "board": p["board"], "kind": p.get("kind"), "architecture": p["architecture"],
             "operating_system": p["operating_system"], "toolchain_adapter": p["toolchain_adapter"]} for p in _load().values()]


def get_profile(pid: str) -> dict | None:
    return _load().get(pid)


def worse(a: str, b: str) -> str:
    return a if BADNESS[a] >= BADNESS[b] else b


def compare(profile_id: str, requirements: list[str], runtime: dict[str, dict] | None = None) -> dict[str, Any]:
    prof = get_profile(profile_id)
    if not prof:
        raise KeyError(profile_id)
    rows = []
    for req in sorted(set(requirements)):
        cap = prof["capabilities"].get(req)
        if cap is None:
            rows.append({"capability": req, "label": CAPABILITY_LABELS.get(req, req), "status": "unknown",
                         "note": "Not described in this hardware profile.", "basis": "static-reference", "verified": False})
            continue
        row = {"capability": req, "label": CAPABILITY_LABELS.get(req, req), "status": cap["status"], "note": cap["note"],
               "basis": cap.get("basis", "static-reference"), "verified": bool(cap.get("verified"))}
        if runtime and req in runtime:
            row["runtime_evidence"] = runtime[req]
        rows.append(row)
    summary = {s: sum(r["status"] == s for r in rows) for s in STATUSES}
    return {"profile": prof["id"], "board": prof["board"], "rows": rows, "summary": summary,
            "all_supported": all(r["status"] in ("supported", "supported_with_adapter") for r in rows) if rows else True,
            "note": "Statuses come from static reference data unless a runtime_evidence entry is present."}


_DEV_PATTERNS = {"uart": "ser", "spi": "spi", "i2c": "i2c", "gpio": "gpio", "pwm": "pwm", "adc": "adc"}


def runtime_overlay(dev_listing: list[str] | None) -> dict[str, dict]:
    """Turn a registered target's /dev listing into evidence entries. Presence of a device node only shows that
    a driver exposed it; it is evidence, not proof the peripheral works end-to-end."""
    if not dev_listing:
        return {}
    out: dict[str, dict] = {}
    for cap, prefix in _DEV_PATTERNS.items():
        hits = [d for d in dev_listing if d.lower().startswith(prefix)]
        if hits:
            out[cap] = {"device_nodes": hits[:8], "basis": "ssh:/dev listing", "meaning": "driver exposes device node(s)"}
    return out
