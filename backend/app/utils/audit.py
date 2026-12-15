"""Audit log: privileged / session-level actions are recorded in the DB and a JSONL file. Secrets are never logged."""
from __future__ import annotations

import json
import time
from typing import Any

from .. import config
from ..database import db

_SENSITIVE = ("password", "secret", "passphrase", "psk", "token", "sudo")


def _scrub(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: ("***" if any(w in k.lower() for w in _SENSITIVE) else _scrub(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    return v


def log(action: str, target: str | None = None, ok: bool = True, **details: Any) -> None:
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "action": action, "target": target, "ok": ok, "details": _scrub(details)}
    try:
        db.add_record("audit", entry, status="ok" if ok else "denied")
        config.ensure_dirs()
        with open(config.DATA_DIR / "audit.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:  # noqa: BLE001 - auditing must never break the operation
        pass
