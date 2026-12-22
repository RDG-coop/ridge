"""The HUD readout's part of the session: the volumes and carbon of what is selected and of the project, in the
view's corner (0.28, Fen 261205).

The session's part that was `HostSession.ReadoutMixin` (moved in 0.105, the outside review of 0.102.0's R5: the
session composed of services); `session.readout` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class ReadoutService:
    """The HUD's readout (0.28, Fen 261205): volumes and carbon of what is selected and of the whole
    project, as lines both apps draw in the corner of the view."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    readout_on = False  # view settings (never in the IFC)
    readout_selected = True
    readout_project = True
    readout_level = "typical"  # which of Carbon Conscience's figures: low, typical, high

    READOUT_LOOK_S = 3.0  # how often everything it is made from is read again when nothing is known to have changed

    def readout_lines(self, guid="") -> list:
        """What the readout says now. guid: the selected element ("" none). Worked out again only
        when what it is made from changed (principle: nothing done again unless it has to be).

        Two checks (review 261205: the full one alone took 60 ms a look on Site B with no
        hardscape at all, twice a second in Blender). The quick one is counters: this session's edits
        and the model's property writes (IfcOpenShell's API tells of those, Bonsai's included). While
        they stand still, everything is read again only every READOUT_LOOK_S seconds, for a change
        that went round both (geometry edited by another tool)."""
        from . import pset_cache

        if self.project is None:
            return []
        model = self.project.model
        se = self.session
        quick = (guid, self.readout_selected, self.readout_project, self.readout_level, id(model), se.sid,
                 se.compare_to, self.sections_off, se.edit_count, pset_cache.writes(model))  # fmt: skip
        now = time.monotonic()
        kept = getattr(self, "_readout_lines", None)
        if kept is not None and kept[0] == quick and now - kept[1] < self.READOUT_LOOK_S:
            return list(kept[3])
        key = (quick[:8], self._readout_stamp(), self._readout_grading())
        if kept is None or kept[2] != key:
            kept = (quick, now, key, self._readout_work(guid))
        self._readout_lines = kept = (quick, now, key, kept[3])
        return list(kept[3])

    # The panel's sections switched off in this app (their keys in panel.SHOW_SWITCHES): each app tells its
    # session (0.37, Fen 261208: "Kill switch, should totally turn it off, so it wouldnt appear in the hud
    # numbers"). A view setting, each app's own: never in the IFC.
    sections_off: frozenset = frozenset()

    def set_sections_off(self, keys) -> None:
        self.sections_off = frozenset(keys or ())

    def section_off(self, key) -> bool:
        return key in self.sections_off

    def _readout_fault(self, error, doing) -> None:
        """An error in the readout, noted once (it is looked at twice a second: the same fault each
        time would push everything else out of Copy diagnostics)."""
        said = f"{doing}: {type(error).__name__}: {error}"
        if getattr(self, "_readout_said", None) != said:
            self._readout_said = said
            log.caught(error, doing)

    def _readout_grading(self):
        """What the grading's volumes depend on (as compare.volumes keeps them)."""
        from . import compare

        try:
            fin, ref, diff = compare.differing(self.project, self.session.sid, self.session.compare_to)
            return tuple(sorted((k, fin[k].id(), ref[k].id()) for k in diff))
        except Exception as e:
            self._readout_fault(e, "the readout's grading")
            return None

    readout_text_size = 12.0  # points (0.29, Fen 261205: "so I can play with it")
    readout_background = (0.08, 0.08, 0.08)  # the HUD's background colour
    readout_opacity = 0.72  # and how solid it is (0 clear to 1)
    readout_notes: tuple = ()  # what the table leaves out (said under the HUD's settings, not in the view)

    def _readout_work(self, guid) -> list:
        """The HUD's table (0.29, Fen 261205): its heading row, then a row an assembly, Grading, Total.
        Each row a list of cells (strings)."""
        from . import carbon

        p = self.project
        columns = tuple(c for c, on in (("selected", self.readout_selected), ("project", self.readout_project)) if on)
        if not columns:
            self.readout_notes = ()
            return []
        grading, fault = None, ""
        off = self.sections_off
        if self.readout_project and "operations" not in off:
            try:
                from . import compare

                vols = compare.volumes(p, self.session.sid, self.session.compare_to, self.session.compare_grid())
                grading = (float(vols["cut"]), float(vols["fill"]))
            except Exception as e:
                # The materials are still said, and so is this (review 261205: a project with no terrain
                # gives zero volumes without an error, so an error here is a real fault)
                self._readout_fault(e, "the readout's grading volumes")
                fault = "Grading could not be worked out (Advanced, Copy diagnostics says why)"
        rows = carbon.by_assembly(p, self.session.sid, leave_out=off)
        t = carbon.table(p, rows, guid if self.readout_selected else "", self.readout_level, grading, columns)
        from . import panel

        counted = ("operations", "hardscape", "planting", "planting_areas")
        left = [sec.title for sec in panel.SECTIONS if sec.key in off and sec.key in counted]
        said = [f"Not counted (switched off): {', '.join(left)}"] if left else []
        self.readout_notes = tuple(t["notes"] + ([fault] if fault else []) + said)
        soil = []
        if "project" in columns and "planting_areas" not in off:  # 0.33: soil carbon, long term (Soils › Soil
            # carbon), the whole state's; it is worked out from the Planting Areas' covers
            try:
                soil = self.session.soilcarbon.soil_carbon_readout()
            except Exception as e:  # (said in diagnostics; the rest of the table stands)
                self._readout_fault(e, "the readout's soil carbon")
        if not t["rows"] and not soil:
            return [["Nothing built of layers yet, and no grading"]] if not fault else [[fault]]
        rows = [t["header"], *t["rows"]]
        if fault:
            rows.insert(-1, ["Grading", *(["?"] * (len(t["header"]) - 1))])
        if soil:
            rows.append([soil[0], *([""] * (len(t["header"]) - 2)), soil[1]])
        return rows

    def _readout_stamp(self):
        """Something that changes when hardscape, Planting Areas, assemblies or plants' ground do."""
        from . import assemblies, hardscape, plantareas

        p = self.project
        hs = tuple((el.id(), repr(hardscape.params(el)), repr(assemblies.layers_of(p, el)))
                   for el in hardscape.elements(p, self.session.sid))  # fmt: skip
        pa = tuple((el.id(), getattr(assemblies.of(el), "GlobalId", None), round(plantareas.outline(el).area, 2))
                   for el in plantareas.elements(p, self.session.sid))  # fmt: skip
        rings = tuple((q["assembly"], round(q["area"], 1)) for q in assemblies.ground_quantities(p, self.session.sid))
        own = (cached_pset(p.ifc_project, "Ridge_Project") or {}).get("CarbonFactors")
        from . import soilcarbon, soils  # (0.33: soil carbon's switch, the areas' covers, the units' covers)

        soil = (repr(soilcarbon.settings(p)),
                tuple((el.id(), soilcarbon.area_cover(el), soilcarbon.area_existing(el))
                      for el in plantareas.elements(p, self.session.sid)),
                tuple(repr(soilcarbon.existing_cover(u)) for u in soils.units(p)))  # fmt: skip
        return hs, pa, rings, own, soil
