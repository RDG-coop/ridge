"""Operators. Each wraps one session method and reports errors in Blender."""

from __future__ import annotations

import os
import platform
import traceback

import bpy
import numpy as np
from bpy.props import EnumProperty, StringProperty

from .enum_items import kept
from .ridge_core import log as ridge_log
from .session import SESSION, bonsai_tool


def _remember_result(kind, msg):
    """Keep the last result in the panel: Blender's status bar only shows it for a moment."""
    import time

    SESSION.last_result = (kind, msg, time.time())
    from . import ui

    ui.changed()  # (the panels' remembered values worked out again)
    _redraw()


def _redraw():
    for win in getattr(bpy.context.window_manager, "windows", []):
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _ok(op, msg):
    op.report({"INFO"}, msg)
    _remember_result("INFO", msg)
    return {"FINISHED"}


def _fail(op, e):
    from .ridge_core.merge import MergeConflict, MergeUnavailable

    if isinstance(e, str):  # what an operator says in plain words (0.42: it was treated as an error caught)
        op.report({"ERROR"}, e)
        _remember_result("ERROR", e)
        return {"CANCELLED"}

    if isinstance(e, MergeUnavailable):  # RDG report 0.8.6: a choice, not a dead end
        msg = f"{e} Nothing was saved."
        op.report({"WARNING"}, msg)
        _remember_result("ERROR", msg)

        def menu(self, ctx):
            self.layout.label(text="The file was saved elsewhere since you opened it")
            self.layout.operator("ridge.save_keep_mine", icon="FILE_TICK")
            self.layout.operator("ridge.reload", text="Take theirs (reload; your unsaved edits are lost)",
                                 icon="FILE_REFRESH")  # fmt: skip

        if not bpy.app.background and bpy.context.window is not None:  # no window: the report says it
            try:
                bpy.context.window_manager.popup_menu(menu, title="Ridge: save", icon="ERROR")
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "ops._fail popup")
        return {"CANCELLED"}
    if isinstance(e, MergeConflict):
        n = len(e.report.get("conflicts", []))
        op.report(
            {"ERROR"},
            f"Merge conflict: {n} change(s) also edited elsewhere. Nothing saved. Reload to take the other version.",
        )
        _remember_result("ERROR", f"Merge conflict: {n} change(s) also edited elsewhere. Nothing saved.")
    else:
        traceback.print_exc()
        from .ridge_core.sources import SourceMissing

        if isinstance(e, SourceMissing) and not bpy.app.background and bpy.context.window is not None:
            # (0.105.23, Fen 261222: "its not clear where I reconnect it": the way to mend it, with the message)
            def mend(self, ctx):
                if SESSION.project is not None and SESSION.dem_trouble() == "changed":
                    self.layout.operator("ridge.use_dem_anyway", icon="CHECKMARK")
                self.layout.operator("ridge.locate_dem", icon="FILEBROWSER")

            try:
                bpy.context.window_manager.popup_menu(mend, title="Ridge: the project's DEM", icon="ERROR")
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "ops._fail popup")
        # (0.105.21, Fen 261222: "ValueError: Every species ..."): what Ridge says to the person, its words alone;
        # a fault in the code keeps its kind, so it is seen to be one
        said = ridge_log.said(e)
        op.report({"ERROR"}, str(e) if said else f"{e.__class__.__name__}: {e}")
        _remember_result("ERROR", str(e))
        # where it happened, in Copy diagnostics' handled problems (Fen 261125: a bare
        # "'NoneType' object has no attribute 'by_type'" said nothing of where)
        ridge_log.caught(e, getattr(op, "bl_idname", type(op).__name__))
    return {"CANCELLED"}


def _ifcmerge_found() -> str:
    from .ridge_core import merge

    try:
        return " ".join(merge.find_ifcmerge())
    except FileNotFoundError:
        return "not found (a save after another app's save offers Keep mine / Take theirs)"


def _need_project(cls):
    # (and not while a Refresh runs in the background: the IFC is left to it, 0.9.0)
    cls.poll = classmethod(lambda c, ctx: SESSION.project is not None and not SESSION.busy)
    return cls


class RIDGE_OT_attach(bpy.types.Operator):
    """Show the IFC project open in Bonsai through Ridge"""

    bl_idname = "ridge.attach"
    bl_label = "Use Bonsai project"
    bl_description = "Show the IFC project open in Bonsai through Ridge"

    @classmethod
    def poll(cls, ctx):
        return bonsai_tool() is not None

    def execute(self, ctx):
        try:
            SESSION.attach_bonsai()
            return _ok(self, "Ridge attached to the Bonsai project")
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_open(bpy.types.Operator):
    """Open a Ridge IFC project directly"""

    bl_idname = "ridge.open"
    bl_label = "Open IFC (without Bonsai)"
    bl_description = "Open a Ridge IFC project directly"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        try:
            SESSION.open_standalone(self.filepath)
            return _ok(self, f"Opened {os.path.basename(self.filepath)}")
        except Exception as e:
            return _fail(self, e)


@kept
def _state_items(self, ctx):
    return [(s["id"], s["name"], "") for s in SESSION.state_list()] or [("base", "Base", "")]


class RIDGE_OT_open_bonsai(bpy.types.Operator):
    """Open in Bonsai (Ridge terrain)"""

    bl_idname = "ridge.open_bonsai"
    bl_label = "Open in Bonsai (Ridge terrain)"
    bl_description = (
        "Load an IFC in Bonsai without its terrain tiles, which Ridge draws much faster, then attach Ridge"
    )
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    @classmethod
    def poll(cls, ctx):
        return bonsai_tool() is not None

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .session import open_in_bonsai_without_terrain

        try:
            open_in_bonsai_without_terrain(self.filepath)
            t = SESSION.timings
            return _ok(self, f"Opened in Bonsai in {t.get('bonsai_load_s')}s; Ridge view {t.get('ridge_view_s')}s")
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_reconnect(bpy.types.Operator):
    """Reconnect to the Ridge project this Blender file was using"""

    bl_idname = "ridge.reconnect"
    bl_label = "Reconnect"
    bl_description = "Reconnect to the Ridge project this Blender file was using"

    def execute(self, ctx):
        from .ridge_core import util

        path = ctx.scene.get("ridge_path")
        moved = ""
        if path and not os.path.exists(path):
            # 0.56.3 (the review of 0.56): the .blend remembers its IFC by its whole path, which is another path
            # on every colleague's computer (a shared drive under each one's own folders) and after the folder is
            # moved. 0.105.37 (Fen 261223, a .blend a colleague made on Windows opened on a Mac: "many of the paths
            # stored in the blender are full paths vs relative, including the Ridge file"): looked for from where
            # this .blend is: by the path from the .blend kept with it, by its name beside it, by its last
            # folders under the folders above (`util.find_moved`). A Windows path's name is read on a Mac too.
            here = os.path.dirname(bpy.data.filepath or "")
            found = util.find_moved(path, here, ctx.scene.get("ridge_path_rel") or "") if here else ""
            if found:
                moved = f" (found from this Blender file's folder; it was last at {path})"
                path = found
        if not path or not os.path.exists(path):
            self.report({"ERROR"}, f"Project file not found: {path}. Open it with Open project")
            return {"CANCELLED"}
        # 0.56 (Fen's diagnostics 261212: "Opened ..." twice at every start): the file Bonsai has loaded is opened
        # by Ridge on its own as soon as it is seen, and then this, a moment after the .blend loads, opened it
        # again, drawing everything twice. Open already: nothing to do.
        p = SESSION.project
        if p is not None and os.path.realpath(str(p.path)) == os.path.realpath(str(path)):
            return _ok(self, f"{os.path.basename(path)} is open already")
        try:
            # 0.55 (Fen 261212): always on its own, whatever mode the .blend remembers (a .blend from before 0.55
            # may say "bonsai"; Bonsai mode is only what Open in Bonsai asks for by hand)
            SESSION.open_standalone(path)
            return _ok(self, f"Reconnected to {os.path.basename(path)}{moved}")
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_bonsai_let_go(bpy.types.Operator):
    """Have Bonsai let go of the other IFC it loads with this Blender file (an older project left in it). Nothing on disk is touched; Ridge's project stays open"""  # noqa: E501

    bl_idname = "ridge.bonsai_let_go"
    bl_label = "Let Bonsai's file go"

    def execute(self, ctx):
        from .session import bonsai_let_go

        try:
            return _ok(self, bonsai_let_go())
        except Exception as e:
            return _fail(self, e)


@_need_project
class RIDGE_OT_set_state(bpy.types.Operator):
    """Show state"""

    bl_idname = "ridge.set_state"
    bl_label = "Show iteration"
    state: EnumProperty(items=_state_items)

    def execute(self, ctx):
        try:
            SESSION.set_state(self.state)
            return _ok(self, f"Showing {SESSION.state_name()}")
        except Exception as e:
            return _fail(self, e)


@kept
def _state_base_items(self, ctx):
    from .ridge_core import panel

    return [(i, label, "") for i, label in panel.state_base_choices(SESSION.state_list())]


@_need_project
class RIDGE_OT_new_state(bpy.types.Operator):
    """New iteration"""

    bl_idname = "ridge.new_state"
    bl_label = "New iteration"
    name: StringProperty(name="Name", default="Iteration")
    parent: EnumProperty(name="Based on", items=_state_base_items)  # (… and [Empty]: Fen 261201)

    def invoke(self, ctx, event):
        self.name = f"Iteration {len(SESSION.state_list())}"
        # (0.105.39, Fen 261223: "By default when you make a new iteration, base should always be default that its
        # based on, not the selected iteration"; another can still be chosen)
        from .ridge_core import phases

        try:
            self.parent = phases.base_of(SESSION.project, SESSION.phase_id())
        except Exception:  # noqa: BLE001 (a Base that is not among the choices: the state shown, as before)
            self.parent = SESSION.sid
        return ctx.window_manager.invoke_props_dialog(self)

    def execute(self, ctx):
        try:
            SESSION.new_state(self.name.strip() or "Iteration", self.parent)
            return _ok(self, f"Created {self.name} (unsaved until you Save)")
        except Exception as e:
            return _fail(self, e)


_PHASE_PLACES = []


@kept
def _phase_places(self, ctx):
    global _PHASE_PLACES
    _PHASE_PLACES = [("__end__", "After the last phase", "")] + [
        (pid, f"Before {label}", "") for pid, label in (SESSION.phase_list() if SESSION.project else [])
    ]
    return _PHASE_PLACES


@_need_project
class RIDGE_OT_new_phase(bpy.types.Operator):
    """New phase: each phase has its own design states and starts from the survey or an earlier phase"""

    bl_idname = "ridge.new_phase"
    bl_label = "New phase"
    name: StringProperty(name="Name", default="Phase")
    where: EnumProperty(name="Where", items=_phase_places)

    def invoke(self, ctx, event):
        self.name = f"Phase {len(SESSION.phase_list()) + 1}"
        return ctx.window_manager.invoke_props_dialog(self)

    def execute(self, ctx):
        try:
            SESSION.new_phase(self.name.strip() or "Phase", before=None if self.where == "__end__" else self.where)
            return _ok(self, f"Added phase {self.name} (unsaved until you Save)")
        except Exception as e:
            return _fail(self, e)


@_need_project
class RIDGE_OT_edit_phase(bpy.types.Operator):
    """This phase's name and date"""

    bl_idname = "ridge.edit_phase"
    bl_label = "Edit phase"
    name: StringProperty(name="Name")
    date: StringProperty(name="Date", description="The phase's date, YYYYMMDD (empty: none)")

    def invoke(self, ctx, event):
        pid = SESSION.phase_id()
        self.name = SESSION.phase_name(pid)
        self.date = SESSION.phase_date(pid)
        return ctx.window_manager.invoke_props_dialog(self)

    def execute(self, ctx):
        try:
            SESSION.edit_phase(SESSION.phase_id(), self.name, self.date)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"Phase: {self.name.strip()}" + (f", {self.date.strip()}" if self.date.strip() else ""))


@_need_project
class RIDGE_OT_delete_phase(bpy.types.Operator):
    """Delete this phase and everything made in it (it asks first, saying what goes)"""

    bl_idname = "ridge.delete_phase"
    bl_label = "Delete phase"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event, title="Delete phase",
                                                 message=SESSION.delete_phase_question(), confirm_text="Delete",
                                                 icon="WARNING")  # fmt: skip

    def execute(self, ctx):
        name = SESSION.phase_name()
        try:
            SESSION.delete_phase()
        except Exception as e:
            return _fail(self, e)
        from . import props

        props.sync_phase_props()
        return _ok(self, f"Phase “{name}” deleted (unsaved until you Save)")


@_need_project
class RIDGE_OT_delete_state(bpy.types.Operator):
    """Delete this iteration (and those based on it) and what was added only there (it asks first)"""

    bl_idname = "ridge.delete_state"
    bl_label = "Delete iteration"

    def invoke(self, ctx, event):
        from .ridge_core import states

        if states.is_base(SESSION.project, SESSION.sid):
            self.report({"WARNING"}, SESSION.delete_state_question())
            return {"CANCELLED"}
        return ctx.window_manager.invoke_confirm(self, event, title="Delete iteration",
                                                 message=SESSION.delete_state_question(), confirm_text="Delete",
                                                 icon="WARNING")  # fmt: skip

    def execute(self, ctx):
        name = SESSION.state_name()
        try:
            SESSION.delete_state()
        except Exception as e:
            return _fail(self, e)
        from . import props

        props.sync_phase_props()
        return _ok(self, f"Iteration “{name}” deleted (unsaved until you Save)")


@_need_project
class RIDGE_OT_promote(bpy.types.Operator):
    """Make this iteration the Base; the old Base is kept as 'Former Base'"""

    bl_idname = "ridge.promote"
    bl_label = "Promote to Base"
    bl_description = "Make this iteration the Base; the old Base is kept as 'Former Base'"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        if SESSION.sid == "base":
            self.report({"WARNING"}, "Choose an iteration to promote")
            return {"CANCELLED"}
        try:
            SESSION.promote()
            return _ok(self, "Promoted (unsaved until you Save)")
        except Exception as e:
            return _fail(self, e)


@_need_project
class RIDGE_OT_flatten(bpy.types.Operator):
    """Export flattened IFC"""

    bl_idname = "ridge.flatten"
    bl_label = "Export flattened IFC"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    def invoke(self, ctx, event):
        self.filepath = "flattened.ifc"
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        try:
            SESSION.flatten_to(self.filepath)
            warn = SESSION.export_warning()  # Draft terrain (Fen 0.9.0): said, never silently
            if warn:
                self.report({"WARNING"}, f"Exported {self.filepath}. {warn}")
                return {"FINISHED"}
            return _ok(self, f"Exported {self.filepath}")
        except Exception as e:
            return _fail(self, e)


class _ArExport:
    """Asks where to write, beside the project by default."""

    filepath: StringProperty(subtype="FILE_PATH")
    suffix = ".ifc"

    def invoke(self, ctx, event):
        from pathlib import Path

        here = Path(SESSION.project.path) if SESSION.project is not None and SESSION.project.path else None
        name = f"{here.stem if here else 'Ridge'} - site AR{self.suffix}"
        self.filepath = str(here.with_name(name)) if here else name
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}


@_need_project
class RIDGE_OT_ar_ifc(_ArExport, bpy.types.Operator):
    """The state as it is now as a small standalone IFC of what is built, georeferenced, for a site AR app (GAMMA AR, Trimble SiteVision)"""  # noqa: E501

    bl_idname = "ridge.ar_ifc"
    bl_label = "Trimmed IFC for a site AR app"
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            return _ok(self, SESSION.ar_site_ifc(self.filepath or None))
        except Exception as e:
            return _fail(self, e)


@_need_project
class RIDGE_OT_ar_usdz(_ArExport, bpy.types.Operator):
    """What shows in the 3D view as a USDZ for Apple's AR viewer: a tabletop model at a scale, or full size with its origin at the 3D cursor's spot on the ground and an arrow to the north"""  # noqa: E501

    bl_idname = "ridge.ar_usdz"
    bl_label = "USDZ for iPhone or iPad"
    filter_glob: StringProperty(default="*.usdz", options={"HIDDEN"})
    suffix = ".usdz"

    def execute(self, ctx):
        from . import ar

        try:
            size = getattr(ctx.scene, "ridge_ar_size", "full")
            return _ok(self, ar.said(ar.export_usdz(SESSION, self.filepath, size=size)))
        except Exception as e:
            return _fail(self, e)


@_need_project
class RIDGE_OT_refresh(bpy.types.Operator):
    """Apply edits in the Ridge tree to the IFC, regrade, re-drape, and redraw (Alt+X)"""

    bl_idname = "ridge.refresh"
    bl_label = "Refresh"
    bl_description = (
        "Apply edits in the Ridge tree to the IFC, rebuild this phase's terrain, re-drape, and redraw (Alt+X)"
    )
    upstream: StringProperty(default="", options={"SKIP_SAVE"})
    moved_out: EnumProperty(
        name="Objects moved out of the Ridge tree",
        items=[
            ("delete", "Remove them from the IFC", "They stay in Blender as ordinary objects"),
            ("keep", "Keep them in the IFC", "They are put back in their Ridge collection"),
        ],
    )

    def invoke(self, ctx, event):
        n = SESSION.pending_edits().get("moved_out", 0)
        if n:
            self.moved_out = "delete"
            return ctx.window_manager.invoke_props_dialog(self, title=f"{n} object(s) moved out of the Ridge tree")
        return self.execute(ctx)

    def execute(self, ctx):
        import time

        upstream = self.upstream or None
        if SESSION.background_allowed():  # Fen 0.9.0: Blender stays usable meanwhile

            def done(r, err):
                if err is not None:
                    _remember_result("ERROR", f"Refresh failed: {err}")
                    return
                msg, ignored = _refresh_message(r, r["seconds"], upstream)
                failed = _operations_failed()
                if failed is not None:  # shown like any Refresh error (Fen 261203)
                    _remember_result("ERROR", str(failed))
                    return
                _remember_result(
                    "INFO", msg + (f". Not stored in the IFC: {', '.join(ignored[:5])}" if ignored else "")
                )
                print("Ridge:", msg)

            try:
                SESSION.refresh_in_background(upstream=upstream, on_done=done, moved_out=self.moved_out)
            except Exception as e:
                return _fail(self, e)
            self.report({"INFO"}, "Refreshing in the background: keep working; Ridge's panel shows the progress")
            return {"FINISHED"}
        try:
            from .progress_ui import StatusProgress

            t = time.perf_counter()
            with StatusProgress(ctx, "Refreshing") as progress:
                r = SESSION.refresh(self.moved_out, upstream=upstream, progress=progress)
            msg, ignored = _refresh_message(r, time.perf_counter() - t, upstream)
            failed = _operations_failed()
            if failed is not None:
                return _fail(self, failed)
            if ignored:
                self.report(
                    {"WARNING"},
                    f"Not stored in the IFC (terrain and context are authored in QGIS): {', '.join(ignored[:5])}",
                )
            return _ok(self, msg)
        except Exception as e:
            return _fail(self, e)


def _operations_failed():
    """The operations that failed at the last Refresh, as the error to show (None if none did)."""
    from .ridge_core import operations

    failed = operations.errors(SESSION.project, SESSION.sid)
    return operations.OperationsFailed(failed) if failed else None


def _refresh_message(r, seconds, upstream) -> tuple[str, list]:
    """What a Refresh says when done (in the foreground or the background)."""
    from .ridge_core import panel as _panel

    e = r["edits"]
    written = sum(v["written"] for v in r["terrain"].values())
    changed = [f"{v} {k}" for k, v in e.items() if k not in ("ignored",) and isinstance(v, int) and v]
    lead = _panel.refresh_message(SESSION.project, r, SESSION.sid, upstream)
    if upstream and lead.startswith(("Updated", "Refreshed ")) and ". " in lead:
        lead = lead.split(". ")[0] + f" in {seconds:.1f} s: "
    else:
        lead = f"Refreshed in {seconds:.1f} s: "
    msg = (
        lead
        + (", ".join(changed) + "; " if changed else "")
        + (f"{written} terrain tiles rewritten" if written else "terrain unchanged")
    )
    if SESSION.last_refresh_said.startswith("Nothing changed"):
        msg = SESSION.last_refresh_said  # (0.24.0: said plainly, and nothing was redrawn)
    return msg, list(e.get("ignored") or [])


@_need_project
class RIDGE_OT_save(bpy.types.Operator):
    """Update, then save the IFC (merging if another app saved meanwhile)"""

    bl_idname = "ridge.save"
    bl_label = "Save"
    bl_description = "Update, then save the IFC (merging if another app saved meanwhile)"

    def execute(self, ctx):
        try:
            # 0.105.39 (Fen 261223: "Saving in blender just took forever and I force quit"): Save refreshes
            # first, and said nothing while it did. The same bar as Refresh's, with what it is doing
            from .progress_ui import StatusProgress

            with StatusProgress(ctx, "Saving") as progress:
                r = SESSION.save(progress=progress)
            return _ok(
                self, ("Saved (merged with changes on disk)" if r == "merged" else "Saved") + SESSION.eject_note
            )
        except Exception as e:
            return _fail(self, e)


@kept
def _zone_layers(self, ctx):
    from .ridge_core import zones

    items = [("__keep__", "(as now)", "Keep the outline in use")]
    if SESSION.project is not None:
        items += [(n, n, "A context layer in the IFC") for n in zones.property_layer_candidates(SESSION.project)]
    _zone_layers.items = items  # Blender needs the list kept alive
    return items


@kept
def _area_layers(self, ctx):
    items = _zone_layers(self, ctx) + [("__none__", "(none: round the terrain operations)", "")]
    _area_layers.items = items
    return items


@_need_project
class RIDGE_OT_perf_test(bpy.types.Operator):
    """Every mesh, in Draft and in Exact, on a copy of the project as saved (never saved itself): how long the
    ground takes to build and refresh, triangles, how far from the DEM, contour zig-zags, cut and fill. Esc stops it
    after the mesh being measured"""

    # 0.82.0 (Fen 261216): "a performance test button" at the bottom of Terrain Precision; one mesh per step, so the
    # window stays alive and Esc can stop it

    bl_idname = "ridge.perf_test"
    bl_label = "Run performance test"

    _timer = None

    def invoke(self, ctx, event):
        from .ridge_core import perftest

        path = getattr(SESSION.project, "path", None)
        if not path:
            return _fail(self, ValueError("Save the project first: the test runs on a copy of it as saved"))
        if SESSION.ifc_dirty:
            self.report({"INFO"}, "The performance test runs on the project as saved: save first to include changes")
        self._path = str(path)
        self._todo = perftest.todo(bool(getattr(ctx.window_manager, "ridge_perf_lidar", False)))
        self._rows, self._i = [], 0
        SESSION.precision.perf_rows = []
        ctx.window_manager.progress_begin(0, 100)
        self._timer = ctx.window_manager.event_timer_add(0.1, window=ctx.window)
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _finish(self, ctx, said):
        ctx.window_manager.event_timer_remove(self._timer)
        ctx.window_manager.progress_end()
        SESSION.precision.perf_rows = list(self._rows)
        if ctx.workspace is not None:
            ctx.workspace.status_text_set(None)
        for area in ctx.screen.areas if ctx.screen else ():
            area.tag_redraw()
        return _ok(self, said)

    def modal(self, ctx, event):
        from .ridge_core import perftest
        from .ridge_core import terrain_display as td

        if event.type == "ESC":
            return self._finish(ctx, f"Performance test stopped: {len(self._rows)} meshes measured")
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        if self._i >= len(self._todo):
            return self._finish(ctx, f"Performance test: {len(self._rows)} meshes measured (also in diagnostics)")
        mode, key, label = self._todo[self._i]
        pct = 100.0 * self._i / len(self._todo)
        ctx.window_manager.progress_update(int(pct))
        if ctx.workspace is not None:
            ctx.workspace.status_text_set(
                f"Ridge: performance test, {dict(td.TERRAIN_MODES)[mode]}, {label}  {int(pct)}% (Esc to stop)"
            )
        self._rows.append(perftest.measure(self._path, mode, key, label, SESSION.sid))
        SESSION.precision.perf_rows = list(self._rows)
        self._i += 1
        return {"RUNNING_MODAL"}


@_need_project
class RIDGE_OT_perf_csv(bpy.types.Operator):
    """Save the performance test's table as a spreadsheet (CSV)"""

    bl_idname = "ridge.perf_csv"
    bl_label = "Save as spreadsheet…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.csv", options={"HIDDEN"})

    def invoke(self, ctx, event):
        self.filepath = "Ridge performance test.csv"
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        try:
            out = SESSION.precision.save_perf_csv(self.filepath)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"Performance test saved: {out}")


@_need_project
class RIDGE_OT_save_preset(bpy.types.Operator):
    """Keep these Terrain Precision settings (both modes) under a name on this computer"""

    bl_idname = "ridge.save_preset"
    bl_label = "Save as preset"
    name: StringProperty(name="Name", default="My preset")

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_props_dialog(self, title="Save Terrain Precision as a preset")

    def execute(self, ctx):
        try:
            path = SESSION.precision.save_preset(self.name)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"Preset “{self.name}” saved on this computer ({path})")


@_need_project
class RIDGE_OT_apply_preset(bpy.types.Operator):
    """Use a saved Terrain Precision preset"""

    bl_idname = "ridge.apply_preset"
    bl_label = "Apply preset"
    name: StringProperty(options={"SKIP_SAVE"})

    def execute(self, ctx):
        from . import props

        try:
            rebuild = SESSION.precision.apply_preset(self.name)
            SESSION._background = None
            SESSION.build_view()
            props.sync_precision()
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"Preset “{self.name}”" + (": Refresh to rebuild the ground with Exact's tolerances"
                                                    if rebuild else ""))  # fmt: skip


class RIDGE_MT_presets(bpy.types.Menu):
    bl_idname = "RIDGE_MT_presets"
    bl_label = "Presets"

    def draw(self, ctx):
        names = SESSION.precision.preset_names() if SESSION.project is not None else []
        if not names:
            self.layout.label(text="No presets yet: Save as preset")
        for n in names:
            self.layout.operator("ridge.apply_preset", text=n).name = n


@_need_project
class RIDGE_OT_use_as_defaults(bpy.types.Operator):
    """Use these as my defaults"""

    bl_idname = "ridge.use_as_defaults"
    bl_label = "Use these as my defaults"

    def execute(self, ctx):
        try:
            path = SESSION.precision.use_as_my_defaults(SESSION.terrain_display())
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"Saved as your defaults for new projects and scenes ({path}); Copy diagnostics shows them")


@_need_project
class RIDGE_OT_save_keep_mine(bpy.types.Operator):
    """Save this version over the file on disk; the version on disk is kept as a backup"""

    bl_idname = "ridge.save_keep_mine"
    bl_label = "Keep mine (theirs kept as a backup)"

    def execute(self, ctx):
        try:
            SESSION.save(keep_mine=True)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Saved your version; the other one is kept as a backup (Advanced › backups)")


@_need_project
class RIDGE_OT_save_as(bpy.types.Operator):
    """Write the project to a new IFC file and carry on in that one"""

    bl_idname = "ridge.save_as"
    bl_label = "Save IFC as…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    def invoke(self, ctx, event):
        self.filepath = str(SESSION.project.path)
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        path = self.filepath if self.filepath.lower().endswith(".ifc") else self.filepath + ".ifc"
        try:
            out = SESSION.save_as_file(path)
            return _ok(self, f"Saved as {out}; you are now working in it")
        except Exception as e:
            return _fail(self, e)


@_need_project
def _bonsai_file():
    """What Bonsai has open now (its path), "" when nothing or no Bonsai."""
    from .session import bonsai_tool

    try:
        tool = bonsai_tool()
        return str(tool.Ifc.get_path() or "") if tool is not None and tool.Ifc.get() is not None else ""
    except Exception as e:
        ridge_log.caught(e, "asking Bonsai which file it has open")
        return ""


class RIDGE_OT_close_project(bpy.types.Operator):
    """Close the Ridge project"""

    bl_idname = "ridge.close_project"
    bl_label = "Close Ridge project"

    def invoke(self, ctx, event):
        if SESSION.ifc_dirty or SESSION.pending_edits():
            return ctx.window_manager.invoke_confirm(self, event, message="Close without saving the changes?")
        return self.execute(ctx)

    def execute(self, ctx):
        SESSION.close()
        SESSION.closed_by_hand = _bonsai_file()  # (0.42: it stays closed; see __init__._auto_attach)
        return _ok(self, "Ridge project closed")


class RIDGE_OT_new_project(bpy.types.Operator):
    """New projects are made in QGIS"""

    bl_idname = "ridge.new_project"
    bl_label = "New Ridge project"

    def execute(self, ctx):
        self.report(
            {"INFO"},
            "New Ridge projects are made in QGIS (it reads the DEM and GIS layers); then open the IFC here",
        )
        return {"FINISHED"}


class RIDGE_OT_status_action(bpy.types.Operator):
    """A choice offered under the status line"""

    bl_idname = "ridge.status_action"
    bl_label = "Ridge"
    bl_options = {"INTERNAL"}
    action: StringProperty()

    def execute(self, ctx):
        if self.action in ("edit_anyway", "get_changes", "merge_copy"):  # Working Together (0.21)
            try:
                if self.action == "edit_anyway":
                    msg = SESSION.together.edit_anyway()
                else:
                    t = SESSION.together
                    msg = t.get_their_changes() if self.action == "get_changes" else t.merge_copy()
                    SESSION.build_view()
            except Exception as e:
                return _fail(self, e)
            found = getattr(SESSION.project, "last_conflicts", None) or []
            if found and self.action != "edit_anyway":  # flagged in the moment (Fen 261202), and listed
                msg += " " + "; ".join(c["text"] for c in found[:4]) + (" …" if len(found) > 4 else "")
            from . import lists

            lists.sync()
            return _ok(self, msg)
        if self.action == "recover":
            return bpy.ops.ridge.recover_work("INVOKE_DEFAULT")
        if self.action == "discard":
            return bpy.ops.ridge.discard_recovery("INVOKE_DEFAULT")
        return {"CANCELLED"}


@_need_project
class RIDGE_OT_disk_keep(bpy.types.Operator):
    """Put this away and keep working: Save merges your changes with the ones on disk"""

    bl_idname = "ridge.disk_keep"
    bl_label = "Keep working"
    bl_options = {"INTERNAL"}

    def execute(self, ctx):
        from . import ui

        SESSION.together.dismiss_disk_change()
        ui.DISK_CHANGED[0] = False
        ui.changed()
        return {"FINISHED"}


class RIDGE_OT_reload(bpy.types.Operator):
    """Reload"""

    bl_idname = "ridge.reload"
    bl_label = "Reload"

    def invoke(self, ctx, event):
        if SESSION.pending_edits():
            return ctx.window_manager.invoke_confirm(self, event)
        return self.execute(ctx)

    def execute(self, ctx):
        import time

        try:
            t = time.perf_counter()
            SESSION.reload()
            return _ok(self, f"Reloaded from disk ({time.perf_counter() - t:.1f} s)")
        except Exception as e:
            return _fail(self, e)


def _view_lines() -> list:
    """What the 3D views show of the ground: the section cut as it stands, the ground solid, and any other large
    mesh showing that is not Ridge's own (a second copy of the terrain over Ridge's would hide the cut and the
    soils)."""
    from . import section_solid, section_view

    try:
        objs = list(bpy.data.objects)
        cut = SESSION.sections.section_cutting
        out = ["", "view:",
               f"section cutting: {cut or 'none'} (exact: {SESSION.sections.section_exact}); its object: "
               f"{'yes' if cut and section_view.object_of(cut) is not None else 'no'}",
               f"cut copies: {len(section_solid._copies())}; originals switched off: "
               f"{sum(1 for o in objs if o.get(section_solid.OFF))}; with the draft cut: "
               f"{sum(1 for o in objs if o.type == 'MESH' and o.modifiers.get(section_view.CUT))}; "
               f"last cut: {section_solid.LAST.get('copies')} copies, "
               f"key {'set' if section_solid.LAST.get('key') else 'none'}; terrain it passed by as not shown: "
               f"{section_solid.LAST.get('unseen') or 'none'}"]  # fmt: skip
        terr = [o for o in objs if str(o.get("ridge_kind") or "").startswith("terrain:")]
        lines = [f"  {o.name}: shown {o.visible_get()}, hide_viewport {o.hide_viewport}, faces {len(o.data.polygons)}"
                 for o in terr if o.type == "MESH"]  # fmt: skip
        out += ["Ridge's terrain:"] + (lines or ["  none"])
        g = [o for o in objs if o.get("ridge_kind") == "ground_solid"]
        said = [f"{o.name} ({len(o.data.polygons)} faces, shown {o.visible_get()})" for o in g]
        out.append(f"ground solid: {', '.join(said) or 'none'}")
        out.append(
            "the ground stage (cut, ground, soils) couldn't draw: "
            + ("; ".join(getattr(SESSION, "stage_problems", None) or []) or "nothing: all of it drawn")
        )
        big = [o for o in objs if o.type == "MESH" and not o.get("ridge_kind") and len(o.data.polygons) > 2000]
        other = sorted(((len(o.data.polygons), o.name) for o in big if o.visible_get()), reverse=True)[:12]
        out += ["other large meshes showing:"] + ([f"  {n} ({f} faces)" for f, n in other] or ["  none"])
        return out
    except Exception as e:  # never silently, never in the way of the rest
        return ["", f"view: could not be read ({e})"]


class RIDGE_OT_view_check(bpy.types.Operator):
    """Change the display switches at random and check after each that the view is what they say (the section's
    cut, the work area, soils, cut and fill, the colored cuts, the ground). Every switch is put back afterwards.
    What it finds is copied to the clipboard. It takes up to a minute"""

    bl_idname = "ridge.view_check"
    bl_label = "Check the view"

    steps: bpy.props.IntProperty(name="Changes", default=40, min=1, max=500)
    seed: bpy.props.IntProperty(
        name="Seed", default=-1, description="The same seed makes the same changes (-1: a new one)"
    )

    def execute(self, ctx):
        from . import selfcheck

        if SESSION.project is None:
            return _fail(self, "Open a project first")
        ctx.window.cursor_set("WAIT") if ctx.window else None
        try:
            result = selfcheck.run(SESSION, self.steps, None if self.seed < 0 else self.seed)
        finally:
            ctx.window.cursor_set("DEFAULT") if ctx.window else None
        text = selfcheck.said(result)
        full = text + ("\n" + "\n".join(result["found"]) if result["found"] else "")
        ctx.window_manager.clipboard = full
        ridge_log.write_block("Check the view", full)
        SESSION.view_check = result
        if result["found"]:
            self.report({"WARNING"}, text[:400])
            SESSION.last_result = ("WARNING", text, __import__("time").time())
            return {"FINISHED"}
        return _ok(self, text)


class RIDGE_OT_diagnostics(bpy.types.Operator):
    """Copy diagnostics"""

    bl_idname = "ridge.diagnostics"
    bl_label = "Copy diagnostics"

    def execute(self, ctx):
        import ifcopenshell

        from . import bl_info_version, stage

        lines = [
            f"ridge_blender: {bl_info_version()}",
            f"blender: {bpy.app.version_string}",
            f"platform: {platform.platform()}",
            f"ifcopenshell: {ifcopenshell.version}",
            f"bonsai: {'yes' if bonsai_tool() else 'no'}",
            f"ifcmerge: {_ifcmerge_found()}",
        ]
        if SESSION.project:
            lines += [
                f"project: {SESSION.project.path}",
                f"mode: {SESSION.mode}",
                f"iteration: {SESSION.state_name()}",
                f"pending: {SESSION.pending_edits()}",
                f"timings: {SESSION.timings}",
                f"last refresh (s): {SESSION.last_refresh_timings or 'none yet'}",
                f"last view update (s): {stage.times_said()}",
                f"file format: {SESSION.project.format_version}",
            ]
        from .ridge_core import terrain_display

        lines += terrain_display.diagnostics_lines(  # to write into Ridge's defaults (RDG request 0.8.7)
            SESSION.terrain_display() if SESSION.project else None, SESSION.project
        )
        lines += _view_lines()  # (0.33.3, Fen 261207: what the views show, to see why a cut or the soils don't)
        from .ridge_core import log as core_log

        handled = core_log.recent()  # errors Ridge carried on from (never silent: principle 6)
        lines += ["", "handled problems:"] + (handled or ["none"])
        ctx.window_manager.clipboard = "Ridge diagnostics\n" + "\n".join(lines)
        ridge_log.write_block("Copy diagnostics", "\n".join(lines))  # (0.35: kept in the rolling file as well)
        return _ok(self, "Diagnostics copied to the clipboard")


class RIDGE_OT_clear_cache(bpy.types.Operator):
    """Delete Ridge's display and snapshot cache (rebuilt automatically when needed)"""

    bl_idname = "ridge.clear_cache"
    bl_label = "Clear Ridge cache"
    bl_description = "Delete Ridge's display and snapshot cache (rebuilt automatically when needed)"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is None

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        from .ridge_core.merge import clear_cache

        # backups of earlier saves and unsaved work waiting to be recovered are kept
        return _ok(self, f"Cleared {clear_cache() / 1e6:,.0f} MB of Ridge cache")


class RIDGE_OT_emergency_export(bpy.types.Operator):
    """Write everything in the project as plain files that need no Ridge (GeoJSON, a terrain
    raster, OBJ meshes, a clean IFC per design state), in a folder you choose. The IFC is not changed"""

    bl_idname = "ridge.emergency_export"
    bl_label = "Emergency export…"
    directory: StringProperty(subtype="DIR_PATH")

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        from .ridge_core import eject

        self.directory = str(eject.default_folder(SESSION.project).parent)
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        import os

        from .display import contour_interval
        from .progress_ui import StatusProgress
        from .ridge_core import eject

        folder = os.path.join(self.directory, eject.default_folder(SESSION.project).name)
        try:
            with StatusProgress(ctx, "Emergency export") as progress:
                return _ok(self, SESSION.emergency_export(folder, progress, contour_interval()))
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_copy_latlon(bpy.types.Operator):
    """Copy the project's center (latitude, longitude) to paste into a map; Sun Position is set to it"""

    bl_idname = "ridge.copy_latlon"
    bl_label = "Copy latitude and longitude"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and bool(SESSION.project.latlon_text())

    def execute(self, ctx):
        from .session import place_sun

        ctx.window_manager.clipboard = SESSION.project.latlon_text()
        said = place_sun()
        return _ok(self, f"Copied {SESSION.project.latlon_text()}" + (f". {said}" if said else ""))


class RIDGE_OT_work_area_set(bpy.types.Operator):
    """The work area from what is selected: a closed shape (the property line, any outline). Display only"""

    bl_idname = "ridge.work_area_set"
    bl_label = "Set from selected"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and bool(ctx.selected_objects)

    def execute(self, ctx):
        from . import stage, work_area

        try:
            said = work_area.set_from_selected(SESSION, list(ctx.selected_objects))
        except ValueError as e:
            return _fail(self, str(e))
        if not ctx.scene.ridge_work_area_on:
            ctx.scene.ridge_work_area_on = True  # (which draws it)
        else:
            stage.update(SESSION)
        from . import lists

        lists.sync_list("work_areas")
        return _ok(self, said)


class RIDGE_OT_work_area_draw(bpy.types.Operator):
    """A new work area, used at once: a rectangle in the middle of the site, to reshape in Edit Mode (taken at
    Refresh)"""

    bl_idname = "ridge.work_area_draw"
    bl_label = "Draw new…"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        # 0.43.1 (Fen 261210: "an option to make a new one from drawing it too"). 0.79.0 (Fen 261216: "when I make a
        # new work area in Blender, thats still not working"): the work area made and used at once, as Plans' Draw
        # new (0.72.0); its rectangle stays its outline, reshaped in Edit Mode and taken at Refresh
        import shapely

        from . import lists, work_area

        try:
            (x0, y), (x1, _y) = SESSION.sections.middle_section_ends()
        except Exception as e:  # noqa: BLE001 (no terrain yet: said)
            return _fail(self, str(e))
        w = (x1 - x0) / 4.0
        cx = (x0 + x1) / 2.0
        quad = [(cx - w, y - w), (cx + w, y - w), (cx + w, y + w), (cx - w, y + w)]
        try:
            ident = SESSION.kept_add("work_areas", "work_area_draw", shapely.Polygon(quad), "Drawn")
        except ValueError as e:
            return _fail(self, str(e))
        lists.sync_list("work_areas")
        lists.select("work_areas", ident)
        lists._kept_use("work_areas", ident)
        obj = work_area.outline_object(SESSION, ident)
        if obj is None:
            return _fail(self, "The work area was made, but its outline could not be drawn to reshape")
        if ctx.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for o in ctx.view_layer.objects:
            o.select_set(False)
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
        try:
            bpy.ops.object.mode_set(mode="EDIT")
        except RuntimeError:  # (headless: no window to edit in)
            pass
        return _ok(self, "Work area made and used: reshape its rectangle in Edit Mode if you like, then Refresh")


class RIDGE_OT_kept_add(bpy.types.Operator):
    """Add to a standard list (0.71.0): drawn (a rectangle to reshape, then From what is selected), the work area,
    or from what is selected"""

    bl_idname = "ridge.kept_add"
    bl_label = "Add"
    key: bpy.props.StringProperty(options={"SKIP_SAVE"})
    how: bpy.props.StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        from . import lists, work_area

        if self.how == "work_area_draw":  # (0.79.0: its own operator)
            return bpy.ops.ridge.work_area_draw()
        if self.how.endswith("_draw"):  # a rectangle in the middle of the site, in Edit Mode, then From selected
            try:
                (x0, y), (x1, _y) = SESSION.sections.middle_section_ends()
            except Exception as e:  # noqa: BLE001 (no terrain yet: said)
                return _fail(self, str(e))
            w = (x1 - x0) / 8.0
            cx = (x0 + x1) / 2.0
            quad = [(cx - w, y - w), (cx + w, y - w), (cx + w, y + w), (cx - w, y + w)]
            # 0.72.0 (Fen 261215: "when I click Draw a new plan, it creates a new shape, but then the shape never
            # becomes a plan, the list remains empty"): the plan made at once from it; the rectangle stays its
            # outline, reshaped in Edit Mode and taken at Refresh (plan_view.take_edits)
            import shapely

            from . import plan_view

            try:
                ident = SESSION.kept_add(self.key, self.how, shapely.Polygon(quad), "Drawn")
            except ValueError as e:
                return _fail(self, str(e))
            # (0.99.0, Fen 261220: a pond drawn came up as "Plan outline Drawn": each list's outline its own)
            from . import pond_view

            outline = {"plans": plan_view.outline_object, "ponds": pond_view.outline_object}.get(self.key)
            obj = outline(SESSION, ident) if outline is not None else None
            lists.sync_list(self.key)
            lists.select(self.key, ident)
            lists._kept_use(self.key, ident)
            if obj is None:
                return _ok(self, SESSION.kept_used_said(self.key, True) or "Added")
            if ctx.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            for o in ctx.view_layer.objects:
                o.select_set(False)
            obj.select_set(True)
            ctx.view_layer.objects.active = obj
            what = {"plans": "Plan", "ponds": "Pond"}[self.key]
            return _ok(self, f"{what} made: reshape its outline in Edit Mode if you like, then Refresh")
        geom, name = None, ""
        try:
            if self.how.endswith("_selected"):
                geom, name = work_area.outline_of(SESSION, list(ctx.selected_objects))
            ident = SESSION.kept_add(self.key, self.how, geom, name)
        except ValueError as e:
            return _fail(self, str(e))
        lists.sync_list(self.key)
        lists.select(self.key, ident)
        lists._kept_use(self.key, ident)
        return _ok(self, SESSION.kept_used_said(self.key, True))


class RIDGE_OT_work_area_property(bpy.types.Operator):
    """A work area from the property boundary: the polygons of the context layer named property (or boundary)"""

    bl_idname = "ridge.work_area_property"
    bl_label = "From the property boundary"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        from . import lists, stage

        try:
            SESSION.workareas.add_work_area_from_property()
        except ValueError as e:
            return _fail(self, str(e))
        if not ctx.scene.ridge_work_area_on:
            ctx.scene.ridge_work_area_on = True  # (which draws it)
        else:
            stage.update(SESSION)
        lists.sync_list("work_areas")
        return _ok(self, SESSION.workareas.work_area_said(True))


class RIDGE_OT_work_area_clear(bpy.types.Operator):
    """No work area: everything is drawn"""

    bl_idname = "ridge.work_area_clear"
    bl_label = "Clear"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and SESSION.workareas.work_area() is not None

    def execute(self, ctx):
        from . import stage

        SESSION.workareas.clear_work_area()
        stage.update(SESSION)
        return _ok(self, "No work area: everything is drawn")


class RIDGE_OT_cad_export(bpy.types.Operator):
    """Write this phase's finished linework to a DXF drawing for CAD"""

    bl_idname = "ridge.cad_export"
    bl_label = "Export linework (DXF)…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.dxf", options={"HIDDEN"})

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        start = SESSION.dxf.cad_export_path() or SESSION.dxf.cad_export_default()
        self.filepath = str(start) if start else ""
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        return _cad_export(self, self.filepath)


class RIDGE_OT_cad_refresh(bpy.types.Operator):
    """Write the DXF again to the file this phase and state were last exported to"""

    bl_idname = "ridge.cad_refresh"
    bl_label = "Refresh export"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and SESSION.dxf.cad_export_path() is not None

    def execute(self, ctx):
        return _cad_export(self, None)


def _cad_export(op, path):
    try:
        res = SESSION.dxf.cad_export(path or None)
    except Exception as e:
        return _fail(op, e)
    for area in getattr(bpy.context.screen, "areas", None) or []:
        area.tag_redraw()
    return _ok(op, res.summary())


class RIDGE_OT_recover_work(bpy.types.Operator):
    """Put back the work Ridge had up to your last Refresh when it closed without saving
    (the project file as it is now is kept as a backup)"""

    bl_idname = "ridge.recover_work"
    bl_label = "Recover unsaved work"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and bool(SESSION.recovery and SESSION.recovery["safe"])

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        when = SESSION.recovery["when"]
        try:
            SESSION.recover(SESSION.project.path)
            SESSION.recovery = None
            SESSION.reload()
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"Recovered your work from {when} (not saved until you Save)")


class RIDGE_OT_discard_recovery(bpy.types.Operator):
    """Delete the unsaved work Ridge kept when it closed without saving"""

    bl_idname = "ridge.discard_recovery"
    bl_label = "Discard unsaved work"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and bool(SESSION.recovery)

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        SESSION.discard_recovery(SESSION.project.path)
        SESSION.recovery = None
        return _ok(self, "Unsaved work discarded")


class RIDGE_OT_locate_dem(bpy.types.Operator):
    """Point Ridge at the project's DEM when it has moved on this computer"""

    bl_idname = "ridge.locate_dem"
    bl_label = "Locate DEM…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.tif;*.tiff", options={"HIDDEN"})
    anyway: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        from .ridge_core import sources

        src = sources.dem_source(SESSION.project)
        if src is not None and src.name:  # (0.105.24: the name looked for, where the file picker shows it)
            self.filepath = src.name
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ridge_core import sources

        try:
            return _ok(self, SESSION.locate_dem(self.filepath, anyway=self.anyway))
        except sources.ContentDiffers:
            # 0.105.24 (Fen 261222, a Mac: the popup of 0.105.23 went when the mouse moved, under a red error):
            # no error and no popup: the panel offers it, under the DEM's line, until it is pressed
            name = SESSION.dem_offer()
            self.report({"WARNING"}, f"{name} is not the file the project was built from. If it is the same ground, "
                                     f"press “Use {name} anyway” in Geo › Terrain › Advanced (Terrain)")  # fmt: skip
            from . import ui

            ui.changed()
            return {"FINISHED"}
        except (ValueError, OSError) as e:
            return _fail(self, e)


class RIDGE_OT_draw_order_move(bpy.types.Operator):
    """Move this up or down the draw order: the top of the list is drawn over everything below it"""

    bl_idname = "ridge.draw_order_move"
    bl_label = "Move in the draw order"
    kind: StringProperty()
    up: bpy.props.BoolProperty(default=True)

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        from . import ui

        try:
            if SESSION.move_draw_order(self.kind, self.up):
                SESSION.build_view()  # (what hides the contours follows the order)
            ui.changed()
            return {"FINISHED"}
        except (ValueError, KeyError) as e:
            return _fail(self, e)


class RIDGE_OT_raster(bpy.types.Operator):
    """Show or hide this raster on the ground, or take it off the project (its picture's file stays in Ridge Files)"""

    bl_idname = "ridge.raster"
    bl_label = "A draped raster"
    ident: StringProperty()
    # "eye": shown or hidden; "remove": taken off the project; "opacity" (0.105.42): asked for, then set
    what: StringProperty(default="eye")
    opacity: bpy.props.FloatProperty(name="Opacity", description="How much of the raster shows: 100 all of it, 0 "
                                     "none (the ground shows through)", min=0.0, max=100.0, default=100.0,
                                     subtype="PERCENTAGE", options={"SKIP_SAVE"})  # fmt: skip

    def invoke(self, ctx, event):
        if self.what != "opacity":
            return self.execute(ctx)
        row = next((r for r in SESSION.raster_rows() if r["id"] == self.ident), None)
        if row is not None:
            self.opacity = round(float(row.get("opacity", 1.0)) * 100.0, 1)
        return ctx.window_manager.invoke_props_dialog(self, title=f"{row['name'] if row else 'Raster'}: opacity")

    def draw(self, ctx):
        self.layout.prop(self, "opacity", slider=True)

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        from . import ui

        try:
            if self.what == "remove":
                self.report({"INFO"}, SESSION.remove_raster(self.ident))
            elif self.what == "opacity":
                SESSION.set_raster_opacity(self.ident, self.opacity / 100.0)
            else:
                row = next((r for r in SESSION.raster_rows() if r["id"] == self.ident), None)
                if row is None:
                    raise ValueError("That raster is not in the project")
                SESSION.set_raster_hidden(self.ident, not row["hidden"])
            SESSION.build_view()
            ui.changed()
            return {"FINISHED"}
        except (ValueError, KeyError) as e:
            return _fail(self, e)


class RIDGE_OT_raster_add(bpy.types.Operator):
    """Drape a georeferenced picture on the ground from its own file (a GeoTIFF, or one with a world file)"""

    bl_description = (
        "Drape a georeferenced picture on the ground from its own file: a GeoTIFF, or a picture with a world file "
        "beside it, in the project's coordinate system. The file stays where it is"
    )

    # 0.105.42 (Fen 261223: "could this also just be rasters, and allow you to open a raster from a tif file?")
    bl_idname = "ridge.raster_add"
    bl_label = "Add a raster from a file…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.tif;*.tiff;*.png;*.jpg;*.jpeg", options={"HIDDEN"})

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from . import ui

        try:
            SESSION.add_raster_file(bpy.path.abspath(self.filepath))
            SESSION.build_view()
            ui.changed()
            return _ok(self, f"{os.path.basename(self.filepath)} draped on the ground (Context › Rasters)")
        except (ValueError, OSError) as e:
            return _fail(self, e)


class RIDGE_OT_replace_dem(bpy.types.Operator):
    """Another survey of the same ground in place of the project's DEM: Ridge compares it with the ground now and says what it found, in Advanced (Terrain), before anything changes"""  # noqa: E501

    bl_idname = "ridge.replace_dem"
    bl_label = "Replace DEM…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.tif;*.tiff", options={"HIDDEN"})
    # ("": choose a file and compare it; "go": replace with the file chosen; "no": let it go)
    step: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        if self.step:
            return self.execute(ctx)
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from . import ui

        try:
            if self.step == "no":
                SESSION.forget_replacement_dem()
                ui.changed()
                return {"FINISHED"}
            if self.step == "go":
                said = SESSION.replace_dem(SESSION.dem_to_replace)
                SESSION.build_view()
                ui.changed()
                return _ok(self, said)
            SESSION.choose_replacement_dem(self.filepath)
            ui.changed()
            return _ok(self, "Compared with the ground now: see Advanced (Terrain), then Replace or Cancel")
        except (ValueError, OSError, ImportError, RuntimeError) as e:
            return _fail(self, e)


class RIDGE_OT_update_plugin(bpy.types.Operator):
    """Install the newer Ridge from RDG's plugin repository with Blender's own extensions updater. Save first: restart Blender afterwards"""  # noqa: E501

    bl_idname = "ridge.update_plugin"
    bl_label = "Update Ridge"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        # (0.105.24, Fen 261222: updates "right in Ridge": Blender's own updater does the work, from the repository
        # the extension came from; where it can't be started, its page of the preferences is opened and said)
        try:
            bpy.ops.extensions.repo_sync_all()
            bpy.ops.extensions.package_upgrade_all()
        except Exception as e:
            ridge_log.caught(e, "starting Blender's extensions updater")
            try:
                bpy.ops.screen.userpref_show(section="EXTENSIONS")
            except Exception as e2:
                ridge_log.caught(e2, "opening Blender's preferences")
            return _fail(self, ValueError("Blender's updater could not be started from here: in Preferences › Get "
                                          "Extensions, press Update beside Ridge"))  # fmt: skip
        return _ok(self, "Blender is updating its extensions: when Ridge shows the new version there, save and "
                         "restart Blender")  # fmt: skip


class RIDGE_OT_use_dem_anyway(bpy.types.Operator):
    """Use the DEM that is where the project expects it, though its content is not what the project was built from (another program may have written into it). Its grid is compared where it can be read"""  # noqa: E501

    bl_idname = "ridge.use_dem_anyway"
    bl_label = "Use this DEM anyway"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        try:
            return _ok(self, SESSION.use_dem_anyway())
        except (ValueError, OSError) as e:
            return _fail(self, e)


class RIDGE_OT_collect_sources(bpy.types.Operator):
    """Copy the DEM and point clouds into a Sources folder beside the IFC, so the project
    folder can be moved or handed over whole"""

    bl_idname = "ridge.collect_sources"
    bl_label = "Collect files"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        try:
            return _ok(self, SESSION.collect_sources())
        except (ValueError, OSError) as e:
            return _fail(self, e)


def _install_zip(path):
    """Install a Ridge for Blender zip over the running add-on with Blender's
    extension installer (which disables, replaces and re-enables it)."""
    pkg = __package__ or ""
    parts = pkg.split(".")
    if len(parts) >= 3 and parts[0] == "bl_ext":
        bpy.ops.extensions.package_install_files(filepath=path, repo=parts[1], enable_on_install=True)
    else:  # legacy add-on install (development)
        bpy.ops.preferences.addon_install(filepath=path, overwrite=True)
    return None  # one-shot timer


class RIDGE_OT_update_addon(bpy.types.Operator):
    """Install a newer ridge_blender zip over this one (saves Ridge changes first)"""

    bl_idname = "ridge.update_addon"
    bl_label = "Update Ridge from zip…"
    bl_description = "Install a newer ridge_blender zip over this one (saves Ridge changes first)"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.zip;blender_manifest.toml", options={"HIDDEN"})
    filter_folder: bpy.props.BoolProperty(default=True, options={"HIDDEN"})
    filter_blender: bpy.props.BoolProperty(default=False, options={"HIDDEN"})

    def invoke(self, ctx, event):
        # 0.56.4 (Fen 261213, a screenshot: the file browser opened in the project's folder with the .blend's name
        # typed in, and no zip to be seen): it opens on the newest ridge_blender zip in Downloads, chosen, with only
        # zips and folders shown
        from .ridge_core import pluginzip

        self.filepath = pluginzip.newest("ridge_blender") or os.path.join(os.path.expanduser("~/Downloads"), "")
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ridge_core import pluginzip

        try:  # (a zip, or the folder a download was opened into: put back into a zip)
            path = pluginzip.as_zip(self.filepath, "blender_manifest.toml")
        except ValueError as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}
        if SESSION.project is not None and (SESSION.ifc_dirty or any(SESSION.pending_edits().values())):
            try:
                SESSION.save()
            except Exception as e:
                return _fail(self, e)
        bpy.app.timers.register(lambda: _install_zip(path), first_interval=0.2)
        return _ok(self, f"Installing {os.path.basename(path)}…")


@_need_project
class RIDGE_OT_add_point_cloud(bpy.types.Operator):
    """Register a laser scan or lidar file (COPC .laz recommended) as a dated survey"""

    bl_idname = "ridge.add_point_cloud"
    bl_label = "Add point cloud…"
    bl_description = "Register a laser scan or lidar file (COPC .laz recommended) as a dated survey"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.laz;*.las", options={"HIDDEN"})
    date: StringProperty(name="Survey date", description="e.g. 2026-10-10")
    note: StringProperty(name="Note")
    phase: StringProperty(name="Phase")

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        try:
            SESSION.add_point_cloud(self.filepath, self.date, self.note, self.phase)
            return _ok(self, f"Added {os.path.basename(self.filepath)} as a survey (unsaved until you Save)")
        except Exception as e:
            return _fail(self, e)


@_need_project
class RIDGE_OT_link_cad(bpy.types.Operator):
    """Link a CAD drawing (.dwg), read only: shown as context, read again whenever it changes"""

    bl_idname = "ridge.link_cad"
    bl_label = "Link a CAD drawing…"
    bl_description = "Link a CAD drawing (.dwg), read only: shown as context, read again whenever it changes"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.dwg", options={"HIDDEN"})

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from . import lists

        try:
            guid = SESSION.kept_add("cad", "cad_link", self.filepath)
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()
        lists.sync()
        lists.select("cad", guid)
        said = "; ".join(m for m in SESSION.cad.cad_messages if m)
        return _ok(self, (said or f"Linked {os.path.basename(self.filepath)}") + " (unsaved until you Save)")


@_need_project
class RIDGE_OT_detail_here(bpy.types.Operator):
    """Load every point of each scan in a square around the 3D cursor"""

    bl_idname = "ridge.detail_here"
    bl_label = "Full detail here"
    bl_description = "Load every point of each scan in a square around the 3D cursor"
    size: bpy.props.FloatProperty(name="Square size (project units)", default=100.0, min=5.0, max=2000.0)

    def execute(self, ctx):
        try:
            n = SESSION.detail_here(ctx.scene.cursor.location, self.size)
            return _ok(self, f"Loaded {n:,} points at full detail")
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_open_project(bpy.types.Operator):
    """Open a Ridge project, on Ridge's own, into the Blender file that is open (0.105.30, Fen 261223: with Bonsai
    installed this opened it in Bonsai, against "Ridge always standalone" (0.55): buildings brought in afterwards
    were never drawn, and a second project started a new Blender file over the template). Bonsai mode is only what
    "Open in Bonsai" and "Use Bonsai project" ask for by hand."""

    bl_idname = "ridge.open_project"
    bl_label = "Open Ridge project…"
    bl_description = "Open a Ridge project (an IFC file) into this Blender file"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        return bpy.ops.ridge.open(filepath=self.filepath)


class RIDGE_OT_origin_to_base(bpy.types.Operator):
    """Move each selected mesh's origin to the center of its base, without moving it,
    so Follow ground sets it on the terrain by its base."""

    bl_idname = "ridge.origin_to_base"
    bl_label = "Set origin to base"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, ctx):
        import mathutils

        n = 0
        for obj in ctx.selected_objects:
            if obj.type != "MESH" or not obj.data.vertices:
                continue
            co = np.empty(len(obj.data.vertices) * 3, np.float32)
            obj.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            base = mathutils.Vector(
                ((co[:, 0].min() + co[:, 0].max()) / 2, (co[:, 1].min() + co[:, 1].max()) / 2, co[:, 2].min())
            )
            obj.data.transform(mathutils.Matrix.Translation(-base))
            obj.matrix_world = obj.matrix_world @ mathutils.Matrix.Translation(base)
            n += 1
        return _ok(self, f"Origin moved to the base of {n} object(s)")


class RIDGE_OT_follow_ground(bpy.types.Operator):
    """Make the selected objects follow the finished grade (by their origin)."""

    bl_idname = "ridge.follow_ground"
    bl_label = "Follow ground"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, ctx):
        for obj in ctx.selected_objects:
            obj["ridge_follow_ground"] = True
        SESSION.snap_to_ground(list(ctx.selected_objects), force=True)
        return {"FINISHED"}


# Hover text from the shared panel description (RDG rule 0.8.5: every button says what it does)
def _tips():
    from .ridge_core import panel

    for cls, key in (
        (RIDGE_OT_open_project, "open"),
        (RIDGE_OT_new_project, "new"),
        (RIDGE_OT_save, "save"),
        (RIDGE_OT_save_as, "save_as"),
        (RIDGE_OT_close_project, "close"),
        (RIDGE_OT_refresh, "refresh"),
        (RIDGE_OT_reload, "reload"),
        (RIDGE_OT_new_state, "new_state"),
        (RIDGE_OT_new_phase, "new_phase"),
        (RIDGE_OT_edit_phase, "edit_phase"),
        (RIDGE_OT_promote, "promote"),
        (RIDGE_OT_flatten, "flatten"),
        (RIDGE_OT_diagnostics, "copy_diagnostics"),
        (RIDGE_OT_cad_export, "cad_export"),
        (RIDGE_OT_cad_refresh, "cad_refresh"),
        (RIDGE_OT_use_as_defaults, "use_as_defaults"),
    ):
        cls.bl_description = panel.TIPS[key]
    RIDGE_OT_new_project.bl_description = (
        panel.TIPS["new"] + ". New projects are made in QGIS (it reads the DEM and GIS layers); then open them here"
    )


_tips()


@_need_project
class RIDGE_OT_vary_values(bpy.types.Operator):
    """For testing the system: give every plant species its own values near its type's defaults (sizes and ages within 20%, dates within a couple of weeks, colors at random). An evergreen stays one"""  # noqa: E501

    bl_idname = "ridge.vary_values"
    bl_label = "Randomize each species around these defaults"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        try:
            msg = SESSION.plants.vary_plant_values()
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()
        return _ok(self, msg)


class RIDGE_OT_test_values(bpy.types.Operator):
    """For testing the system: give each plant species its own believable sizes, growth, leaf, bloom and fruit dates and colors"""  # noqa: E501

    bl_idname = "ridge.test_values"
    bl_label = "Assign random believable values to plants"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        try:
            msg = SESSION.plants.assign_test_values()
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()
        return _ok(self, msg)


CLASSES = [
    RIDGE_OT_disk_keep,  # (0.61.0)
    RIDGE_OT_test_values,
    RIDGE_OT_vary_values,
    RIDGE_OT_open_project,
    RIDGE_OT_use_as_defaults,
    RIDGE_OT_perf_test,
    RIDGE_OT_perf_csv,
    RIDGE_OT_save_preset,
    RIDGE_OT_apply_preset,
    RIDGE_MT_presets,
    RIDGE_OT_save_keep_mine,
    RIDGE_OT_save_as,
    RIDGE_OT_close_project,
    RIDGE_OT_new_project,
    RIDGE_OT_status_action,
    RIDGE_OT_origin_to_base,
    RIDGE_OT_follow_ground,
    RIDGE_OT_add_point_cloud,
    RIDGE_OT_link_cad,
    RIDGE_OT_detail_here,
    RIDGE_OT_update_addon,
    RIDGE_OT_clear_cache,
    RIDGE_OT_attach,
    RIDGE_OT_open_bonsai,
    RIDGE_OT_reconnect,
    RIDGE_OT_bonsai_let_go,  # (0.105.39)
    RIDGE_OT_open,
    RIDGE_OT_set_state,
    RIDGE_OT_new_state,
    RIDGE_OT_new_phase,
    RIDGE_OT_edit_phase,
    RIDGE_OT_delete_phase,
    RIDGE_OT_delete_state,
    RIDGE_OT_promote,
    RIDGE_OT_flatten,
    RIDGE_OT_ar_ifc,
    RIDGE_OT_ar_usdz,
    RIDGE_OT_refresh,
    RIDGE_OT_save,
    RIDGE_OT_reload,
    RIDGE_OT_diagnostics,
    RIDGE_OT_view_check,
    RIDGE_OT_emergency_export,
    RIDGE_OT_cad_export,
    RIDGE_OT_copy_latlon,
    RIDGE_OT_work_area_set,
    RIDGE_OT_work_area_draw,
    RIDGE_OT_work_area_clear,
    RIDGE_OT_work_area_property,
    RIDGE_OT_kept_add,
    RIDGE_OT_cad_refresh,
    RIDGE_OT_recover_work,
    RIDGE_OT_discard_recovery,
    RIDGE_OT_locate_dem,
    RIDGE_OT_use_dem_anyway,
    RIDGE_OT_update_plugin,
    RIDGE_OT_replace_dem,
    RIDGE_OT_draw_order_move,
    RIDGE_OT_raster,
    RIDGE_OT_raster_add,
    RIDGE_OT_collect_sources,
]
