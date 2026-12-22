"""Blender's own progress display for long Ridge work: the percentage in the mouse cursor
(window_manager.progress_begin / progress_update) and the step in words, with the same
percentage, in the status bar (workspace.status_text_set). The QGIS panel shows the same
texts from the same Ridge Core reporting (ridge_core.progress)."""

from __future__ import annotations

import time

import bpy

from .ridge_core import log as ridge_log


class StatusProgress:
    """with StatusProgress(ctx, "Refreshing") as progress: work(progress=progress)"""

    REDRAW_EVERY = 0.3  # seconds between status bar redraws while Blender is busy

    def __init__(self, ctx, title: str):
        self.ctx, self.title = ctx, title
        self.wm = getattr(ctx, "window_manager", None)
        self._drawn = 0.0
        self.last = (0.0, title)

    def __enter__(self):
        if self.wm is not None:
            try:
                self.wm.progress_begin(0, 100)
            except Exception:
                self.wm = None
        self(0, self.title)
        return self

    def __call__(self, pct, text=None):
        from .ridge_core.progress import label

        self.last = (float(pct), text or self.last[1])
        if self.wm is not None:
            self.wm.progress_update(int(pct))
        ws = getattr(self.ctx, "workspace", None)
        if ws is not None:
            try:
                ws.status_text_set(f"Ridge: {label(*self.last)}")
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "progress_ui.__call__")
        now = time.monotonic()
        if not bpy.app.background and now - self._drawn > self.REDRAW_EVERY:
            self._drawn = now
            try:  # let the status bar show the new text while Blender is busy
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "progress_ui.__call__")

    def __exit__(self, *exc):
        if self.wm is not None:
            self.wm.progress_end()
        ws = getattr(self.ctx, "workspace", None)
        if ws is not None:
            try:
                ws.status_text_set(None)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "progress_ui.__exit__")
        return False
