# PocketLink architecture

```
┌──────────────────────── Electron (frontend/electron) ─────────────────────────┐
│ main.ts: starts backend (random port, token) → waits /api/health → window     │
│ React UI (src/): pages, Monaco, Recharts, zustand store, WS event stream      │
└───────────────┬───────────────────────────────────────────────────────────────┘
        HTTP /api + WS /ws/events, /ws/serial   (127.0.0.1 only, token header)
┌───────────────▼───────────────────────────────────────────────────────────────┐
│ FastAPI (backend/app)                                                         │
│  api/        thin routers                                                     │
│  services/   environment, devices(PySerial), targets(Paramiko), workspace,    │
│              builds, deploy, benchmarks, vlab, reports, ai_assist             │
│  engines/    source_parser(tree-sitter) · capability_mapper · compatibility · │
│              migration · deadline_analyzer · compiler_diag                    │
│  toolchains/ base ABC · qnx · gcc · esp32 · arduino                           │
│  database/   SQLite (SQLAlchemy): targets, projects, devices, settings, records│
└───────────────┬───────────────────────────────────────────────────────────────┘
         SSH/SFTP (host-key pinned)           serial (PySerial)
┌───────────────▼───────────────┐        ┌────────────────────────────┐
│ QNX 8.0 target (QEMU / RPi 5) │        │ USB boards (ESP32/Arduino) │
│ latency_analyzer, ipc_benchmark│        └────────────────────────────┘
└────────────────────────────────┘
```

## Toolchain adapter interface (`toolchains/base.py`)
`detect() · version() · init_env() · configure() · build() · verify_artifact() · deploy() · execute() · process_output()`.
`QnxToolchain.init_env()` sources `qnxsdp-env.sh` (bash, `env -0`) or `qnxsdp-env.bat` (temporary batch file, handles paths with spaces)
and the captured environment is passed to the `qcc` subprocess. A build is `success` only when the compiler exits 0 **and** the
artifact exists **and** its ELF machine matches the requested architecture.

## Provenance model
Every stored record has a `provenance`: `qnx-device`, `remote-non-qnx`, `host-linux`, `toolchain`, `static-analysis`,
`manual-unverified`, `qnx-device-claimed`/`not-qnx` (imported CSV). The UI renders it as a badge and reports repeat it.

## Security
* API bound to 127.0.0.1; Electron mode requires a random per-run token; browser mode rejects non-local `Origin`.
* All workspace paths go through `safe_join` (no absolute paths, `..`, or symlink escape).
* Compiler flags are validated (no `-o`, `-wrapper`, `-fplugin`, `@file`, shell metacharacters); no command is run through a shell.
* SSH passwords/passphrases are Fernet-encrypted at rest (key file `0600`) and never returned by the API; unknown host keys require
  explicit user confirmation and are then pinned; a changed host key is always refused.

## Migration engine
`rules` (JSON) → `source_parser.extract` (calls/includes/identifiers/functions) → `migration.analyze` (changes with stable ids) →
`migration.apply(accepted ids)` → migrated source + `pl_compat.h` assembled from `migration_rules/helpers/*.h` + HAL sources.
Hardware APIs are routed through `pl_hal.h` (explicit errors) or marked `POCKETLINK-MANUAL`. FreeRTOS helpers `#error` unless
`PL_TICK_RATE_HZ` is defined, so ticks are never silently treated as milliseconds.

## Deadline analysis
`deadline_analyzer.analyze_csv` recomputes latency/execution/response/period-deviation from raw timestamps (nearest-rank percentiles,
population σ). `response_time_analysis` implements fixed-priority response-time analysis (a model, not a measurement).
