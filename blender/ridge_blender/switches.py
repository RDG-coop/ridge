"""Each section's own switch (0.34, Fen 261207: "Like section views has ... a checkbox toggle next to its top level
carrot ... A master on and off switch for each"): what it shows or hides is ridge_core.panel.SHOW_SWITCHES, by role.
A group's or a sub-folder's collection is switched off in the view layer; objects of a kind are switched off one by
one (and marked, so only those are switched on again). Terrain Analysis's switch turns its own analyses off and back
on as they were. Kept with the file (Scene.ridge_show_<key>); put on again after every redraw."""

from __future__ import annotations

import bpy

from . import undo
from .ridge_core import log as ridge_log

OFF = "ridge_switched_off"  # on an object this switched off
SOURCE_KIND = "ridge_section_kind"  # on a section's cut copy: the kind of what it is a copy of
KINDS = {
    "plants": ("plant",),
    "hardscape": ("hardscape",),
    "retaining_walls": ("retaining_wall",),
    "areas": ("areas",),
    "linears": ("linears",),
    "targets": ("targets",),
    "stations": ("stations",),
    "rail_preview": ("rail_preview",),
    "station_labels": (),
    "profiles": (),
    "planting_area_plants": (),
}
REDRAWS = ("hardscape",)  # sections whose switch changes what other things look like: the view is drawn again
ANALYSIS_PROPS = {
    "cutfill": "ridge_cutfill",
    "slope": "ridge_slope",
    "new_contours": "ridge_nc_on",
    "wetness": "ridge_wetness",
    "analyses": "ridge_analyses_on",
}  # (0.67.0: Wetness too, Fen 261215; 0.70.0: Cut and Fill by Elevation a setting like the rest)
_WERE: dict = {}  # Terrain Analysis's switches as they were when it was turned off


def prop(key) -> str:
    return f"ridge_show_{key}"


def is_on(key) -> bool:
    return bool(getattr(bpy.context.scene, prop(key), True))


def roles_off() -> set:
    """Every role switched off now."""
    from .ridge_core import panel

    return {r for k, roles in panel.SHOW_SWITCHES.items() if not is_on(k) for r in roles}


def _layer_collection(col):
    def find(lc):
        if lc.collection == col:
            return lc
        for c in lc.children:
            r = find(c)
            if r is not None:
                return r
        return None

    return find(bpy.context.view_layer.layer_collection)


def _collection_of(role):
    from . import view

    return view.collection(role) if role.startswith("group:") else view.collection(view.SUB + role)


def apply() -> None:
    """Every section's switch as it stands (after a redraw, or one switched)."""
    from .ridge_core import panel

    try:
        tell()
        off = roles_off()
        for roles in panel.SHOW_SWITCHES.values():
            for role in roles:
                hide = role in off
                col = _collection_of(role)
                if col is not None:
                    lc = _layer_collection(col)
                    if lc is not None and lc.hide_viewport != hide:
                        lc.hide_viewport = hide
                kinds = KINDS.get(role, ())
                if not kinds:
                    continue
                for o in bpy.data.objects:
                    # (0.35, Fen 261207: Hardscape off left a section's cut copies of it showing)
                    if o.get("ridge_kind") not in kinds and o.get(SOURCE_KIND) not in kinds:
                        continue
                    if hide and not o.hide_viewport:
                        o.hide_viewport, o[OFF] = True, True
                    elif not hide and o.get(OFF):
                        # (one a cutting section keeps off, its cut copy shown in its place, stays off)
                        o.hide_viewport = bool(o.get("ridge_section_exact_off"))
                        del o[OFF]
    except Exception as e:  # never silently
        ridge_log.caught(e, "the sections' own switches")


def tell() -> None:
    """The session told which sections are switched off: the HUD leaves them out of its numbers (0.37, Fen
    261208: "Kill switch, should totally turn it off, so it wouldnt appear in the hud numbers")."""
    from .ridge_core import panel
    from .session import SESSION

    SESSION.readout.set_sections_off(k for k in panel.SHOW_SWITCHES if not is_on(k))


BEFORE_OFF = "ridge_terrain_before_operations_off"  # on the scene: the terrain shown before Operations went off


def _operations(scene, on) -> None:
    """Terrain Operations off shows the ungraded ground (Fen 261208): the terrain this phase starts from; on
    again, the terrain that was shown before."""
    if not on:
        if scene.ridge_terrain_view != "EXISTING":
            scene[BEFORE_OFF] = scene.ridge_terrain_view
            scene.ridge_terrain_view = "EXISTING"
    elif scene.get(BEFORE_OFF):
        was = str(scene[BEFORE_OFF])
        del scene[BEFORE_OFF]
        scene.ridge_terrain_view = was


def blocks(col) -> bool:
    """Whether a collection is one a section's switch keeps off (the eye of an item in it doesn't switch it on)."""
    off = roles_off()
    return any(_collection_of(r) == col for r in off)


def switched(key):
    """A section's switch changed (its property's update)."""

    def update(scene, ctx):
        from .session import SESSION

        if key == "grading":
            _analyses(scene, is_on(key))
        if key == "operations" and SESSION.project is not None:
            _operations(scene, is_on(key))
        if key == "clearing" and SESSION.project is not None and not getattr(SESSION, "building_view", False):
            # (0.105.23, Fen 261222: "The main check box next to its panel carrot should shut off or start up the
            # entire process below it": no clearing clears from the next Refresh, not only its lines hidden)
            try:
                if SESSION.clearings.set_all_on(is_on(key)):
                    from . import lists

                    lists._note("Clearing switched " + ("on" if is_on(key) else "off") + ": Refresh to apply")
            except Exception as e:  # never silently
                ridge_log.caught(e, "switching all clearing")
        if key in ("labels", "dimensions", "leaders"):  # (0.56: drawn over the view, not objects: redrawn)
            if key != "labels":  # (0.105.45: their lines in the view go and come with them)
                try:
                    from . import note_view

                    note_view.show()
                except Exception as e:  # never silently
                    ridge_log.caught(e, "showing the dimensions' and leaders' lines")
            for win in getattr(ctx.window_manager, "windows", ()) if ctx is not None else ():
                for area in win.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()
        if SESSION.project is not None:
            if key in REDRAWS and not getattr(SESSION, "building_view", False):
                # off is off altogether (0.36, Fen 261208, "a hard kill switch"): what the section does to
                # other things goes with it (the terrain cut out under the paving), so the view is drawn
                # again; only what it touches is made again
                try:
                    SESSION.build_view()
                except Exception as e:  # never silently
                    ridge_log.caught(e, f"drawing the view again with {key} switched")
            apply()
            from . import stage

            stage.update(SESSION)  # (0.35: what is cut, and the ground, follow what is shown)

    return update


def _analyses(scene, on) -> None:
    """Terrain Analysis off: its analyses off, remembered; on: back as they were."""
    if not on:
        _WERE.clear()
        _WERE.update({k: bool(getattr(scene, p, False)) for k, p in ANALYSIS_PROPS.items()})
        for p in ANALYSIS_PROPS.values():
            if getattr(scene, p, False):
                setattr(scene, p, False)
        return
    for k, p in ANALYSIS_PROPS.items():
        if _WERE.get(k) and not getattr(scene, p, False):
            setattr(scene, p, True)
    _WERE.clear()


def register():
    from .ridge_core import panel

    for key in panel.SHOW_SWITCHES:
        setattr(bpy.types.Scene, prop(key), bpy.props.BoolProperty(
            name=panel.LABELS["show_section"], description=panel.TIPS["show_section"], default=True,
            update=undo.marks(switched(key))))  # fmt: skip


def unregister():
    from .ridge_core import panel

    for key in panel.SHOW_SWITCHES:
        if hasattr(bpy.types.Scene, prop(key)):
            delattr(bpy.types.Scene, prop(key))
