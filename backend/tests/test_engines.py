import pathlib
import subprocess

from app.engines import capability_mapper as cm
from app.engines import compatibility, deadline_analyzer as da, migration
from app.engines.compiler_diag import parse_diagnostics
from app.utils.paths import PathError, safe_join

ARDUINO = '''#include <Arduino.h>
#include <Wire.h>
// digitalWrite(13, HIGH) inside a comment must not be reported
const char *s = "delay(100)";
void setup(){ pinMode(13,OUTPUT); Serial.begin(9600); }
void loop(){ int v=analogRead(A0); digitalWrite(13,HIGH); delay(500); PORTB |= 1; attachInterrupt(0,f,RISING); }
'''


def test_safe_join_blocks_traversal(tmp_path):
    for bad in ("../x", "/etc/passwd", "a/../../x", "C:\\x", "a\x00b"):
        try:
            safe_join(tmp_path, bad)
            assert False, bad
        except PathError:
            pass
    assert safe_join(tmp_path, "sub/file.c").parent.name == "sub"


def test_symlink_escape_blocked(tmp_path):
    outside = tmp_path / "outside"; outside.mkdir()
    proj = tmp_path / "proj"; proj.mkdir()
    (proj / "link").symlink_to(outside)
    try:
        safe_join(proj, "link/secret")
        assert False
    except PathError:
        pass


def test_scanner_ignores_comments_and_strings_and_flags_qemu_gpio():
    f, meta = compatibility.scan_text(ARDUINO, "a.ino", cm.get_profile("qnx_x86_64"))
    apis = [x["api"] for x in f]
    assert apis.count("digitalWrite") == 1 and apis.count("delay") == 1
    assert meta["platform"] == "arduino" and meta["parser"] == "tree-sitter"
    dw = next(x for x in f if x["api"] == "digitalWrite")
    assert dw["status"] == "unsupported" and dw["manual_review"] and dw["line"] == 6
    assert next(x for x in f if x["api"] == "delay")["status"] == "supported_with_adapter"
    assert any(x["api"] == "PORTB" and x["status"] == "unsupported" for x in f)
    assert next(x for x in f if x["api"] == "Wire.h")["status"] == "unsupported"


def test_scanner_target_dependence_rpi5_driver_required_and_adc_unsupported():
    f, _ = compatibility.scan_text(ARDUINO, "a.ino", cm.get_profile("qnx_raspberry_pi5"))
    assert next(x for x in f if x["api"] == "digitalWrite")["status"] == "driver_required"
    assert next(x for x in f if x["api"] == "analogRead")["status"] == "unsupported"  # Pi 5 has no on-board ADC


def test_score_is_explainable_and_capped():
    f, _ = compatibility.scan_text("void f(){" + "digitalWrite(1,1);" * 20 + "}", "x.c", cm.get_profile("qnx_x86_64"))
    sc = compatibility.score(f)
    assert sc["score"] == 100 - sum(b["penalty"] for b in sc["breakdown"])
    assert len(sc["breakdown"]) == compatibility.MAX_REPEAT  # repeated API capped
    assert sc["rules"]["formula"].startswith("score")


def test_capability_compare_statuses():
    r = cm.compare("qnx_x86_64", ["gpio", "adc", "pwm", "threads", "uart", "bogus"])
    st = {x["capability"]: x["status"] for x in r["rows"]}
    assert st["gpio"] == "unsupported" and st["adc"] == "unsupported" and st["threads"] == "supported" and st["bogus"] == "unknown"
    assert all(not x["verified"] for x in r["rows"])  # static reference never claims verification


def _compile(files, main, cpp=False, run=False):
    import tempfile
    d = pathlib.Path(tempfile.mkdtemp())
    for k, v in files.items():
        (d / k).write_text(v)
    cc = "g++" if cpp else "gcc"
    srcs = [str(d / main)] + ([str(d / "pl_hal_posix.c")] if "pl_hal_posix.c" in files else [])
    out = d / "app"
    cmd = [cc, "-Wall", "-pthread", "-I", str(d), str(d / main), "-o", str(out)] if not cpp or "pl_hal_posix.c" not in files else None
    if cmd is None:  # C++ sketch + C HAL
        subprocess.run(["gcc", "-c", "-I", str(d), str(d / "pl_hal_posix.c"), "-o", str(d / "hal.o")], check=True)
        cmd = ["g++", "-Wall", "-pthread", "-I", str(d), str(d / main), str(d / "hal.o"), "-o", str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p, out


def test_arduino_migration_compiles_and_reports_hal_error_instead_of_faking():
    src = '''#include <Arduino.h>
void setup(){ pinMode(13,OUTPUT); }
void loop(){ digitalWrite(13,HIGH); delay(1); static int n; if(++n>2){ extern void done(); done(); } }
void done(){ }
'''
    prof = cm.get_profile("qnx_x86_64")
    a = migration.analyze(src, "t.ino", "arduino", prof)
    r = migration.apply(src, "t.ino", a, None, prof)
    assert "pl_arduino_digitalWrite(13,HIGH)" in r["migrated"] and "pl_delay_ms(1)" in r["migrated"]
    assert "int main(void)" in r["migrated"] and "pl_compat.h" in r["files"] and "pl_hal.h" in r["files"]
    assert r["labels"]["ai_generated"] is False
    p, _ = _compile(r["files"], r["main_file"], cpp=True)
    assert p.returncode == 0, p.stderr


def test_selective_acceptance_only_selected_changes_applied():
    src = "#include <Arduino.h>\nvoid f(){ delay(5); millis(); }\n"
    prof = cm.get_profile("qnx_x86_64")
    a = migration.analyze(src, "t.c", "arduino", prof)
    delay_id = next(c["id"] for c in a["changes"] if c["api"] == "delay")
    r = migration.apply(src, "t.c", a, [delay_id], prof)
    assert "pl_delay_ms(5)" in r["migrated"] and "millis()" in r["migrated"] and "pl_millis" not in r["migrated"]


def test_freertos_migration_runs_and_tick_rate_is_never_assumed():
    src = pathlib.Path(__file__).resolve().parents[2].joinpath("examples/freertos_blink/main.c").read_text()
    prof = cm.get_profile("qnx_raspberry_pi5")
    a = migration.analyze(src, "main.c", "freertos", prof)
    assert a["tick_rate"] == {"value": 1000, "source": "configTICK_RATE_HZ in source"}
    r = migration.apply(src, "main.c", a, None, prof)
    p, out = _compile(r["files"], "main.c")
    assert p.returncode == 0, p.stderr
    run = subprocess.run([str(out)], capture_output=True, text=True, timeout=15)
    assert run.returncode == 0 and "all items consumed" in run.stdout
    # unknown tick rate -> compile must stop with #error, not silently assume 1 ms
    src2 = src.replace("#define configTICK_RATE_HZ ((TickType_t)1000)", "")
    a2 = migration.analyze(src2, "main.c", "freertos", prof)
    assert a2["tick_rate"]["value"] is None and a2["needs_tick_rate"]
    r2 = migration.apply(src2, "main.c", a2, None, prof)
    p2, _ = _compile(r2["files"], "main.c")
    assert p2.returncode != 0 and "PL_TICK_RATE_HZ" in p2.stderr
    r3 = migration.apply(src2, "main.c", migration.analyze(src2, "main.c", "freertos", prof, tick_rate_hz=100), None, prof)
    assert "#define PL_TICK_RATE_HZ 100" in r3["files"]["pl_compat.h"]


def test_manual_items_are_never_silently_dropped():
    src = "void f(){ attachInterrupt(0,g,1); noInterrupts(); PORTB |= 1; }"
    prof = cm.get_profile("qnx_x86_64")
    a = migration.analyze(src, "t.c", "arduino", prof)
    assert {c["api"] for c in a["unresolved"]} >= {"attachInterrupt", "noInterrupts"}
    r = migration.apply(src, "t.c", a, None, prof)
    assert r["migrated"].count("POCKETLINK-MANUAL") >= 3


def test_deadline_stats_on_synthetic_data():
    # period 1ms, deadline 1ms; latencies 0,100us,...; one iteration exceeds deadline
    rows = ["iter,expected_release_ns,actual_start_ns,completion_ns"]
    for i in range(100):
        exp = i * 1_000_000
        lat = 100_000 if i == 50 else 10_000
        exe = 1_200_000 if i == 50 else 100_000
        rows.append(f"{i},{exp},{exp + lat},{exp + lat + exe}")
    csv = "# period_ns=1000000\n# deadline_ns=1000000\n" + "\n".join(rows)
    r = da.analyze_csv(csv)
    assert r["deadline"]["misses"] == 1 and r["deadline"]["first_misses"] == [50]
    assert abs(r["latency_us"]["mean"] - (99 * 10 + 100) / 100) < 1e-9
    assert r["latency_us"]["max"] == 100 and r["latency_us"]["min"] == 10 and r["latency_us"]["p99"] == 10
    assert r["latency_us"]["p95"] == 10
    assert r["response_us"]["max"] == 1300
    assert abs(r["deadline"]["miss_percent"] - 1.0) < 1e-9


def test_rta():
    ok = da.response_time_analysis([{"name": "a", "C_us": 1, "T_us": 4, "priority": 2}, {"name": "b", "C_us": 2, "T_us": 6, "priority": 1}])
    assert ok["schedulable"] and ok["tasks"][1]["response_time_us"] == 3
    bad = da.response_time_analysis([{"name": "a", "C_us": 3, "T_us": 4, "priority": 2}, {"name": "b", "C_us": 3, "T_us": 6, "priority": 1}])
    assert not bad["schedulable"]


def test_compiler_diag_parser():
    d = parse_diagnostics(["a.c:3:5: error: 'x' undeclared", "a.c:4:1: warning: unused", "/usr/bin/ld: undefined reference to `MsgSend'"])
    assert [x["severity"] for x in d] == ["error", "warning", "error"] and d[0]["line"] == 3 and "hint" in d[2]
