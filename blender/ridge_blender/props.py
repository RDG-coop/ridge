"""Scene properties behind the Ridge panels."""

import bpy

from . import undo
from .enum_items import keep, kept


def _col(role):
    from .view import collection

    return collection(role)


def _on_cutfill(scene, ctx):
    """Show the cut and fill solids, and color the finished terrain by depth."""
    from .display import apply_terrain_material
    from .view import set_collection_visible

    set_collection_visible("terrain:cutfill", scene.ridge_cutfill)
    col = _col("terrain:finished")
    for obj in col.objects if col else []:
        apply_terrain_material(obj, scene.ridge_cutfill)


def _terrain_material_changed():
    from . import display

    try:
        display.apply_terrain_material_all()
    except Exception as e:  # never silently
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "the terrain material")


def _redraw_plants():
    """Plants show (or one of its settings) changed: each plant takes its new mesh, nothing else
    is drawn again (0.25); the whole view only if that fails."""
    from .session import SESSION

    if SESSION.project is None:
        return
    try:
        from . import plant_looks

        plant_looks.restyle(SESSION)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "showing the plants in another style")
        SESSION.build_view()


def _on_terrain_mode(wm, ctx):
    """Terrain Mode: Draft or Exact (Fen 0.9.0): Refresh grades and draws the terrain in it (0.79.0: not at once)."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:  # (0.79.0, Fen 261216: "When shifting terrain mode, that should require a refresh")
        if SESSION.precision.terrain_mode() != wm.ridge_terrain_mode:
            SESSION.precision.set_terrain_mode(wm.ridge_terrain_mode)
            import time

            word = "Draft" if wm.ridge_terrain_mode == "draft" else "Exact"
            said = f"{word} terrain: Refresh to grade and draw the terrain in it"
            SESSION.last_result = ("INFO", said, time.time())
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "props._on_terrain_mode")


def _on_graded_ground(wm, ctx):
    """Graded ground (0.85.0): kept when picked; Refresh meshes the graded ground that way."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        if SESSION.precision.graded_ground() != wm.ridge_graded_ground:
            SESSION.precision.set_graded_ground(wm.ridge_graded_ground)
            import time

            SESSION.last_result = ("INFO", "Graded ground: Refresh to mesh it this way", time.time())
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "props._on_graded_ground")


def _on_graded_band(wm, ctx):
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        SESSION.precision.set_graded_band(wm.ridge_graded_band)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "props._on_graded_band")


def _on_graded_tolerance(wm, ctx):
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        SESSION.precision.set_graded_tolerance(wm.ridge_graded_tolerance)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "props._on_graded_tolerance")


def _on_graded_longest(wm, ctx):
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        SESSION.precision.set_graded_longest(wm.ridge_graded_longest)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "props._on_graded_longest")


def _on_precision(mode, zone, key):
    def update(wm, ctx):
        from .session import SESSION

        if _SYNC[0] or SESSION.project is None:
            return
        try:
            # waits for Refresh, as every other change does (Fen 261125); the Terrain info icon says so
            SESSION.precision.set_terrain_precision(mode, zone, key, getattr(wm, precision_prop(mode, zone, key)))
        except Exception as ridge_error:
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "props._on_precision")
            sync_precision()

    return update


def precision_prop(mode, zone, key) -> str:
    return f"ridge_prec_{mode}_{zone}_{key}"


def _terrain_display_props():
    """Terrain Mode and each Terrain Precision field (window manager: the values live in the IFC)."""
    from .ridge_core import panel
    from .ridge_core import terrain_display as td

    out = {
        "ridge_terrain_mode": bpy.props.EnumProperty(
            name=panel.LABELS["terrain_mode"], items=[(k, label, panel.TIPS["terrain_mode"]) for k, label in
                                                      td.TERRAIN_MODES],
            default="exact", update=undo.marks(_on_terrain_mode), description=panel.TIPS["terrain_mode"],
        ),
        "ridge_graded_ground": bpy.props.EnumProperty(  # (0.85.0)
            name=panel.LABELS["graded_ground"], items=[(k, label, panel.TIPS["graded_ground"]) for k, label in
                                                       td.GRADED_GROUND],
            default=td.DEFAULT_GRADED_GROUND, update=undo.marks(_on_graded_ground),
            description=panel.TIPS["graded_ground"],
        ),
        "ridge_graded_band": bpy.props.FloatProperty(  # (0.92.0; 0: off)
            name=panel.LABELS["graded_band"], min=0.0, soft_max=100.0, step=100, precision=1, default=0.0,
            update=undo.marks(_on_graded_band), description=panel.TIPS["graded_band"],
        ),
        "ridge_graded_tolerance": bpy.props.FloatProperty(  # (0.87.0; 0: as the project area)
            name=panel.LABELS["graded_tolerance"], min=0.0, soft_max=1.0, step=1, precision=2, default=0.0,
            update=undo.marks(_on_graded_tolerance), description=panel.TIPS["graded_tolerance"],
        ),
        "ridge_graded_longest": bpy.props.FloatProperty(  # (0.86.0)
            name=panel.LABELS["graded_longest"], min=0.5, soft_max=100.0, step=100, precision=1, default=15.0,
            update=undo.marks(_on_graded_longest), description=panel.TIPS["graded_longest"],
        ),
    }  # fmt: skip
    for mode, _label in td.TERRAIN_MODES:
        for zone in td.ZONES:
            for f in panel.precision_fields(zone):
                name = precision_prop(mode, zone, f.key)
                if f.type == "choice":
                    out[name] = bpy.props.EnumProperty(
                        name=f.label, items=[(k, label, f.tip) for k, label in f.choices], description=f.tip,
                        update=undo.marks(_on_precision(mode, zone, f.key)),
                    )  # fmt: skip
                else:
                    out[name] = bpy.props.FloatProperty(
                        name=f.label, min=f.min, soft_max=f.max, step=f.step * 100, precision=f.decimals,
                        description=f.tip, update=undo.marks(_on_precision(mode, zone, f.key)),
                    )  # fmt: skip
    return out


def sync_precision():
    """Make Terrain Mode and Terrain Precision show the project's (outside drawing)."""
    from .session import SESSION

    wm = bpy.context.window_manager
    if SESSION.project is None or wm is None or not hasattr(wm, "ridge_terrain_mode"):
        return
    _SYNC[0] = True
    try:
        wm.ridge_terrain_mode = SESSION.precision.terrain_mode()
        if hasattr(wm, "ridge_graded_ground"):
            wm.ridge_graded_ground = SESSION.precision.graded_ground()
        if hasattr(wm, "ridge_graded_tolerance"):
            wm.ridge_graded_tolerance = SESSION.precision.graded_tolerance()
        if hasattr(wm, "ridge_graded_band"):
            wm.ridge_graded_band = SESSION.precision.graded_band()
        if hasattr(wm, "ridge_graded_longest"):
            wm.ridge_graded_longest = SESSION.precision.graded_longest()
        for mode, zs in SESSION.precision.terrain_precision().items():
            for zone, vals in zs.items():
                for key, v in vals.items():
                    name = precision_prop(mode, zone, key)
                    if hasattr(wm, name):
                        setattr(wm, name, v if key == "mesh" else float(v))
    finally:
        _SYNC[0] = False


def _on_terrain_view(scene, ctx):
    """Show the phase's finished or starting terrain, with matching contours."""
    from .session import SESSION
    from .view import set_collection_visible

    fin = scene.ridge_terrain_view == "FINISHED"
    on = getattr(scene, "ridge_terrain_on", True)  # Show terrain (0.18.11, Fen 261201): all of it off
    part = "terrain:finished" if fin else "terrain:existing"
    col = _col(part)
    if on and SESSION.project is not None and col is not None and not col.objects:
        SESSION.build_view()  # terrain not built yet (existing is built on first show)
        return
    set_collection_visible("terrain:finished", fin and on)
    set_collection_visible("terrain:existing", (not fin) and on)
    shown = bool(getattr(scene, "ridge_contours_major", True) or getattr(scene, "ridge_contours_minor", True))
    set_collection_visible("contours:finished", fin and shown and on)
    set_collection_visible("contours:existing", (not fin) and shown and on)
    _contour_rows_shown(scene)
    if SESSION.project is not None and not SESSION.busy:
        from . import stage

        stage.update(SESSION)  # (0.35: the ground under the terrain, and the cut, follow Show terrain)


def _contour_rows_shown(scene):
    """0.31 (Fen 261205): the Major and Minor contours each shown as its row says."""
    from .view import set_collection_visible

    for part in ("contours:finished", "contours:existing"):
        for row in ("major", "minor"):
            set_collection_visible(f"{part}:{row}", bool(getattr(scene, f"ridge_contours_{row}", True)))


_MAJOR_SHOWN = [True]  # the Major row as the contours were last drawn


def _on_contour_rows(scene, ctx):
    """A contour row's switch (0.31): shown, beyond the property, or labeled."""
    from .session import SESSION

    if _SYNC[0]:
        return
    _contour_rows_shown(scene)
    _on_terrain_view(scene, ctx)
    for row in ("major", "minor"):
        SESSION.contours.set_contours(row, shown=getattr(scene, f"ridge_contours_{row}"),
                             outside=getattr(scene, f"ridge_contours_{row}_outside"))  # fmt: skip
    if SESSION.project is not None:
        if _MAJOR_SHOWN[0] != bool(scene.ridge_contours_major):  # (0.33: the minors fill in where majors were)
            _MAJOR_SHOWN[0] = bool(scene.ridge_contours_major)
            SESSION.build_view()
        SESSION.apply_contour_extent()


def _on_major_interval(scene, ctx):
    """The major contours' interval (0.31): the contours split again, their labels with them."""
    from .session import SESSION

    if _SYNC[0]:
        return
    SESSION.contours.set_contours("major", every=float(scene.ridge_contours_major_every))
    if SESSION.project is not None:
        SESSION.build_view()


def _on_contour_extent(scene, ctx):
    from .session import SESSION

    if SESSION.project is not None:
        SESSION.apply_contour_extent()


_PHASE_ITEMS, _START_ITEMS = [], []
_SYNC = [False]
_LIDAR_ITEMS = []  # (0.77.0: the lidar choices, kept while Blender shows them)


_TEXTURE_ITEMS = []  # (0.95.0: kept while Blender shows them)
_SEASONS = (("GreenUp", "Green-up"), ("LeafFall", "Leaf fall"), ("Dormant", "Dormant"), ("Thaw", "Thaw"))


def _panel_tip(key):
    from .ridge_core import panel

    return panel.TIPS[key]


def _terrain_texture_items(self, ctx):
    from .ridge_core import panel

    if not _TEXTURE_ITEMS:  # 0.96.0 (Fen 261219: "None, Set materials, By Season, each season a material")
        _TEXTURE_ITEMS.extend([("NONE", "None (Ridge's plain look)", ""),
                               ("material", panel.LABELS["terrain_material"], ""),
                               ("season", "By the season", "")])  # fmt: skip
    return _TEXTURE_ITEMS


def _old_pointer():
    """The terrain material chosen before 0.96.0 (a .blend setting), still used while Texture is None."""
    return getattr(bpy.context.scene, "ridge_terrain_material", None) if bpy.context.scene else None


def _terrain_texture_get(self):
    from .ridge_core import textures
    from .session import SESSION

    if SESSION.project is None:
        return 0
    mode = textures.terrain_mode(SESSION.project)
    if not mode and _old_pointer() is not None:
        mode = textures.MATERIAL
    return {"": 0, textures.MATERIAL: 1, textures.BY_SEASON: 2}[mode]


def _terrain_texture_set(self, value):
    from .ridge_core import textures
    from .session import SESSION

    if SESSION.project is None:
        return
    key = ("", textures.MATERIAL, textures.BY_SEASON)[value]
    old = _old_pointer()
    if key == textures.MATERIAL and old is not None and not textures.terrain(SESSION.project):
        key = textures.OWN + old.name  # (the material chosen before 0.96.0, kept)
    _texture_typed(lambda: SESSION.planting.set_terrain_texture(key))


def _texture_typed(fn):
    """A terrain look set: the old .blend material let go (Terrain › Texture says it all now), the terrain redrawn."""
    from . import display
    from .ridge_core import log as ridge_log

    try:
        fn()
        if bpy.context.scene is not None and bpy.context.scene.ridge_terrain_material is not None:
            bpy.context.scene.ridge_terrain_material = None
        display.apply_terrain_material_all(recut=False)
    except Exception as e:  # never silently
        ridge_log.caught(e, "the terrain's texture")


@kept
def _look_items(self, ctx):
    """Ridge's textures (ready-made materials at their real size), then every material of the .blend's own."""
    from . import display, textures_view
    from .ridge_core import textures

    items = [(e.key, f"{e.label} (Ridge)", "One of Ridge's photo-real textures, at its real size")
             for e in textures.CATALOGUE if e.kind != "snow"]  # fmt: skip
    for m in sorted(bpy.data.materials, key=lambda m: m.name.lower()):
        if m.name.startswith("Ridge ") and m.name not in display.TERRAIN_LOOKS:
            continue  # (Ridge's own drawing: cut and fill, slope, the textures it made)
        if m.name.startswith((textures_view.PREFIX, textures_view.SEASON_MAT)):
            continue
        items.append((textures.OWN + m.name, m.name, "A material of this .blend's, used as it is"))
    return items


def _look_index(ref):
    keys = [k for k, *_r in _look_items(None, bpy.context)]
    return keys.index(ref) if ref in keys else 0


def _terrain_look_get(self):
    from .ridge_core import textures
    from .session import SESSION

    if SESSION.project is None:
        return 0
    old = _old_pointer()
    if not textures.terrain(SESSION.project) and old is not None:
        return _look_index(textures.OWN + old.name)
    return _look_index(textures.terrain_ref(SESSION.project))


def _terrain_look_set(self, value):
    from .session import SESSION

    if SESSION.project is not None:
        ref = [k for k, *_r in _look_items(None, bpy.context)][value]
        _texture_typed(lambda: SESSION.planting.set_terrain_texture(ref))


def _season_look_prop(season):
    def get(self):
        from .ridge_core import textures
        from .session import SESSION

        if SESSION.project is None:
            return 0
        return _look_index(textures.season_settings(SESSION.project)[season + "Look"])

    def set_(self, value):
        from .session import SESSION

        if SESSION.project is not None:
            ref = [k for k, *_r in _look_items(None, bpy.context)][value]
            _texture_typed(lambda: SESSION.kept_set_option("seasons", "ground", season + "Look", ref))

    return bpy.props.EnumProperty(name=season, items=_look_items, get=get, set=set_,
                                  description=_panel_tip("season_material"))  # fmt: skip


def _water_show_get(self):
    from .ridge_core import water
    from .session import SESSION

    if SESSION.project is None:
        return 0
    return [k for k, _l in water.SHOW].index(water.show(SESSION.project))


def _water_show_set(self, value):
    from . import water_view
    from .ridge_core import log as ridge_log
    from .ridge_core import water
    from .session import SESSION

    if SESSION.project is None:
        return
    try:
        SESSION.water.set_water_show(water.SHOW[value][0])
        water_view.build(SESSION)
    except Exception as e:  # never silently
        ridge_log.caught(e, "the water shown")


def _anti_tiling_get(self):
    from .ridge_core import textures
    from .session import SESSION

    return SESSION.project is None or textures.anti_tiling(SESSION.project)


def _anti_tiling_set(self, on):
    from . import textures_view
    from .session import SESSION

    if SESSION.project is not None:
        _texture_typed(lambda: (SESSION.planting.set_anti_tiling(on), textures_view.update(SESSION)))


def _on_timeline(scene, ctx):
    """A timeline or season slider moved: the plants rescaled and their leaves shown at once."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        SESSION.timeline.set_timeline(pos=scene.ridge_timeline, max_years=scene.ridge_timeline_max,
                             on=scene.ridge_timeline_on, season=scene.ridge_season)  # fmt: skip
        from . import plant_looks, snow_view, textures_view

        plant_looks.apply_life(SESSION)  # (off: every plant back to its mature size, leaves out)
        from .session import sun_to_season

        sun_to_season(SESSION.timeline.season_day)  # (0.105.15: Sun Position's date follows the season)
        from . import solar_view

        solar_view.build_sun_maps(SESSION)  # (0.105.17: an hours-of-sun map "in the season's month" follows it)
        snow_view.soon(SESSION)  # (0.95.0: the snow on the season's day)
        textures_view.season_moved(SESSION)  # (0.95.0: the terrain's look by the season)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "moving the timeline")


def sync_timeline():
    """The sliders where the session's timeline is (the current phase's date after a phase change)."""
    from .session import SESSION

    scene = bpy.context.scene
    if SESSION.project is None or scene is None or not hasattr(scene, "ridge_timeline"):
        return
    _SYNC[0] = True
    try:
        v = SESSION.timeline.timeline_view()
        scene.ridge_timeline = v["pos"]
        scene.ridge_timeline_on = v["on"]
        scene.ridge_timeline_max = int(v["max"])
        scene.ridge_season = v["season"]
    finally:
        _SYNC[0] = False


def _typed_years_get(scene):
    from .session import SESSION

    try:
        return float(SESSION.timeline.timeline_view()["years"]) if SESSION.project is not None else 0.0
    except Exception:  # (drawn often: never failing the panel)
        return 0.0


def _typed(do):
    """A typed-in timeline value set (0.22, Fen 261203): the session, the sliders and the plants."""
    from .session import SESSION

    if SESSION.project is None:
        return
    try:
        do(SESSION)
        sync_timeline()
        from . import plant_looks, snow_view, textures_view

        plant_looks.apply_life(SESSION)
        from .session import sun_to_season

        sun_to_season(SESSION.timeline.season_day)  # (0.105.15: Sun Position's date follows the season)
        from . import solar_view

        solar_view.build_sun_maps(SESSION)  # (0.105.17: an hours-of-sun map "in the season's month" follows it)
        snow_view.soon(SESSION)  # (0.96.0: a season typed, in the Ridge caret too, moves the snow and the ground)
        textures_view.season_moved(SESSION)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "the timeline, typed in")


def _scan_get(key, default):
    """From Ridge Points' tree settings (0.33): kept in the IFC, so both apps agree."""
    from .session import SESSION

    if SESSION.project is None:
        return default
    try:
        return SESSION.scan.scan_settings()[key]
    except Exception:
        return default


def _scan_set(key, value, redraw=False):
    from .session import SESSION

    if SESSION.project is None:
        return
    try:
        said = SESSION.scan.set_scan_setting(key, value)
        if redraw:  # (Show as: the plants and the points drawn again)
            SESSION.build_view()
        if said:  # (0.105.15: never silently nothing: Points with no cloud to show them from)
            from .ops import _remember_result

            _remember_result("WARNING", said)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "From Ridge Points' tree settings")


def _scan_within_items(scene, ctx):
    from .ridge_core import panel as _panel
    from .session import SESSION

    choices = _panel.scan_within_choices(SESSION.project) if SESSION.project is not None else [("", "All")]
    items = [(k or "__all__", label, "") for k, label in choices]
    _scan_within_items.keep = items  # (Blender needs the strings kept alive)
    return items


def _scan_within_get(scene):
    want = _scan_get("within", "") or "__all__"
    keys = [k for k, _l, _d in getattr(_scan_within_items, "keep", None) or _scan_within_items(scene, None)]
    return keys.index(want) if want in keys else 0


def _scan_within_set(scene, i):
    keys = [k for k, _l, _d in getattr(_scan_within_items, "keep", None) or _scan_within_items(scene, None)]
    k = keys[i] if 0 <= i < len(keys) else "__all__"
    _scan_set("within", "" if k == "__all__" else k)


def _scan_trees_as_items(scene, ctx):
    """Trees come in as (0.105.23): every species of the project, the one in use first."""
    from .ridge_core import panel as _panel
    from .session import SESSION

    choices = _panel.scan_trees_as_choices(SESSION.project) if SESSION.project is not None else []
    items = [(k or "__default__", label, "") for k, label in choices] or [
        ("__default__", "A Forest made for them", "")
    ]
    _scan_trees_as_items.keep = items  # (Blender needs the strings kept alive)
    return items


def _scan_trees_as_get(scene):
    return 0  # (the one in use is first in the list)


def _scan_trees_as_set(scene, i):
    keys = [k for k, _l, _d in _scan_trees_as_items(scene, None)]
    if 0 <= i < len(keys) and keys[i] != "__default__":
        _scan_set("trees_as", keys[i])


_SHOW = ("plants", "points", "both")  # (ridge_core.panel.SCAN_SHOW's order)


def _on_models_offload(scene, ctx):
    """Advanced › Plant models kept in Ridge Files (0.33.1): moved there and linked, or back into this file."""
    from .session import SESSION

    if SESSION.project is None:
        return
    try:
        import time

        from . import model_share

        said = model_share.offload(SESSION, bool(scene.ridge_models_offload))
        SESSION.last_result = ("INFO", said, time.time())
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "moving the plant models")
        import time

        SESSION.last_result = ("ERROR", f"The plant models couldn't be moved: {ridge_error}", time.time())


def _soil_carbon_get(key, default):
    from .session import SESSION

    if SESSION.project is None:
        return default
    try:
        from .ridge_core import soilcarbon

        return soilcarbon.settings(SESSION.project)[key]
    except Exception:
        return default


def _soil_carbon_set(**kw):
    from .session import SESSION

    if SESSION.project is None:
        return
    try:
        SESSION.soilcarbon.set_soil_carbon(**kw)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "Soils › Soil carbon")


_FALLBACKS = (
    "",
    "Impervious",
    "Developed Open Space",
    "Grassland",
    "Pasture/Hay",
    "Cultivated Land",
    "Scrub/Shrub",
    "Deciduous Forest",
    "Evergreen Forest",
)  # fmt: skip (soilcarbon.UPLAND, "" first)


def _timeline_after_items(scene, ctx):
    from .session import SESSION

    try:
        v = SESSION.timeline.timeline_view() if SESSION.project is not None else {"phases": []}
    except Exception:
        v = {"phases": []}
    items = [(pid, f"after {name}", "") for pid, name in v["phases"]] or [("", "after the start", "")]
    _timeline_after_items.keep = items  # (Blender needs the strings kept alive)
    return items


def _timeline_after_get(scene):
    from .session import SESSION

    try:
        v = SESSION.timeline.timeline_view()
        return next(k for k, (pid, _n) in enumerate(v["phases"]) if pid == v["after"])
    except Exception:
        return 0


def _season_month_get(scene):
    from .ridge_core import panel, plantlife

    return panel.date_parts(plantlife.day_text(scene.ridge_season))[0] - 1 if hasattr(scene, "ridge_season") else 0


def _season_day_get(scene):
    from .ridge_core import panel, plantlife

    return panel.date_parts(plantlife.day_text(scene.ridge_season))[1] if hasattr(scene, "ridge_season") else 1


def phase_items(self, ctx):
    from .session import SESSION

    global _PHASE_ITEMS
    _PHASE_ITEMS = [(pid, label, "") for pid, label in SESSION.phase_list()] if SESSION.project else []
    return keep("phase", _PHASE_ITEMS or [("proposed", "Proposed", "")])


def _refresh_first() -> None:
    """Edits Refresh hasn't applied yet applied first (0.81.0, Fen 261217: "Refresh happens automatically when you
    switch phase (right now in blender it doesnt let you switch phase without refresh)")."""
    from .session import SESSION

    try:
        if SESSION.has_pending_edits():
            bpy.ops.ridge.refresh()
    except Exception as e:  # never silently: the switch then says why it can't
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "refreshing before switching")


def _on_phase(scene, ctx):
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None or scene.ridge_phase == SESSION.phase_id():
        return
    want = scene.ridge_phase  # (Refresh puts the dropdown back to the phase shown: the one asked for, kept)
    _refresh_first()
    try:
        SESSION.set_phase(want)
        sync_phase_props()
    except RuntimeError as e:
        print(f"Ridge: {e}")
        sync_phase_props()


def start_items(self, ctx):
    from .ridge_core import panel
    from .session import SESSION

    global _START_ITEMS
    _START_ITEMS = (
        [(v, label, "") for v, label in panel.start_choices(SESSION.project, SESSION.phase_id())]
        if SESSION.project
        else []
    )
    return keep("start", _START_ITEMS or [("survey", "Existing, starting", "")])


_AGAINST_ITEMS = []


def against_items(self, ctx):
    from .session import SESSION

    global _AGAINST_ITEMS
    _AGAINST_ITEMS = [(v, label, "") for v, label in SESSION.compare_choices()] if SESSION.project else []
    return keep("against", _AGAINST_ITEMS or [("start", "Terrain, Starting", "")])  # (no project open)


_UNIT_ITEMS = []


def threshold_unit_items(self, ctx):
    """inches / feet (cm / m in a metric project) for the smallest change shown."""
    from .ridge_core import panel
    from .session import SESSION

    global _UNIT_ITEMS
    units = panel.threshold_units(SESSION.project) if SESSION.project else [("in", "inches", 1 / 12)]
    _UNIT_ITEMS = [(k, label, "") for k, label, _size in units]
    return keep("unit", _UNIT_ITEMS)


def _unit_size(scene) -> float:
    from .ridge_core import panel
    from .session import SESSION

    if SESSION.project is None:
        return 1 / 12
    units = panel.threshold_units(SESSION.project)
    try:
        key = scene.ridge_cutfill_units
    except (TypeError, ValueError):  # the units list changed (another project): the first unit
        key = units[0][0]
    return next((size for k, _l, size in units if k == key), units[0][2])


def _get_threshold_shown(scene):
    return float(scene.ridge_cutfill_threshold) / _unit_size(scene)


def _set_threshold_shown(scene, value):
    scene.ridge_cutfill_threshold = float(value) * _unit_size(scene)


def _on_point_size(obj, ctx):
    """A point cloud's point size (Blender only, RDG request 0.8.5): redraw its points that size."""
    from .display import set_point_size

    set_point_size(obj)


def _on_threshold(scene, ctx):
    """Smallest cut or fill colored: recolour the finished terrain."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    if abs(scene.ridge_cutfill_threshold - SESSION.cutfill_threshold_value()) < 1e-9:
        return
    SESSION.cutfill_threshold = float(scene.ridge_cutfill_threshold)
    try:
        SESSION.build_view()
    except Exception as e:
        print(f"Ridge: {e}")


def _on_against(scene, ctx):
    """Cut and fill compared with another terrain: recolour the finished terrain."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None or scene.ridge_cutfill_against == SESSION.compare_against():
        return
    SESSION.compare_to = scene.ridge_cutfill_against
    try:
        SESSION.build_view()
    except Exception as e:
        print(f"Ridge: {e}")


def _on_contour_labels(scene, ctx):
    """Terrain's Contour labels (0.18.8): the view redrawn with them."""
    from .display import contour_interval
    from .session import SESSION

    # 0.31 (Fen 261205): the major's labels at the major interval, the minor's on every other contour
    SESSION.contours.set_contour_labels(major=scene.ridge_contour_labels_major,
                                        minor=scene.ridge_contour_labels_minor,
                                        major_every=float(getattr(scene, "ridge_contours_major_every", 5.0)),
                                        minor_every=float(contour_interval()))  # fmt: skip
    for win in getattr(bpy.context.window_manager, "windows", []):
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def overlay_items(self, ctx):
    """Contours Overlay's choices: None, then the terrains (as Measured against)."""
    from .session import SESSION

    global _OVERLAY_ITEMS
    try:
        got = SESSION.contours.contours_overlay_choices() if SESSION.project is not None else [("", "None")]
    except Exception:
        got = [("", "None")]
    _OVERLAY_ITEMS = [(i or "NONE", label, "") for i, label in got]
    return _OVERLAY_ITEMS


_OVERLAY_ITEMS = []


def _on_overlay(scene, ctx):
    """Contours Overlay (0.18.8): drawn at once."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        v = scene.ridge_contours_overlay
        SESSION.contours.set_contours_overlay("" if v == "NONE" else v)
        from . import display

        display.draw_contours_overlay(SESSION)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "Contours Overlay")


def nc_items(self, ctx):
    """New Contours' From and To: the same terrains as cut and fill's."""
    return against_items(self, ctx)


NO_BASELINE = "terrain"  # (an enum's value can't be empty: "" in the project)


def nc_baseline_items(self, ctx):
    """Baseline contours (0.88.0): the From terrain's own, or a survey's own lines."""
    from .session import SESSION

    got = SESSION.contours.baseline_choices() if SESSION.project else (("", "The From terrain's own contours"),)
    return keep("nc_baseline", [(v or NO_BASELINE, label, "") for v, label in got])


def _on_cut_plants(scene, ctx):
    """Sections › Cut plants on or off (0.81.0): the line drawn or taken away at once."""
    from . import section_view
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    section_view.trim_plants(SESSION)


def _on_show_boundaries(scene, ctx):
    """Show boundaries on or off (0.81.0): drawn at once."""
    from . import zone_view
    from .session import SESSION

    if _SYNC[0]:
        return
    zone_view.draw(SESSION)


def _on_elevation(scene, ctx):
    """Color by elevation on or off (0.26): the terrain's material at once."""
    from . import display
    from .session import SESSION

    if _SYNC[0]:
        return
    SESSION.elevation.elevation_on = bool(scene.ridge_elevation)
    display.apply_terrain_material_all()


def _on_soil_key(item, ctx):
    """A color of the Soils key changed (0.31): kept in the project, and the soils drawn in it."""
    from . import soil_view
    from .ridge_core import log as ridge_log
    from .ridge_core import soils
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        SESSION.soils.set_soil_colour(item.name, soils._hex(tuple(item.colour)))
        soil_view.show(SESSION)
        if SESSION.sections.section_cutting:
            from . import section_view

            section_view._soil_wall(SESSION)
    except Exception as e:  # never silently
        ridge_log.caught(e, "changing a color of the soils' key")


class RidgeSoilKeyItem(bpy.types.PropertyGroup):
    """One color of the Soils key (0.31): its name, and the color it is drawn in."""

    colour: bpy.props.FloatVectorProperty(name="Color", subtype="COLOR", size=3, min=0.0, max=1.0,
                                          description="The color this soil group or horizon is drawn in",
                                          update=undo.marks(_on_soil_key))  # fmt: skip
    detailed: bpy.props.BoolProperty()  # (0.33: a horizon's own row, under Detailed)


def _on_line_weight(item, ctx):
    """A kind of line's Blender weight (0.33): kept in the project, the lines drawn with it."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    from . import linestyle
    from .ridge_core import linework

    SESSION.set_line_weight(item.key, "blender", float(item.weight))
    k = linework.kind(SESSION.project, item.key)
    for name, src in list(linestyle._SOURCE.items()):
        if src[0] == item.key and (src[4] == linework.KINDS[item.key].blender or src[4] == item.get("was", src[4])):
            linestyle._SOURCE[name] = (src[0], src[1], src[2], src[3], k.blender)
    item["was"] = k.blender
    linestyle.restyle_all(SESSION)


class RidgeLineWeightItem(bpy.types.PropertyGroup):
    """One kind of line's weight in Blender (0.33): Lines, under Interface."""

    key: bpy.props.StringProperty()
    label: bpy.props.StringProperty()
    weight: bpy.props.FloatProperty(name="Weight", min=0.05, soft_max=5.0, step=5, precision=2,
                                    description="How thick this kind of line is drawn in Blender (1: as designed)",
                                    update=undo.marks(_on_line_weight))  # fmt: skip


def sync_line_weights(project) -> None:
    """Lines' rows as the project has them (outside drawing)."""
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None or not hasattr(wm, "ridge_line_weights"):
        return
    from .ridge_core import panel

    rows = panel.line_weight_rows(project, "blender")
    have = [(it.key, round(it.weight, 4)) for it in wm.ridge_line_weights]
    if have == [(k, round(w, 4)) for k, _l, w in rows]:
        return
    _SYNC[0] = True
    try:
        wm.ridge_line_weights.clear()
        for key, label, w in rows:
            it = wm.ridge_line_weights.add()
            it.key, it.label, it.weight = key, label, w
            it["was"] = w
    finally:
        _SYNC[0] = False


def sync_soil_key(project) -> None:
    """The Soils key's rows as the project's soils have them (outside drawing: a property can't be
    written while the panel draws)."""
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None or not hasattr(wm, "ridge_soil_key"):
        return
    from .ridge_core import soils

    rows = soils.key(project) if project is not None else []
    have = [(it.name, tuple(round(c, 4) for c in it.colour), it.detailed) for it in wm.ridge_soil_key]
    want = [(name, tuple(round(c, 4) for c in rgb), what == "horizon") for name, rgb, what in rows]
    if have == want:
        return
    _SYNC[0] = True
    try:
        wm.ridge_soil_key.clear()
        for name, rgb, what in rows:
            it = wm.ridge_soil_key.add()
            it.name = name
            it.colour = tuple(rgb)
            it.detailed = what == "horizon"
    finally:
        _SYNC[0] = False


def _on_objects_labels(scene, ctx):
    """Entourage's Show labels (0.58.0): each item's name in the view, or none."""
    from . import view

    view.entourage_labels(bool(scene.ridge_objects_labels))


def _on_soil_switch(scene, ctx):
    """A Soils switch (0.27): the crossing lines, the cuts' colors or the skirt drawn (or taken away) at once."""
    from . import soil_view
    from .ridge_core import log as ridge_log
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    was = SESSION.soils.soil_crossings
    SESSION.soils.soil_crossings = bool(scene.ridge_soil_crossings)
    SESSION.soils.soil_colour_cuts = bool(scene.ridge_soil_colour_cuts)
    SESSION.soils.soil_lines = bool(scene.ridge_soil_lines)
    SESSION.soils.soil_labels = bool(scene.ridge_soil_labels)
    soil_view.show(SESSION)
    if SESSION.sections.section_cutting:  # (0.31: the soil in a section's cut follows its switch at once)
        from . import section_view

        section_view._soil_wall(SESSION)
    if was != SESSION.soils.soil_crossings and SESSION.rails.rail_preview_on:
        try:
            SESSION.build_rail_preview()
        except Exception as e:
            ridge_log.caught(e, "the rail preview's soil lines")


def _on_readout(scene, ctx):
    """The HUD's readout (0.28): on or off, and what it says, at once."""
    from . import readout_view
    from .session import SESSION

    if _SYNC[0]:
        return
    SESSION.readout.readout_selected = bool(scene.ridge_readout_selected)
    SESSION.readout.readout_project = bool(scene.ridge_readout_project)
    SESSION.readout.readout_level = str(scene.ridge_readout_level)
    SESSION.readout.readout_text_size = float(scene.ridge_readout_text_size)
    SESSION.readout.readout_background = tuple(scene.ridge_readout_background)
    SESSION.readout.readout_opacity = float(scene.ridge_readout_opacity)
    readout_view.show(bool(scene.ridge_readout))


def _on_rail_scope(scene):
    """The rail preview for the selected operations or every one shown (0.34): drawn again at once."""
    from .session import SESSION

    if SESSION.project is None:
        return
    try:
        SESSION.rails.set_rail_preview_scope(scene.ridge_rail_scope)
        from . import preview_now

        preview_now()
    except Exception as e:  # never silently
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "choosing which operations the rail preview shows")


def _on_soils(scene, ctx):
    """Soils' own checkbox (0.29, Fen 261205): the whole of soils off, or back, at once."""
    from . import section_view, soil_view
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    SESSION.soils.soils_on = bool(scene.ridge_soils_on)
    soil_view.show(SESSION)
    section_view._soil_wall(SESSION)


def _on_soil_blend(scene, ctx):
    """The width one soil turns into the next over (0.27.3): kept in the IFC; what is drawn follows."""
    from . import soil_view
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    SESSION.soils.set_soil_blend(scene.ridge_soil_blend)
    soil_view.show(SESSION)
    from . import section_view

    section_view._soil_wall(SESSION)


def _on_slope(scene, ctx):
    """Slope Analysis on or off (0.18.7): the terrain's material at once."""
    from .session import SESSION

    if _SYNC[0]:
        return
    SESSION.slope.set_slope(scene.ridge_slope)
    from . import display

    display.apply_terrain_material_all()


def _on_new_contours(scene, ctx):
    """New Contours (0.18.6, Fen 261130): drawn again as soon as a setting changes."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        base = getattr(scene, "ridge_nc_baseline", NO_BASELINE)
        SESSION.contours.set_new_contours(on=scene.ridge_nc_on, start=scene.ridge_nc_start, end=scene.ridge_nc_end,
                                 variance=scene.ridge_nc_variance, moved=scene.ridge_nc_moved,
                                 baseline="" if base == NO_BASELINE else base)  # fmt: skip
        from . import display

        display.draw_new_contours(SESSION)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "New Contours")


def _on_wetness(scene, ctx):
    """Wetness Index shown or not, its design storm, which index (0.66.0): the terrain's material at once."""
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    try:
        sc = scene
        SESSION.wetness.set_wetness(on=sc.ridge_wetness, storm=sc.ridge_wetness_storm, show=sc.ridge_wetness_show)
    except Exception as ridge_error:
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "Wetness Index")
    from . import display

    display.apply_terrain_material_all()


def _wetness_storms(self, ctx):
    from .ridge_core import wetness

    return [(k, label, "") for k, label, _d in wetness.STORMS]


def _wetness_shows(self, ctx):
    from .ridge_core import wetness

    return [(k, label, "") for k, label in wetness.SHOW]


def sync_wetness():
    """The Wetness Index's fields as the project and the session have them."""
    from .ridge_core import wetness
    from .session import SESSION

    sc = bpy.context.scene
    if SESSION.project is None or not hasattr(sc, "ridge_wetness"):
        return
    _SYNC[0] = True
    try:
        st = wetness.settings(SESSION.project)
        sc.ridge_wetness = SESSION.wetness.wetness_on
        sc.ridge_wetness_storm = st["storm"] if st["storm"] != "custom" else wetness.DEFAULT_STORM
        sc.ridge_wetness_show = st["show"]
    except (TypeError, KeyError):
        pass
    finally:
        _SYNC[0] = False


def sync_new_contours():
    from .session import SESSION

    sc = bpy.context.scene
    if SESSION.project is None or not hasattr(sc, "ridge_nc_on"):
        return
    _SYNC[0] = True
    try:
        start, end = SESSION.contours.new_contours_terrains()
        sc.ridge_nc_on = SESSION.contours.new_contours_on
        sc.ridge_nc_variance = SESSION.contours.new_contours_variance
        sc.ridge_nc_moved = SESSION.contours.new_contours_moved
        nc_items(sc, bpy.context)
        sc.ridge_nc_start, sc.ridge_nc_end = start, end
        if hasattr(sc, "ridge_nc_baseline"):
            nc_baseline_items(sc, bpy.context)
            sc.ridge_nc_baseline = SESSION.contours.baseline_contours() or NO_BASELINE
    except (TypeError, KeyError):
        pass
    finally:
        _SYNC[0] = False


def _on_start(scene, ctx):
    from .ridge_core import phases
    from .session import SESSION

    if _SYNC[0] or SESSION.project is None:
        return
    if phases.phase(SESSION.project, SESSION.phase_id())["start"] == scene.ridge_start:
        return
    try:
        SESSION.set_start(scene.ridge_start)
        from .ops import _remember_result

        _remember_result("INFO", "Starting terrain changed: Refresh to rebuild this phase")
    except Exception as e:
        print(f"Ridge: {e}")
        sync_phase_props()


def sync_phase_props():
    """Make the Phase and Starting terrain dropdowns (and Terrain Mode, Precision, the timeline) show the session."""
    sync_precision()
    sync_timeline()
    sync_new_contours()
    sync_wetness()
    from .ridge_core import phases
    from .session import SESSION

    sc = bpy.context.scene
    if SESSION.project is None or not hasattr(sc, "ridge_phase"):
        return
    _SYNC[0] = True
    try:
        sc.ridge_phase = SESSION.phase_id()
        sc.ridge_start = phases.phase(SESSION.project, SESSION.phase_id())["start"]
        sc.ridge_cutfill_against = SESSION.compare_against()
        sc.ridge_cutfill_threshold = SESSION.cutfill_threshold_value()
    except (TypeError, KeyError):
        pass
    finally:
        _SYNC[0] = False


def _redraw_views():
    for win in getattr(bpy.context.window_manager, "windows", []):
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _get_name(self):
    from .ridge_core import team

    return team.my_name()


def _set_name(self, value):
    from .ridge_core import team

    if str(value).strip():
        team.set_my_name(value)


def _firm_prop(key):
    """A firm detail as a window property (0.104.2): read from and kept by ridge_core.firm, never in the .blend."""

    def get(self):
        from .ridge_core import firm

        return firm.get().get(key, "")

    def set(self, value):
        from .ridge_core import firm

        if str(value).strip() != firm.get().get(key, ""):
            firm.set_value(key, value)

    from .ridge_core import panel as _panel

    label, tip = _panel.LABELS[f"firm_{key}"], _panel.TIPS[f"firm_{key}"]
    return bpy.props.StringProperty(name=label, description=tip, get=get, set=set)


def _redraw_view(self, ctx):
    for area in ctx.screen.areas if ctx.screen else []:
        area.tag_redraw()


def _analyses_on_changed(self, ctx):
    """Cut and Fill by Elevation switched: the session told, its solids shown or hidden at once (Fen 261207)."""
    from . import analysis_view
    from .session import SESSION

    on = bool(self.ridge_analyses_on)
    if SESSION.analyses.analyses_on == on:
        return
    SESSION.analyses.set_analyses_on(on)
    if SESSION.project is not None:
        analysis_view.show_all(SESSION)
    for area in ctx.screen.areas if ctx.screen else []:
        area.tag_redraw()


def _tab_picked(self, ctx):
    """A tab clicked: every section of it again (0.105.30: a section shown alone is let go)."""
    self.ridge_focus = ""
    self.ridge_focus_sub = ""


def register():
    for name, prop in _terrain_display_props().items():
        setattr(bpy.types.WindowManager, name, prop)
    # Working Together (0.21): your name as the others see you, kept on this computer (not in the .blend)
    bpy.types.WindowManager.ridge_your_name = bpy.props.StringProperty(
        name="Your name", get=_get_name, set=_set_name,
        description="How the others see you in Working Together and in the project's log (on this computer)",
    )  # fmt: skip
    from .ridge_core import panel as _panel

    for key in _panel.FIRM_KEYS:  # 0.104.2 (Fen 261220): the firm and the author, into every IFC saved
        setattr(bpy.types.WindowManager, f"ridge_firm_{key}", _firm_prop(key))
    bpy.types.Scene.ridge_phase = bpy.props.EnumProperty(
        name="Phase",
        items=phase_items,
        update=undo.marks(_on_phase),
        description="Phases hold their own iterations; each starts from the survey or an earlier phase",
    )
    bpy.types.Scene.ridge_start = bpy.props.EnumProperty(
        name="Starting terrain",
        items=start_items,
        update=undo.marks(_on_start),
        description="What this phase's terrain starts from: the DEM, or an earlier phase's ending terrain",
    )
    from .ridge_core import panel as _labels

    bpy.types.Scene.ridge_terrain_on = bpy.props.BoolProperty(
        name=_labels.LABELS["terrain_on"], default=True, update=undo.marks(_on_terrain_view),
        description=_labels.TIPS["terrain_on"],
    )  # fmt: skip
    bpy.types.Scene.ridge_terrain_view = bpy.props.EnumProperty(
        name="Terrain",
        description=_labels.TIPS["show_terrain"],
        items=[  # a dropdown, Show ending first and by default (RDG request 0.8.5)
            ("FINISHED", _labels.LABELS["terrain_show_end"], "This phase's ending terrain (after its operations)"),
            ("EXISTING", _labels.LABELS["terrain_show_start"], "The terrain this phase starts from"),
        ],
        default="FINISHED",
        update=undo.marks(_on_terrain_view),
    )
    from .ridge_core import xsection_picture as _xp

    bpy.types.Scene.ridge_xsection_preview_size = bpy.props.EnumProperty(  # 0.37 (Fen 261208: small or large)
        name=_labels.LABELS["xsection_preview_size"],
        description=_labels.TIPS["xsection_preview_size"],
        items=[(k.upper(), label, "") for k, label in _xp.SIZES],
        default="SMALL",
    )
    bpy.types.Scene.ridge_show_contours = bpy.props.BoolProperty(
        name=_labels.LABELS["show_contours"],
        default=True,
        update=undo.marks(_on_terrain_view),
        description=_labels.TIPS["show_contours"],
    )
    for _row in ("major", "minor"):  # 0.31 (Fen 261205): each contour row's switches
        setattr(bpy.types.Scene, f"ridge_contours_{_row}", bpy.props.BoolProperty(
            name=_labels.LABELS[f"contours_{_row}"], description=_labels.TIPS[f"contours_{_row}"], default=True,
            update=undo.marks(_on_contour_rows)))  # fmt: skip
        setattr(bpy.types.Scene, f"ridge_contours_{_row}_outside", bpy.props.BoolProperty(
            name="Beyond the property", description=_labels.TIPS["contours_outside_icon"], default=True,
            update=undo.marks(_on_contour_rows)))  # fmt: skip
    bpy.types.Scene.ridge_contours_major_every = bpy.props.FloatProperty(
        name="Major interval", description=_labels.TIPS["contours_major"], default=5.0, min=0.1, soft_max=100.0,
        step=100, precision=0, update=undo.marks(_on_major_interval))  # fmt: skip
    bpy.types.Scene.ridge_contours_property_only = bpy.props.BoolProperty(
        name=_labels.LABELS["property_only"],
        default=False,
        update=undo.marks(_on_contour_extent),
        description=_labels.TIPS["property_only"],
    )
    # 0.95.0 (Fen 261218: "Terrain texture assignments under terrain"): kept in the IFC, read and set through it
    bpy.types.Scene.ridge_terrain_texture = bpy.props.EnumProperty(
        name="Texture",
        description=_panel_tip("terrain_texture"),
        items=_terrain_texture_items,
        get=_terrain_texture_get,
        set=_terrain_texture_set,
    )
    bpy.types.Scene.ridge_terrain_look = bpy.props.EnumProperty(  # 0.96.0: Texture › Material's material
        name="Material", description=_panel_tip("terrain_material"), items=_look_items,
        get=_terrain_look_get, set=_terrain_look_set)  # fmt: skip
    for _season, _v in _SEASONS:
        setattr(bpy.types.Scene, f"ridge_season_look_{_season.lower()}", _season_look_prop(_season))
    from .ridge_core import water as _water

    bpy.types.Scene.ridge_water_show = bpy.props.EnumProperty(  # 0.97.0 (Fen 261219): Geo › Water's Water from
        name="Water from", description=_panel_tip("water_show"), items=[(k, label, "") for k, label in _water.SHOW],
        get=_water_show_get, set=_water_show_set)  # fmt: skip
    bpy.types.Scene.ridge_anti_tiling = bpy.props.BoolProperty(
        name="Break up the repeats", description=_panel_tip("anti_tiling"), get=_anti_tiling_get,
        set=_anti_tiling_set)  # fmt: skip
    # (before 0.96.0, the terrain's one material; read while Texture is None, let go once a look is chosen)
    bpy.types.Scene.ridge_terrain_material = bpy.props.PointerProperty(
        name="Terrain material",
        type=bpy.types.Material,
        description="The terrain's material (Ridge's earth, grass or clay, or any in this file), so it stands "
        "apart from everything else; empty: Ridge's gray",
        update=undo.marks(lambda scene, ctx: _terrain_material_changed()),
    )
    bpy.types.Scene.ridge_label_size = bpy.props.FloatProperty(
        name="Label size",
        description="How big the labels in the view are (ids like A1 and L2, stations, distances, vertices): "
        "1 is Ridge's usual size",
        default=1.0,
        min=0.25,
        max=4.0,
        step=10,
        update=undo.marks(lambda scene, ctx: _redraw_views()),
    )
    bpy.types.Scene.ridge_label_zoom = bpy.props.FloatProperty(
        name="Grow when zoomed in",
        description="How much the labels grow as you zoom in and shrink as you zoom out: 0 keeps them one size",
        default=0.5,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
        update=undo.marks(lambda scene, ctx: _redraw_views()),
    )
    bpy.types.Scene.ridge_line_style = bpy.props.EnumProperty(  # 0.33 (Fen 261206)
        name=_labels.LABELS["line_style"],
        description=_labels.TIPS["line_style"],
        items=[
            (
                "STYLED",
                "Styled",
                "Each kind of line in its color, weight and dashes (Grease Pencil strokes); "
                "wider as the view zooms out, so lines never fade to nothing",
            ),
            ("PLAIN", "Plain", "Blender's own thin lines, no color or weight: always visible, lightest to draw"),
        ],
        default="STYLED",
        update=undo.marks(lambda scene, ctx: _lines_restyled()),
    )
    bpy.types.Scene.ridge_rail_scope = bpy.props.EnumProperty(  # 0.34 (Fen 261207)
        name="Rail preview for",
        description="Rail preview for the operations selected in the list, or for every operation shown",
        items=[
            ("selected", "Selected", "The operations selected in the list"),
            ("all", "All shown", "Every operation shown in the list"),
        ],  # fmt: skip
        default="selected",
        update=undo.marks(lambda scene, ctx: _on_rail_scope(scene)),
    )

    from .ridge_core import panel as _ground_panel

    # 0.77.0: Terrain Precision's lidar points, and the contour offset (Advanced (Terrain)), kept in the project
    def _lidar_items(self, ctx):
        from .session import SESSION

        items = [("", "None", "")]
        if SESSION.project is not None:
            items = [(g, n, "") for g, n in SESSION.precision.lidar_choices()] or items
        _LIDAR_ITEMS[:] = items  # (Blender keeps no reference of its own: kept here)
        return _LIDAR_ITEMS

    def _lidar_get(self):
        from .session import SESSION

        guid = SESSION.precision.lidar_cloud_id() if SESSION.project is not None else ""
        keys = [k for k, _n, _t in _LIDAR_ITEMS] or [""]
        return keys.index(guid) if guid in keys else 0

    def _lidar_set(self, value):
        from .ridge_core import log as ridge_log
        from .session import SESSION

        if SESSION.project is None or not 0 <= value < len(_LIDAR_ITEMS):
            return
        try:
            if SESSION.precision.set_lidar_cloud(_LIDAR_ITEMS[value][0]):
                import time

                SESSION.last_result = ("INFO", "Lidar points chosen: Refresh to rebuild the ground with them",
                                       time.time())  # fmt: skip
        except Exception as e:  # never silently
            ridge_log.caught(e, "choosing the lidar points")

    bpy.types.WindowManager.ridge_lidar_cloud = bpy.props.EnumProperty(
        name=_ground_panel.LABELS["lidar_cloud"], description=_ground_panel.TIPS["lidar_cloud"],
        items=_lidar_items, get=_lidar_get, set=_lidar_set)  # fmt: skip
    # 0.80.0 (Fen 261217): the property boundary and the project area, picked in Terrain Precision; 0.82.0 (no Apply
    # and rebuild terrain): kept when picked, the ground rebuilt with them at the next Refresh
    from .ops import _area_layers, _zone_layers

    def _zone_pick(kind):
        def _set(self, value):
            from .ridge_core import log as ridge_log
            from .session import SESSION

            items = (_zone_layers if kind == "property" else _area_layers).items
            if SESSION.project is None or not 0 <= value < len(items) or items[value][0] == "__keep__":
                return
            try:
                choice = items[value][0]
                changed = (SESSION.precision.set_zone_property_layer(choice) if kind == "property"
                           else SESSION.precision.set_zone_area_layer(choice))  # fmt: skip
                if changed:
                    import time

                    SESSION.last_result = ("INFO", "Kept: Refresh to rebuild the ground with it", time.time())
            except Exception as e:  # never silently
                ridge_log.caught(e, f"choosing the {kind} outline")
                import time

                SESSION.last_result = ("ERROR", str(e), time.time())

        return _set

    bpy.types.WindowManager.ridge_zone_property = bpy.props.EnumProperty(
        name=_ground_panel.LABELS["zone_property"], description=_ground_panel.TIPS["zone_property"],
        items=_zone_layers, get=lambda self: 0, set=_zone_pick("property"))  # fmt: skip
    bpy.types.WindowManager.ridge_zone_area = bpy.props.EnumProperty(
        name=_ground_panel.LABELS["zone_area"],
        description=_ground_panel.TIPS["zone_area"],
        items=_area_layers,
        get=lambda self: 0,
        set=_zone_pick("area"),
    )

    # 0.78.0: how hardscape is made of faces, and its panel tolerance (Anthro > Hardscape), kept in the project
    def _faces_get(self):
        from .ridge_core import hardscape
        from .session import SESSION

        m = SESSION.precision.hardscape_faces() if SESSION.project is not None else "ngons"
        return [k for k, _l in hardscape.FACES].index(m)

    def _faces_set(self, value):
        from .ridge_core import hardscape
        from .ridge_core import log as ridge_log
        from .session import SESSION

        if SESSION.project is None:
            return
        try:
            said = SESSION.precision.set_hardscape_faces(hardscape.FACES[value][0])
            if said:
                import time

                SESSION.last_result = ("INFO", said, time.time())
        except Exception as e:  # never silently
            ridge_log.caught(e, "how hardscape is made of faces")

    from .ridge_core import hardscape as _hs

    bpy.types.WindowManager.ridge_hardscape_faces = bpy.props.EnumProperty(
        name=_ground_panel.LABELS["hardscape_faces"], description=_ground_panel.TIPS["hardscape_faces"],
        items=[(k, label, "") for k, label in _hs.FACES], get=_faces_get, set=_faces_set)  # fmt: skip

    def _ptol_get(self):
        from .session import SESSION

        return float(SESSION.precision.panel_tolerance_in()) if SESSION.project is not None else 0.25

    def _ptol_set(self, value):
        from .ridge_core import log as ridge_log
        from .session import SESSION

        if SESSION.project is None:
            return
        try:
            said = SESSION.precision.set_panel_tolerance(value)
            if said:
                import time

                SESSION.last_result = ("INFO", said, time.time())
        except Exception as e:  # never silently
            ridge_log.caught(e, "the panel tolerance")

    bpy.types.WindowManager.ridge_panel_tolerance = bpy.props.FloatProperty(
        name=_ground_panel.LABELS["panel_tolerance"], description=_ground_panel.TIPS["panel_tolerance"],
        min=0.01, max=12.0, step=5, precision=2, get=_ptol_get, set=_ptol_set)  # fmt: skip

    def _snap_get(self):
        from .session import SESSION

        return float(SESSION.precision.contour_snap()) if SESSION.project is not None else 0.01

    def _snap_set(self, value):
        from .ridge_core import log as ridge_log
        from .session import SESSION

        if SESSION.project is None:
            return
        try:
            said = SESSION.precision.set_contour_snap(value)
            if said:
                import time

                SESSION.last_result = ("INFO", said, time.time())
        except Exception as e:  # never silently
            ridge_log.caught(e, "the contour offset")

    bpy.types.WindowManager.ridge_perf_lidar = bpy.props.BoolProperty(  # (0.82.0: Run performance test)
        name=_ground_panel.LABELS["perf_lidar"], description=_ground_panel.TIPS["perf_lidar"], default=False
    )
    bpy.types.WindowManager.ridge_contour_snap = bpy.props.FloatProperty(
        name=_ground_panel.LABELS["contour_snap"], description=_ground_panel.TIPS["contour_snap"],
        min=0.0, max=1.0, step=0.1, precision=3, get=_snap_get, set=_snap_set)  # fmt: skip

    def _office_get(self):
        from .session import SESSION

        return SESSION.office_crs() if SESSION.project is not None else ""

    def _office_set(self, value):
        from .ridge_core import log as ridge_log
        from .session import SESSION

        if SESSION.project is None:
            return
        try:
            SESSION.set_office_crs(value)
        except Exception as e:  # said in the result line; the box shows what is kept
            ridge_log.caught(e, "setting the office's coordinate system")

    # 0.43: the office's coordinate system (read from and written to the project itself)
    bpy.types.WindowManager.ridge_office_crs = bpy.props.StringProperty(
        name="CAD coordinate system (EPSG)",
        description="The coordinate system the office's CAD work is in, by its EPSG code (empty: the project's own)",
        get=_office_get, set=_office_set)  # fmt: skip
    # 0.34: Cut and Fill by Elevation's switch, kept with the file; 0.70.0 (Fen 261215: "Cut and Fill by Elevation
    # for some reason has a different check box. This should all be standardized"): a setting like the other
    # analyses' switches (drawn by the same prop, turned off and back on by Terrain Analysis's), no longer a button
    bpy.types.Scene.ridge_analyses_on = bpy.props.BoolProperty(
        name="Cut and Fill by Elevation",
        description="On: the analyses shown, and run again at each Refresh. Off: hidden, run only with Run",
        default=False,
        update=undo.marks(_analyses_on_changed),
    )
    bpy.types.Scene.ridge_structure_labels = bpy.props.BoolProperty(  # 0.71.0 (Fen 261215), kept with the .blend
        name="Label structures", description="Each building's name in the 3D view", default=False,
        update=undo.marks(_redraw_view))  # fmt: skip
    for name, what in (("ridge_overlay_rail", "Rail Preview"), ("ridge_overlay_station_labels", "Station Labels"),
                       ("ridge_overlay_grading_limit", "Limit of Grading")):  # fmt: skip
        # 0.70.0 (Fen 261215): off in a new file, as it was saved in one that kept it (its button sets it)
        setattr(bpy.types.Scene, name, bpy.props.BoolProperty(
            name=what, description=f"{what} on when the file was saved", default=False))  # fmt: skip
    bpy.types.Scene.ridge_line_scale = bpy.props.FloatProperty(
        name="Line widths",
        description="How wide a line of 1 mm (QGIS's widths) is drawn in the 3D view, in project units "
        "(0.1, Ridge's own: a 1 mm line about 1 inch wide)",
        default=0.1,  # (linework.BLENDER_LINE_WIDTHS; Fen 261207)
        min=0.0,
        soft_max=5.0,
        step=10,
        update=undo.marks(lambda scene, ctx: _lines_restyled()),
    )

    def _plant_opacity(self, ctx):
        from . import plant_opacity

        plant_opacity.apply()

    # 0.105.22 (Fen 261222: "a universal opacity setting ... from 0 to 100"): every plant drawn so; display only
    bpy.types.Scene.ridge_plant_opacity = bpy.props.IntProperty(
        name="Opacity", min=0, max=100, default=100, subtype="PERCENTAGE",
        description="Every plant (the Plantings' and the Planting Areas') drawn this opaque: 100 % as they are, less "
        "to see through them. Only how they are drawn: nothing is written to the file",
        update=undo.marks(_plant_opacity),
    )  # fmt: skip
    bpy.types.Scene.ridge_plant_level = bpy.props.EnumProperty(
        name="Plants show",
        items=[("BILLBOARD_OUTLINE", "Billboard outlined", "One plane per plant cut to its outline, one flat color, "
                "turned to face the view (or the camera): the lightest"),
               ("BILLBOARD", "Billboard textured", "One plane per plant, its picture, turned to face the view (or "
                "the camera)"),
               ("BILLBOARD_360", "Billboard 360", "One plane per plant facing the view, showing the plant from the "
                "side it's seen from (eight pictures all round, as Deep Tree's trees do)"),
               ("SIMPLE_OUTLINE", "Simple outlined", "Three crossed outlines and a top, one flat color: no "
                "pictures"),
               ("SIMPLE", "Simple textured", "Three crossed planes and a top with the plant's pictures (what the IFC "
                "holds)"),
               ("COMPLEX", "Complex", "The plants' Complex models where they have one (from Botaniq): the heaviest"),
               ("BY_DISTANCE", "By distance", "Each plant by how far it is from the view (or the render camera): "
                "detailed close by, lighter farther away (the distances and levels below)")],
        default="SIMPLE",
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="How the plants are drawn: Billboard, Simple, or the Complex models taken with + Use selected",
    )  # fmt: skip

    def _assembly_filter(self, ctx):
        from . import lists
        from .session import SESSION

        SESSION.assemblies.assembly_search = self.ridge_assembly_search
        SESSION.assemblies.assembly_use = "" if self.ridge_assembly_use == "ALL" else self.ridge_assembly_use
        lists.sync_list("assemblies")

    bpy.types.WindowManager.ridge_assembly_search = bpy.props.StringProperty(
        name="Find", update=undo.marks(_assembly_filter), options={"TEXTEDIT_UPDATE"},
        description="Find assemblies by their name or a material in them",
    )  # fmt: skip
    bpy.types.WindowManager.ridge_assembly_use = bpy.props.EnumProperty(
        name="For",
        description="Which assemblies the list shows, by what they are built for",
        items=(("ALL", "All", "Every assembly"), ("hardscape", "Hardscape", "Paths, drives and patios"),
               ("planting", "Planting", "Planting areas, and the ground round plants")),
        update=undo.marks(_assembly_filter),
    )  # fmt: skip

    def _library_models(self, ctx):
        from . import model_library

        return model_library.picker_items()

    bpy.types.WindowManager.ridge_library_model = bpy.props.EnumProperty(
        name="Model",
        items=_library_models,
        description="The plant model library's models (0.25): each ready to give to a plant",
    )
    # 0.25, Fen 261204: "a random rotation about the Z axis, so the trees don't look like copies ...
    # an inputable variance in scale, defaulting to say 15%". For drawing only; each plant's own,
    # from its GlobalId (ridge_core.plantlife.variation).
    bpy.types.Scene.ridge_plant_random_turn = bpy.props.BoolProperty(
        name="Turn each plant",
        default=True,
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="Each plant turned its own way about its trunk, so no two of a kind look like copies "
        "(Simple and Complex; a Billboard faces the view). Always the same turn for the same plant",
    )
    bpy.types.Scene.ridge_plant_size_variation = bpy.props.FloatProperty(
        name="Size variation",
        default=15.0,
        min=0.0,
        max=50.0,
        subtype="PERCENTAGE",
        precision=0,
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="How much bigger or smaller than its kind's size each plant is drawn (15: from 85% to "
        "115%). For looks only: schedules, reports and QGIS keep the kind's size. 0: all the same",
    )
    bpy.types.Scene.ridge_complex_light = bpy.props.BoolProperty(
        name="Lighter Complex models",
        default=False,
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="Show a lighter copy of each Complex model in the 3D view (made by Ridge from the model, "
        "once); renders use the full model",
    )
    bpy.types.Scene.ridge_complex_light_keep = bpy.props.FloatProperty(
        name="Keep",
        default=15.0,
        min=2.0,
        max=100.0,
        subtype="PERCENTAGE",
        precision=0,
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="How much of each Complex model's detail its lighter copy keeps (15: about a seventh of "
        "its triangles)",
    )
    bpy.types.Scene.ridge_season_materials = bpy.props.BoolProperty(
        name="Seasons by material (experimental)",
        default=False,
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="Complex models: leaves open, turn and fall, and flowers and fruit come and go, patch by "
        "patch through their materials (one model all year) instead of by swapping whole models. Shows in "
        "Material Preview and Rendered; Solid view fades the leaves evenly",
    )
    # By distance (0.22, Fen 261203: "Can we have the tree complexity be driven by the distance away from
    # the viewport camera or camera?"): two distances, three levels
    level_items = [i for i in bpy.types.Scene.bl_rna.properties["ridge_plant_level"].enum_items
                   if i.identifier != "BY_DISTANCE"]  # fmt: skip
    choices = [(i.identifier, i.name, i.description) for i in level_items]
    for key, name, default in (("near", "Close by", "COMPLEX"), ("mid", "Middle", "SIMPLE"),
                               ("far", "Far away", "BILLBOARD")):  # fmt: skip
        setattr(bpy.types.Scene, f"ridge_lod_{key}_level", bpy.props.EnumProperty(
            name=name, items=choices, default=default, update=undo.marks(lambda scene, ctx: _redraw_plants()),
            description=f"How a plant {name.lower()} is drawn"))  # fmt: skip
    from .ridge_core import updates as _updates

    bpy.types.WindowManager.ridge_check_updates = bpy.props.BoolProperty(  # 0.105.24 (kept on this computer)
        name=_labels.LABELS["check_updates"], description=_labels.TIPS["check_updates"],
        get=lambda _wm: _updates.enabled(), set=lambda _wm, on: _updates.set_enabled(on),
    )  # fmt: skip
    bpy.types.Scene.ridge_plant_by_distance_open = bpy.props.BoolProperty(
        name="By distance", default=False, description="Each distance and what shows within it"
    )  # (0.105.23: its caret, in the inputs' column)
    bpy.types.Scene.ridge_lod_near = bpy.props.FloatProperty(
        name="Close by within",
        default=50 * 0.3048,
        min=0.0,
        subtype="DISTANCE",
        unit="LENGTH",
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="Plants this close to the view are drawn Close by",
    )
    bpy.types.Scene.ridge_lod_far = bpy.props.FloatProperty(
        name="Middle out to", default=200 * 0.3048, min=0.0, subtype="DISTANCE", unit="LENGTH",
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="Plants out to here are drawn Middle; beyond, Far "
        "away")  # fmt: skip
    bpy.types.Scene.ridge_plant_px = bpy.props.EnumProperty(
        name="Picture resolution",
        items=[("128", "128 px", "Quickest; fine for plants seen from afar"),
               ("256", "256 px", "Readable at most distances (Ridge's default)"),
               ("512", "512 px", "Sharper close up"),
               ("1024", "1024 px", "Sharpest; slower to render and heavier")],
        default="256",
        description="How sharp each plant's Billboard and Simple pictures are (each of a picture's four views this "
        "many pixels square); used the next time its pictures are rendered",
    )  # fmt: skip
    bpy.types.Scene.ridge_billboard_follow = bpy.props.EnumProperty(
        name="Billboards face",
        items=[("VIEW", "The view", "The viewport you are looking through"),
               ("CAMERA", "The camera", "The scene's camera (for renders)")],
        default="VIEW",
        update=undo.marks(lambda scene, ctx: _redraw_plants()),
        description="What the Billboards turn to face (about Z only)",
    )  # fmt: skip
    # the timeline and the season (0.18.6, Fen 261130): a view setting, moved in real time
    bpy.types.Scene.ridge_timeline = bpy.props.FloatProperty(
        name="Timeline", min=0.0, max=1.0, default=0.0, subtype="FACTOR", precision=3,
        update=undo.marks(_on_timeline), description="The plants on a date (the phases marked below; not to scale)",
    )  # fmt: skip
    bpy.types.Scene.ridge_timeline_on = bpy.props.BoolProperty(
        name="Show growth", default=True, update=undo.marks(_on_timeline),
        description="On: each plant at its size on the timeline's date. Off: every plant at its mature size",
    )  # fmt: skip
    bpy.types.Scene.ridge_timeline_max = bpy.props.IntProperty(
        name="Years", min=1, soft_max=200, default=50, update=undo.marks(_on_timeline),
        description="How many years the timeline runs, from the first phase's date",
    )  # fmt: skip
    bpy.types.Scene.ridge_season = bpy.props.IntProperty(
        name="Season", min=1, max=365, default=172, update=undo.marks(_on_timeline),
        description="The day of the year: leaves are out from each plant's Leaf out to its Leaf fall",
    )  # fmt: skip
    # typed in over each slider (0.22, Fen 261203): the years after a phase; the season's month and day
    bpy.types.Scene.ridge_tl_years = bpy.props.FloatProperty(
        name="Years", min=0.0, soft_max=200.0, precision=1, step=100, get=_typed_years_get,
        set=lambda scene, v: _typed(lambda s: s.timeline.set_timeline_years(v)),
        description="The plants this many years after the phase picked beside it")  # fmt: skip
    bpy.types.Scene.ridge_tl_after = bpy.props.EnumProperty(
        name="After", items=_timeline_after_items, get=_timeline_after_get,
        set=lambda scene, k: _typed(lambda s: s.timeline.set_timeline_years(s.timeline.timeline_view()["years"],
                                                                     after=s.timeline.timeline_view()["phases"][k][0])),
        description="The phase the years count from")  # fmt: skip
    from .ridge_core import panel as _panel

    bpy.types.Scene.ridge_season_month = bpy.props.EnumProperty(
        name="Month", items=[(str(i + 1), m, "") for i, m in enumerate(_panel.MONTHS)], get=_season_month_get,
        set=lambda scene, k: _typed(lambda s: s.timeline.set_season_date(k + 1, _season_day_get(scene))),
        description="The season's month")  # fmt: skip
    bpy.types.Scene.ridge_season_day = bpy.props.IntProperty(
        name="Day", min=1, max=31, get=_season_day_get,
        set=lambda scene, d: _typed(lambda s: s.timeline.set_season_date(_season_month_get(scene) + 1, d)),
        description="The season's day of the month")  # fmt: skip
    bpy.types.Scene.ridge_cutfill = bpy.props.BoolProperty(
        name="Show cut and fill",
        default=False,
        update=undo.marks(_on_cutfill),
        description="Color the ending terrain: red for cut, green for fill",
    )
    bpy.types.Scene.ridge_cutfill_against = bpy.props.EnumProperty(
        name="Compare with",
        items=against_items,
        update=undo.marks(_on_against),
        description=_labels.TIPS["cutfill_against"],
    )
    # (0.81.0) off to start; 0.82.0 (Fen 261217: "Sections and plans cut trees but they dont draw the grease pencil
    # section cut edge"): on to start, as the ground's cut edge is
    bpy.types.Scene.ridge_section_fill_plants = bpy.props.BoolProperty(
        name=_labels.LABELS["section_fill_plants"], description=_labels.TIPS["section_fill_plants"], default=False,
        update=undo.marks(_on_cut_plants))  # fmt: skip
    bpy.types.Scene.ridge_section_cut_plants = bpy.props.BoolProperty(
        name=_labels.LABELS["section_cut_plants"], description=_labels.TIPS["section_cut_plants"], default=True,
        update=undo.marks(_on_cut_plants))  # fmt: skip
    bpy.types.Scene.ridge_show_boundaries = bpy.props.BoolProperty(  # (0.81.0) off to start, kept with the .blend
        name=_labels.LABELS["show_boundaries"], description=_labels.TIPS["show_boundaries"], default=False,
        update=undo.marks(_on_show_boundaries))  # fmt: skip
    bpy.types.Scene.ridge_elevation = bpy.props.BoolProperty(
        name=_labels.LABELS["elevation_colours"],
        description=_labels.TIPS["elevation_colours"],
        update=undo.marks(_on_elevation),
    )
    bpy.types.Scene.ridge_readout = bpy.props.BoolProperty(
        name=_labels.LABELS["readout_on"],
        description=_labels.TIPS["readout_on"],
        default=False,
        update=undo.marks(_on_readout),
    )
    for key in _labels.READOUT_SWITCHES:  # 0.28: what the HUD writes
        setattr(bpy.types.Scene, f"ridge_{key}", bpy.props.BoolProperty(
            name=_labels.LABELS[key], description=_labels.TIPS[key], default=True, update=undo.marks(_on_readout),
        ))  # fmt: skip
    bpy.types.Scene.ridge_readout_level = bpy.props.EnumProperty(
        name=_labels.LABELS["readout_level"], description=_labels.TIPS["readout_level"], default="typical",
        items=[(k, label, "") for k, label in _labels.readout_levels()], update=undo.marks(_on_readout),
    )  # fmt: skip
    # 0.29 (Fen 261205): the HUD's text size and background, to play with
    bpy.types.Scene.ridge_readout_text_size = bpy.props.FloatProperty(
        name=_labels.LABELS["readout_text_size"], description=_labels.TIPS["readout_text_size"], default=12.0,
        min=6.0, max=48.0, step=100, precision=0, update=undo.marks(_on_readout),
    )  # fmt: skip
    bpy.types.Scene.ridge_readout_background = bpy.props.FloatVectorProperty(
        name=_labels.LABELS["readout_background"], description=_labels.TIPS["readout_background"],
        subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.08, 0.08, 0.08), update=undo.marks(_on_readout),
    )  # fmt: skip
    bpy.types.Scene.ridge_readout_opacity = bpy.props.FloatProperty(
        name=_labels.LABELS["readout_opacity"], description=_labels.TIPS["readout_opacity"], default=0.72,
        min=0.0, max=1.0, subtype="FACTOR", update=undo.marks(_on_readout),
    )  # fmt: skip
    bpy.types.Scene.ridge_soils_on = bpy.props.BoolProperty(
        name=_labels.LABELS["soils"], description=_labels.TIPS["soils_on"], default=True, update=undo.marks(_on_soils)
    )
    bpy.types.Scene.ridge_soil_blend = bpy.props.FloatProperty(
        name=_labels.LABELS["soil_blend"], description=_labels.TIPS["soil_blend"], default=25.0, min=0.0,
        soft_max=200.0, step=500, precision=0, update=undo.marks(_on_soil_blend),
    )  # fmt: skip
    bpy.utils.register_class(RidgeSoilKeyItem)
    bpy.utils.register_class(RidgeLineWeightItem)  # 0.33
    bpy.types.WindowManager.ridge_line_weights = bpy.props.CollectionProperty(type=RidgeLineWeightItem)
    bpy.types.WindowManager.ridge_soil_key = bpy.props.CollectionProperty(type=RidgeSoilKeyItem)
    # 0.58.0 (Fen 261213): Entourage's Show labels, off until asked for (the view's, not the IFC's)
    bpy.types.Scene.ridge_objects_labels = bpy.props.BoolProperty(
        name=_labels.LABELS["objects_labels"], description=_labels.TIPS["objects_labels"], default=False,
        update=undo.marks(_on_objects_labels),
    )  # fmt: skip
    # the Soils caret's switches (0.27; 0.31: the soil lines and labels)
    for key in ("soil_crossings", "soil_colour_cuts", "soil_lines", "soil_labels"):
        setattr(bpy.types.Scene, f"ridge_{key}", bpy.props.BoolProperty(
            name=_labels.LABELS[key], description=_labels.TIPS[key],
            default=False,  # (0.36, Fen 261208: the soils' lines and labels off until asked for)
            update=undo.marks(_on_soil_switch),
        ))  # fmt: skip

    def _on_work_area(scene):
        from .session import SESSION

        if SESSION.project is None or SESSION.busy:
            return
        from . import stage

        stage.update(SESSION)

    def _on_species_changed_only(wm):
        from . import lists
        from .session import SESSION

        SESSION.plants.set_species_filter("changed_only", bool(wm.ridge_species_changed_only))
        if SESSION.project is not None:
            lists.sync_list("plant_species")

    bpy.types.WindowManager.ridge_species_changed_only = bpy.props.BoolProperty(  # 0.43: Lib › Plants' filter
        name=_labels.LABELS["species_changed_only"], description=_labels.TIPS["species_changed_only"],
        default=False, update=undo.marks(lambda wm, ctx: _on_species_changed_only(wm)),
    )  # fmt: skip
    bpy.types.Scene.ridge_work_area_on = bpy.props.BoolProperty(  # 0.43 (Fen 261209), kept with the .blend
        name=_labels.LABELS["work_area_on"], description=_labels.TIPS["work_area_on"], default=False,
        update=undo.marks(lambda scene, ctx: _on_work_area(scene)),
    )  # fmt: skip
    # 0.71.0 (Fen 261215): Plans' switch, kept with the .blend
    bpy.types.Scene.ridge_plans_on = bpy.props.BoolProperty(
        name="Plans", description="Cut the model at the plan whose dot is on, and look down on it (display only)",
        default=False, update=undo.marks(lambda scene, ctx: _on_work_area(scene)),
    )  # fmt: skip
    bpy.types.Scene.ridge_sections_on = bpy.props.BoolProperty(  # 0.33 (Fen 261206)
        name=_labels.LABELS["sections_on"], description=_labels.TIPS["sections_on"],
        default=False,  # (0.38, Fen 261208: "Can the Section view be turned totally off by default")
        update=undo.marks(lambda scene, ctx: _on_sections_on(scene)),
    )  # fmt: skip
    bpy.types.Scene.ridge_earth_depth = bpy.props.FloatProperty(  # 0.33 (Fen 261206), project units
        name=_labels.LABELS["earth_depth"], description=_labels.TIPS["earth_depth"], default=3.0, min=0.1,
        soft_max=20.0, update=undo.marks(lambda scene, ctx: _on_earth_depth()),
    )  # fmt: skip
    # 0.33 (Fen 261206): From Ridge Points' tree settings, the project's (read and written in the IFC)
    bpy.types.Scene.ridge_scan_within = bpy.props.EnumProperty(
        name=_labels.LABELS["scan_within"], description=_labels.TIPS["scan_within"], items=_scan_within_items,
        get=_scan_within_get, set=_scan_within_set,
    )  # fmt: skip
    bpy.types.Scene.ridge_scan_trees_as = bpy.props.EnumProperty(  # 0.105.23 (Fen 261222)
        name=_labels.LABELS["scan_trees_as"], description=_labels.TIPS["scan_trees_as"], items=_scan_trees_as_items,
        get=_scan_trees_as_get, set=_scan_trees_as_set,
    )  # fmt: skip
    bpy.types.Scene.ridge_scan_buildings_as = bpy.props.EnumProperty(  # 0.100.0 (Fen 261220)
        name=_labels.LABELS["scan_buildings_as"], description=_labels.TIPS["scan_buildings_as"],
        items=[(k, _labels.LABELS[label], "") for k, label in _panel.SCAN_BUILDINGS_AS],
        get=lambda scene: [k for k, _l in _panel.SCAN_BUILDINGS_AS].index(_scan_get("buildings_as", "light")),
        set=lambda scene, i: _scan_set("buildings_as", _panel.SCAN_BUILDINGS_AS[i][0]),
    )  # fmt: skip
    bpy.types.Scene.ridge_scan_min_height = bpy.props.FloatProperty(
        name=_labels.LABELS["scan_min_height"], description=_labels.TIPS["scan_min_height"], min=0.0, soft_max=100.0,
        get=lambda scene: float(_scan_get("min_height", 0.0)), set=lambda scene, v: _scan_set("min_height", v),
    )  # fmt: skip
    bpy.types.Scene.ridge_scan_min_confidence = bpy.props.FloatProperty(
        name=_labels.LABELS["scan_min_confidence"], description=_labels.TIPS["scan_min_confidence"], min=0.0,
        max=1.0, step=5, get=lambda scene: float(_scan_get("min_confidence", 0.0)),
        set=lambda scene, v: _scan_set("min_confidence", v),
    )  # fmt: skip
    bpy.types.Scene.ridge_scan_show = bpy.props.EnumProperty(
        name=_labels.LABELS["scan_show"], description=_labels.TIPS["scan_show"],
        items=[(k, _labels.LABELS[label], "") for k, label in _panel.SCAN_SHOW],
        get=lambda scene: _SHOW.index(_scan_get("show", "both")),
        set=lambda scene, i: _scan_set("show", _SHOW[i], redraw=True),
    )  # fmt: skip
    # 0.47 (Fen 261210): the USDZ's size: a tabletop model at a scale, or full size on site
    from .ridge_core import arexport as _ar

    bpy.types.Scene.ridge_ar_size = bpy.props.EnumProperty(
        name=_labels.LABELS["ar_size"], description=_labels.TIPS["ar_size"],
        items=[(k, label, "") for k, label in _ar.SIZES], default="200",
    )  # fmt: skip
    # 0.33.1 (Fen 261206): this .blend's plant models kept in it, or in Ridge Files and linked (the .blend's).
    # 0.105.53 (Fen 261224: "I think linked from disk is the move, and by disk I mean the Ridge Files folder that
    # comes with each project"): on unless switched off. A .blend that never had it switched takes the new
    # default: its models go to Ridge Files at its next save.
    bpy.types.Scene.ridge_models_offload = bpy.props.BoolProperty(
        name=_labels.LABELS["models_offload"], description=_labels.TIPS["models_offload"], default=True,
        update=undo.marks(_on_models_offload),
    )  # fmt: skip
    # 0.33 (Fen 261206): Soils › Soil carbon, the project's (read and written in the IFC)
    bpy.types.Scene.ridge_soil_carbon_on = bpy.props.BoolProperty(
        name=_labels.LABELS["soil_carbon_on"], description=_labels.TIPS["soil_carbon_on"],
        get=lambda scene: bool(_soil_carbon_get("on", False)), set=lambda scene, v: _soil_carbon_set(on=bool(v)),
    )  # fmt: skip
    bpy.types.Scene.ridge_soil_carbon_fallback = bpy.props.EnumProperty(
        name=_labels.LABELS["soil_carbon_fallback"], description=_labels.TIPS["soil_carbon_fallback"],
        items=[(k or "__none__", k or _labels.LABELS["soil_carbon_fallback_none"], "") for k in _FALLBACKS],
        get=lambda scene: _FALLBACKS.index(_soil_carbon_get("fallback", "")) if _soil_carbon_get("fallback", "")
        in _FALLBACKS else 0,
        set=lambda scene, i: _soil_carbon_set(fallback=_FALLBACKS[i]),
    )  # fmt: skip
    # 0.32 (Fen 261206): the point cloud plugin's GeoPackage chosen (this computer's: kept in the .blend, never
    # in the IFC)
    bpy.types.Scene.ridge_scan_file = bpy.props.StringProperty(
        name=_labels.LABELS["scan_file"], description=_labels.TIPS["scan_file"], subtype="FILE_PATH"
    )
    bpy.types.Scene.ridge_slope = bpy.props.BoolProperty(
        name=_labels.LABELS["slope_on"], description=_labels.TIPS["slope_on"], update=undo.marks(_on_slope)
    )
    # Wetness Index (0.66.0): shown from the result QGIS saved; its storm and index are the project's
    bpy.types.Scene.ridge_wetness = bpy.props.BoolProperty(
        name=_labels.LABELS["wetness_on"], description=_labels.TIPS["wetness_on"], update=undo.marks(_on_wetness)
    )
    bpy.types.Scene.ridge_wetness_storm = bpy.props.EnumProperty(
        name=_labels.LABELS["wetness_storm"], description=_labels.TIPS["wetness_storm"], items=_wetness_storms,
        update=undo.marks(_on_wetness),
    )  # fmt: skip
    bpy.types.Scene.ridge_wetness_show = bpy.props.EnumProperty(
        name=_labels.LABELS["wetness_show"], description=_labels.TIPS["wetness_show"], items=_wetness_shows,
        update=undo.marks(_on_wetness),
    )  # fmt: skip
    bpy.types.Scene.ridge_contour_labels_major = bpy.props.BoolProperty(
        name=_labels.LABELS["contour_labels_major"], default=False, update=undo.marks(_on_contour_labels),
        description=_labels.TIPS["contour_labels_major"],
    )  # fmt: skip
    bpy.types.Scene.ridge_contour_labels_minor = bpy.props.BoolProperty(
        name=_labels.LABELS["contour_labels_minor"], default=False, update=undo.marks(_on_contour_labels),
        description=_labels.TIPS["contour_labels_minor"],
    )  # fmt: skip
    from .ridge_core.contourservice import ContourService as _CS

    for _name, _default in (("major", "5"), ("minor", "1")):  # 0.29 (Fen 261205): how often they are labelled
        setattr(bpy.types.Scene, f"ridge_contour_labels_{_name}_every", bpy.props.EnumProperty(
            name="Every", description=_labels.TIPS[f"contour_labels_{_name}"], default=_default,
            items=[(f"{x:g}", f"Every {x:g}", "") for x in _CS.CONTOUR_LABEL_EVERY],
            update=undo.marks(_on_contour_labels),
        ))  # fmt: skip
    bpy.types.Scene.ridge_contours_overlay = bpy.props.EnumProperty(
        name=_labels.LABELS["contours_overlay"], items=overlay_items, update=undo.marks(_on_overlay),
        description=_labels.TIPS["contours_overlay"],
    )  # fmt: skip
    bpy.types.Scene.ridge_nc_on = bpy.props.BoolProperty(
        name=_labels.LABELS["new_contours_on"],
        description=_labels.TIPS["new_contours_on"],
        update=undo.marks(_on_new_contours),
    )
    bpy.types.Scene.ridge_nc_start = bpy.props.EnumProperty(
        name=_labels.LABELS["new_contours_start"], items=nc_items, update=undo.marks(_on_new_contours),
        description=_labels.TIPS["new_contours_start"],
    )  # fmt: skip
    bpy.types.Scene.ridge_nc_baseline = bpy.props.EnumProperty(  # (0.88.0)
        name=_labels.LABELS["new_contours_baseline"], items=nc_baseline_items, update=undo.marks(_on_new_contours),
        description=_labels.TIPS["new_contours_baseline"],
    )  # fmt: skip
    bpy.types.Scene.ridge_nc_end = bpy.props.EnumProperty(
        name=_labels.LABELS["new_contours_end"], items=nc_items, update=undo.marks(_on_new_contours),
        description=_labels.TIPS["new_contours_end"],
    )  # fmt: skip
    bpy.types.Scene.ridge_nc_variance = bpy.props.FloatProperty(
        name=_labels.LABELS["new_contours_variance"], min=0.0, soft_max=24.0, default=1.0, precision=2,
        update=undo.marks(_on_new_contours), description=_labels.TIPS["new_contours_variance"],
    )  # fmt: skip
    bpy.types.Scene.ridge_nc_moved = bpy.props.FloatProperty(
        name=_labels.LABELS["new_contours_moved"], min=0.0, soft_max=50.0, default=0.0, precision=1,
        update=undo.marks(_on_new_contours), description=_labels.TIPS["new_contours_moved"],
    )  # fmt: skip
    bpy.types.Scene.ridge_cutfill_units = bpy.props.EnumProperty(
        name="Units", items=threshold_unit_items, description=_labels.TIPS["cutfill_units"]
    )
    bpy.types.Scene.ridge_cutfill_shown = bpy.props.FloatProperty(  # the threshold in the units chosen
        name=_labels.LABELS["cutfill_threshold"],
        description=_labels.TIPS["cutfill_threshold"],
        get=_get_threshold_shown,
        set=_set_threshold_shown,
        min=0.01,
        soft_max=100.0,
        precision=2,
    )
    from .ridge_core import panel as _panel

    bpy.types.Scene.ridge_cutfill_threshold = bpy.props.FloatProperty(
        name=_panel.LABELS["cutfill_threshold"],
        description=_panel.TIPS["cutfill_threshold"],
        default=1 / 12,
        min=0.01,
        max=100.0,
        precision=3,
        update=undo.marks(_on_threshold),
    )
    from .ridge_core import panel as _panel

    bpy.types.WindowManager.ridge_tab = bpy.props.EnumProperty(
        name="Ridge tab",
        description="The group of sections shown below",
        items=[(k, label, _panel.TAB_TIPS[k]) for k, label in _panel.TABS],
        default="general",
        update=undo.marks(_tab_picked),
    )
    # 0.105.30: one section shown alone in the panel (its panel's id; a section inside it to open), ui.show_alone
    bpy.types.WindowManager.ridge_focus = bpy.props.StringProperty(
        name="Section shown alone", options={"SKIP_SAVE"},
        description="The one section shown alone in the Ridge panel (picked from the pop-up menu or the search); "
        "All sections, or a tab, shows every section again")  # fmt: skip
    bpy.types.WindowManager.ridge_focus_sub = bpy.props.StringProperty(
        name="Section inside it", options={"SKIP_SAVE"},
        description="The section inside the one shown alone that the search asked for: opened with it")  # fmt: skip
    bpy.types.WindowManager.ridge_search = bpy.props.StringProperty(  # (0.91.0, Fen 261217)
        name="Search", description=_panel.TIPS["search"], options={"TEXTEDIT_UPDATE"}
    )
    bpy.types.WindowManager.ridge_status_open = bpy.props.BoolProperty(
        name="Details", default=False, description=_labels.TIPS["status"]
    )
    bpy.types.Object.ridge_point_size = bpy.props.FloatProperty(
        name="Point size",
        description="How big each point of this point cloud is drawn (Blender only; 0: automatic, from the "
        "point spacing)",
        default=0.0,
        min=0.0,
        soft_max=1.0,
        precision=3,
        update=undo.marks(_on_point_size),
    )


_SECTIONS_WERE = {"cutting": "", "camera": "", "project": None, "on": None}  # what was on when switched off


def _section_to_cut() -> str:
    """The section Section Views cuts at when switched on with no cut chosen yet: the picked one, else the first."""
    from . import lists
    from .session import SESSION

    ids = [it.id for it in SESSION.sections.section_items()]
    try:
        picked = lists.current("sections")
    except Exception:
        picked = ""
    return picked if picked in ids else (ids[0] if ids else "")


def _on_sections_on(scene):
    """Section Views' main switch (0.33): off, no section line, cut or camera (the model whole, the lines
    whole); on again, the cut and camera that were on."""
    from .session import SESSION

    if SESSION.project is None or SESSION.busy:
        return
    from . import section_view, view

    on = bool(scene.ridge_sections_on)
    try:
        if not on:
            if _SECTIONS_WERE["on"] is True:  # (switched off when it was on: what was on is remembered; off again
                # when already off chooses nothing, so the cut stays on by default: Site A, 0.56.5)
                _SECTIONS_WERE.update(
                    cutting=SESSION.sections.section_cutting,
                    camera=SESSION.sections.section_camera,
                    project=str(SESSION.project.path),
                )
            if SESSION.sections.section_camera:
                section_view.leave_camera(SESSION)
            if SESSION.sections.section_cutting:
                section_view.cut(SESSION, "")
        else:
            if _SECTIONS_WERE["project"] != str(SESSION.project.path):  # (never switched off in this project)
                # Fen 261213: "Under section, cut in viewport should default to on": the picked one, else the first
                _SECTIONS_WERE.update(cutting=_section_to_cut(), camera="", project=str(SESSION.project.path))
            if _SECTIONS_WERE["cutting"] and section_view.object_of(_SECTIONS_WERE["cutting"]) is not None:
                section_view.cut(SESSION, _SECTIONS_WERE["cutting"])
            if _SECTIONS_WERE["camera"] and section_view.object_of(_SECTIONS_WERE["camera"]) is not None:
                section_view.camera(SESSION, _SECTIONS_WERE["camera"])
                SESSION.sections.section_camera = _SECTIONS_WERE["camera"]
        _SECTIONS_WERE["on"] = on
        view.set_collection_visible(view.SUB + "section_lines", on)
    except Exception as e:  # never silently
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "switching the section tools")


def _on_earth_depth():
    from .session import SESSION

    if SESSION.project is not None and not SESSION.busy:
        from . import ground_view

        ground_view.show(SESSION)


def _lines_restyled():
    """Line widths or the Line style changed (0.19; 0.33: the hub's lines only restyled, the rest drawn again)."""
    from .session import SESSION

    if SESSION.project is not None and not SESSION.busy:
        try:
            from . import linestyle

            linestyle.restyle_all(SESSION)
            SESSION.build_view()
        except Exception as e:  # never silently
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "drawing the lines again")


def unregister():
    if hasattr(bpy.types.WindowManager, "ridge_soil_key"):
        del bpy.types.WindowManager.ridge_soil_key
    if hasattr(bpy.types.WindowManager, "ridge_line_weights"):
        del bpy.types.WindowManager.ridge_line_weights
    for cls in (RidgeSoilKeyItem, RidgeLineWeightItem):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:  # (never registered)
            pass
    for name in _terrain_display_props():
        if hasattr(bpy.types.WindowManager, name):
            delattr(bpy.types.WindowManager, name)
    for owner, name in ((bpy.types.WindowManager, "ridge_status_open"), (bpy.types.Object, "ridge_point_size"),
                        (bpy.types.WindowManager, "ridge_tab"),
                        (bpy.types.WindowManager, "ridge_search"),
                        (bpy.types.WindowManager, "ridge_focus"),
                        (bpy.types.WindowManager, "ridge_focus_sub"),
                        (bpy.types.WindowManager, "ridge_office_crs"),
                        (bpy.types.WindowManager, "ridge_lidar_cloud"),
                        (bpy.types.WindowManager, "ridge_zone_property"),
                        (bpy.types.WindowManager, "ridge_zone_area"),
                        (bpy.types.WindowManager, "ridge_contour_snap"),
                        (bpy.types.WindowManager, "ridge_perf_lidar"),
                        (bpy.types.WindowManager, "ridge_hardscape_faces"),
                        (bpy.types.WindowManager, "ridge_panel_tolerance"),
                        (bpy.types.WindowManager, "ridge_species_changed_only"),
                        (bpy.types.WindowManager, "ridge_library_model"),
                        (bpy.types.WindowManager, "ridge_assembly_search"),
                        (bpy.types.WindowManager, "ridge_assembly_use")):  # fmt: skip
        if hasattr(owner, name):
            delattr(owner, name)
    for name in (
        "ridge_structure_labels",
        "ridge_overlay_rail",
        "ridge_overlay_station_labels",
        "ridge_overlay_grading_limit",
        "ridge_label_size",
        "ridge_label_zoom",
        "ridge_line_scale",
        "ridge_line_style",
        "ridge_plant_level",
        "ridge_plant_random_turn",
        "ridge_plant_size_variation",
        "ridge_complex_light",
        "ridge_complex_light_keep",
        "ridge_season_materials",
        "ridge_lod_near_level",
        "ridge_lod_mid_level",
        "ridge_lod_far_level",
        "ridge_lod_near",
        "ridge_lod_far",
        "ridge_plant_by_distance_open",  # (0.105.23)
        "ridge_plant_opacity",  # (0.105.22)
        "ridge_billboard_follow",
        "ridge_plant_px",
        "ridge_timeline",
        "ridge_timeline_on",
        "ridge_timeline_max",
        "ridge_season",
        "ridge_tl_years",
        "ridge_tl_after",
        "ridge_season_month",
        "ridge_season_day",
        "ridge_terrain_material",
        "ridge_terrain_look",
        "ridge_season_look_greenup",
        "ridge_season_look_leaffall",
        "ridge_season_look_dormant",
        "ridge_season_look_thaw",
        "ridge_anti_tiling",
        "ridge_water_show",
        "ridge_terrain_texture",
        "ridge_cutfill",
        "ridge_cutfill_against",
        "ridge_nc_on",
        "ridge_contours_overlay",
        "ridge_elevation",
        "ridge_show_boundaries",
        "ridge_section_cut_plants",
        "ridge_section_fill_plants",
        "ridge_readout",
        "ridge_readout_selected",
        "ridge_readout_project",
        "ridge_readout_level",
        "ridge_readout_text_size",
        "ridge_readout_background",
        "ridge_readout_opacity",
        "ridge_soil_crossings",
        "ridge_soil_blend",
        "ridge_soil_colour_cuts",
        "ridge_earth_depth",
        "ridge_sections_on",
        "ridge_work_area_on",
        "ridge_plans_on",
        "ridge_soil_lines",
        "ridge_soil_labels",
        "ridge_scan_file",
        "ridge_scan_within",
        "ridge_scan_trees_as",
        "ridge_scan_min_height",
        "ridge_scan_min_confidence",
        "ridge_scan_show",
        "ridge_soil_carbon_on",
        "ridge_models_offload",
        "ridge_ar_size",
        "ridge_soil_carbon_fallback",
        "ridge_soils_on",
        "ridge_terrain_on",
        "ridge_contour_labels_major",
        "ridge_contour_labels_minor",
        "ridge_contour_labels_major_every",
        "ridge_contour_labels_minor_every",
        "ridge_slope",
        "ridge_wetness",
        "ridge_wetness_storm",
        "ridge_wetness_show",
        "ridge_nc_start",
        "ridge_nc_baseline",
        "ridge_nc_end",
        "ridge_nc_variance",
        "ridge_nc_moved",
        "ridge_cutfill_threshold",
        "ridge_cutfill_units",
        "ridge_cutfill_shown",
        "ridge_terrain_view",
        "ridge_xsection_preview_size",
        "ridge_show_contours",
        "ridge_contours_property_only",
        "ridge_contours_major",
        "ridge_contours_minor",
        "ridge_contours_major_outside",
        "ridge_contours_minor_outside",
        "ridge_contours_major_every",
        "ridge_phase",
        "ridge_start",
    ):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
