"""Undo and Redo of what Ridge changes in the IFC (0.53; Fen 261212: "what would it take to join with Blender's
undo? That would definitely be my preference if it can be made safe and stable").

IfcOpenShell can record every change to a model and step back and forward through the record exactly (it is what
Bonsai's own Undo stands on). Ridge keeps that recording ALWAYS ON while a project is open, so no change can be
missed, and cuts it into **steps**: `mark(label)` closes what has changed since the last mark as one named step.
The apps mark at the end of each action (Blender: every operator and every panel field, `ridge_blender/undo.py`;
QGIS: when the panel comes to rest). Each step has a key. Blender keeps the current key in its scene, so its own
Undo brings back the key of the step to return to, and `go_to(key)` steps the IFC there; QGIS has arrows that call
`undo` and `redo`.

Rules:
- Nothing here draws. After a step back or forward the session lets go of what it remembered about the model
  (`HostSession.after_history`) and the app draws again.
- What Ridge writes outside the IFC is not undone: a saved file, a DXF, the office library.
- A model replaced (a merge at Save brought in someone else's changes; Get their changes) starts a new history:
  the old steps were of another model.
- The tidy-up at Save changes the model too. It is folded into the step before it (`absorb`), so it is undone
  with that step and never a step of its own.
"""

from __future__ import annotations

import secrets

from . import log

LIMIT = 30  # steps kept (as Blender keeps 32 of its own)


def _begin(m) -> None:
    type(m).begin_transaction(m)


def _end(m) -> None:
    type(m).end_transaction(m)


def _guard(m) -> None:
    """IfcOpenShell's own functions sometimes record for themselves: `api.alignment` begins a transaction to make
    temporary entities and discards it. The model keeps ONE transaction, so that threw away everything Ridge had
    recorded since its last step, and left recording off (a Refresh with an Alignment in it could not be undone).
    On a model Ridge records, a transaction begun while one is open is kept apart: discarded, it is rolled back
    alone and Ridge's goes on; ended, what it recorded joins Ridge's."""
    if getattr(m, "_ridge_guarded", False):
        return
    stack: list = []
    cls = type(m)

    def begin_transaction():
        if m.transaction is not None:
            stack.append(m.transaction)
        cls.begin_transaction(m)

    def discard_transaction():
        if m.transaction is not None:
            m.transaction.rollback()
        m.transaction = stack.pop() if stack else None

    def end_transaction():
        if stack:
            inner, m.transaction = m.transaction, stack.pop()
            if inner is not None:
                m.transaction.operations.extend(inner.operations)
            return
        cls.end_transaction(m)

    m.begin_transaction, m.discard_transaction, m.end_transaction = (
        begin_transaction,
        discard_transaction,
        end_transaction,
    )
    m._ridge_guarded = True


class History:
    def __init__(self, project, on: bool = True):
        self.project = project
        self.steps: list = []  # done: [key, label, how many of the model's transactions]
        self.undone: list = []  # stepped back from, most recent last
        self.start = ""  # the key of the model before the first step kept
        self.hint = ""  # what the change now being made is called, when something has said
        self._model = None
        # (0.105.15, Fen 261222, a project opened through Bonsai: Tab gave "Trying to override existing transaction,
        # possible IFC undo data loss": the model is Bonsai's there, and Bonsai records it itself, a transaction an
        # operator. Ridge's recording left open on it stopped every one of Bonsai's. Off: the model is not touched.)
        self.on = bool(on)
        self._attach()

    # ---- the model's own recording

    def _attach(self) -> bool:
        """Recording on this project's model. A model not seen before (the first, or one that replaced it) starts
        a new history. Returns whether it is a new one."""
        m = self.project.model if self.project is not None else None
        if m is None:
            return False
        new = m is not self._model
        if not self.on:  # (someone else's to record: nothing of it is set or emptied)
            self._model = m
            return new
        if new:
            self._model = m
            self.steps, self.undone, self.start = [], [], _key()
            m.set_history_size(1_000_000)  # (kept to LIMIT steps here: a step may be several transactions)
            m.history, m.future, m.transaction = [], [], None
            _guard(m)
        if m.transaction is None and self.on:
            _begin(m)
        return new

    def _open_changes(self) -> int:
        t = self._model.transaction if self._model is not None else None
        return len(t.operations) if t is not None else 0

    def _close(self) -> bool:
        """End the open recording: kept as one of the model's transactions when it holds anything."""
        m = self._model
        if m.transaction is None:
            return False
        if not m.transaction.operations:
            m.transaction = None
            return False
        future = m.future
        _end(m)
        m.future = future  # (the model empties it; whether Redo is still possible is decided in mark)
        return True

    # ---- steps

    @property
    def key(self) -> str:
        return self.steps[-1][0] if self.steps else self.start

    def changed(self) -> bool:
        """Something has changed since the last mark."""
        self._attach()
        return self._open_changes() > 0

    def mark(self, label: str = "") -> str | None:
        """What changed since the last mark becomes one step. Returns its key, or None (nothing changed)."""
        if not self.on or self.project is None or self.project.model is None:
            return None
        self._attach()
        if not self._close():
            _begin(self._model)
            self.hint = ""
            return None
        m = self._model
        m.future = []
        self.undone = []
        self.steps.append([_key(), label or self.hint or "Change", 1])
        self.hint = ""
        while len(self.steps) > LIMIT:  # the oldest step can no longer be stepped back from
            key, _label, n = self.steps.pop(0)
            del m.history[:n]
            self.start = key
        _begin(m)
        return self.key

    def absorb(self) -> bool:
        """What changed since the last mark is folded into the step before it (the tidy-up at Save: undone with
        that step, never a step of its own). With no step before it, it becomes part of where the history
        starts. Returns whether anything was folded in."""
        if not self.on or self.project is None or self.project.model is None:
            return False
        self._attach()
        if not self._close():
            _begin(self._model)
            return False
        m = self._model
        if self.steps and not self.undone:
            self.steps[-1][2] += 1
            m.future = []
        else:  # nothing to fold it into (or steps were stepped back from: they can no longer be redone)
            m.history, m.future = [], []
            self.steps, self.undone = [], []
        _begin(m)
        return True

    def can_undo(self) -> bool:
        changed = self.changed()  # (first: a model that replaced the one recorded starts a new history)
        return self.on and (bool(self.steps) or changed)

    def can_redo(self) -> bool:
        changed = self.changed()
        return self.on and bool(self.undone) and not changed

    def undo_label(self) -> str:
        return self.steps[-1][1] if self.steps else ""

    def redo_label(self) -> str:
        return self.undone[-1][1] if self.undone else ""

    def _step(self, back: bool) -> str:
        m = self._model
        m.transaction = None  # (nothing is recorded while the record itself is played)
        src, dst = (self.steps, self.undone) if back else (self.undone, self.steps)
        step = src.pop()
        try:
            for _ in range(step[2]):
                (m.undo if back else m.redo)()
        finally:
            dst.append(step)
            _begin(m)
            _forget(self.project)
        return step[1]

    def undo(self) -> str | None:
        """One step back. Returns the step's label, or None (nothing to step back from). A change not yet marked
        is a step of its own first."""
        if not self.on:
            return None
        self._attach()
        if self._open_changes():
            self.mark()
        if not self.steps:
            return None
        return self._step(True)

    def redo(self) -> str | None:
        if not self.on:
            return None
        self._attach()
        if self._open_changes() or not self.undone:
            return None  # (a change made since: what was stepped back from is gone)
        return self._step(False)

    def go_to(self, key: str) -> int | None:
        """Step back or forward until the model is as it was at this key. Returns how many steps were taken (0:
        already there), or None: the key is not in this history (older than what is kept, or of another model),
        and nothing was touched."""
        if not self.on or not key:
            return None
        self._attach()
        if self._open_changes():
            self.mark()
        if key == self.key:
            return 0
        done = [self.start] + [s[0] for s in self.steps]
        if key in done:
            n = len(done) - 1 - done.index(key)
            for _ in range(n):
                self._step(True)
            return n
        ahead = [s[0] for s in reversed(self.undone)]
        if key in ahead:
            n = ahead.index(key) + 1
            for _ in range(n):
                self._step(False)
            return n
        return None


def _key() -> str:
    return secrets.token_hex(6)


def _forget(project) -> None:
    """What the core remembers of the model, which has just been stepped back or forward under it."""
    from . import pset_cache
    from .terrain import forget_surfaces

    try:
        pset_cache.forget(project.model)
        forget_surfaces(project.model)
        project._cache.clear()
        project.op_info = {}
    except Exception as e:  # never silently
        log.caught(e, "history: letting go of what was remembered")
