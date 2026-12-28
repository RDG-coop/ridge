"""Contours: major and minor shown, their intervals and labels, beyond the property or not; another terrain's contours
over this one; New Contours, those that changed between two terrains (contours.py, newcontours.py, baseline.py).

The session's part that was `HostSession.ContourMixin` (moved in 0.105.8, the outside review of 0.102.0's R5: the
session composed of services); `session.contours` in both apps.
"""

from __future__ import annotations


class ContourService:
    """Contours' part of the session: view settings each app keeps, outliving a project. QGIS draws its overlay from
    the contour files it shows (contour_compare: its session's own contours_overlay_segments)."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # Contour labels (0.18.8, Fen 261201): the major (every 5') and the minor (the others) on or off
    contour_labels_major = False  # (0.36, Fen 261208: contour labels off until asked for)
    contour_labels_minor = False
    MAJOR_EVERY = 5.0  # (feet or metres: the project's unit)

    # 0.29 (Fen 261205: "a checkbox and then an input to select what frequency (ie. 5', 10' etc)")
    contour_labels_major_every = 5.0
    contour_labels_minor_every = 1.0
    CONTOUR_LABEL_EVERY = (1.0, 2.0, 5.0, 10.0, 25.0, 50.0)  # the choices, project units

    def set_contour_labels(self, major=None, minor=None, major_every=None, minor_every=None) -> None:
        if major is not None:
            self.contour_labels_major = bool(major)
        if minor is not None:
            self.contour_labels_minor = bool(minor)
        for name, every in (("major", major_every), ("minor", minor_every)):
            if every is not None:
                if float(every) <= 0:
                    raise ValueError("A contour label interval is above 0")
                setattr(self, f"contour_labels_{name}_every", float(every))

    # 0.31 (Fen 261205: "show major contours as a check box, then next to it an input for the feet, then an icon
    # to toggle labels for major, and an icon toggle showing contours outside property boundary. Same for minor"):
    # each row shown or not, its interval (the minor's is the contours' own interval, kept by each app; the
    # major's, contour_labels_major_every), labelled or not, and shown beyond the property or not
    contours_major = True
    contours_minor = True
    contours_major_outside = True
    contours_minor_outside = True

    def set_contours(self, which, shown=None, every=None, labels=None, outside=None) -> None:
        """One contour row (which: "major" or "minor"): its switches and, for the major, its interval."""
        if which not in ("major", "minor"):
            raise KeyError(which)
        if shown is not None:
            setattr(self, f"contours_{which}", bool(shown))
        if outside is not None:
            setattr(self, f"contours_{which}_outside", bool(outside))
        if labels is not None:
            setattr(self, f"contour_labels_{which}", bool(labels))
        if every is not None:
            if float(every) <= 0:
                raise ValueError("A contour interval is above 0")
            setattr(self, f"contour_labels_{which}_every", float(every))

    def contour_label_wanted(self, elevation) -> bool:
        """Is a contour at this elevation labeled? Major: a multiple of its interval (5 unless set);
        minor: a multiple of its own (every contour unless set) that is not a major one."""
        e = float(elevation)

        def on(every):
            return abs(e / every - round(e / every)) < 1e-6

        if on(self.contour_labels_major_every):
            return self.contour_labels_major or (self.contour_labels_minor and on(self.contour_labels_minor_every))
        return self.contour_labels_minor and on(self.contour_labels_minor_every)

    # Contours Overlay (0.18.8, Fen 261201): another terrain's contours over this one, plain black
    contours_overlay = ""  # a compare id ("start:<phase>" or "<phase>"), "": none

    def set_contours_overlay(self, which) -> None:
        from . import compare

        which = str(which or "")
        if which and which not in {i for i, _ in compare.choices(self.project, self.session.sid)}:
            raise ValueError("That terrain isn't in this project")
        self.contours_overlay = which

    def contours_overlay_choices(self):
        from . import compare

        return [("", "None"), *compare.choices(self.project, self.session.sid)]

    def contours_overlay_segments(self, interval=1.0):
        """(segments, levels) of the overlay terrain (where it differs from the one shown)."""
        import numpy as np

        from . import newcontours

        if self.project is None or not self.contours_overlay:
            return np.zeros((0, 2, 3)), np.zeros(0)
        return newcontours.overlay(
            self.project, self.session.sid, self.contours_overlay, self.session.compare_grid(), interval
        )

    # New Contours (0.18.6, Fen 261130): the contours that changed between two terrains
    new_contours_on = False
    new_contours_start = ""  # "": the cut and fill's default (the Existing phase's ending terrain)
    new_contours_end = ""  # "": this phase's ending terrain
    new_contours_variance = 1.0  # inches (cm in a metric project)
    new_contours_moved = 0.0  # feet (m in a metric project): how far a contour moved to count (0.18.7; 0.64.0: off)

    def new_contours_terrains(self, sid=None) -> tuple[str, str]:
        from . import compare, phases

        sid = self.session.sid if sid is None else sid
        start = compare.resolve(self.project, sid, self.new_contours_start)
        end = self.new_contours_end
        ids = {i for i, _ in compare.choices(self.project, sid)}
        if end not in ids:
            end = phases.phase_of_state(self.project, sid)
        return start, end

    def baseline_contours(self) -> str:
        """The Baseline contours chosen (0.88.0; ridge_core.baseline): "" or "tin:<GlobalId>"."""
        from . import baseline

        return baseline.get(self.project)

    def baseline_choices(self) -> tuple:
        from . import baseline

        return baseline.choices(self.project)

    def set_new_contours(self, on=None, start=None, end=None, variance=None, moved=None, baseline=None) -> None:
        if baseline is not None:
            from . import baseline as _baseline

            if str(baseline or "") != _baseline.get(self.project):
                _baseline.choose(self.project, str(baseline or ""))
                self.session.ifc_dirty = True
        if on is not None:
            self.new_contours_on = bool(on)
        if start is not None:
            self.new_contours_start = str(start)
        if end is not None:
            self.new_contours_end = str(end)
        if variance is not None:
            if float(variance) < 0:
                raise ValueError("The variance can't be below 0")
            self.new_contours_variance = float(variance)
        if moved is not None:
            if float(moved) < 0:
                raise ValueError("How far a contour moved can't be below 0")
            self.new_contours_moved = float(moved)

    def new_contours(self, sid=None):
        """(segments (n, 2, 3) local, levels): the end terrain's 1 ft (or 1 m … the finest
        contour) contours where the ground moved more than the variance; none while off."""
        import numpy as np

        from . import newcontours

        if self.project is None or not self.new_contours_on:
            return np.zeros((0, 2, 3)), np.zeros(0)
        sid = self.session.sid if sid is None else sid
        start, end = self.new_contours_terrains(sid=sid)
        unit = 0.01 if self.project.length_unit.is_metric else 0.0254  # (cm or inches)
        m = self.project.length_unit.metres
        variance = self.new_contours_variance * unit / m
        moved = self.new_contours_moved * (1.0 if self.project.length_unit.is_metric else 0.3048) / m
        return newcontours.changed(
            self.project, sid, start, end, self.session.compare_grid(), 1.0, variance, moved
        )
