"""The operators of Ridge's lists in Blender (0.105.11, out of lists.py: the outside review of 0.102.0's R5): the
buttons of every list and of the options under it, their menus, and the redraws they ask for. What lists.py holds
(the lists themselves, their rows, options and Blender data) is reached as `lists.X`; what is here is still reached
as `lists.X` too (lists.py imports it at its end, where `CLASSES` registers it). Import lists, never this alone.
"""

from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from . import lists
from .ridge_core import log as ridge_log
from .session import SESSION

# ---------------------------------------------------------------------- operators


class RIDGE_OT_list_eye(bpy.types.Operator):
    """Show or hide it (the same as its eye in the outliner)"""

    bl_idname = "ridge.list_eye"
    bl_label = "Show or hide"
    bl_options = {"INTERNAL"}
    key: StringProperty()
    ident: StringProperty()

    def execute(self, ctx):
        on = not bool(lists.shown(self.key, self.ident))
        ids = lists.together(self.key, self.ident)
        if len(ids) > 1:  # (0.39) every selected row with it
            lists.show_items(self.key, ids, on)
        else:
            lists.show_item(self.key, self.ident, on)
        return {"FINISHED"}


LIB_BACK: dict = {}  # where a pencil was clicked: {"tab": ...}; Back returns there (0.40)


def go_lib(section, value="") -> bool:
    """To the Lib tab with this cross-section or assembly selected (by its id, or its name); where we came
    from is remembered for Back. Returns whether it was found in the list."""
    wm = bpy.context.window_manager
    if wm.ridge_tab != "lib":
        LIB_BACK["tab"] = wm.ridge_tab
    wm.ridge_tab = "lib"
    if section == "plant_species":  # (0.83.0: its type opened, so its row is there to pick)
        SESSION.plants.reveal_species(value)
    lists.sync_list(section)
    rows = getattr(wm, f"ridge_list_{section}", None) or ()
    hit = next((r.ident for r in rows if value and value in (r.ident, r.title)), None)
    if hit is None:
        return False
    lists.select(section, hit)
    lists.sync_options(section)
    return True


class RIDGE_OT_go_lib(bpy.types.Operator):
    """Open this one in the Lib tab, where it is kept and edited (Back returns here)"""

    bl_idname = "ridge.go_lib"
    bl_label = "Edit in the library"
    bl_options = {"INTERNAL"}
    section: StringProperty()
    value: StringProperty()

    def execute(self, ctx):
        from .ridge_core import panel

        found = go_lib(self.section, self.value)
        title = panel.section(self.section).title
        self.report({"INFO"}, f"Lib: {title}" + ("" if found or not self.value else " (not in the list: pick one)"))
        return {"FINISHED"}


class RIDGE_OT_lib_back(bpy.types.Operator):
    """Back to the tab you were in before the Lib tab"""

    bl_idname = "ridge.lib_back"
    bl_label = "Back"
    bl_options = {"INTERNAL"}

    def execute(self, ctx):
        ctx.window_manager.ridge_tab = LIB_BACK.pop("tab", "general")
        return {"FINISHED"}


class RIDGE_OT_list_pick(bpy.types.Operator):
    """Add this row to the selection, or take it out (Shift+click: every row from the picked one to this).
    The eye, Run and the bin act on all the selected rows"""

    bl_idname = "ridge.list_pick"
    bl_label = "Select with the others"
    bl_options = {"INTERNAL"}
    key: StringProperty()
    ident: StringProperty()
    extend: BoolProperty(options={"SKIP_SAVE"})

    def invoke(self, ctx, event):
        self.extend = bool(event.shift)
        return self.execute(ctx)

    def execute(self, ctx):
        from .ridge_core import panel

        n = len(lists.pick_more(self.key, self.ident, self.extend))
        for area in getattr(ctx.screen, "areas", ()) or ():
            area.tag_redraw()
        if n > 1:
            self.report({"INFO"}, panel.several_selected(n, self.key in lists.EYES, self.key == "operations", True))
        return {"FINISHED"}


class RIDGE_OT_list_use(bpy.types.Operator):
    """Use this one, and only this one: cut the view at this section; draw only inside this work area"""

    bl_idname = "ridge.list_use"
    bl_label = "Use this one"
    bl_options = {"INTERNAL", "UNDO"}
    key: StringProperty()
    ident: StringProperty()

    def execute(self, ctx):
        try:
            said = lists.use(self.key, self.ident)
        except Exception as e:  # (never silently)
            ridge_log.caught(e, "using a section or a work area")
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        for area in getattr(ctx.screen, "areas", ()) or ():
            area.tag_redraw()
        if said:
            self.report({"INFO"}, said)
        return {"FINISHED"}


def _activate_collection(col) -> None:
    """col the active collection of the view layer (where what is drawn next goes), if it can be found."""

    def find(lc):
        if lc.collection == col:
            return lc
        for ch in lc.children:
            got = find(ch)
            if got is not None:
                return got
        return None

    lc = find(bpy.context.view_layer.layer_collection)
    if lc is not None:
        bpy.context.view_layer.active_layer_collection = lc


class RIDGE_OT_list_caret(bpy.types.Operator):
    """Open or close this row (clicking its name only selects it)"""

    bl_idname = "ridge.list_caret"
    bl_label = "Open or close"
    bl_options = {"INTERNAL"}
    key: StringProperty()
    ident: StringProperty()

    def execute(self, ctx):
        if (
            self.key == "plant_species"
            and SESSION.project is not None
            and SESSION.plants.toggle_species_row(self.ident)
        ):
            lists.sync_list("plant_species")  # (0.83.0: Lib › Plants' types, one open at a time)
            return {"FINISHED"}
        if self.key == "plants" and SESSION.project is not None and SESSION.plants.toggle_plant_row(self.ident):
            keep = lists.current("plants")
            lists.sync_list("plants")
            if keep:  # the row that was picked stays picked (when it is still listed)
                coll = ctx.window_manager.ridge_list_plants
                at = next((n for n, r in enumerate(coll) if r.ident == keep), -1)
                if at >= 0 and ctx.window_manager.ridge_list_plants_index != at:
                    lists._SYNCING[0] = True
                    try:
                        ctx.window_manager.ridge_list_plants_index = at
                    finally:
                        lists._SYNCING[0] = False
        return {"FINISHED"}


SAID = [""]  # what the last look for something to edit said (a paving's Alignment edited in its place)


def editable_object(key, ident):
    """The object that is the selected item of list key, to edit (0.59.0): a section's line, an operation's curve;
    None where it has none (a spot or a work area is not an object of its own)."""
    if not ident:
        return None
    if key == "hardscape":  # (0.105.53: one that follows an Area or an Alignment is drawn from it: that is edited)
        from .session import SESSION

        ident, said = SESSION.edit_target(key, ident)
        if said:
            from .ridge_core import log as ridge_log

            ridge_log.note(f"Edit: {said}")
            SAID[0] = said
        if not ident:
            return None
    if key == "cloud_hidden":  # (0.105.56) a point cloud's hidden area: its outline, made when Edit is pressed
        from . import cloud_hide_view
        from .session import SESSION

        return cloud_hide_view.outline_object(SESSION, ident)
    if key == "sections":
        from . import section_view

        return section_view.object_of(ident)
    from . import section_solid

    for o in bpy.data.objects:
        if o.get("ridge_guid") == ident and o.type in ("CURVE", "MESH") and o.get("ridge_kind") != section_solid.COPY:
            return o
    return None


class RIDGE_OT_list_edit(bpy.types.Operator):
    """Edit the selected one: it is selected and Blender goes into Edit Mode"""

    bl_idname = "ridge.list_edit"
    bl_label = "Edit"
    bl_options = {"INTERNAL"}
    key: StringProperty()

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["list_edit"]

    def execute(self, ctx):
        from .ops import _fail

        SAID[0] = ""
        obj = editable_object(self.key, lists.current(self.key))
        if obj is None and SAID[0]:
            return _fail(self, ValueError(SAID[0]))
        if obj is None:
            return _fail(self, ValueError("Select one first: it has nothing in the view to edit"
                                          if lists.current(self.key) else "Select one first"))  # fmt: skip
        try:
            if ctx.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            for o in ctx.selected_objects:
                o.select_set(False)
            obj.hide_set(False)
            obj.hide_viewport = False
            obj.select_set(True)
            ctx.view_layer.objects.active = obj
            bpy.ops.object.mode_set(mode="EDIT")
        except Exception as e:  # never silently
            return _fail(self, e)
        if SAID[0]:
            self.report({"INFO"}, SAID[0])
        return {"FINISHED"}


class RIDGE_OT_list_show_all(bpy.types.Operator):
    """Show all or none: hides everything in the list if anything shows, else shows it all"""

    bl_idname = "ridge.list_show_all"
    bl_label = "Show all or none"
    bl_options = {"INTERNAL"}
    key: StringProperty()

    def execute(self, ctx):
        # 0.26 (Fen 261204: the plants' main eye "took quite a while, like 20-30 seconds" on Site
        # B): everything in one pass (the rows and the plant objects looked up once) and one
        # write to the IFC, where each species looked through every plant object and wrote alone
        with lists.one_pass():
            idents = lists._eye_idents(self.key)
            states_ = {i: lists.shown(self.key, i) for i in idents}
            on = not any(v for v in states_.values() if v is not None)
            todo = [i for i, v in states_.items() if v is not None and bool(v) != on]
            if self.key not in lists.EYES:  # (0.102.0: a list keeping its own record, a building's in the IFC)
                lists.show_items(self.key, todo, on)
            else:
                SESSION.set_items_hidden(self.key, todo, not on)
                for i in todo:
                    lists.set_shown(self.key, i, on)
        if self.key == "hardscape":
            SESSION.build_view()
        return {"FINISHED"}


class RIDGE_OT_list_move(bpy.types.Operator):
    """Move the selected item up or down (operations run from the top down)"""

    bl_idname = "ridge.list_move"
    bl_label = "Move"
    key: StringProperty()
    step: IntProperty()

    def execute(self, ctx):
        ident = lists.current(self.key)
        if not ident:
            return {"CANCELLED"}
        if self.key == "operations":
            SESSION.move_operation(ident, self.step)
            lists._note("Order changed: Refresh to rebuild the terrain")
        elif self.key == "xsection_pieces":  # (0.34) a piece earlier or later outward
            name = lists.current("xsections")
            ident = str(SESSION.xsections.move_xsection_piece(name, ident, self.step))
            lists._xs_changed(name, ident, "Piece moved")
        elif self.key == "assembly_layers":  # (0.31) a layer up or down: its index is where it lands
            ident = str(SESSION.assemblies.move_assembly_layer(lists.current("assemblies"), ident, self.step))
            lists.sync_list("assemblies")
        elif self.key == "clearing":  # (0.105.17: the order they clear in; from the next Refresh)
            if not SESSION.kept_move("clearing", ident, self.step):
                return {"CANCELLED"}
            _clearing_redraw()
        elif self.key == "draw_order":  # (0.105.48: the standard list; what hides the contours follows the order)
            if not SESSION.kept_move("draw_order", ident, self.step):
                return {"CANCELLED"}
            SESSION.build_view()
        elif not SESSION.move_in_list(self.key, ident, self.step):
            return {"CANCELLED"}
        lists.sync()
        wm = ctx.window_manager
        coll = getattr(wm, f"ridge_list_{self.key}")
        setattr(wm, f"ridge_list_{self.key}_index", next(n for n, r in enumerate(coll) if r.ident == ident))
        return {"FINISHED"}


class RIDGE_OT_list_remove(bpy.types.Operator):
    """Remove the selected item from this design state"""

    bl_idname = "ridge.list_remove"
    bl_label = "Remove from the Ridge project?"
    key: StringProperty()

    def invoke(self, ctx, event):
        ident = lists.current(self.key)
        n = len(lists.picked(self.key)) if self.key in lists.MULTI else 1
        if n > 1:  # (0.39) several selected: one question for them all
            try:
                return ctx.window_manager.invoke_confirm(self, event, title=f"Remove these {n} items?")
            except TypeError:  # (an older Blender: its own question)
                return ctx.window_manager.invoke_confirm(self, event)
        if self.key in ("phases", "states") and ident:  # (0.45) the phase's or state's own trash can, which asks
            sc = ctx.scene
            try:
                if self.key == "phases" and ident != SESSION.phase_id():
                    sc.ridge_phase = ident
                elif self.key == "states" and ident != SESSION.sid:
                    sc.ridge_state = ident
            except Exception as e:
                self.report({"WARNING"}, str(e))
                return {"CANCELLED"}
            return bpy.ops.ridge.delete_phase("INVOKE_DEFAULT") if self.key == "phases" else (
                bpy.ops.ridge.delete_state("INVOKE_DEFAULT"))  # fmt: skip
        if self.key == "xsection_pieces":
            return self.execute(ctx)
        if self.key == "xsections" and ident:  # (0.34) the bin asks first, saying what uses it
            n = SESSION.xsections.xsection_users(ident)
            if n:
                s = "" if n == 1 else "s"
                msg = f"{n} Area{s} and Alignment{s} use “{ident}”: they get the default cross-section, stations none"
                try:
                    return ctx.window_manager.invoke_confirm(self, event, title="Delete this cross-section?",
                                                             message=msg)  # fmt: skip
                except TypeError:  # (an older Blender: no message)
                    return ctx.window_manager.invoke_confirm(self, event)
            return self.execute(ctx)
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        """The bin: the selected rows, all of them (0.39; one question for several, as in QGIS)."""
        ids = lists.picked(self.key) if self.key in lists.MULTI else []
        if len(ids) < 2:
            return self._one(ctx)
        done, said = 0, []
        lists._KEEP_MORE[0] = True
        try:
            for ident in ids:
                if not lists.select(self.key, ident):
                    continue
                try:
                    if "FINISHED" in self._one(ctx):
                        done += 1
                    else:
                        said.append(SESSION.last_result[1] if getattr(SESSION, "last_result", None) else "")
                except Exception as ridge_error:  # (one that can't go doesn't stop the rest; said)
                    ridge_log.caught(ridge_error, "removing one of several selected items")
                    said.append(str(ridge_error))
        finally:
            lists._KEEP_MORE[0] = False
            lists.MORE.pop(self.key, None)
        why = next((t for t in said if t), "")
        lists._note(
            f"{done} of {len(ids)} removed (unsaved until you Save)" + (f". Not removed: {why}" if why else "")
        )
        return {"FINISHED"}

    def _one(self, ctx):
        from .ridge_core import edits

        ident = lists.current(self.key)
        if not ident:
            return {"CANCELLED"}
        p, sid = SESSION.project, SESSION.sid
        if self.key == "xsection_pieces":  # (0.34)
            from .ops import _fail, _ok

            try:
                name = lists.current("xsections")
                k = SESSION.xsections.remove_xsection_piece(name, ident)
                lists._xs_changed(name, k)
                return _ok(self, "Piece removed")
            except Exception as e:
                return _fail(self, e)
        if self.key == "assembly_layers":  # (0.31)
            said = SESSION.assemblies.remove_assembly_layer(lists.current("assemblies"), ident)
            lists.sync_list("assemblies")
            lists.sync_list("assembly_layers")
            from .ops import _ok

            return _ok(self, said)
        if self.key == "area_mix":  # (0.18.6)
            lists._area_mix_changed(SESSION.planting.remove_area_mix(lists.current("planting_areas"), ident))
            return {"FINISHED"}
        if self.key == "forest_mix":  # (0.102.0)
            SESSION.planting.remove_forest_mix(lists.current("plant_library"), ident)
            lists._forest_mix_changed()
            return {"FINISHED"}
        if self.key == "cad_layers":
            return {"CANCELLED"}
        if self.key == "cloud_hidden":  # (0.105.56) a point cloud's hidden area: shown again
            from .ops import _fail, _ok

            try:
                said = lists.cloud_hidden_remove(ident)
            except ValueError as e:
                return _fail(self, e)
            lists.sync_list("cloud_hidden")
            lists.sync_options("point_clouds")
            return _ok(self, said)
        if self.key == "conflicts":  # (0.21) the bin: Keep theirs
            return bpy.ops.ridge.list_action(key="conflicts", action="conflict_theirs")
        if self.key == "inside_list":  # (0.68.0)
            SESSION.remove_area_inside(lists.current("operations"), ident)
            SESSION.build_view()
            lists.sync_list("inside_list")
            lists._note("Removed from inside the Area: Refresh to grade")
            return {"FINISHED"}
        if self.key == "sides_list":  # (0.80.0)
            SESSION.remove_area_inside(lists.current("operations"), ident, "sides")
            SESSION.build_view()
            lists.sync_list("sides_list")
            lists._note("Removed from its sides: Refresh to grade")
            return {"FINISHED"}
        if self.key == "hardscape_stations":  # (0.18)
            lists.select("hardscape", SESSION.hardscape.remove_hardscape_station(lists.current("hardscape"), ident))
            lists.sync_list("hardscape_stations")
            lists.hardscape_preview()
            lists._note("Station removed: Refresh to rebuild the hardscape")
            return {"FINISHED"}
        if self.key == "stations":  # a station of the picked Linear
            SESSION.alignments.remove_station(lists.current("operations"), ident)
            SESSION.station_pick = ""
            SESSION.build_view()
            lists.sync()
            lists._note("Station removed")
            return {"FINISHED"}
        if self.key == "operations":
            SESSION.remove_operation(ident)
        elif self.key in ("objects", "point_clouds"):
            edits.delete(p, p.model.by_guid(ident), sid)
            SESSION.ifc_dirty = True
        elif self.key == "context":
            for el in lists._context_elements(ident):
                edits.delete(p, el, sid)
            SESSION.ifc_dirty = True
        elif lists._kept(self.key) is not None:  # (0.71.0: the standard list; 0.74.0: its app's exceptions)
            from .ops import _fail

            lists._app(self.key).before_remove(self.key, ident)
            try:
                said = SESSION.kept_remove(self.key, ident)
            except ValueError as e:  # (0.105.11: a list that says why it can't, e.g. a material still used)
                return _fail(self, str(e))
            if not said:  # (never silently: a row that couldn't be removed)
                return _fail(self, "That can't be removed")
            lists._app(self.key).after_remove(self.key, ident)
            lists.sync()
            if self.key in ("ponds", "seasons"):  # (0.97.0: what is drawn of it goes too)
                lists._kept_changed(self.key)
            lists._note(said if isinstance(said, str) else "Removed")
            return {"FINISHED"}
        elif self.key == "hardscape":
            try:
                SESSION.hardscape.remove_hardscape(ident)
            except ValueError as e:  # (a retaining wall's row: said, nothing removed)
                from .ops import _fail

                return _fail(self, e)
        elif self.key in ("plants", "plant_species"):  # (Fen 261202: the bin didn't delete) its plants, and it
            said = SESSION.plants.remove_plant_kind(ident)  # (0.43: the same from Lib › Plants)
            SESSION.build_view()
            lists.sync_list("plants")
            lists.sync_list("plant_species")
            lists._note(said + " (unsaved until you Save)")
            return {"FINISHED"}
        elif self.key == "planting_areas":
            from . import planting_view

            for o in planting_view.objects_of(ident):
                if o.get("ridge_kind") == planting_view.PAINT:
                    bpy.data.objects.remove(o)
            SESSION.planting.remove_planting_area(ident)
        SESSION.build_view()
        lists._note("Removed (unsaved until you Save)")
        return {"FINISHED"}


class RIDGE_OT_add_xsection(bpy.types.Operator):
    """Add a cross-section: a copy of the selected one, under a new name"""

    bl_idname = "ridge.add_xsection"
    bl_label = "Add a cross-section"

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            name = SESSION.kept_add("xsections", "xsection_add", lists.current("xsections"))
        except Exception as e:
            return _fail(self, e)
        lists._xs_changed(name)
        return _ok(self, f"Cross-section “{name}” added: its base, pieces and slopes below")


class RIDGE_OT_add_xsection_piece(bpy.types.Operator):
    """Add a piece outward from the base: a swale, a retaining wall, a curb or a shoulder"""

    bl_idname = "ridge.add_xsection_piece"
    bl_label = "Add a piece"
    kind: StringProperty()

    def execute(self, ctx):
        from .ops import _fail, _ok
        from .ridge_core import xsections

        name = lists.current("xsections")
        try:
            k = SESSION.xsections.add_xsection_piece(name, self.kind)
        except Exception as e:
            return _fail(self, e)
        lists._xs_changed(name, k)
        n = SESSION.xsections.xsection_users(name)
        return _ok(self, f"{xsections.KIND_NAMES[self.kind]} added" + (": Refresh to regrade" if n else ""))


class RIDGE_MT_add_cloud_hidden(bpy.types.Menu):
    """Hide an area of the picked point cloud: draw its outline, or use the shape selected (0.105.56)"""

    bl_idname = "RIDGE_MT_add_cloud_hidden"
    bl_label = "Hide an area"

    def draw(self, ctx):
        from .ridge_core import panel

        for action in ("cloud_hide_draw", "cloud_hide_selected"):
            op = self.layout.operator("ridge.list_action", text=panel.LABELS[action])
            op.key, op.action = "point_clouds", action


class RIDGE_MT_add_xsection_piece(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_xsection_piece"
    bl_label = "Add a piece"

    def draw(self, ctx):
        from .ridge_core import xsections

        for kind in xsections.KINDS:
            self.layout.operator("ridge.add_xsection_piece", text=xsections.KIND_NAMES[kind]).kind = kind


class RIDGE_OT_add_assembly_layer(bpy.types.Operator):
    """A layer added at the bottom of the assembly, like the one above it"""

    bl_idname = "ridge.add_assembly_layer"
    bl_label = "Add a layer"

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            k = SESSION.assemblies.add_assembly_layer(lists.current("assemblies"))
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("assemblies")
        lists.sync_list("assembly_layers")
        lists.select("assembly_layers", str(k))
        return _ok(self, "Layer added: its material and thickness are below")


class RIDGE_OT_list_row_action(bpy.types.Operator):
    """An icon on a row (0.31): that row picked, then its action"""

    bl_idname = "ridge.list_row_action"
    bl_label = "Ridge"
    key: StringProperty()
    ident: StringProperty()
    action: StringProperty()

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS.get(props.action, panel.LABELS.get(props.action, ""))

    def invoke(self, ctx, event):
        lists.select(self.key, self.ident)
        return bpy.ops.ridge.list_action("INVOKE_DEFAULT", key=self.key, action=self.action)

    def execute(self, ctx):
        lists.select(self.key, self.ident)
        return bpy.ops.ridge.list_action("EXEC_DEFAULT", key=self.key, action=self.action)


class RIDGE_OT_list_action(bpy.types.Operator):
    """An action on the selected item"""

    bl_idname = "ridge.list_action"
    bl_label = "Ridge"
    key: StringProperty()
    action: StringProperty()

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS.get(props.action, "")

    asked: bpy.props.IntProperty(default=0, options={"SKIP_SAVE", "HIDDEN"})

    def invoke(self, ctx, event):
        # 0.26 (Fen 261204: pushing to the office library "with a double confirm to make sure people
        # get it"): asked once, then once more saying whose projects it reaches
        if self.action in ("assembly_push", "xsection_push"):
            return ctx.window_manager.invoke_props_dialog(self, width=420)
        if self.action in ("assembly_remove", "assembly_delete"):
            return ctx.window_manager.invoke_confirm(self, event)
        if self.action == "grade_vertices":  # (0.44, Fen 261210) asked first when there are stations already
            ask = SESSION.alignments.vertex_stations_warning(lists.current(self.key))
            if ask:
                return ctx.window_manager.invoke_confirm(self, event, title="Stations at every vertex", message=ask,
                                                         confirm_text="Set them again", icon="WARNING")  # fmt: skip
        return self.execute(ctx)

    def draw(self, ctx):
        col = self.layout.column()
        if self.asked == 0:
            what = "cross-section" if self.action == "xsection_push" else "assembly"
            col.label(text=f"Write this {what} to the office library?", icon="QUESTION")
            col.label(text=f"It replaces the office's {what} of the same name.")
        else:
            col.label(text="Sure? Everyone's projects are offered it from now on.", icon="ERROR")
            col.label(text="OK writes it to the office library.")

    def execute(self, ctx):
        from .ops import _fail, _ok

        if self.action in ("assembly_push", "xsection_push") and self.asked == 0 and not bpy.app.background:
            self.asked = 1
            return ctx.window_manager.invoke_props_dialog(self, width=420)
        ident = lists.current(self.key)
        if self.key == "clearing" and self.action.startswith("clear_keep:"):  # (0.105.15) an Area clearing's tree
            try:
                said = SESSION.kept_action("clearing", ident, self.action)
                _clearing_redraw()
                lists.sync_list("clearing")
                lists.select("clearing", SESSION.clearings.now(ident))  # (0.105.17: its copy in this state)
                lists.sync_options("clearing")
            except Exception as e:
                return _fail(self, e)
            return _ok(self, said)
        if self.key == "clearing" and (self.action == "solar_work_out" or self.action.startswith("solar_cut:")):
            # 0.93.0 (Fen 261217): Solar Clearing's Work out, and each tree's button (cut or kept)
            from .ridge_core import panel

            try:
                if self.action == "solar_work_out":
                    said = SESSION.clearings.work_out_solar(ident)
                else:
                    on = SESSION.clearings.solar_cut(ident, panel.solar_cut_key(self.action))
                    said = "Cut from its phase on" if on else "Kept"
                _clearing_redraw()
                lists.sync_list("clearing")
                lists.select("clearing", SESSION.clearings.now(ident))  # (0.105.17: its copy in this state)
                lists.sync_options("clearing")
            except Exception as e:
                return _fail(self, e)
            return _ok(self, said)
        if self.action in ("habitat_work_out", "habitat_effect"):  # (0.47)
            try:
                if self.action == "habitat_work_out":
                    SESSION.habitat.work_out_habitat()
                    lists._habitat_redraw()
                    lists.sync_list("habitat")
                else:
                    SESSION.habitat.clearing_habitat_effect(ident)
                lists.sync_options(self.key)
            except Exception as e:
                return _fail(self, e)
            return _ok(self, "Habitat pattern worked out" if self.action == "habitat_work_out"
                       else "Habitat before and after worked out: in its options")  # fmt: skip
        if self.key == "states" and self.action == "promote":  # (0.45) from the Design states list's options
            if ident and ident != SESSION.sid:
                ctx.scene.ridge_state = ident
            return bpy.ops.ridge.promote("INVOKE_DEFAULT")
        try:
            if self.action in ("conflict_mine", "conflict_theirs"):  # Working Together (0.21)
                msg = SESSION.together.settle_conflict(ident, self.action == "conflict_mine")
                if self.action == "conflict_mine":
                    SESSION.build_view()
                lists.sync()
                return _ok(self, msg)
            if self.action.startswith("section_"):  # (0.26)
                return _ok(self, _section_action(self.action, ident))
            if self.action.startswith("xsection_"):  # 0.43: the office library standard for cross-sections
                said = SESSION.kept_action("xsections", ident, self.action)
                lists.sync()
                from .ridge_core import panel as _panel

                if str(ident).startswith(_panel.OFFICE_ROW):
                    lists.select("xsections", str(ident)[len(_panel.OFFICE_ROW) :])
                return _ok(self, said)
            if self.action == "assembly_from_own":  # 0.43: a hardscape's own layers made an assembly, then Lib
                name = SESSION.assemblies.assembly_action(ident, self.action)
                lists.sync()
                bpy.ops.ridge.go_lib(section="assemblies", value=getattr(SESSION, "last_assembly", ""))
                return _ok(self, name)
            if self.action == "material_picture":  # (0.44) a picture of it: Blender's file browser
                return bpy.ops.ridge.material_picture("INVOKE_DEFAULT", name=str(ident))
            if self.action in ("material_push", "material_pull"):  # (0.44)
                said = SESSION.kept_action("materials", ident, self.action)
                _materials_redraw()
                lists.sync()
                return _ok(self, said)
            if self.action.startswith("assembly_"):  # (0.26; a push asks twice first: invoke)
                name = SESSION.assemblies.assembly_action(ident, self.action)
                _ground_redraw()
                lists.sync()
                if self.action in ("assembly_edit", "assembly_close", "assembly_save", "assembly_push"):
                    lists.sync_options("assemblies")  # (0.33: edit mode opened or ended: its fields and layers)
                    lists.sync_list("assembly_layers")
                return _ok(self, name)
            if self.action == "vertex_even":  # (0.33.4) a straight grade between two vertices
                new, said = SESSION.alignments.even_grade(lists.current("operations"), ident)
                SESSION.build_view()
                lists.sync()
                return _ok(self, said)
            if self.action == "reverse_alignment":  # (0.64.0, Fen 261215)
                _new, said = SESSION.alignments.reverse_alignment(ident)
                SESSION.build_view()
                lists.sync()
                return _ok(self, said)
            if self.action in ("grade_vertices", "grade_new_vertices"):  # (0.33.3; 0.44 new vertices only)
                _new, said = SESSION.alignments.grade_at_vertices(ident, only_new=self.action == "grade_new_vertices")
                SESSION.build_view()
                lists.sync()
                return _ok(self, said)
            if self.action == "area_inside":  # 0.59.0: an Area's spots and break lines, in its Inside collection
                said = SESSION.start_area_inside(ident)
                SESSION.build_view()
                col = next((c for c in bpy.data.collections if c.get("ridge_tin") == ident), None)
                if col is not None:
                    _activate_collection(col)
                lists.sync()
                return _ok(self, said)
            if self.action in ("area_spot", "area_break"):  # 0.61.0: asked how high, then straight into drawing
                what = "SPOT" if self.action == "area_spot" else "BREAK"
                if bpy.app.background:
                    return _ok(self, "Inside the Area: needs the 3D View")
                return bpy.ops.ridge.area_inside_draw("INVOKE_DEFAULT", area=ident, what=what)
            if self.action == "tin_check":
                return _ok(self, SESSION.check_tin(ident))
            if self.action == "tin_downsample":
                n = SESSION.downsample_curves(ident)
                SESSION.build_view()
                return _ok(self, f"{n} curves converted to polylines")
            if self.action == "tin_boundary":
                return _ok(self, "Draw a closed curve in the TIN's 'Boundary' collection, then Refresh")
            if self.action == "tin_boundary_auto":
                from .ridge_core import tin

                SESSION.set_operation_option(ident, "boundary", tin.BOUNDARY_AUTO)
                SESSION.ifc_dirty = True
                SESSION.build_view()
                return _ok(self, "Automatic boundary: Refresh to rebuild the TIN with it")
            if self.action == "tin_inputs":
                return _ok(self, "Draw breaks (curves) and spots (vertices of 'Spots') in the TIN's collection")
            if self.action == "detail_here":
                return bpy.ops.ridge.detail_here()
            # 0.105.49 (Fen 261224: "an option under point clouds to add polygon(s) that hide areas of the point
            # cloud"): drawn corner by corner, or the selected shape's outline; the last or all shown again
            if self.action == "cloud_hide_draw":
                try:
                    return bpy.ops.ridge.draw_dims("INVOKE_DEFAULT", into="CLOUD_HIDE", shape="LINE")
                except RuntimeError:  # (no 3D view to draw in: said)
                    return _fail(self, ValueError("Draw the area in the 3D view, or select a closed curve"))
            if self.action == "cloud_hide_selected":
                return _ok(self, lists.cloud_hide_selected(ctx, ident))
            if self.action in ("cloud_show_last", "cloud_show_all"):
                return _ok(self, lists.cloud_show(ident, self.action == "cloud_show_all"))
            if self.action == "cad_reread":  # (0.19) the linked drawing read again now
                said = SESSION.cad.reread_cad(ident)
                SESSION.build_view()
                lists.sync()
                return _ok(self, said or "The drawing was read again")
            if self.action == "plan_camera":  # (0.71.0) looking straight down on the plan
                from . import section_view

                cam = section_view.plan_camera(SESSION, ident)
                return _ok(self, f"Looking down through “{cam.name}”")
            if self.key == "wind_studies" and self.action == "wind_run":  # (0.103.0) in the background, overnight
                from . import wind_run

                return _ok(self, wind_run.start(ident))
            # (0.71.0: the standard list's own buttons; 0.105.11: but for the ones that are this app's own)
            if lists._kept(self.key) is not None and not lists._app(self.key).owns(self.action):
                said = SESSION.kept_action(self.key, ident, self.action)
                lists._kept_changed(self.key)
                return _ok(self, said)
            if self.action == "structure_add":  # (0.71.0: a button of the building's)
                return bpy.ops.ridge.structure_add("INVOKE_DEFAULT")
            if self.action in ("dimension_again", "leader_again"):  # (0.105.36) its points clicked again
                return bpy.ops.ridge.note_click("INVOKE_DEFAULT", kind=self.action.split("_")[0], again=ident)
            if self.action == "note_free":
                said = SESSION.kept_action(self.key, ident, self.action)
                lists._notes_redraw(self.key)
                lists.sync_options(self.key)
                return _ok(self, said)
            if self.action == "building_select":  # (0.71.0, Fen 261215) every part of the building selected
                return _ok(self, _select_building(ctx, ident))
            if self.action in ("building_remove_part", "building_restore_parts"):  # (0.105.35, Fen 261223)
                if self.action == "building_restore_parts":
                    said = SESSION.structures.restore_parts(ident)
                else:
                    from . import scan_view

                    parts = [o.get("ridge_guid") for o in ctx.selected_objects
                             if o.get("ridge_kind") == scan_view.PART and o.get(scan_view.BUILDING) == ident
                             and o.get("ridge_part") != "opening"]  # fmt: skip
                    said = SESSION.structures.remove_parts(ident, parts)
                _buildings_redraw()
                lists.sync_list("buildings")
                return _ok(self, said)
            if self.action == "forest_even":  # (0.102.0) a Forest's species all the same share
                said = SESSION.planting.even_forest_mix(lists.current("plant_library"))
                lists._forest_mix_changed()
                return _ok(self, said)
            if self.action == "building_make_ifc":  # (0.100.0, Fen 261220) the picked light buildings built whole
                _new, said = SESSION.structures.make_ifc(lists.picked("buildings") or [ident])
                _buildings_redraw()
                lists.sync_list("buildings")
                return _ok(self, said)
            if self.action == "linked_centre":  # (0.70.0, Fen 261215) a linked building put at the property's centre
                said = SESSION.structures.linked_to_property_centre(ident)
                SESSION.build_view()
                lists.sync_options(self.key)
                return _ok(self, said)
            if self.key == "analyses":
                return lists._analysis_action(self, ctx, ident)
            if self.key == "plant_species":  # 0.43: Lib › Plants' buttons (and a value's ×)
                said = SESSION.plants.species_action(ident, self.action)
                lists._plants_redraw()
                lists.sync()
                return _ok(self, said or "Done")
            if self.key == "plants":
                return lists._plant_action(self, ctx, ident)
            if self.key == "office_library":  # (0.23)
                return lists._office_action(self, ctx)
            if self.key == "planting_areas":
                return lists._planting_area_action(self, ctx, ident)
        except Exception as e:
            return _fail(self, e)
        return {"FINISHED"}


def _labels():
    from .ridge_core import panel

    return panel.LABELS, panel.TIPS


class RIDGE_OT_add_analysis(bpy.types.Operator):
    """Add a terrain analysis (cut and fill per elevation band) over an area, with an optional baseline"""

    bl_idname = "ridge.add_analysis"
    bl_label = _labels()[0]["analysis_title"]
    name: StringProperty(name=_labels()[0]["analysis_name"], default="Floodplain storage")
    # operators can't hold objects: the pickers search Blender's objects by name
    area: StringProperty(name=_labels()[0]["analysis_area"], description=_labels()[1]["analysis_area"])
    baseline: StringProperty(name=_labels()[0]["analysis_baseline"], description=_labels()[1]["analysis_baseline"])

    def invoke(self, ctx, event):
        # RDG report (0.6.7): the dialog only asked for a name. The active object is offered first.
        obj = ctx.active_object
        from . import analysis_view

        self.area = obj.name if obj is not None and analysis_view.usable(obj, "area") else ""
        self.baseline = ""
        return ctx.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, ctx):
        col = self.layout.column()
        col.prop(self, "name")
        col.prop_search(self, "area", bpy.data, "objects", icon="OUTLINER_OB_CURVE")
        col.prop_search(self, "baseline", bpy.data, "objects", icon="OUTLINER_OB_CURVE")
        if not self.area:
            col.label(text="Draw the area as a closed curve or a mesh first, then choose it", icon="INFO")

    def execute(self, ctx):
        from . import analysis_view
        from .ops import _fail, _ok

        area_obj = bpy.data.objects.get(self.area) if self.area else None
        if area_obj is None:
            return _fail(self, "No analysis added: choose its area (a closed curve or a mesh)")
        area, why = analysis_view.object_geometry(area_obj, "area")
        if area is None:
            return _fail(self, why)
        base = None
        if self.baseline:
            base_obj = bpy.data.objects.get(self.baseline)
            if base_obj is None:
                return _fail(self, f"No object called “{self.baseline}” for the baseline")
            base, why = analysis_view.object_geometry(base_obj, "baseline")
            if base is None:
                return _fail(self, why)
        SESSION.kept_add("analyses", "analysis_from_layer", (area, base), self.name)
        lists.sync()
        return _ok(self, f"Analysis “{self.name}” added: Run analysis")


class RIDGE_OT_export_analysis(bpy.types.Operator):
    """Write the analysis report (SVG pages and a CSV table) into a folder"""

    bl_idname = "ridge.export_analysis"
    bl_label = "Export the analysis report"
    ident: StringProperty(options={"HIDDEN"})
    directory: StringProperty(subtype="DIR_PATH")

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            files = SESSION.analyses.export_analysis(self.ident, self.directory)
        except Exception as e:
            return _fail(self, e)
        n = sum(1 for f in files if str(f).endswith(".svg"))
        return _ok(
            self, f"Report: {n} SVG pages and a CSV table in {self.directory} (QGIS also binds them into a PDF)"
        )


class RIDGE_OT_add_tin(bpy.types.Operator):
    """A TIN from the selected objects (curves: breaks; meshes: spot elevations), or an empty one
    to draw its breaks and spots in"""

    bl_idname = "ridge.add_tin"
    bl_label = "TIN…"
    name: StringProperty(name="Name", default="")
    use_selection: BoolProperty(
        name="From the selected objects", default=False,
        description="Curves become its breaks, meshes' vertices its spot elevations (copies: the originals stay)",
    )  # fmt: skip

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["add_tin"]

    def _sources(self, ctx):
        from .view import KIND as _K

        return [o for o in ctx.selected_objects if o.type in ("CURVE", "MESH") and not o.get(_K)]

    def invoke(self, ctx, event):
        src = self._sources(ctx)
        self.use_selection = bool(src)  # from the menu: the selection, if there is one
        self.name = " + ".join(o.name for o in src) if src else "Drawn"
        return ctx.window_manager.invoke_props_dialog(self)

    def draw(self, ctx):
        self.layout.prop(self, "name")
        src = self._sources(ctx)
        if src:
            self.layout.prop(self, "use_selection", text=f"From the {len(src)} selected objects")
        else:
            self.layout.label(text="Empty: draw its breaks and spots in its collection", icon="INFO")

    def execute(self, ctx):
        from . import tin_view
        from .ops import _fail, _ok

        src = self._sources(ctx) if self.use_selection else []
        try:
            guid = SESSION.add_tin(self.name.strip() or "TIN")
            SESSION.build_view()
            if not src:
                return _ok(self, "TIN added: draw breaks (curves) and spots in its collection, then Refresh")
            n = tin_view.add_from_objects(SESSION, guid, src)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"TIN added: {n['break']} breaks and {n['spot']} spot elevations from the selection. "
                   "Refresh to build the terrain")  # fmt: skip


def _bundle(role):
    """The Targets curve object (made if there is none yet). (Areas and Alignments are an object each since
    0.105.34: `display.new_line_object`.)"""
    from . import display
    from .ridge_core.naming import Names
    from .view import KIND as _K
    from .view import collection, link_only_to

    obj = next((o for o in bpy.data.objects if o.get(_K) == role and o.type == "CURVE"), None)
    if obj is None:
        obj = display._bundle_object(Names.layer(role), role, [], role == "areas", SESSION.scale)
        link_only_to(obj, collection("group:terrain"))
    return obj


def _start_line(role, ctx) -> int:
    """A starting line at the 3D cursor, on the ground there, selected and ready to reshape in Edit Mode: an Area (a
    square) or an Alignment (a line) as an object of its own (0.105.34), a Target as a spline of the Targets
    object. Returns its spline's index in its object."""
    import numpy as np

    from . import display
    from .ridge_core.sampling import GradeSampler
    from .view import collection, link_only_to

    p, sc = SESSION.project, SESSION.scale
    c = np.array(ctx.scene.cursor.location, float) / sc
    z = GradeSampler(p, SESSION.sid).sample(np.atleast_2d(c[:2]))[0]
    z = (float(z) + p.origin[2]) if np.isfinite(z) else c[2]
    half = 15.0  # project units: a 30 by 30 square, a 60 long line
    if role == "areas":
        xy = [(-half, -half), (half, -half), (half, half), (-half, half)]
    else:
        xy = [(-2 * half, 0.0), (2 * half, 0.0)]
    world = [((c[0] + dx) * sc, (c[1] + dy) * sc, z * sc) for dx, dy in xy]
    if role in ("areas", "linears"):
        obj = display.new_line_object(role, world, role == "areas")
        link_only_to(obj, collection("group:terrain"))
        sp = obj.data.splines[0]
        for q in sp.points:
            q.select = True
    else:
        obj = _bundle(role)
        obj.show_in_front = True
        for sp in obj.data.splines:
            for q in sp.points:
                q.select = False
        sp = obj.data.splines.new("POLY")
        sp.points.add(len(xy) - 1)
        for q, w in zip(sp.points, world):
            # (0.105.32: the object's origin is the middle of its lines, not the world's zero)
            q.co = (*display.bundle_local(obj, w), 1.0)
            q.select = True
        sp.use_cyclic_u = False
    try:
        for o in ctx.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "lists._start_line")
    return len(obj.data.splines) - 1


def _start_drawing(into, shape):
    return bpy.ops.ridge.draw_dims("INVOKE_DEFAULT", into=into, shape=shape)


def _draw_instead(op, ctx, into, shape):
    """From the + menu: drawn in the 3D View, point by point where the mouse meets the terrain (0.56.4, Fen 261213:
    "I dont like relying on the 3d cursor, would prefer to draw it in the viewport with the location hitting exactly
    where the cursor hits the terrain"): the drawing tool (draw_tool), which shows each side's length and angle
    and finishes with Enter or a right click. Called from a script (execute), or with no 3D View: at the 3D cursor,
    as before."""
    area = ctx.area if ctx.area is not None and ctx.area.type == "VIEW_3D" else None
    if area is None:
        return op.execute(ctx)
    try:
        return lists._start_drawing(into, shape)  # (as lists has it: a test stands in for it there)
    except Exception as e:  # never silently: at the 3D cursor instead
        ridge_log.caught(e, f"starting to draw a {into.lower()} in the view")
        return op.execute(ctx)


class RIDGE_OT_add_area(bpy.types.Operator):
    """An Area: a square at the 3D cursor in the Areas object, to reshape; Refresh grades it"""

    bl_idname = "ridge.add_area"
    bl_label = "Area"

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["add_area"]

    def invoke(self, ctx, event):
        return _draw_instead(self, ctx, "AREA", "RECT")

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            _start_line("areas", ctx)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Area started at the 3D cursor: reshape it in Edit Mode (Tab), move it up or down for "
                   "its elevation, then Refresh")  # fmt: skip


class RIDGE_OT_add_linear(bpy.types.Operator):
    """An Alignment: a line at the 3D cursor in the Alignments object, to reshape; Refresh grades it"""

    bl_idname = "ridge.add_linear"
    bl_label = "Alignment"

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["add_linear"]

    def invoke(self, ctx, event):
        return _draw_instead(self, ctx, "LINEAR", "LINE")

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            _start_line("linears", ctx)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Alignment started at the 3D cursor on the ground: reshape it in Edit Mode (Tab; its points' "  # noqa: E501
                   "heights are the Alignment's), then Refresh")  # fmt: skip


class RIDGE_OT_add_wall(bpy.types.Operator):
    """A retaining wall: a line at the 3D cursor in the Alignments object, to reshape between the operations it
    divides; Refresh makes it a wall"""

    bl_idname = "ridge.add_wall"
    bl_label = "Retaining wall"

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["add_wall"]

    def invoke(self, ctx, event):
        return _draw_instead(self, ctx, "WALL", "LINE")

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            _start_line("linears", ctx)
            SESSION.alignments.pending_walls += 1  # (0.48, Fen 261211: its own kind in the + menu)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Retaining wall started at the 3D cursor: reshape it in Edit Mode (Tab) between the "
                   "operations it divides, then Refresh")  # fmt: skip


class RIDGE_OT_edit_operation(bpy.types.Operator):
    """Edit it: an Area or an Alignment in Edit Mode with only its points selected; a TIN's
    collection active with its breaks selected"""

    bl_idname = "ridge.edit_operation"
    bl_label = "Edit"
    ident: StringProperty(options={"HIDDEN"})

    def execute(self, ctx):
        from .ops import _fail, _ok
        from .ridge_core import grading

        try:
            el = SESSION.project.model.by_guid(self.ident)
            if grading.kind_of(el) is not None and not SESSION.line_shown(self.ident):
                lists.set_shown("operations", self.ident, True)  # editing a hidden one shows it
            lists.select_in_view(ctx, "operations", self.ident)
            obj = ctx.view_layer.objects.active
            if grading.kind_of(el) is not None and obj is not None and obj.type == "CURVE" and ctx.mode == "OBJECT":
                bpy.ops.object.mode_set(mode="EDIT")
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"Editing {el.Name}: move its points, then Refresh")


class RIDGE_OT_add_target(bpy.types.Operator):
    """A target line: a line at the 3D cursor in the Targets object, to reshape; sides grade to it"""

    bl_idname = "ridge.add_target"
    bl_label = "Target line"

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["add_target"]

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            _start_line("targets", ctx)
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Target line started at the 3D cursor: reshape it (Tab), Refresh, then choose it in an "
                   "Area's or an Alignment's options (Sides: Target line)")  # fmt: skip


class RIDGE_MT_target_line(bpy.types.Menu):
    """The Target line dropdown: the project's target lines, by id (0.8.8)."""

    bl_idname = "RIDGE_MT_target_line"
    bl_label = "Target line"

    def draw(self, ctx):
        ident = lists.current("operations")
        if not ident or SESSION.project is None:
            return
        view = lists.options("operations", ident)
        if view is None:  # (an item no longer in the file)
            return
        f = next((f for f, _v in view.fields if f.key == "TargetLine"), None)
        now = next((v for f2, v in view.fields if f2.key == "TargetLine"), "")
        for value, label in f.choices if f else ():
            op = self.layout.operator("ridge.set_option_value", text=label,
                                      icon="CHECKMARK" if value == now else "BLANK1")  # fmt: skip
            op.field, op.value = "TargetLine", value


class RIDGE_OT_set_option_value(bpy.types.Operator):
    """Use this"""

    bl_idname = "ridge.set_option_value"
    bl_label = "Set"
    bl_options = {"INTERNAL"}
    key: StringProperty(default="operations")
    field: StringProperty()
    value: StringProperty()

    def execute(self, ctx):
        from .ops import _fail

        try:
            lists.set_option(self.key, lists.current(self.key), self.field, self.value)
        except Exception as e:
            return _fail(self, e)
        return {"FINISHED"}


PICK_ASK = "__ask__"  # the pulldown's own button: no value yet, its choices are shown


def choice_rows(key, field) -> list:
    """[(value as the operator takes it, its label, whether it is the one chosen)] for one option field of the
    picked item of a list, as they are now (none when the field has no choices)."""
    try:
        view = lists.options(key, lists.current(key)) if SESSION.project is not None else None
        f = next((f for f, _v in view.fields if f.key == field), None) if view is not None else None
        now = next((v for f2, v in view.fields if f2.key == field), "") if view is not None else ""
        if f is None or not f.choices:
            return []
        return [
            (str(k) if str(k) else lists.NO_CHOICE, str(label), str(k) == str(now or "")) for k, label in f.choices
        ]
    except Exception as e:  # never silently, never in the way of the panel
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, f"the choices of {key}'s {field}")
        return []


def draw_choices(layout, key, field) -> int:
    """The choices as a menu's rows, each a button that sets it. Returns how many."""
    rows = choice_rows(key, field)
    for value, label, chosen in rows:
        op = layout.operator("ridge.pick_choice", text=label, icon="CHECKMARK" if chosen else "BLANK1")
        op.key, op.field, op.value = key, field, value
    if not rows:
        layout.label(text="Nothing to choose from", icon="INFO")
    return len(rows)


class RIDGE_OT_pick_choice(bpy.types.Operator):
    """Choose one"""

    # 0.105.39 (Fen 261223: "even when I make an assembly and refresh, and then go back to a hardscape, that
    # assembly isnt offered in the assemblies pulldown": only a dash). 0.105.31 drew this as Blender's own pulldown
    # of an operator's choices, which asks for the choices before the button's list and field are set on it: asked
    # of no field, it had none. Now its button opens a menu drawn from the list and field the button carries, each
    # row a button of this same operator with its value: nothing is asked before it is known what of.
    bl_idname = "ridge.pick_choice"
    bl_label = "Choose"
    bl_options = {"INTERNAL"}
    key: StringProperty(default="operations")
    field: StringProperty()
    value: StringProperty(default=PICK_ASK)

    @classmethod
    def description(cls, ctx, props):
        try:
            view = lists.options(props.key, lists.current(props.key))
            return next(f.tip for f, _v in view.fields if f.key == props.field) or "Choose one"
        except Exception:  # noqa: BLE001 (a hover text: the plain one)
            return "Choose one"

    def invoke(self, ctx, event):
        if self.value != PICK_ASK:
            return self.execute(ctx)
        key, field = self.key, self.field
        ctx.window_manager.popup_menu(lambda menu, _c: draw_choices(menu.layout, key, field), title="")
        return {"FINISHED"}

    def execute(self, ctx):
        from .ops import _fail

        if self.value == PICK_ASK:
            return {"CANCELLED"}  # (asked without a window: nothing to choose in)
        try:
            value = "" if self.value == lists.NO_CHOICE else self.value
            lists.set_option(self.key, lists.current(self.key), self.field, value)
        except Exception as e:
            return _fail(self, e)
        return {"FINISHED"}


class RIDGE_OT_rail_preview(bpy.types.Operator):
    """Rail Preview of the selected operation(s) (Fen 0.9.0); clicked again: off"""

    bl_idname = "ridge.rail_preview"
    bl_label = "Rail preview"
    mode: StringProperty(default="precise", options={"SKIP_SAVE"})

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["rail_toggle"]

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            mode = "off" if self.mode == SESSION.rails.rail_preview_mode else self.mode
            SESSION.rails.set_rail_preview(mode)
            SESSION.overlay_kept()  # (0.70.0: kept with the file)
            update_rail_pick()
            SESSION.build_rail_preview(edited=SESSION.edited_lines() if SESSION.rails.rail_preview_on else {})
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Rail preview off" if mode == "off" else "Rail preview on")


class RIDGE_OT_rail_pick(bpy.types.Operator):
    """Preview this one's rails too (besides the selected row): Blender's lists choose one row"""

    bl_idname = "ridge.rail_pick"
    bl_label = "Preview its rails"
    bl_options = {"INTERNAL"}
    ident: StringProperty(options={"SKIP_SAVE"})

    def execute(self, ctx):
        ticked = rail_ticked()
        (ticked.discard if self.ident in ticked else ticked.add)(self.ident)
        update_rail_pick()
        from . import preview_now

        preview_now()
        return {"FINISHED"}


def rail_ticked() -> set:
    """Operations ticked for the rail preview (besides the selected row)."""
    if not hasattr(SESSION, "_rail_ticked"):
        SESSION._rail_ticked = set()
    return SESSION._rail_ticked


def update_rail_pick() -> None:
    """The rail preview shows the selected row and the ticked ones."""
    if SESSION.project is None:
        return
    cur = lists.current("operations")
    SESSION.rails.set_rail_preview(pick=rail_ticked() | ({cur} if cur else set()))


class RIDGE_MT_profile(bpy.types.Menu):
    """An Area's or an Alignment's Profile dropdown: the project's profiles (they change), then New
    profile… and Edit profile…"""

    bl_idname = "RIDGE_MT_profile"
    bl_label = "Profile"

    def draw(self, ctx):
        from .ridge_core import grading, panel, profiles

        ident = lists.current("operations")
        if not ident or SESSION.project is None:
            return
        now = grading.params(SESSION.project.model.by_guid(ident))["Profile"]
        for name in profiles.choices(SESSION.project):  # (and the presets: crown, swale …)
            op = self.layout.operator("ridge.set_profile", text=name, icon="CHECKMARK" if name == now else "BLANK1")
            op.name = name
        self.layout.separator()
        for new in (True, False):
            op = self.layout.operator("ridge.profile", text=panel.LABELS["profile_new" if new else "profile_edit"],
                                      icon="ADD" if new else "GREASEPENCIL")  # fmt: skip
            op.new = new


class RIDGE_OT_set_profile(bpy.types.Operator):
    """Use this cross-section"""

    bl_idname = "ridge.set_profile"
    bl_label = "Use cross-section"
    name: StringProperty()

    def execute(self, ctx):
        from .ops import _fail

        try:
            lists.set_option("operations", lists.current("operations"), "Profile", self.name)
        except Exception as e:
            return _fail(self, e)
        return {"FINISHED"}


class RIDGE_OT_profile(bpy.types.Operator):
    """New profile… / Edit profile… (the fields of ridge_core.panel.PROFILE_FIELDS, as in QGIS)"""

    bl_idname = "ridge.profile"
    bl_label = "Profile"
    new: BoolProperty(default=False)
    name: StringProperty(name="Name")
    base_width: FloatProperty(name="Base width", min=0.0, soft_max=1000.0, precision=2)
    cut_run: FloatProperty(name="Cut slope 1:", min=0.1, soft_max=100.0, default=3.0, precision=2)
    fill_run: FloatProperty(name="Fill slope 1:", min=0.1, soft_max=100.0, default=3.0, precision=2)
    users: IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    station: StringProperty(options={"HIDDEN", "SKIP_SAVE"})  # a station's cross-section (Fen 261125)

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["profile_new" if props.new else "profile_edit"]

    def invoke(self, ctx, event):
        guid = lists.current("operations")
        v = (
            SESSION.alignments.station_profile_of(guid, self.station)
            if self.station
            else SESSION.alignments.profile_of(guid)
        )
        self.name = "" if self.new else v["name"]
        self.base_width, self.cut_run, self.fill_run = v["base_width"], v["cut_run"], v["fill_run"]
        self.users = v["users"]
        return ctx.window_manager.invoke_props_dialog(
            self, title="New cross-section" if self.new else "Edit cross-section"
        )

    def draw(self, ctx):
        users = self.users
        if not self.new and users > 1:
            self.layout.label(
                text=f"{users} Areas and Alignments use this cross-section: they all change", icon="INFO"
            )
        from .ridge_core import panel

        length = panel.unit_text(SESSION.project)
        for f in panel.PROFILE_FIELDS:  # labels with units (0.9.0)
            self.layout.prop(self, f.key, text=panel.field_label(f, length))

    def execute(self, ctx):
        from .ops import _fail, _ok

        values = {f: getattr(self, f) for f in ("name", "base_width", "cut_run", "fill_run")}
        try:
            if self.station:
                new = SESSION.alignments.save_station_profile(
                    lists.current("operations"), self.station, values, self.new
                )
                lists.select("operations", new)
            else:
                SESSION.alignments.save_profile(lists.current("operations"), values, self.new)
            SESSION.build_view()
        except Exception as e:
            return _fail(self, e)
        what = f"Cross-section “{self.name}” made and chosen" if self.new else f"Cross-section “{self.name}” changed"
        return _ok(self, what + ": Refresh to regrade")


_VERTEX_ITEMS = []  # Blender needs dynamic enum items kept alive
DELETED = "-"  # a vertex station whose vertex is gone (panel: "")


def _vertex_items(self, ctx):
    from .enum_items import keep
    from .ridge_core import panel  # noqa: F401

    out = []
    try:
        key = lists.current("stations") if self is None else None  # (the menu: the picked station's)
        fields = dict((f.key, f) for f, _v in SESSION.alignments.station_dialog(lists.current("operations"), key))
        out = [(v or DELETED, label, "") for v, label in fields["vertex"].choices]
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "station vertex choices")
    return keep("vertex", out or [("1", "1", "")])


class RIDGE_OT_station(bpy.types.Operator):
    """Add station… / edit a station (the fields of ridge_core.panel.STATION_FIELDS, as in QGIS)"""

    bl_idname = "ridge.station"
    bl_label = "Station"
    key: StringProperty(options={"SKIP_SAVE"})  # "": a new station
    kind: EnumProperty(name="Kind", items=[("vertex", "At a vertex", ""), ("number", "At a station number", "")],
                       default="number")  # fmt: skip
    vertex: EnumProperty(name="Vertex", items=_vertex_items)
    offset: FloatProperty(name="Offset", precision=2, soft_min=-1e4, soft_max=1e4)
    station: FloatProperty(name="Station", precision=2, soft_min=-1e5, soft_max=1e6)
    name: StringProperty(name="Name")

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS["station_add"]

    def invoke(self, ctx, event):
        vals = {f.key: v for f, v in SESSION.alignments.station_dialog(lists.current("operations"), self.key or None)}
        self.kind = vals["kind"]
        try:
            self.vertex = str(vals["vertex"])
        except TypeError:  # (not among the choices: the first)
            pass
        self.offset, self.station, self.name = float(vals["offset"]), float(vals["station"]), vals["name"]
        return ctx.window_manager.invoke_props_dialog(self, title="Edit station" if self.key else "Add station")

    def draw(self, ctx):
        from .ridge_core import panel

        length = panel.unit_text(SESSION.project)
        for f in panel.STATION_FIELDS:
            if not panel.depends_met(f, {"kind": self.kind}):  # only the chosen kind's fields
                continue
            row = self.layout.row()
            row.prop(self, f.key, text=panel.field_label(f, length))

    def execute(self, ctx):
        from .ops import _fail, _ok

        values = {k: getattr(self, k) for k in ("kind", "vertex", "offset", "station", "name")}
        try:
            if self.key:
                SESSION.alignments.edit_station(lists.current("operations"), self.key, values)
            else:
                SESSION.alignments.add_station(lists.current("operations"), values)
            SESSION.build_view()
            lists.sync()
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Station changed" if self.key else "Station added")


class RIDGE_OT_plants_live(bpy.types.Operator):
    """On: plants and Planting Areas are redrawn as you change them. Off: they wait for Refresh (quick: no terrain is rebuilt)"""  # noqa: E501

    bl_idname = "ridge.plants_live"
    bl_label = "Update as you change them"

    def execute(self, ctx):
        SESSION.plants.set_plants_live(not SESSION.plants.plants_live)
        if SESSION.plants.plants_live and SESSION.plants.plants_pending:
            SESSION.plants.plants_pending = False
            SESSION.build_view()
        return {"FINISHED"}


class RIDGE_MT_cloud_material(bpy.types.Menu):
    """A point cloud mesh's material: its points' own colors, or one of this file's materials."""

    bl_idname = "RIDGE_MT_cloud_material"
    bl_label = "Material"

    def draw(self, ctx):
        op = self.layout.operator("ridge.set_option_value", text="The points' own colors")
        op.key, op.field, op.value = "point_clouds", "MeshMaterial", ""
        for m in sorted(bpy.data.materials, key=lambda m: m.name.lower()):
            if m.name.startswith(("Ridge ", "_ridge")):
                continue
            op = self.layout.operator("ridge.set_option_value", text=m.name)
            op.key, op.field, op.value = "point_clouds", "MeshMaterial", m.name


def _library_items(self, ctx):
    from . import plant_models

    global _LIBRARY_ITEMS
    _LIBRARY_ITEMS = [(p, name, p) for p, name in plant_models.library_models()] or [("", "No models found", "")]
    return _LIBRARY_ITEMS


_LIBRARY_ITEMS = []


class RIDGE_OT_pick_library_model(bpy.types.Operator):
    """Choose this plant's model from the model library (Botaniq's, or the folder set in Planting's Advanced): a search of its models by name"""  # noqa: E501

    bl_idname = "ridge.pick_library_model"
    bl_label = "Choose from the library"
    bl_property = "model"
    model: EnumProperty(name="Model", items=_library_items)

    def invoke(self, ctx, event):
        ctx.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from . import plant_models
        from .ops import _fail

        if not self.model:
            return _fail(self, ValueError("No plant models found: set the model library's folder in Planting's "
                                          "Advanced"))  # fmt: skip
        try:
            objs, done = plant_models.append_model(self.model)
        except Exception as e:
            return _fail(self, e)
        try:
            return use_model(self, ctx, objs)
        finally:
            done()


SECTION_IMAGE = "Ridge assembly section"


def assembly_section_image():
    """The picked assembly's cross-section as a small picture (0.26, Fen 261204: "ideally if we
    could see a cross section when you select that"): a Blender panel can't draw freely, so the
    picture is made (ridge_core.assemblies.section_pixels, the same one QGIS shows) and shown as a
    large icon. None when no assembly is picked."""
    import numpy as np

    from .ridge_core import assemblies

    rows = SESSION.assemblies.assembly_section(lists.current("assemblies")) if SESSION.project is not None else []
    if not rows:
        return None
    key = repr(rows)
    img = bpy.data.images.get(SECTION_IMAGE)
    if img is not None and img.get("ridge_key") == key:
        return img
    px = assemblies.section_pixels(rows, 256, 128)
    if img is None or tuple(img.size) != (256, 128):
        if img is not None:
            bpy.data.images.remove(img)
        img = bpy.data.images.new(SECTION_IMAGE, 256, 128, alpha=True)
    img.pixels.foreach_set((px[::-1].astype(np.float32) / 255.0).ravel())  # (Blender's rows run bottom up)
    img["ridge_key"] = key
    img.update()
    # 0.105.39 (Fen 261223: Blender's "Images are not automatically saved with the file. Save 1 modified image(s)"
    # at every save after an assembly was picked): a picture whose pixels were written is "modified" to Blender
    # until it is saved or kept in the .blend. It is kept in the .blend (a few kilobytes), so nothing is asked
    try:
        img.pack()
    except RuntimeError as e:  # never silently; the picture is still shown
        ridge_log.caught(e, "keeping the assembly's cross-section picture")
    try:
        img.preview_ensure()
        img.preview.reload()
    except (AttributeError, RuntimeError) as e:  # (no previews without a window: the rows still say it)
        ridge_log.caught(e, "the assembly's cross-section picture")
    return img


def _soil_object(ident):
    """The object standing for a soil unit (its outline) or a test pit (its marker)."""
    from . import soil_view

    mine = (soil_view.OUTLINE, soil_view.PIT)
    return next((o for o in bpy.data.objects if o.get("ridge_guid") == ident and o.get("ridge_kind") in mine), None)


def _soils_redraw():
    from . import soil_view

    soil_view.show(SESSION)


class RIDGE_OT_add_test_pit(bpy.types.Operator):
    """A test pit at the 3D cursor: it starts as the soil survey's horizons there, to type over. Its horizons replace the survey's for the soil unit it stands in"""  # noqa: E501

    bl_idname = "ridge.add_test_pit"
    bl_label = "Add a test pit"

    def execute(self, ctx):
        from .ops import _fail, _ok

        if SESSION.project is None:
            return _fail(self, ValueError("Open a project first"))
        c, sc = ctx.scene.cursor.location, SESSION.scale
        try:
            guid = SESSION.kept_add("soils", "soil_pit_click", (c.x / sc, c.y / sc))
            _soils_redraw()
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("soils")
        lists.select("soils", guid)
        return _ok(self, "Test pit added at the 3D cursor with the survey's horizons there: type over them below")


def draw_soils(layout, ctx):
    """Terrain › Soils (0.27; 0.31, Fen 261205): Show soil lines and labels just under its own checkbox,
    the units and pits, the switches, the Key (every color, each adjustable), and Info at the bottom."""
    from .ridge_core import panel

    # 0.42 (Fen 261209): inside the Soils caret (its checkbox: all soils), two carets: Soils (SSURGO), and SOCMA
    outer = layout
    header, layout = outer.panel("ridge_soils_ssurgo", default_closed=False)
    header.label(text=panel.LABELS["soils_ssurgo"])
    if layout is not None:
        _draw_soils_ssurgo(layout, ctx)
    _draw_socma(outer, ctx)


def _draw_soils_ssurgo(layout, ctx):
    from .ridge_core import panel

    col = layout.column(align=True)
    for key in panel.SOIL_SHOW:
        lists.split_row(col, panel.LABELS[key]).prop(ctx.scene, f"ridge_{key}", text="")
    if not SESSION.soils.has_soils():
        lists.info_line(layout, panel.LABELS["soils_from_qgis"])
    lists.draw(layout.column(), ctx, "soils", add_operator="ridge.add_test_pit", move=False, rows=4)
    col = layout.column(align=True)
    lists.split_row(col, panel.LABELS["soil_blend"]).prop(ctx.scene, "ridge_soil_blend", text="")
    for key in panel.SOIL_SWITCHES:  # (0.33: the soil under the terrain always: the ground is a solid)
        lists.split_row(col, panel.LABELS[key]).prop(ctx.scene, f"ridge_{key}", text="")
    header, body = layout.panel("ridge_soils_key", default_closed=True)
    header.label(text=panel.LABELS["soils_key"])
    if body is not None:
        box = body.box().column(align=True)
        items = list(getattr(ctx.window_manager, "ridge_soil_key", []))
        if not items:
            lists.info_line(box, "Shown once the soils are drawn")
        for it in items:
            if not it.detailed:
                lists.split_row(box, it.name).prop(it, "colour", text="")
        if any(it.detailed for it in items):  # 0.33: each horizon's own colour, under Detailed
            h2, b2 = body.panel("ridge_soils_key_detailed", default_closed=True)
            h2.label(text=panel.LABELS["soils_key_detailed"])
            if b2 is not None:
                box2 = b2.box().column(align=True)
                for it in items:
                    if it.detailed:
                        lists.split_row(box2, it.name).prop(it, "colour", text="")
    header, body = layout.panel("ridge_soils_info", default_closed=True)
    header.label(text=panel.LABELS["soils_info"])
    if body is not None:
        try:
            said = SESSION.soils.soil_said()
        except Exception as e:  # never silently: said where the figures would be
            said = [f"The cut by horizon could not be worked out: {e}"]
        box = body.box().column(align=True)
        for line in panel.soil_info(SESSION.project, lists.current("soils"), said):
            lists.info_line(box, line, icon="NONE")


def _draw_socma(layout, ctx):
    from .ridge_core import panel

    header, body = layout.panel("ridge_soil_carbon", default_closed=True)  # 0.33 (Fen 261206): SOCMA
    header.label(text=panel.LABELS["soil_carbon"])
    if body is not None:
        try:
            v = SESSION.soilcarbon.soil_carbon_view()
        except Exception as e:  # never silently
            v = {"lines": [f"Soil carbon could not be worked out: {e}"], "table": ""}
        col = body.column(align=True)
        lists.split_row(col, panel.LABELS["soil_carbon_on"]).prop(ctx.scene, "ridge_soil_carbon_on", text="")
        lists.split_row(col, panel.LABELS["soil_carbon_fallback"]).prop(
            ctx.scene, "ridge_soil_carbon_fallback", text=""
        )
        col.operator("ridge.soil_carbon_table", text=panel.LABELS["soil_carbon_table"], icon="IMPORT")
        box = body.box().column(align=True)
        lists.info_line(box, "The study's map is read in QGIS (at Refresh): each soil unit's land cover now")
        for line in [v.get("table", ""), *v.get("lines", [])]:
            if line:
                lists.info_line(box, line, icon="NONE")


def section_export(guid, kind, path) -> str:
    """A section's drawing written where it was chosen: a PDF on its paper, or a DXF at its true size."""
    if kind == "dxf":
        out = SESSION.sections.section_dxf(guid, path)
        return f"Section DXF saved: {out}"
    out = SESSION.sections.section_pdf(guid, path=path)
    if not bpy.app.background:
        try:
            bpy.ops.wm.path_open(filepath=str(out))
        except Exception as e:  # noqa: BLE001 (saved all the same: said)
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "opening the section's PDF")
    return f"Section drawing saved: {out}"


class RIDGE_OT_section_export(bpy.types.Operator):
    """Save the section's drawing: choose its folder and name"""

    bl_idname = "ridge.section_export"
    bl_label = "Export section"
    bl_options = {"INTERNAL"}
    guid: StringProperty()
    kind: StringProperty(default="pdf")
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.pdf;*.dxf", options={"HIDDEN"})

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        import time

        from .ops import _fail

        try:
            said = section_export(self.guid, self.kind, bpy.path.abspath(self.filepath))
        except Exception as e:  # never silently
            return _fail(self, e)
        SESSION.last_result = ("INFO", said, time.time())
        self.report({"INFO"}, said)
        return {"FINISHED"}


def _section_action(action, ident) -> str:
    """A section's buttons (0.26): its drawing, the other side, the cut view, its camera."""
    from . import section_view

    section_view.take_edits(SESSION)  # (its line as it lies in the view now)
    if action in ("section_pdf", "section_dxf"):
        # 0.105.54 (Fen 261224: "Can you make the PDF export actually work, and also include a button that exports a
        # DXF as well?"): saved where it is chosen in Blender's own file browser, starting at the project's Ridge
        # Files › Drawings. It was written to a temporary folder and handed to the system to open.
        kind = action.rsplit("_", 1)[1]
        start = SESSION.sections.drawing_path(ident, kind)
        if bpy.app.background:  # (no window to ask in: there)
            return section_export(ident, kind, str(start))
        start.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.ridge.section_export("INVOKE_DEFAULT", guid=ident, kind=kind, filepath=str(start))
        return f"Choose where to save the section's {kind.upper()}"
    if action == "section_flip":
        said = SESSION.sections.flip_section(ident)
        section_view.build(SESSION)
        lists.sync_options("sections")
        return said
    if action == "section_cut":
        said = section_view.cut(SESSION, ident)
        lists.sync_options("sections")
        return said
    if action == "section_camera":
        cam = section_view.camera(SESSION, ident)
        return f"Looking through “{cam.name}”: it stands on the section line and moves with it"
    raise KeyError(action)


class RIDGE_OT_add_section(bpy.types.Operator):
    """A new section line: through the middle of the model, drawn by you, or at the 3D cursor across your view. It is a curve: move, turn or stretch it, or redraw it in Edit Mode with Blender's own tools"""  # noqa: E501

    bl_idname = "ridge.add_section"
    bl_label = "Add a section line"
    how: bpy.props.EnumProperty(
        name="How",
        items=[
            ("MIDDLE", "Through the middle of the model", "West to east across the project's ground"),
            (
                "DRAW",
                "Draw its line",
                "It starts through the middle, in Edit Mode with the Draw tool: the line you draw takes its place",
            ),  # noqa: E501
            ("CURSOR", "At the 3D cursor", "Across your view, through the 3D cursor"),
        ],
        default="MIDDLE",
    )
    length: bpy.props.FloatProperty(name="Length", default=100.0, min=1.0, description="In the project's units")

    def execute(self, ctx):
        from mathutils import Vector

        from . import section_view
        from .ops import _fail, _ok

        if SESSION.project is None:
            return _fail(self, ValueError("Open a project first"))
        sc = SESSION.scale
        try:
            if self.how == "CURSOR":
                c = ctx.scene.cursor.location
                right = (1.0, 0.0)
                rv3d = getattr(ctx, "region_data", None)
                if rv3d is not None:  # the view's own "right", flat on the plan
                    r = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
                    n = (r.x**2 + r.y**2) ** 0.5
                    if n > 1e-6:
                        right = (r.x / n, r.y / n)
                half = self.length / 2.0
                a = (c.x / sc - right[0] * half, c.y / sc - right[1] * half)
                b = (c.x / sc + right[0] * half, c.y / sc + right[1] * half)
                guid = SESSION.sections.add_section(a, b)
            else:
                guid = SESSION.sections.add_middle_section()
            if not ctx.scene.ridge_sections_on:  # (0.38: Section Views starts off; a new line turns it on)
                ctx.scene.ridge_sections_on = True
            section_view.build(SESSION)
            # 0.44 (Fen 261210: "the 'Cut in Viewport' option should be set to on by default"): it cuts at once
            if SESSION.sections.section_cutting != guid:
                section_view.cut(SESSION, guid)
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("sections")
        lists.select("sections", guid)
        if self.how == "DRAW":
            try:
                section_view.draw_again(ctx, guid)
            except Exception as e:
                return _fail(self, e)
            return _ok(self, "Draw the section's line (Draw tool, or move and add points); leave Edit Mode "
                       "(Tab) when it is right: the line you drew last is the section")  # fmt: skip
        if self.how == "CURSOR":
            return _ok(self, "Section line added at the 3D cursor: move, turn or stretch it; its options are below")
        return _ok(self, "Section line added through the middle of the model: move, turn or stretch it, or "
                   "draw it again in Edit Mode; its options are below")  # fmt: skip


class RIDGE_MT_add_section(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_section"
    bl_label = "Add a section line"

    def draw(self, ctx):
        from .ridge_core import panel

        lay = self.layout
        lay.operator("ridge.add_section", text=panel.LABELS["section_new_middle"]).how = "MIDDLE"
        lay.operator("ridge.add_section", text=panel.LABELS["section_new_draw"]).how = "DRAW"
        lay.operator("ridge.add_section", text=panel.LABELS["section_new_cursor"]).how = "CURSOR"


class RIDGE_OT_add_assembly(bpy.types.Operator):
    """A new assembly in this project: a named build-up of layers that paths, patios and planting areas share"""

    bl_idname = "ridge.add_assembly"
    bl_label = "New assembly"
    use: StringProperty(default="hardscape")
    starter: bpy.props.BoolProperty(default=False)

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            if self.starter:
                said = SESSION.assemblies.add_starter_assemblies()
                lists.sync_list("assemblies")
                return _ok(self, said)
            guid = SESSION.assemblies.add_assembly(self.use)
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("assemblies")
        lists.select("assemblies", guid)
        return _ok(self, "Assembly added: name it and set its layers below")


class RIDGE_MT_add_assembly(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_assembly"
    bl_label = "Add an assembly"

    def draw(self, ctx):
        from .ridge_core import panel

        lay = self.layout
        lay.operator("ridge.add_assembly", text=panel.LABELS["assembly_new_hardscape"]).use = "hardscape"
        lay.operator("ridge.add_assembly", text=panel.LABELS["assembly_new_planting"]).use = "planting"
        lay.separator()
        lay.operator("ridge.add_assembly", text=panel.LABELS["assembly_starter"]).starter = True


def _materials_redraw():
    """A material's look changed: the hardscape and walls drawn in it again (0.44)."""
    from . import hardscape_view

    try:
        hardscape_view.forget_materials(SESSION)
    except Exception as e:  # never silently
        ridge_log.caught(e, "drawing the hardscape in its materials again")


class RIDGE_OT_material_picture(bpy.types.Operator):
    """Choose a picture of the material (an image file): it is repeated at the material's scale"""

    bl_idname = "ridge.material_picture"
    bl_label = "Choose a picture"
    name: StringProperty(options={"SKIP_SAVE"})
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp", options={"HIDDEN"})

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            SESSION.assemblies.set_material_option(self.name, "picture", self.filepath)
            SESSION.assemblies.set_material_option(self.name, "pattern", "picture")
        except ValueError as e:
            return _fail(self, str(e))
        _materials_redraw()
        lists.sync_options("materials")
        return _ok(self, f"“{self.name}” shown with its picture, at its scale")


class RIDGE_OT_add_material(bpy.types.Operator):
    """Add a material: a copy of the one selected, to change its look"""

    bl_idname = "ridge.add_material"
    bl_label = "Add a material"

    def execute(self, ctx):
        from .ops import _ok

        name = SESSION.kept_add("materials", "material_add", lists.current("materials"))
        lists.sync_list("materials")
        lists.select("materials", name)
        return _ok(self, f"“{name}” added: its color, pattern and scale are below")


def _ground_redraw():
    """The ground treated round plants, drawn again (never silently when it can't be)."""
    from . import planting_view

    try:
        planting_view.show_ground(SESSION)
    except Exception as e:
        ridge_log.caught(e, "drawing the ground treated round plants")
        lists._note(f"The ground round plants could not be drawn: {e}")


def draw_assemblies(layout, ctx, use=""):
    """The Assemblies list with its filter, the picked one's cross-section, and its options (0.26).
    use: the uses offered in the filter start at this one (Hardscape's caret: hardscape)."""

    wm = ctx.window_manager
    row = layout.row(align=True)
    row.prop(wm, "ridge_assembly_search", text="", icon="VIEWZOOM")
    row.prop(wm, "ridge_assembly_use", text="")
    lists.draw(layout.column(), ctx, "assemblies", add_menu="RIDGE_MT_add_assembly", move=False, rows=5)
    img = assembly_section_image()
    if img is not None:
        if img.preview is not None and img.preview.icon_id:
            layout.template_icon(icon_value=img.preview.icon_id, scale=6.0)
        # (0.30, Fen 261205: no text under it: the list's own row names its layers now)
    quantities = SESSION.hardscape.ground_said() if SESSION.project is not None and use != "hardscape" else []
    for line in quantities:
        lists.info_line(layout, line, icon="NONE")


def panel_inches(inches) -> str:
    from .ridge_core import assemblies

    return assemblies.inches_text(inches)


class RIDGE_OT_elevation_reset(bpy.types.Operator):
    """The five elevation colors as Ridge has them: lowland green, through yellow and brown, to pale high ground"""

    bl_idname = "ridge.elevation_reset"
    bl_label = "Ridge's colors again"

    def execute(self, ctx):
        from . import display

        if SESSION.project is None:
            return {"CANCELLED"}
        SESSION.elevation.reset_elevation_stops()
        display.apply_terrain_material_all()
        lists.sync_options("elevation_colours")
        return {"FINISHED"}


class RIDGE_OT_use_library_entry(bpy.types.Operator):
    """Give the picked plant (or every species of the picked type without a model of its own) the model chosen in the plant model library: ready to use, nothing is worked out again"""  # noqa: E501

    bl_idname = "ridge.use_library_entry"
    bl_label = "Use this model"

    def execute(self, ctx):
        from . import model_library, plant_models
        from .ops import _fail, _ok

        name = ctx.window_manager.ridge_library_model
        if not name:
            return _fail(self, ValueError("The plant model library has no models yet: give a plant a model first"))
        kind = lists.picked_plant_type()
        ident = lists.current("plant_library")
        try:
            if kind:
                todo = [t for t in plant_models.species_of_type(SESSION, kind) if not plant_models.has_own_model(t)]
            elif ident:
                todo = [SESSION.project.model.by_guid(ident)]
            else:
                return _fail(self, ValueError("Pick a plant in the list first"))
            remade = False
            for t in todo:
                r = model_library.give(SESSION, t.GlobalId, name)
                remade = remade or r["remade"]
                me = plant_models.model_mesh(t)
                if me is not None:
                    if kind:
                        me[plant_models.FROM_TYPE] = kind
                    elif me.get(plant_models.FROM_TYPE):
                        del me[plant_models.FROM_TYPE]
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()  # (0.100.0, Fen 261220: the pulldown left as it was)
        lists.sync()
        said = f"“{name}” from the library given to {len(todo)} species" if kind else f"“{name}” from the library"
        return _ok(
            self, said + (" (made again by this Ridge first, and kept)" if remade else ": ready, nothing worked out")
        )


class RIDGE_OT_library_refresh(bpy.types.Operator):
    """Read the plant model library's folder again (after a colleague added models, or the folder changed)"""

    bl_idname = "ridge.library_refresh"
    bl_label = "Refresh list"

    def execute(self, ctx):
        from . import model_library
        from .ops import _ok

        model_library.forget()
        return _ok(self, f"Plant model library: {model_library.summary()}")


class RIDGE_OT_library_open(bpy.types.Operator):
    """Open the plant model library's folder"""

    bl_idname = "ridge.library_open"
    bl_label = "Open folder"

    def execute(self, ctx):
        from . import model_library
        from .ops import _fail

        where = model_library.folder()
        if where is None:
            return _fail(self, ValueError("Set the plant model library's folder first"))
        bpy.ops.wm.path_open(filepath=str(where))
        return {"FINISHED"}


class RIDGE_OT_timeline_to(bpy.types.Operator):
    """Move the timeline to this mark (the phase's date, or the years after the last phase)"""

    bl_idname = "ridge.timeline_to"
    bl_label = "Timeline to"
    pos: FloatProperty(default=-1.0)  # (below 0: the current phase's date)
    season: IntProperty(default=0)  # (a season mark: its day of the year)

    def execute(self, ctx):
        from . import plant_looks, props

        if self.season:
            SESSION.timeline.set_timeline(season=self.season)
        elif self.pos < 0:
            SESSION.timeline.set_timeline()
        else:
            SESSION.timeline.set_timeline(pos=self.pos)
        props.sync_timeline()
        plant_looks.apply_life(SESSION)
        return {"FINISHED"}


class RIDGE_OT_use_model_variant(bpy.types.Operator):
    """Make the selected model this plant's model without leaves (shown between its Leaf fall and Leaf out), its dead one (past its Death age, or Killed) or its one with snow (on snowy days; without one, Ridge puts snow on its model)"""  # noqa: E501

    bl_idname = "ridge.use_model_variant"
    bl_label = "Use selected"
    variant: StringProperty(default="bare")

    def execute(self, ctx):
        from . import plant_models
        from .ops import _fail, _ok

        ident = lists.current("plant_library")  # (its species: 0.23)
        if not ident:
            return _fail(self, ValueError("Pick a plant in the list first"))
        try:
            plant_models.use_variant(SESSION, ident, list(ctx.selected_objects), self.variant)
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()
        lists.sync()
        word = {"bare": "without leaves", "dead": "dead", "snow": "with snow"}[self.variant]
        return _ok(self, f"Its model {word} kept; its picture rendered")


class RIDGE_OT_clear_model_variant(bpy.types.Operator):
    """Let go of the model set here: Ridge makes this one again from the plant's model with leaves (without leaves: its wood; dead: its wood losing twigs and branches; with snow: Ridge's snow on it)"""  # noqa: E501

    bl_idname = "ridge.clear_model_variant"
    bl_label = "Back to Ridge's"
    variant: StringProperty(default="bare")

    def execute(self, ctx):
        from . import plant_models
        from .ops import _fail, _ok

        ident = lists.current("plant_library")
        if not ident:
            return _fail(self, ValueError("Pick a plant in the list first"))
        try:
            t = SESSION.project.model.by_guid(ident)
            done = plant_models.clear_variant(SESSION, t, self.variant)
        except Exception as e:
            return _fail(self, e)
        lists.sync()
        return _ok(self, "Made by Ridge again" if done else "Already made by Ridge")


class RIDGE_OT_crop_project(bpy.types.Operator):
    """Draw a rectangle from its centre, then choose a new file: the project cropped to it is written there and opened; this project and its files stay as they are"""  # noqa: E501

    bl_idname = "ridge.crop_project"
    bl_label = "Crop project…"

    def execute(self, ctx):
        from .ops import _fail

        if SESSION.project is None:
            return _fail(self, ValueError("Open a project first"))
        try:
            return bpy.ops.ridge.draw_dims("INVOKE_DEFAULT", into="CROP", shape="CENTRED")
        except RuntimeError:  # (no 3D view to draw in: said)
            return _fail(self, ValueError("Crop project draws in the 3D view: open one"))


class RIDGE_OT_crop_save(bpy.types.Operator):
    """Where the cropped project goes: a new file (this project's own is left as it is)"""

    bl_idname = "ridge.crop_save"
    bl_label = "Crop into this new file"
    filepath: StringProperty(subtype="FILE_PATH", default="")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    def invoke(self, ctx, event):
        import os

        if SESSION.project is not None and SESSION.project.path is not None:
            self.filepath = os.path.splitext(str(SESSION.project.path))[0] + " cropped.ifc"
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from . import draw_tool
        from .ops import _fail, _ok, _remember_result
        from .progress_ui import StatusProgress

        corners, draw_tool.CROP[:] = list(draw_tool.CROP), []
        if not corners:
            return _fail(self, ValueError("Draw the rectangle first (Crop project…)"))
        path = bpy.path.abspath(self.filepath)
        try:
            with StatusProgress(ctx, "Cropping the project") as progress:
                progress(10, "Cropping the project")
                said = SESSION.crop_project(corners, path)
        except Exception as e:
            return _fail(self, e)
        text = "; ".join(said)
        _remember_result("INFO", text)
        if SESSION.ifc_dirty:  # (never what isn't saved let go: the cropped one opened by hand)
            return _ok(self, text + ". This project has changes not saved: Save it, then Open the cropped one")
        import os

        bpy.ops.ridge.open(filepath=path if path.lower().endswith(".ifc") else os.path.splitext(path)[0] + ".ifc")
        return _ok(self, text + ". The cropped project is open")


class RIDGE_OT_scan_area(bpy.types.Operator):
    """The project area as a GeoPackage (<project>_area.gpkg, layer area): open it in QGIS and choose it as Ridge Points' Boundary, so it finds trees and buildings only there"""  # noqa: E501

    bl_idname = "ridge.scan_area"
    bl_label = "Export project area for Ridge Points…"
    filepath: StringProperty(subtype="FILE_PATH", default="")
    filter_glob: StringProperty(default="*.gpkg", options={"HIDDEN"})

    def invoke(self, ctx, event):
        import os

        if SESSION.project is not None and SESSION.project.path is not None:
            self.filepath = os.path.splitext(str(SESSION.project.path))[0] + "_area.gpkg"
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            return _ok(self, SESSION.scan.export_scan_area(bpy.path.abspath(self.filepath)))
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_plant_pictures(bpy.types.Operator):
    """Render this plant's pictures again (its Billboard and Simple models' images, and the preview): after changing its model's materials"""  # noqa: E501

    bl_idname = "ridge.plant_pictures"
    bl_label = "Render its pictures again"

    def execute(self, ctx):
        from . import plant_looks
        from .ops import _fail, _ok

        ident = lists.current("plant_library")  # (its species: 0.23)
        t = SESSION.project.model.by_guid(ident) if ident and SESSION.project is not None else None
        if t is None:
            return _fail(self, ValueError("Pick a plant in the list first"))
        try:
            n = plant_looks.render_all(SESSION, t)
            plant_looks.preview(SESSION, t)
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()
        return _ok(self, f"{n} picture(s) rendered for {t.Name}")


class RIDGE_OT_plant_labels(bpy.types.Operator):
    """Show or hide the plants' labels (their names) in the view (Fen 261125)"""

    bl_idname = "ridge.plant_labels"
    bl_label = "Plant Labels"

    def execute(self, ctx):
        SESSION.plants.set_plant_labels(not SESSION.plants.plant_labels_on)
        for area in ctx.screen.areas if ctx.screen else []:
            area.tag_redraw()
        return {"FINISHED"}


class RIDGE_OT_station_labels(bpy.types.Operator):
    """Show or hide the stations' labels along every Alignment (the ticks stay)"""

    bl_idname = "ridge.station_labels"
    bl_label = "Station Labels"

    def execute(self, ctx):
        SESSION.alignments.set_station_labels(not SESSION.station_labels_on)
        SESSION.overlay_kept()  # (0.70.0: kept with the file)
        for area in ctx.screen.areas if ctx.screen else []:
            area.tag_redraw()
        return {"FINISHED"}


class RIDGE_OT_grading_limit(bpy.types.Operator):
    """Show or hide the overall limit of grading: where this phase's ground differs from the terrain New Contours compares with, whatever changed it"""  # noqa: E501

    bl_idname = "ridge.grading_limit"
    bl_label = "Limit of Grading"

    def execute(self, ctx):
        SESSION.rails.set_grading_limit(not SESSION.rails.grading_limit_on)
        SESSION.overlay_kept()  # (0.70.0: kept with the file)
        SESSION.build_rail_preview(edited=SESSION.edited_lines() if SESSION.rails.rail_preview_on else {})
        for area in ctx.screen.areas if ctx.screen else []:
            area.tag_redraw()
        return {"FINISHED"}


class RIDGE_OT_vertex_labels(bpy.types.Operator):
    """Label each vertex of every Alignment with its number, station, elevation and the slopes either side, in purple"""  # noqa: E501

    bl_idname = "ridge.vertex_labels"
    bl_label = "Vertex Labels"

    def execute(self, ctx):
        SESSION.alignments.set_vertex_labels(not SESSION.alignments.vertex_labels_on)
        SESSION.build_grading_lines()  # (the labels are worked out with the stations')
        for area in ctx.screen.areas if ctx.screen else []:
            area.tag_redraw()
        return {"FINISHED"}


class RIDGE_MT_add_inside(bpy.types.Menu):
    """An Area's Inside list's +: a spot, or a break line (0.68.0)"""

    bl_idname = "RIDGE_MT_add_inside"
    bl_label = "Add inside the Area"

    def draw(self, ctx):
        from .ridge_core import panel

        lay = self.layout
        lay.operator_context = "INVOKE_DEFAULT"
        for what, label in (("SPOT", panel.LABELS["area_spot"]), ("BREAK", panel.LABELS["area_break"])):
            op = lay.operator("ridge.area_inside_draw", text=label)
            op.area, op.what = lists.current("operations") or "", what


class RIDGE_MT_add_sides(bpy.types.Menu):
    """A design's sides list's +: a spot, or a break line (0.80.0)"""

    bl_idname = "RIDGE_MT_add_sides"
    bl_label = "Add on its sides"

    def draw(self, ctx):
        from .ridge_core import panel

        lay = self.layout
        lay.operator_context = "INVOKE_DEFAULT"
        for what, label in (("SPOT", panel.LABELS["area_spot"]), ("BREAK", panel.LABELS["area_break"])):
            op = lay.operator("ridge.area_inside_draw", text=label)
            op.area, op.what, op.where = lists.current("operations") or "", what, "sides"


class RIDGE_MT_add_station(bpy.types.Menu):
    """The stations list's +: by typing, or by clicking on the line"""

    bl_idname = "RIDGE_MT_add_station"
    bl_label = "Add station"

    def draw(self, ctx):
        from .ridge_core import panel

        self.layout.operator("ridge.station", text=panel.LABELS["station_add"]).key = ""
        self.layout.operator("ridge.station_click", text=panel.LABELS["station_click"], icon="RESTRICT_SELECT_OFF")


class RIDGE_MT_station_section(bpy.types.Menu):
    """A station's cross-section (part B): none, the project's, and the presets"""

    bl_idname = "RIDGE_MT_station_section"
    bl_label = "Cross-section"

    def draw(self, ctx):
        from .ridge_core import profiles

        if SESSION.project is None:
            return
        for value in ("", *profiles.choices(SESSION.project)):
            op = self.layout.operator("ridge.set_option_value", text=value or "None")
            op.key, op.field, op.value = "stations", "section", value


class RIDGE_MT_station_vertex(bpy.types.Menu):
    """A vertex station's vertex: the Alignment's vertices, counted from its start, with their stations"""

    bl_idname = "RIDGE_MT_station_vertex"
    bl_label = "Vertex"

    def draw(self, ctx):
        for value, label in _vertex_items(None, ctx):
            if value == DELETED:
                continue
            op = self.layout.operator("ridge.set_option_value", text=label)
            op.key, op.field, op.value = "stations", "vertex", value


class RIDGE_OT_station_remove(bpy.types.Operator):
    """Remove this station"""

    bl_idname = "ridge.station_remove"
    bl_label = "Remove station"
    key: StringProperty(options={"SKIP_SAVE"})

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            SESSION.alignments.remove_station(lists.current("operations"), self.key)
            SESSION.build_view()
        except Exception as e:
            return _fail(self, e)
        return _ok(self, "Station removed")


SNAP_PIXELS = 12


def station_for_click(to_screen, guid, mouse) -> dict | None:
    """What a click at mouse (region pixels) adds to the Alignment guid: a vertex station when one of
    its vertices is within 12 pixels on screen, otherwise a station-number station at the nearest
    point of its line on screen (None: nowhere near it). to_screen: world (x, y, z) → pixels or None."""
    import numpy as np

    from .ridge_core import armature, grading, stations

    p = SESSION.project
    el = p.model.by_guid(guid)
    sc, oh = SESSION.scale, p.origin[2]
    drawn = grading.display_points(p, [el], SESSION.sid)[guid]

    def screen(local):
        at = to_screen(tuple((np.asarray(local, float) + (0, 0, oh)) * sc))
        return None if at is None else np.array([at[0], at[1]], float)

    m = np.asarray(mouse, float)
    vs = [screen(q) for q in drawn]
    d = [np.hypot(*(v - m)) if v is not None else np.inf for v in vs]
    k = int(np.argmin(d))
    if d[k] <= SNAP_PIXELS:
        return {"kind": "vertex", "vertex": str(k + 1)}
    lay = stations.layout(p, el)  # the line as graded, at its drawn heights
    prm = grading.params(el)
    arm = armature.Armature(drawn, False, stations.line_settings(el, prm))
    line = np.column_stack([lay.line, arm.heights_along(lay.line)])
    best, along = np.inf, 0.0
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(lay.line, axis=0).T))])
    for i in range(len(line) - 1):
        a, b = screen(line[i]), screen(line[i + 1])
        if a is None or b is None:
            continue
        ab = b - a
        t = float(np.clip((m - a) @ ab / (ab @ ab), 0.0, 1.0)) if ab @ ab > 0 else 0.0
        dist = np.hypot(*(a + ab * t - m))
        if dist < best:
            best, along = dist, cum[i] + (cum[i + 1] - cum[i]) * t
    if best > 3 * SNAP_PIXELS:
        return None
    return {"kind": "number", "station": round(lay.start + along, 2)}


class RIDGE_OT_station_click(bpy.types.Operator):
    """Click on the line: near a vertex the station is tied to that vertex; anywhere else it stays at
    that station number. Each click adds one; Esc or a right-click ends"""

    bl_idname = "ridge.station_click"
    bl_label = "Add stations by clicking"

    def invoke(self, ctx, event):
        if ctx.area is None or ctx.area.type != "VIEW_3D":
            area = (next((a for a in ctx.screen.areas if a.type == "VIEW_3D"), None)
                if ctx.screen and not bpy.app.background else None)  # fmt: skip
            if area is None:
                self.report({"WARNING"}, "No 3D view to click in")
                return {"CANCELLED"}
        self.guid = lists.current("operations")
        ctx.window_manager.modal_handler_add(self)
        ctx.workspace.status_text_set("Ridge: click on the Alignment to add a station (near a vertex: tied to it). "
                                      "Esc or right-click: done")  # fmt: skip
        return {"RUNNING_MODAL"}

    def _done(self, ctx):
        ctx.workspace.status_text_set(None)
        return {"FINISHED"}

    def modal(self, ctx, event):
        from .ops import _fail, _ok

        if event.type in ("ESC", "RIGHTMOUSE") and event.value == "PRESS":
            return self._done(ctx)
        if event.type != "LEFTMOUSE" or event.value != "PRESS":
            return {"PASS_THROUGH"}
        region = next((r for r in (ctx.area.regions if ctx.area else []) if r.type == "WINDOW"), None)
        if ctx.area is None or ctx.area.type != "VIEW_3D" or region is None:
            return {"PASS_THROUGH"}
        mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        if not (0 <= mouse[0] <= region.width and 0 <= mouse[1] <= region.height):
            return {"PASS_THROUGH"}  # the panel or another region: theirs
        from bpy_extras.view3d_utils import location_3d_to_region_2d

        rv3d = ctx.area.spaces.active.region_3d
        try:
            v = station_for_click(lambda xyz: location_3d_to_region_2d(region, rv3d, xyz), self.guid, mouse)
            if v is None:
                self.report({"INFO"}, "Not on the Alignment: click on its line")
                return {"RUNNING_MODAL"}
            new = SESSION.alignments.add_station(self.guid, v)
            if new == self.guid:
                SESSION.build_stations()  # only the stations changed
            else:  # an iteration's copy of the Linear: the whole view
                SESSION.build_view()
            self.guid = new
            lists.sync()
        except Exception as e:
            _fail(self, e)
            return self._done(ctx)
        what = f"vertex {v['vertex']}" if v["kind"] == "vertex" else f"station {v['station']:.2f}"
        _ok(self, f"Station added at {what}")
        return {"RUNNING_MODAL"}


class RIDGE_MT_tin_boundary(bpy.types.Menu):
    """A TIN's Boundary dropdown (RDG request 0.8.5): Automatic, the boundary in use, and always
    the choice to add or replace it."""

    bl_idname = "RIDGE_MT_tin_boundary"
    bl_label = "Boundary"

    def draw(self, ctx):
        from .ridge_core import tin

        ident = lists.current("operations")
        if not ident:
            return
        view = lists.options("operations", ident)
        if view is None:  # (an item no longer in the file)
            return
        f = next((f for f, _v in view.fields if f.key == "boundary"), None)
        for value, label in f.choices if f else ():
            if value == tin.BOUNDARY_AUTO:
                op = self.layout.operator("ridge.list_action", text=label)
                op.key, op.action = "operations", "tin_boundary_auto"
            elif value in (tin.BOUNDARY_ADD, tin.BOUNDARY_DRAW):
                op = self.layout.operator("ridge.list_action", text=label,
                                          icon="ADD" if value == tin.BOUNDARY_ADD else "GREASEPENCIL")  # fmt: skip
                op.key, op.action = "operations", "tin_boundary"
            else:
                self.layout.label(text=label, icon="CHECKMARK")


class RIDGE_MT_hardscape_follows(bpy.types.Menu):
    """A hardscape's Follows dropdown: its own line, or a Linear (Area) by its id (0.12)."""

    bl_idname = "RIDGE_MT_hardscape_follows"
    bl_label = "Follows"

    def draw(self, ctx):
        ident = lists.current("hardscape")
        if not ident or SESSION.project is None:
            return
        view = lists.options("hardscape", ident)
        if view is None:
            return
        f = next((f for f, _v in view.fields if f.key == "Follows"), None)
        now = next((v for f2, v in view.fields if f2.key == "Follows"), "")
        for value, label in f.choices if f else ():
            op = self.layout.operator("ridge.set_option_value", text=label,
                                      icon="CHECKMARK" if value == now else "BLANK1")  # fmt: skip
            op.key, op.field, op.value = "hardscape", "Follows", value


def _area_plant_menu(k):
    """A Planting Area's Plant k dropdown: (none), or a plant of the project (0.14)."""

    def draw(self, ctx):
        ident = lists.current("planting_areas")
        if not ident or SESSION.project is None:
            return
        view = lists.options("planting_areas", ident)
        if view is None:
            return
        key = f"Plant{k}"
        f = next((f for f, _v in view.fields if f.key == key), None)
        now = next((v for f2, v in view.fields if f2.key == key), "")
        for value, label in f.choices if f else ():
            op = self.layout.operator("ridge.set_option_value", text=label,
                                      icon="CHECKMARK" if value == now else "BLANK1")  # fmt: skip
            op.key, op.field, op.value = "planting_areas", key, value

    return type(f"RIDGE_MT_area_plant{k}", (bpy.types.Menu,),
                {"bl_idname": f"RIDGE_MT_area_plant{k}", "bl_label": f"Plant {k}", "draw": draw})  # fmt: skip


AREA_PLANT_MENUS = tuple(_area_plant_menu(k) for k in range(1, 5))


def _choice_menu(key, field, label):
    """A dropdown whose choices change, for the picked item of list key: its field's choices."""

    def draw(self, ctx):
        ident = lists.current(key)
        if not ident or SESSION.project is None:
            return
        view = lists.options(key, ident)
        f = next((f for f, _v in view.fields if f.key == field), None) if view is not None else None
        now = next((v for f2, v in view.fields if f2.key == field), "") if view is not None else ""
        for value, text in f.choices if f else ():
            op = self.layout.operator("ridge.set_option_value", text=text,
                                      icon="CHECKMARK" if value == now else "BLANK1")  # fmt: skip
            op.key, op.field, op.value = key, field, value

    name = f"RIDGE_MT_choice_{key}_{field}"
    return type(name, (bpy.types.Menu,), {"bl_idname": name, "bl_label": label, "draw": draw})


CHOICE_MENUS = (
    _choice_menu("habitat", "PoolLayer", "Vernal pools"),  # (0.47)
    _choice_menu("phases", "start", "Starts from"),  # (0.45)
    _choice_menu("spots", "op", "Terrain operation"),
    _choice_menu("spots", "at", "Vertex or station"),
    _choice_menu("hardscape", "FromStation", "From station"),  # (0.46)
    _choice_menu("hardscape", "ToStation", "To station"),
    _choice_menu("clearing", "ClearingPhase", "Phase"),  # (0.31: the project's phases)
    _choice_menu("buildings", "BuildingDemolished", "Demolished in"),  # (0.32: the project's phases)
    _choice_menu("buildings", "BuildingBuilt", "Built in"),  # (0.105.30)
    _choice_menu("area_mix", "plant", "Plant"),
    _choice_menu("forest_mix", "plant", "Species"),
    _choice_menu("plants", "Species", "Species"),  # (0.105.23)
    _choice_menu("analyses", "against", "Measured against"),
    _choice_menu("analyses", "area_from", "Area"),
    _choice_menu("analyses", "baseline_from", "Baseline"),
    _choice_menu("analyses", "bal_box_from", "Box"),
    _choice_menu("sections", "against", "Cut/Fill"),
    _choice_menu("plants", "GroundTreatment", "Ground treatment"),
    _choice_menu("plant_defaults", "GroundTreatment", "Ground treatment"),
    _choice_menu("assembly_layers", "Material", "Material"),  # (0.44)
    _choice_menu("operations", "WallBehindSection", "Bench behind"),  # (0.59.0)
    _choice_menu("operations", "WallFrontSection", "Bench in front"),
    _choice_menu("stations", "wall_behind_section", "Bench behind"),
    _choice_menu("stations", "wall_front_section", "Bench in front"),
    _choice_menu("operations", "Vehicle", "Vehicle"),  # (0.105.30: Lib's vehicles)
)


class RIDGE_OT_add_forest_mix(bpy.types.Operator):
    """Add a species of the project to the Forest's mix (its share in its options)"""

    bl_idname = "ridge.add_forest_mix"
    bl_label = "Add a species"

    def execute(self, ctx):
        from .ops import _fail

        try:
            k = SESSION.planting.add_forest_mix(lists.current("plant_library"))
        except Exception as e:
            return _fail(self, e)
        lists._forest_mix_changed(k)
        return {"FINISHED"}


class RIDGE_OT_add_species(bpy.types.Operator):
    """Add a species with no plants yet, of the picked row's type: give it its look, then add it to a Forest's mix"""

    bl_idname = "ridge.add_species"
    bl_label = "Add a species"

    def execute(self, ctx):
        from .ops import _fail

        try:  # (of the type of the row last picked, in either list)
            guid = SESSION.plants.add_new_species(lists.current(getattr(SESSION, "species_from", "plants")))
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("plant_species")
        lists.sync_list("plants")
        lists.select("plant_species", guid)  # (Plant Visualization shows it: its look set there)
        self.report({"INFO"}, f"Added {SESSION.project.model.by_guid(guid).Name}: give it its look below")
        return {"FINISHED"}


class RIDGE_OT_add_area_mix(bpy.types.Operator):
    """Add a plant to the mix (its plant and weight in its options)"""

    bl_idname = "ridge.add_area_mix"
    bl_label = "Add a plant to the mix"

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            new, k = SESSION.planting.add_area_mix(lists.current("planting_areas"))
        except Exception as e:
            return _fail(self, e)
        lists._area_mix_changed(new, k)
        return _ok(self, "Plant added to the mix: choose it and its weight in its options")


class RIDGE_OT_plant_pictures_all(bpy.types.Operator):
    """Render every plant's pictures again at the Picture resolution (the plants with a Complex model)"""

    bl_idname = "ridge.plant_pictures_all"
    bl_label = "Render every plant's pictures again"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        from . import plant_looks, plant_models
        from .ops import _fail, _ok
        from .ridge_core import plants

        if SESSION.project is None:
            return {"CANCELLED"}
        n = 0
        try:
            for t in plants.species_types(SESSION.project).values():
                if plant_models.model_mesh(t) is not None:
                    n += 1 if plant_looks.render_all(SESSION, t) else 0
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()
        return _ok(self, f"Pictures rendered again for {n} plant(s) at {plant_looks.cell_px()} px")


class RIDGE_OT_time_plant_levels(bpy.types.Operator):
    """Measure how fast each plant style draws on this computer: the view is turned once round in each style and the timeline's sliders are stepped, then everything is put back. The result is shown, copied to the clipboard and kept in Copy diagnostics"""  # noqa: E501

    bl_idname = "ridge.time_plant_levels"
    bl_label = "Measure plant display speed"
    filepath: StringProperty(subtype="FILE_PATH", default="")  # (0.100.0: the spreadsheet; "" none)
    filter_glob: StringProperty(default="*.csv", options={"HIDDEN"})

    def invoke(self, ctx, event):
        # 0.100.0 (Fen 261220: "throw a spreadsheet to show the performance difference"): where it goes first
        import os
        import time as _time

        if SESSION.project is not None and SESSION.project.path is not None:
            base = os.path.splitext(str(SESSION.project.path))[0]
            self.filepath = f"{base} plant speed {_time.strftime('%y%m%d')}.csv"
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from . import speed
        from .ops import _fail, _ok, _remember_result

        if SESSION.project is None:
            return {"CANCELLED"}
        try:
            result = speed.measure(SESSION, ctx)
            if self.filepath:
                path = bpy.path.abspath(self.filepath)
                if not path.lower().endswith(".csv"):
                    path += ".csv"
                speed.write_csv(result, path)
        except Exception as e:  # (said plainly: without a window there is nothing to measure)
            return _fail(self, e)
        text = speed.report(result) + (f"\nThe spreadsheet: {path}" if self.filepath else "")
        SESSION.plant_speed = result
        ctx.window_manager.clipboard = text
        _remember_result("INFO", text)  # (in Copy diagnostics too)
        return _ok(self, text.replace("\n", ";"))


def plant_level_items():
    """[(id, label, tip)] of the ways the plants can be drawn (Plants show)."""
    prop = bpy.types.Scene.bl_rna.properties["ridge_plant_level"]
    return [(i.identifier, i.name, i.description) for i in prop.enum_items]


class RIDGE_OT_analyses_on(bpy.types.Operator):
    """On: the analyses run again at each Refresh (Alt+X). Off: only with Run analysis"""

    bl_idname = "ridge.analyses_on"
    bl_label = "Analyses on"

    def execute(self, ctx):
        # (0.70.0: the switch is the setting, Scene.ridge_analyses_on; this, its shortcut, turns it)
        ctx.scene.ridge_analyses_on = not ctx.scene.ridge_analyses_on
        return {"FINISHED"}


class RIDGE_OT_add_slope_break(bpy.types.Operator):
    """Add a slope class (its break and color in its options)"""

    bl_idname = "ridge.add_slope_break"
    bl_label = "Add a slope class"

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            k = SESSION.kept_add("slope_breaks", "slope_break_add")
        except Exception as e:
            return _fail(self, e)
        lists._slope_changed(k)
        return _ok(self, "Slope class added: set its break and color in its options")


class RIDGE_OT_add_hardscape_station(bpy.types.Operator):
    """Add a station: the hardscape's width and height can change from there (halfway past the last one; change its station in its options)"""  # noqa: E501

    bl_idname = "ridge.add_hardscape_station"
    bl_label = "Add station"

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            new, key = SESSION.hardscape.add_hardscape_station(lists.current("hardscape"))
        except Exception as e:
            return _fail(self, e)
        lists.select("hardscape", new)
        lists.sync_list("hardscape_stations")
        lists.select("hardscape_stations", key)
        lists.hardscape_preview()
        return _ok(self, "Station added: its width and offset in its options, then Refresh")


class RIDGE_OT_add_plant_kind(bpy.types.Operator):
    """Add a plant: its name and type, then click on the terrain to place it, as many times as you like"""

    bl_idname = "ridge.add_plant_kind"
    bl_label = "Add a plant"
    bl_options = {"REGISTER", "UNDO"}
    name: StringProperty(name="Name", description="The plant's name (its species, or a kind)")
    ptype: EnumProperty(name="Type", items=[(t, t, "") for t in ("Tree", "Shrub", "Forb", "Grass")])

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_props_dialog(self)

    def execute(self, ctx):
        from .ops import _fail, _ok
        from .ridge_core import plants as ridge_plants
        from .ridge_core.sampling import GradeSampler

        if SESSION.project is None or not self.name.strip():
            return _fail(self, ValueError("Give the plant a name"))
        try:
            guid = SESSION.plants.add_plant_kind(self.name.strip(), self.ptype)
            SESSION.ifc_dirty = True
            lists.sync_list("plants")
            lists.select("plants", guid)
        except Exception as e:
            return _fail(self, e)
        # 0.81.0 (Fen 261217: "when I add a new plant in Blender, it drops it on the origin"): straight into clicking
        # on the terrain, where each plant lands; a script or a test (no window) gets one at the 3D cursor
        area = (next((a for a in ctx.screen.areas if a.type == "VIEW_3D"), None)
                if ctx.screen and not bpy.app.background else None)  # fmt: skip
        if area is not None:
            with ctx.temp_override(area=area):
                bpy.ops.ridge.plant_click("INVOKE_DEFAULT", species=guid)
            return _ok(self, f"{self.name.strip()}: click on the terrain to place it (Esc when done)")
        try:
            c = ctx.scene.cursor.location
            sc = SESSION.scale
            grade = GradeSampler(SESSION.project, SESSION.sid)
            t = SESSION.project.model.by_guid(guid)
            el = ridge_plants.place_plant(SESSION.project, t, c.x / sc, c.y / sc, grade, sid=SESSION.sid)
            SESSION.build_view()
            obj = next((o for o in bpy.data.objects if o.get("ridge_guid") == el.GlobalId), None)
            if obj is not None:  # (the new plant picked, as before 0.81)
                for o in ctx.view_layer.objects:
                    o.select_set(False)
                obj.select_set(True)
                ctx.view_layer.objects.active = obj
        except Exception as e:
            return _fail(self, e)
        return _ok(self, f"{self.name.strip()} placed at the 3D cursor")


def place_plant_at(species_guid, at) -> object:
    """A plant of a species standing on the ground at `at` (Blender units, world), as a copy made with Shift+D is: in
    the view now, written at Refresh (0.81.0). Returns the object."""
    from . import display, view
    from .ridge_core import plants as ridge_plants

    t = SESSION.project.model.by_guid(species_guid)
    name = t.Name or "Plant"
    pcol = view.collection("group:planting") or bpy.context.scene.collection
    folder = view.sub_collection(f"plant:{t.GlobalId}", name, pcol)
    obj = bpy.data.objects.new(name, display.plant_mesh(t, SESSION.scale, ""))
    obj["ridge_kind"], obj["ridge_species"] = "plant", name
    obj.location = (float(at[0]), float(at[1]), float(at[2]))
    folder.objects.link(obj)
    del ridge_plants  # (the IFC is written at Refresh, from the object)
    return obj


class RIDGE_OT_plant_click(bpy.types.Operator):
    """Plants where you click on the terrain, each standing on the ground under the cursor: keeps placing until Esc or a right click; Refresh writes them"""  # noqa: E501

    # 0.81.0 (Fen 261217: "ideally in blender to add a plant I would just click, and be able to click multiple times,
    # on the terrain, and the plant would land on the terrain exactly where the mouse cursor was")
    bl_idname = "ridge.plant_click"
    bl_label = "Place plants by clicking"
    bl_options = {"REGISTER", "UNDO"}
    species: StringProperty(options={"SKIP_SAVE"})  # (empty: the plant list's picked species)

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and not SESSION.busy

    def invoke(self, ctx, event):
        self.species = self.species or SESSION.plants.species_of_row(lists.current("plants")) or ""
        if not self.species:
            self.report({"WARNING"}, "Pick a species (or one of its plants) in the Plants list first")
            return {"CANCELLED"}
        area = ctx.area
        if area is None or area.type != "VIEW_3D":
            area = (next((a for a in ctx.screen.areas if a.type == "VIEW_3D"), None)
                if ctx.screen and not bpy.app.background else None)  # fmt: skip
        if area is None:
            self.report({"WARNING"}, "Start it from the 3D View's Ridge panel")
            return {"CANCELLED"}
        self._area = area
        self._region = next((r for r in area.regions if r.type == "WINDOW"), ctx.region)
        self._rv3d = area.spaces.active.region_3d
        self.placed = 0
        name = SESSION.project.model.by_guid(self.species).Name or "Plant"
        ctx.window.cursor_modal_set("CROSSHAIR")
        area.header_text_set(f"Ridge: click on the terrain to place {name} (Esc or right click when done)")
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _end(self, ctx):
        try:
            ctx.window.cursor_modal_restore()
            self._area.header_text_set(None)
            self._area.tag_redraw()
        except Exception as e:  # never silently
            ridge_log.caught(e, "leaving the plant tool")
        n = getattr(self, "placed", 0)
        lists._note(f"{n} plant{'s' if n != 1 else ''} placed: Refresh to write them" if n else "No plant placed")
        return {"FINISHED"} if n else {"CANCELLED"}

    def modal(self, ctx, event):
        if SESSION.project is None:
            return self._end(ctx)
        t, v = event.type, event.value
        if t in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM", "MOUSEMOVE",
                 "INBETWEEN_MOUSEMOVE"}:  # fmt: skip
            return {"PASS_THROUGH"}
        if v != "PRESS":
            return {"RUNNING_MODAL"}
        if t in {"ESC", "RIGHTMOUSE", "RET", "NUMPAD_ENTER"}:
            return self._end(ctx)
        if t == "LEFTMOUSE":
            r = self._region
            if not lists.click_in_view(ctx, r, event):  # (0.105.39: a click on a panel ends placing)
                return set(self._end(ctx)) | {"PASS_THROUGH"}
            try:
                at = lists._spot_ground(ctx, r, self._rv3d, (event.mouse_x - r.x, event.mouse_y - r.y))
                place_plant_at(self.species, at)
                self.placed = getattr(self, "placed", 0) + 1
                self._area.tag_redraw()
            except Exception as e:  # said, not silent; the tool stays for the next click
                ridge_log.caught(e, "a plant where clicked")
                self.report({"WARNING"}, f"No plant there: {e}")
        return {"RUNNING_MODAL"}


class RIDGE_OT_use_selected_model(bpy.types.Operator):
    """Make the selected model (from Botanique, or any mesh) this plant's Complex model: a copy made real, single user, wood and leaves apart, its origin at the trunk's base, scaled to the plant's height"""  # noqa: E501

    bl_idname = "ridge.use_selected_model"
    bl_label = "Use selected"

    def execute(self, ctx):
        return use_model(self, ctx, ctx.selected_objects)


def model_candidates() -> list:
    """The objects that can be a plant's Complex model: the scene's meshes and collection
    instances (Botanique's), not Ridge's own, top-level ones only (a model's parts come with it)."""
    out = []
    for o in bpy.context.scene.objects:
        if o.get("ridge_kind") or o.get("ridge_guid"):
            continue
        if o.type != "MESH" and not (o.instance_type == "COLLECTION" and o.instance_collection is not None):
            continue
        if o.parent is not None and not o.parent.get("ridge_kind"):
            continue  # (part of a model: its top object is listed)
        out.append(o)
    return sorted(out, key=lambda o: o.name.lower())


def _model_items(self, ctx):
    from .enum_items import keep

    return keep("plant_model", [(o.name, o.name, "") for o in model_candidates()] or [("", "(no models)", "")])


class RIDGE_OT_add_as_plant(bpy.types.Operator):
    """Add the selected model as a plant: a new plant in Planting (named from the model; Botaniq's names give its species and type), this model its Complex model"""  # noqa: E501

    bl_idname = "ridge.add_as_plant"
    bl_label = "Add as a plant"

    @classmethod
    def poll(cls, ctx):
        o = ctx.active_object
        return SESSION.project is not None and o is not None and not o.get("ridge_kind")

    def execute(self, ctx):
        from .ops import _fail

        obj = ctx.active_object
        top = obj
        while top.parent is not None and not top.parent.get("ridge_kind"):
            top = top.parent
        try:
            guid = SESSION.plants.plant_from_model(top.name)
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("plants")
        lists.select("plants", guid)
        objs = [top, *top.children_recursive] if top.children_recursive else [top]
        return use_model(self, ctx, objs)


class RIDGE_OT_pick_plant_model(bpy.types.Operator):
    """Choose this plant's Complex model by name, from the objects in the scene (a search box: type part of its name), instead of selecting it in the view"""  # noqa: E501

    bl_idname = "ridge.pick_plant_model"
    bl_label = "Choose a model"
    bl_property = "model"
    model: EnumProperty(name="Model", items=_model_items)

    def invoke(self, ctx, event):
        ctx.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail

        obj = bpy.data.objects.get(self.model)
        if obj is None:
            return _fail(self, ValueError("Pick a model from the list"))
        return use_model(self, ctx, [obj])


def picked_plant_type() -> str:
    """The plant type ("Tree") whose row is picked in the plants list, or "" (a species or a plant)."""
    from .ridge_core import plantbrowser

    if getattr(SESSION, "species_from", "plants") == "plant_species":  # (a species picked in Lib since)
        return ""
    ident = lists.current("plants") or ""
    return ident[len(plantbrowser.TYPE_ROW) :] if ident.startswith(plantbrowser.TYPE_ROW) else ""


def use_model(op, ctx, objs):
    """Make objs the picked plant's Complex model (Use selected, or chosen by name: Fen 261125)."""
    from . import plant_models
    from .ops import _fail, _ok

    kind = lists.picked_plant_type()
    if kind:  # a type's row picked (0.24.1): every species of the type without its own model
        from .ridge_core import plantbrowser

        try:
            r = plant_models.use_selected_for_type(SESSION, kind, list(objs))
        except Exception as e:
            return _fail(op, e)
        SESSION.build_view()  # (0.100.0, Fen 261220: the pulldown left as it was)
        lists.sync()
        name = plantbrowser.TYPE_NAMES.get(kind, kind).lower()
        if r["given"]:
            first = next(t for t in plant_models.species_of_type(SESSION, kind) if t.Name == r["given"][0])
            _kept_in_library(first, objs)
        said = f"Complex model given to {len(r['given'])} {name}"
        if r["kept"]:
            said += f"; {len(r['kept'])} with a model of their own keep it"
        return _ok(op, said)
    ident = lists.current("plant_library")  # (its species: 0.23)
    if not ident:
        return _fail(op, ValueError("Pick a plant in the list first"))
    try:
        r = plant_models.use_selected(SESSION, ident, list(objs))
        me = plant_models.model_mesh(SESSION.project.model.by_guid(ident))
        if me is not None and me.get(plant_models.FROM_TYPE):
            del me[plant_models.FROM_TYPE]  # (its own now: its type's no longer replaces it)
    except Exception as e:
        return _fail(op, e)
    SESSION.build_view()  # (0.100.0, Fen 261220: the pulldown left as it was, not switched to Complex)
    lists.sync()
    ft = 0.3048 / SESSION.project.length_unit.metres
    return _ok(
        op,
        f"Complex model kept: {r['height'] / ft:.0f} ft tall, {r['spread'] / ft:.0f} ft wide "
        f"({r['wood']:,} wood and {r['leaves']:,} leaf faces); the IFC has its Simple model, traced from it"
        + _kept_in_library(SESSION.project.model.by_guid(ident), objs),
    )


def _kept_in_library(t, objs) -> str:
    """A model just worked on, kept in the plant model library under its own name (0.25, Fen
    261204), so it never has to be worked on again. Returns what to add to the message."""
    from . import model_library

    if model_library.folder() is None:
        return ""
    try:
        name = model_library.clean_name(objs)
        model_library.put(SESSION, t, name)
    except Exception as e:  # never silently: said; the plant has its model all the same
        ridge_log.caught(e, "keeping the model in the plant model library")
        return f"; it couldn't be kept in the plant model library ({e})"
    return f"; kept in the plant model library as “{name}”"


def _is_linked(guid) -> bool:
    from .ridge_core import linked

    try:
        return linked.is_linked(SESSION.project.model.by_guid(guid))
    except RuntimeError:
        return False


class RIDGE_OT_link_model(bpy.types.Operator):
    """Link an architect's IFC building: read from their file, never copied or changed; placed where its map position puts it, moved and turned as one, its layers shown or hidden here"""  # noqa: E501

    bl_idname = "ridge.link_model"
    bl_label = "Link an architect's IFC…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            guid = SESSION.kept_add("buildings", "link_model", self.filepath)
        except Exception as e:
            return _fail(self, e)
        _buildings_redraw()
        lists.sync_list("buildings")
        lists.select("buildings", guid)
        return _ok(self, "Linked: read from their file, never changed; its layers and position in its options")


class RIDGE_OT_import_ifc(bpy.types.Operator):
    """Bring an IFC made by other software into this project: its trees and shrubs become Ridge plants, the rest is linked as one model in Structures; a report says where each category went"""  # noqa: E501

    bl_idname = "ridge.import_ifc"
    bl_label = "Import an IFC…"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.ifc", options={"HIDDEN"})

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            lines = SESSION.import_ifc(self.filepath)
            SESSION.build_view()  # (its plants and the linked model drawn)
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("buildings")
        lists.sync_list("plants")
        return _ok(self, "Imported: " + (lines[1] if len(lines) > 1 else "see General › Import"))


class RIDGE_MT_add_building(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_building"
    bl_label = "Add a building"

    def draw(self, ctx):
        lay = self.layout
        lay.operator("ridge.new_building", text="New building (empty, in the IFC)", icon="HOME")
        lay.operator_context = "INVOKE_DEFAULT"
        lay.operator("ridge.link_model", icon="LINKED")


def _buildings_redraw() -> None:
    """The buildings, drawn again (0.32; 0.33 every building, Structures)."""
    try:
        from . import scan_view

        scan_view.show(SESSION)
    except Exception as e:  # never silently
        ridge_log.caught(e, "drawing the buildings")


def _clearing_redraw() -> None:
    """A clearing changed: its outline, its limit and its solar banana drawn again, nothing more (0.105.15, Fen
    261222: "lets make clearing require a refresh to go ... it shouldn't do any actual clearing operations until I
    hit refresh"). The plants and point clouds it clears are drawn by Refresh (`clearings_pending`)."""
    from . import display, solar_view

    try:
        display._clearing_outlines(SESSION)
        solar_view.build(SESSION)
        solar_view.build_sun_maps(SESSION)  # (0.105.17)
        solar_view.build_crowns(SESSION)
        if SESSION.clearings.clearings_pending:
            lists._note("Clearing changed: Refresh to clear")
    except Exception as e:  # never silently
        ridge_log.caught(e, "drawing the clearing's outline")


class RIDGE_OT_scan_choose(bpy.types.Operator):
    """Choose Ridge Points' GeoPackage for this site (<site>_points.gpkg, or <site>_pcc.gpkg from before its 0.7): what it found in the scan"""  # noqa: E501

    bl_idname = "ridge.scan_choose"
    bl_label = "Choose Ridge Points' file"

    filepath: StringProperty(subtype="FILE_PATH")  # noqa: F821
    filter_glob: StringProperty(default="*.gpkg", options={"HIDDEN"})  # noqa: F821

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            SESSION.scan.set_scan_file(bpy.path.abspath(self.filepath))
        except Exception as e:
            return _fail(self, e)
        ctx.scene.ridge_scan_file = SESSION.scan.scan_path  # (remembered in the .blend: this computer's)
        return _ok(self, f"Ridge Points: {SESSION.scan.scan_run.label}: {SESSION.scan.scan_run.contents}")


class RIDGE_OT_scan_again(bpy.types.Operator):
    """Read the file again and bring in its trees and buildings: the unchanged ones updated, new ones added, those now left out taken out, the ones changed here kept"""  # noqa: E501

    bl_idname = "ridge.scan_again"
    bl_label = "Bring in again"

    def execute(self, ctx):
        from .ops import _fail, _ok
        from .progress_ui import StatusProgress

        try:
            with StatusProgress(ctx, "Bringing in Ridge Points again") as progress:
                got, said = SESSION.scan.bring_in_scan_again(
                    progress=lambda f: progress(100.0 * float(f), "Bringing in Ridge Points again")
                )
        except Exception as e:
            return _fail(self, e)
        _clearing_redraw()
        _buildings_redraw()
        lists.sync_list("buildings")
        if any(g.kept or g.missing for g in got):
            self.report({"WARNING"}, said)
        return _ok(self, said)


class RIDGE_OT_scan_remove(bpy.types.Operator):
    """Take out every tree and building that came from Ridge Points (asks first, with how many; those changed here can be kept). One step of Undo brings them back"""  # noqa: E501

    bl_idname = "ridge.scan_remove"
    bl_label = "Remove what was brought in"
    keep_changed: BoolProperty(name="Keep the ones changed here", default=True)  # noqa: F821

    def invoke(self, ctx, event):
        self._came = SESSION.scan.scan_came_in()
        if not self._came["trees"] and not self._came["buildings"]:
            self.report({"INFO"}, "Nothing from Ridge Points is in the project")
            return {"CANCELLED"}
        return ctx.window_manager.invoke_props_dialog(self, width=460)

    def draw(self, ctx):
        came = getattr(self, "_came", None) or SESSION.scan.scan_came_in()
        col = self.layout.column()
        col.label(text=f"Take out {came['trees']:,} trees and {came['buildings']:,} buildings from Ridge Points?")
        if came["changed"]:
            col.label(text=f"{len(came['changed'])} changed here: " + ", ".join(came["changed"][:4])
                      + ("…" if len(came["changed"]) > 4 else ""))  # fmt: skip
            col.prop(self, "keep_changed")

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            said = SESSION.scan.remove_scan_all(keep_changed=self.keep_changed)
        except Exception as e:
            return _fail(self, e)
        _clearing_redraw()
        _buildings_redraw()
        lists.sync_list("buildings")
        return _ok(self, said)


class RIDGE_OT_scan_forget(bpy.types.Operator):
    """No file chosen any more (what was brought in stays)"""

    bl_idname = "ridge.scan_forget"
    bl_label = "Let go of the file"

    def execute(self, ctx):
        from .ops import _ok

        SESSION.scan.forget_scan_file()
        ctx.scene.ridge_scan_file = ""
        from . import ui

        ui._SCAN_TRIED[0] = ""
        return _ok(self, "No Ridge Points file chosen now (what was brought in stays)")


class RIDGE_OT_scan_bring(bpy.types.Operator):
    """Bring in what Ridge Points found: trees as existing plants, or buildings as existing buildings (brought in again, what you changed is left as it is)"""  # noqa: E501

    bl_idname = "ridge.scan_bring"
    bl_label = "Bring in from Ridge Points"

    what: EnumProperty(items=[("trees", "Trees", ""), ("buildings", "Buildings", ""), ("all", "All", "")])  # noqa: F821

    @classmethod
    def description(cls, ctx, props):
        from .ridge_core import panel

        return panel.TIPS[{"trees": "scan_trees", "all": "scan_all"}.get(props.what, "scan_buildings_bring")]

    def execute(self, ctx):
        from .ops import _fail, _ok
        from .progress_ui import StatusProgress

        # (0.99.0: thousands of trees take a while: the cursor counts; 0.100.0, Fen 261220: "I dont see a counting
        # cursor" for buildings: the status bar says it too, as Refresh's does)
        whats = ("buildings", "trees") if self.what == "all" else (self.what,)  # (0.105.39: Bring in all)
        gots = []
        try:
            for n, word in enumerate(whats):
                with StatusProgress(ctx, f"Bringing in Ridge Points' {word}") as progress:

                    def fn(f, word=word, n=n, progress=progress):
                        progress(100.0 * (n + float(f)) / len(whats), f"Bringing in Ridge Points' {word}")

                    if word == "trees":
                        gots.append(SESSION.scan.bring_in_scan_trees(progress=fn))
                    else:
                        gots.append(SESSION.scan.bring_in_scan_buildings(progress=fn))
        except Exception as e:
            return _fail(self, e)
        if "trees" in whats:
            _clearing_redraw()  # (the plants, drawn again; their points, as Show scanned trees as says)
        if "buildings" in whats:
            _buildings_redraw()
            lists.sync_list("buildings")
        said = "; ".join(x for got in gots for x in got.said())
        if any(got.kept or got.missing or got.skipped for got in gots):
            self.report({"WARNING"}, said)
        return _ok(self, said)


def _select_building(ctx, guid) -> str:
    """Every object of a building selected (Ridge's drawing of its parts; Bonsai's own in Bonsai mode)."""
    from . import display, scan_view

    want = []
    # (0.71.0, Fen 261215: "RuntimeError: Instance with GlobalId ... not found": Bonsai installed but not used asked
    # for a linked building's parts, which are in the architect's file, not in Ridge's IFC. Bonsai's own objects only
    # when Ridge works in Bonsai, and only parts that are in the IFC)
    tool = display.bonsai_tool() if getattr(SESSION, "mode", "") == "bonsai" else None
    if tool is not None and SESSION.project is not None:
        from .ridge_core import fromscan, linked

        b = SESSION.project.model.by_guid(guid)
        for p in [] if linked.is_linked(b) else fromscan.shapes(SESSION.project, b):
            try:
                el = SESSION.project.model.by_guid(p["guid"])
            except RuntimeError:
                continue
            o = tool.Ifc.get_object(el)
            if o is not None:
                want.append(o)
    want += [o for o in bpy.data.objects if o.get(scan_view.BUILDING) == guid and o.get("ridge_part") != "opening"]
    for o in ctx.selected_objects or []:
        o.select_set(False)
    # 0.105.39 (Fen 261223: an architect's building under a section's cut, "not all of the objects select ... it
    # leaves behind a bunch of the building elements"): what the cut slices is seen as a trimmed copy, its original
    # switched off, and only the originals still seen were selected. Each part is selected as it is seen: itself,
    # or its cut copies (which carry their original with them when moved: section_solid.carry_moves)
    from . import section_solid

    n, first = 0, None
    for o in want:
        for seen in section_solid.stand_ins(o):
            try:
                if seen is not o:
                    seen.hide_select = False
                if seen.visible_get():
                    seen.select_set(True)
                    first = first or seen
                    n += 1
            except RuntimeError:
                continue
    if first is not None:
        ctx.view_layer.objects.active = first
    return f"{n} objects selected" if n else "None of it is drawn in this view"


def _make_as() -> tuple:
    from .ridge_core import structures

    return structures.MAKE_AS


def _drawn_shapes(ctx) -> list:
    """The selected meshes that aren't in the IFC (drawn in Blender, not by Ridge nor Bonsai): 0.71.0."""
    from . import display

    tool = display.bonsai_tool()
    out = []
    from . import scan_view

    for o in ctx.selected_objects or []:
        if o.type == "MESH" and scan_view.is_copy(o) and len(o.data.polygons):
            out.append(o)  # (0.105.39: a copy of a building's part made by hand: a new shape, not its original)
            continue
        if o.type != "MESH" or o.get(display.GUID) or o.get("ridge_kind") or not len(o.data.polygons):
            continue
        if tool is not None and tool.Ifc.get_entity(o) is not None:
            continue
        out.append(o)
    return out


def _selected_guids(ctx) -> list:
    """The IFC elements selected in the view: Bonsai's objects, and Ridge's own drawings of a building part."""
    from . import display

    out = []
    tool = display.bonsai_tool()
    from . import scan_view

    for obj in ctx.selected_objects or []:
        if scan_view.is_copy(obj):  # (0.105.39: its original's id is not its own: `_drawn_shapes` has it)
            continue
        g = obj.get(display.GUID)
        if obj.get("ridge_parts"):  # (0.102.0: a Ridge Points building drawn as one object: every part of it)
            out.extend(x for x in str(obj["ridge_parts"]).split(",") if x)
            continue
        if not g and tool is not None:
            el = tool.Ifc.get_entity(obj)
            g = el.GlobalId if el is not None and hasattr(el, "GlobalId") else None
        if g:
            out.append(g)
    return out


class RIDGE_OT_models_clean(bpy.types.Operator):
    """Delete the files in Ridge Files nothing uses: the copy of a model and of its pictures a species older Ridge kept there (this file holds the models; the pictures the IFC names are kept). A colleague's older Ridge may still read them: update theirs first"""  # noqa: E501

    bl_idname = "ridge.models_clean"
    bl_label = "Remove the older files"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_confirm(self, event)

    def execute(self, ctx):
        from . import model_share
        from .ops import _fail, _ok

        try:
            return _ok(self, model_share.remove_old_copies(SESSION))
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_soil_carbon_table(bpy.types.Operator):
    """Choose the study's GeoPackage (mapunit_landcover_SOC_result_metadata.gpkg): its carbon for each soil and land cover is kept in the office library (SoilCarbon.csv), for every project"""  # noqa: E501

    bl_idname = "ridge.soil_carbon_table"
    bl_label = "Bring in the study's table"

    filepath: StringProperty(subtype="FILE_PATH")  # noqa: F821
    filter_glob: StringProperty(default="*.gpkg", options={"HIDDEN"})  # noqa: F821

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            return _ok(self, SESSION.soilcarbon.import_soil_carbon_table(bpy.path.abspath(self.filepath)))
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_new_building(bpy.types.Operator):
    """New building: an empty building in the IFC (with a ground storey), to draw walls and roofs into with Bonsai's tools, or to add selected ones to"""  # noqa: E501

    bl_idname = "ridge.new_building"
    bl_label = "New building"

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            guid = SESSION.kept_add("buildings", "building_new")
        except Exception as e:
            return _fail(self, e)
        lists.sync_list("buildings")
        lists.select("buildings", guid)
        return _ok(
            self, f"{SESSION.project.model.by_guid(guid).Name} made: select walls and roofs, then Add selected"
        )


class RIDGE_OT_structure_add(bpy.types.Operator):
    """Put the selected walls, roofs, slabs, windows and doors in the building selected in the list (in its storey); one already in another building is moved there, and said"""  # noqa: E501

    bl_idname = "ridge.structure_add"
    bl_label = "Add selected to building"
    # 0.71.0 (Fen 261215: "when I draw a cube to act as a floor ... If the object isnt an IFC object, could it bring
    # up a pulldown for what it is and convert it to a generic IFC of that type?")
    what: EnumProperty(
        name="What it is",
        items=[(k, label, f"Made an {cls}") for k, label, cls, _p in _make_as()],
        default="SLAB",
    )

    def invoke(self, ctx, event):
        if _drawn_shapes(ctx):  # (something not in the IFC: asked what it is first)
            return ctx.window_manager.invoke_props_dialog(self, title="What is it?", width=300)
        return self.execute(ctx)

    def draw(self, ctx):
        n = len(_drawn_shapes(ctx))
        self.layout.label(text=f"{n} selected not in the IFC yet: made as")
        self.layout.prop(self, "what", text="")

    def execute(self, ctx):
        import numpy as np

        from .ops import _fail, _ok

        try:
            made = []
            drawn = _drawn_shapes(ctx)
            if drawn:
                sc, oh = SESSION.scale, SESSION.project.origin[2]
                shapes = []
                for o in drawn:
                    m = np.array(o.matrix_world)
                    co = np.array([tuple(v.co) for v in o.data.vertices], float)
                    world = (np.column_stack([co, np.ones(len(co))]) @ m.T)[:, :3]
                    shapes.append((o.name, world / sc - (0.0, 0.0, oh), [list(p.vertices) for p in o.data.polygons]))
                made = SESSION.structures.make_building_parts(lists.current("buildings"), self.what, shapes)
                for o in drawn:  # (now in the IFC, drawn by Ridge with the building's parts)
                    bpy.data.objects.remove(o, do_unlink=True)
            picked = [g for g in _selected_guids(ctx) if g not in made]
            said = SESSION.structures.add_to_building(lists.current("buildings"), picked)
            if made:
                said = [
                    f"{len(made)} made and put in the building",
                    *[x for x in said if not x.startswith("Nothing")],
                ]
        except Exception as e:
            return _fail(self, e)
        _buildings_redraw()
        lists.sync_list("buildings")
        lists.sync_options("buildings")
        if len(said) > 1:
            self.report({"WARNING"}, "; ".join(said))
        return _ok(self, "; ".join(said))


class RIDGE_OT_add_clearing(bpy.types.Operator):
    """Add a clearing (0.31) over the selected closed curve, in this state's phase: the plants of the types ticked inside are removed from then on, and the point clouds' vegetation there is not drawn"""  # noqa: E501

    bl_idname = "ridge.add_clearing"
    bl_label = "Add a clearing"

    # 0.105.15 (Fen 261222: "clearings should be able to be drawn (point by point for irregular polygon, not
    # square), and also be able to select a layer existing"; "all programs should have the exact same features"):
    # the + offers the two ways QGIS's does (listkinds.Clearings.adds)
    how: bpy.props.StringProperty(default="", options={"SKIP_SAVE"})

    def invoke(self, ctx, _event):
        from .ridge_core import panel

        if self.how:
            return self.execute(ctx)

        def menu(pop, _ctx):
            # (0.105.23: a roof's faces; 0.105.28: over each hardscape)
            for how in ("clearing_draw", "clearing_outline", "clearing_from_faces", "clearing_hardscape"):
                pop.layout.operator("ridge.add_clearing", text=panel.LABELS[how]).how = how

        ctx.window_manager.popup_menu(menu, title="Add a clearing")
        return {"FINISHED"}

    def execute(self, ctx):
        import shapely

        from .ops import _fail, _ok

        try:
            if self.how == "clearing_hardscape":  # (0.105.28, experimental: one for each hardscape, following it)
                guid = SESSION.kept_add("clearing", "clearing_hardscape", None, "")
                _clearing_redraw()
                lists.sync_list("clearing")
                lists.select("clearing", guid)
                return _ok(self, "A clearing added over each hardscape: each follows its hardscape at Refresh; its "
                                 "Buffer is in its options")  # fmt: skip
            if self.how == "clearing_from_faces":  # (0.105.23: a solar clearing on the faces selected, in one step)
                guid = SESSION.kept_add("clearing", "clearing_from_faces", None, "")
                if ctx.mode != "OBJECT":
                    bpy.ops.object.mode_set(mode="OBJECT")  # (out of Edit Mode: its banana and limits can be drawn)
                _clearing_redraw()
                lists.sync_list("clearing")
                lists.select("clearing", guid)
                return _ok(self, "Solar clearing added on the faces selected: its months and hours are in its "
                                 "options; Refresh works out its trees")  # fmt: skip
            obj = ctx.active_object
            yours = not (obj is None or obj.type not in ("CURVE", "MESH") or obj.get("ridge_kind")
                         or obj.get("ridge_guid"))  # fmt: skip
            if self.how == "clearing_outline" and not yours:
                return _fail(self, ValueError("Select a closed curve or a mesh of yours first: its outline becomes "
                                              "the clearing's"))  # fmt: skip
            if self.how == "clearing_draw" or not yours:
                # 0.100.0 (Site E, Fen 261220: a plant was selected, and its crown became the clearing): Ridge's own
                # objects are never an outline. Drawn corner by corner, any shape (0.105.15; a rectangle before)
                try:
                    return bpy.ops.ridge.draw_dims("INVOKE_DEFAULT", into="CLEARING", shape="LINE")
                except RuntimeError:  # (no 3D view to draw in: said)
                    return _fail(self, ValueError("Draw the clearing in the 3D view, or select a closed curve"))
            sc = SESSION.scale
            if obj.type == "CURVE":
                if not obj.data.splines:
                    return _fail(self, ValueError("The curve has no points"))
                sp = obj.data.splines[0]
                pts = [obj.matrix_world @ (q.co.xyz if hasattr(q.co, "xyz") else q.co) for q in
                       (sp.points if len(sp.points) else sp.bezier_points)]  # fmt: skip
            else:
                pts = [obj.matrix_world @ v.co for v in obj.data.vertices]
                hull = shapely.MultiPoint([(v.x / sc, v.y / sc) for v in pts]).convex_hull
                pts = None
            poly = shapely.Polygon([(v.x / sc, v.y / sc) for v in pts]) if pts is not None else hull
            guid = SESSION.clearings.add_clearing(shapely.make_valid(poly), obj.name)
            _clearing_redraw()
            lists.sync_list("clearing")
            lists.select("clearing", guid)
            return _ok(self, "Clearing added: the plant types it clears, and its phase, are in its options")
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_add_planting_area(bpy.types.Operator):
    """Add a Planting Area (0.14) over the selected closed curve: grass, groundcover or a mix"""

    bl_idname = "ridge.add_planting_area"
    bl_label = "Add Planting Area"
    mode: StringProperty(default="outline")

    def execute(self, ctx):
        import shapely

        from .ops import _fail, _ok

        try:
            obj = ctx.active_object
            if obj is None or obj.type != "CURVE" or not obj.data.splines:
                return _fail(self, ValueError("Select a closed curve first (its first spline is the outline)"))
            sp = obj.data.splines[0]
            pts = [obj.matrix_world @ (q.co.xyz if hasattr(q.co, "xyz") else q.co) for q in
                   (sp.points if len(sp.points) else sp.bezier_points)]  # fmt: skip
            sc = SESSION.scale
            poly = shapely.Polygon([(v.x / sc, v.y / sc) for v in pts])
            guid = SESSION.planting.add_planting_area(shapely.make_valid(poly), obj.name, self.mode)
            SESSION.build_view()
            lists.select("planting_areas", guid)
            return _ok(self, "Planting Area added: its level, density and mix are in its options")
        except Exception as e:
            return _fail(self, e)


class RIDGE_MT_add_analysis(bpy.types.Menu):
    """Cut and fill by elevation's + (0.25, Fen 261204): its area from a layer (an object), or drawn."""

    bl_idname = "RIDGE_MT_add_analysis"
    bl_label = "Add a cut and fill analysis by elevation"

    def draw(self, ctx):
        from .ridge_core import panel

        lay = self.layout
        lay.operator_context = "INVOKE_DEFAULT"
        lay.operator("ridge.add_analysis", text=panel.LABELS["analysis_from_layer"], icon="OUTLINER_OB_CURVE")
        op = lay.operator("ridge.draw_dims", text=panel.LABELS["analysis_draw"], icon="DRIVER_DISTANCE")
        op.into, op.shape = "ANALYSIS", "RECT3"


class RIDGE_MT_add_planting_area(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_planting_area"
    bl_label = "Add Planting Area"

    def draw(self, ctx):
        lay = self.layout
        lay.operator_context = "INVOKE_DEFAULT"
        for shape, text in (("RECT", "Draw a Planting Area: rectangle, with dimensions"),
                            ("LINE", "Draw a Planting Area: polygon (it closes), with dimensions")):  # fmt: skip
            op = lay.operator("ridge.draw_dims", text=text, icon="DRIVER_DISTANCE")
            op.into, op.shape = "PLANTING", shape
        lay.separator()
        lay.operator("ridge.add_planting_area", text="Planting Area from the selected closed curve").mode = "outline"
        lay.operator("ridge.add_planting_area", text="Painted Planting Area from the selected closed curve"
                     ).mode = "painted"  # fmt: skip


class RIDGE_OT_add_hardscape(bpy.types.Operator):
    """Add hardscape (0.12): a Linear or an Area following a Linear or Area of the grading, or the selected curve"""

    bl_idname = "ridge.add_hardscape"
    bl_label = "Add hardscape"
    shape: StringProperty(default="Linear")
    follows: StringProperty(default="")

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            coords, name, settings = None, "", {}
            if not self.follows:  # the selected curve: its first spline, as its own line or outline
                obj = ctx.active_object
                if obj is None or obj.type != "CURVE" or not obj.data.splines:
                    return _fail(self, ValueError("Select a curve first (its first spline is used)"))
                sp = obj.data.splines[0]
                pts = [obj.matrix_world @ (q.co.xyz if hasattr(q.co, "xyz") else q.co) for q in
                       (sp.points if len(sp.points) else sp.bezier_points)]  # fmt: skip
                sc = SESSION.scale
                coords = [(v.x / sc, v.y / sc) for v in pts]
                name = obj.name
                if self.shape in ("Linear", "Stairs"):  # (0.46: stairs along the curve, walking up or down it)
                    settings["Width"] = 4.0
            else:
                from .ridge_core import grading

                arm = next((e for e in grading.elements(SESSION.project, sid=SESSION.sid)
                            if grading.tag_of(e) == self.follows), None)  # fmt: skip
                name = f"{arm.Name if arm is not None else self.follows} paving"
            guid = SESSION.hardscape.add_hardscape(self.shape, name, self.follows, coords, **settings)
            SESSION.build_view()
            lists.select("hardscape", guid)
            return _ok(self, "Hardscape added: its layers and width are in its options")
        except Exception as e:
            return _fail(self, e)


class RIDGE_OT_add_stairs_between(bpy.types.Operator):
    """Stairs in the selected Alignment between two of its stations (pick both in its Stations list)"""

    bl_idname = "ridge.add_stairs_between"
    bl_label = "Stairs between two stations"

    def execute(self, ctx):
        from .ops import _fail, _ok

        keys = list(lists.picked("stations")) if "stations" in lists.MULTI else []
        if len(keys) < 2:
            keys = [k for k in (lists.current("stations"),) if k] + keys
        try:
            guid = SESSION.hardscape.add_stairs_between(lists.current("operations"), *(keys + ["", ""])[:2])
        except Exception as e:
            return _fail(self, e)
        SESSION.build_view()
        lists.select("hardscape", guid)
        return _ok(self, "Stairs added between the two stations: Refresh to build them")


class RIDGE_MT_add_hardscape(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_hardscape"
    bl_label = "Add hardscape"

    def draw(self, ctx):
        from .ridge_core import grading, panel

        lay = self.layout
        if SESSION.project is None:
            return
        for shape, kind in (("Linear", grading.LINEAR), ("Area", grading.AREA)):
            lay.label(text=f"{shape} hardscape following…", icon=panel.KIND_ICONS[shape][1])
            for el in grading.elements(SESSION.project, kind, SESSION.sid):
                op = lay.operator("ridge.add_hardscape", text=f"   {grading.tag_of(el)}  {el.Name or ''}")
                op.shape, op.follows = shape, grading.tag_of(el)
        lay.separator()
        lay.operator_context = "INVOKE_DEFAULT"
        for shape, text in (("RECT", "Draw an area hardscape: rectangle, with dimensions"),
                            ("LINE", "Draw an area hardscape: polygon, with dimensions")):  # fmt: skip
            op = lay.operator("ridge.draw_dims", text=text, icon="DRIVER_DISTANCE")
            op.into, op.shape = "HARDSCAPE", shape
        op = lay.operator(
            "ridge.draw_dims", text="Draw a linear hardscape (a path), with dimensions", icon="DRIVER_DISTANCE"
        )  # fmt: skip  (0.96.0: straight into the list)
        op.into, op.shape = "HARDSCAPE_LINE", "LINE"
        op = lay.operator("ridge.add_hardscape", text="Linear hardscape from the selected curve")
        op.shape, op.follows = "Linear", ""
        op = lay.operator("ridge.add_hardscape", text="Area hardscape from the selected closed curve")
        op.shape, op.follows = "Area", ""
        lay.separator()  # 0.46 (Fen 261210): stairs, free-standing or in an Alignment
        op = lay.operator("ridge.add_hardscape", text="Stairs from the selected curve", icon="MOD_ARRAY")
        op.shape, op.follows = "Stairs", ""
        lay.operator(
            "ridge.add_stairs_between",
            text="Stairs in the Alignment, between its two picked stations",
            icon="MOD_ARRAY",
        )


class RIDGE_MT_add_operation(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_operation"
    bl_label = "Add an operation"

    def draw(self, ctx):
        from .ridge_core import panel

        # RDG request 0.8.6: TIN (from one or more objects, or empty), Area, Linear; 0.8.8: a target line
        for op, kind, label in (("ridge.add_tin", "TIN", "add_tin"), ("ridge.add_area", "Area", "add_area"),
                                ("ridge.add_linear", "Linear", "add_linear"),
                                ("ridge.add_wall", "Wall", "add_wall")):  # fmt: skip
            self.layout.operator(op, text=panel.LABELS[label], icon=panel.KIND_ICONS[kind][1])
        self.layout.operator("ridge.add_target", text=panel.LABELS["add_target"], icon="CURVE_PATH")
        self.layout.separator()  # 0.17: drawn with its dimensions by the cursor (Fen 261124)
        for into, shape, text in (("AREA", "RECT", "Draw a Pad: rectangle, with dimensions"),
                                  ("AREA", "LINE", "Draw a Pad: point by point, with dimensions"),
                                  ("LINEAR", "LINE", "Draw an Alignment, with dimensions")):  # fmt: skip
            op = self.layout.operator("ridge.draw_dims", text=text, icon="DRIVER_DISTANCE")
            op.into, op.shape = into, shape
