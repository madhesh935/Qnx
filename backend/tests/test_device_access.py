"""Device-access stack tests. Real: local sshd (SSH/SFTP/PTY/tunnel), /proc telemetry, Xvfb+x11vnc (VNC tunnel), apt (packages).
TEST DOUBLES (clearly labelled, only to exercise PocketLink's command construction where no hardware exists): fake sysfs trees,
a `pinctrl` stand-in storing state in a file, an `rpi-connect` stand-in. They prove PocketLink's logic, not any board."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from helpers import mk_target

from app.devices import capability_detector as caps
from app.devices import discovery
from app.remote_access import usb_network

BIN = Path("/usr/local/bin")


@pytest.fixture(scope="module")
def dev(client, sshd):
    t = mk_target(sshd, "linux", "dev")
    r = client.post(f"/api/devices/{t['id']}/connect", json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "host_key_unknown"     # unknown host key must be confirmed
    assert r.json()["detail"]["fingerprint"].startswith("SHA256:")
    r = client.post(f"/api/devices/{t['id']}/connect", json={"accept_host_key": True})
    assert r.status_code == 200, r.text
    return {**t, "facts": r.json()["facts"]}


@pytest.fixture()
def double(request):
    """Install a stand-in executable into /usr/local/bin for the test's duration."""
    made = []

    def make(name, body):
        p = BIN / name
        p.write_text("#!/bin/bash\n# PocketLink TEST DOUBLE\n" + body)
        p.chmod(0o755)
        made.append(p)
    yield make
    for p in made:
        p.unlink(missing_ok=True)


# ----------------------------------------------------------------------------------------------- discovery
def _fake_sysfs(tmp_path):
    root = tmp_path / "sys"
    usb = root / "bus/usb/devices"
    devs = root / "devices/usb1"
    # CP210x UART bridge with a tty
    d1 = usb / "1-2"; d1.mkdir(parents=True)
    for f, v in (("idVendor", "10c4"), ("idProduct", "ea60"), ("manufacturer", "Silicon Labs"), ("product", "CP2102 USB to UART Bridge"), ("serial", "0001")):
        (d1 / f).write_text(v + "\n")
    i1 = d1 / "1-2:1.0"; i1.mkdir(); (i1 / "bInterfaceClass").write_text("ff\n"); (i1 / "ttyUSB0").mkdir()
    # Linux gadget (Pi-in-gadget-mode-like) with a cdc_ether interface and net/usb0
    d2 = usb / "1-3"; d2.mkdir()
    for f, v in (("idVendor", "0525"), ("idProduct", "a4a2"), ("manufacturer", "Linux 6.1 with fe980000.usb"), ("product", "RNDIS/Ethernet Gadget")):
        (d2 / f).write_text(v + "\n")
    i2 = d2 / "1-3:1.0"; i2.mkdir(); (i2 / "bInterfaceClass").write_text("02\n"); (i2 / "net/usb0").mkdir(parents=True)
    drvdir = root / "bus/usb/drivers/cdc_ether"; drvdir.mkdir(parents=True)
    (i2 / "driver").symlink_to(drvdir)
    # sys/class/net/usb0 -> device symlink living under a '/usb' path
    ndev = root / "devices/pci/usb1/1-3/1-3:1.0"; ndev.mkdir(parents=True)
    (ndev / "driver").symlink_to(drvdir)
    net = root / "class/net/usb0"; net.mkdir(parents=True)
    (net / "device").symlink_to(ndev); (net / "address").write_text("02:aa:bb:cc:dd:ee\n"); (net / "operstate").write_text("up\n")
    (root / "class/net/eth0").mkdir()
    return usb, root / "class/net"


def test_sysfs_discovery_and_identification(tmp_path):
    usb_root, net_root = _fake_sysfs(tmp_path)
    usb = discovery.sysfs_usb_devices(usb_root)
    nets = discovery.sysfs_usb_netifs(net_root)
    assert {u["vid"] for u in usb} == {"10c4", "0525"} and [n["name"] for n in nets] == ["usb0"] and nets[0]["protocol"] == "CDC-ECM"
    nets[0].update(ipv4=[{"address": "169.254.10.1", "netmask": "255.255.0.0"}], is_up=True)
    snap = discovery.snapshot(usb, [{"port": "/dev/ttyUSB0", "vid": "10c4", "pid": "ea60", "serial": "0001", "description": "CP2102", "manufacturer": "Silicon Labs"}], nets)
    by = {d["vid"]: d for d in snap["devices"]}
    uart, gad = by["10c4"], by["0525"]
    assert uart["ports"] == ["/dev/ttyUSB0"] and uart["recommended"] == "serial"
    assert {b["board_id"] for b in uart["probable_boards"]} >= {"esp32", "esp8266"}      # ambiguous: VID/PID cannot pick one
    assert all(b["confidence"] == "low" for b in uart["probable_boards"]) and "confirm manually" in uart["identification"]
    assert gad["recommended"] == "usb-ethernet" and gad["net_interfaces"][0]["ipv4"][0]["address"] == "169.254.10.1"


def test_gadget_without_netif_explains_driver_problem(tmp_path):
    usb_root, _ = _fake_sysfs(tmp_path)
    snap = discovery.snapshot(discovery.sysfs_usb_devices(usb_root), [], [])
    g = next(d for d in snap["devices"] if d["vid"] == "0525")
    opt = next(o for o in g["connection_options"] if o["method"] == "usb-ethernet")
    assert opt["available"] is False and "RNDIS" in opt["detail"] and g["recommended"] is None


def test_live_watcher_publishes_connect_disconnect(tmp_path):
    from app.utils import events
    state = {"devs": []}
    w = discovery.Watcher(snap=lambda: {"devices": state["devs"]})
    w.tick(initial=True)
    state["devs"] = [{"key": "usb:1:2:x", "name": "X", "net_interfaces": [], "ports": []}]
    ev = w.tick()
    assert [e["kind"] for e in ev] == ["device.connected"]
    state["devs"] = []
    assert [e["kind"] for e in w.tick()] == ["device.disconnected"]
    assert any(e["kind"] == "device.connected" for e in events.history())


def test_capability_matrix_does_not_assume_gadget_everywhere():
    st = lambda b: caps.get(b)["connections"]["usb_gadget_ethernet"]["status"]
    assert st("rpi5") == "unsupported" and st("rpi4") == "supported_with_setup" and st("rpi3") == "unknown" and st("esp32") == "unsupported"
    assert "desktop" not in caps.usable_actions("rpi_pico") and "terminal" in caps.usable_actions("rpi5")
    assert caps.identify_from_runtime("Raspberry Pi 5 Model B Rev 1.0")["board_id"] == "rpi5"
    assert caps.identify_from_runtime("Raspberry Pi Zero 2 W Rev 1.0")["board_id"] == "rpi_zero"
    assert usb_network.setup_instructions("rpi5")["status"] == "unsupported"
    assert any("dwc2" in s for s in usb_network.setup_instructions("rpi4")["steps"])


def test_usb_network_probe_and_candidates(sshd):
    p = usb_network.probe_ssh("127.0.0.1", sshd["port"], 2)
    assert p["open"] and p["ssh"] and p["banner"].startswith("SSH-2.0")
    assert not usb_network.probe_ssh("127.0.0.1", 1, 0.3)["open"]
    c = usb_network.candidates_for({"name": "usb0", "ipv4": [{"address": "192.168.7.1", "netmask": "255.255.255.0"}]})
    hosts = {x["host"] for x in c}
    assert "192.168.7.2" in hosts and "192.168.7.1" not in hosts and len(hosts) > 100      # documented default + small-subnet scan
    ll = usb_network.candidates_for({"name": "usb0", "ipv4": [{"address": "169.254.3.1", "netmask": "255.255.0.0"}]})
    assert len(ll) < 10                                                                    # link-local /16 is never scanned
    assert usb_network.diagnose({"name": "usb0", "is_up": False, "ipv4": []})[0]["severity"] == "error"


def test_find_targets_endpoint_reports_only_real_ssh(client):
    r = client.post("/api/usb/find-targets", json={"extra_hosts": []}).json()
    assert "note" in r and r["interfaces"] == [] or all(h["ssh"] for i in r["interfaces"] for h in i["ssh_hosts"])


# ----------------------------------------------------------------------------------------------- connection / dashboard
def test_connect_facts_and_dashboard(client, dev):
    f = dev["facts"]
    assert f["os"] == "Linux" and f["arch"] and f["is_qnx"] is False
    cards = client.get("/api/dashboard").json()["devices"]
    me = next(c for c in cards if c["id"] == f"target:{dev['id']}")
    assert me["online"] is True and me["connected"] is True and "terminal" in me["actions"] and me["last_connected_at"]
    assert "desktop" not in me["actions"] or me["board_id"] != "qnx8"
    ad = client.get(f"/api/devices/{dev['id']}/adapter").json()
    assert ad["adapter"] == "linux_sbc"


def test_qnx_card_has_no_desktop_or_gpio(client, sshd):
    t = mk_target(sshd, "qnx_qemu", "qnxcard")
    me = next(c for c in client.get("/api/dashboard").json()["devices"] if c["id"] == f"target:{t['id']}")
    assert me["board_id"] == "qnx8" and "desktop" not in me["actions"] and "gpio" not in me["actions"] and "terminal" in me["actions"] and "compile" in me["actions"]


# ----------------------------------------------------------------------------------------------- terminal
def _read_until(ws, needle, secs=10):
    got = b""
    t0 = time.time()
    while time.time() - t0 < secs:
        m = ws.receive()
        if m.get("bytes"):
            got += m["bytes"]
            if needle.encode() in got:
                return got.decode(errors="replace")
        elif m.get("text") and '"closed"' in m["text"]:
            break
    raise AssertionError(f"{needle!r} not seen in {got!r}")


def test_interactive_terminal_pty_resize_and_log(client, dev):
    s = client.post("/api/sessions/terminal", json={"kind": "ssh", "target_id": dev["id"], "cols": 90, "rows": 20}).json()
    with client.websocket_connect(f"/ws/terminal/{s['session_id']}") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        ws.send_text(json.dumps({"type": "input", "data": "echo hello-$((6*7)); tty; stty size\n"}))
        out = _read_until(ws, "hello-42")
        out += _read_until(ws, "20 90")                                   # PTY really has the requested size
        ws.send_text(json.dumps({"type": "resize", "cols": 120, "rows": 33}))
        ws.send_text(json.dumps({"type": "input", "data": "stty size\n"}))
        assert "33 120" in _read_until(ws, "33 120")
        ws.send_text(json.dumps({"type": "input", "data": "exit\n"}))
    log = Path(s["log_file"])
    time.sleep(0.5)
    assert log.exists() and "hello-42" in log.read_text() and oct(log.stat().st_mode & 0o777) == "0o600"
    assert client.get("/api/sessions").json()["terminal"] == []             # session cleaned up


def test_terminal_session_authorization(client, dev, monkeypatch):
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/terminal/not-a-real-session") as ws:
            ws.receive_text()
    monkeypatch.setenv("POCKETLINK_TOKEN", "tok123")
    s = client.post("/api/sessions/terminal", json={"kind": "ssh", "target_id": dev["id"]}, headers={"x-pocketlink-token": "tok123"})
    # (HTTP middleware reads the token at import time, so only the WebSocket guard is exercised here)
    sid = s.json()["session_id"]
    with pytest.raises(Exception):                                          # no token -> rejected before accept
        with client.websocket_connect(f"/ws/terminal/{sid}") as ws:
            ws.receive_text()
    with client.websocket_connect(f"/ws/terminal/{sid}?token=tok123") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"


def test_terminal_shell_selection_validated(client, dev):
    shells = client.get(f"/api/terminal/shells/{dev['id']}").json()["shells"]
    assert "/bin/sh" in shells or "/bin/bash" in shells
    r = client.post("/api/sessions/terminal", json={"kind": "ssh", "target_id": dev["id"], "shell": "/usr/bin/evil"})
    assert r.status_code == 400
    r = client.post("/api/sessions/terminal", json={"kind": "ssh", "target_id": 999999})
    assert r.status_code == 404


# ----------------------------------------------------------------------------------------------- VNC
def test_vnc_detection_and_tunnel_with_real_x11vnc(client, dev):
    if not shutil.which("x11vnc") or not shutil.which("Xvfb"):
        pytest.skip("x11vnc/Xvfb not installed")
    before = client.get(f"/api/vnc/{dev['id']}/detect").json()
    assert before["state"] in ("no_graphical_session", "no_vnc_server") and before["instructions"]        # explanation + setup help
    assert client.post("/api/sessions/vnc", json={"target_id": dev["id"], "port": 5977}).status_code == 409   # nothing listening
    xv = subprocess.Popen(["Xvfb", ":77", "-screen", "0", "800x600x24"], stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    vn = subprocess.Popen(["x11vnc", "-display", ":77", "-rfbport", "5977", "-localhost", "-nopw", "-forever", "-quiet"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    try:
        time.sleep(2.0)
        d = client.get(f"/api/vnc/{dev['id']}/detect").json()
        assert d["state"] == "ready" and 5977 in d["listening_ports"] and d["server"] == "x11vnc" and d["graphical_session"]
        s = client.post("/api/sessions/vnc", json={"target_id": dev["id"], "port": 5977}).json()
        with client.websocket_connect(f"/ws/vnc/{s['session_id']}", subprotocols=["binary"]) as ws:
            first = ws.receive_bytes()
            assert first.startswith(b"RFB 003.")                                    # real RFB handshake relayed through the SSH tunnel
            ws.send_bytes(first)                                                    # echo version back -> server proceeds to security types
            assert len(ws.receive_bytes()) >= 2
        assert client.post("/api/sessions/vnc", json={"target_id": dev["id"], "port": 22}).status_code == 400   # only VNC ports
    finally:
        vn.terminate(); xv.terminate()
        vn.wait(5); xv.wait(5)


# ----------------------------------------------------------------------------------------------- files
def test_file_manager_operations(client, dev, tmp_path):
    t = dev["id"]
    base = f"/tmp/pl-fm-{time.time_ns()}"
    assert client.post(f"/api/files/{t}/mkdir", json={"path": base}).status_code == 200
    assert client.put(f"/api/files/{t}/write", json={"path": f"{base}/a.py", "content": "print('hi')\n"}).status_code == 200
    ls = client.get(f"/api/files/{t}/list", params={"path": base}).json()
    e = ls["entries"][0]
    assert e["name"] == "a.py" and e["size"] == 12 and e["mode"].startswith("-rw") and e["mtime"] > 0
    assert client.get(f"/api/files/{t}/read", params={"path": f"{base}/a.py"}).json()["content"] == "print('hi')\n"
    assert client.post(f"/api/files/{t}/rename", json={"path": f"{base}/a.py", "new_path": f"{base}/b.py"}).status_code == 200
    assert client.post(f"/api/files/{t}/chmod", json={"path": f"{base}/b.py", "mode": "755"}).status_code == 200
    assert client.get(f"/api/files/{t}/props", params={"path": f"{base}/b.py"}).json()["octal"] == "0o755"
    assert client.post(f"/api/files/{t}/rename", json={"path": f"{base}/b.py", "new_path": f"{base}/b.py"}).status_code == 409   # destination exists
    assert client.get(f"/api/files/{t}/search", params={"q": "b.p", "root": base}).json()["results"] == [f"{base}/b.py"]
    assert client.get(f"/api/files/{t}/read", params={"path": f"{base}/missing"}).status_code == 404
    assert client.get(f"/api/files/{t}/list", params={"path": "/root/../etc/\x01"}).status_code == 400
    # delete requires explicit confirmation; top-level paths are refused
    assert client.post(f"/api/files/{t}/delete", json={"path": base}).status_code == 428
    assert client.post(f"/api/files/{t}/delete", json={"path": "/", "confirm": True}).status_code == 400
    assert client.post(f"/api/files/{t}/delete", json={"path": base, "confirm": True}).status_code == 200
    assert client.get(f"/api/files/{t}/list", params={"path": base}).status_code == 404


def _wait_xfer(client, i, secs=30):
    for _ in range(secs * 10):
        x = next(t for t in client.get("/api/transfers").json() if t["id"] == i)
        if x["status"] != "running":
            return x
        time.sleep(0.1)
    raise AssertionError("transfer timeout")


def test_folder_upload_download_with_progress(client, dev):
    from app import config
    t = dev["id"]
    src = config.WORKSPACE_DIR / f"xfer-{time.time_ns()}"
    (src / "sub").mkdir(parents=True)
    (src / "x.txt").write_text("x" * 5000)
    (src / "sub" / "y.bin").write_bytes(os.urandom(70000))
    remote = f"/tmp/pl-xfer-{time.time_ns()}"
    r = client.post(f"/api/files/{t}/transfer", json={"kind": "upload", "local": str(src), "remote": remote}).json()
    x = _wait_xfer(client, r["id"])
    assert x["status"] == "done" and x["files_done"] == 2 and x["bytes"] == 75000 and x["total"] == 75000
    back = config.WORKSPACE_DIR / f"back-{time.time_ns()}"
    r = client.post(f"/api/files/{t}/transfer", json={"kind": "download", "local": str(back), "remote": f"{remote}/{src.name}"}).json()
    x = _wait_xfer(client, r["id"])
    assert x["status"] == "done" and (back / "sub" / "y.bin").read_bytes() == (src / "sub" / "y.bin").read_bytes()
    bad = client.post(f"/api/files/{t}/transfer", json={"kind": "download", "local": "/etc/shadow-copy", "remote": f"{remote}/x"})
    assert bad.status_code == 403 and "outside the allowed folders" in bad.json()["detail"]    # local path validation
    assert client.get("/api/files/local", params={"path": "/etc"}).status_code == 403
    assert client.get("/api/files/local", params={"path": str(src)}).json()["entries"]
    client.post(f"/api/files/{t}/delete", json={"path": remote, "confirm": True})


def test_transfer_cancel(client, dev):
    from app import config
    t = dev["id"]
    src = config.WORKSPACE_DIR / f"many-{time.time_ns()}"
    src.mkdir(parents=True)
    for i in range(400):
        (src / f"f{i}.txt").write_text("z" * 100)
    remote = f"/tmp/pl-cancel-{time.time_ns()}"
    r = client.post(f"/api/files/{t}/transfer", json={"kind": "upload", "local": str(src), "remote": remote}).json()
    cancelled = client.post(f"/api/transfers/{r['id']}/cancel").status_code == 200
    x = _wait_xfer(client, r["id"])
    assert x["status"] == ("cancelled" if cancelled else "done")
    client.post(f"/api/files/{t}/delete", json={"path": remote, "confirm": True})


# ----------------------------------------------------------------------------------------------- monitor
def test_hardware_monitor_returns_real_measurements(client, dev):
    s = client.get(f"/api/monitor/{dev['id']}/sample").json()
    assert s["ok"] and 0 <= s["cpu_percent"] <= 100 and s["cpu_cores"] >= 1 and s["mem_total"] > 1e8 and 0 < s["mem_percent"] < 100
    assert len(s["load_avg"]) == 3 and s["uptime_s"] > 0 and s["disks"] and any(n["interface"] == "eth0" for n in s["network"])
    assert s["processes"] and "pid" in s["processes"][0]
    real_mem = int(open("/proc/meminfo").readline().split()[1]) * 1024
    assert s["mem_total"] == real_mem                                       # same machine: numbers must match the source
    i = client.get(f"/api/monitor/{dev['id']}/info").json()
    assert i["os_pretty"] and i["kernel_arch"]
    loc = client.get("/api/monitor/local").json()
    assert loc["ok"] and loc["platform"] == "local" and loc["mem_total"] == real_mem


# ----------------------------------------------------------------------------------------------- GPIO
PINCTRL = r"""
S=/tmp/pl-gpio-state; touch $S
case "$1" in
 get) n=$2; l=$(grep "^$n " $S | tail -1); [ -z "$l" ] && l="$n ip pd lo"
      set -- $l; f=$2; p=$3; lv=$4; echo "$n: $f    $p | $lv // GPIO$n = $([ $f = op ] && echo output || echo input)";;
 set) n=$2; shift 2; f=$1; a=$2; grep -v "^$n " $S > $S.t; mv $S.t $S
      if [ "$f" = op ]; then [ "$a" = dh ] && echo "$n op pn hi" >> $S || echo "$n op pn lo" >> $S; else echo "$n ip $a lo" >> $S; fi;;
esac
"""


def test_gpio_backend_selection_pi5(monkeypatch):
    from app.hardware import gpio_manager as g
    from app.remote_access.ssh_manager import ssh
    out = "Raspberry Pi 5 Model B Rev 1.0##\nraspi-gpio=/usr/bin/raspi-gpio\npinctrl=/usr/bin/pinctrl\ngpioget=/usr/bin/gpioget\n##CHIPS\n"
    monkeypatch.setattr(ssh, "exec", lambda *a, **k: {"stdout": out, "stderr": "", "exit_code": 0})
    d = g.detect(1)
    assert d["is_pi5"] and d["backend"] == "pinctrl" and "raspi-gpio" not in d["available_backends"] and any("RPi.GPIO" in n for n in d["notes"])
    out2 = "Raspberry Pi 5 Model B Rev 1.0##\nraspi-gpio=/usr/bin/raspi-gpio\n##CHIPS\n"
    monkeypatch.setattr(ssh, "exec", lambda *a, **k: {"stdout": out2, "stderr": "", "exit_code": 0})
    assert g.detect(1)["backend"] is None                                   # legacy tool alone must NOT be used on a Pi 5
    out3 = "Raspberry Pi 4 Model B##\nraspi-gpio=/usr/bin/raspi-gpio\n##CHIPS\n"
    monkeypatch.setattr(ssh, "exec", lambda *a, **k: {"stdout": out3, "stderr": "", "exit_code": 0})
    assert g.detect(1)["backend"] == "raspi-gpio"


def test_gpio_header_and_pin_protection(client, dev):
    from app.hardware import gpio_manager as g
    h = g.header("rpi5")["pins"]
    assert len(h) == 40 and sum(p["kind"] == "power" for p in h) == 4 and sum(p["kind"] == "ground" for p in h) == 8
    assert next(p for p in h if p["pin"] == 3)["alt"] == ["I2C1 SDA"] and next(p for p in h if p["pin"] == 8)["alt"] == ["UART0 TXD"]
    assert not next(p for p in h if p["pin"] == 1)["configurable"] and not next(p for p in h if p["pin"] == 27)["configurable"]
    assert g.header("esp32")["pins"] == []


def test_gpio_control_through_api(client, dev, double):
    double("pinctrl", PINCTRL)
    t = dev["id"]
    open("/tmp/pl-gpio-state", "w").close()
    d = client.get(f"/api/gpio/{t}/detect").json()
    assert d["backend"] == "pinctrl" and d["writable"]
    st = client.get(f"/api/gpio/{t}/state").json()["pins"]
    assert len(st) == 26 and st["17"]["mode"] == "input" and st["17"]["level"] == 0
    body = {"backend": "pinctrl", "gpio": 17, "mode": "output", "level": 1}
    assert client.post(f"/api/gpio/{t}/set", json=body).status_code == 428              # external-equipment confirmation
    r = client.post(f"/api/gpio/{t}/set", json={**body, "confirm_external": True})
    assert r.status_code == 200 and r.json()["readback"]["level"] == 1 and r.json()["readback"]["mode"] == "output"
    assert client.get(f"/api/gpio/{t}/state").json()["pins"]["17"]["level"] == 1        # monitoring sees the change
    for bad in (0, 1, 28, 99):                                                          # ID EEPROM / non-header pins are protected
        assert client.post(f"/api/gpio/{t}/set", json={**body, "gpio": bad, "confirm_external": True}).status_code == 400
    r = client.post(f"/api/gpio/{t}/set", json={"backend": "pinctrl", "gpio": 17, "mode": "input", "pull": "up"})
    assert r.status_code == 200 and r.json()["readback"]["pull"] == "pu" and r.json()["readback"]["mode"] == "input"
    assert client.post(f"/api/gpio/{t}/test", json={"backend": "pinctrl", "gpio": 22}).status_code == 428
    tr = client.post(f"/api/gpio/{t}/test", json={"backend": "pinctrl", "gpio": 22, "confirm_external": True}).json()
    assert tr["passed"] and [s["drive"] for s in tr["steps"]] == [1, 0] and "register/level" in tr["note"]
    assert client.post(f"/api/gpio/{t}/set", json={"backend": "libgpiod", "gpio": 17, "mode": "output", "level": 1, "confirm_external": True}).status_code == 409
    os.unlink("/tmp/pl-gpio-state")


def test_gpio_without_any_backend_is_reported(client, dev):
    r = client.get(f"/api/gpio/{dev['id']}/state")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "no_gpio_backend"


# ----------------------------------------------------------------------------------------------- peripherals
def test_pwm_via_fake_sysfs(client, dev, tmp_path):
    from app.hardware import pwm_manager as pm
    root = tmp_path / "pwm"
    (root / "pwmchip0/pwm0").mkdir(parents=True)
    (root / "pwmchip0/npwm").write_text("2\n")
    for f in ("period", "duty_cycle", "enable"):
        (root / f"pwmchip0/pwm0/{f}").write_text("0\n")
    assert pm.list_chips(dev["id"], str(root))["chips"][0]["npwm"] == 2
    with pytest.raises(pm.PwmError) as e:
        pm.configure(dev["id"], "pwmchip0", 0, 1000, 50, True, False, str(root))
    assert e.value.status == 428
    r = pm.configure(dev["id"], "pwmchip0", 0, 1000, 25, True, True, str(root))
    assert r["applied"]["period_ns"] == 1_000_000 and r["applied"]["duty_ns"] == 250_000
    ch = r["state"]["chips"][0]["exported"][0]
    assert ch["enabled"] and ch["frequency_hz"] == 1000 and ch["duty_percent"] == 25
    for bad in ((0.5, 50), (20_000_000, 50), (1000, 120)):
        with pytest.raises(pm.PwmError):
            pm.configure(dev["id"], "pwmchip0", 0, bad[0], bad[1], False, True, str(root))
    assert client.get(f"/api/periph/{dev['id']}/pwm").json()["supported"] is False        # real /sys on this machine has none


def test_adc_reports_only_real_iio_devices(client, dev, tmp_path):
    from app.hardware import adc_manager as am
    real = client.get(f"/api/periph/{dev['id']}/adc").json()
    assert real["present"] is False and "no native general-purpose ADC" in real["note"]
    d = tmp_path / "iio/iio:device0"
    d.mkdir(parents=True)
    (d / "name").write_text("ads1115\n"); (d / "in_voltage0_raw").write_text("16384\n"); (d / "in_voltage0_scale").write_text("0.125\n")
    r = am.read_all(dev["id"], str(tmp_path / "iio"))
    ch = r["devices"][0]["channels"][0]
    assert r["devices"][0]["name"] == "ads1115" and ch["raw"] == 16384 and abs(ch["volts"] - 2.048) < 1e-9


def test_uart_i2c_spi_safety_and_discovery(client, dev):
    t = dev["id"]
    ov = client.get(f"/api/periph/{t}/overview").json()
    assert set(ov) == {"uart", "i2c", "spi", "adc"} and ov["i2c"]["buses"] == [] and "No /dev/i2c" in ov["i2c"]["note"]
    assert client.post(f"/api/periph/{t}/i2c/scan", json={"bus": 1}).status_code == 428
    assert client.post(f"/api/periph/{t}/i2c/read", json={"bus": 1, "address": 0x02, "register": 0}).status_code == 400
    assert client.post(f"/api/periph/{t}/i2c/read", json={"bus": 1, "address": 0x48, "register": 0}).json()["ok"] is False   # i2cget missing -> error shown
    assert client.post(f"/api/periph/{t}/spi", json={"tx_hex": "9f", "bus": 0, "cs": 0}).status_code == 428
    assert client.post(f"/api/periph/{t}/spi", json={"tx_hex": "zz", "confirm": True}).status_code == 400
    assert client.post(f"/api/periph/{t}/uart", json={"device": "/etc/passwd"}).status_code == 400
    assert client.post(f"/api/periph/{t}/uart", json={"device": "/dev/ttyAMA0", "send_hex": "41"}).status_code == 428
    assert client.post(f"/api/periph/{t}/uart", json={"device": "/dev/ttyAMA0", "baud": 1234}).status_code == 400
    r = client.post(f"/api/periph/{t}/uart", json={"device": "/dev/ttyS9", "baud": 9600})        # no such port: real stty failure is reported
    assert r.status_code == 502 and "cannot configure" in r.json()["detail"]


# ----------------------------------------------------------------------------------------------- Pi Connect
def test_pi_connect_status_actions_and_guidance(client, dev, double):
    s = client.get(f"/api/piconnect/{dev['id']}").json()
    assert s["installed"] is False and any("sudo apt install rpi-connect" in g for g in s["install_guidance"]) and s["official_url"] == "https://connect.raspberrypi.com"
    assert "NOT the local USB link" in s["access_scope"] and s["troubleshooting"]
    double("rpi-connect", 'case "$1" in status) echo "Signed in: no";; signin) echo "Open https://connect.raspberrypi.com/verify/ABCD-1234 to sign in";; *) echo "ok $*";; esac')
    s = client.get(f"/api/piconnect/{dev['id']}").json()
    assert s["installed"] and "Signed in: no" in s["raw_status"]
    r = client.post(f"/api/piconnect/{dev['id']}/signin").json()
    assert r["urls"] == ["https://connect.raspberrypi.com/verify/ABCD-1234"] and r["exit_code"] == 0
    assert client.post(f"/api/piconnect/{dev['id']}/rm_rf").status_code == 400                 # only documented actions


# ----------------------------------------------------------------------------------------------- remote programming
def _wait_job(client, jid, secs=40):
    lines, since = [], 0
    for _ in range(secs * 5):
        j = client.get(f"/api/exec/jobs/{jid}", params={"since": since}).json()
        lines += j["lines"]; since = j["next"]
        if j["status"] != "running":
            return j, lines
        time.sleep(0.2)
    raise AssertionError("job timeout")


def test_remote_compile_and_run_project(client, dev):
    tc = client.get(f"/api/exec/{dev['id']}/toolchains").json()
    assert tc["can_compile_c"] and tc["can_run_python"] and tc["tools"]["gcc"]
    p = client.post("/api/projects", json={"name": f"rexec-{time.time_ns()}", "template": "qnx_hello", "platform": "generic", "arch": "x86_64"}).json()
    rd = f"/tmp/pl-rexec-{time.time_ns()}"
    r = client.post("/api/exec/run", json={"project_id": p["id"], "target_id": dev["id"], "remote_dir": rd, "action": "compile_run"})
    assert r.status_code == 202, r.text
    j, lines = _wait_job(client, r.json()["id"])
    assert j["status"] == "success" and j["exit_code"] == 0 and any("Hello from PocketLink" in l for l in lines) and any("NOT compiled for QNX" in l for l in lines), (j, lines)
    rec = client.get("/api/exec/history").json()[0]
    assert rec["data"]["exit_code"] == 0 and Path(f"{__import__('app.config', fromlist=['x']).DATA_DIR}/sessions/exec-{rec['id']}.log").exists()
    # failing build is reported faithfully
    client.put(f"/api/projects/{p['id']}/file", json={"path": "hello.c", "content": "int main(){ return nope; }"})
    r = client.post("/api/exec/run", json={"project_id": p["id"], "target_id": dev["id"], "remote_dir": rd, "action": "compile"}).json()
    j, lines = _wait_job(client, r["id"])
    assert j["status"] == "failed" and j["exit_code"] != 0 and any("error" in l for l in lines)


def test_tilde_remote_dir_is_expanded(client, dev):
    p = client.post("/api/projects", json={"name": f"tilde-{time.time_ns()}", "template": "qnx_hello", "platform": "generic", "arch": "x86_64"}).json()
    rd = f"~/pl-tilde-{time.time_ns()}"
    r = client.post("/api/exec/run", json={"project_id": p["id"], "target_id": dev["id"], "remote_dir": rd, "action": "compile_run"}).json()
    j, lines = _wait_job(client, r["id"])
    assert j["status"] == "success" and any("Hello from PocketLink" in l for l in lines), lines
    assert os.path.isdir(os.path.expanduser(rd))                      # really created under the home dir, not a literal '~' directory
    shutil.rmtree(os.path.expanduser(rd))


def test_remote_run_stop(client, dev):
    r = client.post("/api/exec/run", json={"target_id": dev["id"], "remote_dir": "/tmp", "action": "custom", "command": "echo started; sleep 60"}).json()
    time.sleep(1.5)
    assert client.post(f"/api/exec/jobs/{r['id']}/stop").status_code == 200
    j, lines = _wait_job(client, r["id"], 15)
    assert j["status"] == "stopped" and "started" in lines
    assert client.post(f"/api/exec/jobs/{r['id']}/stop").status_code == 409


# ----------------------------------------------------------------------------------------------- provisioning
def _boot(tmp_path):
    b = tmp_path / "bootfs"
    b.mkdir()
    (b / "cmdline.txt").write_text("console=serial0,115200 root=PARTUUID=abcd-02 rootfstype=ext4 rootwait quiet\n")
    (b / "config.txt").write_text("dtparam=audio=on\n[all]\n")
    return b


def test_os_provisioning_writes_verified_files(client, tmp_path):
    b = _boot(tmp_path)
    body = {"board_id": "rpi4", "hostname": "pocketpi", "username": "dev", "password": "S3cretPassw0rd", "timezone": "Europe/London", "locale": "en_GB", "keyboard": "gb",
            "wifi_ssid": "Lab Net", "wifi_password": "wifipassphrase", "wifi_country": "GB", "usb_gadget": True, "boot_dir": str(b)}
    pv = client.post("/api/provision/preview", json=body).json()
    assert "dtoverlay=dwc2,dr_mode=peripheral" in pv["config_txt_additions"] and "modules-load=dwc2,g_ether" in pv["cmdline_additions"]
    assert "wifipassphrase" not in json.dumps(pv) and "S3cretPassw0rd" not in json.dumps(pv)          # secrets never echoed in the preview
    assert client.post("/api/provision/apply", json=body).status_code == 428                          # explicit confirmation
    r = client.post("/api/provision/apply", json={**body, "confirm": True}).json()
    assert "userconfig.txt" in r["written"] and r["backups"]
    uc = (b / "userconfig.txt").read_text().strip()
    assert uc.startswith("dev:$6$") and "S3cretPassw0rd" not in uc
    from passlib.hash import sha512_crypt
    assert sha512_crypt.verify("S3cretPassw0rd", uc.split(":", 1)[1])
    cmd = (b / "cmdline.txt").read_text()
    assert cmd.count("\n") == 1 and "rootwait" in cmd and "modules-load=dwc2,g_ether" in cmd and "systemd.run=/boot/firmware/pocketlink-firstboot.sh" in cmd
    assert "dtoverlay=dwc2,dr_mode=peripheral" in (b / "config.txt").read_text() and (b / "ssh").exists()
    sh = (b / "pocketlink-firstboot.sh").read_text()
    assert "wifipassphrase" not in sh and "do_hostname 'pocketpi'" in sh and "nmcli connection add" in sh and "systemd.run" in sh   # cleanup of cmdline included
    assert list(b.glob("config.txt.pocketlink-*.bak"))


def test_provisioning_refuses_unsupported_or_unsafe(client, tmp_path):
    b = _boot(tmp_path)
    base = {"hostname": "pi", "username": "dev", "password": "longenough", "usb_gadget": True, "boot_dir": str(b), "confirm": True}
    r = client.post("/api/provision/apply", json={**base, "board_id": "rpi5"})
    assert r.status_code == 409 and "not available" in r.json()["detail"]                              # Pi 5 has no gadget mode
    assert client.post("/api/provision/apply", json={**base, "board_id": "rpi4", "boot_dir": str(tmp_path)}).status_code == 400   # not a boot partition
    assert client.post("/api/provision/preview", json={**base, "board_id": "rpi4", "username": "root"}).status_code == 400
    assert client.post("/api/provision/preview", json={**base, "board_id": "rpi4", "hostname": "bad host!"}).status_code == 400
    assert client.post("/api/provision/preview", json={**base, "board_id": "rpi4", "password": "short"}).status_code == 400
    assert not (b / "userconfig.txt").exists()


def test_image_validation_and_disk_listing(client, tmp_path):
    import gzip, hashlib
    img = tmp_path / "os.img"
    data = bytearray(1024 * 1024)
    data[510:512] = b"\x55\xaa"
    img.write_bytes(bytes(data))
    r = client.post("/api/provision/validate-image", json={"path": str(img), "sha256": hashlib.sha256(bytes(data)).hexdigest()}).json()
    assert r["ok"] and r["format"].startswith("raw disk image") and r["checksum_match"]
    assert client.post("/api/provision/validate-image", json={"path": str(img), "sha256": "0" * 64}).json()["ok"] is False
    gz = tmp_path / "os.img.gz"
    with gzip.open(gz, "wb") as g:
        g.write(bytes(data))
    assert client.post("/api/provision/validate-image", json={"path": str(gz)}).json()["format"] == "gzip"
    junk = tmp_path / "x.bin"; junk.write_bytes(b"hello")
    assert client.post("/api/provision/validate-image", json={"path": str(junk)}).json()["ok"] is False
    disks = client.get("/api/provision/disks").json()
    assert "disks" in disks and all(d["candidate"] is False for d in disks["disks"] if d["system_disk"])
    im = client.get("/api/provision/imager").json()
    assert im["installed"] == bool(shutil.which("rpi-imager")) and im["download_url"].startswith("https://www.raspberrypi.com")


# ----------------------------------------------------------------------------------------------- sharing
def test_internet_sharing_status_and_confirmation(client, dev):
    s = client.get("/api/sharing/status").json()
    assert s["platform"] == "Linux" and "instructions" in s and isinstance(s["usb_interfaces"], list)
    r = client.post("/api/sharing/apply", json={"connection": "usb-conn"}).json()
    assert r["ok"] is False and "confirmation" in r["error"]
    r = client.post("/api/sharing/apply", json={"connection": "usb-conn", "confirm": True}).json()
    assert r["ok"] is False and ("nmcli" in r["error"] if "error" in r else True)                    # no NetworkManager here: reported, not faked
    d = client.get(f"/api/sharing/device/{dev['id']}").json()
    assert "diagnosis" in d and isinstance(d["internet_ping_ok"], bool)


# ----------------------------------------------------------------------------------------------- packages / services
def test_package_manager_real_apt(client, dev):
    t = dev["id"]
    inst = client.get(f"/api/packages/{t}/installed").json()
    assert inst["manager"] == "apt-get" and inst["count"] > 50 and any(p["name"] == "coreutils" for p in inst["packages"])
    s = client.get(f"/api/packages/{t}/search", params={"q": "coreutils"}).json()
    assert any(l.startswith("coreutils") for l in s["results"])
    assert client.get(f"/api/packages/{t}/search", params={"q": "x; rm -rf /"}).status_code == 400
    assert client.post(f"/api/packages/{t}/op", json={"op": "install", "packages": ["figlet"]}).status_code == 428        # needs approval
    assert client.post(f"/api/packages/{t}/op", json={"op": "install", "packages": ["figlet; id"], "confirm": True}).status_code == 400
    r = client.post(f"/api/packages/{t}/op", json={"op": "install", "packages": ["figlet"], "confirm": True, "sudo_password": "TOPSECRET-SUDO"}).json()
    if not r["success"] and ("Unable to locate" in r["output"] or "Temporary failure" in r["output"] or "Could not resolve" in r["output"]):
        pytest.skip("apt mirrors unreachable")
    assert r["success"] and shutil.which("figlet")
    inst = client.get(f"/api/packages/{t}/installed").json()
    assert any(p["name"] == "figlet" for p in inst["packages"])
    r = client.post(f"/api/packages/{t}/op", json={"op": "remove", "packages": ["figlet"], "confirm": True}).json()
    assert r["success"] and not shutil.which("figlet")


def test_service_manager_detects_missing_systemd_and_validates(client, dev, monkeypatch):
    from app.provisioning import service_manager as sv
    s = client.get(f"/api/services/{dev['id']}").json()
    assert s["systemd"] is False and s["services"] == [] and s["detail"]                  # container: honestly reported
    assert client.post(f"/api/services/{dev['id']}/action", json={"name": "ssh", "action": "restart"}).status_code == 428
    assert client.post(f"/api/services/{dev['id']}/action", json={"name": "ssh;reboot", "action": "restart", "confirm": True}).status_code == 400
    assert client.post(f"/api/services/{dev['id']}/action", json={"name": "ssh", "action": "mask", "confirm": True}).status_code == 400
    from app.remote_access.ssh_manager import ssh
    calls = []

    def fake(tid, cmd, **k):
        calls.append(cmd)
        if "list-units" in cmd:
            return {"stdout": "ssh.service loaded active running OpenBSD Secure Shell server\ncron.service loaded inactive dead Regular background program\n", "stderr": "", "exit_code": 0}
        if "run/systemd" in cmd:
            return {"stdout": "RUNNING\n", "stderr": "", "exit_code": 0}
        return {"stdout": "active\n", "stderr": "", "exit_code": 0}
    monkeypatch.setattr(ssh, "exec", fake)
    rows = sv.list_services(1)["services"]
    assert rows[0] == {"unit": "ssh.service", "load": "loaded", "active": "active", "sub": "running", "description": "OpenBSD Secure Shell server"}
    r = sv.action(1, "ssh", "restart", True, None)
    assert r["success"] and calls[-1] == "systemctl restart ssh.service && systemctl is-active ssh.service"


# ----------------------------------------------------------------------------------------------- security / audit
def test_audit_log_scrubs_secrets_and_records_privileged_actions(client, dev):
    log = client.get("/api/audit").json()
    actions = {e["action"] for e in log}
    assert {"device.connect", "terminal.create", "package.install"} <= actions
    blob = json.dumps(log) + Path(__import__("app.config", fromlist=["x"]).DATA_DIR / "audit.log").read_text()
    assert "TOPSECRET-SUDO" not in blob and "S3cretPassw0rd" not in blob and "wifipassphrase" not in blob


def test_power_actions_need_confirmation(client, sshd):
    t = mk_target(sshd, "linux", "pwr")
    assert client.post(f"/api/devices/{t['id']}/power", json={"action": "reboot"}).status_code == 428
    assert client.post(f"/api/devices/{t['id']}/power", json={"action": "explode", "confirm": True}).status_code == 400
    q = mk_target(sshd, "qnx_qemu", "pwrq")
    assert client.post(f"/api/devices/{q['id']}/power", json={"action": "shutdown", "confirm": True}).status_code == 409   # no portable QNX poweroff assumed


def test_disconnect_closes_sessions(client, dev):
    s = client.post("/api/sessions/terminal", json={"kind": "ssh", "target_id": dev["id"]}).json()
    r = client.post(f"/api/devices/{dev['id']}/disconnect").json()
    assert r["connected"] is False and r["terminal_sessions_closed"] >= 1
    assert client.get(f"/api/devices/{dev['id']}/status").json()["connected"] is False
    # automatic reconnection on demand
    assert client.get(f"/api/monitor/{dev['id']}/sample").json()["ok"] is True
    assert client.get(f"/api/devices/{dev['id']}/status").json()["connected"] is True
