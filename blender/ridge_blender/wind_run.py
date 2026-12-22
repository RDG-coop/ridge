"""A wind study run in Blender's background (0.103.0, Fen 261220: "I imagine it being something that would be run
overnight"): the study prepared on the main thread (it reads the project), OpenFOAM run in a thread (it reads nothing
of the project: Blender stays usable), a timer saying how it goes in the study's options and finishing it on the main
thread (its results read back and drawn). One study at a time; Stop by running it again while it runs."""

from __future__ import annotations

import threading

import bpy

from .ridge_core import log as ridge_log
from .session import SESSION

RUN: dict = {}  # {"study", "plan", "thread", "error", "stop", "said"}


def running() -> str:
    """The study running now ("" none)."""
    t = RUN.get("thread")
    return RUN.get("study", "") if t is not None and t.is_alive() else ""


def start(ident) -> str:
    """Start the study (or stop it, when it is the one running). Returns what to say."""
    if running():
        if running() == ident:
            RUN["stop"] = True
            return "Stopping the wind study (its finished directions are kept)"
        return "Another wind study is running: one at a time"
    plan = SESSION.wind.prepare(ident)
    RUN.clear()
    RUN.update(study=ident, plan=plan, error=None, stop=False, said="")

    def progress(f, what):
        SESSION.wind.running[ident] = f"{what} ({100 * float(f):.0f}%)"

    def work():
        from .ridge_core import windstudy

        try:
            windstudy.run_cases(plan, progress, cancel=lambda: RUN.get("stop", False))
        except Exception as e:  # (said by the timer, on the main thread)
            RUN["error"] = e

    t = threading.Thread(target=work, name="Ridge wind study", daemon=True)
    RUN["thread"] = t
    SESSION.wind.running[ident] = "starting"
    t.start()
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=1.0, persistent=True)
    n = len(plan.todo)
    return f"Wind study running: {n} direction{'s' if n != 1 else ''} to run in the background" if n else (
        "Wind study: every direction was run already; its results read again")  # fmt: skip


def _tick():
    from . import lists, wind_view

    t = RUN.get("thread")
    ident = RUN.get("study", "")
    if t is not None and t.is_alive():
        try:
            lists.sync_options("wind_studies")
        except Exception as e:  # (a panel not drawn now: said in the log only)
            ridge_log.caught(e, "the wind study's progress in its options")
        return 2.0
    if t is None:
        return None
    RUN["thread"] = None
    err = RUN.get("error")
    try:
        if err is not None:
            SESSION.wind.running.pop(ident, None)
            ridge_log.note(f"The wind study stopped: {err}", "WARNING")
            from .ops import _remember_result

            _remember_result("WARNING", f"The wind study stopped: {err}")
        else:
            said = SESSION.wind.finish(RUN["plan"])
            from .ops import _remember_result

            _remember_result("INFO", f"Wind study done: {said}")
            wind_view.build(SESSION)
        lists.sync_list("wind_studies")
        lists.sync_options("wind_studies")
    except Exception as e:  # never silently
        ridge_log.caught(e, "finishing the wind study")
    return None
