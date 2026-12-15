"""Loader for migration_rules/*.json."""
from __future__ import annotations

import json
from functools import lru_cache

from ..config import RULES_DIR


@lru_cache(maxsize=1)
def load_all() -> dict:
    sets = {}
    for f in ("arduino_to_qnx", "freertos_to_qnx", "generic_to_qnx"):
        p = RULES_DIR / f"{f}.json"
        sets[f] = json.loads(p.read_text()) if p.is_file() else {"rules": []}
    helpers = {}
    hp = RULES_DIR / "helpers" / "index.json"
    if hp.is_file():
        helpers = json.loads(hp.read_text())
    return {"sets": sets, "helpers": helpers}


def rules_for(platform: str) -> list[dict]:
    """Rules applied when the *source* platform is ``platform`` (generic rules always included)."""
    s = load_all()["sets"]
    out: list[dict] = []
    if platform in ("arduino", "auto", "esp-idf"):
        out += s["arduino_to_qnx"]["rules"]
    if platform in ("freertos", "auto", "esp-idf"):
        out += s["freertos_to_qnx"]["rules"]
    out += s["generic_to_qnx"]["rules"]
    return out


def all_rules() -> list[dict]:
    s = load_all()["sets"]
    return [r for k in s for r in s[k]["rules"]]


def helper_text(hid: str) -> str:
    from ..config import RULES_DIR as R
    meta = load_all()["helpers"][hid]
    return (R / "helpers" / meta["file"]).read_text()
