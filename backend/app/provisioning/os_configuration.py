"""Headless Raspberry Pi OS configuration written to an SD card's boot partition (pre-boot provisioning).

PocketLink only edits the small text files on the (already flashed) boot partition that the user selects - it verifies that the folder
looks like a Raspberry Pi boot partition first, backs up every file it changes, and never stores or logs the password. These
mechanisms follow Raspberry Pi's documented headless-setup files (ssh, userconfig.txt, config.txt, cmdline.txt); first-boot
settings use a systemd.run first-boot script like the official Imager does. Behaviour on real hardware is UNVERIFIED here."""
from __future__ import annotations

import hashlib
import re
import shutil
import time
from pathlib import Path
from typing import Any

from ..devices import capability_detector as caps
from ..utils import audit

NAME = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
TZ = re.compile(r"^[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+){0,2}$")
LOCALE = re.compile(r"^[a-z]{2,3}_[A-Z]{2}(\.UTF-8)?$")
KB = re.compile(r"^[a-z]{2}(-[a-z0-9]+)?$")
CC = re.compile(r"^[A-Z]{2}$")


class ProvisionError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def sha512_crypt(password: str) -> str:
    from passlib.hash import sha512_crypt as h
    return h.using(rounds=5000).hash(password)


def wifi_psk_hex(ssid: str, passphrase: str) -> str:
    """WPA2 pre-shared key (hex) derived from SSID+passphrase, so the passphrase itself is not written to the card."""
    return hashlib.pbkdf2_hmac("sha1", passphrase.encode(), ssid.encode(), 4096, 32).hex()


def _sq(v: str) -> str:
    return "'" + v.replace("'", "'\"'\"'") + "'"


def validate(cfg: dict[str, Any]) -> dict[str, Any]:
    c = dict(cfg)
    if not HOST.fullmatch(c.get("hostname", "")):
        raise ProvisionError(400, "invalid hostname")
    if not NAME.fullmatch(c.get("username", "")) or c["username"] == "root":
        raise ProvisionError(400, "username must be a lowercase unix name (not root)")
    if len(c.get("password", "")) < 8:
        raise ProvisionError(400, "password must be at least 8 characters (key-only SSH is preferable; add your public key after first boot)")
    for k, rx in (("timezone", TZ), ("locale", LOCALE), ("keyboard", KB)):
        if c.get(k) and not rx.fullmatch(c[k]):
            raise ProvisionError(400, f"invalid {k}")
    if c.get("wifi_ssid"):
        if not (1 <= len(c["wifi_ssid"]) <= 32) or len(c.get("wifi_password", "")) < 8 or not CC.fullmatch(c.get("wifi_country", "")):
            raise ProvisionError(400, "Wi-Fi needs an SSID (<=32), a passphrase (>=8) and a 2-letter regulatory country")
    return c


def preview(cfg: dict[str, Any], board_id: str | None, boot_mount: str = "/boot/firmware") -> dict[str, Any]:
    c = validate(cfg)
    files: dict[str, str] = {"ssh": ""}
    files["userconfig.txt"] = f"{c['username']}:<sha512-crypt hash of the password>\n"
    cfg_add, cmd_add, warnings = [], [], []
    if c.get("usb_gadget"):
        d = caps.get(board_id)
        st = d["connections"]["usb_gadget_ethernet"]["status"] if d else "unknown"
        if st == "unsupported":
            raise ProvisionError(409, f"USB gadget mode is not available on this board: {d['connections']['usb_gadget_ethernet']['note']}")
        if st == "unknown":
            warnings.append("Gadget support for this exact board variant is unknown: " + (d["connections"]["usb_gadget_ethernet"]["note"] if d else ""))
        cfg_add.append("dtoverlay=dwc2,dr_mode=peripheral")
        cmd_add.append("modules-load=dwc2,g_ether")
    script = ["#!/bin/bash", "set +e", "# PocketLink first-boot configuration (runs once, then removes itself)"]
    script.append(f"raspi-config nonint do_hostname {_sq(c['hostname'])}")
    if c.get("timezone"):
        script.append(f"raspi-config nonint do_change_timezone {_sq(c['timezone'])}")
    if c.get("locale"):
        script.append(f"raspi-config nonint do_change_locale {_sq(c['locale'] if c['locale'].endswith('UTF-8') else c['locale'] + '.UTF-8')}")
    if c.get("keyboard"):
        script.append(f"raspi-config nonint do_configure_keyboard {_sq(c['keyboard'])}")
    if c.get("wifi_ssid"):
        psk = wifi_psk_hex(c["wifi_ssid"], c["wifi_password"])
        script += [f"raspi-config nonint do_wifi_country {_sq(c['wifi_country'])}", "rfkill unblock wifi",
                   f"nmcli connection add type wifi con-name {_sq(c['wifi_ssid'])} ssid {_sq(c['wifi_ssid'])} wifi-sec.key-mgmt wpa-psk wifi-sec.psk {psk} connection.autoconnect yes"]
        warnings.append("The Wi-Fi network is stored as a derived WPA pre-shared key (not the passphrase) in the first-boot script; anyone with the card can still use it. The script deletes itself after running.")
    script += [f"sed -i 's| systemd.run=[^ ]*||; s| systemd.run_success_action=[^ ]*||; s| systemd.unit=[^ ]*||' {boot_mount}/cmdline.txt", f"rm -f {boot_mount}/pocketlink-firstboot.sh", "exit 0"]
    files["pocketlink-firstboot.sh"] = "\n".join(script) + "\n"
    cmd_add += [f"systemd.run={boot_mount}/pocketlink-firstboot.sh", "systemd.run_success_action=reboot", "systemd.unit=kernel-command-line.target"]
    return {"files": files, "config_txt_additions": cfg_add, "cmdline_additions": cmd_add, "warnings": warnings, "remote_desktop_guidance": [
        "Remote desktop is NOT enabled by this wizard. After first boot, on a desktop image enable VNC (sudo raspi-config > Interface Options > VNC) or install wayvnc/x11vnc, then use Remote Desktop in PocketLink.",
        "Raspberry Pi OS Lite has no desktop; use Terminal and File Explorer instead."]}


def apply_to_boot(boot_dir: str, cfg: dict[str, Any], board_id: str | None, confirm: bool, boot_mount: str = "/boot/firmware") -> dict[str, Any]:
    if not confirm:
        raise ProvisionError(428, "Writing to the boot partition requires explicit confirmation.")
    p = Path(boot_dir)
    if not p.is_dir() or not (p / "cmdline.txt").is_file() or not (p / "config.txt").is_file():
        raise ProvisionError(400, "That folder is not a Raspberry Pi boot partition (cmdline.txt and config.txt were not found). Flash an OS image first, then select the 'bootfs' drive.")
    pv = preview(cfg, board_id, boot_mount)
    c = validate(cfg)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backups = []
    for name in ("config.txt", "cmdline.txt"):
        b = p / f"{name}.pocketlink-{stamp}.bak"
        shutil.copy2(p / name, b)
        backups.append(b.name)
    written = []
    (p / "ssh").write_text("")
    written.append("ssh")
    (p / "userconfig.txt").write_text(f"{c['username']}:{sha512_crypt(c['password'])}\n")
    written.append("userconfig.txt")
    (p / "pocketlink-firstboot.sh").write_text(pv["files"]["pocketlink-firstboot.sh"], newline="\n")
    written.append("pocketlink-firstboot.sh")
    conf = (p / "config.txt").read_text()
    for line in pv["config_txt_additions"]:
        if line not in conf:
            conf = conf.rstrip("\n") + ("\n[all]\n" if "[all]" not in conf else "\n") + line + "\n"
    (p / "config.txt").write_text(conf)
    cl = (p / "cmdline.txt").read_text().strip().replace("\n", " ")
    for tok in pv["cmdline_additions"]:
        if tok.split("=")[0] not in cl:
            cl += " " + tok
    (p / "cmdline.txt").write_text(cl + "\n")
    audit.log("provision.write_boot", boot_dir, hostname=c["hostname"], username=c["username"], gadget=bool(c.get("usb_gadget")), wifi=bool(c.get("wifi_ssid")))
    return {"written": written + ["config.txt (modified)", "cmdline.txt (modified)"], "backups": backups, "warnings": pv["warnings"], "next_steps": [
        "Safely eject the card, insert it into the Raspberry Pi and power it on.", "First boot applies the settings and reboots once.", "Then connect (USB Direct Connect / Ethernet / Wi-Fi) and add the device in PocketLink."]}
