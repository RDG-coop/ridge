"""The profile preview in Blender's panel (0.37, Fen 261208: "a picture would be best, dont want in the
viewport ... a size for this too, maybe small and large"): the selected cross-section's 2D drawing
(ridge_core.xsection_picture, the same one QGIS shows) as a panel picture. It is a preview image of Ridge's
own (bpy.utils.previews), not a datablock: nothing is added to the .blend, and it is painted again only
when the cross-section changes."""

from __future__ import annotations

import bpy
import numpy as np

from .ridge_core import log as ridge_log
from .ridge_core import xsection_picture

NAME = "ridge_xsection"
SCALES = {"small": 9.0, "large": 18.0}  # the picture's side, in rows of the panel
_STATE = {"pcoll": None, "key": None, "caption": "", "lines": []}


def _collection():
    if _STATE["pcoll"] is None:
        import bpy.utils.previews

        _STATE["pcoll"] = bpy.utils.previews.new()
    return _STATE["pcoll"]


def size() -> str:
    return str(getattr(bpy.context.scene, "ridge_xsection_preview_size", "small")).lower()


def update(session, name):
    """The picture of the cross-section called name, painted if it changed. Returns the preview (its
    `icon_id` is what a panel draws), or None when there is no such cross-section to draw."""
    if session.project is None or not name:
        return None
    _prof, recipe = session.xsections._xs(name)
    key = (id(session.project), name, recipe.to_json())
    pcoll = _collection()
    p = pcoll.get(NAME)
    if p is not None and _STATE["key"] == key:
        return p
    pic = xsection_picture.picture(session.project, recipe)
    img = xsection_picture.raster(pic)[::-1]  # (Blender's rows start at the bottom)
    if p is None:
        p = pcoll.new(NAME)
    n = img.shape[0]
    p.image_size = (n, n)
    p.image_pixels_float.foreach_set((img.astype(np.float32) / 255.0).ravel())
    # (the same picture as the small icon, so it shows wherever Blender asks for either)
    p.icon_size = (n, n)
    p.icon_pixels_float.foreach_set((img.astype(np.float32) / 255.0).ravel())
    _STATE["key"], _STATE["caption"] = key, xsection_picture.caption(pic)
    _STATE["lines"] = xsection_picture.caption_lines(pic)
    return p


def caption() -> str:
    return _STATE["caption"]


def draw(layout, ctx, session, name) -> None:
    """The picture, its size and what it shows (never in the way of the panel: a fault is said in the log)."""
    try:
        p = update(session, name)
    except Exception as e:
        # (should Blender refuse the painting while it draws a panel: painted a moment later, then drawn)
        p = None
        if _STATE.get("late") != name:
            _STATE["late"] = name
            ridge_log.caught(e, "drawing the profile preview")
            bpy.app.timers.register(lambda: _late(session, name), first_interval=0.05)
    if p is None:
        layout.label(text="No picture of this cross-section", icon="INFO")
        return
    col = layout.column(align=True)
    col.template_icon(icon_value=p.icon_id, scale=SCALES.get(size(), SCALES["small"]))
    from . import lists
    from .ridge_core import panel

    lists.split_row(layout, panel.LABELS["xsection_preview_size"]).prop(
        ctx.scene, "ridge_xsection_preview_size", text=""
    )
    words = layout.column(align=True)
    for line in _STATE["lines"]:  # (short lines: one long one was cut off, Fen's screenshot 261208)
        words.label(text=line)


def _late(session, name):
    try:
        update(session, name)
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    except Exception as e:  # never silently
        ridge_log.caught(e, "painting the profile preview")
    return None


def forget() -> None:
    """A project let go: its picture with it."""
    _STATE["key"] = None


def unregister() -> None:
    if _STATE["pcoll"] is not None:
        import bpy.utils.previews

        bpy.utils.previews.remove(_STATE["pcoll"])
        _STATE.update(pcoll=None, key=None, caption="")
