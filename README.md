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
scripts/setup.sh              # Windows: scripts\setup.bat   (venv + pip + npm; tested with Python 3.13/3.14 and Node 22/24)
scripts/start.sh              # Windows: scripts\start.bat   (builds UI, opens the desktop app)
```
Electron starts the Python backend on a random localhost port with a per-run auth token, waits for
`/api/health`, and stops it when the app closes. In a container / as root: `POCKETLINK_NO_SANDBOX=1 scripts/start.sh`.

Browser/dev mode: `scripts/start.sh backend` and, in another shell, `cd frontend && npm run dev`.

### Using QNX 8.0
PocketLink never ships or redistributes QNX; you install the SDP with your own (free non-commercial) licence.

1. **Install the SDP.** Get a myQNX account and the free non-commercial licence at [qnx.com/getqnx](https://qnx.com/getqnx), install the
   *QNX Software Center*, and from inside it install **QNX Software Development Platform 8.0** (default location `C:\Users\<you>\qnx800`
   on Windows; use a path without spaces). Include the x86_64 and aarch64le targets.
2. **Point PocketLink at it.** Either initialise your shell with `qnxsdp-env.bat` / `source ~/qnx800/qnxsdp-env.sh` before starting PocketLink, or
   set the SDP directory in **Settings** (PocketLink sources the env script itself and gives the result to `qcc`). Check **Overview**: it lists
   `gcc_ntox86_64` / `gcc_ntoaarch64le` when found.
3. **Get a target.** Either a QEMU image or a board:
   ```powershell
   winget install SoftwareFreedomConservancy.QEMU                       # QEMU for Windows
   ssh-keygen -t ed25519 -f ~/.ssh/pocketlink_qnx -N ''   # key for the VM; run in Git Bash (PowerShell 5.1 mangles an empty -N "")
   mkqnximage --type=qemu --arch=x86_64 --ssh-ident=<path>/pocketlink_qnx.pub --noprompt --build   # after qnxsdp-env.bat
   ```
   `mkqnximage` cannot start QEMU with networking on Windows, so boot the image yourself with user-mode networking, e.g.
   `qemu-system-x86_64 -accel tcg -cpu max -smp 2 -m 1G -drive file=output/disk-qemu.vmdk,if=ide -kernel output/ifs.bin
   -netdev user,id=n0,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=n0 -object rng-builtin,id=r0 -device virtio-rng-pci,rng=r0
   -display none -serial file:console.log`. Wait for `---> Starting sshd` in the console log.
4. **Register and test.** In **Device Manager** add the target (`127.0.0.1:2222`, user `root`, key auth) and press *Test connection*; confirm the
   host-key fingerprint when asked. PocketLink checks `uname`/`pidin info` and refuses to call a non-QNX host QNX.
5. **Build, deploy, measure.** *Build & Deploy* (`qcc -V…`), then **Real-Time Analyzer** and **IPC Inspector**.

## What has actually been verified

Everything is tracked in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md). In short:

* **On a genuine QNX 8.0 target (QEMU, x86-64):** SSH key login + host-key pinning, `uname`/`pidin info`, deploy over SFTP, execute with
  stdout/stderr/exit capture, the real-time latency benchmark, the native-QNX IPC benchmark and `system_probe`. Runs are stored with
  provenance `qnx-device`.
* **`qcc` builds** for both `gcc_ntox86_64` and `gcc_ntoaarch64le` on Windows 11 with QNX SDP 8.0 (GCC 12.2.0).
* **Not verified:** the ARM64 target running anything, a real Raspberry Pi 5 / any physical board, hardware-accelerated QEMU (Windows
  hypervisor mode did not boot here), the Windows ESP-IDF/Arduino flows, optional AI assistance.
* **Numbers are not hardware numbers.** The reference measurements were taken under QEMU software emulation with QNX's default 1 ms
  system tick: latency mean 1.4 ms / P99 3.1 ms (2 ms period, SCHED_FIFO, 2000 iterations, 32.8 % deadline misses) and IPC round-trip mean
  150 µs / P99 445 µs (64-byte messages, 5000 round trips). They demonstrate the pipeline, not QNX's real-time capability.

## Tests
```bash
scripts/run-tests.sh          # backend pytest + frontend typecheck (Linux)
```
The suite was developed on Linux: it uses a real local `sshd` for SSH/SFTP/host-key tests, a pty for the serial test, and a clearly-labelled
`qcc` *test double* (wraps host gcc) that exists only to test PocketLink's orchestration and is never used by the app. **On Windows the
Linux-only suites cannot run** (no `pty`, `sshd` or bash), and some other tests assume no QNX SDP is installed; those failures have not
all been diagnosed. Real `qcc` behaviour is exercised by running the app against the installed SDP instead.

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

## Security notes
The backend listens on 127.0.0.1 only; Electron mode requires a per-run token for HTTP and WebSockets. Workspace paths are validated
(no traversal/symlink escape), compiler flags are validated, SSH secrets are encrypted at rest and never returned by the API, unknown SSH
host keys need explicit confirmation and a changed key is always refused. Privileged or output-driving actions (GPIO outputs, package
changes, disk writes) require explicit confirmation and are audit-logged.

## License
MIT — see [LICENSE](LICENSE). PocketLink includes no QNX software; QNX SDP, `qcc` and QNX images are proprietary and licensed by QNX.
