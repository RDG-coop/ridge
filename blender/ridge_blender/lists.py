"""The shared list-and-options layout (ridge_core.panel) in Blender.

Each list (terrain operations, point clouds, objects, context) is a Blender UIList over a
collection on the window manager, refilled from Ridge Core after every view rebuild.
Above it: + (add), ▲ ▼ (move), − (remove); Blender's own grip at its bottom edge makes it
taller and a scroll bar appears when it is long. The selected item's options are drawn
below from the same field descriptions QGIS uses (ridge_core.panel.FIELDS), as
properties generated from them.
"""

from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from . import undo
from .ridge_core import log as ridge_log
from .ridge_core import panel as ridge_panel
from .ridge_core.pset_cache import cached_pset
from .session import SESSION

LISTS = (
    "operations",
    "stations",
    "vertices",  # a Linear's vertices (0.33.4, Fen 261207)
    "hardscape_stations",  # a Linear hardscape's own (0.18)
    "inside_list",  # 0.68.0 (Fen 261215): an Area's spots and break lines
    "sides_list",  # 0.80.0 (Fen 261216): a design's on its sides (TIN Outside Area, TIN On Sides)
    "area_mix",  # a Planting Area's plants (0.18.6, Fen 261130)
    "forest_mix",  # a Forest's species and shares (0.102.0, Fen 261220)
    "habitat",  # 0.47: Habitat Pattern (worked out on asking)
    "spots",  # 0.45 (Fen 261210): Labels › Spot elevations
    "dimensions",  # 0.105.36 (Fen 261223): Views › Dimensions
    "leaders",  # 0.105.36: Views › Leaders
    "linked_layers",  # 0.46 (Fen 261210): a linked architect's model's layers
    "phases",  # 0.45 (Fen 261210): General's Phases, one ticked
    "states",  # 0.45: the shown phase's Design states, one ticked
    "slope_breaks",  # Slope Analysis's classes (0.18.7, Fen 261201)
    "point_clouds",
    "hardscape",
    "objects",
    "context",
    "cad",  # linked CAD drawings (0.19, Fen 261201)
    "cad_layers",  # a drawing's own layers
    "cloud_hidden",  # (0.105.56) a point cloud's hidden areas
    "conflicts",  # Working Together (0.21, Fen 261202)
    "analyses",
    "sections",  # section lines (0.26)
    "plans",  # 0.71.0 (Fen 261215): Plans, the standard list (listkinds)
    "ponds",  # 0.95.0 (Fen 261218): Geo › Water, the standard list
    "wind_studies",  # 0.103.0 (Fen 261220): Geo › Wind, the standard list
    "seasons",  # 0.95.0 (Fen 261218): Bio › Seasons (snow), the standard list
    "textures",  # 0.95.0 (Fen 261218): Lib › Textures, the standard list
    "vehicles",  # 0.105.29 (Fen 261222): Lib › Vehicles, the standard list
    "draw_order",  # 0.105.26; 0.105.48 (Fen 261224): Interface › Draw order, the standard list
    "work_areas",  # 0.44 (Fen 261210): work areas, one used at a time
    "materials",  # 0.44 (Fen 261210): Lib › Materials
    "soils",  # soil units and test pits (0.27)
    "plants",
    "planting_areas",
    "assemblies",  # 0.26 (Fen 261204): named build-ups, the project's and the office library's
    "assembly_layers",  # 0.31 (Fen 261205): the edited assembly's layers, a list of their own
    "clearing",  # 0.31 (Fen 261205): areas cleared at a phase
    "buildings",  # 0.32 (Fen 261206): brought in from the point cloud plugin
    "xsections",  # 0.34 (Fen 261207): the project's cross-sections
    "xsection_pieces",  # 0.34: the selected cross-section's pieces, a list of their own
    "plant_species",  # 0.43 (Fen 261209): Lib › Plants, what each species is
)
# Option forms with no list of their own (0.18.6): the Plant library (the plant picked in the
# plants list) and the plant defaults (the type picked in its Defaults for)
FORMS = (
    "plant_library",
    "plant_defaults",
    "plant_filter",
    "office_library",  # (the last two: 0.23)
    "elevation_colours",
)  # (0.26)
# stations: of the
# Linear picked in Terrain Operations (Fen 261122: a list like the others, under its options)
_SYNCING = [False]


# ---------------------------------------------------------------------- providers


def items(key):
    from .ridge_core import panel

    p, sid = SESSION.project, SESSION.sid
    if p is None:
        return []
    if _kept(key) is not None:  # (0.71.0: the standard list)
        out = SESSION.kept_items(key)
        if _kept(key).eyes:  # (0.74.0: each row's eye, as the view has it)
            for it in out:
                it.shown = shown(key, it.id)
        return out
    if key == "operations":
        out = panel.operation_items(p, sid)
        for it in out:
            # a TIN: its collection's eye; an Area or a Linear: its spline (RDG request 0.8.7)
            if it.kind == "balance":  # a Balance try: no layers of its own (its result is the terrain)
                it.shown = None
                continue
            it.shown = _tin_shown(it.id) if it.kind == "TIN" else SESSION.line_shown(it.id)
        return out
    if key == "stations":
        guid = current("operations")
        el = p.model.by_guid(guid) if guid else None
        from .ridge_core import grading

        return (
            SESSION.alignments.station_items(guid) if el is not None and grading.kind_of(el) == grading.LINEAR else []
        )
    if key == "vertices":  # (0.33.4)
        return SESSION.alignments.vertex_items(current("operations"))
    if key == "point_clouds":
        out = panel.point_cloud_items(p, sid)
        for it in out:
            it.shown = shown(key, it.id)
        return out
    if key == "objects":
        return panel.object_items(p, sid)
    if key == "hardscape_stations":  # the picked hardscape's own stations (0.18, Fen 261125)
        guid = current("hardscape")
        return SESSION.hardscape.hardscape_station_items(guid) if guid else []
    if key == "inside_list":  # the picked Area's spots and break lines (0.68.0)
        guid = current("operations")
        return SESSION.area_inside_items(guid) if guid else []
    if key == "sides_list":  # (0.80.0) the picked design's on its sides
        guid = current("operations")
        return SESSION.area_inside_items(guid, "sides") if guid else []
    if key == "plant_species":  # 0.43: Lib › Plants
        return SESSION.plants.species_items()
    if key == "xsection_pieces":
        name = current("xsections")
        return SESSION.xsections.xsection_piece_items(name) if name else []
    if key == "assembly_layers":  # 0.31: the assembly being edited, its layers
        guid = current("assemblies")
        a = SESSION.assemblies
        return a.assembly_layer_items(guid) if guid and a.assembly_editing == guid else []
    if key == "area_mix":  # the picked Planting Area's plants (0.18.6)
        guid = current("planting_areas")
        return SESSION.planting.area_mix_items(guid) if guid else []
    if key == "forest_mix":  # the picked Forest's species (0.102.0)
        guid = current("plant_library")
        return SESSION.planting.forest_mix_items(guid) if guid else []
    if key == "planting_areas":  # 0.14
        from . import planting_view

        out = SESSION.planting.planting_area_items()
        for it in out:
            it.shown = planting_view.shown(it.id)
        return out
    if key == "hardscape":  # 0.12
        from . import hardscape_view, walls_view

        out = SESSION.hardscape.hardscape_items()
        for it in out:
            if it.kind == panel.WALL_ROW:  # a retaining wall (0.39): shown unless its eye was closed
                seen = walls_view.shown(it.id)
                it.shown = (not SESSION.item_hidden("hardscape", it.id)) if seen is None else seen
            else:
                it.shown = hardscape_view.shown(it.id)
        return out
    if key == "plants":
        if SESSION.plants.plant_browser.show == "selected":  # (Show: Selected: the view's selection now: 0.23)
            SESSION.plants.set_selected_plants(
                [o.get("ridge_guid") for o in bpy.context.selected_objects if o.get("ridge_guid")]
            )
        out = SESSION.plants.plant_items()
        for it in out:  # the eye (Fen 261125): a species' plants shown, as the IFC keeps it
            if it.kind == "plant":  # (a type's row and a plant's have none: 0.23)
                it.shown = shown(key, it.id)
        return out
    if key == "clearing":  # (0.31)
        return SESSION.clearings.clearing_items()
    if key == "linked_layers":  # (0.46) the picked building's, when it is a linked model
        guid = current("buildings")
        return SESSION.structures.linked_layer_items(guid) if guid and _is_linked(guid) else []
    if key == "phases":  # (0.45)
        return SESSION.phase_items()
    if key == "states":  # (0.45)
        return SESSION.state_items()
    if key == "work_areas":  # (0.44)
        return SESSION.workareas.work_area_items()
    if key == "assemblies":  # (0.26)
        return SESSION.assemblies.assembly_items()
    if key == "conflicts":  # (0.21)
        return SESSION.together.conflict_items()
    if key == "cad_layers":
        guid = _picked_drawing()
        return SESSION.cad.cad_layer_items(guid) if guid else []
    if key == "cloud_hidden":  # (0.105.56) the picked point cloud's hidden areas
        guid = current("point_clouds")
        return SESSION.plants.cloud_hidden_items(guid) if guid else []
    if key == "context":
        out = panel.context_items(p)
        for it in out:
            objs = _context_objects(it.id)
            it.shown = shown(key, it.id) if objs else None
            it.info = str(sum(len(o.data.splines) for o in objs if o.type == "CURVE"))  # features
        return out
    return []


def _object_for(guid, kind=None):
    from .view import tree_objects

    for o, _c in tree_objects():
        if o.get("ridge_guid") == guid and (kind is None or o.get("ridge_kind") == kind):
            return o
    return None


def _tin_layer_collection(guid):
    from .view import collection

    col = collection(f"tin:{guid}")

    def find(lc):
        if lc.collection == col:
            return lc
        for c in lc.children:
            r = find(c)
            if r is not None:
                return r
        return None

    return find(bpy.context.view_layer.layer_collection) if col is not None else None


def _tin_shown(guid):
    lc = _tin_layer_collection(guid)
    return lc is None or not lc.hide_viewport


def _hidden(obj) -> bool:
    """Whether an object is not showing in the viewport: its own eye is off, or the eye (or the
    tick) of a collection it is in. RDG report (0.8.0): a point cloud hidden by switching its
    collection off in the outliner still showed as on in the Ridge panel, which read only the
    object's own eye."""
    try:
        return not obj.visible_get()
    except RuntimeError:  # not in the view layer
        return True


def _show_collections_of(obj) -> None:
    """Switch on the collections an object (or each of several) is in (and theirs), so that
    turning its eye on in the Ridge panel really shows it: the panel and the outliner must agree
    both ways. One walk of the collections for all of them, and a switch is only written when it
    is off (0.26: showing all the plants again walked the whole tree and switched every collection
    on again once a plant, 12 s of the main eye on Site B)."""
    objs = obj if isinstance(obj, (list, tuple, set)) else [obj]
    homes = {c for o in objs for c in o.users_collection}

    from . import switches

    def visit(lc) -> bool:
        holds = lc.collection in homes
        for child in lc.children:
            holds = visit(child) or holds
        if holds and switches.blocks(lc.collection):  # (a section switched off keeps its folder off: 0.34)
            return holds
        if holds:
            if lc.exclude:
                lc.exclude = False
            if lc.hide_viewport:
                lc.hide_viewport = False
            if lc.collection.hide_viewport:
                lc.collection.hide_viewport = False
        return holds

    if homes:
        visit(bpy.context.view_layer.layer_collection)


def shown(key, ident):
    """The eye, read live from the outliner's own eye (so the two always agree; RDG report
    0.6.7: context layers hidden in the outliner still showed as visible in the panel).
    Objects: the outliner eye (hide_get); collections: the layer collection's eye."""
    # a slope class, a pond (0.97.0), a study (0.103.0), a clearing (0.105.17)
    if key in ("slope_breaks", "ponds", "wind_studies", "clearing"):
        return not SESSION.item_hidden(key, ident)
    if key == "buildings":  # (0.33, Structures) kept in the IFC, so both apps agree
        from .ridge_core import structures

        return not structures.hidden(SESSION.project.model.by_guid(ident))
    if key == "cad":  # a linked drawing (0.19): its collection, as the IFC keeps it
        return not SESSION.item_hidden(key, ident)
    if key == "cad_layers":
        return _cad_layer_shown(ident)
    if key == "linked_layers":  # (0.46) kept in the IFC
        guid = current("buildings")
        rows = SESSION.structures.linked_layer_items(guid) if guid else None
        return any(it.id == ident and it.shown for it in rows) if rows is not None else True
    if key == "operations":
        from .ridge_core import grading

        if grading.kind_of(SESSION.project.model.by_guid(ident)) is not None:
            return SESSION.line_shown(ident)
        return _tin_shown(ident)
    if key == "point_clouds":
        obj = _object_for(ident, "pointcloud")
        return obj is not None and not _hidden(obj)
    if key == "context":
        objs = _context_objects(ident)
        return any(not _hidden(o) for o in objs) if objs else None
    if key == "analyses":
        from . import analysis_view
        from .ridge_core.analysis import AnalysisDefinition

        lc = analysis_view.layer_collection(AnalysisDefinition.get(SESSION.project, ident))
        return lc is None or not lc.hide_viewport
    if key in ("sections", "soils"):
        # its own eye only (0.34, Fen 261207): with Section Views (or Soils) switched off its folder is hidden, and
        # read as "hidden" here the redraw showed every line again ("in blender right now the line always shows")
        if key == "sections":
            from . import section_view

            obj = section_view.object_of(ident)
        else:
            obj = _soil_object(ident)
        if obj is None:
            return not SESSION.item_hidden(key, ident)
        try:
            return not obj.hide_get()
        except RuntimeError:  # not in the view layer
            return not SESSION.item_hidden(key, ident)
    if key == "hardscape":
        from . import hardscape_view, walls_view

        seen = hardscape_view.shown(ident)
        return walls_view.shown(ident) if seen is None else seen  # (a retaining wall's row: 0.39)
    if key == "planting_areas":
        from . import planting_view

        return planting_view.shown(ident)
    if key == "plants":
        objs = _plants_of(ident)
        return any(not _hidden(o) for o in objs) if objs else not SESSION.item_hidden(key, ident)
    return None


EYES = ("operations", "point_clouds", "context", "cad", "analyses", "hardscape", "planting_areas", "plants",
        "slope_breaks", "cad_layers", "sections", "soils", "ponds", "wind_studies")  # fmt: skip

# Lists whose eyes have a record of their own in the IFC, which the view is drawn from: a drawing's layers are
# hidden on the drawing itself (cad.hidden_layers, what QGIS writes). 0.42 (Fen 261209: "when I save a blender
# file, it turns on all the CAD Context layers"): Blender also wrote each eye click to the general record, and
# after every rebuild switched on, in the IFC, every layer that record did not know
OWN_RECORD = ("cad_layers",)

# 0.39 (Fen 261207/261208: "the Blender list multi-select"): several rows of a list selected at once, as in
# QGIS: the eye, Run and the bin act on all of them. Blender's own list holds one row (the picked one) and
# does not tell an add-on whether Ctrl or Shift was down when a row was clicked, so each row has a dot of
# Ridge's own at its start: a click adds the row to the selection (or takes it out), Shift+click takes every
# row from the picked one to it. A plain click on a row's name picks that row alone, as before.
# 0.58.0 (Fen 261213: "If I make two sections, only one should be able to be selected at a time ... clicking the
# 'circle' ahead of each one ... should turn that one on, and only that one ... Work Area should work exactly the
# same"): in these lists the dot is which one is used, one at a time (the section cutting, the work area drawn)
ONE_AT_A_TIME = ridge_panel.ONE_AT_A_TIME
# 0.71.0: each standard list's switch (a list of listkinds whose dot is the one used): the scene's own setting
KEPT_SWITCH = {"work_areas": "ridge_work_area_on", "plans": "ridge_plans_on"}


def _clouds_again() -> None:
    """The point clouds drawn again after what they leave out changed (the clouds alone), and the list's options."""
    from . import switches

    SESSION.reload_point_clouds()
    apply_saved()
    switches.apply()  # (0.105.18: the sections' own switches have the last word, as after a whole redraw)
    sync_options("point_clouds")


def cloud_hide(ident, outline) -> str:
    """An area of the picked point cloud hidden (0.105.49): its points inside the outline (local) not drawn."""
    if not ident:
        raise ValueError("Pick a point cloud in its list first")
    said = SESSION.plants.hide_cloud_area(ident, outline)
    _clouds_again()
    return said


def cloud_hide_selected(ctx, ident) -> str:
    """The same, from the selected object's outline: a closed curve's first spline, or a mesh's hull."""
    import shapely

    obj = ctx.active_object
    if obj is None or obj.type not in ("CURVE", "MESH") or obj.get("ridge_kind") or obj.get("ridge_guid"):
        raise ValueError("Select a closed curve or a mesh of yours first: the points inside its outline are hidden")
    from . import view

    sc, world = SESSION.scale, view.world_of(obj)
    if obj.type == "CURVE":
        if not obj.data.splines:
            raise ValueError("The curve has no points")
        sp = obj.data.splines[0]
        pts = [world @ (q.co.xyz if hasattr(q.co, "xyz") else q.co) for q in
               (sp.points if len(sp.points) else sp.bezier_points)]  # fmt: skip
        if len(pts) < 3:
            raise ValueError("The curve has fewer than three points")
        outline = shapely.Polygon([(v.x / sc, v.y / sc) for v in pts])
    else:
        outline = shapely.MultiPoint(
            [((world @ v.co).x / sc, (world @ v.co).y / sc) for v in obj.data.vertices]
        ).convex_hull
    return cloud_hide(ident, outline)


def cloud_show(ident, every: bool) -> str:
    said = SESSION.plants.show_cloud_areas(ident, every=every)
    _clouds_again()
    return said


def cloud_hidden_remove(ident) -> str:
    """One hidden area shown again (0.105.56: its row's bin)."""
    from . import cloud_hide_view

    said = SESSION.plants.remove_cloud_hidden(ident)
    cloud_hide_view.take_away()  # (the rows' numbers have changed: their outlines are made again by Edit)
    _clouds_again()
    return said


def _cloud_hidden_outline(ident):
    from . import cloud_hide_view

    return cloud_hide_view.outline_object(SESSION, ident)


def _kept(key):
    """The standard list of this key (listkinds), or None: one not moved there yet (0.71.0)."""
    from .ridge_core import listkinds

    return listkinds.get(key)


def _kept_changed(key) -> None:
    """A standard list's row changed: the view and the list as they are now."""
    from . import stage

    stage.update(SESSION)
    if key == "ponds":  # (0.95.0) the water as worked out last
        from . import water_view

        try:
            water_view.build(SESSION)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the water")
    if key == "wind_studies":  # (0.103.0) the studies' heat maps
        from . import wind_view

        try:
            wind_view.build(SESSION)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the wind")
    if key == "seasons":  # (0.95.0) the snow on the season's day, the terrain's look by the season
        from . import display, snow_view

        try:
            display.apply_terrain_material_all(recut=False)
            snow_view.build(SESSION)
            from . import plant_looks

            plant_looks.apply_life(SESSION)  # (0.99.0: the plants' snow with it)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the snow")
    bpy.app.timers.register(lambda: sync_list(key) and None, first_interval=0.0)  # (the other rows' dots)
    sync_options(key)


class _KeptApp:
    """(0.74.0) What a standard list does in Blender beyond the standard: its exceptions only. The default is the
    standard: the session's kept_* and the view drawn again."""

    own_actions: tuple = ()  # (0.105.11) its buttons that are Blender's own (ridge.list_action handles them itself)

    def owns(self, action) -> bool:
        return action in self.own_actions

    def before_remove(self, key, ident) -> None:
        """(0.105.12) What must go while the row is still there (an analysis's collection)."""

    def in_use(self, key, ident) -> bool:
        sw = KEPT_SWITCH.get(key)
        on = bool(getattr(bpy.context.scene, sw, False)) if sw else True
        return on and SESSION.project is not None and SESSION.kept_used(key) == ident

    def use(self, key, ident) -> str:
        return _kept_use(key, ident)

    def set_option(self, key, ident, field, value) -> None:
        try:
            SESSION.kept_set_option(key, ident, field, value)
        except Exception as e:  # never silently
            _note(str(e))
            return
        _kept_changed(key)

    def after_rename(self, key, ident, name="") -> None:
        sync_list(key)
        if key == "ponds":  # (0.99.0: its outline named after it)
            from . import pond_view

            pond_view.renamed(SESSION)

    def after_remove(self, key, ident) -> None:
        from . import plan_view, stage, work_area

        plan_view.drop_gone(SESSION)  # (0.72.0: a plan's outline goes with it)
        from . import pond_view

        pond_view.drop_gone(SESSION)  # (0.99.0: a pond's likewise)
        work_area.drop_gone(SESSION)  # (0.79.0: a work area's too)
        from . import cloud_hide_view

        cloud_hide_view.drop_gone(SESSION)  # (0.105.56: a point cloud's hidden areas' too)
        stage.update(SESSION)


class _SectionsApp(_KeptApp):
    """Sections in Blender: its line is an object of its own, the dot cuts the view at it, its camera."""

    def in_use(self, key, ident) -> bool:
        return (
            bool(getattr(bpy.context.scene, "ridge_sections_on", False)) and SESSION.sections.section_cutting == ident
        )

    def use(self, key, ident) -> str:
        from . import props, section_view

        props._SECTIONS_WERE.update(cutting=ident, camera="", project=str(SESSION.project.path))
        if not bpy.context.scene.ridge_sections_on:
            bpy.context.scene.ridge_sections_on = True  # (which cuts at it, and says so)
            return ""
        return section_view.cut(SESSION, ident)

    def set_option(self, key, ident, field, value) -> None:
        # (0.26) its facing or depth: its line's ticks, the cut and its camera follow
        from . import section_view

        section_view.take_edits(SESSION)  # (moved in the view since: kept, not put back)
        if field == "cut":  # 0.29 (Fen 261205): Cut in viewport and View section camera are switches
            if bool(value) != (SESSION.sections.section_cutting == ident):  # (cut() itself turns the cutting one off)
                said = section_view.cut(SESSION, ident if value else "")
                import time  # (what the switch did, in the panel's status line: 0.33.2)

                SESSION.last_result = ("WARNING" if said.startswith(("Nothing", "The model couldn't")) else "INFO",
                                       said, time.time())  # fmt: skip
                ridge_log.note(said)
        elif field == "exact":  # (0.30) really sliced, or the draft cut that follows at once
            SESSION.sections.section_exact = bool(value)
            section_view.apply_cut(SESSION)
            section_view._soil_wall(SESSION)
        elif field == "camera":
            if value:
                section_view.camera(SESSION, ident)
                SESSION.sections.section_camera = ident
            else:
                section_view.leave_camera(SESSION)
        else:
            SESSION.kept_set_option(key, ident, field, value)
            section_view.build(SESSION)
            if field in ("ghost", "ghost_opacity", "ghost_depth", "depth"):  # (0.96.0: the rest, faintly; its depth)
                from . import stage

                stage.update(SESSION)
        sync_options("sections")

    def after_rename(self, key, ident, name="") -> None:
        from . import section_view

        section_view.build(SESSION)

    def after_remove(self, key, ident) -> None:
        from . import section_view

        section_view.build(SESSION)


class _ClearingsApp(_KeptApp):
    """Clearings in Blender (the standard list 0.105.9): a change draws its plants and point clouds again; its + is
    ridge.add_clearing (an outline picked in the view)."""

    def set_option(self, key, ident, field, value) -> None:
        try:
            SESSION.kept_set_option(key, ident, field, value)
        except Exception as e:  # never silently
            _note(str(e))
            return
        _clearing_redraw()
        sync_list(key)
        select(key, SESSION.clearings.now(ident))  # (0.105.17: its copy in this design state, when one was made)
        sync_options(key)

    def after_rename(self, key, ident, name="") -> None:
        sync_list(key)

    def after_remove(self, key, ident) -> None:
        _clearing_redraw()  # (what it cleared is back)


class _MaterialsApp(_KeptApp):
    """Lib › Materials in Blender (the standard list 0.105.11): a look changed draws the hardscape in it again; its
    + is ridge.add_material (a copy of the one selected); A picture is Blender's file browser."""

    def set_option(self, key, ident, field, value) -> None:
        try:
            SESSION.kept_set_option(key, ident, field, value)
        except ValueError as e:  # never silently
            _note(str(e))
            return
        _materials_redraw()
        sync_options(key)

    def after_rename(self, key, ident, name="") -> None:
        sync_list(key)

    def after_remove(self, key, ident) -> None:
        _materials_redraw()


class _SoilsApp(_KeptApp):
    """Soils in Blender (the standard list 0.105.11): a test pit's horizons, water or rock changed, a rename or a
    removal: what is drawn from the soils follows; its + is ridge.add_test_pit (at the 3D cursor)."""

    def set_option(self, key, ident, field, value) -> None:
        SESSION.kept_set_option(key, ident, field, value)
        _soils_redraw()
        sync_options(key)

    def after_rename(self, key, ident, name="") -> None:
        _soils_redraw()

    def after_remove(self, key, ident) -> None:
        _soils_redraw()


class _BuildingsApp(_KeptApp):
    """Structures in Blender (the standard list 0.105.11): the phase that demolishes a building, a linked model
    moved or turned, a rename or a removal: the buildings drawn again; its + is its own menu."""

    own_actions = ("structure_add", "building_select", "building_make_ifc", "linked_centre",
                   "building_remove_part", "building_restore_parts")  # fmt: skip

    def set_option(self, key, ident, field, value) -> None:
        SESSION.kept_set_option(key, ident, field, value)
        _buildings_redraw()
        sync_options(key)
        sync_list(key)

    def after_rename(self, key, ident, name="") -> None:
        sync_list(key)
        _buildings_redraw()

    def after_remove(self, key, ident) -> None:
        _buildings_redraw()


class _AnalysesApp(_KeptApp):
    """Terrain Analysis in Blender (the standard list 0.105.12): its collection renamed and removed with it; the
    Area, Baseline and Box pulldowns read the view's selection; every button is Blender's own (_analysis_action)."""

    def owns(self, action) -> bool:
        return True

    def set_option(self, key, ident, field, value) -> None:
        from .ridge_core import panel

        if field in panel.FROM_CHOICES:  # the Area / Baseline / Box pulldowns (0.22, Fen 261203)
            _analysis_from(ident, field, value)
            return
        SESSION.kept_set_option(key, ident, field, value)

    def after_rename(self, key, ident, name="") -> None:
        from . import analysis_view
        from .ridge_core.analysis import AnalysisDefinition

        analysis_view.collection_for(AnalysisDefinition.get(SESSION.project, ident), create=False)

    def before_remove(self, key, ident) -> None:
        from . import analysis_view
        from .ridge_core.analysis import AnalysisDefinition

        analysis_view.remove_collection(AnalysisDefinition.get(SESSION.project, ident))

    def after_remove(self, key, ident) -> None:
        pass


class _SlopeBreaksApp(_KeptApp):
    """Slope Analysis's classes in Blender (the standard list 0.105.12): a break or color changed, a class added or
    removed: the terrain's material again, the row followed to its new place."""

    def set_option(self, key, ident, field, value) -> None:
        if field == "colour" and not isinstance(value, str):
            value = "#" + "".join(f"{round(max(0.0, min(1.0, float(c))) * 255):02x}" for c in list(value)[:3])
        _slope_changed(SESSION.kept_set_option(key, ident, field, value))
        sync_options(key)

    def after_remove(self, key, ident) -> None:
        _slope_changed(max(int(ident) - 1, 0))


class _CadApp(_KeptApp):
    """Linked CAD drawings in Blender (the standard list 0.105.12): a setting changed restyles only what it changes
    (with a context layer's and a drawing's layer's: `_drawing_option`); unlinking draws the view again; its
    buttons are Blender's own."""

    def owns(self, action) -> bool:
        return True

    def set_option(self, key, ident, field, value) -> None:
        _drawing_option(key, ident, field, value)

    def after_remove(self, key, ident) -> None:
        SESSION.build_view()


class _XSectionsApp(_KeptApp):
    """Lib › Cross-sections in Blender (the standard list 0.105.13): a change tells its pieces' list and the
    operations' pulldowns, and says to Refresh when something uses it; its + is ridge.add_xsection."""

    def set_option(self, key, ident, field, value) -> None:
        _xs_set(key, ident, field, value)

    def after_rename(self, key, ident, name="") -> None:
        _xs_changed(name or ident)

    def after_remove(self, key, ident) -> None:
        sync_list("xsection_pieces")
        sync_options("operations")


class _SpotsApp(_KeptApp):
    """Spot elevations in Blender (the standard list 0.105.10): a change works them out and draws them again; its +
    is its own menu (RIDGE_MT_add_spot)."""

    def set_option(self, key, ident, field, value) -> None:
        try:
            SESSION.kept_set_option(key, ident, field, value)
        except (ValueError, KeyError) as e:  # never silently
            from .ops import _remember_result

            _remember_result("ERROR", str(e))
        _spots_redraw()
        sync_options(key)

    def after_rename(self, key, ident, name="") -> None:
        sync_list(key)

    def after_remove(self, key, ident) -> None:
        _spots_redraw()


class _NotesApp(_KeptApp):
    """Dimensions and Leaders in Blender (0.105.36): a change works them out and draws them again; its + is its
    own menu; Place again and Make free are handled here (the first needs clicks in the view)."""

    own_actions = ("dimension_again", "leader_again", "note_free")

    def set_option(self, key, ident, field, value) -> None:
        try:
            SESSION.kept_set_option(key, ident, field, value)
        except (ValueError, KeyError) as e:  # never silently
            from .ops import _remember_result

            _remember_result("ERROR", str(e))
        _notes_redraw(key)
        sync_options(key)

    def after_rename(self, key, ident, name="") -> None:
        sync_list(key)

    def after_remove(self, key, ident) -> None:
        _notes_redraw(key)


class _HabitatApp(_KeptApp):
    """Habitat Pattern in Blender (the standard list 0.105.10): a setting works it out again and draws it."""

    def set_option(self, key, ident, field, value) -> None:
        try:
            SESSION.kept_set_option(key, ident, field, value)
        except Exception as e:  # never silently
            from .ops import _remember_result

            _remember_result("ERROR", str(e))
        _habitat_redraw()
        sync_list(key)
        sync_options(key)


KEPT_APPS = {"sections": _SectionsApp(), "clearing": _ClearingsApp(), "spots": _SpotsApp(),
             "dimensions": _NotesApp(), "leaders": _NotesApp(),
             "habitat": _HabitatApp(), "materials": _MaterialsApp(), "soils": _SoilsApp(),
             "buildings": _BuildingsApp(), "analyses": _AnalysesApp(),
             "slope_breaks": _SlopeBreaksApp(), "cad": _CadApp(),
             "xsections": _XSectionsApp()}  # fmt: skip


def _app(key) -> _KeptApp:
    return KEPT_APPS.get(key) or _KeptApp()


def _kept_use(key, ident) -> str:
    """A standard list's dot: this one used, and its switch on (which draws it); "" none."""
    SESSION.kept_use(key, ident)
    sw = KEPT_SWITCH.get(key)
    scene = bpy.context.scene
    if ident and sw and not getattr(scene, sw, False):
        setattr(scene, sw, True)  # (which draws it)
    _kept_changed(key)
    _note(SESSION.kept_used_said(key, bool(getattr(scene, sw, False)) if sw else True))
    return ""


# 0.70.0 (Fen 261215: "multiple line select in the list of inside area tins, always in lists multiselect"); 0.102.0
# (Fen 261220: "Shift and CTRL click should work in all lists throughout ridge in both software"): every list, as
# declared once in panel.SEVERAL (ARCHITECTURE §9.4); the dot beside each row in all but those whose dot says which
# one is used (ONE_AT_A_TIME: there Shift and Ctrl/Cmd pick several)
MULTI = tuple(k for k in LISTS if ridge_panel.picks_several(k))
DOTS = tuple(k for k in MULTI if k not in ONE_AT_A_TIME)
MORE: dict = {}  # list key -> the idents selected besides the picked row
_KEEP_MORE = [False]  # Ridge itself is moving the picked row (removing several): the selection stays
CLICK = {"shift": False, "toggle": False, "at": 0.0}  # the keys held at the last click (station_hover's watcher)
LAST: dict = {}  # list key -> the row picked before the one picked now
CLICK_FRESH = 0.6  # seconds: a row picked this soon after a click was picked by that click


def clicked_with(shift: bool, toggle: bool) -> None:
    """The mouse was pressed with these keys held (Shift; Ctrl, or Cmd on a Mac): what a row picked by that click
    does (0.102.0)."""
    import time

    CLICK.update(shift=bool(shift), toggle=bool(toggle), at=time.monotonic())


def _held():
    """(shift, toggle) of the click that picked a row just now, once; None for a plain one (or none)."""
    import time

    if time.monotonic() - CLICK["at"] > CLICK_FRESH or not (CLICK["shift"] or CLICK["toggle"]):
        return None
    got = (CLICK["shift"], CLICK["toggle"])
    CLICK.update(shift=False, toggle=False, at=0.0)
    return got


def several(key, before, ident, shift=False, toggle=False) -> list:
    """ident picked by a click with Shift (every row from the one picked before to it, added) or Ctrl/Cmd (it added;
    taken out when it was one of those selected, the one picked before staying picked): 0.102.0, Fen 261220. The
    rows selected after, as picked() gives them."""
    wm = bpy.context.window_manager
    rows = [r.ident for r in getattr(wm, f"ridge_list_{key}", None) or ()]
    more = set(MORE.get(key) or ()) & set(rows)
    if before not in rows or ident not in rows or before == ident:
        return picked(key)
    if shift:
        a, b = sorted((rows.index(before), rows.index(ident)))
        more |= set(rows[a : b + 1]) | {before}
    elif ident in more:  # (Ctrl/Cmd on one already selected: taken out, the one before picked again)
        more -= {ident, before}
        MORE[key] = more
        _set_index_quietly(key, rows.index(before))
        LAST[key] = before
        return picked(key)
    else:
        more.add(before)
    more.discard(ident)
    MORE[key] = more
    return picked(key)


def _set_index_quietly(key, k) -> None:
    wm = bpy.context.window_manager
    was = _SYNCING[0]
    _SYNCING[0] = True
    try:
        setattr(wm, f"ridge_list_{key}_index", k)
    finally:
        _SYNCING[0] = was


def in_use(key, ident) -> bool:
    """A row of a one-at-a-time list (0.58.0): the section cutting the view, the work area drawn."""
    if _kept(key) is not None:  # (0.71.0: the standard list; 0.74.0: its app's exceptions)
        return _app(key).in_use(key, ident)
    return False


def use(key, ident) -> str:
    """Its dot clicked (0.58.0): that one used, and only that one; its section's switch on. Returns what to say."""
    select(key, ident)
    if _kept(key) is not None:  # (0.71.0: the standard list; 0.74.0: its app's exceptions)
        return _app(key).use(key, ident)
    return ""


def picked(key) -> list:
    """The selected rows' idents, in the list's order: the picked row and those added to it."""
    wm = bpy.context.window_manager
    coll = getattr(wm, f"ridge_list_{key}", None) or ()
    more = MORE.get(key) or set()
    cur = current(key) if key in LISTS else None
    return [r.ident for r in coll if r.ident == cur or r.ident in more]


def together(key, ident) -> list:
    """What an eye or a Run tick on ident acts on: every selected row when it is one of several, else it."""
    sel = picked(key) if key in MULTI else []
    return sel if ident in sel and len(sel) > 1 else [ident]


def pick_more(key, ident, extend=False) -> list:
    """A row's dot clicked: the row added to the selection, or taken out of it; extend (Shift): every row
    from the picked one to it added. The picked row itself always stays selected. Returns the selection."""
    wm = bpy.context.window_manager
    rows = [r.ident for r in getattr(wm, f"ridge_list_{key}", None) or ()]
    if ident not in rows:
        return picked(key)
    more = MORE.setdefault(key, set())
    more &= set(rows)  # (rows gone since: forgotten)
    cur = current(key)
    if extend and cur in rows:
        a, b = sorted((rows.index(cur), rows.index(ident)))
        more.update(rows[a : b + 1])
    elif ident in more:
        more.discard(ident)
    elif ident != cur:
        more.add(ident)
    more.discard(cur)
    return picked(key)


def show_items(key, idents, on) -> None:
    """Several rows shown or hidden at once (the selection's eye): each remembered, the view built once."""
    from . import walls_view

    if key == "buildings":  # (0.102.0: kept in the IFC, each; the buildings drawn again once)
        for ident in idents:
            SESSION.structures.set_building_shown(ident, bool(on))
        _buildings_redraw()
        return
    for ident in idents:
        SESSION.set_item_hidden(key, ident, not on)
        set_shown(key, ident, on)
    if key == "hardscape" and any(not walls_view.objects_of(i) for i in idents):
        SESSION.build_view()


def _cad_layer_shown(layer) -> bool:
    from .ridge_core import cad

    guid = _picked_drawing()
    if not guid:
        return True
    return layer not in cad.hidden_layers(SESSION.project.model.by_guid(guid))


def _picked_drawing():
    """The drawing picked in the CAD list, if this project has it (a .blend remembers the row picked in
    another IFC, or a drawing since unlinked: Fen 261209, "Instance with GlobalId ... not found")."""
    guid = current("cad")
    if not guid or SESSION.project is None:
        return None
    try:
        SESSION.project.model.by_guid(guid)
    except RuntimeError:
        return None
    return guid


def _plants_of(ident) -> list:
    """The plant objects of a plant type (picked in the list) in the view."""
    by = None if _ONE_PASS is None else _ONE_PASS.get("plant objects by GlobalId")
    if by is None:
        by = {o.get("ridge_guid"): o for o in SESSION.plant_objects()}
        if _ONE_PASS is not None:  # (0.26: the main eye looked through every plant object once a species)
            _ONE_PASS["plant objects by GlobalId"] = by
    return [by[g] for g in SESSION.plants.plants_of_type(ident) if g in by]


def show_item(key, ident, on):
    """Show or hide one item and remember it in the IFC (both apps the same: 0.18)."""
    if key not in OWN_RECORD:
        SESSION.set_item_hidden(key, ident, not on)
    set_shown(key, ident, on)
    if key == "hardscape":  # (the terrain under it: cut while it shows, whole while it's hidden)
        from . import walls_view

        if not walls_view.objects_of(ident):  # (a retaining wall cuts nothing: only its solids hide)
            SESSION.build_view()


def _eye_idents(key) -> list:
    """Everything in a list that has an eye. The plants': every species, whether its row is in the list
    now or not (0.29: the list starts with only the types; its main eye still hides and shows them all)."""
    if key == "plants":
        return SESSION.plants.all_species_ids()
    return [it.id for it in _items_raw(key)]


def apply_saved():
    """Every item shown or hidden as the IFC keeps it (after each rebuild: Fen 261125, Blender kept
    switching the context layers back on)."""
    if SESSION.project is None:
        return
    hidden = SESSION.view_hidden()
    for key in EYES:
        if key in OWN_RECORD:
            continue
        try:
            for ident in _eye_idents(key):
                want = f"{key}:{ident}" not in hidden
                now = shown(key, ident)
                if now is not None and bool(now) != want:
                    set_shown(key, ident, want)
        except Exception as e:  # never silently
            ridge_log.caught(e, f"showing the {key} as the IFC keeps them")


def hardscape_preview():
    """The red outlines of hardscape changed and not yet refreshed (drawn by labels.py)."""
    try:
        sc, oh = SESSION.scale, SESSION.project.origin[2]
        got = SESSION.hardscape.hardscape_preview()
        SESSION.hardscape_preview_lines = [(pts + (0.0, 0.0, oh)) * sc for pts in got]
    except Exception as e:  # never silently
        ridge_log.caught(e, "the hardscape preview")
        SESSION.hardscape_preview_lines = []
    for w in bpy.context.window_manager.windows if bpy.context.window_manager else ():
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()


_ONE_PASS = None  # {list key: its rows} while one redraw asks for the same lists several times


class one_pass:
    """While this is open, each list's rows are worked out once (0.23.2, review 261204: a view
    rebuild asked for the plants' rows in apply_saved and again in sync, 2.5 s each on Site
    B). Nothing in the model may change inside it."""

    def __enter__(self):
        global _ONE_PASS
        self.outer, _ONE_PASS = _ONE_PASS, ({} if _ONE_PASS is None else _ONE_PASS)
        return self

    def __exit__(self, *exc):
        global _ONE_PASS
        _ONE_PASS = self.outer
        return False


def _items_raw(key):
    if _ONE_PASS is None:
        return items(key)
    if key not in _ONE_PASS:
        _ONE_PASS[key] = items(key)
    return _ONE_PASS[key]


def set_shown(key, ident, on):
    """The eye: show or hide an item (a TIN's collection, a point cloud, a context layer), with
    the same switch as the outliner's eye."""
    if key == "buildings":  # (0.33, Structures) kept in the IFC; drawn again
        SESSION.structures.set_building_shown(ident, bool(on))
        _buildings_redraw()
        return None
    if key == "wind_studies":  # (0.103.0) kept in the IFC; its heat map drawn or taken away
        from . import wind_view

        SESSION.set_item_hidden("wind_studies", ident, not on)
        wind_view.build(SESSION)
        return
    if key == "clearing":  # (0.105.17, Fen 261222: each clearing's eye) its outline, limits, banana, crowns, map
        SESSION.set_item_hidden("clearing", ident, not on)
        _clearing_redraw()
        return
    if key == "ponds":  # (0.97.0, Fen 261219: each pond's eye) kept in the IFC; the water drawn again
        from . import water_view

        SESSION.set_item_hidden("ponds", ident, not on)
        water_view.build(SESSION)
        return
    if key == "slope_breaks":  # (its colour, or the plain terrain: the material again)
        from . import display

        display.apply_terrain_material_all()
        return
    if key == "cad":  # (0.19) the drawing's collection
        from . import cad_view, view

        lc = cad_view.layer_collection(ident)
        if lc is not None:
            lc.hide_viewport = not on
        col = view.collection(f"cad:{ident}")
        if on and col is not None and not col.get("ridge_cad_key"):
            SESSION.restyle("cad")  # (left undrawn while hidden: drawn now on the terrain as it is)
        return
    if key == "linked_layers":  # (0.46) one of a linked model's layers: kept in the IFC, drawn again
        guid = current("buildings")
        if guid:
            SESSION.structures.set_linked_layer_shown(guid, ident, on)
            _buildings_redraw()
        return
    if key == "cad_layers":  # one of the drawing's layers: kept in the IFC, drawn again
        guid = _picked_drawing()
        if guid:
            SESSION.cad.set_cad_layer_shown(guid, ident, on)
            SESSION.restyle("cad")
        return
    if key == "operations":
        from .ridge_core import grading

        if grading.kind_of(SESSION.project.model.by_guid(ident)) is not None:
            # an Area or a Linear: its spline leaves (or rejoins) the object; a hidden one is never
            # taken for a deleted one (RDG request 0.8.7)
            SESSION.set_line_shown(ident, on)
            SESSION.build_grading_lines()
            return
        lc = _tin_layer_collection(ident)
        if lc is not None:
            lc.hide_viewport = not on
    elif key == "point_clouds":
        obj = _object_for(ident, "pointcloud")
        if obj is not None:
            obj.hide_viewport = False  # the older switch Ridge used: never leave it on
            if on:
                _show_collections_of(obj)
            obj.hide_set(not on)
        from . import display, view

        sub = view.collection(view.SUB + f"trees:{ident}")  # (0.33: its trees' points, one object each)
        if sub is not None:
            sub.hide_viewport = not on
    elif key == "context":
        for o in _context_objects(ident):
            o.hide_viewport = False
            if on:
                _show_collections_of(o)
            o.hide_set(not on)
    elif key == "analyses":
        from . import analysis_view
        from .ridge_core.analysis import AnalysisDefinition

        lc = analysis_view.layer_collection(AnalysisDefinition.get(SESSION.project, ident))
        if lc is not None:
            lc.hide_viewport = not on
    elif key == "sections":
        from . import section_view

        obj = section_view.object_of(ident)
        if obj is not None:
            if on and bool(
                getattr(bpy.context.scene, "ridge_sections_on", False)
            ):  # (not while Section Views is off)
                _show_collections_of(obj)
            obj.hide_set(not on)
    elif key == "soils":
        obj = _soil_object(ident)
        if obj is not None:
            if on and bool(getattr(bpy.context.scene, "ridge_soils_on", True)):  # (not while Soils is off)
                _show_collections_of(obj)
            obj.hide_set(not on)
    elif key == "hardscape":
        from . import hardscape_view, walls_view

        hardscape_view.set_shown(ident, on)
        walls_view.set_shown(ident, on)  # (a retaining wall's row: 0.39)
    elif key == "planting_areas":
        from . import planting_view

        planting_view.set_shown(ident, on)
    elif key == "plants":  # its plants (Fen 261125: the plants' table has an eye)
        objs = _plants_of(ident)
        if on:
            _show_collections_of(objs)
        for o in objs:
            if o.hide_viewport:
                o.hide_viewport = False
            o.hide_set(not on)


def _xs_changed(name, piece=None, what=""):
    """After a cross-section changed (0.34): the lists, the operations' dropdowns, and a word on Refresh."""
    sync_list("xsections")
    select("xsections", name)
    sync_list("xsection_pieces")
    if piece is not None:
        select("xsection_pieces", str(piece))
    sync_options("operations")
    if what:
        n = SESSION.xsections.xsection_users(name)
        _note(what + (": Refresh to regrade" if n else ""))


def _xs_set(key, ident, field, value):
    try:
        if key == "xsections":  # (0.105.13: the standard list; its name is the row's id)
            name = SESSION.kept_set_option(key, ident, field, value)
            _xs_changed(name, what=f"Cross-section “{name}” changed")
        else:
            name = current("xsections")
            k = SESSION.xsections.set_xsection_piece_option(name, ident, field, value)
            _xs_changed(name, k, "Piece changed")
    except Exception as e:
        _note(str(e))


def rename(key, ident, name):
    if _kept(key) is not None:  # (0.71.0: the standard list)
        try:
            done = SESSION.kept_rename(key, ident, name)
        except ValueError as e:  # (0.105.13: a name that can't be, said: a cross-section's already taken)
            _note(str(e))
            return
        if done:
            _app(key).after_rename(key, ident, name)
            _note(f"Renamed to “{name}”")
        return
    if key == "assemblies":  # (0.26)
        try:
            SESSION.assemblies.set_assembly_option(ident, "Name", name)
            _note(f"Renamed to “{name}”")
        except Exception as e:
            _note(str(e))
        sync_list("assemblies")
        return
    if key == "planting_areas" and SESSION.planting.rename_planting_area(ident, name):
        SESSION.build_view()
        _note(f"Renamed to “{name}”")
        return
    if key == "hardscape" and SESSION.hardscape.rename_hardscape(ident, name):
        SESSION.build_view()
        _note(f"Renamed to “{name}”")
        return
    if key == "operations" and SESSION.rename_operation(ident, name):
        SESSION.build_view()  # the TIN's collection takes the new name
        _note(f"Renamed to “{name}”")
    elif key == "phases" and SESSION.rename_phase(ident, name):  # (0.45)
        _phases_states_changed()
        _note(f"Renamed to “{name}”")
    elif key == "states" and SESSION.rename_state(ident, name):  # (0.45)
        _phases_states_changed()
        _note(f"Renamed to “{name}”")
    elif key == "work_areas" and SESSION.workareas.rename_work_area(ident, name):  # (0.44)
        sync_list("work_areas")


def _context_elements(layer):
    """The IFC elements of a context layer (one Blender object shows them all)."""

    return [
        el
        for el in SESSION.project.model.by_type("IfcAnnotation")
        if (cached_pset(el, "Ridge_Source") or {}).get("Layer") == layer
    ]


def _analysis_from(ident, field, value):
    """An analysis's Area, Baseline or Balance box from the selected curve or a context layer."""
    from . import analysis_view
    from .ops import _remember_result
    from .ridge_core import panel

    if not value:
        return
    what = {"area_from": "Area", "baseline_from": "Baseline"}.get(field, "Balance box")
    try:
        if value == panel.FROM_SELECTION:
            want = "baseline" if field == "baseline_from" else "area"
            g, why = analysis_view.selected_geometry(bpy.context, want)
            if g is None:
                raise ValueError(why)
            if field == "bal_box_from":
                SESSION.analyses.set_balance_box(ident, g)
            else:
                SESSION.analyses.set_analysis_geometry(ident, **{want: g})
            source = "the selection"
        else:
            SESSION.analyses.set_analysis_option(ident, field, value)
            source = value[len(panel.FROM_LAYER) :]
    except Exception as e:  # never silently
        _remember_result("ERROR", f"{what}: {e}")
    else:
        _remember_result("INFO", f"{what} set from {source}")
    sync()


def _analysis_action(op, ctx, ident):
    from . import analysis_view
    from .ops import _fail, _ok
    from .ridge_core.analysis import AnalysisError

    if op.action in ("set_area", "set_baseline"):
        want = "area" if op.action == "set_area" else "baseline"
        g, why = analysis_view.selected_geometry(ctx, want)
        if g is None:
            return _fail(op, why)
        SESSION.analyses.set_analysis_geometry(ident, **{want: g})
        sync()
        return _ok(op, f"{want.capitalize()} set: Run analysis")
    if op.action == "set_balance_box":  # (0.19.2) the selected closed curve
        g, why = analysis_view.selected_geometry(ctx, "area")
        if g is None:
            return _fail(op, why)
        SESSION.analyses.set_balance_box(ident, g)
        sync()
        return _ok(op, "Balance box set: Balance within box")
    if op.action == "balance_within":  # (0.19.3; 0.20.0: four tries, the first switched on)
        try:
            said = SESSION.analyses.balance_within_box(ident)
        except ValueError as e:  # (BalanceError: no box, nothing to balance …, in words)
            return _fail(op, e)
        sync()
        return _ok(op, " ".join(said)[:400])
    if op.action == "balance_preview":  # the four tries side by side (Fen 261202), in the browser
        try:
            page = SESSION.analyses.balance_preview(ident)
        except Exception as e:
            return _fail(op, e)
        if not bpy.app.background:
            bpy.ops.wm.url_open(url=page.as_uri())
        return _ok(op, f"The four tries: a PDF ({page.name})")
    if op.action == "run":
        try:
            res = SESSION.analyses.run_analysis(ident)
        except AnalysisError as e:
            sync()
            return _fail(op, e)
        solids = analysis_view.BandSolids(SESSION, res).build()
        sync()
        conv, unit = res.convert(SESSION.project)
        c, f, n = (conv(v) for v in res.sections.totals())
        return _ok(
            op,
            f"Analysis: {len(res.bands)} bands, {len(solids)} solids; "
            f"cut {c:,.1f}, fill {f:,.1f}, net {n:+,.1f} {unit}",
        )
    if op.action == "export":
        return bpy.ops.ridge.export_analysis("INVOKE_DEFAULT", ident=ident)
    if op.action == "preview":  # (Fen 261130: look first, nothing saved) in the browser
        try:
            files, page = SESSION.analyses.preview_analysis(ident)
        except Exception as e:
            return _fail(op, e)
        bpy.ops.wm.url_open(url=page.as_uri())
        n = sum(1 for f in files if str(f).endswith(".svg"))
        return _ok(op, f"Report preview: {n} pages in your browser, not saved (Export report… keeps it)")
    return {"FINISHED"}


def _planting_area_action(op, ctx, ident):
    """A Planting Area's buttons (0.14): a new seed, its status, and painting its grid."""
    from . import planting_view, view
    from .ops import _fail, _ok

    if op.action == "reseed":
        new = SESSION.planting.reseed_planting_area(ident)
        SESSION.build_view()
        select("planting_areas", new)
        return _ok(op, "A new scatter")
    if op.action.startswith("status_"):
        from .ridge_core import plants as ridge_plants

        status = next(s for s in ridge_plants.STATUSES if s.lower() == op.action[len("status_") :])
        SESSION.planting.set_planting_area_status(ident, status)
        SESSION.build_view()
        sync()
        return _ok(op, f"{status} from this phase on")
    if op.action == "paint":
        obj = planting_view.paint(SESSION, ident, view.collection("group:planting"))
        for o in ctx.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
        obj.vertex_groups.active_index = obj.vertex_groups[planting_view.VGROUP].index
        try:
            bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
        except RuntimeError as e:
            ridge_log.caught(e, "going into Weight Paint")
        return _ok(op, "Paint where the plants go (weight 1: all of them, 0: none), then Keep the paint")
    if op.action == "keep_paint":
        obj = next((o for o in planting_view.objects_of(ident) if o.get("ridge_kind") == planting_view.PAINT), None)
        if obj is None:
            return _fail(op, ValueError("Nothing painted yet: Paint first"))
        new = planting_view.keep_paint(SESSION, obj)
        SESSION.build_view()
        select("planting_areas", new)
        return _ok(op, "The paint is kept in the file; the plants follow it")
    return {"FINISHED"}


def _plant_action(op, ctx, ident):
    from .ops import _ok

    if op.action == "import_template":
        return bpy.ops.ridge.import_landfx("INVOKE_DEFAULT")
    if op.action == "export_landfx":  # 0.15
        return bpy.ops.ridge.export_landfx("INVOKE_DEFAULT")
    if op.action == "unlock":
        SESSION.library.unlock_plant(ident)
        sync()
        return _ok(op, "Unlocked: the next LandFX import sets these values")
    if op.action.startswith("clear:"):  # × takes a value set here back (0.23, Fen 261203)
        said = SESSION.plants.plant_action(ident, op.action)
        _plants_redraw()
        sync()
        return _ok(op, said or "Done")
    return {"FINISHED"}


def _office_action(op, ctx):
    """Planting › Office plant library's buttons (0.23): those that need a file or a folder open
    Blender's file browser (ridge.office_library_file)."""
    from .ops import _ok

    a = op.action
    if a in ("library_choose", "library_schedule", "library_landfx_tables", "library_export", "library_import",
             "symbols_choose"):  # fmt: skip
        return bpy.ops.ridge.office_library_file("INVOKE_DEFAULT", action=a)
    if a == "library_save":
        msg = SESSION.library.save_species_to_library()
    elif a == "library_take_newer":
        msg = SESSION.library.take_newer_library_values()
        _plants_redraw()
    elif a == "library_open":
        if SESSION.library.library_folder():
            bpy.ops.wm.path_open(filepath=SESSION.library.library_folder())
        return {"FINISHED"}
    else:
        return {"FINISHED"}
    sync()
    return _ok(op, msg)


def _table_items(self, ctx):
    from .ridge_core import plantlibrary

    return [(k, v, "") for k, v in plantlibrary.TABLE_LABELS.items()]


class RIDGE_OT_office_library_file(bpy.types.Operator):
    """The office plant library: its folder, a Plant Schedule or LandFX's tables in, a table out or in (.csv)"""

    bl_idname = "ridge.office_library_file"
    bl_label = "Office plant library"
    action: StringProperty(options={"HIDDEN"})
    which: bpy.props.EnumProperty(name="Table", items=_table_items)
    filepath: StringProperty(subtype="FILE_PATH")
    directory: StringProperty(subtype="DIR_PATH")
    filter_glob: StringProperty(default="*.csv;*.xls;*.xlsx", options={"HIDDEN"})

    def invoke(self, ctx, event):
        from .ridge_core import plantlibrary

        if self.action == "symbols_choose":  # (0.105.30: a QGIS style database)
            self.filter_glob = "*.db"
        if self.action == "library_export":
            self.filepath = plantlibrary.TABLES.get(self.which or "species", "Species.csv")
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def draw(self, ctx):
        if self.action in ("library_export", "library_import"):
            self.layout.prop(self, "which")

    def execute(self, ctx):
        from .ops import _fail, _ok

        folder_only = self.action in ("library_choose", "library_landfx_tables")
        path = (self.directory or "") if folder_only else self.filepath
        if not path:
            return {"CANCELLED"}
        try:
            if self.action == "library_choose":
                msg = SESSION.library.set_library_folder(path)
            elif self.action == "symbols_choose":
                msg = SESSION.library.set_symbols_file(path)
            elif self.action == "library_schedule":
                msg = SESSION.library.import_plant_schedule(path)
            elif self.action == "library_landfx_tables":
                msg = SESSION.library.import_library_landfx_tables(path)
            elif self.action == "library_export":
                msg = SESSION.library.export_library_table(self.which, path)
            else:
                msg = SESSION.library.import_library_table(self.which, path)
        except Exception as e:
            return _fail(self, f"The office plant library: {e}")
        _plants_redraw()
        sync()
        return _ok(self, msg)


class RIDGE_OT_import_landfx(bpy.types.Operator):
    """Plants from a LandFX plan (.dwg or .dxf: its plants, with their ids), or plant sizes from a Processed Template (.csv / .xls) or a folder holding LandFX's four exports"""  # noqa: E501

    bl_idname = "ridge.import_landfx"
    bl_label = "Plants from a LandFX plan, or plant sizes"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.csv;*.xls;*.xlsx;*.dwg;*.dxf", options={"HIDDEN"})

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        try:
            if self.filepath.lower().endswith((".dwg", ".dxf")):  # a LandFX planting plan (0.13; .dxf 0.18)
                msg = SESSION.plants.import_landfx_dwg(self.filepath)
            else:
                msg = SESSION.library.import_plant_template(self.filepath)
        except Exception as e:
            return _fail(self, f"The LandFX file couldn't be read: {e}")
        SESSION.build_view()
        return _ok(self, msg)


class RIDGE_OT_export_landfx(bpy.types.Operator):
    """Export the plants for LandFX: a DXF to Insert (or XREF) into the LandFX drawing, each plant as LandFX's block with its PLANT data, at its place now (Removed plants left out)"""  # noqa: E501

    bl_idname = "ridge.export_landfx"
    bl_label = "Export plants for LandFX"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.dxf", options={"HIDDEN"})

    def invoke(self, ctx, event):
        if not self.filepath:
            self.filepath = "plants for LandFX.dxf"
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        from .ops import _fail, _ok

        path = self.filepath if self.filepath.lower().endswith(".dxf") else self.filepath + ".dxf"
        try:
            return _ok(self, SESSION.plants.export_landfx_dxf(path))
        except Exception as e:
            return _fail(self, f"The plants couldn't be written: {e}")


def _context_objects(layer):
    from .view import tree_objects

    return [o for o, _c in tree_objects() if o.get("ridge_kind") == "context" and o.get("ridge_layer") == layer]


def set_on(key, ident, on):
    """The check: does the item run (operations); which work area is used (0.44: one at a time)."""
    if key == "operations":
        SESSION.set_operation_enabled(ident, on)
        _note("Switched " + ("on" if on else "off") + ": Refresh to rebuild the terrain")
    elif _kept(key) is not None and _kept(key).checks:  # (0.105.18: a row's own checkbox: a clearing's switch)
        try:
            _note(SESSION.kept_check(key, ident, on))
        except Exception as e:  # never silently
            _note(str(e))
        # (the rows are left as they are here: this is called from a row's own checkbox; nothing drawn changes)
    elif _kept(key) is not None:  # (0.71.0: the standard list)
        _kept_use(key, ident if on else "")
    elif key in ("phases", "states"):  # (0.45) its tick shows it, as the pulldown above the tabs does
        sc = bpy.context.scene
        if on:
            try:
                if key == "phases":
                    sc.ridge_phase = ident
                else:
                    sc.ridge_state = ident
            except Exception as e:  # never silently (an edit not yet Refreshed: switching is refused)
                _note(str(e))
        bpy.app.timers.register(lambda: _phases_states_changed() and None, first_interval=0.0)


def _phases_states_changed() -> None:
    """The Phases and Design states lists and the pulldowns above the tabs, read again (0.45)."""
    from . import props
    from .session import _sync_state_prop

    try:
        props.sync_phase_props()
        _sync_state_prop()
    except Exception as e:
        ridge_log.caught(e, "reading the phases and iterations again")
    sync_list("phases")
    sync_list("states")


def _habitat_redraw() -> None:
    """The habitat pattern's lines drawn again over the view (0.47)."""
    try:
        SESSION.build_habitat()
    except Exception as e:  # never silently
        ridge_log.caught(e, "drawing the habitat pattern")
    for area in getattr(bpy.context.screen, "areas", []) or []:
        if area.type == "VIEW_3D":
            area.tag_redraw()


def _spots_redraw() -> None:
    """The spot elevations worked out again and the views redrawn (0.45)."""
    SESSION.build_spots()
    sync_list("spots")
    for area in getattr(bpy.context.screen, "areas", []) or []:
        if area.type == "VIEW_3D":
            area.tag_redraw()


class RIDGE_OT_spot_at_cursor(bpy.types.Operator):
    """A spot elevation at the 3D cursor: it reads the hardscape or terrain there"""

    bl_idname = "ridge.spot_at_cursor"
    bl_label = "Spot elevation at the 3D cursor"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        c = ctx.scene.cursor.location
        sc = SESSION.scale
        guid = SESSION.spots.add_spot(xy=(c.x / sc, c.y / sc))
        _spots_redraw()
        select("spots", guid)
        _note("Spot elevation added: it follows the design (unsaved until you Save)")
        return {"FINISHED"}


class RIDGE_OT_spot_on_selected(bpy.types.Operator):
    """A spot elevation on the vertex or station selected in Terrain Operations: it follows that point"""

    bl_idname = "ridge.spot_on_selected"
    bl_label = "Spot elevation on the selected vertex or station"

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def execute(self, ctx):
        op = current("operations")
        at = current("vertices") or current("stations")
        if not op or not at:
            self.report({"WARNING"}, "Select a terrain operation's vertex or station first (Geo › Terrain "
                                     "Operations), then add the spot on it")  # fmt: skip
            return {"CANCELLED"}
        try:
            guid = SESSION.spots.add_spot(op=op, at=at)
        except ValueError as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}
        _spots_redraw()
        select("spots", guid)
        _note("Spot elevation added on it: it follows that point")
        return {"FINISHED"}


def click_in_view(ctx, region, event) -> bool:
    """Whether a click is on the 3D view itself: inside its window region and not on a panel lying over it.
    0.105.39 (Fen 261223: "if you place a spot elevation, and then go back to the NPanel and click the panel, it
    keeps placing Spot Elevations on the terrain behind the NPanel"): the sidebar, the toolbar and the header are
    drawn over the view (Blender's Region Overlap), so a click on them is inside the view's own rectangle too."""
    x, y = event.mouse_x, event.mouse_y
    if not (region.x <= x <= region.x + region.width and region.y <= y <= region.y + region.height):
        return False
    area = getattr(ctx, "area", None)
    for other in getattr(area, "regions", None) or ():
        if getattr(other, "type", "WINDOW") == "WINDOW" or other.width <= 1 or other.height <= 1:
            continue
        if other.x <= x <= other.x + other.width and other.y <= y <= other.y + other.height:
            return False
    return True


def _spot_ground(ctx, region, rv3d, mouse):
    """The point on the ground under the mouse (Blender units), as the drawing tool finds it."""
    from . import draw_tool

    return draw_tool._ground(ctx, region, rv3d, mouse)


class RIDGE_OT_spot_click(bpy.types.Operator):
    """Spot elevations where you click on the terrain: each reads the hardscape or terrain there. Keeps placing until Esc or a right click"""  # noqa: E501

    # 0.56 (Fen 261212: "the only two options to add a spot elevation label are on the 3D cursor or vertex/station.
    # Id love to have the option to just click on the terrain, like in QGIS")
    bl_idname = "ridge.spot_click"
    bl_label = "Spot elevations: click on the terrain"
    bl_options = {"REGISTER"}

    # 0.61.0 (Fen 261214): an Area's Add a spot: each click a spot inside that Area, this high above its base
    inside: StringProperty(default="", options={"SKIP_SAVE"})
    above: FloatProperty(default=0.0, options={"SKIP_SAVE"})
    where: StringProperty(default="inside", options={"SKIP_SAVE"})  # (0.80.0: or "sides")

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and not SESSION.busy

    def invoke(self, ctx, event):
        area = ctx.area
        if area is None or area.type != "VIEW_3D":
            self.report({"WARNING"}, "Start it from the 3D View's Ridge panel")
            return {"CANCELLED"}
        self._region = next((r for r in area.regions if r.type == "WINDOW"), ctx.region)
        self._rv3d = area.spaces.active.region_3d
        self.placed = 0
        ctx.window.cursor_modal_set("CROSSHAIR")
        area.header_text_set(
            f"Ridge: click inside the Area to place a spot {self.above:g} above it (Esc or right click when done)"
            if getattr(self, "inside", "") else
            "Ridge: click on the terrain to place a spot elevation (Esc or right click when done)"
        )  # fmt: skip
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _end(self, ctx):
        try:
            ctx.window.cursor_modal_restore()
            if ctx.area:
                ctx.area.header_text_set(None)
                ctx.area.tag_redraw()
        except Exception as e:  # never silently
            ridge_log.caught(e, "leaving the spot elevation tool")
        n = getattr(self, "placed", 0)
        if getattr(self, "inside", ""):
            _note(f"{n} spot{'s' if n != 1 else ''} inside the Area: Refresh to grade" if n else "No spot added")
            return {"FINISHED"} if n else {"CANCELLED"}
        _note(f"{n} spot elevation{'s' if n != 1 else ''} added: each follows the design (unsaved until you Save)"
              if n else "No spot elevation added")  # fmt: skip
        return {"FINISHED"} if n else {"CANCELLED"}

    def modal(self, ctx, event):
        if getattr(ctx, "area", None) is None or SESSION.project is None:
            return self._end(ctx)
        t, v = event.type, event.value
        if t in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM", "MOUSEMOVE",
                 "INBETWEEN_MOUSEMOVE"}:  # fmt: skip
            return {"PASS_THROUGH"}  # (the view still turns and zooms between clicks)
        if v != "PRESS":
            return {"RUNNING_MODAL"}
        if t in {"ESC", "RIGHTMOUSE", "RET", "NUMPAD_ENTER"}:
            return self._end(ctx)
        if t == "LEFTMOUSE":
            r = self._region
            if not click_in_view(ctx, r, event):
                # (0.105.39, Fen 261223: "if you click off of the terrain, say in the Npanel, it should stop")
                return set(self._end(ctx)) | {"PASS_THROUGH"}  # (the click itself is Blender's)
            try:
                at = _spot_ground(ctx, r, self._rv3d, (event.mouse_x - r.x, event.mouse_y - r.y))
                sc = SESSION.scale
                if getattr(self, "inside", ""):  # (0.61.0: inside an Area; else a spot elevation, as before)
                    SESSION.add_area_inside(self.inside, "spot", [(float(at[0]) / sc, float(at[1]) / sc)],
                                            getattr(self, "above", 0.0),
                                            getattr(self, "where", "inside"))  # fmt: skip
                    SESSION.build_view()
                else:
                    guid = SESSION.spots.add_spot(xy=(float(at[0]) / sc, float(at[1]) / sc))
                    _spots_redraw()
                    select("spots", guid)
                self.placed = getattr(self, "placed", 0) + 1
            except Exception as e:  # said, not silent; the tool stays for the next click
                ridge_log.caught(e, "a spot elevation where clicked")
                self.report({"WARNING"}, f"No spot there: {e}")
        return {"RUNNING_MODAL"}


def _notes_redraw(key="") -> None:
    """The Dimensions and Leaders worked out again and the views redrawn (0.105.36)."""
    SESSION.build_notes()
    for k in ("dimensions", "leaders") if not key else (key,):
        sync_list(k)
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def note_snap_tolerance(rv3d) -> float:
    """How near a click must be to a point of the design to snap to it, the project's units: about a sixtieth of
    how far the view is from what it looks at, and never less than Ridge's own (annotate.SNAP_FT)."""
    from .ridge_core import annotate

    sc = float(getattr(SESSION, "scale", 1.0) or 1.0)
    ft = 0.3048 / SESSION.project.length_unit.metres
    return max(annotate.SNAP_FT * ft, float(getattr(rv3d, "view_distance", 0.0) or 0.0) / sc / 60.0)


class RIDGE_OT_note_click(bpy.types.Operator):
    """A dimension or a leader placed by clicks on the terrain. Keeps placing until Esc or a right click"""

    # 0.105.36 (Fen 261223: "click a first point and second point (at any angle) and it gives you a dimensions
    # line"; "Leaders - CAD style text labels with leader lines")
    bl_idname = "ridge.note_click"
    bl_label = "Place a dimension or a leader"
    bl_options = {"REGISTER"}

    kind: EnumProperty(items=(("dimension", "Dimension", ""), ("leader", "Leader", "")), options={"SKIP_SAVE"})
    again: StringProperty(default="", options={"SKIP_SAVE"})  # the one whose points are clicked again

    STEPS = {
        "dimension": (
            "click the dimension's first point",
            "click its second point",
            "click where its line goes (Enter: the usual offset)",
        ),  # fmt: skip
        "leader": ("click what the leader points at", "click where its text goes"),
    }

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and not SESSION.busy

    def _say(self, ctx):
        steps = self.STEPS[self.kind]
        if ctx.area:
            ctx.area.header_text_set(f"Ridge: {steps[len(self.points)]}. A click on a vertex, a plant or a "
                                     "building's corner snaps to it. Esc or right click when done")  # fmt: skip

    def invoke(self, ctx, event):
        area = ctx.area
        if area is None or area.type != "VIEW_3D":
            self.report({"WARNING"}, "Start it from the 3D View's Ridge panel")
            return {"CANCELLED"}
        self._region = next((r for r in area.regions if r.type == "WINDOW"), ctx.region)
        self._rv3d = area.spaces.active.region_3d
        self.points, self.placed = [], 0
        ctx.window.cursor_modal_set("CROSSHAIR")
        self._say(ctx)
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _end(self, ctx):
        try:
            ctx.window.cursor_modal_restore()
            if ctx.area:
                ctx.area.header_text_set(None)
                ctx.area.tag_redraw()
        except Exception as e:  # never silently
            ridge_log.caught(e, "leaving the dimension tool")
        n = getattr(self, "placed", 0)
        word = "dimension" if self.kind == "dimension" else "leader"
        _note((f"{n} {word}{'s' if n != 1 else ''} placed (unsaved until you Save)"
               + ("; type a leader's text in its settings" if word == "leader" and not self.again else ""))
              if n else f"No {word} placed")  # fmt: skip
        return {"FINISHED"} if n else {"CANCELLED"}

    def _make(self, ctx):
        """The clicks so far as a dimension or a leader (a new one, or the one placed again)."""
        key = "dimensions" if self.kind == "dimension" else "leaders"
        tol = note_snap_tolerance(self._rv3d)
        try:
            if self.again:
                SESSION.annotations.place_again(self.again, self.points, tol)
                guid = self.again
            else:
                guid = SESSION.kept_add(key, f"{self.kind}_click", {"points": self.points, "tol": tol})
            _notes_redraw(key)
            select(key, guid)
            self.placed = getattr(self, "placed", 0) + 1
        except Exception as e:  # said, not silent; the tool stays for the next
            ridge_log.caught(e, "a dimension or leader where clicked")
            self.report({"WARNING"}, f"Not placed: {e}")
        self.points = []

    def modal(self, ctx, event):
        if getattr(ctx, "area", None) is None or SESSION.project is None:
            return self._end(ctx)
        t, v = event.type, event.value
        if t in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM", "MOUSEMOVE",
                 "INBETWEEN_MOUSEMOVE"}:  # fmt: skip
            return {"PASS_THROUGH"}  # (the view still turns and zooms between clicks)
        if v != "PRESS":
            return {"RUNNING_MODAL"}
        need = len(self.STEPS[self.kind])
        if t in {"RET", "NUMPAD_ENTER"} and self.kind == "dimension" and len(self.points) == 2:
            self._make(ctx)  # (without a third click: the usual offset)
            return self._end(ctx) if self.again else (self._say(ctx) or {"RUNNING_MODAL"})
        if t in {"ESC", "RIGHTMOUSE", "RET", "NUMPAD_ENTER"}:
            return self._end(ctx)
        if t == "LEFTMOUSE":
            r = self._region
            if not click_in_view(ctx, r, event):
                # (0.105.39, Fen 261223: "if you click off of the terrain, say in the Npanel, it should stop")
                return set(self._end(ctx)) | {"PASS_THROUGH"}  # (the click itself is Blender's)
            try:
                at = _spot_ground(ctx, r, self._rv3d, (event.mouse_x - r.x, event.mouse_y - r.y))
                sc = SESSION.scale
                self.points.append((float(at[0]) / sc, float(at[1]) / sc))
            except Exception as e:  # said, not silent
                ridge_log.caught(e, "a click for a dimension or leader")
                self.report({"WARNING"}, f"No point there: {e}")
                return {"RUNNING_MODAL"}
            if len(self.points) >= need:
                self._make(ctx)
                if self.again:
                    return self._end(ctx)
            self._say(ctx)
        return {"RUNNING_MODAL"}


class RIDGE_MT_add_dimension(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_dimension"
    bl_label = "Add a dimension"

    def draw(self, ctx):
        from .ridge_core import panel

        op = self.layout.operator(
            "ridge.note_click", text=panel.LABELS["dimension_click"], icon=_icon("DRIVER_DISTANCE", "ARROW_LEFTRIGHT")
        )
        op.kind = "dimension"


class RIDGE_MT_add_leader(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_leader"
    bl_label = "Add a leader"

    def draw(self, ctx):
        from .ridge_core import panel

        op = self.layout.operator(
            "ridge.note_click", text=panel.LABELS["leader_click"], icon=_icon("FONT_DATA", "OUTLINER_OB_FONT")
        )
        op.kind = "leader"


class RIDGE_OT_area_inside_draw(bpy.types.Operator):
    """Spots or a break line inside the Area, this high above its base (they move with the Area): asked first, then straight into clicking or drawing"""  # noqa: E501

    # 0.61.0 (Fen 261214: "When I hit the button in Blender is says I can draw, but nothing is setup to draw")
    bl_idname = "ridge.area_inside_draw"
    bl_label = "Inside the Area"
    bl_options = {"REGISTER"}

    area: StringProperty(options={"SKIP_SAVE"})
    what: EnumProperty(items=(("SPOT", "Spots", ""), ("BREAK", "Break line", "")), options={"SKIP_SAVE"})
    above: FloatProperty(name="Height", description="How far above the Area's base, in the project's length unit "
                         "(negative: below it). It moves with the Area", default=0.0)  # fmt: skip
    points: StringProperty(default="", options={"SKIP_SAVE", "HIDDEN"})  # local x, y as JSON: placed at once
    where: StringProperty(default="inside", options={"SKIP_SAVE", "HIDDEN"})  # (0.80.0: or "sides")

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and not SESSION.busy

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_props_dialog(self, title="Spots" if self.what == "SPOT" else "Break line")

    def draw(self, ctx):
        """(0.68.0, Fen 261215: "in the pop up can you stipulate units for the "above". This should also probably
        just be height, cause it can be negative too")"""
        from .ridge_core import panel

        unit = panel.unit_text(SESSION.project) if SESSION.project is not None else "ft"
        row = self.layout.row()
        what = "its slopes" if self.where == "sides" else "the Area"
        row.label(text=f"Height ({unit}, + above {what}, − below)")
        row.prop(self, "above", text="")

    def execute(self, ctx):
        import json

        try:
            if self.points:  # (a script's, or a test's: no clicking)
                pts = json.loads(self.points)
                if self.what == "SPOT":
                    for xy in pts:
                        SESSION.add_area_inside(self.area, "spot", [xy], self.above, self.where)
                else:
                    SESSION.add_area_inside(self.area, "break", pts, self.above, self.where)
                SESSION.build_view()
                _note("Added inside the Area: Refresh to grade")
                return {"FINISHED"}
            if self.what == "SPOT":
                return bpy.ops.ridge.spot_click(
                    "INVOKE_DEFAULT", inside=self.area, above=self.above, where=self.where
                )
            from . import draw_tool

            draw_tool.INSIDE.update(area=self.area, above=self.above, where=self.where)
            return bpy.ops.ridge.draw_dims("INVOKE_DEFAULT", into="AREA_BREAK", shape="LINE")
        except Exception as e:  # said, never silent
            ridge_log.caught(e, "inside the Area")
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}


class RIDGE_MT_add_spot(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_spot"
    bl_label = "Add a spot elevation"

    def draw(self, ctx):
        from .ridge_core import panel

        lay = self.layout
        lay.operator_context = "INVOKE_DEFAULT"
        lay.operator("ridge.spot_click", text=panel.LABELS["spot_click_terrain"], icon="RESTRICT_SELECT_OFF")
        lay.operator("ridge.spot_at_cursor", text=panel.LABELS["spot_cursor"], icon="PIVOT_CURSOR")
        lay.operator("ridge.spot_on_selected", text=panel.LABELS["spot_on_selected"], icon="VERTEXSEL")


def options(key, ident):
    """A row's options: its list's own (`_own_options`), with its Name, Created in and Demolished in first where
    its list has them (0.105.55: asked of the session, once for every list)."""
    return SESSION.list_life(key, ident, _own_options(key, ident))


def _own_options(key, ident):
    from .ridge_core import panel

    p = SESSION.project
    if _kept(key) is not None:  # (0.71.0: the standard list)
        return SESSION.kept_options(key, ident)
    if key == "operations":
        return SESSION.operation_options(ident)
    if key == "stations":
        return SESSION.alignments.station_options(current("operations"), ident)
    if key == "vertices":
        return SESSION.alignments.vertex_options(current("operations"), ident)
    if key == "hardscape_stations":
        return SESSION.hardscape.hardscape_station_options(current("hardscape"), ident)
    if key == "inside_list":  # (0.68.0)
        return SESSION.area_inside_options(current("operations"), ident)
    if key == "sides_list":  # (0.80.0)
        return SESSION.area_inside_options(current("operations"), ident, "sides")
    if key == "area_mix":
        return SESSION.planting.area_mix_options(current("planting_areas"), ident)
    if key == "forest_mix":
        return SESSION.planting.forest_mix_options(current("plant_library"), ident)
    if key == "assembly_layers":
        return SESSION.assemblies.assembly_layer_options(current("assemblies"), ident)
    if key == "plant_species":  # 0.43
        return SESSION.plants.species_options(ident)
    if key == "xsection_pieces":
        return SESSION.xsections.xsection_piece_options(current("xsections"), ident)
    if key == "plant_library":
        return panel.plant_library_options(p, ident)
    if key == "plant_filter":  # Find, Type, Show above the plants list (0.23, Fen 261203)
        return SESSION.plants.plant_filter_options()
    if key == "office_library":  # RDG's plant library on the shared drive (0.23)
        return SESSION.library.library_view()
    if key == "plant_defaults":
        return SESSION.timeline.type_defaults_options(ident)
    if key == "phases":  # (0.45)
        return SESSION.phase_options(ident)
    if key == "states":
        return SESSION.state_options(ident)
    if key == "clearing":
        return SESSION.clearings.clearing_options(ident)
    if key == "plants":
        return SESSION.plants.plant_options(ident)
    if key == "hardscape":
        return SESSION.hardscape.hardscape_options(ident)
    if key == "planting_areas":
        return SESSION.planting.planting_area_options(ident)
    if key == "elevation_colours":  # (0.26) the five colours, lowest to highest
        from .ridge_core import panel

        return panel.elevation_options(SESSION.project)
    if key == "assemblies":  # (0.26)
        return SESSION.assemblies.assembly_options(ident)
    if key == "conflicts":  # (0.21)
        return SESSION.together.conflict_options(ident)
    if key == "cad_layers":
        return SESSION.cad.cad_layer_options(current("cad"), ident)
    if key == "context":  # how it's drawn here (0.19), and what it is
        v = SESSION.context_options(ident)
        v.lines = [f"{len(_context_objects(ident))} outlines, draped on the terrain", "Edit it in QGIS"] + v.lines
        return v
    v = panel.OptionsView()
    if key == "objects":
        return panel.object_options(p, ident, SESSION.sid)  # described once for both apps
    if key == "point_clouds":  # how it's shown, kept in the IFC (0.18.6, Fen 261130)
        v = SESSION.plants.point_cloud_options(ident)
        v.buttons = [("detail_here", "Full detail around the 3D cursor"), *v.buttons]  # (0.105.49: and Hide an area)
    return v


def _plants_redraw():
    """The plants redrawn now, or when Refresh comes (Update as you change them off)."""
    if SESSION.plants.plants_changed():
        SESSION.build_view()


def _forest_mix_changed(k=None):
    """A Forest's mix changed (0.102.0): its plants drawn again, its list and its options."""
    SESSION.build_view()
    sync_list("forest_mix")
    if k is not None:
        select("forest_mix", str(k))
    sync_options("plant_library")


def _area_mix_changed(new, k=None):
    select("planting_areas", new)
    if SESSION.plants.plants_changed():
        SESSION.build_view()
    sync_list("area_mix")
    if k is not None:
        select("area_mix", str(k))


def _slope_changed(k=None):
    from . import display

    sync_list("slope_breaks")
    if k is not None:
        select("slope_breaks", str(k))
    display.apply_terrain_material_all()


def _drawing_option(key, ident, field, value):
    """A context layer's, a linked drawing's or one of its layers' setting (0.19): only what it changes restyled."""
    colour = (
        value
        if not (field == "LineColour" and not isinstance(value, str))
        else ("#" + "".join(f"{round(max(0.0, min(1.0, float(c))) * 255):02x}" for c in list(value)[:3]))
    )
    try:
        if key == "context":
            SESSION.set_context_option(ident, field, colour)
        elif key == "cad":  # (0.105.12: from its app's exception of the standard list)
            SESSION.kept_set_option(key, ident, field, colour)
        else:
            SESSION.cad.set_cad_layer_option(current("cad"), ident, field, colour)
    except Exception as e:  # never silently
        from .ops import _remember_result

        _remember_result("ERROR", str(e))
        sync_options(key)
        return
    SESSION.restyle(key, ident)  # (only what it changes: Fen 261201, a whole rebuild took 20 s)
    sync_list(key)
    sync_options(key)
    return


def set_option(key, ident, field, value):
    from . import ui

    ui.changed()  # (the options the panel remembers are read again)
    try:  # (0.105.55: one of a row's first three, its Name, Created in or Demolished in: the session's)
        taken = SESSION.set_list_life(key, ident, field, value)
    except ValueError as e:
        _note(str(e))
        sync_options(key)
        return
    if taken:
        SESSION.build_view()  # (drawn as the phase shown has it now)
        sync_list(key)
        sync_options(key)
        _note(getattr(SESSION, "last_life_said", "") or "Changed")
        return
    if _kept(key) is not None:  # (0.71.0: the standard list; 0.74.0: its app's exceptions)
        _app(key).set_option(key, ident, field, value)
        return
    if key == "phases":  # (0.45) its Date or Starts from
        try:
            SESSION.set_phase_option(ident, field, value)
            _note("Phase changed (unsaved until you Save)")
        except Exception as e:  # never silently
            from .ops import _remember_result

            _remember_result("ERROR", str(e))
        _phases_states_changed()
        sync_options("phases")
        return
    if key in ("context", "cad_layers"):  # (0.19) a context layer's settings; a drawing's layer's look
        _drawing_option(key, ident, field, value)
        return
    if key == "point_clouds":  # (0.18.6) kept in the IFC, drawn at once
        SESSION.plants.set_point_cloud_option(ident, field, value)
        from . import display
        from .ridge_core import pointclouds

        el = SESSION.project.model.by_guid(ident)
        obj = _object_for(ident, "pointcloud")
        prm = pointclouds.view_params(el, SESSION.project)
        if obj is not None and field not in pointclouds.CULLS:
            display.cloud_view(SESSION, obj, prm)
            for o in bpy.data.objects:  # (0.33: its trees' points alike)
                if o.get(display.KIND) == display.TREE_CLOUD and o.get(display.GUID) == ident:
                    display.cloud_view(SESSION, o, prm)
        else:
            SESSION.reload_point_clouds()  # (0.42: the clouds alone, not the whole view)
            apply_saved()
            # 0.105.18 (Fen 261222, Site E: "when I turned on leave out the ground on the point cloud, the trees
            # turned on despite the fact that plantings are turned off"): each row's eye was put back as the file
            # keeps it,
            # which showed the plants' folders again; the sections' own switches have the last word, as after a
            # whole redraw
            from . import switches

            switches.apply()
        sync_options("point_clouds")
        return
    if key == "assemblies":  # (0.26) its name or a layer: everything that uses it follows at Refresh
        SESSION.assemblies.set_assembly_option(ident, field, value)
        _ground_redraw()
        sync_list("assemblies")
        select("assemblies", ident)
        sync_options("assemblies")
        sync_options("hardscape")
        return
    if key == "elevation_colours":  # (0.26) one of the five colours: the terrain's material at once
        from . import display

        SESSION.elevation.set_elevation_stop(int(field), value)
        display.apply_terrain_material_all()
        sync_options("elevation_colours")
        return
    if key == "plant_defaults":  # a plant type's defaults (0.18.6, Fen 261130), or which type
        if field == "DefaultsType":
            bpy.context.window_manager.ridge_defaults_type = str(value)
        else:
            what = SESSION.timeline.set_type_default(ident, field, value)
            if what == "shape":
                _plants_redraw()
            elif what == "ground":  # (0.26: the ground round its plants, drawn again; no plant changes)
                _ground_redraw()
            else:  # (0.26: its dates, ages and colours change no model: the plants take their look again)
                from . import plant_looks

                plant_looks.restyle(SESSION)
            sync_options("plants")
        sync_options("plant_defaults")
        return
    if key == "plant_filter":  # (0.23)
        try:
            SESSION.plants.set_plant_filter(field, value)
        except Exception as e:
            from .ops import _remember_result

            _remember_result("ERROR", str(e))
        sync_list("plants")
        sync_options("plant_filter")
        return
    if key == "office_library":  # its folder (0.23)
        from .ops import _remember_result

        try:
            said = SESSION.library.set_library_option(field, value)
            if said:
                _remember_result("INFO", said)
        except Exception as e:
            _remember_result("ERROR", f"The office plant library: {e}")
        sync_options("office_library")
        return
    if key == "plants" and SESSION.plants.plant_row_level(ident) == "plant":  # its own size or date (0.23)
        SESSION.plants.set_plant_option(ident, field, value)
        if str(field).startswith("Ground"):
            _ground_redraw()
        else:
            _plants_redraw()
        sync_list("plants")
        return
    if key == "plant_library":  # its name and type (0.18.6)
        t = SESSION.project.model.by_guid(ident)
        old = t.Name
        SESSION.plants.set_plant_option(ident, field, value)
        if field == "Name" and t.Name != old:
            from . import plant_models

            plant_models.rename(old, t.Name)
        sync_list("plants")
        sync_options("plant_library")
        _plants_redraw()
        return
    if key == "plant_species":  # 0.43: a species' value in Lib › Plants
        SESSION.plants.set_species_option(ident, field, value)
        sync_list("plant_species")
        sync_options("plant_species")
        _plants_redraw()
        return
    if key == "xsection_pieces":  # 0.34: one of a cross-section's pieces' settings
        _xs_set(key, ident, field, value)
        return
    if key == "assembly_layers":  # 0.31: a layer's material or thickness
        SESSION.assemblies.set_assembly_layer(current("assemblies"), ident, field, value)
        _ground_redraw()
        sync_list("assemblies")
        sync_list("assembly_layers")
        select("assembly_layers", ident)
        return
    if key == "area_mix":  # a plant of a Planting Area's mix, or its weight (0.18.6)
        _area_mix_changed(SESSION.planting.set_area_mix(current("planting_areas"), ident, field, value), ident)
        return
    if key == "forest_mix":  # a Forest's species or its share (0.102.0)
        SESSION.planting.set_forest_mix(current("plant_library"), ident, field, value)
        _forest_mix_changed(ident)
        return
    if key == "inside_list":  # (0.68.0) a spot's or a break line's name, height or whether it moves with the Area
        new = SESSION.set_area_inside(current("operations"), ident, field, value)
        SESSION.build_view()
        sync_list("inside_list")
        select("inside_list", new)
        _note("Changed inside the Area: Refresh to grade")
        return
    if key == "sides_list":  # (0.80.0) the same on a design's sides
        new = SESSION.set_area_inside(current("operations"), ident, field, value, "sides")
        SESSION.build_view()
        sync_list("sides_list")
        select("sides_list", new)
        _note("Changed on its sides: Refresh to grade")
        return
    if key == "hardscape_stations":  # waits for Refresh, previewed in red (0.18)
        new = SESSION.hardscape.set_hardscape_station(current("hardscape"), ident, field, value)
        select("hardscape", new)
        sync_list("hardscape_stations")
        select("hardscape_stations", ident)
        hardscape_preview()
        _note("Station changed: Refresh to rebuild the hardscape")
        return
    if key == "vertices":  # a vertex's Elevation or Slope (0.33.4): the Linear and its stations redrawn
        guid = current("operations")
        new = SESSION.alignments.set_vertex_value(guid, ident, field, value)
        if field in ("even_from", "even_to"):
            return
        SESSION.vertex_pick = ident
        if new == guid:
            SESSION.build_grading_lines()
        else:  # an iteration's copy of the Linear
            SESSION.build_view()
            sync()
        sync_list("vertices")
        _note(f"Vertex V{ident} changed: Refresh to regrade")
        return
    if key == "stations":  # a station's field, changed in place (Fen 261122)
        guid = current("operations")
        if field == "vertex" and value == DELETED:
            value = ""
        new = SESSION.alignments.set_station_value(guid, ident, field, value)
        SESSION.station_pick = ident
        if new == guid:  # the Linear (its heights follow a grade point) and its stations redrawn
            SESSION.build_grading_lines()
            sync_list("stations")
        else:  # an iteration's copy of the Linear
            SESSION.build_view()
            sync()
        return

    if key == "operations":
        el = SESSION.project.model.by_guid(ident)
        from .ridge_core import operations

        kind = operations.kind(el)
        SESSION.set_operation_option(ident, field, value)
        if kind in (operations.AREA, operations.LINEAR):
            SESSION.build_view()  # an Area's line moves to its new elevation; an iteration's copy shows
        _note("Changed: Refresh to rebuild the terrain")
    elif key == "clearing":  # (0.31) its phase or a type: the plants and point clouds follow
        SESSION.clearings.set_clearing_option(ident, field, value)
        _clearing_redraw()
        sync_options("clearing")
        sync_list("clearing")
    elif key == "hardscape" and SESSION.hardscape.wall_row(ident) is not None:  # (0.39) a retaining wall's row
        try:
            SESSION.hardscape.set_hardscape_option(ident, field, value)
        except Exception as e:
            _note(str(e))
            return
        SESSION.build_view()  # (its solid as it will be; the ground beside it at Refresh)
        sync_list("xsections")
        sync_list("xsection_pieces")
        sync_options("hardscape")
        _note("Wall changed (its cross-section's piece): Refresh to regrade the ground beside it")
    elif key == "hardscape" and field == "HardscapeTexture":  # (0.95.0) its texture, at once
        from . import textures_view

        SESSION.hardscape.set_hardscape_option(ident, field, value)
        textures_view.update(SESSION)
        sync_options("hardscape")
    elif key == "hardscape":  # waits for Refresh, its outline previewed in red (Fen 261125)
        new = SESSION.hardscape.set_hardscape_option(ident, field, value)
        hardscape_preview()
        if new != ident:
            select(key, new)
        _note("Changed: Refresh to rebuild the hardscape (its outline shows in red until then)")
    elif key == "planting_areas" and field == "AreaTexture":  # (0.95.0) its ground's texture, at once
        from . import textures_view

        SESSION.planting.set_planting_area_option(ident, field, value)
        textures_view.update(SESSION)
        sync_options("planting_areas")
    elif key == "planting_areas":  # 0.14: its plants redrawn (an iteration's copy is picked)
        new = SESSION.planting.set_planting_area_option(ident, field, value)
        if SESSION.plants.plants_changed():
            SESSION.build_view()
        else:
            from .ridge_core import panel as ridge_panel

            _note(ridge_panel.PLANTS_WAIT)
        if new != ident:
            select(key, new)
    elif key == "plants":
        if field == "PlantStatus":  # the Status dropdown (Fen 261125): the selected plants of this type
            from .ridge_core import panel as ridge_panel

            if value == ridge_panel.MIXED:
                return
            mine = set(SESSION.plants.plants_of_type(ident))
            ctx = bpy.context
            chosen = [o.get("ridge_guid") for o in getattr(ctx, "selected_objects", None) or ()
                      if o.get("ridge_kind") == "plant" and o.get("ridge_guid") in mine]  # fmt: skip
            SESSION.plants.set_plant_option(ident, field, value, chosen or None)
            if SESSION.plants.plants_changed():
                SESSION.build_view()
            sync_list("plants")
            sync_options("plants")
            n = len(chosen or mine)
            _note(f"{n} plant{'s' if n != 1 else ''}: {value} from this phase on")
            return
        if field == "Species":  # (0.102.0) a plant moved to another species: with the other plants selected
            ctx = bpy.context
            chosen = {o.get("ridge_guid") for o in getattr(ctx, "selected_objects", None) or ()
                      if o.get("ridge_kind") == "plant" and o.get("ridge_guid")}  # fmt: skip
            n = SESSION.plants.move_to_species(sorted(chosen | {ident}), value)
            SESSION.build_view()
            sync_list("plants")
            select("plants", ident)
            _note(f"{n} plant{'s' if n != 1 else ''} moved to another species")
            return
        SESSION.plants.set_plant_option(ident, field, value)
        if str(field).startswith("Ground"):
            _ground_redraw()
        _note("Changed here: kept when the LandFX schedule is imported again")
    elif key == "objects":
        from .ridge_core import panel

        panel.set_object_option(SESSION.project, ident, field, value, SESSION.sid)
        obj = _object_for(ident, "object")
        if obj is not None and field == "follow":
            obj["ridge_follow_ground"] = bool(value)
        SESSION.ifc_dirty = True


def _note(msg):
    from .ops import _remember_result

    _remember_result("INFO", msg)


# ---------------------------------------------------------------------- Blender data


def _toggle(self, ctx):
    if _SYNCING[0]:
        return
    ids = together(self.list_key, self.ident)
    for ident in ids:  # (0.39: every selected row with it)
        set_on(self.list_key, ident, self.on)
    if len(ids) > 1:
        _SYNCING[0] = True
        try:
            for r in getattr(ctx.window_manager, f"ridge_list_{self.list_key}"):
                if r.ident in ids and r.has_check and r.on != self.on:
                    r.on = self.on
        finally:
            _SYNCING[0] = False
        _note(f"{len(ids)} switched " + ("on" if self.on else "off") + ": Refresh to rebuild the terrain")


def _toggle_shown(self, ctx):
    if not _SYNCING[0]:
        set_shown(self.list_key, self.ident, self.shown)


def _colour_changed(self, ctx):
    """A slope class's swatch changed (Blender's color picker opens on a click: Fen 261201)."""
    if not _SYNCING[0] and self.list_key == "slope_breaks":
        set_option("slope_breaks", self.ident, "colour", tuple(self.colour))


def _renamed(self, ctx):
    if not _SYNCING[0]:
        rename(self.list_key, self.ident, self.title)


class RidgeListItem(bpy.types.PropertyGroup):
    ident: StringProperty()
    list_key: StringProperty()
    info: StringProperty()
    error: StringProperty()
    kind: StringProperty()
    prefix: StringProperty()
    level: IntProperty()  # how deep the row is in a tree list (the plants: type 0, species 1, plant 2)
    caret: StringProperty()  # "open", "closed" or "" (nothing under it): only its caret opens a row (0.24.1)
    tag: StringProperty()  # the short id (A1, L1, T1): its own column between the info and the name
    note: StringProperty()  # its column after the name, where the list has one (a plant's Status)
    suffix: StringProperty()  # after the name, not part of it (0.33: an assembly's layers in brackets)
    own: BoolProperty()  # 0.83.0: a plant with values of its own (a green mark)
    title: StringProperty(update=undo.marks(_renamed))  # the name; double-click to rename (when renamable)
    renamable: BoolProperty()
    has_check: BoolProperty()
    on: BoolProperty(update=undo.marks(_toggle))
    has_eye: BoolProperty()
    actions: StringProperty()  # 0.31: the row's icons, "action:icon;action:icon"
    shown: BoolProperty(update=undo.marks(_toggle_shown))
    colour: FloatVectorProperty(
        subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, update=undo.marks(_colour_changed)
    )  # (0.18.8)


TAG_UNITS = 1.6  # the ID column (A12)
NOTE_UNITS = 3.4  # the Status column (Existing)


def info_units(key) -> float:
    """The info column's width: run times are short, dates and counts longer."""
    return 2.6 if key == "operations" else 4.0


class _RowView:
    """A Blender list row read as a panel Item (name, tag, info, note, kind) for panel.matches."""

    def __init__(self, r):
        self.name, self.tag, self.info, self.note = r.title, r.tag, r.info, r.note
        self.kind, self.prefix = r.kind, r.prefix


FIND_TIP = "Show only the rows with these words in them (name, id, info)"


def _kinds_of(key):
    """The type pulldown's choices for one list (0.45): All types and the kinds in its rows now."""
    from .enum_items import keep
    from .ridge_core import panel

    def choices(self, ctx):
        rows = getattr(ctx.window_manager, f"ridge_list_{key}", None) if ctx is not None else None
        kinds = panel.filter_kinds(list(rows or []))
        return keep(f"kinds_{key}", [(v or "ALL", label, "") for v, label in kinds])

    return choices


def _filtered(key) -> tuple[str, str]:
    """The type chosen and the words searched over a list (0.45)."""
    wm = bpy.context.window_manager
    kind = getattr(wm, f"ridge_kind_{key}", "ALL") or "ALL"
    return ("" if kind == "ALL" else kind), getattr(wm, f"ridge_find_{key}", "")


class RIDGE_UL_items(bpy.types.UIList):
    """One row: time or date, name (⚠ if it has a problem; double-click to rename), eye, check."""

    def filter_items(self, ctx, data, propname):
        """0.45 (Fen 261210): the type pulldown and the search above the list hide the other rows."""
        from .ridge_core import panel

        rows = getattr(data, propname)
        key = propname[len("ridge_list_") :]
        try:
            kind, text = _filtered(key)
        except Exception:
            kind, text = "", ""
        flags = []
        for r in rows:
            ok = panel.matches(_RowView(r), kind, text)
            flags.append(self.bitflag_filter_item if ok else 0)
        return flags, []

    def draw_filter(self, ctx, layout):
        """(Blender's own filter under the list is left out: the row above the list does it, 0.45)"""

    def draw_item(self, ctx, layout, data, item, icon, active_data, active_prop, index=0, flt_flag=0):
        from .ridge_core import panel

        # every column as narrow as it can be, the name taking the rest (RDG request 0.8.7)
        r2 = layout.row(align=True)
        if item.list_key in DOTS:  # (0.39) its dot: in the selection or not (the picked row always is)
            more = MORE.get(item.list_key) or ()
            mine = item.ident in more or index == getattr(active_data, active_prop, -1)
            op = r2.operator("ridge.list_pick", text="", emboss=False,
                             icon="RADIOBUT_ON" if mine and more else "RADIOBUT_OFF")  # fmt: skip
            op.key, op.ident = item.list_key, item.ident
        elif item.list_key in ONE_AT_A_TIME:  # (0.58.0) its dot: the one in use, or not
            op = r2.operator("ridge.list_use", text="", emboss=False,
                             icon="RADIOBUT_ON" if in_use(item.list_key, item.ident) else "RADIOBUT_OFF")  # fmt: skip
            op.key, op.ident = item.list_key, item.ident
            if item.ident in (MORE.get(item.list_key) or ()):  # (0.102.0: picked with others by Shift or Ctrl/Cmd)
                r2.label(text="", icon="CHECKMARK")
        sub = r2.row(align=True)
        sub.alignment = "RIGHT"
        sub.ui_units_x = info_units(item.list_key)
        sub.label(text=item.info)
        if item.list_key in panel.TAGGED_LISTS:  # RDG request 0.8.6: the id between Time and Name
            t = r2.row(align=True)
            t.ui_units_x = TAG_UNITS
            t.label(text=item.tag or "–")
        kind_icon = panel.KIND_ICONS.get(item.kind, (None, "NONE"))[1]
        if item.list_key == "operations" and not item.error and kind_icon != "NONE":
            # click the kind icon to edit it (QGIS: double-click; RDG request 0.8.7)
            r2.operator("ridge.edit_operation", text="", icon=kind_icon, emboss=False).ident = item.ident
            r2.prop(item, "title", text="", emboss=False)
        elif item.list_key in panel.TREE_LISTS:
            # a tree in a list (0.24.1): indented by level, a real caret button, each level its own look
            for _ in range(item.level):
                r2.label(text="", icon="BLANK1")
            if item.caret:
                tri = "DISCLOSURE_TRI_DOWN" if item.caret == "open" else "DISCLOSURE_TRI_RIGHT"
                op = r2.operator("ridge.list_caret", text="", emboss=False, icon=tri)
                op.key, op.ident = item.list_key, item.ident
            else:
                r2.label(text="", icon="BLANK1")
            name = r2.row(align=True)
            name.active = item.level < 2  # a single plant's row is dimmer than its species'
            name.label(text=(item.prefix + item.title), icon=panel.LEVEL_ICONS[min(item.level, 2)])
            if item.own:  # 0.83.0 (Fen 261217: an edited plant "a color like green, so its easy to see")
                r2.label(text="", icon=OWN_ICON)
        elif item.renamable:
            if item.prefix or item.error or kind_icon != "NONE":
                r2.label(text=item.prefix.strip(), icon="ERROR" if item.error else kind_icon)
            r2.prop(item, "title", text="", emboss=False)
            if item.suffix:  # (0.33: an assembly's layers after its name, in brackets; not renamed with it)
                r2.label(text=item.suffix.strip())
        else:
            r2.label(text=item.name, icon="ERROR" if item.error else kind_icon)
        if item.list_key in ("slope_breaks", "cad_layers"):  # its colour as a swatch (Fen 261201)
            n = r2.row(align=True)
            n.ui_units_x = NOTE_UNITS
            n.enabled = item.list_key == "slope_breaks"  # (a drawing's colours are the drawing's)
            n.prop(item, "colour", text="")
        elif item.list_key in panel.NOTE_HEADERS:  # a plant's Status (Fen 261125), after its name
            n = r2.row(align=True)
            n.ui_units_x = NOTE_UNITS
            n.label(text=item.note or "–")
        if item.list_key == "operations" and item.kind in ("Area", "Linear", "Wall"):  # Fen 0.9.0: several previewed
            ticked = item.ident in rail_ticked()
            r2.operator("ridge.rail_pick", text="", emboss=False,
                        icon="IPO_EASE_IN_OUT" if ticked else "DOT").ident = item.ident  # fmt: skip
        if item.has_eye:
            try:
                on = shown(item.list_key, item.ident)
            except Exception:
                on = item.shown
            op = r2.operator("ridge.list_eye", text="", emboss=False, icon="HIDE_OFF" if on else "HIDE_ON")
            op.key, op.ident = item.list_key, item.ident
        if item.has_check and item.list_key not in ONE_AT_A_TIME:  # (0.58.0: there its dot says it)
            r2.prop(item, "on", text="", emboss=False, icon="CHECKBOX_HLT" if item.on else "CHECKBOX_DEHLT")
        for pair in item.actions.split(";") if item.actions else ():  # 0.31: the row's own icons
            action, _sep, look = pair.partition(":")
            op = r2.operator("ridge.list_row_action", text="", emboss=False,
                             icon=panel.ROW_ICONS.get(look, ("", "DOT"))[1])  # fmt: skip
            op.key, op.ident, op.action = item.list_key, item.ident, action


def _select_only(ctx, objs, active=None) -> None:
    """Select these objects in the viewport (and so the Outliner), the first active."""
    objs = [o for o in objs if o is not None]
    if not objs:
        return
    for o in ctx.selected_objects:
        o.select_set(False)
    for o in objs:
        try:
            o.select_set(True)
        except RuntimeError:  # hidden or not in the view layer
            pass
    ctx.view_layer.objects.active = active or objs[0]


def select_in_view(ctx, key, ident) -> None:
    """RDG request 0.8.6: an item chosen in a list is selected in the viewport and the Outliner
    too. An Area or an Alignment: its object, with only its spline's points selected (Tab to edit
    it); a TIN: its objects, its collection made the active one."""
    from .ridge_core import grading

    if key == "operations":
        el = SESSION.project.model.by_guid(ident)
        kind = grading.kind_of(el)
        if kind is not None:
            role = "areas" if kind == grading.AREA else "linears"
            # (0.105.34: its own object, by its id: selected, its points too, ready for Tab)
            obj = next((o for o in bpy.data.objects if o.get("ridge_kind") == role and o.type == "CURVE"
                        and o.get("ridge_guid") == ident), None)  # fmt: skip
            if obj is not None:
                for sp in obj.data.splines:
                    if sp.type == "BEZIER":
                        for q in sp.bezier_points:
                            q.select_control_point = True
                    else:
                        for q in sp.points:
                            q.select = True
                _select_only(ctx, [obj])
            return
        lc = _tin_layer_collection(ident)
        if lc is not None:
            ctx.view_layer.active_layer_collection = lc
            _select_only(ctx, list(lc.collection.all_objects))
        return
    if key == "objects":
        _select_only(ctx, [_object_for(ident, "object")])
    elif key == "point_clouds":
        _select_only(ctx, [_object_for(ident, "pointcloud")])
    elif key == "plants":  # its plants (Fen 261125: picking it selects them; no "Select these plants")
        objs = _plants_of(ident)
        if not objs:
            # 0.105.25 (Fen 261222: "thats how Id like all lists to work. IN blender select the geometry ... Right
            # now plants dont seem to be working that way": a species' row selected its plants, one plant's own row
            # nothing): the plant itself
            one = next((o for o in SESSION.plant_objects() if o.get("ridge_guid") == ident), None)
            objs = [one] if one is not None else []
        SESSION.plants.list_selected_plants([o.get("ridge_guid") for o in objs])  # (the list never follows its own)
        _select_only(ctx, objs)
    elif key == "context":
        _select_only(ctx, _context_objects(ident))
    elif key == "buildings":
        # 0.105.15 (Fen 261222: "Under structures, selecting a building in the list doesn't select it in the viewport
        # and layers - needs to"): every part of it, as its Select its objects button does
        said = _select_building(ctx, ident)
        if said.startswith("None"):  # (0.105.23: never silently nothing: why it could not be selected)
            _note(f"{said}: is Structures switched on, and the building's eye open?")
    elif key == "clearing":  # (0.100.0) its outline, ready for Tab
        from . import display

        obj = display.clearing_object(ident)
        if obj is not None:
            _select_only(ctx, [obj])
    elif key in ("ponds", "plans", "work_areas", "sections"):
        # 0.99.0 (Fen 261220: "when I click the list item under the water tab, it does not select the outline ...
        # a general rule is that whenever something is selected in a list, it should be selected in the viewport and
        # the layers"): the standard lists' outlines and lines
        from . import plan_view, pond_view, section_view, work_area

        obj = {"ponds": lambda: pond_view.outline_object(SESSION, ident),
               "plans": lambda: plan_view.outline_object(SESSION, ident),
               "work_areas": lambda: work_area.outline_object(SESSION, ident),
               "cloud_hidden": lambda: _cloud_hidden_outline(ident),
               "sections": lambda: section_view.object_of(ident)}[key]()  # fmt: skip
        if obj is not None:
            _select_only(ctx, [obj])
    elif key == "planting_areas":  # its boundary, ready for Tab (Fen 261130)
        from . import planting_view

        _select_only(
            ctx, [o for o in planting_view.objects_of(ident) if o.get("ridge_kind") == planting_view.OUTLINE]
        )


def _selected(key):
    def update(self, ctx):
        if _SYNCING[0]:
            return
        before, now = LAST.get(key), current(key)
        LAST[key] = now
        held = _held() if key in MULTI and not _KEEP_MORE[0] else None
        if held is not None and before and before != now:  # (0.102.0) Shift or Ctrl/Cmd held: several
            several(key, before, now, *held)
            n = len(picked(key))
            if n > 1:
                from .ridge_core import panel

                _note(panel.several_selected(n, key in EYES, key == "operations", True))
        elif not _KEEP_MORE[0]:  # (0.39) a row picked by its name: it alone is selected
            MORE.pop(key, None)
        if key == "assemblies" and SESSION.project is not None:  # 0.33 (Fen 261206): the edited one stays
            coll = getattr(ctx.window_manager, f"ridge_list_{key}")
            i = getattr(ctx.window_manager, f"ridge_list_{key}_index")
            if 0 <= i < len(coll):
                show, said = SESSION.assemblies.assembly_may_show(coll[i].ident)
                if show != coll[i].ident:
                    _note(said)
                    select("assemblies", show)
                    return
                SESSION.assemblies.assembly_picked(coll[i].ident)
                sync_list("assemblies")  # (the "(editing)" mark gone from one closed quietly)
        # (0.24.1, Fen 261204: picking a row only selects it; its caret opens or closes it, so a
        # click no longer refills the whole list)
        sync_options(key)
        if key in ("plants", "plant_species"):
            SESSION.species_from = key  # (Plant Visualization shows the species last picked, in either list)
            sync_options("plant_library")  # (Plant Visualization shows the picked species: 0.18.6, 0.81.0)
            sync_list("forest_mix")  # (0.105.21, Fen 261222: a Forest's mix showed empty until it was changed)
        coll = getattr(ctx.window_manager, f"ridge_list_{key}")
        i = getattr(ctx.window_manager, f"ridge_list_{key}_index")
        if 0 <= i < len(coll) and SESSION.project is not None and not _FROM_VIEW[0]:
            try:
                select_in_view(ctx, key, coll[i].ident)
            except Exception as ridge_error:  # selecting is a convenience: never stop the list
                ridge_log.caught(ridge_error, "lists.select_in_view")
        if key == "hardscape" and SESSION.project is not None:
            sync_list("hardscape_stations")  # the picked hardscape's own stations (0.18)
        if key == "xsections" and SESSION.project is not None:
            sync_list("xsection_pieces")  # the picked cross-section's pieces (0.34)
        if key in ("hardscape", "planting_areas") and SESSION.project is not None:
            # 0.30 (Fen 261205): the assembly it is built with is the one picked in the assemblies list
            coll = getattr(ctx.window_manager, f"ridge_list_{key}")
            i = getattr(ctx.window_manager, f"ridge_list_{key}_index")
            aid = SESSION.assemblies.assembly_of_selected(coll[i].ident) if 0 <= i < len(coll) else ""
            if aid and current("assemblies") != aid:
                try:
                    select("assemblies", aid)
                except Exception as ridge_error:  # (a convenience: never stop the list)
                    ridge_log.caught(ridge_error, "picking its assembly")
        if key == "planting_areas" and SESSION.project is not None:
            sync_list("area_mix")  # the picked area's plants (0.18.6)
        if key == "cad" and SESSION.project is not None:
            sync_list("cad_layers")  # the picked drawing's own layers (0.19)
        if key == "buildings" and SESSION.project is not None:
            sync_list("linked_layers")  # a linked model's layers (0.46)
        if key == "operations" and SESSION.project is not None:  # the rail preview follows the selection
            sync_list("stations")  # the picked Linear's stations
            sync_list("vertices")  # and its vertices (0.33.4)
            sync_list("inside_list")  # or the picked Area's spots and break lines (0.68.0)
            sync_list("sides_list")  # and those on its sides (0.80.0)
            update_rail_pick()
            from . import preview_now

            preview_now()

    return update


_FROM_VIEW = [False]  # the list is following the view's selection (it must not select back)


def follow_view_selection() -> bool:
    """The plant made active in the 3D view picked in the Plantings list, its type and species
    opened (0.26, Fen 261204: "can selecting a plant in the viewport select it in the plant list?").
    Called when the view's active object changes. Returns whether the list's pick changed."""
    if SESSION.project is None:
        return False
    obj = bpy.context.view_layer.objects.active
    if obj is None or not obj.select_get():
        return False
    if obj.get("ridge_kind") != "plant":
        return _follow_other(obj)
    chosen = [o.get("ridge_guid") for o in bpy.context.selected_objects if o.get("ridge_kind") == "plant"]
    guid = SESSION.plants.plant_to_follow(chosen, obj.get("ridge_guid"))  # (None: what the list itself selected)
    if not guid or current("plants") == guid:
        return False
    _FROM_VIEW[0] = True
    try:
        if SESSION.plants.reveal_plant(guid):
            sync_list("plants")
        ok = select("plants", guid)
    finally:
        _FROM_VIEW[0] = False
    if ok:
        _show_section("planting")
    for w in bpy.context.window_manager.windows if bpy.context.window_manager else ():
        for a in w.screen.areas:
            if a.type == "VIEW_3D":
                a.tag_redraw()
    return ok


def _show_section(key) -> None:
    """The tab a section is in, picked, so what was picked in the view has its settings up (0.105.25, Fen 261222:
    "Selecting a plant in the viewport in blender should open up the plants tab and go to the item in the list so
    its settings are up. Same with buildings, etc")."""
    from .ridge_core import panel

    try:
        wm = bpy.context.window_manager
        tab = panel.tab_of(key)
        if tab and getattr(wm, "ridge_tab", tab) != tab:
            wm.ridge_tab = tab
    except Exception as e:  # a convenience: never in the way
        ridge_log.caught(e, f"showing the tab of {key}")


def _view_lists() -> tuple:
    """(an object's kind, its list, its section, where its row's id is kept on it): what a click in the view picks in
    the panel, besides plants."""
    from . import display, scan_view

    return (
        (scan_view.PART, "buildings", "structures", scan_view.BUILDING),
        ("hardscape", "hardscape", "hardscape", "ridge_guid"),
        ("retaining_wall", "hardscape", "hardscape", "ridge_row"),
        (display.CLEARING, "clearing", "clearing", "ridge_guid"),
        ("object", "objects", "objects", "ridge_guid"),
        ("pointcloud", "point_clouds", "point_clouds", "ridge_guid"),
        ("context", "context", "context", "ridge_layer"),
    )


def _follow_other(obj) -> bool:
    """A building, a hardscape, a clearing, an object, a point cloud or a context layer made active in the view
    picked in its list, its tab shown (0.105.25). Returns whether the list's pick changed."""
    kind = obj.get("ridge_kind")
    for want, key, section, where in _view_lists():
        if kind != want:
            continue
        ident = obj.get(where)
        if not ident:
            return False
        if current(key) == ident:
            _show_section(section)
            return False
        _FROM_VIEW[0] = True
        try:
            ok = select(key, str(ident))
        finally:
            _FROM_VIEW[0] = False
        if ok:
            _show_section(section)
        return ok
    return False


_BUS = object()  # the owner of Ridge's subscription to the view's active object


def watch_view_selection() -> None:
    """Blender tells Ridge when the active object changes (again after a file is opened)."""
    bpy.msgbus.clear_by_owner(_BUS)

    def changed():
        try:
            follow_view_selection()
        except Exception as e:  # a convenience: never in the way, never silent
            ridge_log.caught(e, "following the view's selection in the Plantings list")

    bpy.msgbus.subscribe_rna(key=(bpy.types.LayerObjects, "active"), owner=_BUS, args=(), notify=changed,
                             options={"PERSISTENT"})  # fmt: skip


SELECTED = "ridge_selected"  # on the scene: each list's picked row, kept with the .blend (0.35)
PICKED = ("operations", "sections", "soils", "hardscape", "planting_areas", "context", "cad", "point_clouds",
          "clearing", "buildings", "assemblies", "xsections", "analyses", "plant_species")  # fmt: skip


def remember_selection() -> None:
    """Each list's picked row written on the scene, so the .blend keeps it (0.35, Fen 261207: "Id really like to
    make sure ALL visibility settings get saved with the file ... everything is set to exactly where it was")."""
    import json

    if SESSION.project is None:
        return
    picked = {}
    for key in PICKED:
        try:
            ident = current(key)
        except Exception:  # noqa: BLE001 (a list not there in this session: left out)
            ident = None
        if ident:
            picked[key] = ident
    bpy.context.scene[SELECTED] = json.dumps(picked, sort_keys=True)


def restore_selection() -> None:
    """Once for each opening of a project: the rows that were picked when the .blend was saved, picked again (the
    view's own selection left alone)."""
    import json

    if SESSION.project is None or getattr(SESSION, "_selection_restored", None) is SESSION.project:
        return
    SESSION._selection_restored = SESSION.project
    try:
        picked = json.loads(bpy.context.scene.get(SELECTED) or "{}")
    except ValueError:
        return
    was = _FROM_VIEW[0]
    _FROM_VIEW[0] = True  # (the lists only: nothing selected in the view by it)
    try:
        for key, ident in picked.items():
            if key in PICKED:
                try:
                    select(key, ident)
                except Exception as e:  # never silently, never in the way of opening
                    ridge_log.caught(e, f"picking the row of {key} that was picked when the file was saved")
    finally:
        _FROM_VIEW[0] = was


def select(key, ident) -> bool:
    """Pick ident in a list (after it was added, or an iteration's copy took its place)."""
    wm = bpy.context.window_manager
    if key == "plants" and SESSION.project is not None and SESSION.plants.reveal_plant_row(ident):
        sync_list("plants")  # (0.29: its type opened, so a row the app picks itself is there to pick)
    _fill(wm, key)
    coll = getattr(wm, f"ridge_list_{key}", None)
    for k, it in enumerate(coll or ()):
        if it.ident == ident:
            setattr(wm, f"ridge_list_{key}_index", k)
            return True
    return False


def current(key):
    wm = bpy.context.window_manager
    if key == "plant_library":  # the species last picked: in Lib › Plants (0.81.0) or the plants list (0.23)
        if getattr(SESSION, "species_from", "plants") == "plant_species":
            return current("plant_species") or SESSION.plants.species_of_row(current("plants"))
        row = current("plants")
        return SESSION.plants.species_of_row(row) if row else current("plant_species")  # (a type row: none)
    if key == "plant_filter":
        return "filter"
    if key == "office_library":
        return "library"
    if key == "plant_defaults":
        return getattr(wm, "ridge_defaults_type", "") or "Tree"
    if key == "elevation_colours":
        return "elevation"
    coll = getattr(wm, f"ridge_list_{key}", None)
    i = getattr(wm, f"ridge_list_{key}_index", -1)
    return coll[i].ident if coll is not None and 0 <= i < len(coll) else None


def _fill(wm, key):
    """(Its rows' values set quietly: a swatch or an eye set here is no change by the person:
    Fen 261201, a slope class's swatch refilled the list from its own update, without end.)"""
    was = _SYNCING[0]
    _SYNCING[0] = True
    try:
        _fill_rows(wm, key)
    finally:
        _SYNCING[0] = was


def _fill_rows(wm, key):
    keep = current(key)
    if key == "stations" and SESSION.station_pick:  # a station just added or changed: picked
        keep = SESSION.station_pick
    if key == "vertices" and SESSION.vertex_pick:  # a vertex just changed: still picked
        keep = SESSION.vertex_pick
    coll = getattr(wm, f"ridge_list_{key}")
    coll.clear()
    for it in _items_raw(key):
        row = coll.add()
        row.name, row.ident, row.list_key = it.label, it.id, key
        row.info, row.error, row.kind = it.info, it.error, it.kind
        row.prefix, row.title, row.renamable, row.tag = it.prefix, it.name, it.renamable, it.tag
        row.level, row.caret = it.level, it.caret
        row.note = it.note
        row.suffix = getattr(it, "suffix", "")
        row.own = bool(getattr(it, "own", False))
        row.has_check = it.on is not None
        row.on = bool(it.on)
        row.has_eye = it.shown is not None
        row.actions = ";".join(f"{a}:{ic}" for a, ic, _tip in getattr(it, "actions", ()) or ())
        if key in ("slope_breaks", "cad_layers") and it.note.startswith("#"):
            from .ridge_core import slope

            row.colour = slope.rgb(it.note)
        row.shown = bool(it.shown)
    idx = next((n for n, r in enumerate(coll) if r.ident == keep), 0 if len(coll) else -1)
    setattr(wm, f"ridge_list_{key}_index", idx)


def sync_list(key):
    """Refill one list (the stations, when another Alignment is picked or a station changes)."""
    wm = bpy.context.window_manager
    if wm is None or not hasattr(wm, f"ridge_list_{key}"):
        return
    _SYNCING[0] = True
    try:
        _fill(wm, key)
    finally:
        _SYNCING[0] = False
    sync_options(key)


def sync():
    """Refill every list from Ridge Core (call outside drawing: after a view rebuild)."""
    wm = bpy.context.window_manager
    if wm is None or not hasattr(wm, "ridge_list_operations"):
        return
    _SYNCING[0] = True
    try:
        for key in LISTS:  # (operations first: the stations are the picked Linear's)
            _fill(wm, key)
    finally:
        _SYNCING[0] = False
    for key in LISTS + FORMS:
        sync_options(key)
    if SESSION.project is not None:  # the selected operation's rails (redrawn only if they changed)
        update_rail_pick()
        from . import preview_now

        preview_now()


# ---------------------------------------------------------------------- options


def prop_name(f) -> str:
    """The Blender property a field is drawn with. Fields share a property by key, except a choice
    whose choices differ between kinds (an Area's Heights has Plane; an Alignment's has not): each
    set of choices after the first has its own property."""
    from .ridge_core import panel

    if f.type != "choice" or not f.choices:
        return f.key
    sets = []
    for group in panel.FIELDS.values():
        for g in group:
            if g.key == f.key and g.type == "choice" and g.choices and tuple(g.choices) not in sets:
                sets.append(tuple(g.choices))
    k = sets.index(tuple(f.choices)) if tuple(f.choices) in sets else 0
    return f.key if k == 0 else f"{f.key}_{k + 1}"


# a field whose choices change, by the list or form it is drawn in (the same field in two places)
LIST_CHOICES = {
    ("forest_mix", "plant"): "RIDGE_MT_choice_forest_mix_plant",  # (0.102.0) a Forest's species
    # (0.105.23, Fen 261222: a tree's Species was never drawn in Blender: it had no control)
    ("plants", "Species"): "RIDGE_MT_choice_plants_Species",
    ("clearing", "ClearingPhase"): "RIDGE_MT_choice_clearing_ClearingPhase",  # (0.31: the project's phases)
    ("buildings", "BuildingDemolished"): "RIDGE_MT_choice_buildings_BuildingDemolished",  # (0.32: the phases)
    ("buildings", "BuildingBuilt"): "RIDGE_MT_choice_buildings_BuildingBuilt",  # (0.105.30: the phases)
    ("plants", "GroundTreatment"): "RIDGE_MT_choice_plants_GroundTreatment",  # (0.29: the planting bed)
    ("plant_defaults", "GroundTreatment"): "RIDGE_MT_choice_plant_defaults_GroundTreatment",
    ("sections", "against"): "RIDGE_MT_choice_sections_against",  # a section's Cut/Fill (0.29)
    ("assembly_layers", "Material"): "RIDGE_MT_choice_assembly_layers_Material",  # (0.44: the project's own too)
    ("habitat", "PoolLayer"): "RIDGE_MT_choice_habitat_PoolLayer",  # (0.47: the context layers)
    ("phases", "start"): "RIDGE_MT_choice_phases_start",  # (0.45: what a phase starts from)
    ("spots", "op"): "RIDGE_MT_choice_spots_op",  # (0.45: a spot's terrain operation)
    ("spots", "at"): "RIDGE_MT_choice_spots_at",  # (0.45: its vertex or station)
    ("hardscape", "FromStation"): "RIDGE_MT_choice_hardscape_FromStation",  # (0.46: stairs in an Alignment)
    # (0.59.0: a Freestanding wall's benches: the basic bench or a cross-section; a station's from it on)
    ("operations", "WallBehindSection"): "RIDGE_MT_choice_operations_WallBehindSection",
    ("operations", "WallFrontSection"): "RIDGE_MT_choice_operations_WallFrontSection",
    ("stations", "wall_behind_section"): "RIDGE_MT_choice_stations_wall_behind_section",
    ("stations", "wall_front_section"): "RIDGE_MT_choice_stations_wall_front_section",
    ("hardscape", "ToStation"): "RIDGE_MT_choice_hardscape_ToStation",
    # (0.105.30, Fen 261223: "no vehicles show up as options for the alignment": Lib's vehicles, which change)
    ("operations", "Vehicle"): "RIDGE_MT_choice_operations_Vehicle",
}
DYNAMIC_CHOICES = {
    "boundary": "RIDGE_MT_tin_boundary",
    "vertex": "RIDGE_MT_station_vertex",
    "section": "RIDGE_MT_station_section",
    "Profile": "RIDGE_MT_profile",
    "TargetLine": "RIDGE_MT_target_line",
    "Follows": "RIDGE_MT_hardscape_follows",
    **{f"Plant{k}": f"RIDGE_MT_area_plant{k}" for k in range(1, 5)},  # a Planting Area's mix (0.14)
    "plant": "RIDGE_MT_choice_area_mix_plant",  # a plant of a Planting Area's mix list (0.18.6)
    "against": "RIDGE_MT_choice_analyses_against",  # what an analysis measures against (0.18.5)
    # an analysis's Area, Baseline and Balance box: From selection or a context layer (0.22, Fen 261203)
    "area_from": "RIDGE_MT_choice_analyses_area_from",
    "baseline_from": "RIDGE_MT_choice_analyses_baseline_from",
    "bal_box_from": "RIDGE_MT_choice_analyses_bal_box_from",
    "MeshMaterial": "RIDGE_MT_cloud_material",  # a point cloud mesh's material (0.18.6): the file's
}  # drawn as menus (their choices change)


def _icon(*names) -> str:
    """The first of names this Blender has (0.105.30: 5.3 renamed SEQUENCE_COLOR_04 to STRIP_COLOR_04, and a row
    with a setting of its own stopped the whole section drawing); "NONE" when it has none of them."""
    have = bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys()
    return next((n for n in names if n in have), "NONE")


OWN_ICON = _icon("STRIP_COLOR_04", "SEQUENCE_COLOR_04")  # a setting set for this one: a green mark (0.83.0)

NO_CHOICE = "RIDGE_NONE"  # a choice's "" in its Blender property (see _field_props)


def _field_props():
    """Properties for every option field in ridge_core.panel.FIELDS (plus Follow ground)."""
    from .ridge_core import panel

    out = {}
    fields = [f for group in panel.FIELDS.values() for f in group]
    for f in fields:
        name = prop_name(f)
        listed = {k for _list, k in LIST_CHOICES}  # (a menu where it is drawn: no property)
        if name in out or f.key in DYNAMIC_CHOICES or f.key in listed or f.type in ("button", "note"):
            continue
        upd = _option_changed(f.key, name)
        if f.type == "date":  # a month and a day, no year (0.22, Fen 261203: "just a text box")
            months = [("0", "—", "None")] + [(str(i + 1), m, "") for i, m in enumerate(panel.MONTHS)]
            out[name + "_month"] = EnumProperty(name="Month", description=f.tip, items=months,
                                                update=undo.marks(_date_changed(f.key, name)))  # fmt: skip
            out[name + "_day"] = IntProperty(name="Day", description=f.tip, min=1, max=31, default=1,
                                             update=undo.marks(_date_changed(f.key, name)))  # fmt: skip
            continue
        if f.type == "bool":
            out[name] = BoolProperty(name=f.label, description=f.tip, update=undo.marks(upd))
        elif f.type == "str":
            out[name] = StringProperty(name=f.label, description=f.tip, update=undo.marks(upd))
        elif f.type == "color":  # (0.18.7)
            out[name] = FloatVectorProperty(
                name=f.label,
                description=f.tip,
                subtype="COLOR_GAMMA",
                size=3,
                min=0.0,
                max=1.0,
                update=undo.marks(upd),
            )
        elif f.type == "choice":  # a dropdown; Blender's own search opens when the list is long
            # (0.42: Blender takes an item with no identifier for a separator, so a choice whose value is ""
            # ("(inherited)", "None") could never be picked or shown: it is NO_CHOICE in the property)
            out[name] = EnumProperty(
                name=f.label, description=f.tip, update=undo.marks(upd),
                items=[(str(k) if str(k) else NO_CHOICE, label, "") for k, label in f.choices],
            )  # fmt: skip
        else:
            out[name] = FloatProperty(
                name=f.label,
                description=f.tip,
                soft_min=f.min,
                soft_max=f.max,
                step=f.step * 100,
                precision=f.decimals,
                update=undo.marks(upd),
            )
            if f.unit == "L":  # 0.56.5 (Fen 261213): feet or inches beside each length
                out[name + LENGTH_SMALL] = FloatProperty(
                    name=f.label,
                    description=f.tip,
                    soft_min=f.min * 100.0 if f.min < 0 else f.min * 12.0,
                    soft_max=f.max * 100.0,
                    step=25,
                    precision=f.decimals,
                    get=_small_get(name),
                    set=_small_set(name),
                )
                out[name + LENGTH_UNIT] = EnumProperty(
                    name="Unit",
                    description="Type this length in the project's unit or the small one (kept with the project)",
                    items=_length_unit_items,
                    get=_unit_get(f.key),
                    set=_unit_set(f.key),
                    update=undo.marks(lambda self, ctx: None),
                )
    return out


LENGTH_SMALL, LENGTH_UNIT = "_small", "_unit"  # (a length's property in inches, and its pulldown)


def _small_factor() -> float:
    from .ridge_core import inputunits

    return inputunits.small_factor(SESSION.project)


def _small_get(name):
    return lambda self: float(getattr(self, name)) * _small_factor()


def _small_set(name):
    def set_(self, value):
        setattr(self, name, float(value) / _small_factor())  # (its own update stores it, in feet)

    return set_


def _length_unit_items(self, ctx):
    from .ridge_core import inputunits

    big, small = inputunits.units(SESSION.project)
    return [(big, big, f"Typed in {big}"), (small, small, f"Typed in {small}")]


def _unit_get(key):
    def get(self):
        from .ridge_core import inputunits

        return 1 if SESSION.project is not None and inputunits.factor(SESSION.project, key) != 1.0 else 0

    return get


def _unit_set(key):
    def set_(self, index):
        from .ridge_core import inputunits

        if SESSION.project is not None:
            SESSION.hardscape.set_input_unit(key, inputunits.units(SESSION.project)[1 if index else 0])
            from . import ui

            ui.changed()

    return set_


def length_shown(opts, f) -> tuple:
    """(the property to draw a length with: in the project's unit or the small one, its pulldown's) or None."""
    name = prop_name(f)
    if f.unit != "L" or not hasattr(opts, name + LENGTH_UNIT):
        return None
    small = getattr(opts, name + LENGTH_UNIT) not in ("ft", "m")
    return (name + LENGTH_SMALL if small else name), name + LENGTH_UNIT


def _date_changed(field, name):
    def update(self, ctx):
        from .ridge_core import panel

        if _SYNCING[0]:
            return
        key, ident = self.list_key, self.ident
        if key and ident:
            set_option(key, ident, field, panel.date_value(int(getattr(self, name + "_month")),
                                                           getattr(self, name + "_day")))  # fmt: skip

    return update


def _option_changed(field, name=None):
    def update(self, ctx):
        if _SYNCING[0]:
            return
        key, ident = self.list_key, self.ident
        if key and ident:
            value = getattr(self, name or field)
            set_option(key, ident, field, "" if value == NO_CHOICE else value)

    return update


RidgeOptions = type(
    "RidgeOptions",
    (bpy.types.PropertyGroup,),
    {"__annotations__": {"list_key": StringProperty(), "ident": StringProperty(), **_field_props()}},
)


def _prop_value(f, value):
    """A field's value as its Blender property takes it."""
    if f.type == "bool":
        return bool(value)
    if f.type == "choice":
        return str(value) if str(value) else NO_CHOICE
    if f.type == "str":
        return str(value)
    if f.type == "color":  # "#rrggbb" → (r, g, b) (0.18.7)
        from .ridge_core import slope

        return slope.rgb(str(value))
    return float(value)


def sync_options(key):
    """Put the selected item's option values into its options property group."""
    from .ridge_core import panel

    wm = bpy.context.window_manager
    opts = getattr(wm, f"ridge_options_{key}", None)
    if opts is None:
        return
    ident = current(key)
    _SYNCING[0] = True
    try:
        opts.list_key, opts.ident = key, ident or ""
        view = options(key, ident) if ident and SESSION.project is not None else None
        if view is not None:  # (None: an item no longer in the file)
            for f, value in view.fields:
                if f.type == "date" and hasattr(opts, prop_name(f) + "_month"):
                    month, day = panel.date_parts(value)
                    setattr(opts, prop_name(f) + "_month", str(month))
                    if month:
                        setattr(opts, prop_name(f) + "_day", day)
                    continue
                if not hasattr(opts, prop_name(f)) or value is None:
                    continue
                if f.type == "color" and not str(value).strip():
                    continue  # (no colour yet, e.g. a plant's bloom colour: the picker's own until one is picked)
                try:
                    setattr(opts, prop_name(f), _prop_value(f, value))
                except Exception as e:  # (one field that can't be shown leaves the others shown)
                    print(f"Ridge: option {f.key} unavailable: {e}")
    except Exception as e:  # never let a stale selection break drawing
        print(f"Ridge: options unavailable: {e}")
    finally:
        _SYNCING[0] = False


ADD = {  # what + does in each list (Blender has no open layers: the point clouds' + is QGIS's only)
    "objects": "ridge.add_to_ridge_entourage",
    "context": "ridge.add_context_hint",
    "plants": "ridge.add_plant_kind",  # 0.18 (Fen 261125: "a normal + sign to add a normal plant")
}
OPEN = {  # the file icon: pick a file to add (RDG request 0.8.5)
    "plants": "ridge.import_landfx",
    "point_clouds": "ridge.add_point_cloud",
    "cad": "ridge.link_cad",  # (0.19)
}


def draw(
    layout, ctx, key, add_menu=None, move=True, remove=True, rows=5, add_operator=None, caret="", after_list=None
):
    """The list (toolbar: + − ▲ ▼ as in QGIS; column headers; the list) and the selected
    item's options. Blender's lists can't be dragged to reorder or have movable columns: ▲ ▼
    do the reordering here. With caret, the list sits under a sub-section of that name (Terrain
    Operations' "Operations", Fen 261123) and the options below it."""
    outer = layout
    if caret:
        header, body = layout.panel(f"ridge_list_{key}_caret", default_closed=False)
        header.label(text=caret)
        layout = body
    if layout is not None:
        _draw_list(layout, ctx, key, add_menu, move, remove, rows, add_operator)
        if after_list is not None:  # (0.83.0: Planting's Place by clicking, just under the list)
            after_list(layout)
    from .ridge_core import panel

    if caret and key in panel.CARET_HOLDS_OPTIONS:
        # 0.35 (Fen 261207): the picked item's settings, buttons and Advanced inside the list's own caret (closed:
        # none of them drawn); its Stations and Vertices keep their own carets after it
        # (0.42, Fen 261209: a drawing's own layers are inside the CAD caret too: "the CAD settings should all go
        # under the CAD carrot"; closed, nothing of it is drawn)
        if key == "operations":
            _draw_options(layout, ctx, key, subs_in=outer)
        elif layout is not None:
            _draw_options(layout, ctx, key)
        return
    own = panel.OPTIONS_CARETS.get(key)
    if own:  # its options under a caret of their own (0.25, Fen 261204)
        header, body = outer.panel(f"ridge_list_{key}_options", default_closed=False)
        header.label(text=panel.LABELS[own])
        if body is not None:
            _draw_options(body, ctx, key)
        return
    _draw_options(outer, ctx, key)


def has_top_eye(wm, key) -> bool:
    """The eye at a list's top (0.102.0, Fen 261220: "Structures also doesnt have an eye at the top ... that should
    be there in all lists"): every list whose rows have an eye."""
    return key in EYES or any(r.has_eye for r in getattr(wm, f"ridge_list_{key}", None) or ())


def _draw_list(layout, ctx, key, add_menu, move, remove, rows, add_operator):
    from .ridge_core import panel

    wm = ctx.window_manager
    # the toolbar, the column headers and the list read as one block (Fen 261123): one box for all
    # three. The toolbar (RDG request 0.8.5): + and Open at the left, ▲ ▼, the bin at the right;
    # each button's hover text from the shared panel description
    frame = layout.box().column(align=True)
    bar = frame.row(align=True)
    left = bar.row(align=True)
    add_operator = add_operator or ADD.get(key)
    if add_menu:
        left.menu(add_menu, text="", icon="ADD")
    elif add_operator:
        left.operator(add_operator, text="", icon="ADD")
    if OPEN.get(key):
        left.operator(OPEN[key], text="", icon="FILE_FOLDER")
    if move:
        op = left.operator("ridge.list_move", text="", icon="TRIA_UP")
        op.key, op.step = key, -1
        op = left.operator("ridge.list_move", text="", icon="TRIA_DOWN")
        op.key, op.step = key, 1
    if has_top_eye(wm, key):  # show all / none, at the end of the icons (Fen 261125; 0.102.0: every list with eyes)
        left.operator("ridge.list_show_all", text="", icon="HIDE_OFF").key = key
    if key in panel.EDIT_LISTS:  # 0.59.0: the selected one into Edit Mode, after the other icons
        left.operator("ridge.list_edit", text="", icon="EDITMODE_HLT").key = key
    if remove:
        right = bar.row(align=True)
        right.alignment = "RIGHT"
        right.operator("ridge.list_remove", text="", icon="TRASH").key = key
    layout = frame
    # 0.45 (Fen 261210): over every list, the type pulldown (left half) and the search (right half)
    frow = layout.row(align=True)
    half = frow.split(factor=0.5, align=True)
    half.prop(wm, f"ridge_kind_{key}", text="")
    half.prop(wm, f"ridge_find_{key}", text="", icon="VIEWZOOM")
    head = layout.row(align=True)
    head.enabled = False  # a header, like the QGIS list's
    info, name, show, run = panel.headers(key)
    r2 = head.row(align=True)
    if key in DOTS:  # (over the rows' selection dots)
        r2.label(text="", icon="BLANK1")
    sub = r2.row(align=True)
    sub.alignment = "RIGHT"
    sub.ui_units_x = info_units(key)
    sub.label(text=info)
    if key in panel.TAGGED_LISTS:
        t = r2.row(align=True)
        t.ui_units_x = TAG_UNITS
        t.label(text=panel.tag_header(key))
    r2.label(text=name)
    if key in panel.NOTE_HEADERS:
        n = r2.row(align=True)
        n.ui_units_x = NOTE_UNITS
        n.label(text=panel.NOTE_HEADERS[key])
    eye = key in EYES
    for text, on in ((show, eye), (run, key == "operations")):
        if on:
            c = r2.row(align=True)
            c.ui_units_x = 1.6
            c.label(text=text)
    layout.template_list("RIDGE_UL_items", key, wm, f"ridge_list_{key}", wm, f"ridge_list_{key}_index", rows=rows)
    if key in MULTI and MORE.get(key):
        n = len(picked(key))
        if n > 1:
            layout.label(text=panel.several_selected(n, key in EYES, key == "operations", remove), icon="RADIOBUT_ON")


def operation_tools(layout):
    """Rail Preview (with its scope) and Station Labels: above the Operations caret, always there (0.42, Fen
    261209: "so theyre always visible"; under the list, they went with the picked row). The Vertex Labels button
    is gone with the Vertices list: a station at every vertex is labeled as a station."""
    from .ridge_core import panel

    if SESSION.project is None:
        return
    row = layout.row(align=True)
    row.operator("ridge.rail_preview", text=panel.LABELS["rail_toggle"], icon="IPO_EASE_IN_OUT",
                 depress=SESSION.rails.rail_preview_on).mode = "precise"  # fmt: skip
    row.prop(bpy.context.scene, "ridge_rail_scope", text="")  # (0.34: selected, or every one shown)
    row.operator(
        "ridge.station_labels",
        text=panel.LABELS["station_labels"],
        icon="FONT_DATA",
        depress=SESSION.station_labels_on,
    )  # fmt: skip (Fen 261122)
    row.operator(
        "ridge.grading_limit",
        text=panel.LABELS["grading_limit"],
        icon="MOD_OUTLINE",
        depress=SESSION.rails.grading_limit_on,
    )  # fmt: skip (0.60.2, Fen 261214)


def draw_options(layout, ctx, key, only=""):
    """The picked item's options drawn somewhere else than under its list: only its group `only`
    (Balance Cut and Fill Volumes, the picked analysis's Balance settings: 0.22, Fen 261203)."""
    _draw_options(layout, ctx, key, only=only)


def _draw_sublists(host, ctx, view) -> None:
    """An Alignment's Stations and Vertices, each a list under a caret of its own."""
    from .ridge_core import panel

    if getattr(view, "sublist", "") == "stations":  # a Linear's stations: a list like the others (Fen 261122)
        header, body = host.panel("ridge_stations", default_closed=False)
        header.label(text=panel.LABELS["stations"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "stations", add_menu="RIDGE_MT_add_station", move=False, rows=4)
    if "vertices" in getattr(view, "more_sublists", ()):  # its vertices (0.33.4, Fen 261207): closed at first
        header, body = host.panel("ridge_vertices", default_closed=True)
        header.label(text=panel.LABELS["vertices"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "vertices", move=False, remove=False, rows=5)


def _draw_options(layout, ctx, key, basic=False, only="", subs_in=None, keys=None, skip=()):
    """The selected item's options, below its list (basic: the HUD's, nothing Advanced: 0.16). subs_in: the layout
    its Stations and Vertices are drawn in, after everything else (0.35: the rest is inside the list's caret,
    layout, which is None while that caret is closed)."""
    wm = ctx.window_manager
    ident = current(key)
    if not ident or SESSION.project is None:
        return
    from . import ui

    try:  # remembered between redraws (an operation's took 60 ms: the carets jerked, Fen 261201)
        view = ui.memo(("options", key, ident, id(SESSION.project)), lambda: options(key, ident))
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "lists.draw")
        return
    if view is None:  # an item no longer in the file (Fen 0.10.1): nothing to show
        return
    from .ridge_core import panel

    if layout is None:  # (its caret is closed: only what has a caret of its own)
        if subs_in is not None:
            _draw_sublists(subs_in, ctx, view)
        return
    top = getattr(view, "buttons_top", [])
    if top:  # 0.33 (Fen 261206): Edit, Save (local), Save (office) … between the list and the rest
        row = layout.row(align=True)
        for action, label in top:
            op = row.operator("ridge.list_action", text=label)
            op.key, op.action = key, action
    if basic:
        from .ridge_core import hud

        view = hud.basic(view)
    if keys:  # (0.105.23: only these fields, e.g. a species' Name and Type just under its list)
        view = panel.only_keys(view, keys)
    elif skip:
        view = panel.without_keys(view, skip)
    if only:
        view = panel.only_group(view, only)
    elif key == "analyses":  # (its Balance settings: a sub-section of their own, 0.22)
        view = panel.without_group(view, panel.BALANCE_GROUP)
    elif key == "hardscape":  # 0.31 (Fen 261205): its Advanced drawn last, below the assemblies
        view = panel.without_group(view, "Advanced")
    opts = getattr(wm, f"ridge_options_{key}")
    # the split layout (Fen 261123; docs/ARCHITECTURE.md §9.3): labels at the left, right aligned,
    # controls at the right in one column of equal widths, sub-sections with a caret and a darker
    # box, and Advanced always at the bottom
    box = layout.column()
    box.use_property_split = True
    box.use_property_decorate = False
    text, hover = panel.one_line(view.summary)  # one line, the rest on hover (Fen 0.9.0)
    if text:
        info_line(box, text, detail=hover if hover != text else "")
    shown = {f.key: v for f, v in view.fields}
    length = getattr(view, "length", "ft")

    def fields_in(col, fields):
        col = col.column(align=True)
        besides = {}  # host key: [fields drawn on its line] (Fen 261130: the feather and its side)
        for f, _v in fields:
            if f.beside:
                besides.setdefault(f.beside, []).append(f)
        for f, v in fields:
            if f.beside or not panel.depends_met(f, shown):  # only the pertinent inputs (Fen 261122)
                continue
            look = f"ridge_season_look_{f.key[:-4].lower()}" if key == "seasons" and f.key.endswith("Look") else ""
            if look and hasattr(ctx.scene, look):
                # 0.97.0 (Fen 261219: "They should stay in the bio > seasons, and the material selections should be
                # updated to material selections vs the ridge only"): Ridge's textures and the .blend's materials
                split_row(col, panel.field_label(f, length)).prop(ctx.scene, look, text="")
                continue
            if f.type == "button":  # an action inside its section (Fen 261202)
                bc = col.column(align=True)
                bc.use_property_split = False
                op = bc.operator("ridge.list_action", text=panel.LABELS.get(f.key, f.label))
                op.key, op.action = key, f.key
                continue
            if f.type == "note":  # a line of status text inside its section
                info_line(col, str(v or ""))
                continue
            if f.type == "date" and hasattr(opts, prop_name(f) + "_month"):  # month, then day (0.22)
                row = split_row(col, panel.field_label(f, length))
                row.prop(opts, prop_name(f) + "_month", text="")
                day = row.row(align=True)
                day.enabled = getattr(opts, prop_name(f) + "_month") != "0"
                day.prop(opts, prop_name(f) + "_day", text="")
                continue
            if besides.get(f.key) and hasattr(opts, prop_name(f)):
                row = split_row(col, panel.field_label(f, length))
                row.prop(opts, prop_name(f), text=panel.box_text(f))  # (0.105.23: a row of named checkboxes)
                for g in besides[f.key]:
                    # (0.42: its unit in the box, it has no label of its own; only when its own condition holds)
                    if hasattr(opts, prop_name(g)) and panel.depends_met(g, shown):
                        row.prop(opts, prop_name(g), text=panel.box_text(g) or panel.field_unit(g, length))
                continue
            if f.heading:  # a heading inside the section ("Rails")
                col.separator()
                col.label(text=f.heading)
            menu = LIST_CHOICES.get((key, f.key)) or DYNAMIC_CHOICES.get(f.key)
            if menu:  # choices that change (a TIN's boundary, the profiles): a menu
                empty = {"vertex": "—", "MeshMaterial": "The points' own colors"}.get(f.key, "Automatic")
                text = dict(f.choices).get(v, str(v or empty))
                row = split_row(col, panel.field_label(f, length))
                row.menu(menu, text=text)
            elif length_shown(opts, f) is not None:  # 0.56.5: the number, then ft / in to its right
                shown_as, pulldown = length_shown(opts, f)
                row = split_row(col, f.label)
                row.prop(opts, shown_as, text="")
                row.prop(opts, pulldown, text="")
            elif hasattr(opts, prop_name(f)):
                if f.buttons:  # small icons beside it (Cross-section: + and the pencil)
                    row = split_row(col, panel.field_label(f, length))
                    row.prop(opts, prop_name(f), text="")
                else:
                    row = col.row(align=True)
                    row.prop(opts, prop_name(f), text=panel.field_label(f, length))
            elif f.type == "choice" and f.choices:
                # 0.105.31 (Fen 261223: "Under hardscape, where do I select an assembly for the hardscape?"): a
                # choice made for this item alone (a hardscape's Assembly: the project's assemblies) has no
                # property made when Ridge loads and no menu written for it, and was left out without a word. Any
                # such choice is a pulldown of its choices as they are now
                row = split_row(col, panel.field_label(f, length))
                # (0.105.39: a button that opens its choices; Blender's own pulldown asked for them too early)
                op = row.operator("ridge.pick_choice", text=dict(f.choices).get(v, str(v or "—")),
                                  icon=_icon("DOWNARROW_HLT", "TRIA_DOWN"))  # fmt: skip
                op.key, op.field, op.value = key, f.key, "__ask__"
            else:
                continue
            row.enabled = f.key not in getattr(view, "disabled", ())  # worked out: greyed (Fen 261122)
            if f.inherited:  # the level above's value: grey, and still editable (0.29, Fen 261205)
                row.active = False
            if f.own:  # 0.83.0 (Fen 261217): set for this one: a green mark (Blender's text has no colour)
                row.label(text="", icon=OWN_ICON)
            for action, _label in f.buttons:
                if action in panel.LIB_OF:  # (0.40) the pencil: to the Lib tab, this one selected
                    op = row.operator("ridge.go_lib", text="", icon=panel.FIELD_ICONS[action]["blender"])
                    op.section = panel.LIB_OF[action]
                    op.value = str(getattr(opts, prop_name(f), "") or "").replace(NO_CHOICE, "")
                elif action in ("profile_new", "profile_edit"):  # icons: a plus and a pencil (Fen 261123)
                    icon = panel.FIELD_ICONS[action]["blender"]
                    op = row.operator("ridge.profile", text="", icon=icon)
                    op.new = action == "profile_new"
                    op.station = current("stations") if key == "stations" else ""  # (a station's: Fen 261125)
                else:  # × (a value set here taken back: 0.23), … (a folder)
                    icon = "X" if action.startswith("clear:") else "FILE_FOLDER"
                    op = row.operator("ridge.list_action", text="", icon=icon, emboss=False)
                    op.key, op.action = key, action

    def section(title, fields):
        """A sub-section: Blender's own layout panel, closed at first (like QGIS's group box)."""
        header, col = box.panel("ridge_" + key + "_" + "".join(c for c in title.lower() if c.isalnum()),
                                default_closed=True)  # fmt: skip
        header.label(text=title)
        if col is not None:
            fields_in(col, fields)

    last = []
    for group, fields in panel.grouped(view.fields):
        if not group:
            fields_in(box, fields)
        elif panel.drawn_last(group):
            last.append((group, fields))
        else:
            section(group, fields)
    text, hover = panel.one_line(view.lines)
    if text:
        info_line(box, text, detail=hover if hover != text else "")
    buttons = [(a, label) for a, label in view.buttons if a != "profile_view"]  # (QGIS's own view)
    if buttons:
        col = box.column(align=True)
        col.use_property_split = False
        for action, label in buttons:
            if action in ("profile_new", "profile_edit"):  # a dialog of its own
                col.operator("ridge.profile", text=label).new = action == "profile_new"
                continue
            op = col.operator("ridge.list_action", text=label)
            op.key, op.action = key, action
    if getattr(view, "sublist", "") == "cad_layers":  # a drawing's own layers (0.19, Fen 261201)
        header, body = box.panel("ridge_cad_layers", default_closed=False)
        header.label(text=panel.LABELS["cad_layers"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "cad_layers", move=False, remove=False, rows=6)
    if getattr(view, "sublist", "") == "linked_layers":  # 0.46: a linked architect's model's layers
        header, body = box.panel("ridge_linked_layers", default_closed=False)
        header.label(text=panel.LABELS["linked_layers"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "linked_layers", move=False, remove=False, rows=6, add_operator="")
    if getattr(view, "sublist", "") == "cloud_hidden":  # (0.105.56) a point cloud's hidden areas, under a caret
        header, body = box.panel("ridge_cloud_hidden", default_closed=True)
        header.label(text=panel.LABELS["cloud_hidden"])
        if body is not None:
            draw(body, ctx, "cloud_hidden", add_menu="RIDGE_MT_add_cloud_hidden", move=False, rows=4)
    if getattr(view, "sublist", "") == "xsection_pieces":  # 0.34: a cross-section's pieces, outward in order
        header, body = box.panel("ridge_xsection_pieces", default_closed=False)
        header.label(text=panel.LABELS["xsection_pieces"])
        if body is not None:
            draw(body, ctx, "xsection_pieces", add_menu="RIDGE_MT_add_xsection_piece", move=True, rows=4)
        # 0.37 (Fen 261207: "profile preview", under Pieces; 261208: a picture, small or large)
        header, body = box.panel("ridge_xsection_preview", default_closed=False)
        header.label(text=panel.LABELS["xsection_preview"])
        if body is not None:
            from . import xsection_preview

            xsection_preview.draw(body, ctx, SESSION, current("xsections"))
    if key == "materials" and ident:  # 0.44 (Fen 261210): its preview, to scale
        from . import material_preview

        material_preview.draw(box, SESSION, ident)
    if getattr(view, "sublist", "") == "assembly_layers":  # 0.31: the edited assembly's layers, a real list
        header, body = box.panel("ridge_assembly_layers", default_closed=False)
        header.label(text=panel.LABELS["assembly_layers"])
        if body is not None:
            draw(body, ctx, "assembly_layers", add_operator="ridge.add_assembly_layer", move=True, rows=4)
    if getattr(view, "sublist", "") == "area_mix":  # a Planting Area's plants (0.18.6, Fen 261130)
        header, body = box.panel("ridge_area_mix", default_closed=False)
        header.label(text=panel.LABELS["area_mix"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "area_mix", add_operator="ridge.add_area_mix", move=False, rows=4)
    if getattr(view, "sublist", "") == "forest_mix":  # a Forest's species and shares (0.102.0, Fen 261220)
        header, body = box.panel("ridge_forest_mix", default_closed=False)
        header.label(text=panel.LABELS["forest_mix"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "forest_mix", add_operator="ridge.add_forest_mix", move=False, rows=4)
    if getattr(view, "sublist", "") == "inside_list":  # an Area's spots and break lines (0.68.0, Fen 261215)
        header, body = box.panel("ridge_inside_list", default_closed=False)
        header.label(text=panel.LABELS["inside_list"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "inside_list", add_menu="RIDGE_MT_add_inside", move=False, rows=3)
    if "sides_list" in getattr(view, "more_sublists", ()):  # (0.80.0) a design's on its sides
        header, body = box.panel("ridge_sides_list", default_closed=True)
        header.label(text=(getattr(view, "sublist_titles", None) or {}).get("sides_list")
                     or panel.LABELS["sides_list"])  # fmt: skip
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "sides_list", add_menu="RIDGE_MT_add_sides", move=False, rows=3)
    if getattr(view, "sublist", "") == "hardscape_stations":  # a Linear hardscape's own (0.18, Fen 261125)
        header, body = box.panel("ridge_hardscape_stations", default_closed=False)
        header.label(text=panel.LABELS["hardscape_stations"])
        if body is not None:
            body.use_property_split = False
            draw(body, ctx, "hardscape_stations", add_operator="ridge.add_hardscape_station", move=False, rows=3)
    if subs_in is None:
        _draw_sublists(box, ctx, view)
    for group, fields in last:  # Advanced: always at the bottom (Fen 261123)
        section(group, fields)
    if subs_in is not None:  # (0.35: after the list's own caret, which holds everything above)
        _draw_sublists(subs_in, ctx, view)


def split_row(layout, label):
    """One row of the split layout drawn by hand (for menus and fields with icons beside them):
    the label at the left, right aligned, as Blender's property split draws it; returns the row
    for the controls."""
    row = layout.row(align=True)
    split = row.split(factor=0.4, align=True)
    lab = split.row(align=True)
    lab.alignment = "RIGHT"
    lab.label(text=label)
    return split.row(align=True)


def _wrap(text, ctx, limit=6):
    import textwrap

    width = max(20, int((ctx.region.width if ctx.region else 300) / 7))
    return (textwrap.wrap(text, width) or [""])[:limit]


def info_line(layout, text, icon="INFO", detail=""):
    """An info line (Fen's principle 14, 0.8.7): one line, never wrapped (Blender ends a long one
    in "…"), the whole text (and any detail) in its hover text."""
    row = layout.row(align=True)
    row.alignment = "LEFT"
    op = row.operator("ridge.info", text=str(text).replace("\n", "  "), icon=icon, emboss=False)
    op.text = "\n\n".join(t for t in (str(text), detail) if t)


class RIDGE_OT_info(bpy.types.Operator):
    """An info line: its whole text is its hover text"""

    bl_idname = "ridge.info"
    bl_label = ""
    bl_options = {"INTERNAL"}
    text: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, ctx, props):
        return props.text

    def execute(self, ctx):
        return {"CANCELLED"}


# (0.105.11) the operators are in list_ops.py; still reached as lists.X
from .list_ops import (  # noqa: E402, F401
    _LIBRARY_ITEMS,
    _VERTEX_ITEMS,
    AREA_PLANT_MENUS,
    CHOICE_MENUS,
    DELETED,
    LIB_BACK,
    SECTION_IMAGE,
    SNAP_PIXELS,
    RIDGE_MT_add_analysis,
    RIDGE_MT_add_assembly,
    RIDGE_MT_add_building,
    RIDGE_MT_add_cloud_hidden,
    RIDGE_MT_add_hardscape,
    RIDGE_MT_add_inside,
    RIDGE_MT_add_operation,
    RIDGE_MT_add_planting_area,
    RIDGE_MT_add_section,
    RIDGE_MT_add_sides,
    RIDGE_MT_add_station,
    RIDGE_MT_add_xsection_piece,
    RIDGE_MT_cloud_material,
    RIDGE_MT_hardscape_follows,
    RIDGE_MT_profile,
    RIDGE_MT_station_section,
    RIDGE_MT_station_vertex,
    RIDGE_MT_target_line,
    RIDGE_MT_tin_boundary,
    RIDGE_OT_add_analysis,
    RIDGE_OT_add_area,
    RIDGE_OT_add_area_mix,
    RIDGE_OT_add_as_plant,
    RIDGE_OT_add_assembly,
    RIDGE_OT_add_assembly_layer,
    RIDGE_OT_add_clearing,
    RIDGE_OT_add_forest_mix,
    RIDGE_OT_add_hardscape,
    RIDGE_OT_add_hardscape_station,
    RIDGE_OT_add_linear,
    RIDGE_OT_add_material,
    RIDGE_OT_add_plant_kind,
    RIDGE_OT_add_planting_area,
    RIDGE_OT_add_section,
    RIDGE_OT_add_slope_break,
    RIDGE_OT_add_species,
    RIDGE_OT_add_stairs_between,
    RIDGE_OT_add_target,
    RIDGE_OT_add_test_pit,
    RIDGE_OT_add_tin,
    RIDGE_OT_add_wall,
    RIDGE_OT_add_xsection,
    RIDGE_OT_add_xsection_piece,
    RIDGE_OT_analyses_on,
    RIDGE_OT_clear_model_variant,
    RIDGE_OT_crop_project,
    RIDGE_OT_crop_save,
    RIDGE_OT_edit_operation,
    RIDGE_OT_elevation_reset,
    RIDGE_OT_export_analysis,
    RIDGE_OT_go_lib,
    RIDGE_OT_grading_limit,
    RIDGE_OT_import_ifc,
    RIDGE_OT_lib_back,
    RIDGE_OT_library_open,
    RIDGE_OT_library_refresh,
    RIDGE_OT_link_model,
    RIDGE_OT_list_action,
    RIDGE_OT_list_caret,
    RIDGE_OT_list_edit,
    RIDGE_OT_list_eye,
    RIDGE_OT_list_move,
    RIDGE_OT_list_pick,
    RIDGE_OT_list_remove,
    RIDGE_OT_list_row_action,
    RIDGE_OT_list_show_all,
    RIDGE_OT_list_use,
    RIDGE_OT_material_picture,
    RIDGE_OT_models_clean,
    RIDGE_OT_new_building,
    RIDGE_OT_pick_choice,
    RIDGE_OT_pick_library_model,
    RIDGE_OT_pick_plant_model,
    RIDGE_OT_plant_click,
    RIDGE_OT_plant_labels,
    RIDGE_OT_plant_pictures,
    RIDGE_OT_plant_pictures_all,
    RIDGE_OT_plants_live,
    RIDGE_OT_profile,
    RIDGE_OT_rail_pick,
    RIDGE_OT_rail_preview,
    RIDGE_OT_scan_again,
    RIDGE_OT_scan_area,
    RIDGE_OT_scan_bring,
    RIDGE_OT_scan_choose,
    RIDGE_OT_scan_forget,
    RIDGE_OT_scan_remove,
    RIDGE_OT_section_export,
    RIDGE_OT_set_option_value,
    RIDGE_OT_set_profile,
    RIDGE_OT_soil_carbon_table,
    RIDGE_OT_station,
    RIDGE_OT_station_click,
    RIDGE_OT_station_labels,
    RIDGE_OT_station_remove,
    RIDGE_OT_structure_add,
    RIDGE_OT_time_plant_levels,
    RIDGE_OT_timeline_to,
    RIDGE_OT_use_library_entry,
    RIDGE_OT_use_model_variant,
    RIDGE_OT_use_selected_model,
    RIDGE_OT_vertex_labels,
    _activate_collection,
    _area_plant_menu,
    _buildings_redraw,
    _bundle,
    _choice_menu,
    _clearing_redraw,
    _draw_instead,
    _draw_socma,
    _draw_soils_ssurgo,
    _drawn_shapes,
    _ground_redraw,
    _is_linked,
    _kept_in_library,
    _labels,
    _library_items,
    _make_as,
    _materials_redraw,
    _model_items,
    _section_action,
    _select_building,
    _selected_guids,
    _soil_object,
    _soils_redraw,
    _start_drawing,
    _start_line,
    _vertex_items,
    assembly_section_image,
    draw_assemblies,
    draw_soils,
    editable_object,
    go_lib,
    model_candidates,
    panel_inches,
    picked_plant_type,
    place_plant_at,
    plant_level_items,
    rail_ticked,
    station_for_click,
    update_rail_pick,
    use_model,
)

CLASSES = [
    RIDGE_OT_spot_at_cursor,
    RIDGE_OT_spot_click,  # (0.45)
    RIDGE_OT_area_inside_draw,  # (0.61.0)
    RIDGE_OT_spot_on_selected,
    RIDGE_MT_add_spot,
    RIDGE_OT_note_click,  # (0.105.36)
    RIDGE_MT_add_dimension,
    RIDGE_MT_add_leader,
    RidgeListItem,
    RidgeOptions,
    RIDGE_UL_items,
    RIDGE_OT_list_eye,
    RIDGE_OT_list_caret,
    RIDGE_OT_list_show_all,
    RIDGE_OT_list_edit,
    RIDGE_OT_section_export,
    RIDGE_OT_import_landfx,
    RIDGE_OT_office_library_file,
    RIDGE_OT_list_move,
    RIDGE_OT_list_remove,
    RIDGE_OT_list_action,
    RIDGE_OT_list_row_action,
    RIDGE_OT_add_assembly_layer,
    RIDGE_OT_add_clearing,
    RIDGE_OT_new_building,
    RIDGE_OT_structure_add,
    RIDGE_OT_soil_carbon_table,
    RIDGE_OT_models_clean,
    RIDGE_OT_scan_choose,
    RIDGE_OT_scan_bring,
    RIDGE_OT_add_analysis,
    RIDGE_OT_add_section,
    RIDGE_OT_material_picture,
    RIDGE_OT_add_material,
    RIDGE_MT_add_section,
    RIDGE_OT_add_test_pit,
    RIDGE_OT_export_analysis,
    RIDGE_OT_add_tin,
    RIDGE_OT_add_area,
    RIDGE_OT_add_linear,
    RIDGE_OT_add_wall,
    RIDGE_OT_edit_operation,
    RIDGE_OT_info,
    RIDGE_OT_add_target,
    RIDGE_MT_target_line,
    RIDGE_OT_set_option_value,
    RIDGE_OT_pick_choice,
    RIDGE_OT_rail_preview,
    RIDGE_OT_rail_pick,
    RIDGE_OT_list_pick,
    RIDGE_OT_list_use,
    RIDGE_OT_go_lib,
    RIDGE_OT_lib_back,
    RIDGE_MT_profile,
    RIDGE_OT_set_profile,
    RIDGE_OT_profile,
    RIDGE_OT_station,
    RIDGE_OT_station_labels,
    RIDGE_OT_grading_limit,  # (0.60.2)
    RIDGE_OT_vertex_labels,
    RIDGE_MT_add_inside,
    RIDGE_MT_add_sides,
    RIDGE_MT_add_station,
    RIDGE_MT_station_vertex,
    RIDGE_MT_station_section,
    RIDGE_OT_station_remove,
    RIDGE_OT_station_click,
    RIDGE_MT_tin_boundary,
    RIDGE_MT_add_operation,
    RIDGE_MT_hardscape_follows,
    RIDGE_OT_add_hardscape,
    RIDGE_OT_add_stairs_between,  # (0.46)
    RIDGE_OT_link_model,
    RIDGE_OT_import_ifc,
    RIDGE_MT_add_building,
    RIDGE_MT_add_hardscape,
    *AREA_PLANT_MENUS,
    RIDGE_OT_use_selected_model,
    RIDGE_OT_pick_plant_model,
    RIDGE_OT_add_as_plant,
    RIDGE_OT_add_area_mix,
    RIDGE_OT_add_forest_mix,
    RIDGE_OT_add_species,
    RIDGE_OT_add_xsection,
    RIDGE_OT_add_xsection_piece,
    RIDGE_MT_add_xsection_piece,
    RIDGE_MT_add_cloud_hidden,
    *CHOICE_MENUS,
    RIDGE_OT_plant_labels,
    RIDGE_OT_plants_live,
    RIDGE_MT_cloud_material,
    RIDGE_OT_add_slope_break,
    RIDGE_OT_analyses_on,
    RIDGE_OT_plant_pictures_all,
    RIDGE_OT_time_plant_levels,
    RIDGE_OT_pick_library_model,
    RIDGE_OT_timeline_to,
    RIDGE_OT_use_model_variant,
    RIDGE_OT_clear_model_variant,
    RIDGE_OT_crop_project,
    RIDGE_OT_scan_again,
    RIDGE_OT_scan_remove,
    RIDGE_OT_scan_forget,
    RIDGE_OT_crop_save,
    RIDGE_OT_scan_area,
    RIDGE_OT_plant_pictures,
    RIDGE_OT_add_plant_kind,
    RIDGE_OT_plant_click,
    RIDGE_OT_add_hardscape_station,
    RIDGE_OT_export_landfx,
    RIDGE_OT_add_planting_area,
    RIDGE_MT_add_planting_area,
    RIDGE_MT_add_analysis,
    RIDGE_OT_use_library_entry,
    RIDGE_OT_elevation_reset,
    RIDGE_OT_add_assembly,
    RIDGE_MT_add_assembly,
    RIDGE_OT_library_refresh,
    RIDGE_OT_library_open,
]


def _merge_get(_self):
    return bool(SESSION.project is not None and SESSION.hardscape.hardscape_merge()[0])


def _merge_set(_self, value):
    if SESSION.project is not None:
        SESSION.hardscape.set_hardscape_merge(on=bool(value))
        _hardscape_merged()


def _merge_dist_get(_self):
    return float(SESSION.hardscape.hardscape_merge()[1]) if SESSION.project is not None else 0.5


def _merge_dist_set(_self, value):
    if SESSION.project is not None:
        SESSION.hardscape.set_hardscape_merge(distance=float(value))
        _hardscape_merged()


def _hardscape_merged():
    """The hardscape and its seams drawn again (0.46)."""
    from .ridge_core import seams

    try:
        SESSION.build_hardscape()
    except Exception as e:  # never silently
        ridge_log.caught(e, "drawing the hardscape merged")
    _note(seams.said(SESSION.project) + " (unsaved until you Save)")


def register():
    from . import ui

    ui.watch(CLASSES)
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    try:
        watch_view_selection()
    except Exception as e:  # (a convenience: Ridge registers without it)
        ridge_log.caught(e, "watching the view's selection")
    wm = bpy.types.WindowManager
    for key in LISTS:
        setattr(wm, f"ridge_list_{key}", CollectionProperty(type=RidgeListItem))
        setattr(wm, f"ridge_list_{key}_index", IntProperty(default=-1, update=undo.marks(_selected(key))))
        setattr(wm, f"ridge_options_{key}", PointerProperty(type=RidgeOptions))
        kind = EnumProperty(name="Type", items=_kinds_of(key), description="Show only the rows of this type")
        find = StringProperty(name="Search", options={"TEXTEDIT_UPDATE"}, description=FIND_TIP)
        setattr(wm, f"ridge_kind_{key}", kind)
        setattr(wm, f"ridge_find_{key}", find)
    for key in FORMS:
        setattr(wm, f"ridge_options_{key}", PointerProperty(type=RidgeOptions))
    wm.ridge_defaults_type = StringProperty(
        default="Tree", options={"HIDDEN"}
    )  # (which type the defaults show: kept, never drawn)
    # 0.46 (Fen 261210): hardscapes merged where they meet; read and written straight to the project (kept in the IFC)
    from .ridge_core import panel as _panel

    wm.ridge_hardscape_merge = BoolProperty(
        name=_panel.LABELS["hardscape_merge"],
        description=_panel.TIPS["hardscape_merge"],
        get=_merge_get,
        set=_merge_set,
    )
    wm.ridge_hardscape_merge_distance = FloatProperty(
        name=_panel.LABELS["hardscape_merge_distance"], description=_panel.TIPS["hardscape_merge_distance"],
        min=0.0, max=20.0, step=25, precision=2, get=_merge_dist_get, set=_merge_dist_set)  # fmt: skip


def unregister():
    wm = bpy.types.WindowManager
    for key in LISTS:
        for name in (f"ridge_list_{key}", f"ridge_list_{key}_index", f"ridge_options_{key}", f"ridge_kind_{key}",
                     f"ridge_find_{key}"):  # fmt: skip
            if hasattr(wm, name):
                delattr(wm, name)
    for name in [f"ridge_options_{key}" for key in FORMS] + ["ridge_defaults_type", "ridge_hardscape_merge",
                                                              "ridge_hardscape_merge_distance"]:  # fmt: skip
        if hasattr(wm, name):
            delattr(wm, name)

    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
