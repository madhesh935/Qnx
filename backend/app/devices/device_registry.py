"""Unified multi-device view: registered SSH targets + serial/USB devices, with live status and only the actions each can really perform."""
from __future__ import annotations

import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..adapters import adapter_for
from ..database import db
from ..remote_access.ssh_manager import ssh
from ..services import targets as tg
from . import capability_detector as caps
from . import discovery

FACTS: dict[int, dict] = {}      # last facts gathered per target (set by connection_manager callers)
_TYPE_TO_BOARD = {"qnx_qemu": "qnx8", "qnx_rpi5": "qnx8", "qnx_other": "qnx8", "linux": "linux_sbc"}


def _tcp(host: str, port: int, timeout: float = 0.8) -> bool:
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def _summ(board: dict | None) -> dict[str, str]:
    if not board:
        return {}
    c = board["connections"]
    return {k: c[k]["status"] for k in ("usb_gadget_ethernet", "usb_serial", "ssh", "sftp", "vnc_desktop", "uart_console")}


def dashboard(probe: bool = True) -> dict[str, Any]:
    cards: list[dict] = []
    tlist = tg.list_targets()
    with ThreadPoolExecutor(max_workers=16) as ex:
        online = list(ex.map(lambda t: _tcp(t["host"], t["port"]) if probe else None, tlist))
    for t, on in zip(tlist, online):
        bid = t.get("board_id") or _TYPE_TO_BOARD.get(t["target_type"])
        facts = FACTS.get(t["id"], {})
        ad = adapter_for(bid, t["target_type"])
        board = caps.get(bid)
        lt = t.get("last_test") or {}
        info = lt.get("info") or {}
        runtime = {"ssh": True, "graphical": None}
        cards.append({"id": f"target:{t['id']}", "kind": "target", "target_id": t["id"], "name": t["name"], "board_id": bid, "board_name": board["name"] if board else "Unidentified",
                      "os": facts.get("os_release") or facts.get("os") or info.get("os_name") or (board or {}).get("operating_system"), "arch": facts.get("arch") or info.get("arch_raw") or t["expected_arch"],
                      "connection": t.get("connection_type") or ("qnx-ssh" if t["target_type"].startswith("qnx") else "ssh"), "address": f"{t['host']}:{t['port']}",
                      "online": on, "connected": ssh.is_connected(t["id"]), "capabilities": _summ(board), "actions": ad.actions(runtime), "last_connected_at": t.get("last_connected_at"),
                      "host_key_pinned": bool(t.get("host_key_fingerprint")), "is_qnx": bool(info.get("is_qnx") or facts.get("is_qnx")), "identified_by_device": bool(facts.get("identified")),
                      "monitor_platform": ad.monitor_platform})
    snap = discovery.snapshot()
    with db.session() as s:
        confirmed = {c.port: c.board_id for c in s.query(db.ConfirmedDevice).all()}
    present_ports = set()
    for d in snap["devices"]:
        for p in d["ports"]:
            present_ports.add(p)
            bid = confirmed.get(p) or (d["probable_boards"][0]["board_id"] if d["probable_boards"] else None)
            board = caps.get(bid)
            ad = adapter_for(bid)
            cards.append({"id": f"serial:{p}", "kind": "serial", "name": d["name"], "board_id": bid, "board_name": board["name"] if board else "Unidentified (confirm manually)", "os": (board or {}).get("operating_system"),
                          "arch": (board or {}).get("architecture"), "connection": "usb-serial", "address": p, "online": True, "connected": False, "capabilities": _summ(board), "actions": ad.actions() if bid else ["serial", "identify"],
                          "last_connected_at": None, "identification": "confirmed by user" if p in confirmed else d["identification"], "vid_pid": f"{d['vid']}:{d['pid']}" if d["vid"] else None})
    for p, bid in confirmed.items():
        if p not in present_ports:
            board = caps.get(bid)
            cards.append({"id": f"serial:{p}", "kind": "serial", "name": board["name"] if board else p, "board_id": bid, "board_name": board["name"] if board else bid, "os": (board or {}).get("operating_system"),
                          "arch": (board or {}).get("architecture"), "connection": "usb-serial", "address": p, "online": False, "connected": False, "capabilities": _summ(board), "actions": [], "last_connected_at": None,
                          "identification": "confirmed by user (device not currently attached)"})
    for d in snap["devices"]:
        if d["net_interfaces"] and not d["ports"]:
            n = d["net_interfaces"][0]
            cards.append({"id": f"usbnet:{n['name']}", "kind": "usb-net", "name": d["name"], "board_id": None, "board_name": "USB network device", "os": None, "arch": None, "connection": "usb-ethernet",
                          "address": n["name"] + (" " + n["ipv4"][0]["address"] if n.get("ipv4") else ""), "online": bool(n.get("is_up")), "connected": False, "capabilities": {}, "actions": ["usb_connect"], "last_connected_at": None,
                          "identification": d["identification"]})
    return {"devices": cards, "counts": {"total": len(cards), "online": sum(bool(c["online"]) for c in cards)}}
