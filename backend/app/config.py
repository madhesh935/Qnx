"""Paths and runtime configuration for the PocketLink backend."""
from __future__ import annotations

import os
from pathlib import Path

# Resource root: repository root in development, Electron "resources" dir when packaged.
RESOURCE_ROOT = Path(os.environ.get("POCKETLINK_RESOURCES") or Path(__file__).resolve().parents[2])
DATA_DIR = Path(os.environ.get("POCKETLINK_DATA") or (Path.home() / ".pocketlink"))
WORKSPACE_DIR = DATA_DIR / "workspaces"
EVIDENCE_DIR = DATA_DIR / "evidence"
DB_PATH = DATA_DIR / "pocketlink.db"
SECRET_KEY_PATH = DATA_DIR / "secret.key"

PROFILES_DIR = RESOURCE_ROOT / "hardware_profiles"
RULES_DIR = RESOURCE_ROOT / "migration_rules"
QNX_SRC_DIR = RESOURCE_ROOT / "qnx"
EXAMPLES_DIR = RESOURCE_ROOT / "examples"

APP_VERSION = "0.1.0"


def ensure_dirs() -> None:
    for d in (DATA_DIR, WORKSPACE_DIR, EVIDENCE_DIR):
        d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(DATA_DIR, 0o700)
    except OSError:
        pass
