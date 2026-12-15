import os
import pty
import time


def test_health_and_environment(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    env = client.get("/api/environment").json()
    ids = {t["id"]: t for t in env["tools"]}
    assert "node" in ids and "arduino_cli" in ids
    # detection must be truthful: arduino-cli presence matches PATH
    import shutil
    assert ids["arduino_cli"]["found"] == bool(shutil.which("arduino-cli"))
    assert env["toolchains"]["qnx"]["found"] == bool(env["toolchains"]["qnx"]["qcc"])
    if not env["toolchains"]["qnx"]["found"]:
        assert any(b["id"] == "qnx_sdp" for b in env["blockers"])


def test_project_files_and_path_safety(client):
    p = client.post("/api/projects", json={"name": "api-proj", "template": "qnx_hello", "platform": "qnx", "arch": "x86_64"}).json()
    pid = p["id"]
    assert client.post("/api/projects", json={"name": "api-proj"}).status_code == 400
    assert client.put(f"/api/projects/{pid}/file", json={"path": "src/new.c", "content": "int x;"}).status_code == 200
    assert client.get(f"/api/projects/{pid}/file", params={"path": "src/new.c"}).json()["content"] == "int x;"
    assert client.get(f"/api/projects/{pid}/file", params={"path": "../../../etc/passwd"}).status_code == 400
    assert client.put(f"/api/projects/{pid}/file", json={"path": "/tmp/evil", "content": "x"}).status_code == 400
    assert client.post(f"/api/projects/{pid}/rename", json={"path": "src/new.c", "new_path": "src/renamed.c"}).status_code == 200
    assert client.delete(f"/api/projects/{pid}/file", params={"path": "pocketlink.json"}).status_code == 400
    assert client.put(f"/api/projects/{pid}/file", json={"path": "pocketlink.json", "content": "not json"}).status_code == 400
    bad = client.put(f"/api/projects/{pid}/manifest", json={"name": "x", "sources": ["../../etc/passwd"]})
    assert bad.status_code == 400
    assert client.delete(f"/api/projects/{pid}/file", params={"path": "src/renamed.c"}).status_code == 200
    assert client.delete(f"/api/projects/{pid}").status_code == 200


def test_targets_never_return_secrets(client):
    t = client.post("/api/targets", json={"name": "api-t", "host": "127.0.0.1", "port": 1, "username": "u", "secret": "topsecret"}).json()
    assert "secret" not in t and "topsecret" not in str(t) and t["has_secret"]
    assert "topsecret" not in str(client.get("/api/targets").json())
    r = client.post(f"/api/targets/{t['id']}/test").json()
    assert r["reachable"] is False and "TCP connect failed" in r["error"] and "SSH is not enabled" in r["hint"]
    assert client.delete(f"/api/targets/{t['id']}").status_code == 200


def test_build_without_sdk_fails_honestly(client):
    p = client.post("/api/projects", json={"name": "api-build", "template": "qnx_hello", "platform": "qnx", "arch": "x86_64"}).json()
    b = client.post("/api/build", json={"project_id": p["id"], "toolchain": "qnx"}).json()
    for _ in range(50):
        r = client.get(f"/api/builds/{b['id']}").json()
        if r["status"] != "running":
            break
        time.sleep(0.1)
    env = client.get("/api/environment").json()
    if not env["toolchains"]["qnx"]["found"]:
        assert r["status"] == "failed" and r["data"]["success"] is False and r["data"]["errors"]


def test_deploy_refuses_non_qnx_build(client):
    p = client.post("/api/projects", json={"name": "api-gcc", "template": "qnx_hello", "platform": "qnx", "arch": "x86_64"}).json()
    b = client.post("/api/build", json={"project_id": p["id"], "toolchain": "gcc"}).json()
    for _ in range(300):
        r = client.get(f"/api/builds/{b['id']}").json()
        if r["status"] != "running":
            break
        time.sleep(0.1)
    assert r["status"] == "success" and r["provenance"] == "host-linux"
    t = client.post("/api/targets", json={"name": "api-t2", "host": "127.0.0.1", "port": 1, "username": "u"}).json()
    d = client.post("/api/deploy", json={"build_id": b["id"], "target_id": t["id"]})
    assert d.status_code == 409 and "not QNX" in d.json()["detail"]


def test_migrate_endpoints_do_not_modify_original(client):
    p = client.post("/api/projects", json={"name": "api-mig", "template": "arduino_blink", "platform": "arduino", "arch": "x86_64"}).json()
    f = client.get(f"/api/projects/{p['id']}/sources").json()[0]
    orig = client.get(f"/api/projects/{p['id']}/file", params={"path": f}).json()["content"]
    body = {"project_id": p["id"], "file": f, "source_platform": "arduino", "profile_id": "qnx_x86_64", "save": "none"}
    a = client.post("/api/migrate/analyze", json=body).json()
    assert a["changes"] and a["unresolved"] is not None
    r = client.post("/api/migrate/apply", json=body).json()
    assert "pl_delay_ms" in r["migrated"]
    assert client.get(f"/api/projects/{p['id']}/file", params={"path": f}).json()["content"] == orig
    body["save"] = "new_dir"
    r = client.post("/api/migrate/apply", json=body).json()
    assert any(w.startswith("migrated/") for w in r["written"])
    assert client.get(f"/api/projects/{p['id']}/file", params={"path": f}).json()["content"] == orig
    c = client.post("/api/migrate/compile", json={**body, "save": "none"}).json()
    assert c["method"] in ("qcc", "host-syntax-check") and (c["method"] != "host-syntax-check" or "NOT a QNX compile" in c["summary"])


def test_ai_not_configured_is_explicit(client):
    r = client.post("/api/migrate/ai-suggest", json={"snippet": "x", "api": "attachInterrupt"})
    assert r.status_code == 400 and "not configured" in r.json()["detail"]


def test_realtime_import_labels_provenance(client):
    csv = "# period_ns=1000000\n# compiled_for=NOT_QNX\niter,expected_release_ns,actual_start_ns,completion_ns\n" + "\n".join(f"{i},{i*1000000},{i*1000000+5000},{i*1000000+9000}" for i in range(20))
    r = client.post("/api/realtime/analyze", json={"csv": csv}).json()
    assert r["provenance"] == "not-qnx" and "not verified" in r["data"]["label"]
    assert client.post("/api/realtime/analyze", json={"csv": "garbage"}).status_code == 400


def test_serial_monitor_websocket_with_pty(client):
    master, slave = pty.openpty()
    name = os.ttyname(slave)
    with client.websocket_connect(f"/ws/serial?port={name}&baud=115200") as ws:
        assert ws.receive_json()["type"] == "open"
        os.write(master, b"hello-from-device\r\n")
        got = ""
        for _ in range(20):
            m = ws.receive_json()
            if m["type"] == "data":
                got += m["text"]
                if "hello-from-device" in got:
                    break
        assert "hello-from-device" in got
        ws.send_json({"type": "write", "text": "ping"})
        time.sleep(0.4)
        assert b"ping" in os.read(master, 100)


def test_serial_open_failure_reported(client):
    with client.websocket_connect("/ws/serial?port=/dev/does-not-exist&baud=9600") as ws:
        assert ws.receive_json()["type"] == "error"


def test_report_contains_provenance_legend(client):
    r = client.post("/api/reports", json={"project_id": None, "title": "t"}).json()
    md = client.get(f"/api/reports/{r['id']}").json()["markdown"]
    assert "Provenance legend" in md and "## 5. Target executions" in md
    assert client.get(f"/api/reports/{r['id']}/download", params={"format": "html"}).status_code == 200


def test_origin_guard(client):
    r = client.get("/api/environment", headers={"origin": "https://evil.example"})
    assert r.status_code == 403
