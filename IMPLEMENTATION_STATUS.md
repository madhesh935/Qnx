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

## Test log
See `scripts/run-tests.sh`. Backend: `backend/tests/` (engines, toolchain+SSH, API). Last full run: 37 passed + frontend typecheck OK.
