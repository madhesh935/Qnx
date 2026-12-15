"""QNX adapter orchestration (with a TEST DOUBLE for qcc) and SSH/SFTP deployment against a local sshd.

The qcc test double wraps host gcc. It exists ONLY here, to verify PocketLink's environment-script handling, variant checks,
artifact verification and manifest generation. It is never used by the application and proves nothing about real QNX.
"""
import os
import shutil
import socket
import stat
import subprocess
import time
from pathlib import Path

import paramiko
import pytest

from app.database import db
from app.services import deploy, targets as tg
from app.services.deploy import Steps
from app.toolchains.qnx import QnxToolchain

QCC_DOUBLE = """#!/bin/bash
# TEST DOUBLE for qcc: NOT a QNX compiler.
args=(); variant=""
for a in "$@"; do case "$a" in -V*) variant="${a#-V}";; *) args+=("$a");; esac; done
if [ "$1" = "-V" ] && [ $# -eq 1 ]; then echo "gcc_ntox86_64"; echo "gcc_ntox86_64_cxx"; exit 0; fi
if [ "$1" = "--version" ]; then echo "qcc (test double) 0.0"; exit 0; fi
case "$variant" in gcc_ntox86_64|gcc_ntox86_64_cxx) ;; *) echo "qcc: unknown variant $variant" >&2; exit 1;; esac
exec gcc "${args[@]}"
"""


@pytest.fixture()
def fake_sdp(tmp_path, monkeypatch):
    root = tmp_path / "qnx800"
    (root / "host/linux/x86_64/usr/bin").mkdir(parents=True)
    (root / "target/qnx").mkdir(parents=True)
    q = root / "host/linux/x86_64/usr/bin/qcc"
    q.write_text(QCC_DOUBLE); q.chmod(0o755)
    (root / "qnxsdp-env.sh").write_text(f'export QNX_HOST="{root}/host/linux/x86_64"\nexport QNX_TARGET="{root}/target/qnx"\nexport PATH="$QNX_HOST/usr/bin:$PATH"\n')
    monkeypatch.delenv("QNX_HOST", raising=False); monkeypatch.delenv("QNX_TARGET", raising=False)
    db.init_db()
    db.set_setting("qnx_sdp_dir", str(root))
    yield root
    db.set_setting("qnx_sdp_dir", "")


def _project(tmp_path):
    p = tmp_path / "proj"; p.mkdir(exist_ok=True)
    (p / "hello.c").write_text('#include <stdio.h>\nint main(void){puts("hi");return 0;}\n')
    return p


def test_qnx_not_found_is_reported_not_faked(monkeypatch):
    monkeypatch.delenv("QNX_HOST", raising=False); monkeypatch.delenv("QNX_TARGET", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    db.init_db(); db.set_setting("qnx_sdp_dir", "")
    d = QnxToolchain().detect()
    assert d["found"] is False and d["hints"] and not d["variants"]
    res = QnxToolchain().build(Path("/nonexistent"), {"sources": ["a.c"], "arch": "x86_64"})
    assert res["success"] is False


def test_env_script_is_inherited_by_compiler_and_manifest_written(fake_sdp, tmp_path):
    tc = QnxToolchain()
    d = tc.detect()
    assert d["found"] and d["detected_via"] == "settings" and d["arches"]["x86_64"]["installed"] and not d["arches"]["aarch64le"]["installed"]
    proj = _project(tmp_path)
    lines = []
    res = tc.build(proj, {"sources": ["hello.c"], "output": "hello", "cflags": ["-Wall"]}, on_line=lambda s, l: lines.append(l), arch="x86_64", build_config="release")
    assert res["success"] and res["exit_code"] == 0 and Path(res["artifact_path"]).is_file()
    assert res["command"][1] == "-Vgcc_ntox86_64" and res["verification"]["arch_match"]
    assert len(res["artifact_sha256"]) == 64 and "hello.c" in res["source_hashes"]
    assert res["warnings"], "test double output has no QNX_info -> must be flagged"


def test_missing_arch_variant_blocks_build(fake_sdp, tmp_path):
    res = QnxToolchain().build(_project(tmp_path), {"sources": ["hello.c"], "output": "h"}, arch="aarch64le")
    assert res["success"] is False and res["stage"] == "variant" and "not installed" in res["errors"][0]


def test_failed_compile_not_reported_as_success_and_diagnostics_parsed(fake_sdp, tmp_path):
    p = _project(tmp_path); (p / "hello.c").write_text("int main(void){ return undefined_thing; }\n")
    res = QnxToolchain().build(p, {"sources": ["hello.c"], "output": "h"}, arch="x86_64")
    assert res["success"] is False and res["exit_code"] != 0
    assert res["error_count"] >= 1 and "errors" not in res or isinstance(res.get("errors"), list)
    assert any(d["severity"] == "error" and d["file"].endswith("hello.c") for d in res["diagnostics"])


def test_flag_validation_rejects_dangerous_flags(fake_sdp, tmp_path):
    for bad in (["-o", "/tmp/x"], ["-wrapper", "sh"], ["@rsp"], ["-Wall;rm"], ["-fplugin=x.so"]):
        res = QnxToolchain().build(_project(tmp_path), {"sources": ["hello.c"], "cflags": bad}, arch="x86_64")
        assert res["success"] is False and res["stage"] == "configure", bad


def test_build_cancellation(fake_sdp, tmp_path):
    import threading
    slow = fake_sdp / "host/linux/x86_64/usr/bin/qcc"
    slow.write_text(QCC_DOUBLE.replace('exec gcc "${args[@]}"', 'sleep 30'))
    ev = threading.Event()
    threading.Timer(0.8, ev.set).start()
    t0 = time.time()
    res = QnxToolchain().build(_project(tmp_path), {"sources": ["hello.c"], "output": "h"}, cancel=ev, arch="x86_64")
    assert res["cancelled"] and not res["success"] and time.time() - t0 < 10


# ------------------------------------------------------------------------------ SSH / SFTP -------------

SSHD = shutil.which("sshd") or "/usr/sbin/sshd"


@pytest.fixture(scope="module")
def sshd(tmp_path_factory):
    if not Path(SSHD).exists():
        pytest.skip("sshd not installed")
    d = tmp_path_factory.mktemp("sshd")
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / "host")], check=True)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / "client")], check=True)
    (d / "authorized").write_text((d / "client.pub").read_text()); (d / "authorized").chmod(0o600)
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    sftp = next((p for p in ("/usr/lib/openssh/sftp-server", "/usr/libexec/openssh/sftp-server") if Path(p).exists()), None)
    (d / "sshd_config").write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {d/'host'}\nAuthorizedKeysFile {d/'authorized'}\nPidFile {d/'pid'}\n"
                                   f"PasswordAuthentication no\nPermitRootLogin yes\nStrictModes no\nUsePAM no\nSubsystem sftp {sftp}\n")
    Path("/run/sshd").mkdir(exist_ok=True)
    proc = subprocess.Popen([SSHD, "-D", "-e", "-f", str(d / "sshd_config")], stderr=subprocess.PIPE)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close(); break
        except OSError:
            time.sleep(0.1)
    yield {"port": port, "key": str(d / "client"), "dir": d}
    proc.terminate(); proc.wait(5)


def _mk_target(sshd, ttype="linux", name="t"):
    db.init_db()
    return tg.save({"name": f"{name}-{time.time_ns()}", "host": "127.0.0.1", "port": sshd["port"], "username": "root", "auth_method": "key", "key_path": sshd["key"],
                    "expected_arch": "x86_64", "target_type": ttype, "remote_dir": "/tmp/pl-test-deploy"})


def test_ssh_host_key_requires_explicit_trust_then_pins(sshd):
    t = _mk_target(sshd)
    r1 = tg.test_target(t["id"])
    assert r1["authenticated"] is False and r1["host_key_status"] == "unknown_needs_confirmation" and r1["host_key"]["fingerprint"].startswith("SHA256:")
    r2 = tg.test_target(t["id"], accept_host_key=True)
    assert r2["authenticated"] and r2["host_key_status"] == "trusted"
    assert r2["info"]["os_name"] == "Linux" and r2["info"]["is_qnx"] is False and r2["info"]["arch_mapped"] == "x86_64"
    assert "warning" not in r2  # registered as 'linux', no QNX claim
    r3 = tg.test_target(t["id"])  # pinned now: no confirmation needed
    assert r3["authenticated"]


def test_ssh_host_key_mismatch_refused(sshd):
    t = _mk_target(sshd)
    tg.test_target(t["id"], accept_host_key=True)
    with db.session() as s:
        s.get(db.Target, t["id"]).host_key_fingerprint = "SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    r = tg.test_target(t["id"], accept_host_key=True)  # even with accept=true a CHANGED key must be refused
    assert r["host_key_status"] == "mismatch" and not r["authenticated"]


def test_non_qnx_target_registered_as_qnx_is_flagged_and_deploy_refused(sshd, tmp_path):
    t = _mk_target(sshd, "qnx_qemu")
    r = tg.test_target(t["id"], accept_host_key=True)
    assert r["info"]["is_qnx"] is False and "NOT label runs on it as QNX" in r["warning"]
    exe = tmp_path / "app"; subprocess.run(["gcc", "-x", "c", "-", "-o", str(exe)], input='int main(){return 0;}', text=True, check=True)
    steps = Steps("deploy", 0)
    res = deploy.deploy_and_run(t["id"], exe, [], None, 10, "x86_64", True, steps)
    assert res["success"] is False and res["error"] == "target is not QNX"


def test_deploy_execute_capture_and_fetch_over_real_ssh_sftp(sshd, tmp_path):
    t = _mk_target(sshd, "linux")
    tg.test_target(t["id"], accept_host_key=True)
    src = tmp_path / "p.c"
    src.write_text('#include <stdio.h>\n#include <string.h>\nint main(int c,char**v){ printf("out:%d\\n",c); fprintf(stderr,"err\\n"); FILE*f=fopen(v[1],"w"); fputs("a,b\\n1,2\\n",f); fclose(f); return 7; }')
    exe = tmp_path / "prog"; subprocess.run(["gcc", str(src), "-o", str(exe)], check=True)
    steps = Steps("deploy", 0)
    res = deploy.deploy_and_run(t["id"], exe, ["/tmp/pl-test-deploy/o.csv"], None, 20, "x86_64", False, steps, fetch=["/tmp/pl-test-deploy/o.csv"])
    assert res["exit_code"] == 7 and res["success"] is False  # non-zero exit is reported faithfully
    assert res["stdout"].strip() == "out:2" and res["stderr"].strip() == "err"
    assert res["files"]["/tmp/pl-test-deploy/o.csv"] == "a,b\n1,2\n"
    names = [s["name"] for s in steps.items]
    assert "transfer binary (SFTP)" in names and "set executable permission" in names and res["remote"]["is_qnx"] is False


def test_artifact_arch_mismatch_refused(sshd, tmp_path):
    t = _mk_target(sshd, "linux"); tg.test_target(t["id"], accept_host_key=True)
    exe = tmp_path / "p"; subprocess.run(["gcc", "-x", "c", "-", "-o", str(exe)], input='int main(){return 0;}', text=True, check=True)
    res = deploy.deploy_and_run(t["id"], exe, [], None, 10, "aarch64le", False, Steps("deploy", 0))
    assert res["success"] is False and "mismatch" in res["error"]


def test_editing_target_keeps_pinned_key_unless_endpoint_changes(sshd):
    t = _mk_target(sshd)
    tg.test_target(t["id"], accept_host_key=True)
    pinned = tg.get(t["id"]).host_key_fingerprint
    assert pinned
    same = {k: t[k] for k in ("name", "host", "port", "username", "auth_method", "key_path", "expected_arch", "remote_dir")} | {"target_type": "qnx_qemu"}
    tg.save(dict(same), t["id"])  # UI always re-sends host/port: must NOT drop the pin
    assert tg.get(t["id"]).host_key_fingerprint == pinned
    tg.save({**same, "port": sshd["port"] + 1}, t["id"])  # endpoint changed -> pin dropped
    assert tg.get(t["id"]).host_key_fingerprint is None
