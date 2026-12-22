"""Soils: the soil units and test pits, their list and options, the survey brought in, and what the grading cuts
by horizon (soils.py).

The session's part that was `HostSession.SoilsMixin` (moved in 0.105.3, the outside review of 0.102.0's R5: the
session composed of services); `session.soils` in both apps. The soil in a section and in the rail preview stay hooks
of the session (`_section_extras`, `_rail_soil`).
"""

from __future__ import annotations

import numpy as np  # noqa: F401


class SoilService:
    """The soils' part of the session: its view settings outlive a project; what it worked out is let go with it."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    soil_crossings = False  # view settings (never in the IFC): the dotted lines where grading crosses a horizon
    soil_colour_cuts = False  # cuts coloured by the horizon they lie in
    # (0.36, Fen 261208: both off until asked for, like the contours' labels)
    soil_lines = False  # 0.31 (Fen 261205): the soil units' outlines and the test pits shown
    soil_labels = False  # 0.31: their names shown

    def set_soil_colour(self, name, colour) -> None:
        """A color of the Soils key (0.31): "#rrggbb", or None for Ridge's own. Kept in the project."""
        from . import soils

        soils.set_colour(self.project, name, colour)
        self.session.ifc_dirty = True

    soils_on = True  # 0.29 (Fen 261205): the whole of soils off at once: its cake, its labels, its linework

    def has_soils(self) -> bool:
        """Are there soils to draw and reckon with? Not while Soils is switched off (its checkbox)."""
        return self.soils_on and self.project_has_soils()

    def project_has_soils(self) -> bool:
        from . import soils

        return self.project is not None and bool(soils.ground(self.project))

    def soil_ground(self):
        """The soils to draw from (soils.ground), or None: none in the project, or Soils switched off."""
        from . import soils

        if self.project is None or not self.soils_on:
            return None
        return soils.ground(self.project) or None

    def _soil_serial(self) -> int:
        """A number that changes whenever the soils do (what was worked out from them is then stale)."""
        from . import soils

        return soils.ground(self.project).serial

    def soil_blend(self) -> float:
        """The width over which one soil unit turns into the next (project units)."""
        from . import soils

        return soils.blend_width(self.project)

    def set_soil_blend(self, value) -> None:
        from . import soils

        if abs(float(value) - soils.blend_width(self.project)) < 1e-9:
            return
        soils.set_blend_width(self.project, value)
        self.session.ifc_dirty = True

    def soil_items(self):
        from . import panel

        return panel.soil_items(self.project)

    def soil_options(self, guid):
        from . import panel

        if not guid or self.session._element(guid) is None:
            return None
        return panel.soil_options(self.project, guid)

    def bring_in_soils(self, path) -> str:
        """Read the soil survey over the site from a SSURGO geodatabase (QGIS: it needs GDAL).
        Returns what to say."""
        try:
            from .intake import ssurgo
        except ImportError as e:
            raise RuntimeError("The soil survey is brought in from QGIS (it reads the geodatabase)") from e
        out = ssurgo.bring_in(self.project, path)
        self.session.ifc_dirty = True
        again = f" (replacing the {out['replaced']} read before)" if out["replaced"] else ""
        return f"{out['units']} soil units brought in from {out['source']}{again}: {', '.join(out['names'][:4])}" + (
            " …" if out["units"] > 4 else ""
        )

    def add_test_pit(self, x, y, name=None) -> str:
        """A test pit at a place (local x, y), starting as the survey's column there (to correct).
        Returns its GlobalId."""
        import copy

        from . import soils

        here = soils.ground(self.project).column_at(x, y)
        n = len(soils.pits(self.project)) + 1
        col = copy.deepcopy(here) if here is not None else soils.Column("")
        if not col.horizons:
            col.horizons = [soils.Horizon("Topsoil", 0.0, 1.0 * soils._ft(self.project))]
        col.horizons = [soils.Horizon(h.label, h.top, h.bottom) for h in col.horizons][:6]
        el = soils.add_pit(self.project, name or f"TP-{n}", x, y, col)
        self.session.ifc_dirty = True
        return el.GlobalId

    def set_soil_option(self, guid, key, value) -> None:
        from . import panel, soils

        el = self.project.model.by_guid(guid)
        soils.set_pit(self.project, el, panel.pit_column_with(self.project, el, key, value))
        self.session.ifc_dirty = True

    def rename_soil(self, guid, name) -> bool:
        el = self.project.model.by_guid(guid)
        name = (name or "").strip()
        if not el.is_a("IfcBorehole") or not name or name == el.Name:
            return False
        el.Name = name
        self.project.forget("soils")
        self.session.ifc_dirty = True
        return True

    def remove_soil(self, guid) -> str:
        from . import soils

        el = self.project.model.by_guid(guid)
        name = el.Name
        soils.remove(self.project, el)
        self.session.ifc_dirty = True
        return f"“{name}” removed"

    def soil_report(self):
        """(the grading's cut by horizon, the hardscape's excavation by horizon): soils.CutReport
        each, worked out again only when the terrain, the hardscape or the soils changed."""
        from . import compare, hardscape, soils

        p, grid = self.project, self.session.compare_grid()
        vols = compare.volumes(p, self.session.sid, compare.default(p, self.session.sid), grid)
        hs = tuple((el.id(), repr(hardscape.params(el)), repr(hardscape.layers(p, el)))
                   for el in hardscape.elements(p, self.session.sid))  # fmt: skip
        key = (id(p.model), self.session.sid, id(vols), soils.ground(p).serial, hs)
        kept = getattr(self, "_soil_report", None)
        if kept is None or kept[0] != key:
            grading = soils.cut_report(p, self.session.sid, grid)
            dug = soils.hardscape_dug(p, self.session.sid, grid) if hs else []
            built = soils.cut_report(p, self.session.sid, grid, dug=dug) if dug else None
            kept = self._soil_report = (key, (grading, built))
        return kept[1]

    def soil_said(self) -> list:
        """The Soils caret's lines: the cut by horizon, the hardscape's, and what the cut reaches."""
        from .analysis import volume_units

        if not self.has_soils():
            return []
        conv, vol = volume_units(self.project)
        grading, built = self.soil_report()
        out = grading.said(conv, vol)
        if built is not None:
            out += built.said(conv, vol, what="dug for hardscape", nothing="")
        return out

    def soil_exposed_areas(self) -> list:
        from . import soils

        if not self.has_soils():
            return []
        return soils.exposed_areas(self.project, self.session.sid, self.session.compare_grid())

    def soil_crossing_lines(self) -> list:
        """Where the grading crosses the soils' horizons. Worked out again only when the grading, the soils
        or what they are compared with changed (0.37: it was worked out at every redraw of the ground, a
        checkbox elsewhere included)."""
        from . import soils

        if not self.has_soils():
            return []
        g = self.soil_ground()
        key = (
            id(self.project),
            self.session.sid,
            self.session.compare_to,
            getattr(g, "serial", None),
            self.session.readout._readout_grading(),
        )
        kept = getattr(self, "_crossings_kept", None)
        if kept is None or kept[0] != key or kept[1] is not self.project:
            found = soils.crossings(self.project, self.session.sid, self.session.compare_grid())
            kept = self._crossings_kept = (key, self.project, found)
        return list(kept[2])

    def surveyed_ground(self):
        """A sampler of the ground the soil's depths hang from (the terrain as surveyed)."""
        from . import compare

        return compare.sampler(
            self.project,
            self.session.sid,
            compare.default(self.project, self.session.sid),
            self.session.compare_grid(),
        )
