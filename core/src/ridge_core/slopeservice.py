"""Slope Analysis: the terrain coloured by slope classes, the classes and their breaks kept in the IFC (slope.py).

The session's part that was `HostSession.SlopeMixin` (moved in 0.105.8, the outside review of 0.102.0's R5: the
session composed of services); `session.slope` in both apps.
"""

from __future__ import annotations


class SlopeService:
    """Slope Analysis' part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # Slope Analysis (0.18.7, Fen 261201): the terrain coloured by slope classes (kept in the IFC)
    slope_on = False

    def set_slope(self, on) -> None:
        self.slope_on = bool(on)

    def slope_hidden(self) -> set:
        """The slope classes hidden (their eye: Fen 261201), by index."""
        out = set()
        for k in self.session.view_hidden():
            if k.startswith("slope_breaks:"):
                try:
                    out.add(int(k.split(":", 1)[1]))
                except ValueError:
                    pass
        return out

    def _slope_keep_hidden(self, before) -> None:
        """After the classes changed (added, removed, re-sorted), the same classes stay hidden."""
        from . import slope

        gone = {before[i][0] for i in self.slope_hidden() if i < len(before)}
        after = slope.breaks(self.project)
        for i in range(max(len(before), len(after)) + 1):
            self.session.set_item_hidden("slope_breaks", str(i), i < len(after) and after[i][0] in gone)

    def slope_items(self):
        from . import panel

        hidden = self.slope_hidden()
        out = panel.slope_items(self.project)
        for it in out:
            it.shown = int(it.id) not in hidden
        return out

    def slope_options(self, i):
        from . import panel

        return panel.slope_options(self.project, i)

    def set_slope_break(self, i, key, value) -> str:
        """A class's upper break or its color. Returns its index after the classes are sorted."""
        from . import slope

        b = slope.breaks(self.project)
        i = int(i)
        if not 0 <= i < len(b):
            raise ValueError("That slope class is no longer there")
        u, c = b[i]
        if key == "upper":
            if u is None:
                raise ValueError("The steepest class has no upper break")
            u = float(value)
        else:
            c = str(value)
        before = list(b)
        b[i] = (u, c)
        slope.set_breaks(self.project, b)
        self._slope_keep_hidden(before)
        self.session.ifc_dirty = True
        nb = slope.breaks(self.project)
        return str(next((k for k, x in enumerate(nb) if x == (u, slope._check_colour(c))), i))

    def add_slope_break(self) -> str:
        """A class more: halfway up the steepest closed class's break and the one before it, or 1%."""
        from . import slope

        b = slope.breaks(self.project)
        ups = [u for u, _c in b if u is not None]
        new = (ups[-1] * 1.5) if ups else 1.0
        while new in ups:
            new += 1.0
        slope.set_breaks(self.project, [*b, (new, "#808080")])
        self._slope_keep_hidden(b)
        self.session.ifc_dirty = True
        nb = slope.breaks(self.project)
        return str(next(k for k, x in enumerate(nb) if x[0] == new))

    def remove_slope_break(self, i) -> None:
        from . import slope

        b = slope.breaks(self.project)
        i = int(i)
        if b[i][0] is None:
            if len(b) < 2:
                raise ValueError("Slope Analysis needs a class")
            # the steepest goes: the one below it becomes open-ended
            b = [*b[: i - 1], (None, b[i - 1][1])]
        else:
            b = [x for k, x in enumerate(b) if k != i]
        before = slope.breaks(self.project)
        slope.set_breaks(self.project, b)
        self._slope_keep_hidden(before)
        self.session.ifc_dirty = True
