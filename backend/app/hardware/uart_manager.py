"""UART access on Linux devices via stty/cat/printf over SSH, with communication logs. (QNX serial: use the Terminal/Serial Monitor.)"""
from __future__ import annotations

import re
import shlex
import time
from typing import Any

from .. import config
from ..remote_access.ssh_manager import ssh
from ..utils import audit

BAUDS = {1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600}
DEV = re.compile(r"^/dev/(ttyAMA\d+|ttyS\d+|ttyUSB\d+|ttyACM\d+|ttyGS\d+|serial\d+|serial/by-id/[\w.:\-]+|ttyTHS\d+)$")


class UartError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def list_ports(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, "for d in /dev/ttyAMA* /dev/ttyS* /dev/ttyUSB* /dev/ttyACM* /dev/ttyGS* /dev/ttyTHS*; do [ -e \"$d\" ] && echo \"$d\"; done; echo '##BYID'; ls -l /dev/serial/by-id 2>/dev/null; "
                            "echo '##ALIAS'; ls -l /dev/serial0 /dev/serial1 2>/dev/null", timeout=10)
    parts = r["stdout"].split("##")
    ports = [p for p in parts[0].split() if DEV.match(p)]
    return {"ports": ports, "by_id": [ln for ln in (parts[1].splitlines()[1:] if len(parts) > 1 else []) if "->" in ln], "aliases": [ln for ln in (parts[2].splitlines() if len(parts) > 2 else []) if "->" in ln],
            "note": None if ports else "No serial device nodes. On a Raspberry Pi enable the UART (raspi-config > Interface Options > Serial Port) and reboot."}


def exchange(target_id: int, device: str, baud: int, send_hex: str, read_ms: int, max_bytes: int, confirm_send: bool, target_name: str = "") -> dict[str, Any]:
    if not DEV.match(device):
        raise UartError(400, "device must be a serial node such as /dev/ttyAMA0")
    if baud not in BAUDS:
        raise UartError(400, f"baud must be one of {sorted(BAUDS)}")
    if not re.fullmatch(r"([0-9a-fA-F]{2})*", send_hex) or len(send_hex) > 2048:
        raise UartError(400, "payload must be hex (max 1024 bytes)")
    if send_hex and not confirm_send:
        raise UartError(428, "Transmitting on a UART can affect attached equipment. Confirm.")
    read_ms = max(50, min(int(read_ms), 10000))
    max_bytes = max(1, min(int(max_bytes), 8192))
    esc = "".join(f"\\x{send_hex[i:i+2]}" for i in range(0, len(send_hex), 2))
    d = shlex.quote(device)
    cmd = (f"stty -F {d} {baud} raw -echo -hupcl 2>&1 || exit 7; "
           f"(timeout {read_ms/1000:.2f} cat {d} 2>/dev/null | head -c {max_bytes} | od -An -v -tx1 > /tmp/.pl_uart_rx.$$) & sleep 0.15; "
           + (f"printf '{esc}' > {d}; " if send_hex else "") + "wait; tr -d ' \\n' < /tmp/.pl_uart_rx.$$; rm -f /tmp/.pl_uart_rx.$$")
    r = ssh.exec(target_id, cmd, timeout=read_ms / 1000 + 10)
    if r["exit_code"] == 7 or "stty" in r["stderr"]:
        raise UartError(502, f"cannot configure {device}: {r['stderr'].strip()[:160]}")
    rx_hex = re.sub(r"[^0-9a-fA-F]", "", r["stdout"])
    rx = bytes.fromhex(rx_hex) if len(rx_hex) % 2 == 0 else b""
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "device": device, "baud": baud, "tx_hex": send_hex, "rx_hex": rx_hex, "rx_text": rx.decode("utf-8", "replace")}
    config.ensure_dirs()
    log = config.DATA_DIR / "sessions" / f"uart-{re.sub(r'[^A-Za-z0-9]+', '_', target_name or str(target_id))}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"{entry['ts']} {device}@{baud} TX={send_hex or '-'} RX={rx_hex or '-'}\n")
    audit.log("uart.exchange", target_name, device=device, tx_bytes=len(send_hex) // 2, rx_bytes=len(rx))
    return {**entry, "rx_bytes": len(rx), "log_file": str(log)}
