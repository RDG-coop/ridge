"""Ridge's log: nothing fails silently (working principle 6).

Some failures should not stop what the person is doing: a viewport that can't be
restored, a cache file that can't be removed, a status text that can't be drawn while
Blender is closing. Before 0.8 many of those were swallowed with a bare ``except: pass``,
which hid real bugs (0.7.0: Blender's Save didn't save the IFC and said nothing). Now a
handler that carries on must say so here:

    try:
        restore_view()
    except Exception as e:           # still narrow the exception where the cause is known
        log.caught(e, "restoring the 3D view")

The message goes to Python's logging ("ridge") and into a short in-memory list that both
panels' **Copy diagnostics** include, so a report from a user always shows what went
wrong on the way, even when Ridge carried on.
"""

from __future__ import annotations

import logging
import time
import traceback
from collections import deque
from contextlib import contextmanager

logger = logging.getLogger("ridge")
_recent: deque = deque(maxlen=200)
_repeats = 0


def note(message: str, level: str = "INFO") -> None:
    """Record something worth seeing in diagnostics. The same message again and again (a
    drawing callback failing on every redraw) is counted, not repeated."""
    global _repeats
    if _recent and _recent[-1][1:] == (level, message):
        _repeats += 1
        return
    if _repeats:
        _recent.append((time.time(), "INFO", f"(the line above happened {_repeats + 1} times)"))
        _repeats = 0
    _recent.append((time.time(), level, message))
    logger.log(getattr(logging, level, logging.INFO), message)
    _write(f"{level}: {message}")


def started(what: str) -> None:
    """What is about to be done, written to the rolling diagnostics file before it starts (0.105.37, Fen 261223:
    "she had a problem where Blender was hanging, I think when she hit refresh, but I cant remember the context":
    a program that hangs writes nothing after, and its file said nothing of what it was in). Only the file: not
    among the handled problems, which are what went wrong. A step that finishes is followed by the next line; the
    last "Started" with nothing after it is where it stopped."""
    _write(f"Started: {what}")


def did(what: str) -> None:
    """Something the person did, written to the rolling diagnostics file (0.105.39, Fen 261223: "I cant remember
    the context"; "anything else we can be rolling into our diagnostics that would make it better at capturing
    situations?"): one line an action, so what led up to a fault is there to read. Only the file. The same thing
    said twice within a second (an operator and the step it made) is written once."""
    what = str(what or "").strip()
    now = time.time()
    if not what or (_DID["what"] == what and now - _DID["at"] < 1.0):
        return
    _DID.update(what=what, at=now)
    _write(f"Did: {what}")


_DID = {"what": "", "at": 0.0}


# a step still running after this long writes where it is in the code to the diagnostics file (0.105.48: 30 s; it
# was two minutes, and a Save that hung for 92 seconds, Fen 261224, wrote nothing)
HANG_S = 30.0
_HANG = {"depth": 0, "file": None}


class hang_watch:
    """While a step that can take long runs (Refresh, Save): `started` first, and, if it is still running after
    HANG_S, Python itself writes where every thread is in the code to the rolling diagnostics file, and again each
    HANG_S after (0.105.39, Fen 261223: a colleague's Blender "was hanging, I think when she hit refresh"; a Save
    that "just took forever and I force quit": a program that hangs can write nothing itself, and its file said
    nothing). `faulthandler` does it from a thread of its own, so it works while the program is stuck. A step
    inside another (Save's Refresh) is watched by the outer one. Never in the way of the step."""

    def __init__(self, what: str, seconds: float | None = None):
        self.what, self.seconds, self.outer, self.t0 = what, float(seconds or HANG_S), False, 0.0

    def __enter__(self):
        import faulthandler

        started(self.what)
        self.t0 = time.time()
        self.outer = _HANG["depth"] == 0
        _HANG["depth"] += 1
        if self.outer and _file["path"] is not None:
            try:
                _HANG["file"] = open(_file["path"], "a", encoding="utf-8")  # noqa: SIM115 (kept open while watched)
                faulthandler.dump_traceback_later(self.seconds, repeat=True, file=_HANG["file"])
            except Exception:  # noqa: BLE001 (no file to write in, or no faulthandler here: the step runs as it did)
                _HANG["file"] = None
        return self

    def __exit__(self, *_exc):
        import faulthandler

        _HANG["depth"] = max(0, _HANG["depth"] - 1)
        if self.outer:
            try:
                faulthandler.cancel_dump_traceback_later()
                if _HANG["file"] is not None:
                    _HANG["file"].close()
            except Exception as e:  # noqa: BLE001 (never in the way of the step; said)
                logger.debug("letting go of the hang watch: %s", e)
            _HANG["file"] = None
            took = time.time() - self.t0
            if took > self.seconds:
                note(f"{self.what} took {took:.0f} s: where it was in the code after each {self.seconds:.0f} s is "
                     "written above it in the diagnostics file", "WARNING")  # fmt: skip
        return False


def hang_watched(what: str):
    """A method run under `hang_watch(what)`."""
    import functools

    def wrap(fn):
        @functools.wraps(fn)
        def run(*a, **k):
            with hang_watch(what):
                return fn(*a, **k)

        return run

    return wrap


# ---------- the rolling diagnostics file (0.35)
# Fen 261207: "would it make sense to append the diagnostics on a rolling basis ... purging say diagnostics that
# are older than a day? That way when I send you the file, it has all the diagnostic logs" and "can it set next
# to the files in a rolling_diagnostic file". One file for each person and app, in the project's Ridge Files /
# Diagnostics (so two people never write the same file through Google Drive): every line noted here, and each
# Copy diagnostics in full; lines older than a day dropped when the project is opened and now and then after.

# 0.105.39 (Fen 261223: "Should they self delete too after say 3 days so it doesnt get crazy?"): three days (it was
# one: gone by the morning after something happened). A day of work is some tens of kilobytes.
KEEP_S = 3 * 24 * 3600.0
_file = {"path": None, "writes": 0}
_STAMP = "%Y-%m-%dT%H:%M:%S"


def follow(path) -> None:
    """Write what is noted from now on to this file as well (None: to no file)."""
    _file.update(path=path, writes=0)
    if path is not None:
        purge()


def followed():
    return _file["path"]


def _write(text: str) -> None:
    path = _file["path"]
    if path is None:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime(_STAMP)} {text}\n")
        _file["writes"] += 1
        if _file["writes"] % 500 == 0:
            purge()
    except OSError:  # (a folder that can't be written in: the log in memory and Copy diagnostics are still there)
        _file["path"] = None


def write_block(title: str, text: str) -> None:
    """A whole text (a Copy diagnostics) in the file, its lines set in under one dated line."""
    if _file["path"] is None:
        return
    body = "\n".join("    " + ln for ln in str(text).splitlines())
    _write(f"{title}\n{body}")


def purge(now: float | None = None) -> int:
    """Drop the file's entries older than a day (an entry: a dated line and the lines set in under it). Returns how
    many lines were dropped."""
    path = _file["path"]
    if path is None:
        return 0
    now = time.time() if now is None else now
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return 0
    keep, on = [], True
    for ln in lines:
        try:
            on = now - time.mktime(time.strptime(ln[:19], _STAMP)) <= KEEP_S
        except ValueError:
            pass  # (a line set in under a dated one: kept or dropped with it)
        if on:
            keep.append(ln)
    dropped = len(lines) - len(keep)
    if dropped:
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(keep) + ("\n" if keep else ""))
        except OSError:
            return 0
    return dropped


# 0.104.0 (the outside review of 0.102.0, R1: "in a test a TypeError that was caught and logged is a pass"): with
# RIDGE_STRICT set (tools/test.py sets it for all three suites; GitHub's check too), an error of these kinds that
# Ridge catches and carries on from is raised again, so the test fails, unless the test expects it (`expecting`). In
# the field nothing changes: it is noted and Ridge carries on.
STRICT_KINDS = (TypeError, AttributeError, KeyError, NameError)
_EXPECTED: list = []


def strict() -> bool:
    import os

    return os.environ.get("RIDGE_STRICT", "") not in ("", "0")


class expecting:
    """`with log.expecting(KeyError): ...`: a test that means Ridge to catch such an error and carry on."""

    def __init__(self, *kinds):
        self.kinds = kinds or STRICT_KINDS

    def __enter__(self):
        _EXPECTED.append(self.kinds)
        return self

    def __exit__(self, *exc):
        _EXPECTED.pop()
        return False


def said(e) -> bool:
    """Whether an error is Ridge telling the person something, in plain words, on purpose (0.105.21, Fen 261222: a
    "ValueError: Every species of the project is in this mix already" shown as an error): a ValueError, or one of
    Ridge Core's own kinds of it (ClearingError, CropError ...). Shown as its words alone; anything else is a fault
    in the code and keeps its kind and its traceback."""
    if type(e) is ValueError or getattr(type(e), "said", False):  # (0.105.23: and those marked so: SourceMissing)
        return True
    return isinstance(e, ValueError) and type(e).__module__.split(".")[-2:-1] == [__name__.split(".")[-2]]


def caught(error: BaseException, doing: str) -> None:
    """Record an error that was handled by carrying on. doing: what was being attempted,
    in plain words ("restoring the 3D view"). Under RIDGE_STRICT a programming error (STRICT_KINDS) is raised
    again, unless a test expects it."""
    if strict() and isinstance(error, STRICT_KINDS) and not any(isinstance(error, k) for ks in _EXPECTED for k in ks):
        raise error
    where = ""
    tb = traceback.extract_tb(error.__traceback__)
    if tb:
        where = f" ({tb[-1].filename.rsplit('/', 1)[-1]}:{tb[-1].lineno})"
        ours = [f for f in tb if "ridge" in f.filename.replace("\\", "/").lower()]
        if ours and ours[-1] is not tb[-1]:  # (and the last line of Ridge's own it went through)
            where = f" ({ours[-1].filename.rsplit('/', 1)[-1]}:{ours[-1].lineno} → {where[2:-1]})"
    note(f"While {doing}: {type(error).__name__}: {error}{where}", "WARNING")


def uncaught(kind, error, tb, package: str = "ridge") -> bool:
    """An error nothing caught, as the app's own hook hands it over (0.90.0, Fen 261217: "lets have ridge catch
    python errors too just in case"): when Ridge's own code is in its traceback, the whole traceback is written to
    the rolling diagnostics file and its last line noted for Copy diagnostics. Returns whether it was Ridge's."""
    try:
        frames = traceback.extract_tb(tb)
        if not any(package in f.filename.replace("\\", "/") for f in frames):
            return False
        text = "".join(traceback.format_exception(kind, error, tb))
        last = next((f for f in reversed(frames) if package in f.filename.replace("\\", "/")), frames[-1])
        note(f"Python error: {kind.__name__}: {error} ({last.filename.rsplit('/', 1)[-1]}:{last.lineno})", "ERROR")
        write_block("Python error", text)
        _errors.append(text)
        return True
    except Exception:  # noqa: BLE001 (never in the way: the app's own hook still shows it)
        return False


_errors: deque = deque(maxlen=5)  # the whole tracebacks of the last few, for Copy diagnostics


def errors() -> list[str]:
    """The last few uncaught errors' tracebacks, newest first."""
    return list(reversed(_errors))


def install_hook(package: str = "ridge"):
    """Put `uncaught` before the app's own sys.excepthook (which still shows the error as it did). Returns a
    function that puts the hook back as it was."""
    import sys

    before = sys.excepthook

    def hook(kind, error, tb):
        uncaught(kind, error, tb, package)
        before(kind, error, tb)

    hook.ridge_before = before
    sys.excepthook = hook

    def remove():
        if sys.excepthook is hook:
            sys.excepthook = before

    return remove


SLOW = 0.5  # seconds: a panel action slower than this is noted (Fen 261202: "it doesnt feel snappy")


@contextmanager
def timed(doing: str, slow: float = SLOW):
    """Note how long `doing` took when it took longer than slow seconds, so Copy diagnostics
    shows what was slow and where (a click on an eye, a list redrawn, the map drawn)."""
    t = time.perf_counter()
    try:
        yield
    finally:
        took = time.perf_counter() - t
        if took > slow:
            note(f"Slow: {doing} took {took:.1f} s")


def recent(limit: int = 50) -> list[str]:
    """The latest entries as text lines, oldest first (for Copy diagnostics)."""
    return [
        f"{time.strftime('%H:%M:%S', time.localtime(t))} {level}: {msg}" for t, level, msg in list(_recent)[-limit:]
    ]


def clear() -> None:
    _recent.clear()
