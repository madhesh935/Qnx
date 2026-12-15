"""Serial monitor bridge: PySerial <-> asyncio WebSocket."""
from __future__ import annotations

import asyncio

import serial


async def bridge(ws, port: str, baud: int) -> None:  # noqa: ANN001
    loop = asyncio.get_running_loop()
    try:
        ser = serial.Serial(port, baud, timeout=0.1)
    except (serial.SerialException, OSError, ValueError) as e:
        await ws.send_json({"type": "error", "message": f"cannot open {port}: {e}"})
        await ws.close()
        return
    await ws.send_json({"type": "open", "port": port, "baud": baud})
    stop = asyncio.Event()

    def reader() -> None:
        while not stop.is_set():
            try:
                data = ser.read(4096)
            except (serial.SerialException, OSError) as e:
                asyncio.run_coroutine_threadsafe(ws.send_json({"type": "error", "message": str(e)}), loop)
                break
            if data:
                asyncio.run_coroutine_threadsafe(ws.send_json({"type": "data", "text": data.decode("utf-8", "replace"), "bytes": len(data)}), loop)
        stop.set()

    t = loop.run_in_executor(None, reader)
    try:
        while not stop.is_set():
            try:
                msg = await asyncio.wait_for(ws.receive_json(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            if msg.get("type") == "write":
                ser.write(str(msg.get("text", "")).encode())
            elif msg.get("type") == "baud":
                ser.baudrate = int(msg["baud"])
    except Exception:  # noqa: BLE001 - websocket closed
        pass
    finally:
        stop.set()
        await t
        ser.close()
