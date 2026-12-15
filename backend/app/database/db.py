"""SQLite persistence via SQLAlchemy."""
from __future__ import annotations

import datetime as dt
from contextlib import contextmanager
from typing import Any, Iterator

from sqlalchemy import JSON, DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .. import config


class Base(DeclarativeBase):
    pass


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class Target(Base):
    """A registered remote QNX target (or other SSH-reachable device)."""
    __tablename__ = "targets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer, default=22)
    username: Mapped[str] = mapped_column(String(100))
    auth_method: Mapped[str] = mapped_column(String(20), default="password")  # password | key | agent
    key_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    secret_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # Fernet-encrypted password/passphrase
    expected_arch: Mapped[str] = mapped_column(String(20), default="x86_64")  # x86_64 | aarch64le
    target_type: Mapped[str] = mapped_column(String(40), default="qnx_qemu")  # qnx_qemu | qnx_rpi5 | qnx_other | linux
    profile_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    remote_dir: Mapped[str] = mapped_column(String(300), default="/tmp/pocketlink")
    host_key_fingerprint: Mapped[str | None] = mapped_column(String(200), nullable=True)
    host_key_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_test: Mapped[Any] = mapped_column(JSON, nullable=True)
    board_id: Mapped[str | None] = mapped_column(String(60), nullable=True)          # key into hardware_profiles/device_matrix.json
    connection_type: Mapped[str | None] = mapped_column(String(30), nullable=True)   # usb-ethernet | ethernet | wifi | qnx-ssh | other
    last_connected_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ConfirmedDevice(Base):
    """User confirmation of which board is attached to a serial port (VID/PID are never trusted alone)."""
    __tablename__ = "confirmed_devices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    port: Mapped[str] = mapped_column(String(200))
    serial_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    vid_pid: Mapped[str | None] = mapped_column(String(20), nullable=True)
    board_id: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Record(Base):
    """Generic evidence/result records: build, execution, scan, migration, rt_run, ipc_run, report."""
    __tablename__ = "records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="")
    provenance: Mapped[str] = mapped_column(String(30), default="")  # device | host-linux | static | unverified
    data: Mapped[Any] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


_engine = None
_Session: sessionmaker | None = None


def init_db() -> None:
    global _engine, _Session
    config.ensure_dirs()
    _engine = create_engine(f"sqlite:///{config.DB_PATH}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(_engine)
    _migrate(_engine)
    _Session = sessionmaker(_engine, expire_on_commit=False)


def _migrate(engine) -> None:
    """Add columns introduced after the first release to existing SQLite files (create_all never alters tables)."""
    from sqlalchemy import text
    wanted = {"targets": {"board_id": "VARCHAR(60)", "connection_type": "VARCHAR(30)", "last_connected_at": "VARCHAR(40)"}}
    with engine.begin() as c:
        for table, cols in wanted.items():
            have = {r[1] for r in c.execute(text(f"PRAGMA table_info({table})"))}
            for name, typ in cols.items():
                if name not in have:
                    c.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {typ}"))


@contextmanager
def session() -> Iterator[Session]:
    if _Session is None:
        init_db()
    assert _Session is not None
    s = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


# ---- helpers -------------------------------------------------------------------------------------

def get_setting(key: str, default: Any = None) -> Any:
    with session() as s:
        row = s.get(Setting, key)
        return row.value if row else default


def set_setting(key: str, value: Any) -> None:
    with session() as s:
        row = s.get(Setting, key)
        if row:
            row.value = value
        else:
            s.add(Setting(key=key, value=value))


def add_record(kind: str, data: dict, project_id: int | None = None, status: str = "",
               provenance: str = "") -> dict:
    with session() as s:
        r = Record(kind=kind, data=data, project_id=project_id, status=status, provenance=provenance)
        s.add(r)
        s.flush()
        return record_dict(r)


def update_record(rid: int, data: dict | None = None, status: str | None = None, provenance: str | None = None) -> dict | None:
    """Single transaction: data, status and provenance become visible together (pollers must never see a terminal status without them)."""
    with session() as s:
        r = s.get(Record, rid)
        if not r:
            return None
        if data is not None:
            r.data = data
        if provenance is not None:
            r.provenance = provenance
        if status is not None:
            r.status = status
        s.flush()
        return record_dict(r)


def get_record(rid: int, kind: str | None = None) -> dict | None:
    with session() as s:
        r = s.get(Record, rid)
        if not r or (kind and r.kind != kind):
            return None
        return record_dict(r)


def list_records(kind: str, project_id: int | None = None, limit: int = 100) -> list[dict]:
    with session() as s:
        q = select(Record).where(Record.kind == kind)
        if project_id is not None:
            q = q.where(Record.project_id == project_id)
        q = q.order_by(Record.id.desc()).limit(limit)
        return [record_dict(r) for r in s.scalars(q)]


def record_dict(r: Record) -> dict:
    return {"id": r.id, "kind": r.kind, "project_id": r.project_id, "status": r.status,
            "provenance": r.provenance, "created_at": r.created_at.isoformat(), "data": r.data}
