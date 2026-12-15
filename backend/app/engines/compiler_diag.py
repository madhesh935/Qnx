"""Parse GCC/QCC style diagnostics into structured records and give actionable hints."""
from __future__ import annotations

import re

_DIAG = re.compile(r"^(?P<file>(?:[A-Za-z]:)?[^:\n]+?):(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<sev>fatal error|error|warning|note):\s*(?P<msg>.*)$")
_LD = re.compile(r"undefined reference to [`'](?P<sym>[^'`]+)'")

HINTS = [
    (re.compile(r"fatal error: (\S+\.h): No such file"), "Header not found. Check include_dirs in the manifest and that the QNX target sysroot provides it; Arduino/FreeRTOS headers need migration (Migration Studio)."),
    (re.compile(r"undefined reference to [`']pthread_"), "Link with -lpthread is not normally required on QNX (pthread is in libc); check the architecture variant."),
    (re.compile(r"undefined reference to [`'](clock_nanosleep|clock_gettime)"), "Verify the QNX variant is installed and libc is linked (-lc)."),
    (re.compile(r"undefined reference to [`'](MsgSend|MsgReceive|ChannelCreate|ConnectAttach)"), "Native QNX IPC calls only exist when targeting QNX (qcc -V...). Do not build with host gcc."),
    (re.compile(r"implicit declaration of function [`']?(digitalWrite|digitalRead|analogRead|pinMode|delay|millis)"), "Arduino API used. Run the Compatibility Scanner / Migration Studio to route through pl_compat.h and the HAL."),
    (re.compile(r"implicit declaration of function [`']?(xTaskCreate|vTaskDelay|xQueue\w+|xSemaphore\w+)"), "FreeRTOS API used. Use Migration Studio (FreeRTOS to QNX/POSIX)."),
    (re.compile(r"unknown type name [`']?(uint\d+_t|size_t)"), "Missing <stdint.h>/<stddef.h>."),
    (re.compile(r"command not found|No such file or directory.*qcc"), "qcc not on PATH. Source qnxsdp-env.sh/.bat or set the SDP directory in Settings."),
]


def parse_diagnostics(lines: list[str]) -> list[dict]:
    out: list[dict] = []
    for ln in lines:
        m = _DIAG.match(ln)
        if m:
            sev = m["sev"].replace("fatal error", "error")
            d = {"file": m["file"], "line": int(m["line"]), "col": int(m["col"] or 1),
                 "severity": sev, "message": m["msg"].strip(), "raw": ln}
            for rx, hint in HINTS:
                if rx.search(ln):
                    d["hint"] = hint
                    break
            out.append(d)
            continue
        m = _LD.search(ln)
        if m:
            d = {"file": "", "line": 0, "col": 0, "severity": "error",
                 "message": f"undefined reference to {m['sym']}", "raw": ln}
            for rx, hint in HINTS:
                if rx.search(ln):
                    d["hint"] = hint
                    break
            out.append(d)
    return out
