"""Ridge for Blender (Regenerative Design Group). GPL-3.0-or-later."""

import bpy
from bpy.app.handlers import persistent

from . import undo
from .ridge_core import log as ridge_log
from .ridge_core.pset_cache import cached_pset

_keymaps = []


def bl_info_version():
    """The extension version from its manifest."""
    import os
    import re

    text = open(os.path.join(os.path.dirname(__file__), "blender_manifest.toml"), encoding="utf-8").read()
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else "?"


class RidgePreferences(bpy.types.AddonPreferences):
    """Add-on preferences: auto-open, save with .blend, point budget, shortcut."""

    bl_idname = __package__
    auto_open: bpy.props.BoolProperty(
        name="Open the Ridge project when opening a .blend that uses one", default=True,
        description="On: a .blend saved with a Ridge project opens that project's IFC as it loads. Off: open it "
                    "yourself from the Ridge menu")  # fmt: skip
    model_library: bpy.props.StringProperty(
        name="Plant model library",
        subtype="DIR_PATH",
        default="",
        description="The folder of plant models (.blend files) the Plant library's model list shows (Fen 261130); "
        "empty: Botaniq's, when it is installed",
    )
    processed_library: bpy.props.StringProperty(
        name="Folder",
        subtype="DIR_PATH",
        default="",
        description="Ridge's plant model library (0.25): one folder, set once, on the shared drive. Every model "
        "anyone has given a plant is kept here ready to use, so nobody has to work on it again",
    )
    block_tiles: bpy.props.IntProperty(
        name="Terrain display block (tiles per side)",
        default=8,
        min=1,
        max=64,
        description="Terrain is shown in blocks of N x N tiles; an edit rebuilds only the blocks it touches",
    )
    point_budget: bpy.props.IntProperty(
        name="Point cloud display budget",
        default=3_000_000,
        min=100_000,
        max=50_000_000,
        description="Points shown per cloud for the whole extent; use Full detail here for close work",
    )
    contour_interval: bpy.props.FloatProperty(
        name="Contour interval",
        default=1.0,
        min=0.1,
        max=100.0,
        description="Contour spacing in project units (every fifth is an index contour)",
    )
    save_ifc_with_blend: bpy.props.BoolProperty(
        name="Saving the .blend also saves the IFC",
        description="When you save the Blender file (Cmd/Ctrl+S), Ridge also refreshes and saves the IFC",
        default=True,
    )
    recovery_copy: bpy.props.BoolProperty(
        name="Keep a recovery copy after each Refresh",
        description="After each Refresh, Ridge writes a recovery copy of the unsaved IFC to its cache, so work "
        "up to your last Refresh can be recovered if Blender closes without saving. It takes about as long as "
        "saving the IFC (a few seconds on a large project); switch it off for the fastest Refresh",
        default=True,
    )
    eject_on_save: bpy.props.BoolProperty(
        name="Emergency export at every Save",
        description="Keep the emergency export beside the IFC (plain files that need no Ridge) up to date at "
        "every Save. It takes roughly as long as ten saves on a large project, so it is off unless you switch it on",
        default=False,
    )
    extensions_off: bpy.props.StringProperty(
        name="Extensions switched off", default="", description="Ridge extensions not loaded (ids, comma separated)"
    )

    def draw(self, ctx):
        col = self.layout.column()
        box = col.box()
        box.label(text="Extensions (RDG's tools, inside Ridge)")
        for ext in _extensions():
            row = box.row()
            on = ext.id not in self.extensions_off.split(",")
            op = row.operator(
                "ridge.toggle_extension", text=ext.name, icon="CHECKBOX_HLT" if on else "CHECKBOX_DEHLT"
            )
            op.ident = ext.id
            if ext.needs:
                box.label(text=f"Needs: {ext.needs}", icon="INFO")
            problem = _EXT_PROBLEMS.get(ext.id)
            if problem:
                box.label(text=f"Couldn't load: {problem}", icon="ERROR")
        col.prop(self, "auto_open")
        col.prop(self, "save_ifc_with_blend")
        col.prop(self, "recovery_copy")
        col.prop(self, "block_tiles")
        col.prop(self, "point_budget")
        col.prop(self, "contour_interval")
        col.separator()
        draw_keys(col, ctx)  # (0.105.30: Refresh, the pop-up menu and Click for options, each changed here)


@persistent
def _on_load_pre(*_):
    from .session import SESSION

    SESSION.forget()  # a different .blend is loading: Ridge starts fresh


def _prefs():
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


@persistent
def _on_load_post(*_):
    """Opening a .blend that used a Ridge project reopens the project."""
    try:  # (0.105.45: what was saved switched off in the view has no world matrix until it is given one)
        from . import view as _view

        _view.settle_switched_off()
    except Exception as ridge_error:  # never silently, never in the way of the opening
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "putting back the place of what is switched off in the view")
    try:  # (0.26: Blender forgets who listens to the selection when a file is opened)
        from . import lists as _lists

        _lists.watch_view_selection()
        from . import station_hover

        station_hover.after_open()  # (0.43: Blender dropped it with the old window manager)
    except Exception as e:
        ridge_log.caught(e, "watching the view's selection")
    prefs = _prefs()
    if prefs is not None and not prefs.auto_open:
        return
    path = bpy.context.scene.get("ridge_path")
    if not path:
        return

    def reconnect():
        try:
            bpy.ops.ridge.reconnect()
        except Exception as e:
            print(f"Ridge: could not reopen {path}: {e}")
        return None

    bpy.app.timers.register(reconnect, first_interval=0.1)


_DIGITS = dict(zip("0123456789", ("ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE")))


def blender_key(text: str) -> tuple:
    """A key as the panel words it ("Alt+X", "Alt+3", "Alt+`") as Blender names it: (its key, {ctrl, shift, alt})."""
    *mods, key = text.split("+")
    names = {"`": "ACCENT_GRAVE", **_DIGITS}
    return names.get(key, key.upper()), {m.lower(): True for m in mods}


def ridge_keys() -> list:
    """The keys Ridge sets (0.105.30, Fen 261223: "Alt X for Refresh, Alt 3 for pop up menu, and Alt ~ for the info
    menu ... changable in the settings"): [(what it is, the operator, the key as the panel words it, its menu)].
    One list: what is bound at register, and what the add-on's preferences show to be changed."""
    from .ridge_core import panel

    return [
        ("Refresh", "ridge.refresh", panel.REFRESH_KEY, ""),
        ("Pop-up menu", "wm.call_menu", panel.TABS_KEY, "RIDGE_MT_tabs"),
        ("Click for options", "ridge.hud_toggle", panel.HUD_KEY, ""),
        # (0.105.40, Fen 261223: "Could hitting 'Esc' do the same as the All Section button?": only while a section
        # is shown alone, by the operator's own poll)
        ("All sections (while one is shown alone)", "ridge.focus_clear", panel.ALL_SECTIONS_KEY, ""),
    ]


# the keymap each key is in: the 3D View's, but one that must work with the mouse over the Ridge panel too.
# 0.105.45 (Fen 261223: Esc "should work ... no matter where the mouse/cursor is"): Esc is in Blender's Window
# keymap, which is asked wherever the mouse is, over any editor (0.105.40 had it in the 3D View's). It is Blender's
# own Esc whenever no section is shown alone (the operator's poll)
KEYMAP_OF = {"ridge.focus_clear": "Window"}
SPACE_OF = {"Window": "EMPTY"}


def draw_keys(layout, ctx) -> None:
    """Ridge's keys in the add-on's preferences, each to be changed there (Blender keeps a changed one itself)."""
    import rna_keymap_ui

    kc = ctx.window_manager.keyconfigs.user
    col = layout.column()
    col.label(text="Keys (in the 3D View; click one to change it)")
    for what, idname, text, menu in ridge_keys():
        km = kc.keymaps.get(KEYMAP_OF.get(idname, "3D View")) if kc else None
        kmi = next((k for k in km.keymap_items if k.idname == idname
                    and (not menu or getattr(k.properties, "name", "") == menu)), None) if km else None  # fmt: skip
        if kmi is None:
            col.label(text=f"{what}: {text} (not found in the keymap)", icon="ERROR")
            continue
        col.context_pointer_set("keymap", km)
        rna_keymap_ui.draw_kmi([], kc, km, kmi, col, 0)


_APART: set = set()  # files Ridge has opened on its own because Bonsai had them (tried once each)


def _auto_attach():
    """If Bonsai has a Ridge project loaded and Ridge has none open, Ridge opens that file ON ITS OWN (every 2 s).

    0.55 (Fen 261212: "I would prefer to keep it totally out of Bonsai on the front end - Ridge always
    standalone"). Until then Ridge attached itself to Bonsai's copy here and worked in Bonsai mode. A .blend saved
    while Bonsai held the IFC has Bonsai load it again when the .blend is opened, so Fen, who never chose Bonsai,
    was in Bonsai mode: his save went through Bonsai's (and failed), and Bonsai's own Undo ran on the same file.
    Bonsai mode is only what "Open in Bonsai" and "Use Bonsai project" ask for by hand."""
    import time

    from .session import SESSION, bonsai_tool

    try:
        tool = bonsai_tool()
        if SESSION.project is None and tool is not None and tool.Ifc.get() is not None:
            path = str(tool.Ifc.get_path() or "")
            # closed by hand (Fen 261209: "it keeps reopening in the same file"): left closed while Bonsai
            # has that same file
            if not path or (SESSION.closed_by_hand and SESSION.closed_by_hand == path) or path in _APART:
                return 2.0
            # 0.105.39 (Fen 261223: a template .blend saved with a project connected, then another project made
            # in it: "when I open the blender again, its opening the old project somehow ... like a ghost"):
            # Bonsai keeps its own link in the .blend and loads that file at every open; Ridge, with nothing open
            # yet, took Bonsai's file for the project and then remembered it as its own. The project this .blend
            # remembers is Ridge's: Bonsai's is followed only when the .blend remembers none, or that same file
            from .ridge_core import util

            mine = str(bpy.context.scene.get("ridge_path") or "")
            if mine and util.file_name(mine) != util.file_name(path):
                return 2.0
            m = tool.Ifc.get()
            proj = m.by_type("IfcProject")

            if proj and any(cached_pset(proj[0], n) for n in ("Ridge_Project", "Ridge_States", "Ridge_Survey")):
                _APART.add(path)
                SESSION.open_standalone(path)
                said = ("Bonsai has this file loaded too; Ridge opened it on its own and saves it itself. Work in "
                        "Ridge's panel, not Bonsai's")  # fmt: skip
                if bonsai_copy_aside():
                    said += (
                        ". Bonsai's own drawing of it is switched off in the Outliner (it draws the buildings a "
                        "second time, at another height): tick its IfcProject collection there to see it"
                    )
                ridge_log.note(said)
                SESSION.last_result = ("INFO", said, time.time())
    except Exception as e:  # never silently
        ridge_log.caught(e, "opening the project Bonsai has loaded")
    return 2.0


def bonsai_copy_aside() -> int:
    """Bonsai's own drawing of the project switched off in the view (0.105.23, Fen 261222: "there appear to be two
    sets of the same building in Blender, one on the terrain as it should be, and one way under the terrain floating
    in the middle of nowhere"): Bonsai draws the IFC's own elements (a scanned building's walls and roof) at the
    heights the file gives them from its origin, in meters; Ridge draws them on the terrain. Its IfcProject collection
    is left out of the view layer, nothing removed: ticked again in the Outliner it shows. Returns how many."""
    n = 0
    for lc in bpy.context.view_layer.layer_collection.children:
        if lc.collection.name.startswith("IfcProject/") and not lc.exclude:
            lc.exclude = True
            n += 1
    return n


_EXT_PROBLEMS: dict = {}
_EXT_LOADED: list = []


def _extensions():
    from . import extensions

    return extensions.for_app("blender")


def _extension_on(ext) -> bool:
    prefs = _prefs()
    return prefs is None or ext.id not in (prefs.extensions_off or "").split(",")


def load_extensions():
    """Register the switched-on extensions; one that fails is reported in Preferences, never fatal."""
    for ext in _extensions():
        if ext.id in _EXT_LOADED or not _extension_on(ext):
            continue
        try:
            ext.module("blender").register()
            _EXT_LOADED.append(ext.id)
            _EXT_PROBLEMS.pop(ext.id, None)
        except Exception as e:
            _EXT_PROBLEMS[ext.id] = f"{type(e).__name__}: {e}"
            print(f"Ridge: extension {ext.name} couldn't load: {e}")


def extension_status():
    """For the Tools panel: (names loaded, names switched off, [(name, why it couldn't load)])."""
    loaded, off, problems = [], [], []
    for ext in _extensions():
        if ext.id in _EXT_PROBLEMS:
            problems.append((ext.name, _EXT_PROBLEMS[ext.id]))
        elif ext.id in _EXT_LOADED:
            loaded.append(ext.name)
        elif not _extension_on(ext):
            off.append(ext.name)
    return loaded, off, problems


def unload_extensions():
    for ext in _extensions():
        if ext.id in _EXT_LOADED:
            try:
                ext.module("blender").unregister()
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "__init__.unload_extensions")
            _EXT_LOADED.remove(ext.id)


class RIDGE_OT_toggle_extension(bpy.types.Operator):
    """Switch a Ridge extension on or off"""

    bl_idname = "ridge.toggle_extension"
    bl_label = "Switch extension"
    ident: bpy.props.StringProperty()

    def execute(self, ctx):
        prefs = _prefs()
        off = [x for x in (prefs.extensions_off or "").split(",") if x]
        if self.ident in off:
            off.remove(self.ident)
        else:
            off.append(self.ident)
        prefs.extensions_off = ",".join(off)
        unload_extensions()
        load_extensions()
        return {"FINISHED"}


@persistent
def _on_save_pre(*_):
    """0.33.1: with Advanced › Plant models › Keep them in Ridge Files on, a model new or changed since the
    last save is moved there before the .blend is written (the rest of the work is in _on_save_post)."""
    try:  # (0.105.37: the project's path from this .blend, for another computer)
        from . import session as _session

        _session.remember_from_blend()
    except Exception as e:
        ridge_log.caught(e, "keeping the project's path from this Blender file")
    try:  # (0.105.39: what this .blend reads from the project's folder, kept by its path from the .blend)
        from . import shared_paths
        from .session import SESSION as _SESSION

        shared_paths.kept_relative(_SESSION)
        shared_paths.kept_with_models(_SESSION)  # (0.105.52: a library's own pictures go with the .blend)
    except Exception as e:
        ridge_log.caught(e, "keeping this Blender file's pictures by their path from it")
    try:  # (0.43: the point clouds' points are not written into the .blend; back in _on_save_post)
        from . import cloud_save

        cloud_save.before_save()
    except Exception as e:
        ridge_log.caught(e, "leaving the point clouds out of the .blend")
    try:  # 0.35: each list's picked row is kept with the .blend
        from . import lists

        lists.remember_selection()
    except Exception as e:  # never in the way of saving; said
        ridge_log.caught(e, "keeping the lists' picked rows with the file")
    try:
        scene = bpy.context.scene
        if not getattr(scene, "ridge_models_offload", False):
            return
        from . import model_share
        from .session import SESSION

        # (0.105.53: on by default, so also asked of a project whose IFC has no folder yet: nothing to do there)
        if (
            SESSION.project is not None
            and model_share.models_folder(SESSION) is not None
            and any(
                m.library is None
                for k in model_share.keys()
                for m in [bpy.data.meshes.get(model_share._head() + k)]
                if m
            )
        ):
            model_share.offload(SESSION, True)
    except Exception as e:  # never in the way of saving; said
        ridge_log.caught(e, "keeping the plant models in Ridge Files")


@persistent
def _on_save_post(*_):
    """Saving the .blend also saves the IFC (unless turned off in preferences).

    RDG report (0.6.7): Blender's Save didn't save the IFC. In Bonsai mode the save ran inside
    Blender's save handler, where Bonsai's own save can't run, and every problem was only printed
    to the system console. Now the IFC is saved just after the .blend, from Blender's main loop
    (the same Save as Ridge's button: refresh, merge if another app saved), and the result, good
    or bad, is shown in the Ridge panel and the status bar."""
    try:
        from . import cloud_save

        cloud_save.after_save()
    except Exception as e:
        ridge_log.caught(e, "putting the point clouds' points back after the save")
    from .session import SESSION

    prefs = _prefs()
    if _RESAVING[0] or SESSION.project is None or (prefs is not None and not prefs.save_ifc_with_blend):
        return
    if not (SESSION.ifc_dirty or SESSION.view_dirty or any(SESSION.pending_edits().values())):
        return
    if bpy.app.background:  # scripts and tests: no main loop to wait for
        save_ifc_with_blend()
    else:
        bpy.app.timers.register(save_ifc_with_blend, first_interval=0.05)


_RESAVING = [False]  # the .blend being written a second time, after the IFC (no IFC save from that one)


def _save_blend_again():
    """Saving the IFC redraws Ridge's objects, which marks the .blend changed just after Blender
    wrote it (Fen 261204: a native save should fully save both files). So it is written once
    more, when it has a file and a window (not in scripts: no second save inside a save)."""
    if bpy.app.background or not bpy.data.filepath or not bpy.data.is_dirty:
        return False
    _RESAVING[0] = True
    try:
        bpy.ops.wm.save_mainfile()
    finally:
        _RESAVING[0] = False
    return True


def save_ifc_with_blend():
    """Save the IFC now (after the .blend was saved); say how it went. Returns None (a timer)."""
    from .ops import _remember_result
    from .session import SESSION

    if SESSION.project is None:
        return None
    try:
        wm = bpy.context.window_manager
        win = wm.windows[0] if wm is not None and len(wm.windows) else None
        if win is not None:
            with bpy.context.temp_override(window=win, screen=win.screen):
                r = SESSION.save()
        else:
            r = SESSION.save()
        SESSION.view_dirty = False
        try:
            _save_blend_again()
        except Exception as e:  # never silently; the IFC is saved either way
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "saving the Blender file again after the IFC")
        msg = "Blender file and IFC saved" + (" (merged with changes on disk)" if r == "merged" else "")
        msg += SESSION.eject_note
        _remember_result("INFO", msg)
        _status(msg)
    except Exception as e:
        from .ridge_core.merge import MergeConflict

        why = (
            "the IFC was changed by another app in a way that can't be merged automatically: "
            "use Ridge › Save to resolve it"
            if isinstance(e, MergeConflict)
            else str(e)
        )
        msg = f"The Blender file was saved, but the IFC wasn't: {why}"
        _remember_result("ERROR", msg)
        _status(msg)
        _popup(msg)
    return None


def _status(msg):
    for win in getattr(bpy.context.window_manager, "windows", []):
        try:
            win.workspace.status_text_set(None)
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "__init__._status")
    print(f"Ridge: {msg}")


def _popup(msg):
    wm = bpy.context.window_manager
    if wm is None or bpy.app.background or not len(wm.windows):
        return
    try:
        wm.popup_menu(lambda self, ctx: self.layout.label(text=msg), title="Ridge", icon="ERROR")
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "__init__._popup")


@persistent
def _on_depsgraph(scene, depsgraph):
    from . import ui, view
    from .session import KIND, SESSION

    ui.changed()  # (something in the scene changed: the panels look again)
    if SESSION.project is None or SESSION._snapping or SESSION.busy:
        return  # (while a Refresh runs in the background, the IFC is left to it)
    if undo.just_now():
        return  # (0.53: Blender's Undo has just put the scene back; nothing of it is touched: undo.settle)
    moved = []
    from . import plant_looks

    if plant_looks.turned_by_ridge():
        # Ridge just turned Billboards to the eye (hundreds of "moved" objects that didn't move):
        # only what the user has selected can also have been moved by hand (0.25)
        for obj in getattr(bpy.context, "selected_objects", None) or []:
            if view.follows_ground(obj):
                moved.append(obj)
    else:
        for upd in depsgraph.updates:
            if upd.is_updated_transform and isinstance(upd.id, bpy.types.Object):
                obj = upd.id.original  # (the object itself, not looked up by name: 0.23.2)
                if view.follows_ground(obj):
                    moved.append(obj)
    if moved:
        try:
            SESSION.snap_to_ground(moved)
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "__init__._on_depsgraph")
    if SESSION.sections.section_cutting:  # (0.26: the cut follows its section line as it is moved)
        from . import section_view

        section_view.follow(SESSION, depsgraph)
    # a Planting Area's boundary reshaped (Fen 261130): taken when you leave Edit Mode
    if bpy.context.mode == "OBJECT":
        for upd in depsgraph.updates:
            if isinstance(upd.id, bpy.types.Object) and upd.is_updated_geometry:
                obj = upd.id.original
                if obj is not None and obj.get(KIND) == "planting_area_outline":
                    _outlines_soon()
                    break
    # RDG request (0.8.8): the rail preview follows an Area or a Linear as it is reshaped
    if SESSION.rails.rail_preview_on and SESSION.rails.rail_preview_pick and not bpy.app.background:
        for upd in depsgraph.updates:  # (never the preview's own object: that would never stop)
            if isinstance(upd.id, bpy.types.Object) and (upd.is_updated_geometry or upd.is_updated_transform):
                obj = bpy.data.objects.get(upd.id.name)
                if obj is not None and obj.get(KIND) in ("areas", "linears", "targets"):
                    _preview_soon()
                    break


_OUTLINES_PENDING = [False]


def _outlines_soon():
    """Take reshaped Planting Area outlines a moment after the change, and redraw their plants."""
    if _OUTLINES_PENDING[0]:
        return
    _OUTLINES_PENDING[0] = True

    def run():
        from . import lists, planting_view
        from .session import SESSION

        _OUTLINES_PENDING[0] = False
        try:
            if SESSION.project is not None and planting_view.take_outline_edits(SESSION):
                if SESSION.plants.plants_changed():
                    SESSION.build_view()
                lists.sync()
        except Exception as e:
            ridge_log.caught(e, "taking a Planting Area's outline")
        return None

    bpy.app.timers.register(run, first_interval=0.3)


_PREVIEW_PENDING = [False]


def _preview_soon():
    """Redraw the rail preview half a second after the last change (not on every mouse move)."""
    if _PREVIEW_PENDING[0]:
        return
    _PREVIEW_PENDING[0] = True

    def run():
        _PREVIEW_PENDING[0] = False
        preview_now()
        return None

    bpy.app.timers.register(run, first_interval=0.5)


def _lines_sig(lines) -> tuple:
    import numpy as np

    return tuple(sorted((g, np.round(np.asarray(v, float), 3).tobytes()) for g, v in (lines or {}).items()))


def preview_now() -> bool:
    """Redraw the rail preview if what it shows changed (its operations' lines and settings, the
    mode). Fen (0.8.8): in Bonsai, Blender kept pinwheeling after opening: every update Bonsai made
    to an Area's object redrew the whole preview (seconds), which made more updates. Returns
    whether it was redrawn."""
    from .session import SESSION

    if SESSION.project is None or SESSION.busy:
        return False
    try:
        edited = SESSION.edited_lines()  # (0.44: the stations follow a line being edited too, preview on or off)
        moved = _lines_sig(edited) != _lines_sig(SESSION.alignments.pending_lines)
        SESSION.alignments.pending_lines = edited
        if not SESSION.rails.rail_preview_on:
            if moved:
                SESSION.build_stations()
            return moved
        key = SESSION.rails.rail_preview_key(edited=edited)
        if key == getattr(SESSION, "_rail_drawn_key", None) and not moved:
            return False
        SESSION.build_rail_preview(edited=edited)
        return True
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "rail preview while editing")
        return False


@bpy.app.handlers.persistent
def _lod_for_render(scene, *_a):
    """A render sees the plants from its camera (Fen 261203): by their distance from it, the
    Billboards turned to it, and the full Complex models where the viewport shows lighter ones."""
    from . import plant_looks
    from .session import SESSION

    try:
        plant_looks.for_render(SESSION, scene, True)
    except Exception as e:  # never stopping the render
        ridge_log.caught(e, "the plants for the render")


@bpy.app.handlers.persistent
def _lod_after_render(scene, *_a):
    from . import plant_looks
    from .session import SESSION

    try:
        plant_looks.for_render(SESSION, scene, False)  # (back to the view's)
    except Exception as e:
        ridge_log.caught(e, "the plants after the render")


def _disk_loop():
    """Every few seconds: whether the IFC was saved elsewhere (0.61.0, Fen 261214, as QGIS's warning bar); the bar
    redrawn when that changes. Cheap: the file is only read when its time or size moved."""
    from . import ui
    from .session import SESSION

    try:
        now = bool(SESSION.project is not None and not SESSION.busy and SESSION.together.disk_changed())
        if now != ui.DISK_CHANGED[0]:
            ui.DISK_CHANGED[0] = now
            ui.changed()
            for win in bpy.context.window_manager.windows:
                for area in win.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()
    except Exception as e:  # never stop the loop
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "looking whether the file changed on disk")
    return 3.0


def _team_loop():
    """Every minute or so: still here, and what the others did; the panels redrawn when it changed."""
    from .ridge_core import team
    from .session import SESSION

    try:
        if SESSION.project is not None and not SESSION.busy and SESSION.together.team_tick():
            from . import ui

            ui.changed()
            for win in bpy.context.window_manager.windows:
                for area in win.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()
    except Exception as e:  # never stop the loop
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "looking at who else has the project open")
    return team.BEAT_S


def register():
    from . import ops, ui

    bpy.utils.register_class(RidgePreferences)
    bpy.utils.register_class(RIDGE_OT_toggle_extension)
    ui.watch(ops.CLASSES)
    ui.watch(ui.CLASSES)  # (panels: slow drawing noted)
    # 0.53: every operator of Ridge's marks a step for Undo when it finishes (ridge_blender/undo.py). Before any
    # is registered: Blender takes a class's functions as they are then.
    import importlib
    import pkgutil

    for mod in pkgutil.iter_modules(__path__):
        if not mod.ispkg and mod.name not in ("ridge_core",):
            try:
                importlib.import_module(f"{__name__}.{mod.name}")
            except Exception as e:  # never silently; that module's operators then mark no step
                from .ridge_core import log as ridge_log

                ridge_log.caught(e, f"loading {mod.name} to join its operators to Undo")
    undo.watch()
    bpy.types.Scene.ridge_undo_on = bpy.props.BoolProperty(
        name="Ridge joins Blender's Undo",
        # (off until it has been pressed in a real window on a real project: Fen's Blender stopped at a Ctrl+Z on
        # 0.52, inside Blender's own rebuild of the scene, which no test without a window has reproduced)
        default=False,
        description="Ctrl+Z steps Ridge's file back together with the scene, one step at a time (0.53). Off: Undo "
        "steps back only what is in Blender, and Ridge's file stays as it is",
    )
    for cls in ops.CLASSES + ui.CLASSES + undo.CLASSES:
        bpy.utils.register_class(cls)
    from . import lists, props
    from .session import on_state_prop, state_items

    lists.register()
    from . import entourage, labels

    entourage.register()
    labels.register()
    from . import hud_view

    hud_view.register()  # the HUD (0.16)
    from . import station_hover

    station_hover.register()  # a station's label on hover, its settings on a click (0.43)
    from . import ridge_menu

    ridge_menu.register()  # the Ridge menu in the top bar, on the right-click menu, the tabs' pie (0.43)
    from . import draw_tool

    draw_tool.register()  # drawing with dimensions (0.17)
    load_extensions()

    bpy.types.Scene.ridge_state = bpy.props.EnumProperty(
        name="Iteration",
        items=state_items,
        update=undo.marks(on_state_prop),
        description="Iteration shown in the Ridge tree",
    )
    props.register()
    from . import switches

    switches.register()  # each section's own switch (0.34)
    from . import linestyle, section_view

    section_view.register_arrow()  # (0.33: the way a selected section faces, drawn by the app)
    if not bpy.app.timers.is_registered(linestyle.zoom_timer):  # lines wider as the view zooms out (0.33)
        bpy.app.timers.register(linestyle.zoom_timer, first_interval=1.0, persistent=True)
    if not bpy.app.timers.is_registered(_team_loop):  # who else has it open (0.21, Fen 261202)
        bpy.app.timers.register(_team_loop, first_interval=5.0, persistent=True)
    if not bpy.app.timers.is_registered(_disk_loop):  # saved elsewhere (0.61.0)
        bpy.app.timers.register(_disk_loop, first_interval=3.0, persistent=True)
    bpy.app.handlers.load_pre.append(_on_load_pre)
    bpy.app.handlers.load_post.append(_on_load_post)
    if not bpy.app.background:
        bpy.app.timers.register(_auto_attach, first_interval=2.0, persistent=True)
    bpy.app.handlers.save_pre.append(_on_save_pre)
    bpy.app.handlers.save_post.append(_on_save_post)
    bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph)
    bpy.app.handlers.undo_post.append(undo.after)  # 0.50: Ridge follows Undo and Redo; 0.53: its file too
    bpy.app.handlers.redo_post.append(undo.after)
    bpy.app.handlers.render_pre.append(_lod_for_render)  # plants by distance: from the camera (0.22)
    bpy.app.handlers.render_post.append(_lod_after_render)
    kc = bpy.context.window_manager.keyconfigs.addon if bpy.context.window_manager else None
    if kc:
        for _what, idname, text, menu in ridge_keys():
            name = KEYMAP_OF.get(idname, "3D View")
            km = kc.keymaps.new(name=name, space_type=SPACE_OF.get(name, "VIEW_3D"))
            key, mods = blender_key(text)
            kmi = km.keymap_items.new(idname, key, "PRESS", **mods)
            if menu:
                kmi.properties.name = menu
            _keymaps.append((km, kmi))


def unregister():
    from . import ops, ui
    from .session import SESSION

    for km, kmi in _keymaps:
        km.keymap_items.remove(kmi)
    _keymaps.clear()
    from . import entourage, labels, xsection_preview

    labels.unregister()
    xsection_preview.unregister()
    try:
        from . import switches

        switches.unregister()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "unregistering the sections' switches")
    from . import hud_view, station_hover

    try:
        from . import ridge_menu

        ridge_menu.unregister()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "unregistering the Ridge menu")
    try:
        station_hover.unregister()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "unregistering the station watcher")
    try:
        hud_view.unregister()
        from . import readout_view

        readout_view.unregister()
        from . import draw_tool

        draw_tool.unregister()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "__init__.unregister hud")
    try:
        entourage.unregister()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "__init__.unregister")
    unload_extensions()
    if bpy.app.timers.is_registered(_team_loop):
        bpy.app.timers.unregister(_team_loop)
    if bpy.app.timers.is_registered(_disk_loop):
        bpy.app.timers.unregister(_disk_loop)
    from . import linestyle, section_view

    section_view.unregister_arrow()
    if bpy.app.timers.is_registered(linestyle.zoom_timer):
        bpy.app.timers.unregister(linestyle.zoom_timer)
    for h, lst in (
        (_on_load_pre, bpy.app.handlers.load_pre),
        (_on_load_post, bpy.app.handlers.load_post),
        (_on_save_pre, bpy.app.handlers.save_pre),
        (_on_save_post, bpy.app.handlers.save_post),
        (_on_depsgraph, bpy.app.handlers.depsgraph_update_post),
        (undo.after, bpy.app.handlers.undo_post),
        (undo.after, bpy.app.handlers.redo_post),
        (_lod_for_render, bpy.app.handlers.render_pre),
        (_lod_after_render, bpy.app.handlers.render_post),
    ):
        if h in lst:
            lst.remove(h)
    try:
        SESSION.close()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "__init__.unregister")
    if hasattr(bpy.types.Scene, "ridge_undo_on"):
        del bpy.types.Scene.ridge_undo_on
    for cls in reversed(ops.CLASSES + ui.CLASSES + undo.CLASSES):
        bpy.utils.unregister_class(cls)
    bpy.utils.unregister_class(RIDGE_OT_toggle_extension)
    bpy.utils.unregister_class(RidgePreferences)
    if bpy.app.timers.is_registered(_auto_attach):
        bpy.app.timers.unregister(_auto_attach)
    if hasattr(bpy.types.Scene, "ridge_state"):
        del bpy.types.Scene.ridge_state
    from . import lists, props

    props.unregister()
    lists.unregister()
