"""A Ridge project open in an app: what both apps' sessions share.

``HostSession`` is the base class of Ridge for QGIS's and Ridge for Blender's session. It
owns the project, the active design state and the "unsaved changes" flag, and everything
that must behave the same in both apps: switching and creating states, promote, flatten,
phases, the operation list, the other lists, analyses, and the recovery copy written after
each Refresh. A host supplies only what is its own:

    show()               redraw the active state (QGIS: its layers; Blender: the Ridge tree)
    has_pending_edits()  whether the person has edits Refresh hasn't applied yet

and its own open / refresh / save, which differ for good reasons (QGIS works in background
tasks; in Blender, Bonsai may own the file). Those call ``core_refresh`` here for the part
that is the same.

Before 0.8 each app had its own copy of the state methods, and they had drifted (Promote
marked the file as changed in Blender but not in QGIS).
"""

from __future__ import annotations

import time

import numpy as np

from . import log, phases, states
from .pset_cache import cached_pset


class PhaseOpsMixin:
    def state_list(self, all_phases=False):
        """The design states of the active phase (or of every phase)."""
        if all_phases:
            return states.states(self.project)
        return phases.states_of(self.project, self.phase_id())

    # ------------------------------------------------------------------ cut and fill against …

    compare_to = None  # display choice: "start", "survey" or a phase id (None: the default)
    cutfill_threshold = None  # display: changes smaller than this aren't drawn (None: 1 inch)

    # ---- the eye of an Area or a Linear in Terrain Operations (RDG request 0.8.7): shows or hides
    # its line in this app only (a view setting, not in the IFC; Run switches its grading off)

    @property
    def hidden_lines(self) -> set:
        if not hasattr(self, "_hidden_lines"):
            self._hidden_lines = set()
        return self._hidden_lines

    def line_shown(self, guid) -> bool:
        return guid not in self.hidden_lines

    def set_line_shown(self, guid, on: bool) -> None:
        (self.hidden_lines.discard if on else self.hidden_lines.add)(guid)

    # ---- what is hidden, kept in the IFC so both apps show the same (0.18, Fen 261125: "the
    # visibility of all items should be saved with the IFC ... at least consistent"). Keys
    # "list:id" (an item of a panel list).

    HIDDEN_PSET = "Ridge_Hidden"
    view_dirty = False  # an eye changed since the last save (kept with the next save; never asked about)

    # Every change a session makes to the model sets ifc_dirty; each time, edit_count goes up, so a
    # view drawn at one count is known to be out of date at another (0.24.0, view_key).
    edit_count = 0
    _ifc_dirty = False

    @property
    def ifc_dirty(self) -> bool:
        # (0.33.1: also when opening it moved "Site Ridge" to "Ridge Files" and its paths changed)
        return self._ifc_dirty or bool(getattr(getattr(self, "project", None), "moved_folder", False))

    @ifc_dirty.setter
    def ifc_dirty(self, value) -> None:
        if value:
            self.edit_count += 1
        elif getattr(self, "project", None) is not None:
            self.project.moved_folder = False
        self._ifc_dirty = bool(value)

    def view_hidden(self) -> set:
        """Every hidden item's "list:id". One property per item in Ridge_Hidden on the project
        (0.23.2, review 261204: they were one JSON list in one value, so two people clicking
        different eyes changed the same value and the second lost theirs); a file from before
        still has the list, read here and moved over at the first eye click. Remembered until an
        eye changes (it was read from the IFC again for every row of every list)."""
        if self.project is None:
            return set()
        return self.project.cached("hidden", self._read_hidden)

    def _read_hidden(self) -> frozenset:
        import json

        root = self.project.ifc_project
        out = {k for k, v in (cached_pset(root, self.HIDDEN_PSET) or {}).items() if k != "id" and v}
        try:
            out |= set(json.loads((cached_pset(root, "Ridge_Project") or {}).get("Hidden") or "[]"))
        except ValueError:
            pass
        return frozenset(out)

    def draw_order_rows(self) -> list:
        """[(key, label)] of the draw order, the top first (0.105.26: `draworder`)."""
        from . import draworder

        return draworder.rows(self.project) if self.project is not None else []

    def move_draw_order(self, kind, up: bool) -> bool:
        """A kind moved up the list (drawn over the one above it) or down. Returns whether it moved; the app draws
        again."""
        from . import draworder

        moved = draworder.move(self.project, str(kind), +1 if up else -1)
        if moved:
            self.ifc_dirty = True
        return moved

    # ---- QGIS Rasters (0.105.28): a raster layer's picture draped on the ground

    def raster_rows(self) -> list:
        """[{id, name, hidden, found}] the rasters draped on the ground (found: its picture's file is there)."""
        from . import ctxrasters

        if self.project is None:
            return []
        return [{**r, "found": ctxrasters.path_of(self.project, r) is not None}
                for r in ctxrasters.rasters(self.project)]  # fmt: skip

    def keep_raster(self, name, file, bounds) -> str:
        """A raster's picture (made by QGIS) kept in the project. Returns its id."""
        from . import ctxrasters

        ident = ctxrasters.add(self.project, name, file, bounds)
        self.step(f"Drape {name}")
        self.ifc_dirty = True
        return ident

    def add_raster_file(self, path) -> str:
        """A GeoTIFF (or a picture with a world file) draped from its own file (0.105.42). Returns its id."""
        from pathlib import Path

        from . import ctxrasters

        ident = ctxrasters.add_file(self.project, path)
        self.step(f"Drape {Path(path).name}")
        self.ifc_dirty = True
        return ident

    def set_raster_opacity(self, ident, opacity: float) -> bool:
        from . import ctxrasters

        changed = ctxrasters.set_opacity(self.project, ident, opacity)
        if changed:
            self.step("A draped raster's opacity")
            self.ifc_dirty = True
        return changed

    def remove_raster(self, ident) -> str:
        from . import ctxrasters

        said = ctxrasters.remove(self.project, ident)
        self.step("Remove a draped raster")
        self.ifc_dirty = True
        return said

    def set_raster_hidden(self, ident, hidden: bool) -> bool:
        from . import ctxrasters

        changed = ctxrasters.set_hidden(self.project, ident, hidden)
        if changed:
            self.step("Show or hide a draped raster")
            self.ifc_dirty = True
        return changed

    def clouds_off(self) -> set:
        """The point clouds switched off now: each one's eye; the apps add Point Clouds' own switch (0.105.25).
        What works from the clouds (a solar clearing's shade and limit) leaves them out."""
        from . import pointclouds

        if self.project is None:
            return set()
        ids = [getattr(el, "GlobalId", el) for el in pointclouds.point_clouds(self.project, None)]
        return {g for g in ids if self.item_hidden("point_clouds", g)}

    def item_hidden(self, key, ident) -> bool:
        return f"{key}:{ident}" in self.view_hidden()

    def set_item_hidden(self, key, ident, hidden: bool) -> None:
        """Remember in the IFC that a list's item is shown or hidden (unchanged: nothing written).
        It is kept with the next save but does not by itself make the project "unsaved" (Fen
        261204): view_dirty, not ifc_dirty."""

        now = self.view_hidden()
        k = f"{key}:{ident}"
        if (k in now) == bool(hidden):
            return
        root = self.project.ifc_project
        old = (cached_pset(root, "Ridge_Project") or {}).get("Hidden")
        if old:  # a file from before 0.23.2: its list becomes one property each, once
            self.project.set_pset(root, self.HIDDEN_PSET, {name: True for name in now})
            self.project.set_pset(root, "Ridge_Project", {"Hidden": None})
        self.project.set_pset(root, self.HIDDEN_PSET, {k: True if hidden else None})
        self.project.forget("hidden")
        self.view_dirty = True

    def set_items_hidden(self, key, idents, hidden: bool) -> int:
        """Several of a list's items shown or hidden at once (the list's main eye): one write to
        the IFC, where one item at a time read the whole list again for each (0.26). Returns how
        many changed."""
        now = self.view_hidden()
        todo = [f"{key}:{i}" for i in idents if (f"{key}:{i}" in now) != bool(hidden)]
        if not todo:
            return 0
        root = self.project.ifc_project
        old = (cached_pset(root, "Ridge_Project") or {}).get("Hidden")
        if old:  # a file from before 0.23.2: its list becomes one property each, once
            self.project.set_pset(root, self.HIDDEN_PSET, {name: True for name in now})
            self.project.set_pset(root, "Ridge_Project", {"Hidden": None})
        self.project.set_pset(root, self.HIDDEN_PSET, {k: True if hidden else None for k in todo})
        self.project.forget("hidden")
        self.view_dirty = True
        return len(todo)

    # ---- the rail preview (RDG requests 0.8.8, 0.9.0; display only, never stored). Fen (0.9.0):

    # capped at 50 ft (instant). Precise: where the sides really meet the ground. Off: none.

    def drop_caches(self) -> None:
        """Let go of everything kept for the project being closed (0.9.1: a closed project's rail
        preview ground, DEM tiles and drawings stayed in memory, about 0.1 GB per project opened)."""
        for name in ("_rail_drawn_key", "_bg_refresh", "_grid", "_grid_key", "_project_contours", "_project_cuts",
                     "_cmp_grid", "_cmp_key", "_rail_cut_key"):  # fmt: skip
            if name in self.__dict__:
                delattr(self, name)
        rails = self.__dict__.get("_rails_service")  # (its view settings stay; what it worked out goes)
        if rails is not None:
            for name in ("_rail_ground_kept", "_rail_cache", "_limit_memo", "_designed_memo"):
                rails.__dict__.pop(name, None)
            rails._rail_pick = set()
        self.last_import = None
        if getattr(self, "project", None) is not None:  # (0.105.15: the clearings held until Refresh)
            from . import clearing as _clearing

            _clearing.release(self.project)
            _clearing._STATE.pop(id(self.project.model), None)  # (0.105.17: the state its clearings were read for)
        from . import solarclearing as _solar

        _solar._MAPS.clear()  # (0.105.17: the rays an hours-of-sun map is made from)
        _solar._CANT.clear()  # (0.105.30: why a clearing could not be worked out)
        _solar._BANDS.clear()
        _solar._SITE.clear()
        if getattr(self, "clearings", None) is not None:
            self.clearings.copied.clear()
        # (the services that keep what they worked out for this project are let go with it; those holding only
        # view settings outlive it, as the settings did on the session)
        for name in (
            "_wind_service",
            "_water_service",
            "_planting_service",
            "_analyses_service",
            "_habitat_service",
            "_soilcarbon_service",
        ):
            self.__dict__.pop(name, None)
        got = self.__dict__.get("_soils_service")  # (the soils' view settings stay; what it worked out goes)
        if got is not None:
            got.__dict__.pop("_crossings_kept", None)
            got.__dict__.pop("_soil_report", None)
        if "_background" in self.__dict__:
            self._background = None
        try:
            from . import compare

            compare._VOL.clear()  # memoised volumes (keyed by models that are gone)
            from . import kinds, terrain

            kinds.KNOWN.clear()
            terrain.forget_surfaces()
            from . import regrade

            regrade.LAST_PASSES.clear()  # (0.85.0: what the last passes did, by project)
        except Exception as ridge_error:
            log.caught(ridge_error, "dropping caches")

    def cutfill_threshold_value(self) -> float:
        """The cut/fill display threshold in project units (default 1 inch). Volumes ignore it."""
        if self.cutfill_threshold is not None:
            return float(self.cutfill_threshold)
        return 0.0254 / self.project.length_unit.metres

    def save_as(self, path):
        """Save as (both apps): write the project to a new IFC file, its DEM and point clouds still
        found from there, and carry on in the new file. The app refreshes first and redraws after."""
        from . import sources

        out = sources.save_as(self.project, path)
        self.ifc_dirty = False
        self.last_saved = time.time()
        return out

    def status_line(self, saving=False, pending=None):
        """The panel's one status line (ridge_core.panel.status_line) for this session."""
        from . import panel

        if getattr(self, "_team_for", None) is not self.project:  # (a project just opened: who else is here)
            self._team_for = self.project
            t = self.together.team() if self.project is not None else None
            try:
                self.together._team_notice = self.together._work_out_team_notice(t) if t is not None else None
            except Exception as e:
                log.caught(e, "looking at who else has the project open")
                self.together._team_notice = None

        return panel.status_line(
            saving,
            pending,
            self.ifc_dirty,
            getattr(self, "last_saved", None),
            getattr(self, "last_result", None),
            getattr(self, "recovery", None),
            team=self.together._team_notice,
        )

    def compare_choices(self):
        from . import compare

        return compare.choices(self.project, self.sid)

    def compare_against(self) -> str:
        from . import compare

        return compare.resolve(self.project, self.sid, self.compare_to)

    def compare_grid(self):
        """The DEM reader used for comparisons (kept while the DEM is unchanged)."""
        from .survey import SurveyGrid, reference

        # 0.35 (Fen 261207: "the section cut isnt working again"; "'NoneType' object has no attribute 'by_type'" in
        # his diagnostics): kept by the DEM and the path only, a project opened again in the same session read
        # through the first one's reader, whose project had been let go; every soil step failed with it
        key = (id(self.project), (reference(self.project) or {}).get("SHA256"), str(self.project.path))
        if getattr(self, "_cmp_key", None) != key or getattr(self._cmp_grid, "project", None) is not self.project:
            self._cmp_grid, self._cmp_key = SurveyGrid(self.project), key
        return self._cmp_grid

    def compare_summary(self) -> str:
        """One line: the comparison's cut and fill volumes, in plain words."""
        from . import compare, earthworks

        against = self.compare_against()
        v = compare.volumes(self.project, self.sid, against, self.compare_grid())
        name = compare.label(self.project, self.sid, against)
        if not (v["cut"] or v["fill"]):
            return f"No change against {name}."
        if self.project.length_unit.is_metric:
            conv, unit = (lambda x: x * self.project.length_unit.metres**3), "m³"
        else:
            conv, unit = (lambda x: earthworks.cubic_yards(x, self.project)), "yd³"
        c, f = conv(v["cut"]), conv(v["fill"])
        return f"Against {name}: cut {c:,.0f} {unit}, fill {f:,.0f} {unit}, net {f - c:+,.0f} {unit}"

    # ------------------------------------------------------------------ phases

    def phase_id(self) -> str:
        return phases.phase_of_state(self.project, self.sid)

    def phase_name(self, pid=None) -> str:
        return phases.phase(self.project, pid or self.phase_id())["name"]

    def phase_list(self) -> list[tuple[str, str]]:
        """[(id, label)], labels marking phases that are out of date."""
        from . import panel

        return [(x["id"], panel.phase_label(self.project, x["id"])) for x in phases.phases(self.project)]

    def set_phase(self, pid):
        """Show a phase (its Base); the timeline goes to its date (0.18.6)."""
        self.timeline.timeline_pos = None
        self.set_state(phases.base_of(self.project, pid))

    def new_phase(self, name, start=None, before=None):
        """Add a phase (after the others unless `before`) and show it."""
        self.ifc_dirty = True
        pid = phases.add_phase(self.project, name, start=start, before=before)
        self.set_phase(pid)
        return pid

    def edit_phase(self, pid, name: str, date: str) -> None:
        """A phase's name and date (Fen 261130: an edit button beside Phase's +)."""
        name = (name or "").strip()
        if not name:
            raise ValueError("A phase needs a name")
        phases.set_phase_date(self.project, pid, date)  # (checked first: nothing half done)
        if phases.phase(self.project, pid)["name"] != name:
            phases.rename_phase(self.project, pid, name)
        self.ifc_dirty = True

    def phase_date(self, pid) -> str:
        return phases.phase_date(self.project, pid)

    # ---- Phases and Design states as lists in General (0.45, Fen 261210); the pulldowns above the tabs stay

    def phase_items(self):
        from . import panel

        return panel.phase_items(self.project, self.sid)

    def state_items(self):
        from . import panel

        return panel.state_items(self.project, self.sid)

    def phase_options(self, pid):
        from . import panel

        return panel.phase_options(self.project, pid)

    def state_options(self, sid):
        from . import panel

        return panel.state_options(self.project, sid)

    def set_phase_option(self, pid, key, value) -> None:
        """A phase's Date or Starts from, typed below the Phases list."""
        if key == "date":
            phases.set_phase_date(self.project, pid, str(value or ""))
        elif key == "start":
            phases.set_start(self.project, pid, str(value))
        else:
            raise KeyError(key)
        self.ifc_dirty = True

    def rename_phase(self, pid, name) -> bool:
        name = (name or "").strip()
        if not name or name == phases.phase(self.project, pid)["name"]:
            return False
        phases.rename_phase(self.project, pid, name)
        self.ifc_dirty = True
        return True

    def rename_state(self, sid, name) -> bool:
        name = (name or "").strip()
        if not name or states.is_base(self.project, sid) or name == self.state_name(sid):
            return False
        states.rename_state(self.project, sid, name)
        self.ifc_dirty = True
        return True

    def use_phase(self, pid) -> None:
        """The Phases list's tick: show that phase (its Base)."""
        if pid and pid != self.phase_id():
            self.set_phase(pid)

    def use_state(self, sid) -> None:
        """The Design states list's tick: show that state."""
        if sid and sid != self.sid:
            self.set_state(sid)

    def delete_phase_question(self, pid=None) -> str:
        """What the trash can asks before deleting a phase (plain words: what goes with it)."""
        pid = pid or self.phase_id()
        what = phases.phase_contents(self.project, pid)
        name = phases.phase(self.project, pid)["name"]
        bits = [f"Delete the phase “{name}”"]
        n = len(what["elements"])
        bits.append(f"with the {n} thing{'s' if n != 1 else ''} made in it" if n else "(nothing was made in it)")
        if len(what["states"]) > 1:
            bits.append(f"and its {len(what['states'])} iterations")
        text = " ".join(bits) + "?"
        if what["later"]:
            text += f" {', '.join(what['later'])} will start from what “{name}” started from."
        return text + " (Undone only by closing without saving.)"

    def delete_phase(self, pid=None) -> str:
        """Delete a phase and what was made in it (Fen 261201); shows the phase before it (or the
        next). Returns the phase now shown."""
        if self.has_pending_edits():
            raise RuntimeError("Refresh (or discard your edits) before deleting a phase")
        pid = pid or self.phase_id()
        ids = [p["id"] for p in phases.phases(self.project)]
        phases.delete_phase(self.project, pid)
        self.ifc_dirty = True
        rest = [p["id"] for p in phases.phases(self.project)]
        i = ids.index(pid)
        show = next((q for q in reversed(ids[:i]) if q in rest), rest[0])
        self.set_phase(show)
        return show

    def delete_state_question(self, sid=None) -> str:
        sid = sid or self.sid
        if states.is_base(self.project, sid):
            return "The Base of a phase can't be deleted: delete the phase instead."
        what = states.state_contents(self.project, sid)
        name = next(s["name"] for s in states.states(self.project) if s["id"] == sid)
        text = f"Delete the iteration “{name}”"
        n = len(what["added"])
        text += f", with the {n} thing{'s' if n != 1 else ''} added only there?" if n else "?"
        kept = [s["name"] for s in states.states(self.project) if s.get("parent") == sid]
        if kept:  # (0.45, Fen 261210: only this one goes)
            text += f" {', '.join(kept)} stay{'s' if len(kept) == 1 else ''}, still showing what it changed."
        return text + " (Undone only by closing without saving.)"

    def delete_state(self, sid=None) -> str:
        """Delete an iteration and those based on it (Fen 261201); shows the state it was based
        on. Returns that state."""
        if self.has_pending_edits():
            raise RuntimeError("Refresh (or discard your edits) before deleting an iteration")
        sid = sid or self.sid
        parent = next(s["parent"] for s in states.states(self.project) if s["id"] == sid)
        states.delete_state(self.project, sid)
        self.ifc_dirty = True
        self.set_state(parent)
        return parent

    def set_start(self, start):
        """Choose what the active phase starts from ("survey" or an earlier phase)."""
        self.ifc_dirty = True
        phases.set_start(self.project, self.phase_id(), start)

    # ------------------------------------------------------------------ terrain operations

    def operation_items(self):
        from . import panel

        return panel.operation_items(self.project, self.sid)

    station_pick = ""  # the station just added (each app picks it in the Stations list)
    vertex_pick = ""  # the vertex picked in a Linear's Vertices list (0.33.4)
    station_labels_on = False  # the stations' labels drawn (a view setting; Fen 261122; 0.70.0: off until turned on)

    def _element(self, guid):
        """The element with this GlobalId, or None when it isn't in this file (a list can still have
        one picked from the file open before: Fen 0.10.1, "Instance … not found" on a new file)."""
        if self.project is None or not guid:
            return None
        try:
            return self.project.model.by_guid(guid)
        except RuntimeError:
            return None

    PHASE_KEY = "ItsPhase"  # the option, in an item's settings, for the phase it is in (`panel.PHASE_KEY`)

    # 0.105.55 (Fen 261224: "Could additive objects (such as terrain operations, hardscapes, plantings, planting
    # areas, clearings, ... structures, and entourage/objects), all have under the list their first input be name,
    # second be 'Created in', and third be 'Demolished In'"): the lists of built things, and whether each one's
    # things can be demolished. Plants and planting areas keep their Status in its place (Fen: "their status can
    # stay"); a clearing is itself a taking away and an operation's ground is what the next phase starts from:
    # neither is demolished. A building has had its own Built in and Demolished in since 0.105.30: its name alone
    # is added. Each app asks `list_life` once, where it reads any list's options, and `set_list_life` where it
    # sets one: no list's own code knows of it.
    LIFE_LISTS = {"operations": False, "hardscape": True, "objects": True, "plants": False, "planting_areas": False,
                  "clearing": False, "buildings": False}  # fmt: skip

    def _life_of(self, key, ident):
        """(the element a list's row stands for, its own way of being named or None), or (None, None) for a row
        that is not a built thing of its own (a retaining wall worked out from an Alignment, a species' row)."""
        if key not in self.LIFE_LISTS or not ident or self.project is None:
            return None, None
        if key == "operations":
            return self._operation(ident), lambda n: self.rename_operation(ident, n)
        el = self._element(ident)
        if el is None:
            return None, None
        if key == "hardscape":
            if self.hardscape.wall_row(ident) is not None:
                return None, None
            return el, lambda n: self.hardscape.rename_hardscape(ident, n)
        if key == "plants":
            return (el, None) if self.plants.plant_row_level(ident) == "plant" else (None, None)
        if key == "planting_areas":
            return el, lambda n: self.planting.rename_planting_area(ident, n)
        if key == "clearing":
            return el, lambda n: self.clearings.rename_clearing(ident, n)
        if key == "buildings":
            return el, lambda n: self.structures.rename_building(ident, n)
        return el, None

    def list_life(self, key, ident, view):
        """A list's row's options with its Name, Created in and Demolished in first (`life_fields`). The view is
        given back as it came for a list or a row that has none."""
        from . import panel

        if view is None:
            return view
        try:
            el, _rename = self._life_of(key, ident)
        except Exception as e:  # noqa: BLE001 (never in the way of a row's options: said)
            from . import log

            log.caught(e, f"the name and phases of a row of {key}")
            return view
        if el is None:
            return view
        rest = [fv for fv in view.fields if fv[0].key not in panel.LIFE_KEYS]
        if key in ("clearing", "buildings"):  # (each has its own phase fields already: its name, then those)
            first = self.life_fields(el, demolished=False)[:1]
            own = ("ClearingPhase",) if key == "clearing" else ("BuildingBuilt", "BuildingDemolished")
            mine = [fv for k in own for fv in rest if fv[0].key == k]
            rest = [fv for fv in rest if fv[0].key not in own]
            view.fields = [*first, *mine, *rest]
        else:
            view.fields = [*self.life_fields(el, demolished=self.LIFE_LISTS[key]), *rest]
        return view

    def set_list_life(self, key, ident, field, value) -> bool:
        """One of a row's first three options set (`list_life`). False when field is not one of them, or the row
        has none: the list's own setting then. A ValueError says why not."""
        from . import panel

        if field not in panel.LIFE_KEYS:
            return False
        el, rename = self._life_of(key, ident)
        if el is None:
            return False
        if key in ("clearing", "buildings") and field != panel.NAME_KEY:
            return False
        said = self.set_life(el, field, value, rename=rename)
        if said:
            self.ifc_dirty = True
            if key == "hardscape":
                self.hardscape.hardscape_pending = True
            if key in ("plants", "planting_areas"):
                self.timeline.forget_life()
            self.last_life_said = said
        return True

    def life_fields(self, el, demolished: bool = True, name: bool = True) -> list:
        """The first options of a built thing, the same in every list (0.105.55, Fen 261224): its Name, the phase
        it was Created in, and (demolished) the phase it is Demolished in, "Never" unless chosen. Created in is
        the phase shown when it was made; one that is an iteration's own shows it and cannot change it (the
        iteration belongs to its phase). With one phase in the project only the name is there. `set_life` takes
        what is chosen."""
        from . import panel, phases, states

        if el is None:
            return []
        out = []
        if name:
            out.append((panel.Field(panel.NAME_KEY, "Name", "str", "Its name, in its list and in the drawings"),
                        str(el.Name or "")))  # fmt: skip
        all_ = phases.phases(self.project)
        made = phases.phase_of(self.project, el)
        if len(all_) < 2 or made is None:
            return out
        names = {p["id"]: p["name"] for p in all_}
        own = not states.is_standard(self.project, el)
        out.append((
            panel.Field(
                panel.PHASE_KEY, "Created in", "choice",
                "The phase it is built or found in: it is there from that phase on. Something drawn in a later "
                "phase that is really there already goes in the first phase"
                + (". This one is an iteration's own: it is its iteration's phase" if own else ""),
                choices=((made, names[made]),) if own else tuple((p["id"], p["name"]) for p in all_),
            ),
            made,
        ))  # fmt: skip
        if demolished and not own:
            can = phases.can_demolish_in(self.project, el)
            gone = phases.demolished_in(el)
            out.append((
                panel.Field(
                    panel.DEMOLISHED_KEY, "Demolished in", "choice",
                    "The phase it is taken away in: it stands in the phases before and is gone from that one on. "
                    "Never: it stays. Deleting it by hand in a later phase sets this; in the phase it was created "
                    "in, deleting removes it",
                    choices=((panel.NEVER, "Never"), *((p, names[p]) for p in can)),
                ),
                gone if gone in can else panel.NEVER,
            ))  # fmt: skip
        return out

    def set_life(self, el, key, value, rename=None):
        """One of `life_fields`' options chosen. Returns None when key is not one of them; else what was done, said
        ("" when nothing changed). rename: the list's own way of naming it, fn(name), when it has one. A ValueError
        says why not."""
        from . import log, panel, phases, states

        if key == panel.NAME_KEY:
            new = str(value or "").strip()
            if not new:
                raise ValueError("It needs a name")
            if new == (el.Name or ""):
                return ""
            if rename is not None:
                rename(new)
            else:
                el.Name = new
            self.ifc_dirty = True
            return f"Renamed to “{new}”"
        if key == panel.PHASE_KEY:
            said = self.set_phase_of(el, str(value))
            gone = phases.demolished_in(el)
            if said and gone and gone not in phases.can_demolish_in(self.project, el):
                phases.set_demolished(self.project, el, "")  # (it would be gone before it was there)
                said += "; it is no longer demolished (that phase is not after this one)"
            return said
        if key == panel.DEMOLISHED_KEY:
            if not states.is_standard(self.project, el):
                raise ValueError("It belongs to an iteration: delete it there to take it out of that iteration")
            pid = "" if str(value or "") in ("", panel.NEVER) else str(value)
            if pid == phases.demolished_in(el):
                return ""
            phases.set_demolished(self.project, el, pid)
            self.ifc_dirty = True
            names = {p["id"]: p["name"] for p in phases.phases(self.project)}
            said = (f"“{el.Name}” is demolished in the {names[pid]} phase (it stands in the phases before): Refresh"
                    if pid else f"“{el.Name}” is never demolished: Refresh")  # fmt: skip
            log.did(said)
            return said
        return None

    def phase_field(self, el):
        """(Field, value) for the phase a built thing was created in, or None where there is nothing to choose
        (0.105.54; 0.105.55: one of `life_fields`)."""
        from . import panel

        got = [fv for fv in self.life_fields(el, demolished=False, name=False) if fv[0].key == panel.PHASE_KEY]
        return got[0] if got and len(got[0][0].choices) > 1 else None

    def set_phase_of(self, el, pid) -> str:
        """An item put in another phase (`life_fields`). Returns what was done, said; a ValueError says why not."""
        from . import log, phases, states

        names = {p["id"]: p["name"] for p in phases.phases(self.project)}
        if pid not in names:
            raise ValueError("That phase is not in this project")
        if not states.is_standard(self.project, el):
            raise ValueError("It belongs to an iteration, which belongs to its phase: make it in the other phase, "
                             "or promote the iteration first")  # fmt: skip
        if phases.phase_of(self.project, el) == pid:
            return ""
        phases.assign(self.project, el, pid)
        self.ifc_dirty = True
        said = f"“{el.Name}” is created in the {names[pid]} phase now (there from that phase on): Refresh"
        log.did(said)
        return said

    def edit_target(self, key: str, ident: str) -> tuple:
        """What the Edit button of list `key` edits for the item `ident` (0.105.53): (the id of the thing whose
        shape is the person's, what to say or ""). An item worked out from another is not edited itself: a
        hardscape that follows an Area or an Alignment is drawn from it at every Refresh, so that is what is
        edited, and it is said. Everything else: itself."""
        if key != "hardscape" or not ident or self.project is None:
            return ident, ""
        from . import hardscape

        el = self._element(ident)
        if el is None:
            return ident, ""
        follows = hardscape.params(el).get("Follows") or ""
        if not follows:
            return ident, ""
        arm = hardscape.armature_of(self.project, follows, self.sid)
        if arm is None:
            return "", f"“{el.Name}” follows {follows}, which is not in this iteration: nothing to edit here"
        return arm.GlobalId, f"“{el.Name}” follows “{arm.Name}” and is drawn from it: editing “{arm.Name}”"

    def _operation(self, guid):
        """The operation an id means in the open state: itself, or, where it was changed in this state (the Base
        one is hidden here), the state's own copy of it. None when it isn't in this file.

        0.50 (Fen 261211: "the stations' attachment to the terrain operations was a little shaky" in design
        states). The first change to an operation in a state copies it, and the copy has a new id. A panel row, a
        hovered station or a tool can still hold the id it was drawn with; a second change sent with that id read
        the Base operation's values and wrote them over the state's (a station's pinned elevation went back to
        inherited when its name was typed next). Whatever id comes in, the state's element is read and written."""
        from . import grading

        el = self._element(guid)
        if el is None:
            return None
        return grading.current_in(self.project, el, self.sid)

    def operation_options(self, guid):
        from . import panel

        if self._operation(guid) is None:
            return None
        v = panel.operation_options(self.project, self.sid, guid)
        el = self._operation(guid)
        if self._takes_vehicle(el):  # (0.105.29: the vehicle it is checked for, shown with the rail preview)
            from . import vehicles

            v.fields = [*v.fields, *panel.alignment_vehicle_fields(self.project, el)]
            if vehicles.of(el):
                hit = (getattr(self.rails, "_rail_cache", None) or {}).get(el.GlobalId)
                said = hit[1].get("vehicle") if hit else None
                v.lines = [*v.lines, said or "Its vehicle's path is worked out and drawn with the rail preview"]
        return v

    def _takes_vehicle(self, el) -> bool:
        """An open Alignment that grades a way (not an Area, not a retaining wall)."""
        from . import grading, wallop

        try:
            return grading.kind_of(el) == grading.LINEAR and not wallop.is_wall(el)
        except Exception:  # noqa: BLE001 (an operation of another kind)
            return False

    def add_turnaround(self, guid, kind) -> str:
        """A turnaround at the end of an Alignment (IFC Appendix D), as a hardscape Area of its own in this design
        state. Returns the new hardscape's GlobalId."""
        import numpy as np

        from . import grading, hardscape, vehicles

        el = self._operation(guid)
        pts = np.asarray(grading.params(el)["points"], float)[:, :2]
        if len(pts) < 2:
            raise ValueError("The Alignment has no line yet")
        ft = 0.3048 / self.project.length_unit.metres
        shape = vehicles.turnaround(str(kind), pts[-1], pts[-1] - pts[-2], ft)
        ring = np.asarray(shape.exterior.coords, float)[:-1]
        name = f"{grading.tag_of(el)} {dict(vehicles.TURNAROUNDS)[str(kind)].split(' (')[0].lower()} turnaround"
        new = hardscape.add(self.project, hardscape.AREA, name, coords=[tuple(c) for c in ring], sid=self.sid)
        self.ifc_dirty = True
        return new.GlobalId

    def set_operation_option(self, guid, key, value):
        from . import panel

        if key == "Vehicle":  # (0.105.29: display and a note: nothing is graded from it, so no regrade)
            from . import vehicles

            vehicles.set_of(self.project, self._operation(guid), value)
            self.ifc_dirty = True
            return guid
        if key == "Turnaround":
            if value:
                self.add_turnaround(guid, value)
            return guid
        self.ifc_dirty = True
        el = panel.set_operation_option(self.project, self.sid, guid, key, value)
        if el.GlobalId != guid and guid in self.rails.rail_preview_pick:  # an iteration's own copy: previewed
            self.rails._rail_pick = (self.rails.rail_preview_pick - {guid}) | {el.GlobalId}
        return el.GlobalId

    def start_area_inside(self, guid, where="inside") -> str:
        """The Area's spots and break lines inside it started (0.59.0; 0.80.0: or a design's on its sides): its
        layers or collection are drawn at the next redraw, empty, to draw in. Returns what to say."""
        from . import areatin

        el = self.alignments._design_for(guid, where)
        if not areatin.key_of(el, where):
            areatin.ensure_key(self.project, el, where)
            self.ifc_dirty = True
        if where == areatin.SIDES:
            return (f"Draw spot elevations and break lines on “{el.Name}”'s sides, their heights above its slopes; "
                    "then Refresh")  # fmt: skip
        return (
            f"Draw spot elevations and break lines in “{el.Name}”'s Inside, their heights above the Area; "
            "then Refresh"
        )

    def add_area_inside(self, guid, role, xy, above=0.0, where="inside") -> str:
        """A spot (one point) or a break line (two or more) inside the Area, at `above` its base and kept there
        when the Area moves (0.61.0, Fen 261214: drawn straight from the Area's Add a spot / Draw a break line).
        xy: local plan points. Returns the new input's id."""
        from . import areatin, tin

        el = self.alignments._design_for(guid, where)
        pts = np.atleast_2d(np.asarray(xy, float))[:, :2]
        if role == "spot":
            if len(pts) != 1:
                raise ValueError("A spot is one point")
            new = areatin.add_spot(self.project, el, (*pts[0], float(above)), sid=self.sid, where=where)
        else:
            if len(pts) < 2:
                raise ValueError("A break line needs two points at least")
            n = sum(1 for e in areatin.inputs(self.project, el, self.sid, where) if tin.role(e) == "break") + 1
            new = areatin.add_break(self.project, el, np.column_stack([pts, np.full(len(pts), float(above))]),
                                    sid=self.sid, name=f"Break {n}", where=where)  # fmt: skip
        self.ifc_dirty = True
        self.project.forget("stale")  # (0.68.0, Fen 261215: adding a spot "doesnt bring up a refresh warning")
        return new.GlobalId

    def set_operation_enabled(self, guid, on):
        from . import operations

        self.ifc_dirty = True
        operations.set_value(self.project, self._operation(guid), self.sid, "enabled", bool(on))

    def move_operation(self, guid, step) -> bool:
        from . import operations

        self.ifc_dirty = True
        return operations.move(self.project, self._operation(guid), self.sid, step)

    def rename_operation(self, guid, name) -> bool:
        from . import operations

        changed = operations.rename(self.project, self._operation(guid), name)
        if changed:
            self.ifc_dirty = True
        return changed

    def reorder_operations(self, guids) -> bool:
        from . import operations

        moved = operations.reorder(self.project, self.sid, guids)
        if moved:
            self.ifc_dirty = True
        return moved

    def remove_operation(self, guid):
        from . import operations

        self.ifc_dirty = True
        operations.remove(self.project, self._operation(guid), self.sid)

    def add_tin(self, name="TIN") -> str:
        """A new, empty TIN operation in the active state (inputs come from layers or drawing)."""
        from . import tin

        self.ifc_dirty = True
        return tin.add_operation(self.project, name, sid=self.sid).GlobalId

    def downsample_curves(self, guid) -> int:
        """Turn a TIN's Bezier breaks (drawn in Blender) into plain polylines, editable here."""
        from . import tin

        p = self.project
        n = 0
        for el in tin.input_elements(p, p.model.by_guid(guid), self.sid):
            if tin.role(el) == "break" and tin.bezier_of(el) is not None:
                pts = tin.break_points(el)
                if states.is_base(p, self.sid):
                    tin.set_break(p, el, pts)
                else:
                    states.set_override(p, el, self.sid, vis=False)
                    tin.add_break(p, p.model.by_guid(guid), pts, sid=self.sid, name=el.Name)
                n += 1
        self.ifc_dirty = bool(n) or self.ifc_dirty
        return n

    def check_tin(self, guid) -> str:
        """How a TIN's inputs compare with its starting terrain (datum check), in words."""
        from . import operations, regrade, tin

        p = self.project
        op = p.model.by_guid(guid)
        prm = tin.settings(p, op, self.sid)
        start = regrade.StartingTerrain(p, self.phase_id())
        c = tin.check(tin.gather(p, op, self.sid, prm), start.sampler({}))
        operations.record(p, op, report=dict(operations.info(p, op).get("report") or {}, check=c))
        return tin.describe_check(c, "m" if p.length_unit.is_metric else "ft")


class ContextMixin:
    """The office coordinate system, the standard lists (`kept_*`, listkinds.py), the context layers' options and
    how Blender draws a layer's lines (0.105.9: named for what it holds; linked CAD drawings are `session.cad`)."""

    # The office coordinate system (0.43; ridge_core.officecrs): CAD in and out in it, exact

    def office_crs(self) -> str:
        from . import officecrs

        c = officecrs.code(self.project) if self.project is not None else None
        return str(c) if c else ""

    def set_office_crs(self, value) -> str:
        """Set it (an EPSG code; empty: the project's own). Returns what the panel says of it."""
        from . import officecrs

        officecrs.set_code(self.project, value)
        self.ifc_dirty = True
        return officecrs.said(self.project)

    def kept_list(self, key):
        from . import listkinds

        k = listkinds.get(key)
        if k is None:
            raise KeyError(key)
        return k

    def kept_items(self, key) -> list:
        return self.kept_list(key).items(self) if self.project is not None else []

    def kept_options(self, key, ident):
        return self.kept_list(key).options(self, ident) if (self.project is not None and ident) else None

    def kept_set_option(self, key, ident, field, value):
        """Returns the row's new id when the change moved it (0.105.12: a slope class), else None."""
        new = self.kept_list(key).set_option(self, ident, field, value)
        self.ifc_dirty = True
        return new

    def kept_check(self, key, ident, on: bool) -> str:
        """A row's own checkbox in a standard list (0.105.18: a clearing's switch). Returns what to say."""
        said = self.kept_list(key).check(self, ident, bool(on))
        self.ifc_dirty = True
        return said

    def kept_move(self, key, ident, step: int) -> bool:
        """A row of a standard list up (-1) or down (+1) (0.105.17: a list whose order matters)."""
        done = bool(self.kept_list(key).move(self, ident, int(step)))
        self.ifc_dirty = self.ifc_dirty or done
        return done

    def kept_rename(self, key, ident, name) -> bool:
        done = bool(self.kept_list(key).rename(self, ident, name))
        self.ifc_dirty = self.ifc_dirty or done
        return done

    def kept_remove(self, key, ident):
        """True, or the list's own words for what the bin did (0.105.11: Materials'), when removed; False when
        not. A list that can say why it can't raises ValueError."""
        done = self.kept_list(key).remove(self, ident)
        self.ifc_dirty = self.ifc_dirty or bool(done)
        return done if isinstance(done, str) else bool(done)

    def kept_used_said(self, key, on: bool) -> str:
        return self.kept_list(key).used_said(self, on) if self.project is not None else ""

    def kept_used(self, key) -> str:
        return self.kept_list(key).used(self) if self.project is not None else ""

    def kept_use(self, key, ident) -> None:
        k = self.kept_list(key)
        k.use(self, ident)
        self.ifc_dirty = self.ifc_dirty or k.use_writes

    def kept_add(self, key, how, geom=None, name="") -> str:
        kind = self.kept_list(key)
        if how not in kind.adds:  # (0.105.13: a + choice the list doesn't have is refused, never taken for another)
            raise KeyError(how)
        ident = kind.add(self, how, geom, name)
        self.ifc_dirty = True
        return ident

    def selected_faces(self):
        """The faces selected in the app's view, for a clearing taken from faces (0.105.22): ([[(x, y, z) local, ...],
        ...], the GlobalId of the building they belong to or ""), or None where the app has none (QGIS)."""
        return None

    def kept_action(self, key, ident, action) -> str:
        return self.kept_list(key).action(self, ident, action)

    def plan_cut_lines(self) -> list:
        """What the plan in use passes through (plans.cut_lines), or [] when none is used."""
        from . import plans

        if self.project is None:
            return []
        return plans.cut_lines(self.project, self.sid, plans.active(self.project), self)

    # 0.44 (Fen 261210): work areas as a list, one used at a time
    def terrain_extent(self):
        """Where the terrain drawn is, as an area in local coordinates, when the app can say (Blender: the meshes'
        own outline); None: not known."""
        return None

    def office_crs_said(self) -> str:
        from . import officecrs

        return officecrs.said(self.project) if self.project is not None else ""

    # ---- how Blender draws a layer's lines (QGIS's style, or its own)

    def context_options(self, name):
        from . import panel

        return panel.context_options(self.project, name)

    def set_context_option(self, name, key, value) -> None:
        if key == "KeepBelow":  # (0.45: kept beneath the design; display only)
            from . import beneath

            self.ifc_dirty = beneath.set_below(self.project, f"context:{name}", bool(value)) or self.ifc_dirty
            return
        if key in ("AlwaysAbove", "DrapeEvery"):  # (0.105.23: display only)
            from . import beneath

            role = f"context:{name}"
            changed = (beneath.set_above(self.project, role, bool(value)) if key == "AlwaysAbove"
                       else beneath.set_resample(self.project, role, float(value)))  # fmt: skip
            self.ifc_dirty = changed or self.ifc_dirty
            return
        self.set_line_look(f"context:{name}", key, value)

    def set_line_look(self, role, key, value, colour="#000000", width=0.25) -> None:
        """Blender's own look for a layer: switched on (starting from QGIS's), changed, or off."""
        from . import layerstyles as ls

        own = ls.overrides(self.project)
        look, is_own = ls.line_look(self.project, role)
        if key == "LineLook":
            if value == "own" and not is_own:
                base = look or ls.LayerStyle(role, None, ls.rgba_of(colour), width, None)
                own.write([ls.LayerStyle(role, None, base.line or ls.rgba_of(colour), base.width_mm or width,
                                         base.dash)])  # fmt: skip
            elif value != "own" and is_own:
                own.remove(role)
            self.ifc_dirty = True
            return
        if not is_own:
            raise ValueError("Choose Own first: the layer is drawn as QGIS styles it")
        st = ls.LayerStyle(role, None, look.line, look.width_mm, look.dash)
        if key == "LineColour":
            st.line = ls.rgba_of(value if isinstance(value, str) else ls.hex_colour(value))
        elif key == "LineWidth":
            st.width_mm = max(float(value), 0.0)
        elif key == "LineDash":
            st.dash = dict((k, d) for k, _l, d in ls.DASHES).get(value, look.dash)
        else:
            raise ValueError(f"{key!r} isn't a line setting")
        own.write([st])
        self.ifc_dirty = True


class ListOrderMixin:
    """The order of the panel lists that aren't terrain operations (both apps)."""

    def _list_ids(self, key) -> list:
        from . import panel

        p, sid = self.project, self.sid
        items = {
            "point_clouds": lambda: panel.point_cloud_items(p, sid),
            "objects": lambda: panel.object_items(p, sid),
            "context": lambda: panel.context_items(p),
            "cad": lambda: panel.cad_items(p),
            "analyses": lambda: panel.analysis_items(p),
            "plants": lambda: panel.plant_items(p, sid),  # (no status needed for the order)
            "hardscape": lambda: panel.hardscape_items(p, sid),
        }[key]()
        return [it.id for it in items]

    def move_in_list(self, key, ident, step) -> bool:
        from .listorder import ListOrder

        if key in ("phases", "states"):  # (0.45: their order is the timeline's and the iterations' own)
            from . import phases, states

            ok = (phases.move_phase if key == "phases" else states.move_state)(self.project, ident, step)
            self.ifc_dirty = self.ifc_dirty or ok
            return ok

        ok = ListOrder(self.project, key).move(ident, step, self._list_ids(key))
        self.ifc_dirty = self.ifc_dirty or ok
        return ok

    def reorder_list(self, key, ids) -> None:
        from .listorder import ListOrder

        ListOrder(self.project, key).set(ids)
        self.ifc_dirty = True


class AreaInsideMixin:
    """An Area's spots and break lines inside it, and any design's on its sides (0.68.0; 0.80.0)."""

    # ---- an Area's spots and break lines inside it, a list under its options (0.68.0, Fen 261215)

    def area_inside_items(self, guid, where="inside") -> list:
        """The picked operation's spots and break lines when it is an Area; none for any other (a TIN, an
        Alignment: 0.68.0's full run, the list asked a TIN for them and the lists' update stopped there). 0.80.0:
        where "sides", those on an Area's or an Alignment's sides."""
        from . import areatin, panel

        el = self._operation(guid)
        ok = areatin.is_design(el) if where == areatin.SIDES else areatin.is_area(el)
        return [] if el is None or not ok else panel.area_inside_items(self.project, el, self.sid, where)

    def area_inside_options(self, guid, key, where="inside"):
        from . import areatin, panel

        el = self._operation(guid)
        ok = areatin.is_design(el) if where == areatin.SIDES else areatin.is_area(el)
        if el is None or not ok:
            return None
        return panel.area_inside_options(self.project, el, self.sid, key, where)

    def set_area_inside(self, guid, key, field, value, where="inside") -> str:
        """Its name, its height above the Area (every point), or whether it moves with the Area. Returns the id now
        holding it (an iteration's own copy)."""
        from . import areatin, tin

        area = self._operation(guid)
        inp = next((e for e in areatin.inputs(self.project, area, self.sid, where) if e.GlobalId == key), None)
        if inp is None:
            raise ValueError("That spot or break line is gone")
        new = inp
        if field == "name":
            text = str(value or "").strip() or (tin.role(inp) or "").title()
            if inp.Name != text:
                inp.Name = text
        elif field == "above":
            pts = areatin.shown_z(self.project, inp, self.sid)
            new = areatin.apply_edit(self.project, area, inp, tin.role(inp), pts, self.sid, typed=float(value))
        elif field == "relative":
            areatin.set_relative(self.project, area, inp, bool(value), self.sid)
        else:
            raise KeyError(field)
        self.ifc_dirty = True
        self.project.forget("stale")
        return new.GlobalId

    def remove_area_inside(self, guid, key, where="inside") -> None:
        from . import areatin, states

        area = self._operation(guid)
        inp = next((e for e in areatin.inputs(self.project, area, self.sid, where) if e.GlobalId == key), None)
        if inp is None:
            return
        states.remove(self.project, inp, self.sid)
        self.ifc_dirty = True
        self.project.forget("stale")


class ProjectToolsMixin:
    """What is left of the session's parts that do not belong to one feature (0.105.9: named for what it holds):
    the lines' weights, an outside IFC imported, Crop project, the panel's check lines, and the soil's hooks in a
    section's drawing and in the rail preview (`_section_extras`, `_rail_soil`; the soils are `session.soils`)."""

    # ---- Lines (0.33, Fen 261206: the linework hub's weights)

    def set_line_weight(self, kind, app, value) -> None:
        """A kind of line's weight in one app ("mm": QGIS and the page; "blender"), for the project."""
        from . import linework

        linework.set_weight(self.project, kind, app, value)
        self.ifc_dirty = True

    last_import = None  # 0.94.0: the last IFC import's report (lines), shown under General › Import

    def import_ifc(self, path) -> list:
        """An outside IFC brought into the project (0.94.0, ridge_core.ifcimport). Returns the report's lines."""
        from . import ifcimport

        rep = ifcimport.run(self.project, path, self.sid)
        self.ifc_dirty = True
        self.last_import = rep.lines()
        return self.last_import

    def crop_project(self, corners, dest) -> list[str]:
        """This project cropped to the rectangle `corners` (local) into a new file, dest (0.100.0; ridge_core.crop).
        Returns what was done, in plain words; this project is as it was."""
        from . import crop, log

        got = crop.crop(self.project, corners, dest)
        said = got.said()
        log.note("Crop project: " + "; ".join(said))
        return said

    def check_lines(self) -> list[str]:
        from . import panel

        return panel.check_lines(self.project)

    def _section_extras(self, c) -> None:
        from . import soils

        if not self.soils.has_soils():
            return
        xy = c.section.at(c.d)  # (0.31: along the line, bends and all)
        zg = np.asarray(self.soils.surveyed_ground().sample(xy), float)
        zg = np.where(np.isfinite(zg), zg, c.z)
        c.strata, c.lines = soils.along(self.project, soils.ground(self.project), xy, zg)
        # Review 261205 (agreed): nobody should read the blend between two soil units as measured
        blend = soils.blend_width(self.project)
        line = c.section.line
        crossed = [u for u in soils.units(self.project)
                   if soils._area_of(u) is not None and soils._area_of(u).intersects(line)]  # fmt: skip
        if blend > 0 and len(crossed) > 1:
            from .panel import unit_text

            c.notes.append(f"Between soil units the horizons are interpolated over {blend:g} "
                           f"{unit_text(self.project)} (a drawing aid, not a measurement)")  # fmt: skip

    def _rail_soil(self, item, ground, rails=None) -> None:
        """A previewed operation's soil lines, as extra rails (so both apps draw them): where its
        side slopes pass a horizon's bottom, bedrock or the water table, and where its base edge
        does; and a note when its cut reaches the water table."""
        from . import soils

        if not (self.soils.soil_crossings and self.soils.has_soils()):
            return
        g = soils.ground(self.project)
        marks = {"SoilCrossing": [], "WaterTable": []}
        base = np.asarray(getattr(rails, "base_edge", ()), float)
        top = np.asarray(getattr(rails, "top_of_slope", ()), float)
        if base.ndim == 2 and top.ndim == 2 and len(base) > 1 and len(top) > 1:
            import shapely

            if getattr(rails, "closed", False):
                base, top = np.vstack([base, base[:1]]), np.vstack([top, top[:1]])
            # each place on the daylight line and the place on the base edge nearest it: a side slope's two ends
            foot_line = shapely.LineString(base)
            along = shapely.line_locate_point(foot_line, shapely.points(top[:, :2]))
            foot = shapely.get_coordinates(shapely.line_interpolate_point(foot_line, along), include_z=True)
            found = soils.side_crossings(self.project, g, foot, top, ground(foot[:, :2]), ground(top[:, :2]))
            for k, v in found.items():
                marks[k] += v
            for k, v in soils.rail_marks(self.project, g, base, np.asarray(ground(base[:, :2]), float)).items():
                marks[k] += v
        for k, v in marks.items():
            if v:
                item["lines"][k] = v
        if marks["WaterTable"]:
            item["note"] = (
                item["note"] + " " if item["note"] else ""
            ) + "Its cut reaches the seasonal high water table"


def shapely_parts(geom) -> list:
    """A shape's polygons, one by one."""
    import shapely

    return [g for g in shapely.get_parts(geom) if g.geom_type == "Polygon" and not g.is_empty]


class HostSession(
    PhaseOpsMixin, ProjectToolsMixin, AreaInsideMixin, ContextMixin, ListOrderMixin,
):  # fmt: skip
    """A Ridge project open in an app (see the module docstring)."""

    app = "qgis"  # which app's own buttons a section's options show (each session says)
    DRAWS_CLOUD_OPTIONS = True  # (QGIS's session: False; it draws a cloud's file as it is)

    # ---- the session's services (0.105, the outside review of 0.102.0's R5): each feature's part, given the session

    @property
    def hud(self):
        """The HUD (hudservice.HudService)."""
        got = self.__dict__.get("_hud_service")
        if got is None:
            from .hudservice import HudService

            got = self.__dict__["_hud_service"] = HudService(self)
        return got

    @property
    def together(self):
        """Working Together (togetherservice.TogetherService)."""
        got = self.__dict__.get("_together_service")
        if got is None:
            from .togetherservice import TogetherService

            got = self.__dict__["_together_service"] = TogetherService(self)
        return got

    @property
    def readout(self):
        """The HUD readout (readoutservice.ReadoutService)."""
        got = self.__dict__.get("_readout_service")
        if got is None:
            from .readoutservice import ReadoutService

            got = self.__dict__["_readout_service"] = ReadoutService(self)
        return got

    @property
    def timeline(self):
        """The timeline and the seasons (timelineservice.TimelineService)."""
        got = self.__dict__.get("_timeline_service")
        if got is None:
            from .timelineservice import TimelineService

            got = self.__dict__["_timeline_service"] = TimelineService(self)
        return got

    @property
    def sections(self):
        """Section Views (sectionservice.SectionService)."""
        got = self.__dict__.get("_sections_service")
        if got is None:
            from .sectionservice import SectionService

            got = self.__dict__["_sections_service"] = SectionService(self)
        return got

    @property
    def analyses(self):
        """The terrain analyses (analysisservice.AnalysisService)."""
        got = self.__dict__.get("_analyses_service")
        if got is None:
            from .analysisservice import AnalysisService

            got = self.__dict__["_analyses_service"] = AnalysisService(self)
        return got

    @property
    def planting(self):
        """Planting Areas (plantingservice.PlantingService)."""
        got = self.__dict__.get("_planting_service")
        if got is None:
            from .plantingservice import PlantingService

            got = self.__dict__["_planting_service"] = PlantingService(self)
        return got

    @property
    def water(self):
        """Water and snow (waterservice.WaterService): what was worked out is let go with the project."""
        got = self.__dict__.get("_water_service")
        if got is None:
            from .waterservice import WaterService

            got = self.__dict__["_water_service"] = WaterService(self)
        return got

    @property
    def scan(self):
        """From Ridge Points (scanservice.ScanService)."""
        got = self.__dict__.get("_scan_service")
        if got is None:
            from .scanservice import ScanService

            got = self.__dict__["_scan_service"] = ScanService(self)
        return got

    @property
    def soils(self):
        """Soils (soilservice.SoilService)."""
        got = self.__dict__.get("_soils_service")
        if got is None:
            from .soilservice import SoilService

            got = self.__dict__["_soils_service"] = SoilService(self)
        return got

    @property
    def assemblies(self):
        """Assemblies and materials (assemblyservice.AssemblyService)."""
        got = self.__dict__.get("_assemblies_service")
        if got is None:
            from .assemblyservice import AssemblyService

            got = self.__dict__["_assemblies_service"] = AssemblyService(self)
        return got

    @property
    def hardscape(self):
        """Hardscape (hardscapeservice.HardscapeService)."""
        got = self.__dict__.get("_hardscape_service")
        if got is None:
            from .hardscapeservice import HardscapeService

            got = self.__dict__["_hardscape_service"] = HardscapeService(self)
        return got

    @property
    def clearings(self):
        """Clearings (clearingservice.ClearingService)."""
        got = self.__dict__.get("_clearings_service")
        if got is None:
            from .clearingservice import ClearingService

            got = self.__dict__["_clearings_service"] = ClearingService(self)
        return got

    @property
    def habitat(self):
        """Habitat Pattern (habitatservice.HabitatService)."""
        got = self.__dict__.get("_habitat_service")
        if got is None:
            from .habitatservice import HabitatService

            got = self.__dict__["_habitat_service"] = HabitatService(self)
        return got

    @property
    def structures(self):
        """Structures (structureservice.StructureService)."""
        got = self.__dict__.get("_structures_service")
        if got is None:
            from .structureservice import StructureService

            got = self.__dict__["_structures_service"] = StructureService(self)
        return got

    @property
    def soilcarbon(self):
        """Soil carbon (soilcarbonservice.SoilCarbonService)."""
        got = self.__dict__.get("_soilcarbon_service")
        if got is None:
            from .soilcarbonservice import SoilCarbonService

            got = self.__dict__["_soilcarbon_service"] = SoilCarbonService(self)
        return got

    @property
    def cad(self):
        """Linked CAD drawings (cadservice.CadService)."""
        got = self.__dict__.get("_cad_service")
        if got is None:
            from .cadservice import CadService

            got = self.__dict__["_cad_service"] = CadService(self)
        return got

    @property
    def workareas(self):
        """Work Areas (workareaservice.WorkAreaService)."""
        got = self.__dict__.get("_workareas_service")
        if got is None:
            from .workareaservice import WorkAreaService

            got = self.__dict__["_workareas_service"] = WorkAreaService(self)
        return got

    @property
    def library(self):
        """The office plant library (libraryservice.LibraryService)."""
        got = self.__dict__.get("_library_service")
        if got is None:
            from .libraryservice import LibraryService

            got = self.__dict__["_library_service"] = LibraryService(self)
        return got

    @property
    def plants(self):
        """Plants (plantservice.PlantService)."""
        got = self.__dict__.get("_plants_service")
        if got is None:
            from .plantservice import PlantService

            got = self.__dict__["_plants_service"] = PlantService(self)
        return got

    @property
    def spots(self):
        """Spot elevations (spotservice.SpotService)."""
        got = self.__dict__.get("_spots_service")
        if got is None:
            from .spotservice import SpotService

            got = self.__dict__["_spots_service"] = SpotService(self)
        return got

    @property
    def annotations(self):
        """Dimensions and Leaders (annotateservice.AnnotateService; 0.105.36)."""
        got = self.__dict__.get("_annotations_service")
        if got is None:
            from .annotateservice import AnnotateService

            got = self.__dict__["_annotations_service"] = AnnotateService(self)
        return got

    @property
    def xsections(self):
        """Cross-sections (xsectionservice.XsectionService)."""
        got = self.__dict__.get("_xsections_service")
        if got is None:
            from .xsectionservice import XsectionService

            got = self.__dict__["_xsections_service"] = XsectionService(self)
        return got

    @property
    def alignments(self):
        """Alignments' stations, vertices and profiles (alignmentservice.AlignmentService)."""
        got = self.__dict__.get("_alignments_service")
        if got is None:
            from .alignmentservice import AlignmentService

            got = self.__dict__["_alignments_service"] = AlignmentService(self)
        return got

    @property
    def contours(self):
        """Contours (contourservice.ContourService)."""
        got = self.__dict__.get("_contours_service")
        if got is None:
            from .contourservice import ContourService

            got = self.__dict__["_contours_service"] = ContourService(self)
        return got

    @property
    def slope(self):
        """Slope Analysis (slopeservice.SlopeService)."""
        got = self.__dict__.get("_slope_service")
        if got is None:
            from .slopeservice import SlopeService

            got = self.__dict__["_slope_service"] = SlopeService(self)
        return got

    @property
    def wetness(self):
        """The Wetness Index (wetnessservice.WetnessService)."""
        got = self.__dict__.get("_wetness_service")
        if got is None:
            from .wetnessservice import WetnessService

            got = self.__dict__["_wetness_service"] = WetnessService(self)
        return got

    @property
    def rails(self):
        """The rail preview and the Limit of Grading (railservice.RailService)."""
        got = self.__dict__.get("_rails_service")
        if got is None:
            from .railservice import RailService

            got = self.__dict__["_rails_service"] = RailService(self)
        return got

    @property
    def elevation(self):
        """Color by elevation (elevationservice.ElevationService)."""
        got = self.__dict__.get("_elevation_service")
        if got is None:
            from .elevationservice import ElevationService

            got = self.__dict__["_elevation_service"] = ElevationService(self)
        return got

    @property
    def dxf(self):
        """The DXF export (dxfservice.DxfService)."""
        got = self.__dict__.get("_dxf_service")
        if got is None:
            from .dxfservice import DxfService

            got = self.__dict__["_dxf_service"] = DxfService(self)
        return got

    @property
    def precision(self):
        """Terrain zones and Terrain Precision (precisionservice.PrecisionService)."""
        got = self.__dict__.get("_precision_service")
        if got is None:
            from .precisionservice import PrecisionService

            got = self.__dict__["_precision_service"] = PrecisionService(self)
        return got

    @property
    def wind(self):
        """Wind's studies, its station and record (ridge_core.windservice: 0.105.0, the outside review of 0.102.0's
        R5, the session composed of services; Wind's were its methods here). One a session, let go with the
        project."""
        got = self.__dict__.get("_wind_service")
        if got is None:
            from .windservice import WindService

            got = self.__dict__["_wind_service"] = WindService(self)
        return got

    _project = None
    _sid = states.BASE

    @property
    def project(self):
        """The RidgeProject, or None when nothing is open."""
        return self._project

    @project.setter
    def project(self, project) -> None:
        self._project = project
        self._tell_state()

    @property
    def sid(self):
        """The active design state."""
        return self._sid

    @sid.setter
    def sid(self, sid) -> None:
        self._sid = sid
        self._tell_state()

    def _tell_state(self) -> None:
        """What is read by the state shown without being handed it (0.105.17: the clearings) is told it."""
        if self._project is not None:
            from . import clearing

            clearing.use_state(self._project, self._sid)

    last_saved = None  # time of the last save (or the file's time when opened)
    recovery_copies = True  # write a recovery copy after each Refresh (a preference in both apps)
    recovery_seconds = None  # how long the last recovery copy took to write (for diagnostics)
    eject_on_save = False  # also write the emergency export at every Save (a preference in both apps)

    # ------------------------------------------------------------------ Undo and Redo (0.53: ridge_core.history)

    undo_said = ""  # what the panel says about the last Undo that could not be followed (never silently)

    @property
    def history(self):
        """The open project's record of steps (ridge_core.history.History), or None with nothing open. Kept on
        the project, so another project opened has its own."""
        p = self.project
        if p is None or getattr(p, "model", None) is None:
            return None
        h = getattr(p, "history", None)
        if h is None:
            from .history import History

            h = p.history = History(p, on=self.records_history())
        return h

    def records_history(self) -> bool:
        """Whether Ridge records the model for its own Undo (not when the model is another program's to record:
        Blender, a project opened through Bonsai)."""
        return True

    # ---- Check project (0.104.2, the outside review of 0.102.0): checkproject.py

    def check_project(self, app: str) -> tuple:
        """(the summary, the report's page) for the open project."""
        from . import checkproject

        if self.project is None:
            return "No project open", ""
        checks = checkproject.run(self.project)
        return checkproject.summary(checks), checkproject.page(self.project, checks, app)

    def check_fix(self) -> str:
        """What every Save does to keep the file valid, done now: its own step of Undo."""
        from . import checkproject

        if self.project is None:
            return "No project open"
        said = checkproject.fix(self.project)
        self.step("Fix the project")
        return said

    def step(self, label: str = "") -> str | None:
        """What has changed since the last step becomes one named step (the apps call this when an action is
        done). Returns its key, or None: nothing changed."""
        h = self.history
        key = h.mark(label) if h is not None else None
        if key is not None and label:
            log.did(label)  # (0.105.39: the trail of what was done, in the diagnostics file)
        return key

    def can_undo(self) -> bool:
        h = self.history
        return bool(h is not None and h.can_undo())

    def can_redo(self) -> bool:
        h = self.history
        return bool(h is not None and h.can_redo())

    def undo_tip(self, back: bool = True) -> str:
        """What the Undo (or Redo) arrow says it will do."""
        h = self.history
        label = (h.undo_label() if back else h.redo_label()) if h is not None else ""
        if back and h is not None and h.changed():
            label = h.hint or "Change"
        word = "Undo" if back else "Redo"
        return f"{word}: {label}" if label else f"Nothing to {word.lower()}"

    def undo_last(self, back: bool = True) -> str:
        """One of Ridge's steps back (or forward again), for an app with no Undo of its own to join (QGIS's
        arrows). Returns what the status line says. With edits drawn and not yet applied by Refresh it does
        nothing and says so: stepping the file back under them would lose them or apply them to the wrong
        thing."""
        h = self.history
        word = "undo" if back else "redo"
        if h is None:
            return f"Nothing to {word}: no project is open"
        if self.edits_waiting():
            return (f"Not {'undone' if back else 'redone'}: there are edits Refresh has not applied yet. Refresh "
                    "(or discard them), then try again")  # fmt: skip
        label = h.undo() if back else h.redo()
        if label is None:
            return f"Nothing to {word}"
        self.after_history()
        return f"{'Undone' if back else 'Done again'}: {label}"

    def edits_waiting(self) -> bool:
        """Whether anything drawn in the app has not been applied by Refresh yet (for Undo of Ridge's own steps).
        QGIS answers from its layers; elsewhere it is has_pending_edits."""
        return bool(self.has_pending_edits())

    def after_history(self) -> None:
        """The model was stepped back or forward: what the session remembered of it is let go, and the file
        counts as changed. The app then draws again."""
        self.ifc_dirty = True
        self._drawn_key = None
        for name in ("_grade", "_sampler"):
            if hasattr(self, name):
                setattr(self, name, None)
        # what this class keeps that was worked out from the model (previews' ground, contours, volumes): its own
        # letting go, not the app's (Blender's also removes what it drew, which Undo has just put back)
        PhaseOpsMixin.drop_caches(self)

    # ------------------------------------------------------------------ what a host supplies

    def show(self) -> None:
        """Redraw the active state in the app."""
        raise NotImplementedError

    def has_pending_edits(self) -> bool:
        """Whether there are edits in the app that Refresh hasn't applied to the IFC yet,
        which switching state would lose. (QGIS asks the person in its panel instead.)"""
        return False

    def keep_edits(self) -> bool:
        """What was edited by hand in the app and not applied yet, applied now to the iteration shown, before it
        would be lost (0.105.51, Fen 261224: "sometimes theres an issue when I move something, and if I dont
        refresh, itll revert the move. Or sometimes refreshing seems to reset the move"): called before another
        iteration or phase is shown and, in Blender, before the view is drawn again. Each app's own (here: nothing
        waits). Returns whether anything was applied."""
        return False

    # ------------------------------------------------------------------ design states

    def state_name(self, sid=None) -> str:
        """Name of a state (default: the active one); "?" if it no longer exists."""
        sid = sid or self.sid
        return next((s["name"] for s in self.state_list(all_phases=True) if s["id"] == sid), "?")

    def set_state(self, sid) -> None:
        """Show another state. What was edited and not applied yet is applied first, to the state it was made in
        (0.105.51: it was refused, or lost); refused only if edits are still waiting after that."""
        # (what it applied is still read as waiting until the view is drawn again, which `show` does below)
        if not self.keep_edits() and self.has_pending_edits():
            raise RuntimeError("Refresh (or discard your edits) before switching iteration")
        self.sid = sid
        self.show()

    def new_state(self, name, parent=None) -> str:
        """Create an iteration (of the active state, or of parent) and show it. parent
        panel.EMPTY_STATE: an [Empty] iteration of this phase (Fen 261201)."""
        from . import panel

        self.keep_edits()  # (0.105.51: what waits belongs to the iteration shown now, and the new one copies it)
        self.ifc_dirty = True
        if parent == panel.EMPTY_STATE:
            base = states.base_of_state(self.project, self.sid)
            self.sid = states.create_state(self.project, name, base, empty=True)
        else:
            self.sid = states.create_state(self.project, name, parent or self.sid)
        self.show()
        return self.sid

    def promote(self, sid=None, show: bool = True) -> str:
        """Make an iteration (default: the active one) the Base of its phase and show that
        Base. Returns the id of the iteration that now holds the former Base. show=False
        leaves the redraw to the caller (QGIS promotes in a background task and may only
        touch its layers back on the main thread)."""
        from .refresh import refresh

        self.keep_edits()  # (0.105.51)
        sid = sid or self.sid
        self.ifc_dirty = True
        base = states.base_of_state(self.project, sid)
        former = states.promote(self.project, sid)
        # (0.61.1, Fen 261214: "KeyError: '82601ddd'" in the panel's info while QGIS promoted in the background: the
        # promoted state's id is gone from here on, so the session shows the Base at once, before it is regraded)
        self.sid = base
        refresh(self.project, sid=base)
        if show:
            self.show()
        return former

    def export_warning(self) -> str:
        """Said before Export when graded terrain is still Draft (Fen 0.9.0), else ''."""
        from . import regrade

        n = regrade.draft_tiles(self.project)
        if not n:
            return ""
        return (f"{n} graded tile(s) were worked out in Draft terrain mode. Choose Exact and Refresh first for the "
                "finished terrain, or export the Draft as it is")  # fmt: skip

    def ar_site_ifc(self, path=None) -> str:
        """Write the active state as a trimmed IFC for a site AR app (ridge_core.arexport), beside
        the project unless a path is given. Returns what to say."""
        from pathlib import Path

        from . import arexport

        if path is None:
            if self.project.path is None:
                raise ValueError("Save the project first: the AR file is written beside it")
            here = Path(self.project.path)
            path = here.with_name(f"{here.stem} - site AR.ifc")
        said = arexport.said(arexport.site_ifc(self.project, self.sid, path))
        warn = self.export_warning()  # (Draft terrain: said, never silently)
        return f"{said}. {warn}" if warn else said

    def flatten_to(self, path, sid=None):
        """Write a state (default: the active one) as a clean standalone IFC. Returns the path."""
        states.flatten(self.project, sid or self.sid).save(path)
        return path

    # ------------------------------------------------------------------ refresh and recovery

    RECOVERY_EVERY = 300.0  # seconds: a recovery copy is written at most this often
    last_refresh_timings: dict = {}  # {"total": s, step: s}: where the last Refresh's time went

    def core_refresh(self, upstream=None, progress=None, recovery: bool = True) -> dict:
        """The part of Refresh both apps share: rebuild this phase's terrain, re-drape, and
        (when one is due) write the recovery copy. The host applies its edits before and
        redraws after. recovery=False: the caller is about to save, which makes a copy pointless."""
        import time

        from . import log as _log
        from .progress import Progress
        from .refresh import refresh

        _log.started("Refresh")
        try:  # (0.105.42: Ridge's standard assemblies, given once to a project that has not had them)
            from . import assemblies

            given = assemblies.ensure_standard(self.project)
            if given:
                _log.note(f"Ridge's standard assemblies added to the project ({given}): Lib › Assemblies")
        except Exception as e:  # never in the way of the Refresh
            _log.caught(e, "giving the project Ridge's standard assemblies")
        pending_before = (
            self.precision.precision_pending or self.hardscape.hardscape_pending or self.plants.plants_pending
            or self.clearings.clearings_pending
        )  # fmt: skip
        self.clearings.clearings_pending = False  # (0.105.15: what the clearings clear is drawn after this Refresh)
        self.precision.precision_pending = False  # (a precision change shows from this Refresh on: 0.18)
        self.hardscape.hardscape_pending = False  # (hardscape rebuilt by this Refresh: 0.18)
        self.plants.plants_pending = False  # (plants redrawn after it: 0.18.6)
        self.timeline.forget_life()  # (the plants' dates and kinds read again)

        outer = Progress.of(progress)
        steps, t0 = [], time.perf_counter()

        def timed(pct, text=None):  # where a Refresh's time goes, for Copy diagnostics (0.9.1)
            if text and (not steps or steps[-1][0] != text):
                steps.append([text, time.perf_counter()])
            if outer.fn is not None:
                outer.fn(pct, text)

        progress = Progress(timed, outer.lo, outer.hi, outer.prefix)
        self._ifc_dirty = True  # (as before: a Refresh may have written derived data; not counted as an edit)
        self._pending_before = bool(pending_before)
        due = recovery and self.recovery_due()
        share = 0.9 if due else 1.0
        rebuilt = None
        rebuild_zones = self.precision.terrain_rebuild_due()
        self.rebuild_problem = ""
        if rebuild_zones:  # (0.82.0, Fen 261216: no "Apply and rebuild terrain": Refresh rebuilds a zone whose
            # settings changed, before grading on it)
            from . import log, zones

            progress(0.0, "Rebuilding the terrain with Terrain Precision's settings")
            try:
                if zones.get(self.project)["all_fine"]:
                    rebuilt = zones.survey_accuracy(self.project, True, progress.part(0.0, 0.3 * share))
                else:
                    rebuilt = zones.apply(self.project, progress=progress.part(0.0, 0.3 * share))
            except Exception as e:  # never silently: said under the zones, the ground as it was, the rest refreshed
                log.caught(e, "rebuilding the terrain with Terrain Precision's settings")
                self.rebuild_problem = f"The terrain couldn't be rebuilt: {e}"
            if "_background" in self.__dict__:  # (the surroundings drawn from the new ground)
                self._background = None
        report = refresh(self.project, sid=self.sid, upstream=upstream,
                         progress=progress.part(0.3 * share if rebuild_zones else 0.0, share))  # fmt: skip
        if rebuilt is not None:
            report["rebuilt"] = {"zones": rebuild_zones, "summary": rebuilt.get("summary", ""),
                                 "triangles": rebuilt.get("triangles", 0)}  # fmt: skip
        # Fen 261207: "when I would refresh the file using the button the file wasnt refreshing": linked
        # drawings were read again only at open. Each Refresh reads again any whose file changed.
        said = self.cad.refresh_cad()
        report["drawings"] = [x for x in said if ": read (" in x or "couldn't be read" in x]
        report["drawings_changed"] = [x.split(":", 1)[0] for x in said if self.cad.CAD_CHANGED in x]
        if self.analyses.analyses_on:  # Cut and Fill Analysis By Elevation on: its analyses run again (0.18.7)
            from .analysis import AnalysisDefinition

            if AnalysisDefinition.all(self.project):
                progress(share, "Running the analyses")
                self.analysis_errors = self.analyses.run_analyses_with_refresh()
        from . import clearing as _clearing

        if self.clearings.clearings_pending or pending_before:
            # (0.105.23, Fen 261222: a Refresh of 35 s said only "Terrain refreshed: 25.09": the clearings' own time)
            progress(share, "Working out the clearings")
        was_held = _clearing.release(self.project)  # (0.105.15: the clearings as they are now, from here on)
        try:  # 0.105.15 (Fen 261222): the solar clearings that changed, worked out now
            worked = self.clearings.work_out_stale()
            if self.clearings.could_not:  # (0.105.30: said where the Refresh is said)
                report["clearings_not"] = list(self.clearings.could_not)
            if worked:
                report["clearings"] = worked
                self._pending_before = True
                self.clearings.clearings_pending = False  # (worked out by this Refresh: nothing waits)
        except Exception as e:  # never silently, never in the way of the Refresh
            from . import log

            log.caught(e, "working out the solar clearings at Refresh")
        if _clearing.release(self.project) or was_held:  # (what they clear is drawn after this Refresh)
            self._pending_before = True
        if self.water._water_due():  # 0.98.0 (Fen 261220: "Rather than having to click 'work out the water' once its
            # made can Refresh just 'work out the water'?")
            progress(share, "Working out the water")
            try:
                report["water"] = self.water.water_after_refresh()
            except Exception as e:  # never silently, never in the way of the Refresh
                from . import log

                log.caught(e, "working out the water at Refresh")
                report["water"] = f"The water couldn't be worked out: {e}"
        if due:
            progress(share, "Keeping a recovery copy")
            self.write_recovery()
        end = time.perf_counter()
        merged = {}
        for (text, t), nxt in zip(steps, [s[1] for s in steps[1:]] + [end]):
            key = text.split(":")[0].split(" (")[0]
            merged[key] = merged.get(key, 0.0) + (nxt - t)
        self.last_refresh_timings = {"total": round(end - t0, 2), **{k: round(v, 2) for k, v in merged.items()}}
        return report

    # ---- redraw only when something changed (0.24.0; review of 0.23.1: a Refresh with nothing
    # changed still rebuilt every layer and object, 14 to 22 s on Site B) ----

    last_refresh_said = ""  # one plain sentence on what the last Refresh did (both panels show it)

    def view_key(self) -> tuple:
        """What a drawn view was drawn from: the model, the state shown, and how many edits and
        property writes the model had had. The same key later means the same picture."""
        from . import pset_cache

        m = self.project.model if self.project is not None else None
        return (
            m.file_pointer() if m is not None else 0,
            self.sid,
            self.edit_count,
            pset_cache.writes(m),
            self.display_key(),
        )

    def display_key(self):
        """A host's own display choices that a redraw depends on (the plants' level, contours …)."""
        return None

    def view_drawn(self) -> None:
        """The host has just drawn the whole view (the end of build_view, of load_layers)."""
        self._drawn_key = self.view_key()

    def redraw_needed(self, edits, report) -> bool:
        """After a Refresh's work: whether the view must be drawn again. Not when nothing was
        edited, no terrain was rebuilt, no plant re-draped, nothing was waiting for this Refresh,
        and the model is as it was when the view was last drawn."""
        if getattr(self, "_pending_before", False):
            return True
        if self.analyses.analyses_on:  # (they ran again with this Refresh: their layers are drawn again)
            from .analysis import AnalysisDefinition

            if AnalysisDefinition.all(self.project):
                return True
        if _any(edits) or getattr(self, "_drawn_key", None) != self.view_key():
            return True
        terrain_done = any(not t.get("skipped") for t in (report.get("terrain") or {}).values())
        redraped = _any(report.get("redraped")) or _any(report.get("hardscape"))
        return bool(terrain_done or report.get("drawings") or redraped)

    def refresh_sentence(self, edits, report, seconds: float, redrawn: bool) -> str:
        """What a Refresh did, in one plain sentence (Fen 261204): "Nothing changed (0.4 s)" or
        "3 edits applied, terrain rebuilt, view redrawn (6.2 s)"."""
        parts = []
        n = _count(edits)
        if n:
            parts.append(f"{n} edit{'' if n == 1 else 's'} applied")
        terrain = (report.get("terrain") or {}).values()
        if any(not t.get("skipped") for t in terrain):
            tiles = sum(int(t.get("written", 0)) for t in terrain)
            parts.append(f"terrain rebuilt ({tiles} tile{'' if tiles == 1 else 's'})")
        else:
            parts.append("terrain untouched")
        moved = _count(report.get("redraped"))
        if moved:
            parts.append(f"{moved} plant{'' if moved == 1 else 's'} put back on the ground")
        read = [x.split(":", 1)[0] for x in report.get("drawings") or () if ": read (" in x]
        if read:  # (Fen 261207: a linked drawing that changed is read again by Refresh)
            parts.append(f"drawing{'' if len(read) == 1 else 's'} read again ({', '.join(read)})")
        waiting = report.get("drawings_changed") or ()
        if waiting:  # (0.43, Fen 261209: said, never read by itself)
            parts.append(f"drawing{'' if len(waiting) == 1 else 's'} changed, not read ({', '.join(waiting)}): "
                         "Read the drawing again to bring it in")  # fmt: skip
        cant = report.get("clearings_not") or ()
        if cant:  # (0.105.30, Fen 261223: a solar clearing Refresh could not work out, said only in the log)
            parts.append(f"clearing{'' if len(cant) == 1 else 's'} not worked out ({'; '.join(cant)})")
        if not n and not redrawn and len(parts) == 1:
            said = "Nothing changed"
        else:
            said = ", ".join(parts) + (", view redrawn" if redrawn else ", view left as it was")
            said = said[0].upper() + said[1:]
        self.last_refresh_said = f"{said} ({seconds:.1f} s)"
        from . import diagnostics

        diagnostics.refreshed(self, report, self.last_refresh_said)  # (0.56.3: a line a Refresh in the file)
        return self.last_refresh_said

    def recovery_due(self) -> bool:
        """Whether this Refresh should write a recovery copy: the preference is on and the last
        one is older than RECOVERY_EVERY. Writing the IFC takes seconds on a large project, so
        it isn't done on every Refresh: after a crash at most that much refreshed work is lost."""
        import time

        if not self.recovery_copies or self.project is None or self.project.path is None:
            return False
        last = getattr(self, "_recovery_written", None)
        return last is None or last[0] is not self.project or time.monotonic() - last[1] >= self.RECOVERY_EVERY

    def write_recovery(self) -> None:
        """Keep a recovery copy of the unsaved model in the Ridge cache (after a Refresh: the
        person is already waiting, so there is never a pause while they work). It is removed
        by the next save. A failure here must not fail the Refresh, but is said."""
        import time

        t0 = time.perf_counter()
        try:
            self.project.write_recovery()
        except OSError as e:
            log.caught(e, "writing the recovery copy")
        self.recovery_seconds = round(time.perf_counter() - t0, 2)
        self._recovery_written = (self.project, time.monotonic())

    # ------------------------------------------------------------------ source files (DEM, point clouds)

    def dem_status(self) -> tuple[str, bool]:
        """(the panel's line about the DEM, whether it is missing on this computer)."""
        from . import sources, survey

        text, missing = sources.dem_status(self.project, (survey.reference(self.project) or {}).get("Date", ""))
        offered = self.dem_offer()
        if offered:  # (0.105.24: a file was chosen whose content differs: what to do with it, where it is done)
            text += f" Chosen: {offered}, whose content is different. If it is the same ground, Use {offered} anyway."
        return text, missing

    dem_offered = ""  # the file Locate DEM… was pointed at and refused for its content (this session only)

    def dem_offer(self) -> str:
        """The name of the file chosen with Locate DEM… whose content differs, waiting to be used anyway ("" none).
        0.105.24 (Fen 261222, 0.105.23 on a Mac: "When I try to add the new dem, I get these errors and it still
        wont refresh": the choice was a popup that went when the mouse moved, under an error): a button in the
        panel, there until it is pressed or another file is chosen."""
        from pathlib import Path

        return Path(self.dem_offered).name if self.dem_offered else ""

    def locate_dem(self, path, anyway: bool = False) -> str:
        """The person pointed at the DEM (Locate DEM…). Returns what to tell them; raises
        ValueError in plain words if it is not the file the project was built from (`sources.ContentDiffers`: it can
        be taken with anyway=True, 0.105.23)."""
        from pathlib import Path

        from . import sources

        source = sources.dem_source(self.project)
        if source is None:
            raise ValueError("This project has no DEM reference")
        try:
            sources.relocate(self.project, source, path, anyway=anyway)
        except sources.ContentDiffers:
            self.dem_offered = str(path)  # (kept: the panel offers it)
            raise
        self.dem_offered = ""
        self.ifc_dirty = True
        self.project.forget("stale")
        return f"DEM found: {Path(path).name}. Refresh to rebuild anything that was waiting for it."

    dem_to_replace = ""  # the file chosen with Replace DEM…, compared and waiting for a yes (this session only)
    dem_replace_said = ""  # what the comparison found

    def choose_replacement_dem(self, path) -> str:
        """Replace DEM…, its first step: the file compared with the ground now, and kept until it is used or let go.
        Returns the comparison in words."""
        self.dem_replace_said = self.replace_dem_question(path)
        self.dem_to_replace = str(path)
        return self.dem_replace_said

    def forget_replacement_dem(self) -> None:
        self.dem_to_replace = self.dem_replace_said = ""

    def replace_dem_question(self, path) -> str:
        """What to ask before the project's DEM is replaced by the file at path (0.105.25): what it covers and how
        far its heights are from the ground now, and what replacing does."""
        from . import zones

        return zones.compare_said(self.project, zones.compare_dem(self.project, path))

    def replace_dem(self, path, progress=None) -> str:
        """Replace DEM… (0.105.25, Fen 261222: "can we refresh with a new DEM, like what Im trying to do now?"): the
        starting terrain rebuilt from another survey of the same ground, every phase regraded, plants and objects
        put on it. Returns what to say."""
        from . import refresh, zones
        from .progress import Progress

        progress = Progress.of(progress)
        got = zones.replace_dem(self.project, path, progress=progress.part(0.0, 0.6))
        progress(0.6, "Regrading every phase")
        refresh.refresh(self.project, upstream="all", progress=progress.part(0.6, 1.0))
        self.dem_offered = ""
        self.forget_replacement_dem()
        self.ifc_dirty = True
        self.project.forget()
        u = "m" if self.project.length_unit.is_metric else "ft"
        return (
            f"The project's DEM is now {got['name']}: the starting terrain rebuilt and every phase regraded "
            f"({got['mean']:.2f} {u} from the ground before on average, {got['max']:.2f} {u} at the most)"
        )

    def dem_trouble(self) -> str:
        """ "" (the DEM is found), "changed" or "missing" (`sources.trouble`)."""
        from . import sources

        source = sources.dem_source(self.project) if self.project is not None else None
        return sources.trouble(self.project, source)[0] if source is not None else ""

    def use_dem_anyway(self) -> str:
        """Use this DEM anyway (0.105.23): the file where the project expects its DEM, though its content differs."""
        from . import sources

        if self.dem_offered:  # (0.105.24: the file chosen with Locate DEM…)
            return self.locate_dem(self.dem_offered, anyway=True)
        source = sources.dem_source(self.project)
        why, path = sources.trouble(self.project, source) if source is not None else ("", None)
        if why != "changed":
            raise ValueError("There is no changed DEM to use: Locate DEM… points Ridge at the file")
        said = sources.accept_changed(self.project, source, path)
        self.ifc_dirty = True
        return said

    def collect_sources(self) -> str:
        """Copy the DEM and point clouds into a Sources folder beside the IFC and point the
        project at them. Returns what to tell the person."""
        from . import sources

        r = sources.collect(self.project)
        self.ifc_dirty = True
        parts = []
        if r["copied"]:
            parts.append(f"copied {len(r['copied'])} into {sources.COLLECT_FOLDER} beside the IFC")
        if r["already"]:
            parts.append(f"{len(r['already'])} already there")
        if r["missing"]:
            parts.append("not found on this computer: " + ", ".join(r["missing"]))
        return "Source files: " + ("; ".join(parts) if parts else "none to collect") + ". Save to keep the change."

    # ------------------------------------------------------------------ emergency export

    def emergency_export(self, folder=None, progress=None, contour_interval: float = 1.0) -> str:
        """Write everything in the project as plain files that need no Ridge (ridge_core.eject),
        beside the IFC unless a folder is given. The IFC is not changed. Returns what to tell
        the person."""
        from . import eject

        folder = folder or eject.default_folder(self.project)
        r = eject.eject(self.project, folder, progress=progress, contour_interval=contour_interval)
        return (
            f"Emergency export written in {r['seconds']:.0f} s: {len(r['states'])} iterations, {r['files']} files in "
            f"{r['folder']}. Open its README.txt. The IFC was not changed."
        )

    def emergency_export_after_save(self, progress=None, contour_interval: float = 1.0) -> str:
        """The emergency export kept up to date at each Save, when that preference is on ("" when
        off). A failure here must not fail the Save, but is said."""
        if not self.eject_on_save or self.project is None or self.project.path is None:
            return ""
        try:
            return " " + self.emergency_export(progress=progress, contour_interval=contour_interval)
        except Exception as e:  # the Save itself succeeded: report this beside it
            log.caught(e, "writing the emergency export after Save")
            return f" The emergency export could not be written: {e}"

    @staticmethod
    def recovery_prompt(path) -> dict | None:
        """What to ask before opening the project at path, if a session ended without saving:
        {"safe": bool, "title", "text", "when"} (see RidgeProject.recovery_status), else None.
        Both apps show the same words; "safe" offers Recover / Discard, otherwise it only informs."""
        import time

        from .project import RidgeProject

        status = RidgeProject.recovery_status(path)
        if status is None:
            return None
        when = time.strftime("%H:%M on %d %b", time.localtime(status["time"]))
        if status["safe"]:
            text = (
                f"Ridge closed without saving this project. Work up to your last Refresh ({when}) "
                "can be recovered. Recover it? (The project file as it is now is kept as a backup.)"
            )
        else:
            text = (
                f"Ridge closed without saving this project (last Refresh {when}), but the project has been "
                "saved since, so the unsaved work is not restored automatically: that could overwrite "
                f"the newer save. It is kept at {status['path']} and can be opened as a separate project."
            )
        return {
            "safe": status["safe"], "title": "Unsaved work found", "text": text, "when": when,
            "path": str(status["path"]), "time": status["time"],
        }  # fmt: skip

    def saved_over_recovery(self) -> None:
        """After a Save (both apps): the unsaved work the note was about is put among the backups
        (nothing lost) and the note goes (Fen 261213: it stayed after saving, and came back at
        every opening). Only copies already there when the project opened: another app's live
        copy is left alone. A failure here never fails the Save."""
        rec = getattr(self, "recovery", None)
        self.recovery = None
        if not rec or self.project is None or self.project.path is None:
            return
        try:
            self.project.set_aside_recovery(rec.get("time"))
        except Exception as e:
            log.caught(e, "putting the unsaved work among the backups after Save")

    @staticmethod
    def recover(path) -> None:
        """Restore the recovered work as the project file at path (then open it as usual)."""
        from .project import RidgeProject

        RidgeProject.restore_recovery(path)

    @staticmethod
    def discard_recovery(path) -> None:
        from .project import RidgeProject

        RidgeProject.discard_recovery(path)


def _any(x) -> bool:
    """Whether a report (a number, a list, a dict of them) says anything happened."""
    return _count(x) > 0


def _count(x) -> int:
    if not x:
        return 0
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, (int, float)):
        return int(x)
    if isinstance(x, dict):
        return sum(_count(v) for v in x.values())
    if isinstance(
        x, (list, tuple, set)
    ):  # numbers are counts ((added, changed, deleted)); anything else is one thing
        return sum(_count(v) if isinstance(v, (dict, list, tuple, set, int, float)) else 1 for v in x)
    return 1


# ---------------------------------------------------------------------- what a step is called (0.53)

_CHANGES = ("set_", "add_", "remove_", "rename_", "move_", "new_", "delete_", "promote", "flatten", "use_",
            "clear_", "import_", "push_", "pull_", "apply_", "toggle_", "duplicate_", "copy_", "paste_", "save_",
            "run_", "bring_", "link_", "unlink_", "pin_", "unpin_", "edit_", "split_", "join_", "reverse_",
            "switch_")  # fmt: skip


def step_label(name: str) -> str:
    """What a step made by this function of the session is called ("set_wall_option": "Set wall option"); "" for
    a function that changes nothing by its name."""
    if not name.startswith(_CHANGES) or name in ("step",):
        return ""
    return name.replace("_", " ").capitalize()


def _name_steps(cls) -> None:
    """Each of the session's functions that changes something says what the step now being made is called, the
    first one called naming it (history.hint): Undo's tip then reads "Undo: Set wall option" in both apps without
    either app saying anything."""
    import functools

    for base in cls.__mro__:
        for name, fn in list(vars(base).items()):
            label = step_label(name)
            if not label or not callable(fn) or isinstance(fn, (staticmethod, classmethod, property)):
                continue
            if name in vars(cls) and base is not cls:
                continue

            def named(self, *a, _fn=fn, _label=label, **k):
                p = self.project
                h = getattr(p, "history", None) if p is not None else None
                if h is not None and not h.hint:
                    h.hint = _label
                return _fn(self, *a, **k)

            setattr(cls, name, functools.wraps(fn)(named))


_name_steps(HostSession)
