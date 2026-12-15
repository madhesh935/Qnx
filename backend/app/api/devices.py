from __future__ import annotations

from fastapi import APIRouter, HTTPException, WebSocket

from ..communication.serial_bridge import bridge
from ..models.schemas import SerialConfirm, TargetIn, TargetTest
from ..services import devices, targets
from ..utils.wsauth import guard

router = APIRouter()


@router.get("/devices/serial")
def serial_ports(probe: bool = True):
    return {"ports": devices.list_serial(probe), "note": "Board family is a probable match from USB VID/PID only; confirm manually."}


@router.post("/devices/serial/confirm")
def confirm(c: SerialConfirm):
    return devices.confirm_board(c.port, c.board_id, c.serial_number, c.vid_pid)


@router.get("/targets")
def list_targets():
    return targets.list_targets()


@router.post("/targets", status_code=201)
def create_target(t: TargetIn):
    try:
        return targets.save(t.model_dump())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"could not save target: {e}")


@router.put("/targets/{tid}")
def update_target(tid: int, t: TargetIn):
    data = t.model_dump()
    if not data.get("secret"):
        data.pop("secret")
    try:
        return targets.save(data, tid)
    except KeyError:
        raise HTTPException(404, "target not found")


@router.delete("/targets/{tid}")
def delete_target(tid: int):
    if not targets.delete(tid):
        raise HTTPException(404, "target not found")
    return {"deleted": tid}


@router.post("/targets/{tid}/test")
def test_target(tid: int, body: TargetTest = TargetTest()):
    try:
        return targets.test_target(tid, body.accept_host_key)
    except KeyError:
        raise HTTPException(404, "target not found")


@router.post("/targets/{tid}/forget-host-key")
def forget_host_key(tid: int):
    from ..database import db
    with db.session() as s:
        t = s.get(db.Target, tid)
        if not t:
            raise HTTPException(404, "target not found")
        t.host_key_fingerprint = None
        t.host_key_type = None
    return {"ok": True}


@router.websocket("/ws/serial")
async def ws_serial(ws: WebSocket, port: str, baud: int = 115200):
    if not await guard(ws):
        return
    await ws.accept()
    await bridge(ws, port, baud)
