"""A material's preview in Blender's panel (0.44, Fen 261210: "If the material selector can have a little material
preview too with scale"): its pattern or picture at its scale with a scale bar (ridge_core.materials.swatch, the same
QGIS shows), as a preview image of Ridge's own (bpy.utils.previews): nothing is added to the .blend."""

from __future__ import annotations

import bpy
import numpy as np

from .ridge_core import log as ridge_log

NAME = "ridge_material"
_STATE = {"pcoll": None, "key": None, "caption": ""}


def _collection():
    if _STATE["pcoll"] is None:
        import bpy.utils.previews

        _STATE["pcoll"] = bpy.utils.previews.new()
    return _STATE["pcoll"]


def picture_pixels(path):
    """The picture's pixels (h, w, 4) uint8 rows from the top, read with Blender (None when it can't be read)."""
    if path is None:
        return None
    try:
        img = bpy.data.images.load(str(path), check_existing=True)
    except RuntimeError:
        return None
    w, h = img.size
    if not w or not h:
        return None
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    return (px.reshape(h, w, 4)[::-1] * 255).astype(np.uint8)


def update(session, name):
    """The preview of the material called name, painted if its look changed. Returns it (its icon_id) or None."""
    from .ridge_core import materials

    if session.project is None or not name:
        return None
    lk = materials.look(session.project, name)
    key = (id(session.project), name, repr(sorted(lk.items())))
    pcoll = _collection()
    p = pcoll.get(NAME)
    if p is not None and _STATE["key"] == key:
        return p
    pic = picture_pixels(materials.picture_path(session.project, lk)) if lk["pattern"] == "picture" else None
    img, caption = session.assemblies.material_swatch(name, picture=pic)
    img = img[::-1]  # (Blender's rows start at the bottom)
    if p is None:
        p = pcoll.new(NAME)
    n = img.shape[0]
    flat = (img.astype(np.float32) / 255.0).ravel()
    p.image_size = (n, n)
    p.image_pixels_float.foreach_set(flat)
    p.icon_size = (n, n)
    p.icon_pixels_float.foreach_set(flat)
    _STATE["key"], _STATE["caption"] = key, caption
    return p


def draw(layout, session, name) -> None:
    try:
        p = update(session, name)
    except Exception as e:  # never in the way of the panel: said in the log
        p = None
        ridge_log.caught(e, "drawing the material's preview")
    if p is None:
        return
    col = layout.column(align=True)
    col.template_icon(icon_value=p.icon_id, scale=6.0)
    col.label(text=_STATE["caption"])
