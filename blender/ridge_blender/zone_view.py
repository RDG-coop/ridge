"""Show boundaries (0.81.0, Fen 261217: "an overlay that shows the bounds of the project area and property that are
being used, Maybe a toggle at the top of the terrain precision carrot menu "show boundaries"? Defaulted to off"): the
project area as the terrain is tiled and the property with its buffer (ridge_core.zones.boundaries), each a closed
line lying on the ground, drawn in front: a grease-pencil stroke of its color (0.82.0). Display only: never read
as an edit; drawn again only when what it shows changed."""

from __future__ import annotations

import bpy
import numpy as np

from . import ridge_log

KIND = "zone_boundary"
COLOURS = {"project": (1.0, 0.45, 0.0, 1.0), "property": (0.0, 0.55, 1.0, 1.0)}
WEIGHT = 1.6  # 0.82.0 (Fen 261217: "can you make these grease pencil, different colors and larger so I can see them
# better?"): strokes, as the linework hub draws, about five times a contour's
LIFT_FT = 0.3  # (over the ground, so the line is not lost in it)


def _objects() -> list:
    return [o for o in bpy.data.objects if o.get("ridge_kind") == KIND]


def remove() -> None:
    for o in _objects():
        data = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.curves.remove(data)


def draw(session) -> int:
    """The outlines as the switch and the project have them now. Returns how many are drawn."""
    import shapely

    scene = bpy.context.scene
    p = getattr(session, "project", None)
    if p is None or not getattr(scene, "ridge_show_boundaries", False):
        remove()
        return 0
    from . import view
    from .ridge_core import zones

    try:
        bounds = zones.boundaries(p)
    except Exception as e:  # never silently: none drawn
        ridge_log.caught(e, "the terrain's boundaries")
        remove()
        return 0
    key = (
        repr([(r, shapely.to_wkt(g, rounding_precision=2)) for r, _l, g in bounds])
        + f"|{session.scale}|{session.sid}"
    )
    have = _objects()
    if have and len(have) == len(bounds) and all(o.get("ridge_view_key") == key for o in have):
        return len(have)
    remove()
    sc, oh = session.scale, p.origin[2]
    ft = 0.3048 / p.length_unit.metres
    grade = session.grade()
    col = view.collection("group:terrain") or scene.collection
    for role, label, geom in bounds:
        cu = bpy.data.curves.new(label, "CURVE")
        cu.dimensions = "3D"
        for poly in shapely.get_parts(geom):
            if poly.geom_type != "Polygon":
                continue
            for ring in [poly.exterior, *poly.interiors]:
                xy = np.asarray(shapely.segmentize(ring, 2.0 * ft).coords, float)[:-1, :2]
                if len(xy) < 3:
                    continue
                z = np.asarray(grade.sample(xy), float)
                z = np.where(np.isfinite(z), z, np.nanmedian(z) if np.isfinite(z).any() else 0.0) + LIFT_FT * ft
                sp = cu.splines.new("POLY")
                sp.points.add(len(xy) - 1)
                co = np.column_stack([xy * sc, (z + oh) * sc, np.ones(len(xy))])
                sp.points.foreach_set("co", co.astype(np.float32).ravel())
                sp.use_cyclic_u = True
        obj = bpy.data.objects.new(label, cu)
        obj["ridge_kind"], obj["ridge_role"], obj["ridge_view_key"] = KIND, role, key
        obj.color = COLOURS.get(role, (1.0, 1.0, 1.0, 1.0))
        obj.show_in_front = True
        obj.hide_select = True
        col.objects.link(obj)
        from . import linestyle

        linestyle.apply(obj, COLOURS.get(role, (1.0, 1.0, 1.0, 1.0)), linestyle.weight_width(WEIGHT, sc))
    return len(bounds)
