"""Flash-to-USB-board API: the safety rules. No hardware is needed - every case here is refused before anything is uploaded."""
from app.database import db


def _build(toolchain: str, status: str = "success", project_id: int | None = None) -> int:
    return db.add_record("build", {"toolchain": toolchain, "artifact_path": "x"}, project_id=project_id, status=status, provenance="toolchain")["id"]


def test_flash_requires_explicit_confirmation(client):
    r = client.post("/api/flash", json={"build_id": _build("arduino"), "port": "COM1"})
    assert r.status_code == 409 or r.status_code == 428  # toolchain/status checks come first; confirm is checked before the port
    r = client.post("/api/flash", json={"build_id": _build("arduino"), "port": "COM1", "confirm": False})
    assert r.status_code == 428 and "overwrites" in r.json()["detail"]


def test_flash_refuses_qnx_and_failed_and_missing_builds(client):
    r = client.post("/api/flash", json={"build_id": _build("qnx"), "port": "COM1", "confirm": True})
    assert r.status_code == 409 and "QNX" in r.json()["detail"]
    r = client.post("/api/flash", json={"build_id": _build("arduino", "failed"), "port": "COM1", "confirm": True})
    assert r.status_code == 409 and "did not succeed" in r.json()["detail"]
    assert client.post("/api/flash", json={"build_id": 987654, "port": "COM1", "confirm": True}).status_code == 404


def test_flash_refuses_unknown_port_and_bad_baud(client):
    b = _build("arduino")
    r = client.post("/api/flash", json={"build_id": b, "port": "/dev/definitely-not-a-port", "confirm": True})
    assert r.status_code == 409 and "not a serial port" in r.json()["detail"]
    assert client.post("/api/flash", json={"build_id": b, "port": "x", "baud": 1234, "confirm": True}).status_code in (400, 409)
