"""Authentication for WebSocket endpoints (HTTP middleware does not cover WebSockets)."""
from __future__ import annotations

import os
import re

from fastapi import WebSocket

LOCAL_ORIGIN = re.compile(r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|file://|null|app://.*)$")


async def guard(ws: WebSocket) -> bool:
    """Accept only local callers that present the per-run token (Electron mode) or a local Origin (dev mode).
    Closes the socket with 4401/4403 and returns False when rejected; call before ws.accept()."""
    token = os.environ.get("POCKETLINK_TOKEN")
    if token:
        if ws.query_params.get("token") != token:
            await ws.close(code=4401)
            return False
    else:
        origin = ws.headers.get("origin")
        if origin and not LOCAL_ORIGIN.match(origin):
            await ws.close(code=4403)
            return False
    return True
