"""Pydantic request models."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TargetIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(22, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=100)
    auth_method: Literal["password", "key", "agent"] = "password"
    key_path: str | None = None
    secret: str | None = None  # password or key passphrase; stored encrypted, never returned
    expected_arch: Literal["x86_64", "aarch64le"] = "x86_64"
    target_type: Literal["qnx_qemu", "qnx_rpi5", "qnx_other", "linux"] = "qnx_qemu"
    profile_id: str | None = None
    remote_dir: str = "/tmp/pocketlink"
    board_id: str | None = None
    connection_type: Literal["usb-ethernet", "ethernet", "wifi", "qnx-ssh", "other"] | None = None


class TargetTest(BaseModel):
    accept_host_key: bool = False  # explicit user confirmation to pin an unknown host key


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    template: str | None = None
    platform: Literal["qnx", "esp32", "arduino", "generic"] = "qnx"
    arch: Literal["x86_64", "aarch64le"] = "x86_64"


class FileWrite(BaseModel):
    path: str
    content: str


class FileRename(BaseModel):
    path: str
    new_path: str


class Manifest(BaseModel):
    name: str
    platform: Literal["qnx", "esp32", "arduino", "generic"] = "qnx"
    arch: Literal["x86_64", "aarch64le"] = "x86_64"
    language: Literal["c", "c++"] = "c"
    sources: list[str] = []
    include_dirs: list[str] = []
    libraries: list[str] = []
    cflags: list[str] = []
    ldflags: list[str] = []
    output: str = "app"
    build_config: Literal["debug", "release"] = "debug"
    target_id: int | None = None
    fqbn: str | None = None


class BuildReq(BaseModel):
    project_id: int
    toolchain: Literal["qnx", "gcc", "esp32", "arduino"] | None = None
    arch: Literal["x86_64", "aarch64le"] | None = None
    build_config: Literal["debug", "release"] | None = None


class DeployReq(BaseModel):
    build_id: int
    target_id: int
    remote_dir: str | None = None
    args: list[str] = []
    timeout_s: float = 30
    accept_host_key: bool = False


class FlashReq(BaseModel):
    build_id: int
    port: str = Field(min_length=1, max_length=200)
    baud: int = 9600          # used only to read the board's serial output after the upload
    read_s: float = 8         # seconds of serial output to capture after flashing (0 = none)
    confirm: bool = False     # explicit confirmation: flashing overwrites the board's firmware


class ScanReq(BaseModel):
    project_id: int
    profile_id: str
    files: list[str] | None = None
    source_platform: Literal["auto", "arduino", "freertos", "esp-idf", "posix", "qnx"] = "auto"


class MigrateReq(BaseModel):
    project_id: int
    file: str
    source_platform: Literal["arduino", "freertos", "generic"]
    profile_id: str
    tick_rate_hz: int | None = None


class MigrateApply(MigrateReq):
    accepted: list[str] | None = None  # change ids; None = all auto-applicable
    save: Literal["none", "new_dir", "overwrite"] = "none"


class RtParams(BaseModel):
    period_us: int = Field(1000, ge=50, le=10_000_000)
    iterations: int = Field(1000, ge=10, le=1_000_000)
    workload_us: int = Field(200, ge=0, le=1_000_000)
    policy: Literal["fifo", "rr", "other"] = "fifo"
    priority: int = Field(50, ge=1, le=255)
    deadline_us: int | None = Field(None, ge=1)


class RtRunReq(BaseModel):
    mode: Literal["target", "host"] = "target"
    target_id: int | None = None
    params: RtParams = RtParams()
    arch: Literal["x86_64", "aarch64le"] | None = None


class RtAnalyzeReq(BaseModel):
    csv: str
    period_us: int | None = None
    deadline_us: int | None = None


class IpcParams(BaseModel):
    iterations: int = Field(2000, ge=10, le=1_000_000)
    msg_size: int = Field(64, ge=1, le=65536)


class IpcRunReq(BaseModel):
    mode: Literal["target", "host"] = "target"
    target_id: int | None = None
    params: IpcParams = IpcParams()


class CompareReq(BaseModel):
    profile_id: str
    requirements: list[str]


class SerialConfirm(BaseModel):
    port: str
    board_id: str
    serial_number: str | None = None
    vid_pid: str | None = None


class VlabStart(BaseModel):
    arch: Literal["x86_64", "aarch64le"] = "x86_64"
    image_path: str
    image_kind: Literal["disk", "kernel"] = "disk"
    memory_mb: int = 1024
    ssh_host_port: int = 2222
    extra_args: list[str] = []


class ReportReq(BaseModel):
    project_id: int | None = None
    title: str = "PocketLink Engineering Report"
