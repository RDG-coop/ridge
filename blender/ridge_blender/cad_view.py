"""Linked CAD drawings in Blender (0.19, Fen 261201): each drawing a collection "CAD: <name>" under
Context, one curve object per drawing layer and kind (lines; hatch outlines; annotation lines),
draped on the terrain shown, styled with the layer's look (linestyle). Texts are left to QGIS.
Rebuilt only when the drawing's copy, its options or the terrain changed.
"""

from __future__ import annotations

import hashlib

import bpy
import numpy as np
import shapely

from . import linestyle, view
from .ridge_core import cad
from .ridge_core import layerstyles as ls
from .ridge_core import log as ridge_log
from .ridge_core.background import unique_rows
from .ridge_core.naming import Names

KIND = "cad"
DRAPE_EVERY = 2.0  # project units: points added along long lines so they follow the ground


def collection_for(link, create=True):
    role = f"cad:{link.GlobalId}"
    col = view.collection(role)
    if col is None and create:
        col = bpy.data.collections.new(Names.cad(link.Name))
        col[view.ROLE] = role
        parent = view.collection("group:context")
        if parent is not None:
            parent.children.link(col)
    if col is not None and col.name != Names.cad(link.Name):
        col.name = Names.cad(link.Name)
    return col


def layer_collection(guid):
    col = view.collection(f"cad:{guid}")

    def find(lc):
        if lc.collection == col:
            return lc
        for c in lc.children:
            r = find(c)
            if r is not None:
                return r
        return None

    return find(bpy.context.view_layer.layer_collection) if col is not None else None


def remove_except(guids: set) -> None:
    for col in list(bpy.data.collections):
        role = str(col.get(view.ROLE) or "")
        if role.startswith("cad:") and role[4:] not in guids:
            for o in list(col.objects):
                linestyle.remove(o)
            bpy.data.collections.remove(col)


def look(project, link, info, scene, scale):
    """(rgba, width in Blender units, dash in project units or None) of one look of a drawing layer:
    Blender's own look for the layer, else QGIS's style of that look (when QGIS saved one), else the
    drawing's own (a polyline's width in the drawing's lengths, else its lineweight)."""
    st, own = ls.line_look(project, f"cad:{link.GlobalId}:{info['Layer']}")
    if not own:
        q = ls.LayerStyles(project).get(f"cad:{link.GlobalId}:{cad.style_key(info)}")
        st = q if q is not None and q.line is not None else None
    per_mm = float(getattr(scene, "ridge_line_scale", 0.5))
    one = cad.one_color(link)  # (0.34, Fen 261207: every line of the drawing in one color)
    if st is not None and st.line is not None:
        dash = tuple(d * per_mm for d in st.dash) if st.dash else (None if own else _map_dash(project, info))
        rgba = ls.rgba_of(one) if one else (st.line if own else _white_for_black(st.line))
        return rgba, linestyle.width_of(st.width_mm, scene, scale), dash
    width = (info["WidthMap"] / project.map_scale * scale if info.get("WidthMap")
             else linestyle.width_of(info["WidthMm"], scene, scale))  # fmt: skip
    return (ls.rgba_of(one) if one else _white_for_black(ls.rgba_of(info["Color"]))), width, _map_dash(project, info)


def _white_for_black(rgba):
    """The drawing's white-or-black (CAD's color 7, black on paper as QGIS draws it) white in Blender (0.44, Fen
    261210: "the CAD is set to white but it shows in black ... draw it literally white"). A look chosen in Blender
    for the layer stays as chosen."""
    r = tuple(rgba)
    return (1.0, 1.0, 1.0, *r[3:4]) if len(r) >= 3 and max(r[:3]) < 1e-6 else r


def _map_dash(project, info):
    d = info.get("Dash")
    return tuple(float(x) / project.map_scale for x in d) if d else None


class _Ground:
    """A ground function as a sampler (its .sample)."""

    def __init__(self, fn):
        self.sample = fn


def _cover(session):
    """Where the hardscape covers the ground in the state shown (worked out once per drawing)."""
    from .ridge_core import beneath

    return beneath.cover(session.project, session.sid)


def _key(session, link, terrain_key) -> str:
    h = hashlib.sha1()
    prm = cad.params(link)
    h.update(repr(sorted(prm.items())).encode())
    h.update(terrain_key.encode())
    h.update(str(getattr(bpy.context.scene, "ridge_line_scale", 0.5)).encode())
    from .ridge_core import beneath

    h.update(str(beneath.below(session.project, f"cad:{link.GlobalId}")).encode())  # (0.45)
    for el in cad.pieces(session.project, link):
        h.update(el.GlobalId.encode())
        h.update(repr(look(session.project, link, cad.piece_info(el), bpy.context.scene, 1.0)).encode())
    return h.hexdigest()[:16]


def build(session, terrain_key: str, skip_hidden: bool = False) -> set:
    """Every linked drawing drawn (or kept as it is). Returns the names of the objects. skip_hidden
    (a phase or state switch): a hidden drawing left as it is, drawn again when it's shown."""
    with ls.held():
        return _build(session, terrain_key, skip_hidden)


def _build(session, terrain_key, skip_hidden) -> set:
    p = session.project
    keep, guids = set(), set()
    for link in cad.links(p):
        guids.add(link.GlobalId)
        col = collection_for(link)
        hidden = session.item_hidden("cad", link.GlobalId)
        if skip_hidden and hidden and col.objects:  # (Fen 261202: a switch shouldn't redraw what isn't shown)
            keep.update(o.name for o in col.objects)
            col["ridge_cad_key"] = ""
            lc = layer_collection(link.GlobalId)
            if lc is not None:
                lc.hide_viewport = True
            continue
        key = _key(session, link, terrain_key)
        if col.get("ridge_cad_key") == key and col.objects:
            keep.update(o.name for o in col.objects)
            continue
        old = {o.get("ridge_cad_piece", ""): o for o in col.objects}
        grade = session.grade()
        ground = _ground_ids(session)
        from .ridge_core import beneath

        if beneath.below(p, f"cad:{link.GlobalId}"):  # (0.45: hidden under the hardscape; display only)
            shape = _cover(session)
            grade = _Ground(beneath.ground_beneath(p, session.sid, grade.sample, shape))
            mark = hashlib.sha1(shape.wkb).hexdigest()[:12] if shape is not None else "none"
            ground = (ground[0], ground[1], (*ground[2], f"beneath:{mark}"))  # (its pieces drawn again when it moves)
        for el in cad.pieces(p, link):
            if not cad.shown(link, el):
                continue
            info = cad.piece_info(el)
            rgba, width, dash = look(p, link, info, bpy.context.scene, session.scale)
            flat = _FLAT.get((el.GlobalId, dash))
            if flat is None:
                lines = cad.piece_lines(p, el)
                flat = _FLAT[(el.GlobalId, dash)] = _flat(info["Layer"], lines, dash) if lines else []
            if not flat:
                continue
            # kept when the look and the ground under it are as before (Fen 261202: a phase switch
            # redrew every layer; most lie on ground the switch doesn't change)
            pkey = _piece_key(el, rgba, width, dash, flat, session, ground)
            obj = old.pop(pkey, None)
            if obj is None:
                obj = _curve(session, f"{info['Layer']} ({info['Kind']})", None, dash, grade, el.GlobalId,
                             rgba=rgba, width=width)  # fmt: skip
                if obj is None:
                    continue
                obj[view.KIND] = KIND
                obj["ridge_cad_layer"] = info["Layer"]
                obj["ridge_cad_kind"] = info["Kind"]
                obj["ridge_cad_piece"] = pkey
                col.objects.link(obj)
            keep.add(obj.name)
        for o in old.values():
            linestyle.remove(o)
        col["ridge_cad_key"] = key
        lc = layer_collection(link.GlobalId)
        if lc is not None:
            lc.hide_viewport = session.item_hidden("cad", link.GlobalId)
    remove_except(guids)
    return keep


_FLAT: dict = {}  # (piece GlobalId, dash): its lines in plan, densified and dashed (the same in every phase)
_UNDER: dict = {}  # (piece GlobalId, dash, tile size): the tiles its lines cross


def _ground_ids(session) -> tuple:
    """(tile size, {tile key: its element's id}, the rest) of the ground the drawing is draped on:
    the tiles the grade sampler reads, and the zone (and untiled) surfaces it falls back to."""
    from .ridge_core import terrain
    from .ridge_core.zones import zone_surfaces

    g = session.grade()
    rest = tuple(sorted(el.id() for el in zone_surfaces(session.project).values()))
    if g.layers is not None or not g.size:  # (untiled: every surface counts)
        rest += tuple(sorted(el.id() for el in terrain.surfaces(session.project)))
        return None, {}, rest
    return float(g.size), {k: el.id() for k, el in g.view.items()}, rest


def _piece_key(el, rgba, width, dash, flat, session, ground) -> str:
    """What one layer's object is drawn from: its piece, look, scale and the ground under it."""
    size, ids, rest = ground
    under = ()
    if size:
        keys = _UNDER.get((el.GlobalId, dash, size))
        if keys is None:
            pts = np.concatenate(flat)
            keys = _UNDER[(el.GlobalId, dash, size)] = [
                (int(i), int(j)) for i, j in unique_rows(np.floor(pts / size).astype(np.int64))
            ]
        under = tuple((k, ids.get(k, 0)) for k in keys)
    h = hashlib.sha1(repr((el.GlobalId, tuple(rgba), round(float(width), 6), dash, session.scale,
                           session.project.origin[2], under, rest)).encode())  # fmt: skip
    return h.hexdigest()[:16]


def _flat(name, lines, dash) -> list:
    """The lines in plan, densified for draping and cut into dashes: what doesn't change when only
    the terrain does (Fen 261202: a phase switch redrew the drawing, 12 s, mostly dashing)."""
    out = []
    for xy, closed in lines:
        if closed and len(xy) > 2:
            xy = np.vstack([xy, xy[:1]])
        try:  # one line that can't be drawn mustn't stop the rest of the drawing (Fen 261202: "sparse")
            dense = np.asarray(shapely.segmentize(shapely.LineString(xy), DRAPE_EVERY).coords)[:, :2]
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, f"draping a line of {name}")
            continue
        out += [piece for piece in (ls.dash_pieces(dense, dash) if dash else [dense]) if len(piece) >= 2]
    return out


def _curve(session, name, lines, dash, grade, guid="", rgba=(0.0, 0.0, 0.0, 1.0), width=None):
    """One line object of these lines (local plan coordinates), draped on the ground, dashed: drawn by the
    linework hub (0.33: lifted off the ground, cut to the section, Styled or Plain)."""
    from .ridge_core import linework

    key = (guid, dash)
    pieces = _FLAT.get(key) if guid else None
    if pieces is None:
        pieces = _flat(name, lines, dash)
        if guid:
            _FLAT[key] = pieces
    if not pieces:
        return None
    flat = np.concatenate(pieces)
    z = np.asarray(grade.sample(flat), float)  # (all its points at once)
    z[~np.isfinite(z)] = np.nanmedian(z) if np.isfinite(z).any() else 0.0
    local, at = [], 0
    for piece in pieces:
        local.append(np.column_stack([piece, z[at : at + len(piece)]]))
        at += len(piece)
    per = float(getattr(bpy.context.scene, "ridge_line_scale", 0.5)) * session.scale
    weight = width / per if width is not None and per > 0 else linework.KINDS["context"].blender
    return linestyle.lines(session, name, "context", None, polylines=local, rgba=rgba, weight=weight, dash=())
