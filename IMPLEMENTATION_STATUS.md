# PocketLink — Implementation Status

_Last updated: 2026-12-15. Environment used for development/testing: Linux container, **no QNX SDP, no QEMU, no ESP-IDF, no
Arduino CLI, no physical boards, no serial hardware**. Anything that needs those is implemented but **UNVERIFIED** and says so._

Legend: ✅ implemented and verified here · 🟡 implemented, only partly verifiable here · ⛔ not verifiable here (needs QNX/hardware) · ❌ not implemented

## Verification summary (what was actually run)
| Check | Result |
|---|---|
| Backend `pytest` (37 tests; includes real local `sshd` for SSH/SFTP/host-key tests, pty serial test, FreeRTOS-migrated program built **and run**) | ✅ 37 passed |
| Frontend `tsc --noEmit`, `vite build`, esbuild bundle of Electron main/preload | ✅ |
| Electron app launched under Xvfb with Playwright; backend auto-started, UI loaded, all 13 pages rendered without crash boundary; workflows driven through the real UI (create project, edit/save in Monaco, build → honest QNX failure, scan, migrate preview + compile, host benchmark runs, report) | ✅ (see "UI end-to-end" below) |
| Backend shut down when the Electron window closes (graceful SIGTERM → SIGKILL escalation) and when Electron is SIGKILLed (parent-PID watchdog in the backend) | ✅ verified on Linux; Windows `taskkill` path ⛔ not run |
| Native C sources (`hello_qnx`, `latency_analyzer`, `ipc_benchmark`, `system_probe`, HAL) compiled with host gcc `-Wall` and run | ✅ **host (Linux) only — not QNX** |
| Native C sources compiled with `qcc` / run on a QNX target | ⛔ **never done** (no SDP) |
| QNX-specific branch of `ipc_benchmark.c` (`MsgSend/MsgReceive/...`) and `system_probe.c` (`SYSPAGE_ENTRY`) | ⛔ written against QNX docs, **not compiled** |
| `qnxsdp-env.sh` sourcing, variant check, build manifest, ELF check | 🟡 verified with a **test double** for qcc (wraps gcc) — proves PocketLink's orchestration, not QNX |
| `qnxsdp-env.bat` handling / Windows paths with spaces | ⛔ code written, **never run on Windows** |
| ESP-IDF / Arduino CLI adapters | 🟡 detection verified (reports "not found" + install hints); build/flash code paths unexercised |
| QEMU launch (Virtual Lab) | ⛔ code written; QEMU not installed here |
| Optional AI migration assistance | ⛔ code written; no API key / network access to test; feature is off by default |
| Real QNX latency / IPC numbers | ⛔ **none exist**. All measurements in this repo's tests are labelled `host-linux` |

### UI end-to-end (Electron + Playwright under Xvfb, real backend, nothing mocked)
* Run 1 — page tour: create project from template → open/edit/save in Monaco → Build (honest QNX failure: "qcc/q++ not found") → Compatibility scan (score + clickable findings jump to the line) → Migration analyze/preview/compile (labelled *host syntax check, NOT a QNX compile*) → all 13 pages render → host-mode latency run and IPC run (labelled *HOST (NOT QNX)*) → report with provenance legend. **0 console errors.**
* Run 2 — SSH/deploy safety against a real local `sshd`: register target → test → host-key trust dialog → "authenticated, NOT QNX" (the Linux host is never presented as QNX) → re-register as QNX type → warning shown → host-gcc build → deploy to the QNX-typed target is **refused** ("build used toolchain 'gcc', not QNX qcc").
* Bugs found by these runs and fixed: Monaco DiffEditor dispose error on unmount; backend left running after quit (uvicorn waiting on `/ws/events`); editing a target wiped its pinned host key; Build page read the wrong level of the build record; `errors`/`warnings` integer-vs-list collision in build results; stale run history; duplicate "running"/"ok" step rows.
* Not covered by automated UI tests: Serial Monitor page (backend WebSocket is tested with a pty), Virtual Lab launch, Settings save, Manifest editor, file rename/delete UI (the file API is tested).

## Modules
### Completed ✅ (verified as above)
* **Phase 1 — environment & init**: diagnostics service, SQLite (SQLAlchemy), config, settings, health endpoint, Windows+Linux scripts, Electron starts/stops backend (random port + token), meaningful install instructions for missing tools.
* **Phase 2 — UI**: all 13 pages; collapsible sidebar, top bar (project selector, target indicator, QNX status, notifications), resizable output panel, build progress indicator, loading/empty/error states, real backend data only.
* **Phase 3 — Device Manager**: PySerial discovery (port, description, manufacturer, VID/PID, serial no., status, *probable* board, manual confirmation); multiple SSH targets; genuine SSH test (`uname -a/-m/-s/-r/-v`, `pidin info`, `/dev` listing); QNX identity check; "unavailable" shown instead of guessing; Fernet-encrypted credentials; host-key pinning (unknown key needs explicit confirmation, changed key always refused).
* **Phase 4 — Code Workspace**: offline Monaco, C/C++ highlighting, explorer, create/rename/delete, tabs, find/replace, shortcuts, compiler-error markers, 7 templates, `pocketlink.json` manifest editor, `safe_join` path validation (traversal, absolute paths, symlink escape tested).
* **Phase 6 — Hardware Intelligence**: 4 JSON profiles, five-state capability statuses, static vs runtime evidence separation, comparison engine.
* **Phase 7 — Compatibility Scanner**: tree-sitter + masked-source pass; structured findings; documented, explainable scoring; clickable findings.
* **Phase 8 — Migration**: deterministic engine, 121 rules (Arduino 44, FreeRTOS 36, generic+POSIX/QNX availability 41), generated `pl_compat.h` from needed helpers only, selective acceptance, diff, manual markers, tick-rate guard (`#error`), compile check, originals untouched unless overwrite.
* **Phase 9 — HAL**: `pl_hal.h`, POSIX backend (timers/threads/mutex/UART real), labelled simulation backend, explicit `PL_ERR_UNSUPPORTED`.
* **Phase 10 — Real-time analysis (pipeline)**: `latency_analyzer.c`, CSV recorded locally then retrieved, analyzer recomputes every metric from raw timestamps, effective scheduling read-back, fixed-priority response-time analysis, provenance labels.
* IPC benchmark pipeline (host `socketpair` variant verified), Serial Monitor (pty-verified), Reports.
### Implemented but requires QNX to verify ⛔
* `QnxToolchain` against the **real** SDP (`qcc -V`, `q++` C++ variant selection `_cxx`, real diagnostics, Windows `.bat`).
* Deployment of a real QNX binary to a real QNX target and QNX identity detection via `uname -s == QNX`/`pidin info` format.
* `uname -m` mapping (`x86pc`→x86_64, `aarch64le`) is from documentation/memory and must be checked on a device.
* QNX-native IPC benchmark; QNX `system_probe` fields.
* RPi 5 peripheral status (`driver required`) is intentionally conservative static data.
### Pending / not done ❌
* Physical GPIO/SPI/I2C/PWM/ADC HAL backend for a QNX BSP (needs the board and its resource managers).
* ESP-IDF / Arduino flashing through the UI (adapters have `deploy()`; no UI flow beyond build).
* Electron Builder installers were configured (`npm run dist`) but **not built/tested**; the packaged app expects a system Python with the backend requirements.
* Monaco is bundled in full (≈15 MB `dist`); could be trimmed to C/C++ only.
* AST-level rewriting is call-site/identifier based (token ranges from tree-sitter), not a full AST transformation.
* `git push` of this work was refused by GitHub (HTTP 403, token lacks write access) — commits exist on the local branch only.

## Blockers
1. QNX SDP 8.0 + target image are required for every ⛔ item; they cannot be redistributed and were not available.
2. No serial hardware / boards in the test environment.
3. GitHub token permission (push refused).



---
# Extension: Universal USB Device Access & Remote Engineering Studio

_Scope note: the extension spec was cut off in section 22 (QNX integration requirements). Sections 1-21 were implemented; the QNX
requirements that were visible (SDP detection, QCC build, deployment, remote terminal/file manager, IPC, real-time analysis) are preserved
and integrated (QNX adapter, SSH terminal and SFTP work against QNX targets that run sshd)._

## Verification summary (extension)
| Check | Result |
|---|---|
| Backend pytest: now **73 tests** (35+ new device-access tests against a real local `sshd`, a real PTY, real Xvfb + `x11vnc`, real `apt`, real `/proc`) | ✅ 73 passed |
| Frontend `tsc --noEmit`, `vite build` | ✅ |
| Electron + Playwright e2e of every new page against the same real services | ✅ 15/15 steps (below) |
| Anything needing a real Raspberry Pi / BeagleBone / Jetson / MCU / USB cable | ⛔ **not verified** (no USB bus in the test container) |

### Extension UI end-to-end (Electron + Playwright under Xvfb; real sshd, real Xvfb+x11vnc, labelled `pinctrl` double)
Dashboard cards with capability-filtered actions → USB wizard (Pi 5 shown as *unsupported*, matrix) → Remote Terminal (host-key trust, real PTY, `echo e2e-$((6*7))` output, 0600 session log) → Remote Desktop (detection `ready`, noVNC connected, 1024-px canvas through the SSH tunnel) → File Explorer (browse, open in Monaco, *Save & run* output) → Hardware Monitor (live charts) → GPIO (backend `pinctrl`, driving GPIO17 requires acknowledging the confirmation dialog, state read back = 1, power pin refused) → Peripherals (I2C/ADC honest "none present") → Package/Service (real apt list; "systemd is not available") → Pi Connect (not installed + guidance) → OS Provisioning preview → Code Workspace *Run on device* (compile & run Hello on the device) → existing QNX pages (Build & Deploy, Real-Time Analyzer, IPC Inspector) still render → Settings audit log shows `device.connect`. **0 page errors**; the only console error is the expected 409 that triggers the host-key prompt.
Bugs found by the tests/e2e and fixed in this phase: gadget-without-interface guidance never shown (wrong field checked), VNC detection missed servers on systems without `ss`/`netstat` (now reads `/proc/net/tcp`), `~` not expanded in remote project directories, terminal output pump raised after the client left, Modal did not close on Escape, and two result-ordering races (a record/job became `success` a moment before its `exit_code`/`provenance` were stored; now written atomically — this also fixed an intermittent failure in the original build tests). Full suite: 73 passed on 4 consecutive runs.

## Phase status
| # | Phase | Status |
|---|---|---|
| 1 | Universal USB discovery (sysfs, Windows PnP, macOS system_profiler, PyUSB fallback, PySerial, psutil; live connect/disconnect events; manual confirmation) | ✅ logic verified with fake sysfs trees + watcher tests; 🟡 Windows/macOS code paths never run; no real USB device was attached |
| 2 | Direct USB Raspberry Pi: USB-net interface detection (CDC-ECM/RNDIS/NCM), candidate address probing (ARP/known defaults/small-subnet scan/mDNS), SSH banner probe, adapter diagnostics, gadget-mode setup wizard, auto-reconnect on demand | ✅ probing/diagnostics/wizard verified; ⛔ the actual USB gadget link needs hardware |
| 3 | Remote desktop: VNC detection, SSH-tunnelled noVNC (no exposed port), multi-session, scaling, quality, fullscreen, screenshot, clipboard, reconnect, Lite/no-desktop explanation | ✅ RFB handshake through the tunnel verified with real x11vnc; WayVNC/RealVNC on a real Pi ⛔ |
| 4 | Remote terminal: xterm.js + Paramiko PTY + WebSocket, tabs, resize, history, copy/paste, logging (0600), auto-reconnect, shell selection, serial console tabs | ✅ PTY size/resize/logging verified; serial-console tab verified only via the pty-based Serial Monitor tests |
| 5 | Raspberry Pi Connect: status, install guidance, documented `rpi-connect` CLI actions (whitelist), sign-in link handling, official pages in system browser (allow-listed) | 🟡 logic verified with a labelled `rpi-connect` test double; ⛔ real service/CLI output format unverified |
| 6 | File explorer: dual-pane SFTP, upload/download (files + folders, progress, cancel), mkdir/rename/move/delete(confirm)/chmod/properties/search, Monaco editing + save + run | ✅ verified over real SFTP |
| 7 | Hardware monitoring: CPU/freq/temp/RAM/storage/uptime/network throughput/processes/load/OS/USB/IPs, live charts, configurable interval; QNX adapter | ✅ Linux verified against real /proc (values compared with the source); QNX parsing ⛔ unverified |
| 8 | GPIO controller: 40-pin header map, live state, input/output/pull, change monitor, toggle test, power/ground/ID pins protected, output confirmation, **Pi 5 backend rules** (pinctrl/libgpiod only) | 🟡 command construction/parsing verified with a labelled `pinctrl` test double; ⛔ never run on a real Pi |
| 9 | Peripherals: UART (log), I2C scan/read, SPI transfer, hardware PWM (sysfs), external ADC via IIO (no native Pi ADC claimed) | 🟡 validation/safety/error paths verified on a real host; PWM/ADC verified against fake sysfs trees; ⛔ no real peripherals |
| 10 | Remote programming: toolchain detection, project sync, remote compile/run, live output, stop, saved logs; QNX cross-compile flow untouched | ✅ verified (C compile+run, failing build, stop, `~` expansion) over real SSH |
| 11 | OS provisioning: boot-partition configuration (ssh, userconfig.txt hash, first-boot script, gadget overlay/cmdline, Wi-Fi as derived PSK), image validation, disk listing (system disks excluded), Imager hand-off | ✅ file generation verified on a temp boot dir; ⛔ boot behaviour on a real Pi unverified. **Raw disk writing intentionally NOT implemented** (see below) |
| 12 | Package & service manager (apt/dnf/yum/pacman/opkg/apk, systemd) with approval + sudo | ✅ real apt install/remove verified; systemd correctly reported absent in the container; service actions verified via command-capturing double |
| 13 | USB internet sharing (diagnostics, instructions, NetworkManager apply with confirmation) | 🟡 diagnostics verified; apply path reports "nmcli missing" here; Windows ICS/macOS = instructions only |
| 14 | Multi-device dashboard with capability-filtered quick actions | ✅ |
| 15 | Navigation regrouped into five sections | ✅ |
| 16 | Backend structure (`devices/`, `adapters/`, `remote_access/`, `hardware/`, `provisioning/`) | ✅ |
| 21 | Security: host-key pinning, encrypted credentials, localhost-only, **authenticated WebSockets** (token + origin; session ids), restricted Electron external-URL allow-list, path validation (local roots), privileged-operation confirmations (HTTP 428), audit log (secrets scrubbed), session cleanup | ✅ see tests |

## Honest limitations / decisions
* **No raw image writer.** A bug in one destroys user data and it cannot be tested safely here; the official Raspberry Pi Imager is launched instead (spec-sanctioned fallback). PocketLink still validates images and lists candidate drives.
* **Capability matrix is documentation-derived.** E.g. Raspberry Pi 5: USB-C is power-only → gadget mode "unsupported"; Pi 3: "unknown" (3A+ only); Pi 4/Zero: "supported with setup". None of this was verified on hardware.
* `uname -m`/`pidin` based QNX monitoring and QNX power commands (`shutdown -b`) are unverified; QNX shutdown is deliberately not offered.
* The sudo password, when needed, is sent once over SSH on stdin and never stored or logged (verified by test); key-based sudo is preferable.
* Electron packaging of the new dependencies (xterm, noVNC) is built by Vite but `electron-builder` installers remain untested.

## Test log
See `scripts/run-tests.sh`. Backend: `backend/tests/` (engines, toolchain+SSH, API). Last full run: 37 passed + frontend typecheck OK.

## Update 2026-12-15 — first real QNX SDP 8.0 verification (Windows 11 host)
* QNX SDP 8.0 installed with QNX Software Center 2.0.4 at `C:\Users\madhe\qnx800`. `qcc` is GCC 12.2.0 with variants `gcc_ntox86_64`, `gcc_ntoaarch64le` (and `_cxx`/`_gpp`).
* **Verified:** `QnxToolchain` detection plus real `qcc` builds of `qnx/hello_qnx.c` for **x86_64 and aarch64le** (exit 0; ELF machine 62 and 183; both request the QNX loader `/usr/lib/ldqnx-64.so.2`).
* Windows-only adapter bugs found by this run and fixed: the SDP ships both `qnxsdp-env.sh` and `.bat` (the `.sh` was chosen first); Windows names the variable `Path`, not `PATH`; the QNX-binary heuristic now checks for the `ldqnx` loader (the old `QNX_info` check never matched real output).
* **Still NOT verified:** execution on any QNX target (no QEMU image / board yet), SSH deploy to QNX, native-IPC `ipc_benchmark` and `system_probe` compilation/run, real QNX latency numbers.
* Backend tests on Windows: the Linux-only suites (`pty`, `sshd`, bash qcc double) cannot run here; 9 tests fail in the remaining suites and have not been individually diagnosed (one assumes no SDP exists, which is no longer true on this machine).

## Update 2026-12-15 (later) — first run on a genuine QNX 8.0 target (QEMU)
* Image built with `mkqnximage --type=qemu --arch=x86_64 --ssh-ident=<key>` in `D:\qnx\vm-x86_64` (not in the repo); booted with `start-vm.ps1` using QEMU 11.1.0 for Windows, user-mode networking, host 127.0.0.1:2222 → guest :22. **WHPX acceleration produced a silent, non-booting guest here; TCG (software emulation) boots in ~40 s** — timing from this VM reflects emulation, not hardware.
* **Verified on the real QNX target:** SSH key login + host-key pinning; `uname -a` = `QNX noname 8.0.0 … x86pc x86_64`; `pidin info` (CPU:X86_64, 2 CPUs); `x86pc` → `x86_64` mapping; deploy of a qcc-built ELF over SFTP, chmod, execute and stdout/stderr/exit capture, recorded as provenance `qnx-device`. The migrated Arduino sketch ran on QNX (observed in `NANOSLEEP` via `pidin`); its HAL calls correctly reported "operation not supported" (no GPIO exists on QNX x86 QEMU).
* Bug found by the real run and fixed: `pl_report_failure()` used `strerror()` on PL_ERR_* codes, which are not QNX errno values (printed "Mutex-protected state not recoverable"); now named explicitly.
* **Still NOT verified:** `latency_analyzer` / `ipc_benchmark` / `system_probe` on QNX (not yet compiled or run), aarch64le target, Raspberry Pi 5 hardware, Virtual Lab page launching this VM (QEMU is not on the app's PATH; the VM was started by `start-vm.ps1`).

## Update 2026-12-15 (benchmarks) — real QNX 8.0 measurements (QEMU/TCG, `qnx-device` provenance)
* **Now verified on QNX:** `latency_analyzer.c`, `ipc_benchmark.c` (native `MsgSend/MsgReceive/MsgReply`, mechanism `qnx_native_msg`), `system_probe.c` (`SYSPAGE_ENTRY` fields) and `hello_qnx.c` all compile with `qcc -Vgcc_ntox86_64` and run on the VM; results are fetched over SFTP and analysed by PocketLink.
* Latency, run 31 (period = deadline = 2 ms, 2000 iterations, 200 µs workload, SCHED_FIFO prio 50 — effective policy confirmed): mean 1395.8 µs, min 4.6, max 3730.5, P95 2677.9, P99 3118.6, σ 801.2; 656/2000 deadline misses (32.8 %).
* Latency, run 33 (period = deadline = 10 ms, 500 iterations): mean 2067.4 µs, min 1045.7, max 30653.5, P95 2947.3, P99 5149.2; 4/500 misses (0.8 %).
* IPC, run 36 (64-byte messages, 5000 round trips): RTT mean 150.5 µs, min 73.2, P50 127.5, P95 284.7, P99 444.7, max 1177.6; ~6.6 k msg/s.
* `system_probe` on the target: `nto_version=800`, 2 CPUs, `timer_period_ns=1000000` (**1 ms system tick**), `clock_monotonic_res_ns=1000000`, FIFO/RR priorities 1..253.
* **Caveat — not hardware numbers:** the guest runs under QEMU **software emulation (TCG)** on a Windows host; these figures reflect emulation and the 1 ms tick as well as QNX scheduling, and say nothing about real hardware. Why the latency floor sits near 1 ms (the tick) is consistent with the data but a tick-size experiment has not been run.
* Still NOT verified: aarch64le, Raspberry Pi 5 hardware, QEMU with hardware acceleration, Virtual Lab page launching the VM.

## Update 2026-12-15 (deploy via UI-registered target) — execution #42
* After restarting the app, the QNX VM target `qnx-qemu-x86_64` (127.0.0.1:2222, key auth, host key pinned) appeared in the UI as connected and identified as `x86pc · QNX`; the "Run on device" dialog correctly warns that QNX images have no compiler and points to Build & Deploy.
* Build #28 of the migrated Arduino sketch (`esp`, qcc x86_64, with the corrected `pl_report_failure` text) was deployed and run on the VM: SFTP upload, `chmod 755`, execute. Recorded as execution #42, provenance `qnx-device`. The run is marked `failed` only because the program's `loop()` never exits and the 10 s timeout fired; it did not crash. `pidin` showed it sleeping in `NANOSLEEP` (the `delay(1000)` replacement) until it was stopped with `slay esp`.
* stderr (captured from the target): `pinMode failed: operation not supported by this HAL backend (no such peripheral or driver) (code -95)` and the same for `digitalWrite` — no GPIO exists on QNX x86 under QEMU, and the HAL reports that instead of pretending.
* This run was started from a script (`start_deploy` in the backend); the UI's own *Deploy & run* button was not exercised in this session.

## Update 2026-12-15 (deploy robustness) — found by redeploying from the UI
* **Bug (fixed):** redeploying while the previous copy of the program was still running failed with `OSError: Failure` at the SFTP step (execution #50): QNX refuses to overwrite a running executable. Verified against the VM: overwriting the running binary fails; uploading under a temporary name and renaming over it succeeds and leaves the old process running. `deploy.py` now uploads to `<name>.pl-new`, `chmod`s, then `posix_rename`s over the target (and removes the temp file if the rename fails). Re-verified on the VM with the old copy still running (execution #51).
* **Known limitation:** when a run times out, PocketLink stops waiting for output but does **not** kill the remote process; a never-exiting program keeps running on the target until stopped manually (e.g. `slay <name>` in the Remote Terminal). Not changed.
* The UI *Deploy & run* flow itself was exercised by the user (executions #48 and #50); #51 and the retest were driven from the backend.

## Update 2026-12-15 (real hardware) — Arduino Uno blink, flashed and verified over USB serial
* Hardware: Arduino Uno R3 on COM11 (USB 2341:0043); `arduino-cli` 1.6.0 identified it as `arduino:avr:uno` with core `arduino:avr` 1.8.8.
* PocketLink's Arduino adapter **built** (`arduino-cli compile`, 2044 bytes / 6 % flash, exit 0, build #65) and **flashed** (`arduino-cli upload`, exit 0) the sketch `examples/uno_blink/uno_blink.ino` (the project name must match the `.ino` name; it was built as project `uno-blink`).
* **Evidence from the board itself** (serial, 9600 baud, read after the upload): `PocketLink blink: started`, then `LED ON` / `LED OFF` alternating at 1.0 s intervals for 7 s. The physical LED was not observed by the assistant — the serial output proves the firmware is running and executing the `digitalWrite` calls, not that the LED lit.
* Not QNX: the Uno has no OS. The QNX x86 VM has no GPIO, so real LED control on QNX would need a QNX image and GPIO driver on real hardware (e.g. Raspberry Pi 5) — still unverified.
* Flashing replaced whatever program was on the board; no backup was taken.
* Not verified: Build/Upload through the UI buttons for this project (driven from the backend script); ESP32 / ESP-IDF flow.

## Update 2026-12-15 (UI fixes + flash to USB board)
* **Flash to USB board** (Build & Deploy): new `POST /api/flash` + `flash.py` service. Uploads a successful Arduino / ESP-IDF build to a serial port, then reads the board's own serial output (provenance `usb-device`). Requires explicit confirmation (flashing overwrites firmware); refuses QNX builds, failed builds, unknown ports and bad baud rates (3 automated tests, no hardware needed); retries up to 3× if the port is briefly busy. **Verified against a real Arduino Uno** through the backend API; the new UI card itself has only been rendered/type-checked, not clicked through with a flash.
* **Tool detection:** QEMU, `mkqnximage` (inside the SDP) and `arduino-cli` are now found in their standard install folders when not on PATH (`utils/which.py`). Removes the false "QEMU not found" banner. Virtual Lab uses the same lookup.
* **Hardware Monitor** no longer crashes on a QNX target (the info endpoint returns no Linux fields); QNX memory/filesystem/process parsing was checked against the real QNX 8.0 VM. CPU utilisation, load and uptime are still not reported for QNX.
* **SDP version** is read from the compiler's target folder (`…-nto-qnx8.0.0`) instead of showing the GCC version; the top bar shows "checking…" until detection finishes.
* **Overview** redesigned as a simple dashboard (status tiles, "needs attention" only when something is wrong, quick actions, merged recent activity, collapsed environment details). Checked in a browser against the real backend; not exercised inside the Electron window.
