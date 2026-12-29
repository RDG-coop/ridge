"""Running long work as QGIS background tasks, with progress, for the Ridge panel.

Widgets are touched only on the main thread: workers report progress through
QgsTask, and results are handled in the task's finished callback.
"""

from __future__ import annotations

import traceback

from qgis.core import Qgis, QgsApplication, QgsTask
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import QApplication, QMessageBox


class TasksMixin:
    """Runs long work as background tasks for the panel (mixed into RidgeDock)."""

    def _busy(self, fn, *args, success=None):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            out = fn(*args)
            if success:
                msg = success(out) if callable(success) else success
                self.log(msg)
                self.result("INFO", msg)
            return out
        except Exception as e:
            from .ridge_core.merge import MergeConflict

            if isinstance(e, MergeConflict):
                self._conflict(e)
            else:
                self._report(e)
        finally:
            QApplication.restoreOverrideCursor()
            self.refresh_ui()

    def _run(self, title, worker, done=None, success=None):
        """Run worker(progress) as a QGIS background task; then done(result) on the main thread.

        The panel is locked while the task runs. Without an event loop (tests,
        or if tasks are unavailable) the worker simply runs inline."""
        if getattr(self, "_busy_now", False):
            self.log(f"{title} ignored: Ridge is still busy with the previous task")
            return None
        self._set_busy(True, title)

        def finished(exception, result=None):
            self._set_busy(False)
            if getattr(self, "_forget_after_task", False):  # QGIS's project was closed meanwhile
                self._forget_after_task = False
                QTimer.singleShot(0, self._project_cleared)
            if exception is not None:
                self._report(exception)
                self.refresh_ui()
                return
            try:
                out = done(result) if done else result
                if success:
                    msg = success(result) if callable(success) else success
                    self.log(msg)
                    self.result("INFO", msg)
                return out
            except Exception as e:
                self._report(e)
            finally:
                self.refresh_ui()
                s = getattr(self, "session", None)
                if (
                    s is not None
                    and getattr(s, "project", None) is not None
                    and getattr(getattr(s, "readout", None), "readout_on", False)
                    and hasattr(self, "show_readout")
                ):
                    self.show_readout()

        def body(task):
            def progress(pct, text=None):
                task.setProgress(max(0.0, min(100.0, pct)))
                if text:
                    self._last_progress_text = text

            return worker(progress)

        if not self.inline_tasks:
            task = QgsTask.fromFunction(title, body, on_finished=finished)
            task.progressChanged.connect(self._on_progress)
            self._task = task  # keep a reference
            QgsApplication.taskManager().addTask(task)
            return None
        try:
            result = worker(lambda *a: None)
        except Exception as e:
            return finished(e)
        return finished(None, result)

    _last_progress_text = ""

    inline_tasks = False

    def _on_progress(self, pct):
        """The bar and, beside it, what is happening with the percentage in words (macOS draws
        progress bars without their percentage text, so the label carries it too)."""
        from .ridge_core.progress import label

        self.progress.setValue(int(pct))
        self.progress_label.setText(label(pct, self._last_progress_text or self._task_title))

    _task_title = ""

    def _set_busy(self, busy, title=""):
        self._task_title, self._last_progress_text = title, ""
        self.progress.setVisible(busy)
        self.progress_label.setVisible(busy)
        self.progress.setRange(0, 100)  # always a real percentage, never the moving "busy" bar
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress_label.setText(title + "  0%" if busy else "")
        open_ = self.session is not None and self.session.project is not None
        for name in (
            "refresh_btn",
            "save_btn",
            "save_as_btn",
            "flatten_btn",
            "close_btn",
            "reload_btn",
            "phase_combo",
            "state_combo",
        ):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(not busy and open_)
        for name in ("new_btn", "open_btn", "hud_btn"):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(not busy)
        if busy:
            for name in ("undo_btn", "redo_btn"):
                w = getattr(self, name, None)
                if w is not None:
                    w.setEnabled(False)
        for k, b in getattr(self, "sections", {}).items():
            if k != "advanced":
                b.setEnabled(not busy and open_)
        if "advanced" in getattr(self, "sections", {}):  # Copy diagnostics even with no project (0.9.1)
            self.sections["advanced"].setEnabled(not busy)
        self.lay.parentWidget().setEnabled(True)
        self._busy_now = busy
        if busy:
            self.log(title + "…")
        elif hasattr(self, "_show_undo"):
            self._show_undo()

    def _report(self, e):
        from .ridge_core.merge import MergeConflict

        if isinstance(e, MergeConflict):
            self._conflict(e)
            return
        from .ridge_core import log as ridge_log

        if ridge_log.said(e):  # (0.105.21: Ridge telling the person something: its words alone, no traceback)
            self.result("WARNING", str(e))
            ridge_log.note(f"Said: {e}", "WARNING")
            QMessageBox(QMessageBox.Icon.Warning, "Ridge", str(e), parent=self).exec()
            return
        tb = "".join(traceback.format_exception(type(e), e, e.__traceback__))
        self.log(tb, Qgis.MessageLevel.Critical)
        self.result("ERROR", str(e))
        from .ridge_core import log as ridge_log

        ridge_log.note("Error shown: " + tb.strip().replace("\n", " | ")[-1500:], "ERROR")  # in Copy diagnostics
        box = QMessageBox(QMessageBox.Icon.Critical, "Ridge", f"{e.__class__.__name__}: {e}", parent=self)
        # Fen (0.9.0): the project had closed and Copy diagnostics was greyed out: the details are here
        box.setInformativeText("Show Details… has what went wrong: copy it to report it (also in Copy diagnostics).")
        box.setDetailedText(tb)
        box.exec()
