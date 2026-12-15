"""Hardware API: telemetry, GPIO, peripherals, provisioning, sharing, packages, services."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..adapters import adapter_for
from ..devices import capability_detector as caps
from ..devices import device_registry
from ..hardware import adc_manager, gpio_manager, i2c_manager, pwm_manager, spi_manager, system_monitor, uart_manager
from ..provisioning import image_flasher, internet_sharing, os_configuration, package_manager, service_manager
from ..services import targets as tg

router = APIRouter()


def _t(tid: int):
    t = tg.get(tid)
    if not t:
        raise HTTPException(404, "device not found")
    return t


def _board(t) -> str | None:
    return t.board_id or device_registry._TYPE_TO_BOARD.get(t.target_type)


# ---------------------------------------------------------------- monitor
@router.get("/monitor/local")
def mon_local():
    return system_monitor.local_sample()


@router.get("/monitor/{tid}/sample")
def mon_sample(tid: int):
    t = _t(tid)
    return system_monitor.sample(tid, adapter_for(_board(t), t.target_type).monitor_platform)


@router.get("/monitor/{tid}/info")
def mon_info(tid: int):
    t = _t(tid)
    if adapter_for(_board(t), t.target_type).monitor_platform == "qnx":
        return {"note": "Static info for QNX comes from the sample (pidin info / uname)."}
    return system_monitor.linux_info(tid)


# ---------------------------------------------------------------- GPIO
@router.get("/gpio/{tid}/header")
def gpio_header(tid: int):
    return gpio_manager.header(_board(_t(tid)))


@router.get("/gpio/{tid}/detect")
def gpio_detect(tid: int):
    t = _t(tid)
    d = gpio_manager.detect(tid)
    b = _board(t)
    if b and not b.startswith("rpi") and b != "linux_sbc":
        d["notes"].append(f"Board '{b}': live GPIO control is only implemented for Raspberry Pi header numbering.")
    return d


@router.get("/gpio/{tid}/state")
def gpio_state(tid: int, backend: str | None = None):
    d = gpio_manager.detect(tid)
    be = backend or d["backend"]
    if not be:
        raise HTTPException(409, {"code": "no_gpio_backend", "message": "No GPIO tool available on the device", "notes": d["notes"]})
    return {"backend": be, "pins": gpio_manager.read_all(tid, be)}


class GpioSet(BaseModel):
    backend: str
    gpio: int
    mode: str
    level: int | None = None
    pull: str | None = None
    confirm_external: bool = False


@router.post("/gpio/{tid}/set")
def gpio_set(tid: int, r: GpioSet):
    try:
        return gpio_manager.set_mode(tid, r.backend, r.gpio, r.mode, r.pull, r.level, r.confirm_external, _t(tid).name)
    except gpio_manager.GpioError as e:
        raise HTTPException(e.status, e.msg)


class GpioTest(BaseModel):
    backend: str
    gpio: int
    confirm_external: bool = False


@router.post("/gpio/{tid}/test")
def gpio_test(tid: int, r: GpioTest):
    try:
        return gpio_manager.test_pin(tid, r.backend, r.gpio, r.confirm_external, _t(tid).name)
    except gpio_manager.GpioError as e:
        raise HTTPException(e.status, e.msg)


# ---------------------------------------------------------------- peripherals
@router.get("/periph/{tid}/overview")
def periph_overview(tid: int):
    return adc_manager.overview(tid)


@router.get("/periph/{tid}/adc")
def periph_adc(tid: int):
    return adc_manager.read_all(tid)


@router.get("/periph/{tid}/pwm")
def periph_pwm(tid: int):
    return pwm_manager.list_chips(tid)


class PwmReq(BaseModel):
    chip: str
    channel: int
    frequency_hz: float
    duty_percent: float
    enable: bool = True
    confirm: bool = False


@router.post("/periph/{tid}/pwm")
def periph_pwm_set(tid: int, r: PwmReq):
    try:
        return pwm_manager.configure(tid, r.chip, r.channel, r.frequency_hz, r.duty_percent, r.enable, r.confirm, target_name=_t(tid).name)
    except pwm_manager.PwmError as e:
        raise HTTPException(e.status, e.msg)


class UartReq(BaseModel):
    device: str
    baud: int = 115200
    send_hex: str = ""
    read_ms: int = 1000
    max_bytes: int = 1024
    confirm_send: bool = False


@router.post("/periph/{tid}/uart")
def periph_uart(tid: int, r: UartReq):
    try:
        return uart_manager.exchange(tid, r.device, r.baud, r.send_hex, r.read_ms, r.max_bytes, r.confirm_send, _t(tid).name)
    except uart_manager.UartError as e:
        raise HTTPException(e.status, e.msg)


class I2cScan(BaseModel):
    bus: int
    confirm: bool = False


@router.post("/periph/{tid}/i2c/scan")
def periph_i2c_scan(tid: int, r: I2cScan):
    try:
        return i2c_manager.scan(tid, r.bus, r.confirm, _t(tid).name)
    except i2c_manager.I2cError as e:
        raise HTTPException(e.status, e.msg)


class I2cRead(BaseModel):
    bus: int
    address: int
    register: int
    size: str = "b"


@router.post("/periph/{tid}/i2c/read")
def periph_i2c_read(tid: int, r: I2cRead):
    try:
        return i2c_manager.read_register(tid, r.bus, r.address, r.register, r.size, _t(tid).name)
    except i2c_manager.I2cError as e:
        raise HTTPException(e.status, e.msg)


class SpiReq(BaseModel):
    bus: int = 0
    cs: int = 0
    speed_hz: int = 100000
    mode: int = 0
    tx_hex: str
    confirm: bool = False


@router.post("/periph/{tid}/spi")
def periph_spi(tid: int, r: SpiReq):
    try:
        return spi_manager.transfer(tid, r.bus, r.cs, r.speed_hz, r.mode, r.tx_hex, r.confirm, _t(tid).name)
    except spi_manager.SpiError as e:
        raise HTTPException(e.status, e.msg)


# ---------------------------------------------------------------- provisioning
class ProvReq(BaseModel):
    board_id: str | None = None
    hostname: str
    username: str
    password: str
    timezone: str | None = None
    locale: str | None = None
    keyboard: str | None = None
    wifi_ssid: str | None = None
    wifi_password: str | None = None
    wifi_country: str | None = None
    usb_gadget: bool = False
    boot_dir: str | None = None
    confirm: bool = False


def _cfg(r: ProvReq) -> dict:
    return r.model_dump(exclude={"board_id", "boot_dir", "confirm"})


@router.post("/provision/preview")
def prov_preview(r: ProvReq):
    try:
        pv = os_configuration.preview(_cfg(r), r.board_id)
        pv["files"]["userconfig.txt"] = pv["files"]["userconfig.txt"]
        return pv
    except os_configuration.ProvisionError as e:
        raise HTTPException(e.status, e.msg)


@router.post("/provision/apply")
def prov_apply(r: ProvReq):
    if not r.boot_dir:
        raise HTTPException(400, "boot_dir required")
    try:
        return os_configuration.apply_to_boot(r.boot_dir, _cfg(r), r.board_id, r.confirm)
    except os_configuration.ProvisionError as e:
        raise HTTPException(e.status, e.msg)


class ImgReq(BaseModel):
    path: str
    sha256: str | None = None


@router.post("/provision/validate-image")
def prov_validate(r: ImgReq):
    return image_flasher.validate_image(r.path, r.sha256)


@router.get("/provision/disks")
def prov_disks():
    return image_flasher.list_disks()


@router.get("/provision/imager")
def prov_imager():
    return image_flasher.imager_status()


@router.post("/provision/imager/launch")
def prov_imager_launch():
    return image_flasher.launch_imager()


# ---------------------------------------------------------------- internet sharing
@router.get("/sharing/status")
def sharing_status():
    return internet_sharing.host_status()


class ShareReq(BaseModel):
    connection: str
    confirm: bool = False


@router.post("/sharing/apply")
def sharing_apply(r: ShareReq):
    return internet_sharing.apply_nmcli(r.connection, r.confirm)


@router.get("/sharing/device/{tid}")
def sharing_device(tid: int):
    return internet_sharing.device_connectivity(tid)


# ---------------------------------------------------------------- packages & services
@router.get("/packages/{tid}/installed")
def pkg_installed(tid: int):
    return package_manager.installed(tid)


@router.get("/packages/{tid}/search")
def pkg_search(tid: int, q: str):
    return package_manager.search(tid, q)


class PkgReq(BaseModel):
    op: str
    packages: list[str]
    confirm: bool = False
    sudo_password: str | None = None


@router.post("/packages/{tid}/op")
def pkg_op(tid: int, r: PkgReq):
    return package_manager.operation(tid, r.op, r.packages, r.confirm, r.sudo_password, _t(tid).name)


@router.get("/services/{tid}")
def svc_list(tid: int):
    return service_manager.list_services(tid)


class SvcReq(BaseModel):
    name: str
    action: str
    confirm: bool = False
    sudo_password: str | None = None


@router.post("/services/{tid}/action")
def svc_action(tid: int, r: SvcReq):
    return service_manager.action(tid, r.name, r.action, r.confirm, r.sudo_password, _t(tid).name)


@router.get("/services/{tid}/logs")
def svc_logs(tid: int, name: str, lines: int = 200):
    return service_manager.logs(tid, name, lines)
