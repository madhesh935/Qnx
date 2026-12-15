"""Safe workspace path handling."""
from __future__ import annotations

import re
from pathlib import Path


class PathError(ValueError):
    pass


_SLUG = re.compile(r"[^A-Za-z0-9._-]+")


def slugify(name: str) -> str:
    s = _SLUG.sub("-", name.strip()).strip("-.")
    return s[:64] or "project"


def safe_join(root: Path, rel: str) -> Path:
    """Resolve ``rel`` under ``root``; reject absolute paths, traversal, and symlink escapes."""
    if rel is None or rel == "":
        raise PathError("empty path")
    if "\x00" in rel:
        raise PathError("NUL in path")
    p = Path(rel)
    if p.is_absolute() or rel.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", rel):
        raise PathError("absolute paths are not allowed")
    root_r = root.resolve()
    target = (root_r / p).resolve()
    try:
        target.relative_to(root_r)
    except ValueError as e:
        raise PathError("path escapes the project directory") from e
    return target
