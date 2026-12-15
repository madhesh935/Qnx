"""PocketLink backend entry point (FastAPI)."""
from __future__ import annotations

import os
import re

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import config
from .api import builds, devices, engines, lab_reports, projects, realtime, system
from .database import db

TOKEN = os.environ.get("POCKETLINK_TOKEN")
LOCAL_ORIGIN = re.compile(r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|file://|null|app://.*)$")

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.ensure_dirs()
    db.init_db()
    yield


app = FastAPI(title="PocketLink backend", version=config.APP_VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origin_regex=r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|null)$", allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def guard(request: Request, call_next):
    """The API can execute builds and SSH commands: only the local app may call it.
    With POCKETLINK_TOKEN set (Electron mode) a matching token header is mandatory; otherwise the Origin, if any, must be local."""
    if request.method != "OPTIONS" and request.url.path != "/api/health":
        if TOKEN:
            if request.headers.get("x-pocketlink-token") != TOKEN and request.query_params.get("token") != TOKEN:
                return JSONResponse({"detail": "missing or invalid token"}, status_code=401)
        else:
            origin = request.headers.get("origin")
            if origin and not LOCAL_ORIGIN.match(origin):
                return JSONResponse({"detail": "origin not allowed"}, status_code=403)
    return await call_next(request)


for r in (system, devices, projects, engines, builds, realtime, lab_reports):
    app.include_router(r.router, prefix="/api" if r is not system else "/api")
# WebSocket routes live on the same routers; expose them at /ws/* too
app.include_router(system.router, include_in_schema=False)
app.include_router(devices.router, include_in_schema=False)


def run() -> None:
    import uvicorn
    port = int(os.environ.get("POCKETLINK_PORT", "8765"))
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    run()
