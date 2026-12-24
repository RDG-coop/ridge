"""Dimensions and Leaders: the lists, each one's options, added, placed again and removed; worked out each time,
never stored (annotate.py). `session.annotations` in both apps (0.105.36).
"""

from __future__ import annotations


class AnnotateService:
    """Dimensions' and Leaders' part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    def marks(self, kind) -> list:
        """Every dimension or leader worked out in the state shown (each app draws their lines and text)."""
        from . import annotate

        return annotate.place(self.project, self.session.sid, kind) if self.project is not None else []

    def items(self, kind):
        from . import panel

        return panel.note_items(self.project, self.session.sid, kind)

    def options(self, guid):
        from . import panel

        return panel.note_options(self.project, self.session.sid, guid)

    def _points(self, pts, tol, n):
        from . import annotate

        pts = [(float(p[0]), float(p[1])) for p in pts]
        if len(pts) < n:
            raise ValueError("Click its first point and its second" if n == 2 else "Click where it points")
        return pts, [annotate.snap(self.project, self.session.sid, p, tol) for p in pts[: 2 if n == 2 else 1]]

    def add_dimension(self, pts, tol=None, name="") -> str:
        """A new dimension: its first point, its second, and (optional) a third the dimension line passes through.
        Each of the two points snaps to the design where it is within tol of a point of it. Returns its GlobalId."""
        from . import annotate

        pts, (a, b) = self._points(pts, tol, 2)
        values = {"a": a, "b": b}
        if len(pts) > 2:
            values["offset"] = annotate.offset_from((a["x"], a["y"]), (b["x"], b["y"]), pts[2])
        n = annotate.Note.create(self.project, annotate.DIMENSION,
                                 name or annotate.next_name(self.project, annotate.DIMENSION), **values)  # fmt: skip
        self.session.ifc_dirty = True
        return n.guid

    def add_leader(self, pts, tol=None, text="", name="") -> str:
        """A new leader: the point it points at (snapped as a dimension's are) and where its text goes."""
        from . import annotate

        pts, (a,) = self._points(pts, tol, 1)
        size = annotate.default_size(self.project)
        end = pts[1] if len(pts) > 1 else (a["x"] + 4.0 * size, a["y"] + 4.0 * size)
        n = annotate.Note.create(self.project, annotate.LEADER,
                                 name or annotate.next_name(self.project, annotate.LEADER), a=a,
                                 dx=end[0] - a["x"], dy=end[1] - a["y"], text=text or "")  # fmt: skip
        self.session.ifc_dirty = True
        return n.guid

    def place_again(self, guid, pts, tol=None) -> None:
        """Its points clicked again (its other settings kept)."""
        from . import annotate

        n = annotate.Note.get(self.project, guid)
        if n.kind == annotate.DIMENSION:
            pts, (a, b) = self._points(pts, tol, 2)
            values = {"a": a, "b": b}
            if len(pts) > 2:
                values["offset"] = annotate.offset_from((a["x"], a["y"]), (b["x"], b["y"]), pts[2], n.params["style"])
            n.set(**values)
        else:
            pts, (a,) = self._points(pts, tol, 1)
            values = {"a": a}
            if len(pts) > 1:
                values.update(dx=pts[1][0] - a["x"], dy=pts[1][1] - a["y"])
            n.set(**values)
        self.session.ifc_dirty = True

    def reshape(self, guid, was, now, tol=None) -> bool:
        """Its line moved by hand in the view (0.105.45; `annotate.reshaped`): was, now: its handle as drawn and as
        it is. Returns whether anything changed."""
        from . import annotate

        n = annotate.Note.get(self.project, guid)
        values = annotate.reshaped(self.project, self.session.sid, n, was, now, tol)
        if not values:
            return False
        n.set(**values)
        self.session.ifc_dirty = True
        return True

    KEYS = {"DimStyle": "style", "DimOffset": "offset", "DimUnits": "units", "DimDecimals": "decimals",
            "NoteSize": "size", "DimEnds": "ends", "LeaderEnds": "ends", "DimText": "text",
            "LeaderText": "text"}  # fmt: skip

    def set_option(self, guid, key, value) -> None:
        from . import annotate

        n = annotate.Note.get(self.project, guid)
        if key == "DimStyle":  # (the line stays on the side it was: the offset keeps its sign and size)
            n.set(style=value)
        elif key in ("DimText", "LeaderText"):
            n.set(text=str(value or ""))
        elif key == "DimDecimals":
            n.set(decimals=int(value))
        elif key in self.KEYS:
            n.set(**{self.KEYS[key]: value})
        else:
            raise KeyError(key)
        self.session.ifc_dirty = True

    def action(self, guid, action) -> str:
        """Make free: its snapped points left where they are now, following nothing."""
        from . import annotate

        if action != "note_free":
            raise KeyError(action)
        n = annotate.Note.get(self.project, guid)
        prm = n.params
        keys = [k for k in ("a", "b") if k in prm and prm[k]["tied"] != annotate.FREE]
        if not keys:
            return "Its points are free already"
        n.set(**{k: annotate.freed(self.project, prm[k], self.session.sid) for k in keys})
        self.session.ifc_dirty = True
        return "Made free: it stays where it is now"

    def rename(self, guid, name) -> bool:
        from . import annotate

        ok = annotate.Note.get(self.project, guid).rename(name)
        self.session.ifc_dirty = self.session.ifc_dirty or ok
        return ok

    def remove(self, guid) -> None:
        from . import annotate

        annotate.Note.get(self.project, guid).remove()
        self.session.ifc_dirty = True
