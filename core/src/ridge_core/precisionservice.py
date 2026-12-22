"""Terrain zones and Terrain Precision: the zones' tolerances, Draft and Exact and each zone's mesh, Graded ground,
the lidar points, hardscape's faces, the contour offset, the presets and the performance test (zones.py,
terrain_display.py, perftest.py).

The session's part that was `HostSession.PrecisionMixin` (moved in 0.105.9, the outside review of 0.102.0's R5: the
session composed of services); `session.precision` in both apps.
"""

from __future__ import annotations


class PrecisionService:
    """Terrain zones' and Terrain Precision's part of the session (precision_pending: a change waiting for
    Refresh)."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- terrain zones (both apps since 0.8.7: RDG asked for them in Blender too)

    def zone_settings(self) -> dict:
        """Tolerances and property buffer (project units)."""
        from . import zones

        zs = zones.get(self.project)
        return {"tolerances": dict(zs["tolerances"]), "buffer": zs["buffer"]}

    def set_zone_settings(self, tolerances=None, buffer=None):
        """Store tolerances and the property buffer; apply_zones() rebuilds with them."""
        from . import zones

        self.session.ifc_dirty = True
        zones.set_zones(self.project, tolerances=tolerances, buffer=buffer)

    def apply_zones(self, layer=None, progress=None, area_layer=None, clear_area=False) -> dict:
        """Use accuracy zones, with the property outline from `layer` (or the stored or likeliest one).
        Rebuilds existing terrain from the DEM; graded tiles and the design are kept. Raises
        zones.NoPropertyOutline with a clear message rather than silently tiling everything."""
        from . import zones

        self.session.ifc_dirty = True
        return zones.apply(self.project, layer, progress, area_layer=area_layer, clear_area=clear_area)

    def survey_accuracy(self, on: bool, progress=None) -> dict:
        """Everything at the project tolerance (on), or back to zones (off)."""
        from . import zones

        self.session.ifc_dirty = True
        return zones.survey_accuracy(self.project, on, progress)

    def zone_summary(self) -> str:
        """One line describing the terrain zones, read from the IFC."""
        from . import zones

        return zones.summary(self.project)

    # ---- Terrain Mode and Terrain Precision (Fen 0.9.0; ridge_core.terrain_display)

    def terrain_mode(self) -> str:
        from . import terrain_display

        return terrain_display.terrain_mode(self.project)

    def set_terrain_mode(self, mode: str) -> None:
        """Draft or Exact. The terrain is redrawn at the mode's precision (the app does that), and the
        graded terrain is worked out in it at the next Refresh (the status says so)."""
        from . import terrain_display

        if mode != self.terrain_mode():
            terrain_display.set_terrain_mode(self.project, mode)
            self.session.ifc_dirty = True
            self.precision_pending = True  # (0.79.0: graded and drawn in it at the next Refresh)

    # 0.85.0 (Fen 261217: "if we can add the options as pulldowns ... so that I can trial them side by side")

    def graded_ground(self) -> str:
        from . import terrain_display

        return terrain_display.graded_ground(self.project)

    def graded_ground_choices(self) -> tuple:
        from . import terrain_display

        return terrain_display.GRADED_GROUND

    def set_graded_ground(self, value: str) -> None:
        """How the graded ground is meshed in the end (ridge_core.finish): every phase is graded again with it at
        the next Refresh (terrain_display.grading_key)."""
        from . import terrain_display

        if value != self.graded_ground():
            terrain_display.set_graded_ground(self.project, value)
            self.session.ifc_dirty = True
            self.precision_pending = True

    def graded_tolerance(self) -> float:
        from . import terrain_display

        return terrain_display.graded_tolerance(self.project)

    def set_graded_tolerance(self, value: float) -> None:
        """Graded ground tolerance (0.87.0): graded again with it at the next Refresh. 0: as the project area."""
        from . import terrain_display

        if abs(float(value or 0.0) - self.graded_tolerance()) > 1e-9:
            terrain_display.set_graded_tolerance(self.project, float(value or 0.0))
            self.session.ifc_dirty = True
            self.precision_pending = True

    def graded_band(self) -> float:
        from . import terrain_display

        return terrain_display.graded_band(self.project)

    def set_graded_band(self, value: float) -> None:
        """Band beside the design (0.92.0): graded again with it at the next Refresh. 0: off."""
        from . import terrain_display

        if abs(float(value or 0.0) - self.graded_band()) > 1e-9:
            terrain_display.set_graded_band(self.project, float(value or 0.0))
            self.session.ifc_dirty = True
            self.precision_pending = True

    def graded_longest(self) -> float:
        from . import terrain_display

        return terrain_display.graded_longest(self.project)

    def set_graded_longest(self, value: float) -> None:
        """Longest edge (0.86.0; Graded ground: Meshed once, quality): graded again with it at the next Refresh."""
        from . import terrain_display

        if abs(float(value) - self.graded_longest()) > 1e-9:
            terrain_display.set_graded_longest(self.project, float(value))
            self.session.ifc_dirty = True
            self.precision_pending = True

    def graded_ground_note(self) -> str:
        """Under the pulldown: a change waiting for Refresh; else what the last Refresh's pass did here (triangles
        before and after, the most a height moved, any area left as it was and why: never silently)."""
        from . import panel, regrade, terrain_display

        p = self.project
        if p is None:
            return ""
        key = terrain_display.grading_key(p)
        if terrain_display.graded_with(p) not in (None, key) and self.precision_pending:
            return panel.LABELS["graded_ground_due"]
        if self.graded_ground() == "operations":
            return ""
        r = regrade.last_finish(p, self.session.sid)
        if not r:
            return ""
        how = dict(terrain_display.GRADED_GROUND)[self.graded_ground()]
        said = (f"{how}: {r['triangles_after']:,} triangles ({r['triangles_before']:,} as the operations left them); "
                f"heights within {r['moved']:.2f} {panel.unit_text(p)}")  # fmt: skip
        if r["left"]:
            said += f". {len(r['left'])} area(s) left as they were: " + "; ".join(sorted({w for _k, w in r["left"]}))
        return said

    def terrain_precision(self) -> dict:
        from . import terrain_display

        return terrain_display.precision(self.project)

    def set_terrain_precision(self, mode, zone, key, value) -> bool:
        """One Terrain Precision setting. Returns True when the stored terrain must be rebuilt for
        it to apply (Exact's tolerances and buffer: Apply and rebuild terrain)."""
        from . import terrain_display

        self.session.ifc_dirty = True
        rebuild = terrain_display.set_precision(self.project, mode, zone, key, value)
        if mode == self.terrain_mode():
            # (Fen 261125: it waits for Refresh, as every other change does; the info icon says so)
            self.precision_pending = True
        return rebuild

    precision_pending = False

    # ---- 0.82.0 (Fen 261216: "can we do away with the Apply terrain precision button, and just have that as a
    # refresh")

    def terrain_rebuild_due(self) -> list:
        """The zones whose stored ground Refresh will rebuild (their settings changed since it was built)."""
        from . import terrain_display

        if self.project is None:
            return []
        try:
            return terrain_display.rebuild_due(self.project)
        except Exception as e:  # (said; nothing rebuilt on its account)
            from . import log

            log.caught(e, "comparing Terrain Precision with what the ground was built with")
            return []

    def rebuild_note(self, zone: str) -> str:
        """The line under a zone in Terrain Precision while its settings wait for Refresh ('' when none)."""
        from . import panel

        if zone not in self.terrain_rebuild_due():
            return ""
        return getattr(self.session, "rebuild_problem", "") or panel.LABELS["rebuild_due"]

    def set_zone_property_layer(self, layer: str | None) -> bool:
        """The property boundary from this layer, kept at once (the ground is rebuilt with it at the next Refresh).
        None: as it is. Returns whether it changed."""
        from . import zones

        if not layer or self.project is None:
            return False
        outline = zones.property_from_layer(self.project, layer)
        before = zones.get(self.project)["property"]
        if before is not None and before.equals(outline):
            return False
        self.session.ifc_dirty = True
        zones.set_zones(self.project, property=outline)
        self.precision_pending = True
        return True

    def set_zone_area_layer(self, choice: str | None) -> bool:
        """The project area from this layer, or "__none__" (round the terrain operations), kept at once. None: as it
        is. Returns whether it changed."""
        from . import zones

        if not choice or self.project is None:
            return False
        zs = zones.get(self.project)
        if choice == "__none__":
            if zs["auto"] and zs["project_area"] is None:
                return False
            zones.set_zones(self.project, clear_project_area=True, auto=True)
        else:
            outline = zones.outline_from_layer(self.project, choice)
            if zs["project_area"] is not None and zs["project_area"].equals(outline) and not zs["auto"]:
                return False
            zones.set_zones(self.project, project_area=outline, auto=False)
        self.session.ifc_dirty = True
        self.precision_pending = True
        return True

    # ---- Run performance test (0.82.0, Fen 261216: "a performance test button ... a table of the refresh times")

    perf_rows: list = []

    def performance_test(self, lidar: bool = False, progress=None, cancelled=None) -> list:
        """Every mesh in Draft and Exact on a copy of the project as saved (ridge_core.perftest). The rows are kept
        (perf_rows) for the table and the spreadsheet; stopped part way, the rows so far."""
        from . import perftest

        path = getattr(self.project, "path", None) if self.project is not None else None
        if not path:
            raise ValueError("Save the project first: the test runs on a copy of it as saved")
        try:
            self.perf_rows = perftest.run(path, self.session.sid, lidar, progress, cancelled)
        except perftest.Cancelled as e:
            self.perf_rows = e.rows
        return self.perf_rows

    def perf_as_text(self) -> str:
        from . import perftest

        return perftest.as_text(self.perf_rows) if self.perf_rows else ""

    def save_perf_csv(self, path) -> str:
        from . import perftest

        if not self.perf_rows:
            raise ValueError("Run the performance test first")
        return perftest.write_csv(self.perf_rows, path)

    # ---- Terrain Precision's lidar points and what was built (0.77.0)

    def lidar_choices(self) -> list:
        """[(GlobalId, name)] of the point clouds the lidar mesh can be built from."""
        from . import terrain_display

        return terrain_display.lidar_choices(self.project) if self.project is not None else []

    def lidar_cloud_id(self) -> str:
        from . import terrain_display

        el = terrain_display.lidar_cloud(self.project) if self.project is not None else None
        return el.GlobalId if el is not None else ""

    def set_lidar_cloud(self, guid: str) -> bool:
        """Choose the lidar points. Returns whether the stored terrain must be rebuilt for it."""
        from . import terrain_display

        if not guid or guid == self.lidar_cloud_id():
            return False
        self.session.ifc_dirty = True
        return terrain_display.set_lidar_cloud(self.project, guid)

    def built_line(self, zone: str) -> str:
        """What a zone's stored ground was built as and how far it is from the DEM ('' before 0.77)."""
        from . import terrain_display

        return terrain_display.built_line(self.project, zone) if self.project is not None else ""

    # ---- how hardscape is made of faces, and its panel tolerance (0.78.0, Anthro > Hardscape)

    def hardscape_faces(self) -> str:
        from . import hardscape

        return hardscape.faces_mode(self.project) if self.project is not None else "ngons"

    def set_hardscape_faces(self, m: str) -> str:
        from . import hardscape

        if self.project is None or m == self.hardscape_faces():
            return ""
        hardscape.set_faces_mode(self.project, m)
        self.session.ifc_dirty = True
        self.project.forget("stale")
        return "Refresh to build the hardscape with it"

    def panel_tolerance_in(self) -> float:
        from . import hardscape

        return hardscape.panel_tolerance_in(self.project) if self.project is not None else hardscape.PANEL_TOL_IN

    def set_panel_tolerance(self, inches: float) -> str:
        from . import hardscape

        if self.project is None or abs(float(inches) - self.panel_tolerance_in()) < 1e-9:
            return ""
        hardscape.set_panel_tolerance(self.project, inches)
        self.session.ifc_dirty = True
        self.project.forget("stale")
        return "Refresh to build the hardscape and design surfaces with it"

    # ---- the contour offset (0.77.0, Fen 261216: "expose that setting under Advanced Terrain")

    def contour_snap(self) -> float:
        """How far below each level contours are traced, in project units."""
        from . import contours

        return contours.snap(self.project)

    def set_contour_snap(self, value: float) -> str:
        from . import contours

        if self.project is None or abs(float(value) - contours.snap(self.project)) < 1e-9:
            return ""
        contours.set_snap(self.project, value)
        self.session.ifc_dirty = True
        self.project.forget("stale")
        return "Contours traced with it at the next Refresh"

    def display_precision(self) -> tuple[dict, object]:
        """({zone: {tolerance, mesh}} of the mode in use, the property region it draws with)."""
        from . import terrain_display

        mode = self.terrain_mode()
        prec = terrain_display.precision(self.project)[mode]
        region = terrain_display.draft_region(self.project) if mode == "draft" else None
        return prec, region

    def draft_note(self) -> str:
        """A line for the panel when graded terrain was worked out in Draft, or the mode changed
        since the last Refresh ('' otherwise)."""
        from . import regrade

        n = regrade.draft_tiles(self.project)
        mode = self.terrain_mode()
        if mode == "draft":
            return "Draft terrain: lighter, for designing. Choose Exact and Refresh for the finished terrain"
        if n:
            return f"{n} graded tile(s) are still Draft: Refresh to build them Exact"
        return ""

    def preset_names(self) -> list[str]:
        from . import terrain_display

        return sorted(terrain_display.presets())

    def save_preset(self, name: str) -> str:
        """The current Terrain Precision (both modes) as a named preset on this computer."""
        from . import terrain_display

        return str(terrain_display.save_preset(name, self.terrain_precision()))

    def apply_preset(self, name: str) -> bool:
        """A preset's settings. Returns True when the stored terrain must be rebuilt."""
        from . import terrain_display

        prec = terrain_display.presets().get(name)
        if prec is None:
            raise ValueError(f"No preset called {name}")
        self.session.ifc_dirty = True
        return terrain_display.set_all(self.project, prec)

    def use_as_my_defaults(self, display: dict | None = None) -> str:
        """RDG request (0.8.7): the current tolerances, buffer (and terrain display, from the app)
        become this computer's defaults for new projects and scenes. Returns where they went."""
        from . import terrain_display, zones

        zs = zones.get(self.project)
        path = terrain_display.save_user_defaults(
            zs["tolerances"], zs["buffer"], display or terrain_display.display_defaults(),
            {m: v for m, v in terrain_display.precision(self.project).items() if m == "draft"} | {
                "exact": {z: {"mesh": d["mesh"]} for z, d in terrain_display.precision(self.project)["exact"].items()}
            },
        )  # fmt: skip
        return str(path)
