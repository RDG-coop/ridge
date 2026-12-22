"""A wind study run in QGIS's background (0.103.0, Fen 261220: "I imagine it being something that would be run
overnight"): prepared on the main thread (it reads the project), OpenFOAM run as a QGIS task (it reads nothing of the
project: QGIS stays usable, the task in QGIS's task bar with its progress), finished on the main thread (its results
read back and drawn). One study at a time; run it again while it runs to stop it."""

from __future__ import annotations

from qgis.core import QgsApplication, QgsTask

from .ridge_core import log as ridge_log

RUN: dict = {}  # {"study", "task", "stop"}


def running() -> str:
    t = RUN.get("task")
    try:
        return RUN.get("study", "") if t is not None and t.status() in (QgsTask.Queued, QgsTask.Running) else ""
    except RuntimeError:  # (the task gone)
        return ""


def start(dock, ident) -> str:
    s = dock.session
    if running():
        if running() == ident:
            RUN["stop"] = True
            return "Stopping the wind study (its finished directions are kept)"
        return "Another wind study is running: one at a time"
    plan = s.wind.prepare(ident)
    RUN.clear()
    RUN.update(study=ident, stop=False)

    def body(task):
        from .ridge_core import windstudy

        def progress(f, what):
            s.wind.running[ident] = f"{what} ({100 * float(f):.0f}%)"
            task.setProgress(100.0 * float(f))

        windstudy.run_cases(plan, progress, cancel=lambda: RUN.get("stop", False) or task.isCanceled())
        return True

    def finished(exception, result=None):
        try:
            if exception is not None:
                s.wind.running.pop(ident, None)
                ridge_log.note(f"The wind study stopped: {exception}", "WARNING")
                dock.result("WARNING", f"The wind study stopped: {exception}")
            else:
                said = s.wind.finish(plan)
                s.load_wind()
                dock.result("INFO", f"Wind study done: {said}")
            lst = dock.lists.get("wind_studies")
            if lst is not None:
                lst.refresh()
        except Exception as e:  # never silently
            ridge_log.caught(e, "finishing the wind study")
            dock._report(e)

    task = QgsTask.fromFunction("Ridge: wind study", body, on_finished=finished)
    RUN["task"] = task
    s.wind.running[ident] = "starting"
    QgsApplication.taskManager().addTask(task)
    n = len(plan.todo)
    return f"Wind study running: {n} direction{'s' if n != 1 else ''} to run in the background" if n else (
        "Wind study: every direction was run already; its results read again")  # fmt: skip
