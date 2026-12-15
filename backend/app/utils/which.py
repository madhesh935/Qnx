"""Executable lookup that also checks the usual install folders, because installers (QEMU, Arduino CLI...) often do not
add themselves to the PATH of an already-running program."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

_PF = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")]
KNOWN_DIRS: dict[str, list[str]] = {
    "qemu-system-x86_64": [f"{p}\\qemu" for p in _PF if p] + ["/usr/local/bin", "/opt/homebrew/bin", "/usr/bin"],
    "qemu-system-aarch64": [f"{p}\\qemu" for p in _PF if p] + ["/usr/local/bin", "/opt/homebrew/bin", "/usr/bin"],
    "arduino-cli": [f"{p}\\Arduino CLI" for p in _PF if p] + [str(Path.home() / "bin"), "/usr/local/bin"],
}


def find_exe(name: str, extra_dirs: list[str] | None = None) -> str | None:
    """shutil.which first, then well-known install folders (and any extra_dirs). Returns the full path or None."""
    found = shutil.which(name)
    if found:
        return found
    for d in [*(extra_dirs or []), *KNOWN_DIRS.get(name, [])]:
        if d and Path(d).is_dir():
            hit = shutil.which(name, path=d)
            if hit:
                return hit
    return None
