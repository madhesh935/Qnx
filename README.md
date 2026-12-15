# PocketLink — Intelligent Cross-Platform Embedded Development & QNX Real-Time Engineering Studio

QNX Global Hackathon · Category: **Developer Tooling & Host Tools**

PocketLink is a desktop engineering platform (Electron + React + TypeScript, Python/FastAPI backend) that unifies
microcontroller development with **QNX 8.0** development: detect devices and toolchains, edit code, check hardware
capabilities, scan source for API incompatibilities, **migrate** Arduino/FreeRTOS code to QNX/POSIX with a deterministic
rule engine, cross-compile with `qcc`, deploy over SSH/SFTP, measure real-time latency/jitter/deadline misses and QNX IPC
round-trip times **on the target**, and produce evidence-based engineering reports.

> **Honesty policy.** Nothing is faked. Compiler output comes from the real compiler; target data comes from the real
> target; every measurement carries a *provenance* label (`qnx-device`, `host-linux`, `static-analysis`, …). PocketLink never
> claims QNX execution unless a target that identified itself as QNX executed the program. See
> [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for what has and has not been verified.

## Features

| Area | What it does |
|---|---|
| Environment diagnostics | Detects Node, Python, Git, GCC, QNX SDP (`qcc`, `QNX_HOST/QNX_TARGET`, `qnxsdp-env.sh/.bat`), QEMU, ESP-IDF, Arduino CLI, serial ports; gives install instructions for what is missing |
| Device Manager | PySerial discovery (VID/PID → *probable* board, manual confirmation), SSH QNX target registry, genuine SSH test (`uname`, `pidin info`, `/dev` listing), **host-key pinning**, encrypted credentials |
| Code Workspace | Monaco editor (offline), project explorer, tabs, find/replace, templates, compiler-error markers, `pocketlink.json` project manifests, path-traversal-safe file API |
| QNX toolchain adapter | Sources the SDP env script, checks `-Vgcc_ntox86_64` / `-Vgcc_ntoaarch64le` are installed, runs `qcc`/`q++`, streams output, cancel, exit code, duration, ELF arch check, **build manifest** (compiler version, command, source hashes, artifact SHA-256) |
| Deployment | SSH/SFTP: verify OS+arch → verify ELF → upload → chmod → run → capture stdout/stderr/exit → save evidence; manual-deployment instructions when SSH is absent |
| Hardware Intelligence | Static JSON capability profiles (QEMU x86-64, Raspberry Pi 5, ESP32, Arduino Uno); statuses *supported / supported with adapter / driver required / unsupported / unknown*; runtime device-node evidence kept separate |
| Compatibility Scanner | Tree-sitter C/C++ parsing + masked-source pass; findings with file/line/API/severity/status/suggestion/adapter/confidence/manual-review; explainable score from documented rules; click a finding to jump to the line |
| Migration Studio | Deterministic Arduino / FreeRTOS / generic-C → QNX/POSIX rules; generated `pl_compat.h` with only the needed helpers; selective acceptance; side-by-side diff; unresolved items marked `POCKETLINK-MANUAL`; compile check; optional, labelled AI assistance |
| Hardware Abstraction Layer | `qnx/hal/pl_hal.h` GPIO/UART/SPI/I2C/PWM/ADC/timer/thread/mutex API; POSIX backend (real timers/threads/UART); labelled in-memory **simulation** backend; unsupported ops return explicit errors |
| Real-Time Analyzer | `latency_analyzer.c` (`clock_nanosleep` absolute, `SCHED_FIFO/RR`, effective policy read-back), results recorded on target and retrieved after the run; mean/min/max/P95/P99/σ, period deviation, deadline misses; fixed-priority response-time analysis |
| IPC Inspector | `ipc_benchmark.c` — native `MsgSend/MsgReceive/MsgReply` between two processes on the target |
| USB Direct Connect | Live USB/serial/network discovery, board identification (probable, never from VID/PID alone), USB-Ethernet gadget link probing + setup wizard, capability matrix |
| Remote Desktop / Terminal / Files | noVNC through an SSH tunnel, xterm.js PTY sessions (SSH + serial), dual-pane SFTP with Monaco editing and run |
| Raspberry Pi Connect | Status/guidance/official CLI actions; sessions open in the official web interface (optional, internet-based) |
| Hardware Monitor / GPIO / Peripherals | Real telemetry charts, 40-pin GPIO header (Pi 5 aware, pin-safety), UART/I2C/SPI/PWM/ADC diagnostics |
| OS Provisioning / Packages / Services | Headless Pi card configuration, image validation, Imager hand-off, apt/systemd management with approvals |
| Virtual Lab | Detects QEMU, launches **your** QNX image, forwards SSH port (no QNX image is bundled) |
| Serial Monitor | Live PySerial ⇄ WebSocket terminal |
| Reports | Markdown/HTML engineering reports built from stored evidence, with provenance legend |

## Quick start

```bash
scripts/setup.sh              # Windows: scripts\setup.bat   (venv + pip + npm)
scripts/start.sh              # Windows: scripts\start.bat   (builds UI, opens the desktop app)
```
Electron starts the Python backend on a random localhost port with a per-run auth token, waits for
`/api/health`, and stops it when the app closes. In a container / as root: `POCKETLINK_NO_SANDBOX=1 scripts/start.sh`.

Browser/dev mode: `scripts/start.sh backend` and, in another shell, `cd frontend && npm run dev`.

### Using QNX
1. Install QNX SDP 8.0 (free non-commercial license from qnx.com) — PocketLink never redistributes it.
2. Either `source ~/qnx800/qnxsdp-env.sh` before starting PocketLink, or set the SDP directory in **Settings**.
3. Register a target in **Device Manager** (QEMU image via `mkqnximage`, or a Raspberry Pi 5 QNX image) and run *Test connection*.
4. Build with `qcc -Vgcc_ntox86_64` / `-Vgcc_ntoaarch64le`, deploy and run, then use **Real-Time Analyzer** / **IPC Inspector**.

## Tests
```bash
scripts/run-tests.sh          # backend pytest + frontend typecheck
```
The suite includes a real local `sshd` for SSH/SFTP/host-key tests and a clearly-labelled `qcc` *test double* (wraps host
gcc) used only to test PocketLink's orchestration — never by the app itself.

## Architecture
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Repository layout
```
frontend/   Electron main/preload + React/Vite/Tailwind UI (Monaco, Recharts)
backend/    FastAPI app: api/, services/, toolchains/, engines/, communication/, database/, tests/
qnx/        Native C: hello_qnx, latency_analyzer, ipc_benchmark, system_probe, hal/, Makefile
hardware_profiles/  Static capability profiles (JSON)
migration_rules/    Migration/compat rules (JSON) + C helper sources
examples/   Project templates and sample FreeRTOS app
scripts/    setup / start / test scripts (Windows + Linux)
```
