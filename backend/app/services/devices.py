"""USB serial device discovery (PySerial). VID/PID only yields *probable* board families."""
from __future__ import annotations

from typing import Any

from ..database import db

# (vid, pid or None) -> [(board_id, label)]. These are hints: many boards share bridge chips.
VIDPID_HINTS: list[tuple[int, int | None, list[tuple[str, str]]]] = [
    (0x2341, 0x0043, [("arduino_uno", "Arduino Uno (R3)")]),
    (0x2341, 0x0001, [("arduino_uno", "Arduino Uno")]),
    (0x2341, 0x0042, [("arduino_mega", "Arduino Mega 2560")]),
    (0x2341, None, [("arduino_other", "Arduino-branded board")]),
    (0x1A86, 0x7523, [("esp32", "ESP32 dev board (CH340 bridge)"), ("arduino_uno", "Arduino clone (CH340)")]),
    (0x10C4, 0xEA60, [("esp32", "ESP32 dev board (CP210x bridge)"), ("esp8266", "ESP8266 board (CP210x)")]),
    (0x0403, 0x6001, [("arduino_uno", "Arduino (FTDI FT232)"), ("generic_serial", "Generic FTDI adapter")]),
    (0x0403, 0x6015, [("generic_serial", "FTDI FT231X adapter")]),
    (0x303A, None, [("esp32", "Espressif native-USB device (ESP32-S2/S3/C3)")]),
    (0x2E8A, None, [("rp2040", "Raspberry Pi Pico (RP2040)")]),
]


def probable_boards(vid: int | None, pid: int | None) -> list[dict]:
    if vid is None:
        return []
    out = []
    for v, p, boards in VIDPID_HINTS:
        if v == vid and (p is None or p == pid):
            for bid, label in boards:
                out.append({"board_id": bid, "label": label, "confidence": "low",
                            "basis": "USB VID/PID heuristic - not a unique identifier"})
    return out


def _status(port: str) -> str:
    import serial
    try:
        s = serial.Serial(port, timeout=0.1)
        s.close()
        return "available"
    except serial.SerialException as e:
        msg = str(e).lower()
        if "permission" in msg or "denied" in msg:
            return "permission_denied"
        if "busy" in msg or "resource" in msg:
            return "busy"
        return "error"
    except OSError:
        return "error"


def list_serial(probe: bool = True) -> list[dict[str, Any]]:
    from serial.tools import list_ports
    with db.session() as s:
        confirmed = {(c.port): c for c in s.query(db.ConfirmedDevice).all()}
    out = []
    for p in sorted(list_ports.comports(), key=lambda x: x.device):
        c = confirmed.get(p.device)
        out.append({
            "port": p.device, "description": p.description if p.description and p.description != "n/a" else None,
            "manufacturer": p.manufacturer, "product": p.product,
            "vid": f"0x{p.vid:04X}" if p.vid is not None else None, "pid": f"0x{p.pid:04X}" if p.pid is not None else None,
            "serial_number": p.serial_number, "hwid": p.hwid, "is_usb": p.vid is not None,
            "status": _status(p.device) if probe else "unchecked",
            "probable_boards": probable_boards(p.vid, p.pid),
            "confirmed_board": c.board_id if c else None,
        })
    return out


def confirm_board(port: str, board_id: str, serial_number: str | None, vid_pid: str | None) -> dict:
    with db.session() as s:
        row = s.query(db.ConfirmedDevice).filter_by(port=port).first()
        if row:
            row.board_id, row.serial_number, row.vid_pid = board_id, serial_number, vid_pid
        else:
            s.add(db.ConfirmedDevice(port=port, board_id=board_id, serial_number=serial_number, vid_pid=vid_pid))
    return {"port": port, "board_id": board_id}
