"""Thread-safe event bus feeding the /ws/events WebSocket."""
from __future__ import annotations

import asyncio
import itertools
import threading
import time
from collections import deque
from typing import Any

_lock = threading.Lock()
_history: deque[dict[str, Any]] = deque(maxlen=1000)
_subs: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
_seq = itertools.count(1)


def publish(kind: str, **payload: Any) -> dict[str, Any]:
    ev = {"seq": next(_seq), "ts": time.time(), "kind": kind, **payload}
    with _lock:
        _history.append(ev)
        subs = list(_subs)
    for loop, q in subs:
        try:
            loop.call_soon_threadsafe(q.put_nowait, ev)
        except RuntimeError:
            pass
    return ev


def subscribe(loop: asyncio.AbstractEventLoop) -> tuple[asyncio.Queue, list[dict[str, Any]]]:
    q: asyncio.Queue = asyncio.Queue(maxsize=5000)
    with _lock:
        _subs.append((loop, q))
        hist = list(_history)[-200:]
    return q, hist


def unsubscribe(q: asyncio.Queue) -> None:
    with _lock:
        _subs[:] = [s for s in _subs if s[1] is not q]


def history() -> list[dict[str, Any]]:
    with _lock:
        return list(_history)
