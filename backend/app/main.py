"""PocketLink backend entry point (FastAPI)."""
from __future__ import annotations

import os
import re

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import config
from .api import access, builds, devices, engines, hardware_api, lab_reports, projects, realtime, system
from .database import db

TOKEN = os.environ.get("POCKETLINK_TOKEN")
LOCAL_ORIGIN = re.compile(r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|file://|null|app://.*)$")

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.ensure_dirs()
    db.init_db()
    from .devices import discovery
    from .remote_access.ssh_manager import ssh
    discovery.watcher.start()
    yield
    discovery.watcher.stop()
    ssh.disconnect_all()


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


for r in (system, devices, projects, engines, builds, realtime, lab_reports, access, hardware_api):
    app.include_router(r.router, prefix="/api" if r is not system else "/api")
# WebSocket routes live on the same routers; expose them at /ws/* too
app.include_router(system.router, include_in_schema=False)
app.include_router(devices.router, include_in_schema=False)
app.include_router(access.router, include_in_schema=False)  # exposes /ws/terminal, /ws/vnc at the root


def _install_error_handlers() -> None:
    """Map service-layer exceptions to JSON errors: {detail: {code?, message}} with the right HTTP status."""
    from .hardware import gpio_manager, i2c_manager, pwm_manager, spi_manager, uart_manager
    from .provisioning import os_configuration, package_manager, service_manager
    from .remote_access.sftp_manager import FileError
    from .remote_access.ssh_manager import SSHError

    def mk(status_attr: str, msg_attr: str):
        async def h(_req, exc):
            return JSONResponse({"detail": getattr(exc, msg_attr)}, status_code=getattr(exc, status_attr))
        return h
    app.add_exception_handler(SSHError, lambda _r, e: JSONResponse({"detail": {"code": e.code, "message": e.message, **e.extra}}, status_code=e.status))
    for cls in (FileError, gpio_manager.GpioError, pwm_manager.PwmError, uart_manager.UartError, i2c_manager.I2cError, spi_manager.SpiError, package_manager.PkgError,
                service_manager.ServiceError, os_configuration.ProvisionError):
        app.add_exception_handler(cls, mk("status", "msg"))


_install_error_handlers()


def _parent_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _watch_parent(pid: int) -> None:
    """Exit when the Electron parent disappears so the backend is never orphaned."""
    import threading
    import time

    def loop() -> None:
        while True:
            time.sleep(1.5)
            if not _parent_alive(pid):
                os._exit(0)
    threading.Thread(target=loop, daemon=True, name="parent-watch").start()


def run() -> None:
    import uvicorn
    port = int(os.environ.get("POCKETLINK_PORT", "8765"))
    if os.environ.get("POCKETLINK_PARENT_PID"):
        _watch_parent(int(os.environ["POCKETLINK_PARENT_PID"]))
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="info", timeout_graceful_shutdown=3)


if __name__ == "__main__":
    run()
