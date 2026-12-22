"""Soils in Blender (0.27, Fen 261204; ridge_core.soils): everything here is worked out from the
soil units, the test pits and the terrain, and drawn in a "Soils" folder of Terrain + Grading.
Nothing of it is an edit (edits._diff leaves these kinds alone).

* **Outlines**: each soil unit's outline on the ground, each test pit a small marker.
* **Crossing lines** (a switch): dotted lines on the graded ground where it passes the bottom of
  a horizon (brown), bedrock or a restrictive layer (gray) or the seasonal high water table (blue).
* **The soil under the terrain** (a switch; "the skirt"): walls round all the terrain (out to the
  DEM's edge) showing the horizons as deep as what is known and no deeper, an underside closing it,
  the water table a dotted blue line. Where no soil is known, a thin band of plain earth.
* **The cut face** (whenever a section is cutting the model, section_view): the same wall along
  the section line, so the cut ground reads as ground.
* **Cuts colored by horizon** (a switch): a "Soil" color on the terrain's points where the
  grading cut, the color of the horizon the new surface lies in; the terrain's material reads it."""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

from .ridge_core import soils

KIND = "ridge_kind"
GUID = "ridge_guid"
OUTLINE, PIT, CROSSING, SKIRT, SKIRT_WATER = "soil_outline", "soil_pit", "soil_crossing", "soil_skirt", "soil_water"
SECTION_WALL, SECTION_WATER = "soil_section_wall", "soil_section_water"  # the ground's cut face at a section
KINDS = (OUTLINE, PIT, CROSSING, SKIRT, SKIRT_WATER, SECTION_WALL, SECTION_WATER)
ATTRIBUTE = "Soil"
MATERIAL = "Ridge soil cut"
LIFT = 0.15  # project units above the ground, so lines are seen
CROSSING_COLOURS = {
    "horizon": (0.18, 0.55, 0.22, 1.0),  # (0.56.5: green)
    "water": (0.18, 0.44, 0.82, 1.0),
    "rock": (0.3, 0.3, 0.32, 1.0),
}


def _folder(session, create=True):
    from . import view

    parent = view.collection("group:terrain")
    if parent is None:
        return None
    have = view.collection(view.SUB + "soils")
    if not create or have is not None:
        return have
    # 0.87.0: no folder made for a project with no soils. It was made at every Refresh and taken away again as an
    # empty folder (`view.drop_empty_subs`), a new collection each time; Save refreshes without a step of Blender's,
    # and the next Undo put back a scene that still pointed at the one taken away: Blender came down (Save, then
    # Ctrl+Z; found by the full runs of 0.85 and 0.86).
    from .ridge_core import soils

    p = getattr(session, "project", None)
    if p is None or not (soils.units(p) or soils.pits(p)):
        return None
    return view.sub_collection("soils", "Soils", parent)


def _mine(kind) -> list:
    return [o for o in bpy.data.objects if o.get(KIND) == kind]


def _remove(obj):
    me = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if me is not None and me.users == 0:
        (bpy.data.curves if isinstance(me, bpy.types.Curve) else bpy.data.meshes).remove(me)


def _line_object(session, name, kind, segments, col, colour, old=None):
    """Lines that keep their color in every view (0.31, Fen 261205: the water table "Prefer this to be
    blue"; Blender draws a mesh's loose lines black in Solid view, whatever color they are given): a curve
    with a little thickness and a material of that color. segments: [(a, b)] world points."""
    from . import display, view

    key = _key(np.array([tuple(q) for ab in segments for q in ab], float), np.array(colour[:3], float))
    if old is not None and old.type == "CURVE" and old.get("ridge_view_key") == key:
        return old
    if old is not None:
        _remove(old)
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.08 * soils._ft(session.project) * session.scale
    cu.bevel_resolution = 0
    for a, b in segments:
        sp = cu.splines.new("POLY")
        sp.points.add(1)
        sp.points.foreach_set("co", [*tuple(a), 1.0, *tuple(b), 1.0])
    rgb = tuple(colour[:3])
    cu.materials.append(display._material(f"Ridge soil line {rgb}", colour=(*rgb, 1.0)))
    obj = bpy.data.objects.new(name, cu)
    obj["ridge_view_key"] = key
    obj[KIND] = kind
    obj.color = (*rgb, 1.0)
    obj.hide_select = True
    obj.show_in_front = True
    view.link_only_to(obj, col)
    return obj


def _mesh_object(session, name, kind, verts, edges, faces, col, key, colour=None, ident=None, old=None):
    """A mesh object of Ridge's, made again only when its key changed."""
    from . import view

    obj = old
    if obj is None or obj.get("ridge_view_key") != key:
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, edges, faces)
        me.update()
        if obj is None:
            obj = bpy.data.objects.new(name, me)
        else:
            was, obj.data = obj.data, me
            if was.users == 0:
                bpy.data.meshes.remove(was)
        obj["ridge_view_key"] = key
    obj.name = name
    obj[KIND] = kind
    if ident:
        obj[GUID] = ident
    if colour is not None:
        obj.color = colour
    obj.hide_select = kind not in (OUTLINE, PIT)
    if col.objects.get(obj.name) is None:
        view.link_only_to(obj, col)
    return obj


def crossing_colour(session, kind) -> tuple:
    """A soil line's color: the project's own (the Soils key, 0.31) or Ridge's."""
    name = {"horizon": "Horizon crossed", "water": "Water table", "rock": "Rock reached"}[kind]
    return soils.colour(session.project, name, CROSSING_COLOURS[kind][:3])


def _key(*arrays) -> str:
    h = hashlib.sha1()
    for a in arrays:
        h.update(np.ascontiguousarray(np.asarray(a, np.float32)).tobytes())
    return h.hexdigest()[:12]


def _on_ground(session, xy, lift=LIFT):
    """Local (x, y) points as Blender points on the graded ground."""
    from .ridge_core.sampling import GradeSampler

    xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
    z = np.asarray(GradeSampler(session.project, session.sid).sample(xy), float)
    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
    return np.column_stack([xy, z + session.project.origin[2] + lift]) * session.scale


def dashes(line, dash: float, gap: float) -> list:
    """A polyline ((n, 3)) cut into pieces `dash` long with `gap` between: a dotted line as edges."""
    line = np.asarray(line, float)
    seg = np.linalg.norm(np.diff(line, axis=0), axis=1)
    total = float(seg.sum())
    if total <= 0:
        return []
    cum = np.concatenate([[0.0], np.cumsum(seg)])

    def at(d):
        k = min(int(np.searchsorted(cum, d, side="right")) - 1, len(seg) - 1)
        t = (d - cum[k]) / seg[k] if seg[k] > 0 else 0.0
        return line[k] + (line[k + 1] - line[k]) * t

    out, d = [], 0.0
    while d < total:
        out.append((at(d), at(min(d + dash, total))))
        d += dash + gap
    return out


# ---------------------------------------------------------------------------- outlines and pits


def show_outlines(session) -> list:
    """Each soil unit's outline on the ground, a line of the linework hub's ("Soil lines": 0.33, lifted off the
    ground, cut to the section, Styled or Plain), its name shown with Show soil labels; the test pits as marks."""
    import shapely

    from . import linestyle

    col = _folder(session)
    have = {o.get(GUID): o for o in _mine(OUTLINE) + _mine(PIT)}
    out = []
    p = session.project
    if not getattr(getattr(session, "soils", None), "soil_lines", True):  # 0.31 (Fen 261205): Show soil lines off
        col = None
    labels = bool(getattr(getattr(session, "soils", None), "soil_labels", True))
    ground = _samplers(session)[0].sample if col is not None else None
    for el in soils.units(p) if col is not None else []:
        area = soils._area_of(el)
        if area is None or area.is_empty:
            continue
        rings = [np.asarray(r.coords)[:, :2] for poly in shapely.get_parts(area)
                 for r in [poly.exterior, *poly.interiors]]  # fmt: skip
        old = have.pop(el.GlobalId, None)
        if old is not None and old.get(linestyle.LINE_KIND) is None:
            _remove(old)
            old = None
        obj = linestyle.lines(session, f"Soil {el.Name or ''}".strip(), "soil_line", col, polylines=rings,
                              old=old, ground=ground, tag={KIND: OUTLINE, GUID: el.GlobalId})  # fmt: skip
        obj.show_name = labels  # (0.31: Show soil labels)
        out.append(obj)
    r = 1.5 * soils._ft(p) * session.scale
    for el in soils.pits(p) if col is not None else []:
        x, y = soils.pit_xy(el)
        c = _on_ground(session, [(x, y)])[0]
        verts = [(c[0] - r, c[1], c[2]), (c[0] + r, c[1], c[2]), (c[0], c[1] - r, c[2]), (c[0], c[1] + r, c[2]),
                 (c[0], c[1], c[2]), (c[0], c[1], c[2] + 2 * r)]  # fmt: skip
        name = f"Test pit {el.Name or ''}".strip()
        obj = _mesh_object(session, name, PIT, verts, [(0, 1), (2, 3), (4, 5)], [], col, _key(verts),
                           (0.8, 0.2, 0.2, 1.0), el.GlobalId, have.pop(el.GlobalId, None))  # fmt: skip
        obj.show_name, obj.show_in_front = labels, True
        out.append(obj)
    for obj in have.values():
        linestyle.remove(obj) if obj.get(linestyle.LINE_KIND) else _remove(obj)
    return out


# ---------------------------------------------------------------------------- crossing lines

CROSSING_KINDS = {"horizon": "soil_crossing", "water": "water_table", "rock": "soil_crossing"}


def show_crossings(session) -> list:
    """The lines where the graded ground passes a horizon, the water table or rock (or none, the switch off):
    lines of the linework hub's (0.33, Fen 261206: they were "small 3d hollow tubes", and went past the section)."""
    import shapely

    from . import linestyle

    old = {o.get("ridge_soil_line"): o for o in _mine(CROSSING)}
    out = []
    col = _folder(session)
    found = session.soils.soil_crossing_lines() if session.soils.soil_crossings and col is not None else []
    by_kind = {}
    for c in found:
        by_kind.setdefault(c["kind"], []).append(c["lines"])
    ground = _samplers(session)[0].sample if by_kind else None
    for kind, geoms in by_kind.items():
        lines = [np.asarray(part.coords)[:, :2]
                 for part in shapely.get_parts(shapely.line_merge(shapely.union_all(geoms)))]  # fmt: skip
        if not lines:
            continue
        name = {
            "horizon": "Soil: horizon crossed",
            "water": "Soil: water table crossed",
            "rock": "Soil: rock reached",
        }[kind]
        o = old.pop(kind, None)
        if o is not None and o.get(linestyle.LINE_KIND) is None:
            _remove(o)
            o = None
        tag = {KIND: CROSSING, "ridge_soil_line": kind}
        obj = linestyle.lines(session, name, CROSSING_KINDS[kind], col, polylines=lines, old=o, ground=ground,
                              rgba=crossing_colour(session, kind), tag=tag)  # fmt: skip
        out.append(obj)
    for obj in old.values():
        linestyle.remove(obj) if obj.get(linestyle.LINE_KIND) else _remove(obj)
    return out


# ---------------------------------------------------------------------------- the skirt


def site_edge(session):
    """The edge of all the terrain shown (a shapely geometry, local): out to the DEM's edge, a
    little inside it, where the terrain can be read."""
    whole = soils.site_extent(session.project, session.sid)
    if whole is None or whole.is_empty:
        return None
    return whole.buffer(-0.25 * soils._ft(session.project))


def _wall(session, name, kind, runs, col, old, old_water, cap=None):
    """A layer-cake wall as one mesh object (a material a horizon), and its water table as dotted
    edges. runs: [(xy (n, 2) local, surveyed z (n,), graded z (n,))]; cap: (points (n, 3) local,
    triangles) closing the ground underneath, or None. Returns the objects."""
    from . import display

    p, sc, oh = session.project, session.scale, session.project.origin[2]
    ft = soils._ft(p)
    g = session.soils.soil_ground()
    verts, faces, index, names, mats, water = [], [], [], [], [], []
    for xy, zs, zn in runs:
        cake = soils.skirt(p, g if g else None, xy, zs, zn)
        for quad, rgb, label in cake["quads"]:
            n0 = len(verts)
            verts += ((quad + (0.0, 0.0, oh)) * sc).tolist()
            faces.append((n0, n0 + 1, n0 + 2, n0 + 3))
            if label not in names:
                names.append(label)
                mats.append(rgb)
            index.append(names.index(label))
        for a, b in cake["water"]:
            for da, db in dashes(np.array([a, b]) + (0.0, 0.0, oh), 0.8 * ft, 0.8 * ft):
                water.append((da * sc, db * sc))
    if cap is not None and len(cap[1]):  # the underside: the ground is closed where what is known ends
        pts, tris = cap
        n0 = len(verts)
        verts += ((pts + (0.0, 0.0, oh)) * sc).tolist()
        faces += [(n0 + a, n0 + b, n0 + c) for a, b, c in tris]
        names.append("Underside")
        mats.append(soils.DEEP_RGB)
        index += [len(names) - 1] * len(tris)
    out = []
    if not faces:
        for o in (old, old_water):
            if o is not None:
                _remove(o)
        return out
    wall = _mesh_object(session, name, kind, verts, [], faces, col, _key(verts, index), old=old)
    wall.data.materials.clear()
    for label, rgb in zip(names, mats, strict=True):
        wall.data.materials.append(display._material(f"Ridge soil: {label}", colour=(*rgb, 1.0), recolour=True))
    wall.data.polygons.foreach_set("material_index", np.array(index, np.int32))
    wall.data.update()
    out.append(wall)
    if water:
        wkind = SKIRT_WATER if kind == SKIRT else SECTION_WATER
        blue = crossing_colour(session, "water")
        segs = [(seg[0], seg[1]) for seg in water]
        out.append(_line_object(session, f"{name}: water table", wkind, segs, col, blue, old=old_water))
    elif old_water is not None:
        _remove(old_water)
    return out


_SAMPLERS: dict = {}  # (project, state, edits) -> (graded, surveyed): made once until something changes


def _samplers(session) -> tuple:
    """The two ground readers, made once while nothing has changed (0.31, Fen 261205: a section took
    about 5 s to redraw on Site B; each cut face made its own two, 84 of them a cut, and making one
    reads every grading operation)."""
    from .ridge_core import pset_cache
    from .ridge_core.sampling import GradeSampler

    key = (id(session.project), session.sid, session.edit_count, pset_cache.writes(session.project.model),
           getattr(session, "compare_to", None))  # fmt: skip
    got = _SAMPLERS.get("key") == key and _SAMPLERS.get("pair")
    if not got:
        got = (GradeSampler(session.project, session.sid), session.soils.surveyed_ground())
        _SAMPLERS.update(key=key, pair=got)
    return got


def _grounds(session, xy):
    """(surveyed z, graded z) under points: where the surveyed ground can't be read (beyond the
    project area), the ground as it is."""
    graded, surveyed = _samplers(session)
    zn = np.asarray(graded.sample(xy), float)
    zs = np.asarray(surveyed.sample(xy), float)
    return np.where(np.isfinite(zs), zs, zn), zn


MOST_CAP_POINTS = 40_000  # the underside's grid is no finer than this allows


def underside(session, edge) -> tuple:
    """The ground's underside inside `edge` (a shapely geometry, local): (points (n, 3) local,
    triangles (m, 3)): a grid over it, each point as far under the surveyed ground as what is known
    goes there (soils.bottom_depth), triangulated. Also the grid's own outline as runs for the
    walls, so wall and underside meet: [(xy, surveyed z, graded z)]."""
    import shapely

    p = session.project
    ft = soils._ft(p)
    x0, y0, x1, y1 = edge.bounds
    step = max(5.0 * ft, float(np.sqrt((x1 - x0) * (y1 - y0) / MOST_CAP_POINTS)))
    nx, ny = max(int(np.ceil((x1 - x0) / step)), 1), max(int(np.ceil((y1 - y0) / step)), 1)
    gx, gy = np.meshgrid(np.linspace(x0, x1, nx + 1), np.linspace(y0, y1, ny + 1))
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    zs, zn = _grounds(session, xy)
    inside = shapely.covered_by(shapely.points(xy), edge.buffer(0.01 * ft)) & np.isfinite(zs)
    g = session.soils.soil_ground()
    z = zs - soils.bottom_depth(p, g if g else None, xy)
    ok = inside.reshape(ny + 1, nx + 1)
    cell = ok[:-1, :-1] & ok[:-1, 1:] & ok[1:, :-1] & ok[1:, 1:]
    jj, ii = np.nonzero(cell)
    a = jj * (nx + 1) + ii
    tris = np.concatenate([np.column_stack([a, a + 1, a + nx + 2]), np.column_stack([a, a + nx + 2, a + nx + 1])])
    # the outline of the cells kept: every cell side that only one kept cell has, joined into rings
    sides = {}
    for q in (np.column_stack([a, a + 1]), np.column_stack([a + 1, a + nx + 2]),
              np.column_stack([a + nx + 2, a + nx + 1]), np.column_stack([a + nx + 1, a])):  # fmt: skip
        for u, v in q.tolist():
            if (v, u) in sides:
                del sides[(v, u)]
            else:
                sides[(u, v)] = True
    nxt = {u: v for u, v in sides}
    runs = []
    while nxt:
        start, v = next(iter(nxt.items()))
        ring = [start]
        del nxt[start]
        while v != start and v in nxt:
            ring.append(v)
            v = nxt.pop(v)
        ring.append(start)
        idx = np.array(ring)
        runs.append((xy[idx], zs[idx], zn[idx]))
    return (np.column_stack([xy, z]), tris), runs


def show_skirt(session) -> list:
    """0.31 (Fen 261205: "when soil under the terrain is clicked on in section mode, it does the whole
    terrain. This should toggle only in section mode"): the switch is the soil in a section's cut now
    (section_solid), and nothing is drawn round the whole terrain's edge. A skirt left from before is taken
    away."""
    old = next(iter(_mine(SKIRT)), None)
    old_water = next(iter(_mine(SKIRT_WATER)), None)
    col = _folder(session)
    edge = None
    if edge is None or edge.is_empty:
        for o in (old, old_water):
            if o is not None:
                _remove(o)
        return []
    cap, runs = underside(session, edge)
    return _wall(session, "Soil under the terrain", SKIRT, runs, col, old, old_water, cap=cap)


def show_section_wall(session) -> list:
    """The ground's cut face along the section that is cutting the model: the layer cake from the
    ground down to where what is known ends (a thin band of plain earth where no soil is known),
    so the cut reads as ground and not as a sheet. Nothing when no section is cutting."""
    from . import section_view
    from .ridge_core.sectionviews import SectionLine

    old = next(iter(_mine(SECTION_WALL)), None)
    old_water = next(iter(_mine(SECTION_WATER)), None)
    guid = session.sections.section_cutting
    obj = section_view.object_of(guid) if guid else None
    col = _folder(session) if obj is not None else None
    if col is None:
        for o in (old, old_water):
            if o is not None:
                _remove(o)
        return []
    pts = section_view.line_of(obj, session.scale)
    if pts is None:
        pts = SectionLine.get(session.project, guid).points
    a, b = np.array(pts[0]), np.array(pts[-1])  # (the draft's wall: the straight line between its ends)
    n = max(int(np.hypot(*(b - a)) / (2.0 * soils._ft(session.project))), 2)
    xy = a + np.outer(np.linspace(0.0, 1.0, n + 1), b - a)
    zs, zn = _grounds(session, xy)
    name = f"Cut face: {SectionLine.get(session.project, guid).name}"
    return _wall(session, name, SECTION_WALL, [(xy, zs, zn)], col, old, old_water)


# ---------------------------------------------------------------------------- cuts coloured by horizon


# ---------------------------------------------------------------- the cut ground, colored by horizon
# 0.50 (Fen 261211: "especially the feature to view the soil horizons as texture when there is cut and fill ... has
# been unstable"; review of 0.48). From 0.33 the colors were chosen in the terrain's material, pixel by pixel, from
# values written on every point of every terrain mesh: how deep it was dug, and each band's bottom and color. On
# Site A that was 18 values a point; Blender's viewport (EEVEE: Material Preview, Rendered) takes 14 in a
# material, and which arrive past that is its own business. Solid view had a second mechanism (a copy of the
# material for each color). Now the cut ground is **its own mesh**, lying a hair over the terrain: the terrain's
# triangles where the grading cut, cut again along the lines where it crosses from one horizon into the next
# (soils.cut_pieces), each piece a plain material of its horizon's color. The same in every view; the terrain's
# meshes and material are left alone; the section and the work area cut it as they cut the terrain.

CUT_COLOUR = "soil_cut_colour"  # the kind of the mesh
CUT_LIFT_FT = 0.04  # how far over the terrain it lies (under the lines, which lie higher)
CUT_VERSION = 1
OLD_ATTRIBUTES = ("Ridge dug", "Ridge soil face")  # what 0.33 to 0.48 wrote on the terrain's meshes: taken off
OLD_PREFIXES = ("Ridge hz ", "Ridge hc ")
OLD_KEYS = ("ridge_soil_key", "ridge_soil_bands", "ridge_soil_palette")
OLD_MATERIAL = "Ridge soil cut"


def _strip_old(me) -> bool:
    """What the old colors left on a terrain mesh, taken off (18 values a point on Site A, saved in the
    .blend). True when there was any."""
    if not any(k in me for k in OLD_KEYS) and OLD_ATTRIBUTES[0] not in me.attributes:
        return False
    for a in [a for a in me.attributes if a.name in OLD_ATTRIBUTES or a.name.startswith(OLD_PREFIXES)]:
        me.attributes.remove(a)
    old = me.color_attributes.get(ATTRIBUTE)
    if old is not None:
        me.color_attributes.remove(old)
    for k in OLD_KEYS:
        if k in me:
            del me[k]
    return True


def _drop_old_materials() -> None:
    for mat in [m for m in bpy.data.materials if m.name.startswith(OLD_MATERIAL) and m.users == 0]:
        bpy.data.materials.remove(mat)


def _cut_colours_wanted(session) -> bool:
    scene = bpy.context.scene
    if not (session.soils.soil_colour_cuts and session.soils.has_soils() and getattr(session, "terrain_on", True)):
        return False
    if getattr(scene, "ridge_terrain_view", "FINISHED") != "FINISHED":
        return False
    return not getattr(scene, "ridge_slope", False) and not getattr(scene, "ridge_elevation", False)


def colour_cuts(session) -> int:
    """The cut ground colored by the horizon it lies in (the note above): made, kept when nothing it is made from
    changed, or taken away (the switch off, no soils, the terrain off or shown as an analysis). Returns how many
    pieces it has."""
    from . import display, ground_view

    tk = ground_view.terrain_kind()  # (0.72.0: the starting terrain when nothing is graded)
    terrain = [o for o in bpy.data.objects if o.get(KIND) == tk and o.type == "MESH"]
    stripped = [_strip_old(o.data) for o in terrain]
    if any(stripped):
        _drop_old_materials()
    old = next(iter(_mine(CUT_COLOUR)), None)
    if not terrain or not _cut_colours_wanted(session):
        for o in _mine(CUT_COLOUR):
            _remove(o)
        return 0
    p, sc, oh = session.project, session.scale, session.project.origin[2]
    g = soils.ground(p)
    threshold = max(float(session.cutfill_threshold_value()), 1e-4)
    key = _key(np.frombuffer(repr((sorted((o.name, str(o.get("ridge_view_key") or ""), len(o.data.vertices))
                                          for o in terrain), g.signature, sorted(soils.custom_colours(p).items()),
                                   round(threshold, 5), CUT_VERSION)).encode(), np.uint8))  # fmt: skip
    if old is not None and old.get("ridge_view_key") == key:
        return len(old.data.polygons)
    was = session.soils.surveyed_ground()
    all_tris, all_dug, all_bot, all_rgb = [], [], [], []
    for obj in terrain:
        me = obj.data
        if not len(me.polygons):
            continue
        m = np.array(obj.matrix_world)
        co = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = (co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]) / sc - (0.0, 0.0, oh)  # local: project units
        zs = np.asarray(was.sample(co[:, :2]), float)
        dug = np.where(np.isfinite(zs), zs - co[:, 2], 0.0)
        me.calc_loop_triangles()
        t = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", t)
        t = t.reshape(-1, 3)
        t = t[(dug[t] >= threshold).any(axis=1)]
        if not len(t):
            continue
        tv = co[t]
        nrm = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
        t = t[
            np.abs(nrm[:, 2]) > 0.2 * np.maximum(np.linalg.norm(nrm, axis=1), 1e-30)
        ]  # (the surface, not its skirts)
        if not len(t):
            continue
        used, inv = np.unique(t, return_inverse=True)
        bottoms, rgb = soils.layers_at(p, g, co[used, :2])
        inv = inv.reshape(-1, 3)
        all_tris.append(co[t])
        all_dug.append(dug[t])
        all_bot.append(bottoms[inv])
        all_rgb.append(rgb[inv])
    if not all_tris:
        for o in _mine(CUT_COLOUR):
            _remove(o)
        return 0
    k = max(b.shape[2] for b in all_bot)  # (every mesh padded to the most bands any has)

    def padded(a, fill):
        if a.shape[2] == k:
            return a
        extra = np.repeat(a[:, :, -1:], k - a.shape[2], axis=2) if fill is None else np.full(
            (a.shape[0], 3, k - a.shape[2]), fill)  # fmt: skip
        return np.concatenate([a, extra], axis=2)

    pts, faces, cols = soils.cut_pieces(np.concatenate(all_tris), np.concatenate(all_dug),
                                        np.concatenate([padded(b, np.inf) for b in all_bot]),
                                        np.concatenate([padded(c, None) for c in all_rgb]), threshold)  # fmt: skip
    if not len(faces):
        for o in _mine(CUT_COLOUR):
            _remove(o)
        return 0
    lift = CUT_LIFT_FT * 0.3048 / p.length_unit.metres
    verts = (pts + (0.0, 0.0, oh + lift)) * sc
    col = terrain[0].users_collection[0] if terrain[0].users_collection else _folder(session)
    obj = _mesh_object(session, "Cuts by soil horizon", CUT_COLOUR, verts.tolist(), [], faces.tolist(), col, key,
                       old=old)  # fmt: skip
    obj.hide_select = True
    me = obj.data
    palette, index = np.unique(np.round(cols, 4), axis=0, return_inverse=True)
    me.materials.clear()
    for rgb in palette:
        name = "Ridge soil: cut " + "".join(f"{int(round(float(c) * 255)):02x}" for c in rgb)
        me.materials.append(display._material(name, colour=(*[float(c) for c in rgb], 1.0), recolour=True))
    me.polygons.foreach_set("material_index", np.asarray(index, np.int32).ravel())
    me.update()
    return len(me.polygons)


def show(session) -> None:
    """Everything of the soils drawn as the switches and the IFC have it. 0.35: drawn by the ground stage, with the
    cut and the ground, in its one order (stage.py); this asks for that."""
    from . import stage

    stage.update(session)


def _lines(session) -> None:
    """The stage's step: the Soils key's rows, Soils' own switch, the units' outlines, the crossing lines."""
    from . import props

    props.sync_soil_key(session.project)
    props.sync_line_weights(session.project)  # (0.33: Lines, under Interface)
    for kind in (SKIRT, SKIRT_WATER, SECTION_WALL, SECTION_WATER):  # (from before 0.33: the ground is one solid)
        for o in _mine(kind):
            _remove(o)
    col = _folder(session, create=False)
    if col is not None:  # 0.29 (Fen 261205): Soils' own checkbox: everything of it off, or back
        from . import view

        view.set_collection_visible(view.SUB + "soils", bool(session.soils.soils_on))
    show_outlines(session)
    show_crossings(session)


def _colours(session) -> None:
    """The stage's step, after the ground: the cuts colored by horizon, the terrain's material."""
    from . import display, view

    colour_cuts(session)
    display.apply_terrain_material_all(recut=False)
    parent = view.collection("group:terrain")
    if parent is not None:
        view.drop_empty_subs(parent)
