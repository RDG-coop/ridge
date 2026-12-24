"""A Ridge project open in Blender.

Two backends:
  * Bonsai: the IFC is owned by Bonsai (its in-memory file). Ridge edits that
    same file object, so Bonsai always sees Ridge's changes, and Bonsai saves.
  * Standalone: Ridge opens the IFC itself (no Bonsai needed).

Ridge never moves Bonsai's own objects. It builds a separate "Ridge View"
collection (terrain meshes, plant instances, pad outlines) for the active
state, and hides Bonsai's terrain and plant objects. Bonsai writes object
positions back to the IFC on save, so moving its objects to show an
iteration would corrupt Base; the Ridge View avoids that entirely.

You edit plants in the Ridge View (move, duplicate, delete); Update applies
those edits to the IFC in the active state, regrades, re-drapes, and redraws.
"""

from __future__ import annotations

import os
from pathlib import Path

import bpy
import numpy as np

from .display import DisplayMixin, _show, bonsai_tool  # noqa: F401
from .edits import EditsMixin
from .ridge_core import log as ridge_log
from .ridge_core import merge, plants, states
from .ridge_core import team as _team
from .ridge_core.hostsession import HostSession
from .ridge_core.project import RidgeProject
from .ridge_core.sampling import GradeSampler

_team.APP = "Blender"  # (how the others see this app in Working Together, 0.21)

VIEW = "Ridge View"
KIND, GUID, SPECIES = "ridge_kind", "ridge_guid", "ridge_species"
MOVE_TOLERANCE = 1e-4  # project units


class RidgeBlenderSession(HostSession, DisplayMixin, EditsMixin):
    """A Ridge project open in Blender: its IFC, active state and Ridge tree."""

    app = "blender"  # (a section's own buttons here: Cut the view, the section camera)
    last_saved = None  # time of the last save (or the file's time when opened)
    last_result = None  # (kind, message, time) of the last task, shown in the panel
    recovery = None  # HostSession.recovery_prompt for the open project, looked up once when it opens
    closed_by_hand = ""  # the file Bonsai had when the project was closed with the X (0.42: it stays closed)
    eject_note = ""  # what the emergency export at the last Save said ("" when that preference is off)

    def clouds_off(self) -> set:
        """Each cloud's eye, and every cloud while Point Clouds itself is switched off (0.105.25)."""
        from . import switches
        from .ridge_core import pointclouds

        if self.project is not None and not switches.is_on("point_clouds"):
            return {el.GlobalId for el in pointclouds.point_clouds(self.project)}
        return super().clouds_off()

    def selected_faces(self):
        """The faces selected in the view (0.105.22, a clearing from a roof's faces): those of the mesh being edited,
        or the faces marked selected on the active mesh; local coordinates; and the Ridge building it belongs to."""
        import bmesh

        # (the active object, else any other selected: picking the clearing in its list makes its outline active)
        active = bpy.context.view_layer.objects.active
        polys, obj = [], None
        for cand in [active, *bpy.context.selected_objects]:
            if cand is None or cand.type != "MESH" or cand.get("ridge_kind") in ("clearing_outline", "clearing_line"):
                continue
            mw = cand.matrix_world
            if cand.mode == "EDIT":
                bm = bmesh.from_edit_mesh(cand.data)
                polys = [[mw @ v.co for v in f.verts] for f in bm.faces if f.select]
            else:
                me = cand.data
                polys = [[mw @ me.vertices[k].co for k in p.vertices] for p in me.polygons if p.select]
            if polys:
                obj = cand
                break
        if not polys:
            return None
        sc, oz = self.scale, self.project.origin[2]
        faces = [[(v.x / sc, v.y / sc, v.z / sc - oz) for v in poly] for poly in polys]
        building = str(obj.get("ridge_building") or "")
        return faces, building

    def __init__(self):
        self.project: RidgeProject | None = None
        self.sid = states.BASE
        self.mode = None  # "bonsai" | "standalone"
        self.mapping: dict[str, str] = {}  # plant guid -> Ridge View object name
        self.loaded: dict[str, dict] = {}

    # ------------------------------------------------------------------ open / close

    @property
    def scale(self) -> float:
        """Blender meters per project unit (Bonsai uses the same)."""
        return self.project.length_unit.metres

    timings: dict = {}

    def open_standalone(self, path):
        """Open an IFC directly, without Bonsai."""
        import time

        t0 = time.time()
        self.close()
        self.project = merge.open_project(path)
        _follow_diagnostics(path)
        _images_follow_folder(path)
        self.last_saved = _mtime(path)
        self.mode = "standalone"
        self.sid = states.BASE
        from .ridge_core import diagnostics

        diagnostics.opened(self, f"Blender {bpy.app.version_string}")  # (0.56.3: what was opened, and where)
        _set_scene_units(self.project)
        _remember(path, "standalone")
        self.recovery = self.recovery_prompt(path)
        self.cad.refresh_cad()  # linked drawings read again where they changed (0.19)
        self._share_models()
        self.overlays_from_file()
        try:  # (0.105.39: pictures and linked models this .blend looks for on another computer)
            from . import shared_paths

            shared_paths.found_again(self)
        except Exception as e:  # never in the way of opening
            ridge_log.caught(e, "finding this Blender file's pictures on this computer")
        self.build_view()
        self.timings = {"standalone_open_s": round(time.time() - t0, 1)}

    # 0.70.0 (Fen 261215: "the limit of grading overlay seems to come on automatically, prefer it to default to off,
    # or what it was last saved as. As for rail preview and station labels"): each kept with the .blend
    OVERLAYS = {"rail_preview": "ridge_overlay_rail", "station_labels": "ridge_overlay_station_labels",
                "grading_limit": "ridge_overlay_grading_limit"}  # fmt: skip

    def overlays_from_file(self) -> None:
        """Rail Preview, Station Labels and Limit of Grading as the file was saved with them (off in a new one)."""
        scene = bpy.context.scene
        on = {k: bool(getattr(scene, p, False)) for k, p in self.OVERLAYS.items()}
        self.rails.set_rail_preview("precise" if on["rail_preview"] else "off")
        self.alignments.set_station_labels(on["station_labels"])
        self.rails.set_grading_limit(on["grading_limit"])

    def overlay_kept(self) -> None:
        """The overlays as they are now, kept with the file (each button calls this)."""
        now = {"rail_preview": self.rails.rail_preview_on, "station_labels": self.station_labels_on,
               "grading_limit": self.rails.grading_limit_on}  # fmt: skip
        for k, p in self.OVERLAYS.items():
            if getattr(bpy.context.scene, p, None) != now[k]:
                setattr(bpy.context.scene, p, now[k])

    def terrain_extent(self):
        """The outline of the terrain meshes drawn (what the ground's walls stand round), or None."""
        from . import ground_view

        try:
            area, _floor = ground_view.footprint(self)
        except Exception as e:  # never silently; the line is then said without it
            ridge_log.caught(e, "the terrain's outline for the work area's line")
            return None
        return area

    def drop_caches(self) -> None:
        super().drop_caches()
        from . import cad_view

        cad_view._FLAT.clear()  # (drawing lines kept by piece: the project is gone)
        from . import cloud_hide_view

        cloud_hide_view.reset()  # (0.105.56: the hidden areas' outlines made for this project)
        self.building_parts = {}  # (0.105.35: which building parts were drawn, to see one deleted)
        from . import solar_view

        solar_view._EXACT.clear()  # (0.105.17: an exact hours-of-sun map kept for its clearing)
        from . import snow_view

        snow_view._INDOORS_DONE.clear()  # (0.105.14: which of a building's faces are under its roof)
        cad_view._UNDER.clear()
        from . import display

        display._HIDES.clear()  # (0.105.26: what hides the contours, by the draw order)
        from . import raster_view

        raster_view.reset()  # (0.105.28: the draped rasters' materials)
        from . import hardscape_view

        hardscape_view.TOPS[0] = None  # (0.62.0: the paving's tops the terrain's edge keeps under)
        from . import stage

        stage.reset()  # (0.35: nothing the ground, the soils or the cut remembered outlives its project)
        from . import undo

        undo.forget()  # (0.53: nor what was kept for each step of Undo)
        # 0.51 (second review): what else Ridge for Blender remembers about a project's objects, in this one
        # place. Each is checked against what it was made from when it is used, so none was known to go wrong;
        # none outlives its project now. A new one is added here or to stage.reset: a test reads every module
        # for things remembered and fails for one that is in neither (test_everything_remembered_is_let_go).
        from . import analysis_view, edits, labels, linestyle, model_share, props, wetness_view

        for kept in (labels._CONTOUR_CACHE, labels._VERTEX_MEMO, edits._SAME, analysis_view.BUILT,
                     model_share._HEIGHTS, linestyle._SOURCE, wetness_view._SAVED,
                     props._LIDAR_ITEMS):  # fmt: skip
            kept.clear()  # (0.78.0: the lidar choices too)

    def forget(self):
        """Drop the session without touching Blender data (a new file is being loaded)."""
        if self.project is not None:
            try:
                merge.close(self.project)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "session.forget")
        self.project, self.mode, self.mapping, self.loaded, self._grade = None, None, {}, {}, None
        self.view_of = None  # (0.105.47: the iteration and phase the view was drawn for)
        self.drop_caches()
        self._forget_view_settings()

    def _forget_view_settings(self):
        """0.33.2 (Fen 261207): what the views were doing with the file before (a section cutting them, its
        camera) is not the next file's: "Cut in viewport" showed on with nothing cut, and ticking it did nothing."""
        self.sections.section_cutting = ""
        self.sections.section_camera = ""
        # (0.105.40: nor is its way of cutting: a project closed with the draft cut chosen left the next one opened
        # in this Blender on the draft cut too, unless its own file said otherwise. Two test files run in one
        # Blender showed it)
        self.sections.section_exact = True
        try:
            from . import section_solid, section_view

            section_view.forget()
            section_solid.LAST.update(key=None, copies=0, seconds=0.0)
        except Exception as ridge_error:  # never silently
            ridge_log.caught(ridge_error, "session.forget_view_settings")

    # ------------------------------------------------------------------ live ground snapping

    _grade = None
    _snapping = False

    def grade(self):
        """The finished-grade sampler for the active state (cached)."""
        if self._grade is None or self._grade[0] != self.sid:
            self._grade = (self.sid, GradeSampler(self.project, self.sid))
        return self._grade[1]

    def snap_to_ground(self, objects, force: bool = False) -> int:
        """Display only: put moved plants (and objects with Follow ground on) on the
        finished grade under their origin. The IFC is written on Refresh / Save.

        Only objects whose plan position changed since they were last put on this ground are
        sampled, all in one go (0.23.2, review 261204: Blender reports a "transform update" for
        every plant a constraint turns, so with Billboards on each view move re-sampled the ground
        under all 2,160 plants of Site B, one at a time: half a second per move). force: all
        of them (the Snap to ground button). Returns how many were looked up."""
        if self._snapping or not self.project:
            return 0
        self._snapping = True
        try:
            s, g, oh = self.scale, self.grade(), self.project.origin[2]
            seen = getattr(self, "_snapped_at", None)
            if seen is None or seen.get("ground") != id(g):
                seen = self._snapped_at = {"ground": id(g)}  # new ground: everything again
            todo = []
            for obj in objects:
                at = (round(obj.location.x, 6), round(obj.location.y, 6))
                # (0.58.0, Fen 261213: "the man only follows the surface after a refresh": Blender's move tool puts
                # an object's height back as it was at every step of a move, after Ridge has put it on the ground;
                # when the move ends it is where Ridge last saw it, so it was passed by, off the ground. Its height
                # is looked at too: one Ridge did not set is set again)
                was = seen.get(obj.name)
                if force or was is None or was[:2] != at or abs(was[2] - obj.location.z) > 1e-6:
                    todo.append((obj, at))
            if not todo:
                return 0
            from . import plant_looks

            plant_looks.forget_turning()  # (something stands somewhere else: looked up again)
            zs = g.sample([(at[0] / s, at[1] / s) for _obj, at in todo])
            for (obj, at), z in zip(todo, zs):
                if not np.isnan(z) and abs(obj.location.z - (z + oh) * s) > 1e-6:
                    obj.location.z = (z + oh) * s
                seen[obj.name] = (*at, obj.location.z)
            return len(todo)
        finally:
            self._snapping = False

    def records_history(self) -> bool:
        return self.mode != "bonsai"  # (0.105.15: Bonsai's model is Bonsai's to record; see history.History)

    def attach_bonsai(self):
        """Use the IFC Bonsai has open."""
        tool = bonsai_tool()
        if tool is None:
            raise RuntimeError("Bonsai is not installed or not enabled")
        model = tool.Ifc.get()
        path = tool.Ifc.get_path()
        if model is None or not path:
            raise RuntimeError("Open or save an IFC project in Bonsai first")
        self.close(keep_bonsai=True)
        self.closed_by_hand = ""
        self.project = RidgeProject(model, path)
        self.mode = "bonsai"  # (before anything asks for the history: Bonsai records its own model, 0.105.15)
        _follow_diagnostics(path)
        merge.take_snapshot(self.project, path)
        try:  # (0.33.1: "Site Ridge" is "Ridge Files"; Standalone does it in merge.open_project)
            from .ridge_core import team

            if team.move_folder(self.project):
                self.project.moved_folder = True
            _images_follow_folder(path)
        except Exception as e:  # never silently, never in the way of opening
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "renaming the project's folder to “Ridge Files”")
        self.last_saved = _mtime(path)
        if self.project.upgrade():  # a file from before phases: set up in memory, saved with the next save
            self.ifc_dirty = True
        self.mode = "bonsai"
        self.sid = states.BASE
        _remember(path, "bonsai")
        self.recovery = self.recovery_prompt(path)
        self.cad.refresh_cad()  # linked drawings read again where they changed (0.19)
        self._share_models()
        self.overlays_from_file()
        self.build_view()

    def _reattach_bonsai(self, path):
        """After Bonsai reloaded the file in this same Blender session: point Ridge at the new
        model and update the Ridge tree in place (nothing is rebuilt from scratch)."""
        tool = bonsai_tool()
        self.project = RidgeProject(tool.Ifc.get(), path)
        self.drop_caches()  # (nothing kept from the model Bonsai let go of)
        merge.take_snapshot(self.project, path)
        if self.project.upgrade():
            self.ifc_dirty = True
        self._grade = None

    def _share_models(self) -> str:
        """0.33.1: an older file's copies of one plant model turned into one shared model (said)."""
        import time

        from .ridge_core import log as ridge_log

        try:
            said = _share_models_note(self)
        except Exception as e:  # never silently, never in the way of opening
            ridge_log.caught(e, "sharing the plant models")
            return ""
        if said:
            ridge_log.note(said)
            self.last_result = ("INFO", said, time.time())
        return said

    def close(self, keep_bonsai=False):
        """Remove the Ridge tree and close the project."""
        clear_view()
        if self.project is not None:
            merge.close(self.project)
            if not self.saving and not self.busy:  # (a background save or refresh still uses it)
                self.project.release()
        self.project, self.mode, self.mapping, self.loaded, self._grade = None, None, {}, {}, None
        self.view_of = None  # (0.105.47: the iteration and phase the view was drawn for)
        self.drop_caches()
        self._forget_view_settings()
        try:
            bpy.context.scene.pop("ridge_path", None)
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "session.close")

    # ------------------------------------------------------------------ states

    # state_name, set_state, new_state, promote and flatten_to are HostSession's: the same
    # in both apps.

    def show(self):
        """Redraw the active state: update the Ridge tree in place."""
        self.build_view()

    def has_pending_edits(self) -> bool:
        return bool(self.pending_edits())

    def keep_edits(self) -> bool:
        """(The session's own comes first of its parts: this one is the app's, `EditsMixin.keep_edits`.)"""
        from .edits import EditsMixin

        return EditsMixin.keep_edits(self)

    # ------------------------------------------------------------------ view

    @ridge_log.hang_watched("Refresh")
    def refresh(
        self, moved_out: str = "delete", upstream: str | None = None, progress=None, for_save: bool = False
    ) -> dict:
        """Apply edits, rebuild this phase's terrain, re-drape and redraw. upstream "previous"
        or "all" rebuilds the starting terrain first. progress: fn(percent, text)."""
        import time

        from .ridge_core.progress import Progress

        t0 = time.perf_counter()
        progress = Progress.of(progress)
        if self.precision.precision_pending:  # (0.79.0: Terrain Mode and Precision are drawn from this Refresh on)
            self._background = None
        progress(0, "Applying edits")
        try:  # (0.105.39: what was waiting, written before it is applied: a Refresh that moves 648 trees says so)
            waiting = {k: v for k, v in self.pending_edits().items() if v}
            if waiting:
                ridge_log.started(f"applying edits: {waiting}")
        except Exception as e:  # never in the way of the Refresh
            ridge_log.caught(e, "saying what was waiting before Refresh")
        edits = self.apply_edits(moved_out)
        self.alignments.pending_lines = {}  # (applied now: the stations read the IFC again)
        prefs = _preferences()
        if prefs is not None:
            self.recovery_copies = bool(prefs.recovery_copy)
        # for_save: the IFC is about to be written anyway, so no recovery copy first
        # the recovery copy is written later, while Blender is idle, not while you wait (0.8.7)
        report = self.core_refresh(upstream=upstream, progress=progress.part(0.05, 0.8), recovery=False)
        if not for_save:
            self.recovery_when_idle()
        self._forget_deleted_in_bonsai()
        self._sync_bonsai_base_positions()
        progress(0.8, "Drawing the terrain")
        redrawn = self.redraw_if_needed(edits, report)
        if report.get("water"):  # (0.98.0: worked out at Refresh, drawn again)
            from . import water_view

            try:
                water_view.build(self)
            except Exception as e:  # never silently
                ridge_log.caught(e, "drawing the water after Refresh")
        self.refresh_sentence(edits, report, time.perf_counter() - t0, redrawn)
        if redrawn:  # (0.56.3: each step of the view's seconds, in the rolling diagnostics)
            from . import stage

            ridge_log.note(f"The view after that Refresh: {stage.times_said()}")
        progress.done("Done")
        return {"edits": edits, **report}

    def redraw_if_needed(self, edits, report) -> bool:
        """Draw the view again after a Refresh, unless nothing it shows changed (0.24.0: a Refresh
        with nothing changed rebuilt every object, 22 s on Site B). Returns whether it drew."""
        if self.redraw_needed(edits, report):
            self.build_view()
            return True
        from . import ui

        ui.changed()  # (the panels look again: out-of-date marks, timings)
        return False

    def background_allowed(self) -> bool:
        """Whether Refresh may run in the background: never, from 0.56.3 (the review of 0.56). The preference is
        gone. While a Refresh thread writes the IFC, Blender's own Ctrl+S started a second Refresh and a save on
        the main thread, and six timers and the General panel's header went on reading the model; hiding the
        panel covered only the panel. `refresh_in_background` stays for what calls it by hand (its tests); to
        offer it again the panel and the timers must draw from a snapshot taken on Blender's own thread."""
        return False

    def refresh_in_background(self, upstream=None, on_done=None, interval=0.2, moved_out="delete"):
        """Refresh with the terrain worked out in a background thread (Fen 0.9.0: "run the Refresh
        calculation in the background so the interface stays usable"). Edits are applied first,
        here; the drawing is done after, here (Blender's data is only touched on its own thread).
        Meanwhile Ridge's panel shows the progress and its buttons wait; nothing else reads the IFC.
        on_done(report or None, error or None) is called on Blender's thread at the end."""
        import threading
        import time

        from .ridge_core.progress import Progress

        if self.busy:
            raise RuntimeError("Ridge is still busy with the previous Refresh")
        edits = self.apply_edits(moved_out)
        prefs = _preferences()
        if prefs is not None:
            self.recovery_copies = bool(prefs.recovery_copy)
        state = {"pct": 0.0, "text": "Refreshing", "report": None, "error": None, "t0": time.perf_counter()}

        def told(pct, text=None):
            state["pct"] = pct if pct > 1 else pct * 100
            if text:
                state["text"] = text

        def work():
            try:
                state["report"] = self.core_refresh(upstream=upstream, progress=Progress.of(told), recovery=False)
            except BaseException as e:  # given back on Blender's thread
                state["error"] = e

        self.busy = "Refreshing"
        thread = threading.Thread(target=work, name="Ridge refresh", daemon=True)
        self._bg_refresh = (thread, state)
        thread.start()

        def poll():
            if thread.is_alive():
                self.busy = f"Refreshing {state['pct']:.0f}%: {state['text']}"
                _redraw_panels()
                return interval
            self.busy = ""
            if state["error"] is not None:
                ridge_log.caught(state["error"], "background refresh")
                self.last_result = ("ERROR", f"Refresh failed: {state['error']}", time.time())
                _redraw_panels()
                if on_done:
                    on_done(None, state["error"])
                return None
            try:
                self.recovery_when_idle()
                self._forget_deleted_in_bonsai()
                self._sync_bonsai_base_positions()
                redrawn = self.redraw_if_needed(edits, state["report"])
                seconds = time.perf_counter() - state["t0"]
                report = {"edits": edits, **state["report"], "seconds": seconds}
                self.refresh_sentence(edits, state["report"], seconds, redrawn)
            except Exception as e:
                ridge_log.caught(e, "background refresh: drawing")
                report, err = None, e
            else:
                err = None
            _redraw_panels()
            if on_done:
                on_done(report, err)
            from . import undo

            undo.done("Refresh")  # (0.53: the Refresh that ran in the background is one step, now that it is drawn)
            return None

        bpy.app.timers.register(poll, first_interval=interval)
        return thread

    def _sync_bonsai_base_positions(self):
        """Keep Bonsai's (hidden) plant objects at their Base positions so that
        Bonsai never writes a stale placement back on save."""
        if self.mode != "bonsai":
            return
        tool = bonsai_tool()
        s = self.scale
        for el in plants.plants(self.project):
            obj = tool.Ifc.get_object(el) if tool else None
            if obj is not None and el.ObjectPlacement is not None:
                x, y, z = plants.plant_xyz(el)
                obj.location = (x * s, y * s, z * s)

    def _forget_deleted_in_bonsai(self) -> int:
        """Bonsai mode: remove Bonsai objects whose IFC element Ridge has deleted.

        Refreshing replaces derived elements (proposed tiles, earthworks). Bonsai
        keeps Blender objects linked to the old ones, and its save would fail
        trying to sync their placements ('Instance #N not found'). Ridge unlinks
        them with Bonsai's own Ifc.unlink and deletes them; they are hidden
        derived objects, so nothing the user sees is lost."""
        tool = bonsai_tool()
        if self.mode != "bonsai" or tool is None:
            return 0
        model, gone = self.project.model, []
        for obj in list(bpy.data.objects):
            try:
                el_id = tool.Blender.get_object_bim_props(obj).ifc_definition_id
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "session._forget_deleted_in_bonsai")
                continue
            if not el_id:
                continue
            try:
                model.by_id(el_id)
            except RuntimeError:
                gone.append(obj)
        for obj in gone:
            try:
                tool.Ifc.unlink(obj=obj)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "session._forget_deleted_in_bonsai")
            bpy.data.objects.remove(obj, do_unlink=True)
        return len(gone)

    saving = False
    busy = ""  # what Ridge is doing in the background ("Refreshing 42%: …"), '' when idle (0.9.0)

    def save_in_background(self):
        """Write the IFC on a background thread so Blender stays responsive (standalone
        mode). Refresh and edits wait until the write finishes; the panel shows progress."""
        import threading
        import time

        if self.mode != "standalone" or self.saving:
            return self.save()
        self.saving = True
        result = {}

        def work():
            try:
                result["r"] = merge.save(self.project)
            except Exception as e:  # reported when finished
                result["e"] = e

        t = threading.Thread(target=work, daemon=True)
        t.start()

        def poll():
            if t.is_alive():
                return 0.25
            self.saving = False
            if "e" in result:
                print(f"Ridge: background save failed: {result['e']}")
                from .ops import _remember_result

                _remember_result("ERROR", f"Background save failed: {result['e']}. Use Save to try again.")
            else:
                self.ifc_dirty = False
                self.last_saved = time.time()
                self.saved_over_recovery()
                print("Ridge: IFC saved")
            return None

        bpy.app.timers.register(poll, first_interval=0.25)
        return "saving"

    RECOVERY_IDLE = 20.0  # seconds after the last Refresh before the recovery copy is written

    def recovery_when_idle(self) -> None:
        """RDG report (0.8.6): a Refresh took 15-24 s; writing the recovery copy was a large part
        of it. It is written once Blender has been left alone for RECOVERY_IDLE seconds after a
        Refresh (and only when one is due), so a Refresh no longer waits for it."""
        import time

        self._last_refresh = time.monotonic()
        if getattr(self, "_recovery_timer", False):
            return

        self._recovery_timer = True
        bpy.app.timers.register(self.recovery_tick, first_interval=self.RECOVERY_IDLE)

    def recovery_tick(self):
        """The idle timer: write the recovery copy once Blender has been idle long enough
        (returns the seconds to wait again, or None when done)."""
        import time

        if self.project is None or self.saving:
            self._recovery_timer = False
            return None
        if self.busy:  # a Refresh in the background: wait for it
            return 2.0
        wait = self.RECOVERY_IDLE - (time.monotonic() - getattr(self, "_last_refresh", 0.0))
        if wait > 0:
            return wait
        self._recovery_timer = False
        if self.ifc_dirty and self.recovery_due():
            self.write_recovery()
        return None

    @ridge_log.hang_watched("Save")
    def save(self, keep_mine: bool = False, progress=None) -> str:
        """Refresh, then save the IFC (merging if another app saved it), and keep the emergency
        export up to date when that preference is on. keep_mine: the file changed on disk and
        can't be combined (merge.MergeUnavailable); save this version over it, the one on disk
        kept as a backup."""
        self.keep_mine = keep_mine
        self._save_progress = progress  # (0.105.39: Save's Refresh says how far it is, as Refresh's own does)
        try:
            result = self._save()
        finally:
            self.keep_mine = False
            self._save_progress = None
        self.saved_over_recovery()  # (Fen 261213: the unsaved-work note stayed after saving)
        prefs = _preferences()
        if prefs is not None:
            self.eject_on_save = bool(prefs.eject_on_save)
        from .display import contour_interval

        self.eject_note = self.emergency_export_after_save(contour_interval=contour_interval())  # "" unless on
        return result

    def _write(self) -> str:
        """merge.save, or (Keep mine) merge.overwrite."""
        if getattr(self, "keep_mine", False):
            merge.overwrite(self.project)
            return "kept"
        return merge.save(self.project)

    def _save(self) -> str:
        from .ridge_core.progress import Progress

        progress = Progress.of(getattr(self, "_save_progress", None))
        self.refresh(for_save=True, progress=progress.part(0.0, 0.9))
        progress(0.9, "Saving the IFC")
        import time

        if self.mode == "standalone":
            result = self._write()
            self.ifc_dirty = False
            self.last_saved = time.time()
            if result == "merged":  # someone else's changes came in: draw them
                self.build_view()
            else:  # (0.23.2: Refresh just drew this very model; drawing it again doubled every Save)
                from . import ui

                ui.changed()
            return result
        tool = bonsai_tool()
        path = str(self.project.path)
        if merge.changed_on_disk(self.project, path):
            result = self._write()  # writes merged file; raises on conflict
            sid = self.sid
            reload_bonsai_in_place(self.project, path)  # Bonsai reads the merged file; same .blend
            self._reattach_bonsai(path)
            if sid in {s["id"] for s in self.state_list(all_phases=True)}:
                self.sid = sid
            self.ifc_dirty = False
            self.build_view()
            return result
        del tool
        self._forget_deleted_in_bonsai()
        if Path(path).exists():
            self.project.keep_backup(Path(path))  # Bonsai writes the file itself: keep the version it replaces
        bpy.ops.bim.save_project()
        self.project.clear_recovery()
        merge.take_snapshot(self.project, path)
        self.ifc_dirty = False
        self.last_saved = time.time()
        return "written"

    def save_as_file(self, path):
        """Save IFC as… (RDG request 0.8.5): refresh, write the project to path (its DEM and point
        clouds still found from there) and carry on in it. With Bonsai, Bonsai is pointed at the new
        file too, so its own saves go there."""
        self.refresh(for_save=True)
        out = self.save_as(path)
        if self.mode != "standalone":
            try:
                from bonsai.bim.ifc import IfcStore

                IfcStore.path = str(out)
                bpy.context.scene.BIMProperties.ifc_file = str(out)
            except Exception as e:  # say it: Bonsai's next own save would go to the old file
                ridge_log.caught(e, "pointing Bonsai at the file saved as")
                raise RuntimeError(
                    f"Saved as {out}, but Bonsai couldn't be pointed at it: close and reopen that file in Bonsai"
                ) from e
        _remember(out, self.mode)
        self.build_view()
        return out

    def reload(self):
        """Re-read the IFC from disk, keeping every 3D viewport's view and settings
        (position, rotation, zoom, clipping, gizmos, overlays, shading) and the scene's
        tool settings (snapping, pivot ...) as they were."""
        views = (_capture_views(), _capture_settings())
        sid, path, mode = self.sid, str(self.project.path), self.mode
        if mode == "standalone":
            merge.close(self.project)
            self.project = merge.open_project(path)  # the Ridge tree is kept and updated in place
            self._grade = None
        else:
            # Bonsai reloads into this same .blend (no new file, no settings reset)
            reload_bonsai_in_place(self.project, path)
            self._reattach_bonsai(path)
        if sid not in {s["id"] for s in self.state_list(all_phases=True)}:
            sid = states.BASE
        self.sid = sid
        self.build_view()
        _restore_views_later(views)  # belt and braces: Bonsai may still touch the view on timers

    def true_coordinates(self, location) -> tuple:
        """(E, N, elevation) in the project CRS for a Blender location (meters)."""
        s = self.scale
        e, n = self.project.to_map_xy(location[0] / s, location[1] / s)  # (map scale: 0.11.1)
        return (e, n, location[2] / s)  # Z is already true elevation

    def ground_at(self, location):
        """Finished-grade elevation (project units, true) under a Blender location."""
        s, oh = self.scale, self.project.origin[2]
        z = GradeSampler(self.project, self.sid).sample([(location[0] / s, location[1] / s)])[0]
        return None if np.isnan(z) else z + oh


# ---------------------------------------------------------------------- helpers

SESSION = RidgeBlenderSession()


_SYNCING = [False]
_ITEMS = []  # Blender requires dynamic enum item strings to stay referenced


def state_items(self, ctx):
    """Dynamic items for the state dropdown."""
    global _ITEMS
    from .enum_items import keep

    # (0.105.39, seen in a real window with the real Bonsai: asked with no project open, it raised in Blender's
    # console at every redraw)
    listed = SESSION.state_list() if SESSION.project is not None else []
    _ITEMS = [(st["id"], st["name"], "") for st in listed] or [("base", "Base", "")]
    return keep("state", _ITEMS)


def on_state_prop(self, ctx):
    """Dropdown changed by the user: show that state."""
    if _SYNCING[0] or SESSION.project is None:
        return
    sid = self.ridge_state
    if sid == SESSION.sid:
        return
    from .props import _refresh_first

    _refresh_first()  # (0.81.0: edits applied first, then the switch)
    try:
        SESSION.set_state(sid)
    except RuntimeError as e:
        print(f"Ridge: {e}")
        _sync_state_prop()  # put the dropdown back


def _sync_state_prop():
    """Make the dropdown show the active state (after opening, switching, promoting)."""
    sc = bpy.context.scene
    if SESSION.project is None or not hasattr(sc, "ridge_state"):
        return
    _SYNCING[0] = True
    try:
        sc.ridge_state = SESSION.sid
    except TypeError:
        pass
    finally:
        _SYNCING[0] = False


_VIEW_PROPS = (
    "view_location",
    "view_rotation",
    "view_distance",
    "view_perspective",
    "view_camera_zoom",
    "view_camera_offset",
)
_SPACE_PROPS = ("clip_start", "clip_end", "lens", "lock_camera", "use_local_camera")


def _rna_snapshot(obj) -> dict:
    """Every plain editable setting of a Blender struct (no pointers or collections)."""
    out = {}
    for prop in obj.bl_rna.properties:
        if prop.is_readonly or prop.identifier == "rna_type" or prop.type in ("POINTER", "COLLECTION"):
            continue
        try:
            v = getattr(obj, prop.identifier)
        except AttributeError:
            continue
        if isinstance(v, set):
            v = set(v)
        elif hasattr(v, "__len__") and not isinstance(v, str):
            v = tuple(v)
        out[prop.identifier] = v
    return out


def _rna_restore(obj, values: dict) -> None:
    for k, v in values.items():
        try:
            if getattr(obj, k) != v:
                setattr(obj, k, v)
        except (AttributeError, TypeError, ValueError, ReferenceError):
            continue


def _capture_settings() -> dict:
    """Scene tool settings (snapping, pivot, proportional editing ...)."""
    sc = bpy.context.scene
    return {"scene": sc.name, "tools": _rna_snapshot(sc.tool_settings)} if sc else {}


def _restore_settings(settings) -> None:
    if not settings:
        return
    sc = bpy.data.scenes.get(settings["scene"]) or bpy.context.scene
    if sc is not None:
        _rna_restore(sc.tool_settings, settings["tools"])


def _capture_views() -> list:
    """Every 3D viewport's view in every screen (workspace), keyed by screen name and area
    position, so it survives Bonsai rebuilding the screens on reload."""
    out = []
    for screen in bpy.data.screens:
        for ai, area in enumerate(screen.areas):
            if area.type != "VIEW_3D":
                continue
            sp = area.spaces.active
            r = sp.region_3d
            if r is None:
                continue
            view = {
                k: (getattr(r, k).copy() if hasattr(getattr(r, k), "copy") else getattr(r, k)) for k in _VIEW_PROPS
            }
            space = {
                "space": _rna_snapshot(sp),  # gizmos, clipping, lens, header and sidebar ...
                "overlay": _rna_snapshot(sp.overlay),
                "shading": _rna_snapshot(sp.shading),
            }
            out.append((screen.name, ai, view, space, sp.shading.type))
    return out


def _restore_views(views) -> None:
    for screen_name, ai, view, space, shading in views:
        screen = bpy.data.screens.get(screen_name)
        try:
            area = screen.areas[ai]
            if area.type != "VIEW_3D":
                continue
            sp = area.spaces.active
            sp.shading.type = shading
            _rna_restore(sp, space["space"])
            _rna_restore(sp.overlay, space["overlay"])
            _rna_restore(sp.shading, space["shading"])
            for k, v in view.items():
                setattr(sp.region_3d, k, v)
            area.tag_redraw()
        except (AttributeError, IndexError, TypeError, ReferenceError):
            continue


def _restore_views_later(views) -> None:
    """Restore now and again after deferred loading steps (Bonsai finishes some on timers).
    views: (viewports, tool settings) from _capture_views() and _capture_settings()."""
    viewports, settings = views

    def restore():
        _restore_views(viewports)
        _restore_settings(settings)

    restore()
    for delay in (0.2, 1.0, 3.0):
        bpy.app.timers.register(restore, first_interval=delay, persistent=True)


def _follow_diagnostics(path) -> None:
    """0.35: the project's rolling diagnostics file, in Ridge Files beside it (ridge_core.log.follow)."""
    from .ridge_core import team

    team.follow_diagnostics(path)


def _preferences():
    """Ridge's add-on preferences, or None when Blender has none for it (running as a module in tests)."""
    addon = bpy.context.preferences.addons.get(__package__)
    return getattr(addon, "preferences", None)


def _mtime(path):
    import os

    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def bonsai_other_file() -> str:
    """The file Bonsai has loaded in this Blender file when it is not the project Ridge has open ("" when Bonsai
    has none, the same one, or there is no Bonsai): the name of a project left behind in a .blend (0.105.39)."""
    from .ridge_core import util

    if SESSION.project is None:
        return ""
    try:
        tool = bonsai_tool()
        path = str(tool.Ifc.get_path() or "") if tool is not None and tool.Ifc.get() is not None else ""
    except Exception as e:  # never in the way of the panel
        ridge_log.caught(e, "asking Bonsai which file it has loaded")
        return ""
    if not path or util.file_name(path) == util.file_name(str(SESSION.project.path)):
        return ""
    return util.file_name(path)


def bonsai_let_go() -> str:
    """Bonsai's own link to an IFC taken out of this Blender file (0.105.39, Fen 261223: the old project that came
    back "like a ghost"): Bonsai forgets the file it has loaded, its kept path in every scene is emptied, and its
    own drawing of that file (its IfcProject collections) is removed. No IFC on disk is touched, and Ridge's
    project stays as it is. Returns what was done, in words."""
    was = bonsai_other_file()
    done = []
    try:
        from bonsai.bim.ifc import IfcStore

        IfcStore.purge()
        done.append("Bonsai let go of " + (was or "its file"))
    except Exception as e:  # never silently
        ridge_log.caught(e, "having Bonsai let go of its file")
    n = 0
    for sc in bpy.data.scenes:
        props = getattr(sc, "BIMProperties", None)
        if props is not None and getattr(props, "ifc_file", ""):
            try:
                props.ifc_file = ""
                n += 1
            except Exception as e:  # never silently
                ridge_log.caught(e, "emptying Bonsai's kept path")
    if n:
        done.append("its kept path emptied")
    cols = [c for c in bpy.data.collections if c.name.startswith("IfcProject/")]
    for col in cols:
        _remove_collection_tree(col)
    if cols:
        done.append("its drawing removed")
    if not done:
        return "Nothing of Bonsai's to let go"
    return "; ".join(done) + ". Save this Blender file to keep it so"


def remember_from_blend() -> None:
    """The project's path from this .blend's folder, kept beside its whole path (0.105.37): what another computer
    finds it by. Kept when the project is opened and again each time the .blend is saved (a .blend not yet saved
    has no folder)."""
    sc = bpy.context.scene
    path, blend = sc.get("ridge_path"), bpy.data.filepath
    if not path or not blend:
        return
    from .ridge_core import util

    try:
        rel = util.portable_rel(str(path), os.path.dirname(blend))
    except ValueError:  # (another drive: no way from one to the other)
        rel = ""
    if sc.get("ridge_path_rel") != rel:
        sc["ridge_path_rel"] = rel


def _remember(path, mode):
    """Store the project link in the .blend so the panel can offer to reconnect."""
    sc = bpy.context.scene
    if sc.get("ridge_path") is None and not sc.get("ridge_switches_set"):
        # the first Ridge project in this file (0.42, Fen 261209): Terrain Analysis off until it is turned on; a
        # file that already had a project keeps its switches as they were saved
        from . import switches
        from .ridge_core import panel

        for key in panel.SWITCH_OFF_AT_FIRST:
            try:
                setattr(sc, switches.prop(key), False)
            except Exception as e:  # never in the way of opening
                ridge_log.caught(e, f"switching {key} off in a new file")
    sc["ridge_switches_set"] = 1
    sc["ridge_path"], sc["ridge_mode"] = str(path), mode
    remember_from_blend()
    place_sun()
    quiet_bonsai_warning(sc)


def place_sun() -> str:
    """Sun Position's location (World > Location) set to the project's center (0.42, Fen 261209: "Can these
    automatically be assigned to the center of the 'project' in Ridge?"). The latitude and longitude are the
    IfcSite's, which QGIS works out and writes (Blender can't convert the project's coordinate system). Returns
    what was done, in plain words ("" when Sun Position is not there)."""
    project = SESSION.project
    sp = getattr(bpy.context.scene, "sun_pos_properties", None)
    if project is None or sp is None:
        return ""
    try:
        at = project.site_latlon()
        if at is None:
            return "No latitude and longitude in this project yet: save it once in QGIS"
        if abs(sp.latitude - at[0]) > 1e-7 or abs(sp.longitude - at[1]) > 1e-7:
            sp.latitude, sp.longitude = at
        return f"Sun Position is at the project's center: {project.latlon_text()}"
    except Exception as e:  # never in the way of opening
        ridge_log.caught(e, "setting Sun Position's location")
        return ""


def quiet_bonsai_warning(scene=None) -> bool:
    """Bonsai's "Your model may be outdated" put away (0.105.15, Fen 261222: "Bonsai always seems to throw this
    error. Any way to get that to stop?"). Bonsai shows it whenever a saved .blend that had an IFC loaded in it is
    opened, because the objects in the .blend may no longer match the IFC. With a Ridge project open they do: Ridge
    draws its view from the IFC each time. Only then, and only Bonsai's own switch for it. Returns whether it was
    showing."""
    scene = scene if scene is not None else bpy.context.scene
    props = getattr(scene, "BIMProperties", None)
    if SESSION.project is None or props is None or not getattr(props, "has_blend_warning", False):
        return False
    try:
        props.has_blend_warning = False
        return True
    except Exception as e:  # never in the way of opening
        ridge_log.caught(e, "putting away Bonsai's outdated-model warning")
        return False


def sun_to_season(day, sp=None) -> bool:
    """Sun Position's date set to the season's day (0.105.15, Fen 261222: "could the season drag bar also change
    the Sun Position season to match, so the actual sun changes too?"): its month and day, or its day of the year
    when that is how it is set; its year and time of day as they are. Returns whether anything was set (False:
    Sun Position is not there, or is there already)."""
    from .ridge_core import panel, plantlife

    sp = sp if sp is not None else getattr(bpy.context.scene, "sun_pos_properties", None)
    if sp is None:
        return False
    try:
        day = min(max(int(day), 1), 365)
        if getattr(sp, "use_day_of_year", False):
            if int(sp.day_of_year) == day:
                return False
            sp.day_of_year = day
            return True
        month, dom = panel.date_parts(plantlife.day_text(day))
        if not month or (int(sp.month), int(sp.day)) == (month, dom):
            return False
        sp.month, sp.day = month, dom
        return True
    except Exception as e:  # never in the way of the season
        ridge_log.caught(e, "setting Sun Position's date to the season's")
        return False


# Elements Ridge draws itself; Bonsai never loads them (option C). Bonsai keeps
# everything its tools are for: buildings, structures, annotations, drawings.
BLACKLIST_RIDGE = (
    "IfcGeographicElement, PredefinedType=TERRAIN + "
    "IfcGeographicElement, PredefinedType=VEGETATION + "
    "IfcElement, Ridge_Object.RidgeKind=Object + "
    "IfcEarthworksCut + IfcEarthworksFill + "
    "IfcAnnotation, Ridge_TinInput.RidgeKind=TinInput + "
    "IfcAnnotation, Ridge_Operation.RidgeKind=TIN"
)


def reload_bonsai_in_place(project, path):
    """Reload the IFC in Bonsai without starting a new Blender file: Bonsai's objects for
    the old file are removed, then the file is loaded again with Ridge's blacklist."""
    tool = bonsai_tool()
    if tool is None:
        raise RuntimeError("Bonsai is not installed or not enabled")
    gone = []
    for el in list(project.model.by_type("IfcProduct")) + list(project.model.by_type("IfcTypeProduct")):
        obj = tool.Ifc.get_object(el)
        if obj is not None:
            gone.append(obj)
    for obj in gone:
        try:
            tool.Ifc.unlink(obj=obj)
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "session.reload_bonsai_in_place")
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except ReferenceError:
            pass
    for col in [c for c in bpy.data.collections if c.name.startswith("IfcProject/")]:
        _remove_collection_tree(col)
    try:  # forget the old file so Bonsai reads the one on disk
        from bonsai.bim.ifc import IfcStore

        IfcStore.purge()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "session.reload_bonsai_in_place")
    _load_bonsai_filtered(path, fresh=False)


def _remove_collection_tree(col):
    for child in list(col.children):
        _remove_collection_tree(child)
    for obj in list(col.objects):
        if not obj.get("ridge_guid"):
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(col)


def _load_bonsai_filtered(path, fresh=True):
    """Bonsai's advanced load with Ridge's blacklist (Ridge draws terrain, plants, objects)."""
    tool = bonsai_tool()
    kw = {} if fresh else {"should_start_fresh_session": False}
    bpy.ops.bim.load_project(filepath=str(path), is_advanced=True, **kw)
    props = tool.Project.get_project_props()
    props.filter_mode = "BLACKLIST"
    props.filter_query = BLACKLIST_RIDGE
    _object_mode()
    with _no_bonsai_camera(not fresh):
        bpy.ops.bim.load_project_elements()


def _object_mode() -> None:
    """Object mode before Bonsai loads (it selects everything, which only works in Object mode)."""
    obj = bpy.context.view_layer.objects.active if bpy.context.view_layer else None
    if obj is None or obj.mode == "OBJECT":
        return
    try:
        bpy.ops.object.mode_set(mode="OBJECT")
    except Exception as ridge_error:  # (no 3D view to switch in): no active object instead
        ridge_log.caught(ridge_error, "session._object_mode")
        bpy.context.view_layer.objects.active = None


class _no_bonsai_camera:
    """Bonsai's load frames the view at the end by selecting everything, which fails when the
    load runs into an open file (Fen 261201: "Operator bpy.ops.object.select_all.poll() failed,
    context is incorrect"; the load stopped there). Into his own file it is left out: the file's
    own view is kept, and nothing can stop the load there."""

    def __init__(self, on: bool):
        self.on, self.saved = on, None

    def __enter__(self):
        if not self.on:
            return self
        try:
            from bonsai.bim import import_ifc

            cls = import_ifc.IfcImportSettings
            self.saved = cls.__dict__.get("factory")
            real = cls.factory

            def factory(*args, **kw):
                settings = real(*args, **kw)
                settings.should_setup_viewport_camera = False
                return settings

            cls.factory = staticmethod(factory)
        except Exception as ridge_error:  # (another Bonsai: its own load, as before)
            ridge_log.caught(ridge_error, "session._no_bonsai_camera")
            self.saved = None
        return self

    def __exit__(self, *exc):
        if self.saved is not None:
            from bonsai.bim import import_ifc

            import_ifc.IfcImportSettings.factory = self.saved
        return False


def open_in_bonsai_without_terrain(path):
    """Load in Bonsai with terrain tiles filtered out (Ridge draws terrain itself),
    then attach. Uses Bonsai's advanced load with a blacklist query."""
    tool = bonsai_tool()
    if tool is None:
        raise RuntimeError("Bonsai is not installed or not enabled")
    import time

    t0 = time.time()
    # into this Blender file (Fen 261201: his template's sun, world and shading kept; Bonsai's fresh
    # session started a new file): only a file that already holds an IFC in Bonsai starts fresh
    try:
        loaded = tool.Ifc.get() is not None
    except Exception:  # (an older Bonsai: as before)
        loaded = True
    _load_bonsai_filtered(path, fresh=loaded)
    t1 = time.time()
    SESSION.attach_bonsai()
    SESSION.timings = {"bonsai_load_s": round(t1 - t0, 1), "ridge_view_s": round(time.time() - t1, 1)}


def _set_scene_units(project):
    us = bpy.context.scene.unit_settings
    if project.length_unit.is_metric:
        us.system, us.length_unit = "METRIC", "METERS"
    else:
        us.system, us.length_unit = "IMPERIAL", "FEET"
    us.scale_length = 1.0


def _collection(name, parent):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    if col.name not in [c.name for c in parent.children]:
        parent.children.link(col)
    return col


def clear_view():
    """Remove the Ridge tree (and any older layout)."""
    from . import view

    view.remove_tree()
    for name in ("Ridge Terrain", "Ridge Plants", "Ridge Pads", VIEW):  # layout from v0.2 and earlier
        col = bpy.data.collections.get(name)
        if col is not None:
            for obj in list(col.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)


def _redraw_panels():
    """Redraw the 3D views' side panels (the progress of a background Refresh)."""
    wm = bpy.context.window_manager
    for win in getattr(wm, "windows", []):
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _share_models_note(session) -> str:
    from . import model_share

    return model_share.consolidate(session)


def _images_follow_folder(path) -> int:
    """0.33.1: pictures this .blend reads from "Site Ridge" read from "Ridge Files" (renamed at open)."""
    from pathlib import Path

    from .ridge_core import team

    old, new = str(team.old_folder(path)), str(team.folder(path, make=False))
    if not Path(new).is_dir():
        return 0
    n = 0
    for img in bpy.data.images:
        fp = bpy.path.abspath(img.filepath) if img.filepath else ""
        if fp.startswith(old + "/") or fp.startswith(old + "\\"):
            img.filepath = new + fp[len(old) :]
            try:
                img.reload()
            except RuntimeError:
                pass
            n += 1
    return n
