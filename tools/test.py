"""Run the test suites with the right interpreters: side by side, the long ones in chunks.

    python tools/test.py                      # every suite, the full check before delivering
    python tools/test.py core qgis            # some suites
    python tools/test.py core -- -k rails     # quick: only tests matching "rails" (pytest's -k)
    python tools/test.py core -- tests/test_rails.py   # quick: one test file
    python tools/test.py --serial             # one at a time, output as it comes (for debugging)

Agreed with Fen (261121): quick checks of what is being changed while working, and the full
suites once before delivering. The full run splits each suite into chunks (CHUNKS), each a
process of its own with its own cache folder, run JOBS at a time (default: one per processor).
Separate processes also keep Blender's memory down (ARCHITECTURE §17).

Environment: RIDGE_SITE_DATA (site DEM + Shapefiles), RIDGE_SCAN (a COPC file),
RIDGE_IFCMERGE (ifcmerge binary), RIDGE_BLENDER_PYTHON (Python with bpy), RIDGE_QGIS_PYTHON,
RIDGE_BLENDER_FIXTURE (test IFC with a pad and an iteration), RIDGE_TEST_JOBS (how many at a
time), RIDGE_TEST_LOGS (where each chunk's output goes; default build/test-logs).
"""

import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build  # noqa: E402

SUITES = {
    "core": (sys.executable, ROOT / "core"),
    "qgis": (os.environ.get("RIDGE_QGIS_PYTHON", "python3"), ROOT / "qgis"),
    "blender": (os.environ.get("RIDGE_BLENDER_PYTHON", "python3"), ROOT / "blender"),
}
CHUNKS = {"core": 2, "qgis": 6, "blender": 20}  # the full run: processes per suite (smaller: each grows as it goes;
# 0.33: QGIS 6, its new-contours test alone peaks at 4 GB on RDG's data, the same in 0.32.1. 0.50: Blender 20: with 5
# each process reached 3 to 4 GB, and on a machine with 7 GB two of them at a time were killed, which read as
# "CRASHED" with a few F's that were not failures)
SUMMARY = re.compile(r"(\d+) (passed|failed|errors?|skipped|deselected)")


def _vendor():
    build._vendor_core(ROOT / "qgis" / "ridge_qgis" / "ridge_core")
    build._vendor_core(ROOT / "blender" / "ridge_blender" / "ridge_core", exclude=("intake",))
    build._vendor_extensions(ROOT / "blender" / "ridge_blender" / "extensions")


def _env(cache: str) -> dict:
    # (0.104.0: RIDGE_STRICT, a caught programming error fails its test: log.caught; "0" to run without)
    # (0.105.1: and its own settings folder, RIDGE_CONFIG_DIR: a test that set the office library on the computer
    # sent a test running beside it to look for its textures there)
    strict = os.environ.get("RIDGE_STRICT", "1")
    return {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "RIDGE_CACHE_DIR": cache,
        "RIDGE_STRICT": strict,
        "RIDGE_CONFIG_DIR": str(Path(cache) / "config"),
    }


def _collect(name) -> list[str]:
    """The suite's test ids, in file order."""
    py, cwd = SUITES[name]
    with tempfile.TemporaryDirectory() as cache:
        r = subprocess.run([py, "-m", "pytest", "--collect-only", "-q", "tests"], cwd=cwd, env=_env(cache),
                           capture_output=True, text=True)  # fmt: skip
    ids = [line.strip() for line in r.stdout.splitlines() if "::" in line]
    return [i[i.index("tests/") :] if "tests/" in i else i for i in ids]  # relative to the suite's folder


def _chunks(name, n) -> list[list[str]]:
    """The suite split into n parts of about equal size, keeping each file's tests together where
    possible (a file's tests often share a fixture that is built once per process)."""
    ids = _collect(name)
    if n <= 1 or len(ids) < 2 * n:
        return [[]]
    size = -(-len(ids) // n)
    return [ids[i : i + size] for i in range(0, len(ids), size)]


def _run(job) -> dict:
    """One process: a suite, or a chunk of one. Its output goes to its own log file."""
    name, part, ids, extra, logdir, serial = job
    py, cwd = SUITES[name]
    label = name if not ids else f"{name} {part}: {len(ids)} tests"
    args = [py, "-m", "pytest", "-q", *(ids or ([] if any(a.startswith("tests") for a in extra) else ["tests"])),
            *extra]  # fmt: skip
    t = time.perf_counter()
    with tempfile.TemporaryDirectory() as cache:  # a fresh cache for each process
        if serial:
            print(f"== {label}", flush=True)
            r = subprocess.run(args, cwd=cwd, env=_env(cache))
            return {"label": label, "code": r.returncode, "out": "", "seconds": time.perf_counter() - t}
        log = Path(logdir) / f"{name}-{part}.log"
        with open(log, "w") as f:
            r = subprocess.run(args, cwd=cwd, env=_env(cache), stdout=f, stderr=subprocess.STDOUT)
    out = log.read_text(errors="replace")
    return {"label": label, "code": r.returncode, "out": out, "log": log, "seconds": time.perf_counter() - t}


def main(argv) -> int:
    serial = "--serial" in argv
    argv = [a for a in argv if a != "--serial"]
    extra = argv[argv.index("--") + 1 :] if "--" in argv else []
    which = (argv[: argv.index("--")] if "--" in argv else argv) or list(SUITES)
    _vendor()
    logdir = Path(os.environ.get("RIDGE_TEST_LOGS", ROOT / "build" / "test-logs"))
    logdir.mkdir(parents=True, exist_ok=True)
    quick = bool(extra)  # a selection: one process per suite is enough
    jobs = []
    for name in which:
        parts = [[]] if quick or serial else _chunks(name, CHUNKS.get(name, 1))
        jobs += [(name, k + 1, ids, extra, logdir, serial) for k, ids in enumerate(parts)]
    width = 1 if serial else int(os.environ.get("RIDGE_TEST_JOBS", os.cpu_count() or 2))
    t0 = time.perf_counter()
    print(f"Running {len(jobs)} test process(es), {width} at a time; logs in {logdir}", flush=True)
    with ThreadPoolExecutor(max_workers=width) as pool:
        results = list(pool.map(_run, jobs))
    failed = 0
    for r in results:
        lines = [ln for ln in r["out"].splitlines() if SUMMARY.search(ln) and " in " in ln]  # pytest's last line
        counts = {k: v for v, k in SUMMARY.findall(lines[-1])} if lines else {}
        crashed = r["code"] not in (0, 1, 5) or (r["code"] and not counts)
        killed = r["code"] in (-9, 137)  # (the system stopped it: almost always out of memory)
        state = "ok" if r["code"] in (0, 5) else ("KILLED" if killed else "CRASHED" if crashed else "FAILED")
        print(f"{state:8} {r['label']:40} {r['seconds']:6.0f} s  "
              + ", ".join(f"{v} {k}" for k, v in counts.items()), flush=True)  # fmt: skip
        if state != "ok":
            failed += 1
            if killed:
                print("         The system stopped this process, most likely for memory. Its F's and E's below "
                      "may not be failures: run it again alone (RIDGE_TEST_JOBS=1).", flush=True)  # fmt: skip
            tail = [line for line in r["out"].splitlines() if line.startswith(("FAILED", "ERROR", "E  "))][:15]
            print("\n".join("         " + line for line in (tail or r["out"].splitlines()[-15:])), flush=True)
            if r.get("log"):
                print(f"         (whole output: {r['log']})", flush=True)
    print(f"{'All passed' if not failed else f'{failed} process(es) failed'} in {time.perf_counter() - t0:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
