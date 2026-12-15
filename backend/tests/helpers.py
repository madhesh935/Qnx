import time

from app.database import db
from app.services import targets as tg


def mk_target(sshd, ttype="linux", name="t", **extra):
    db.init_db()
    data = {"name": f"{name}-{time.time_ns()}", "host": "127.0.0.1", "port": sshd["port"], "username": "root", "auth_method": "key", "key_path": sshd["key"],
            "expected_arch": "x86_64", "target_type": ttype, "remote_dir": "/tmp/pl-test-deploy"}
    data.update(extra)
    return tg.save(data)
