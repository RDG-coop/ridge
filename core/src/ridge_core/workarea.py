"""The work area (0.43, Fen 261209): an outline (drawn, the property line, any shape) inside which the terrain, the
lines, the points and the context are drawn; outside it nothing of them shows. Display only, as Section Views
are: nothing is cut, changed or left out of the design, the IFC, Refresh or an export; switch it off and
everything is drawn again.

0.44 (Fen 261210: "make them a list, where you can save multiple work areas ... only one would be on at a time"):
each work area is kept with the project (``Ridge_WorkAreas.<id>``: its name and its polygon's WKT in local
coordinates, one property each, so two people's areas merge), and which one is used (``Ridge_WorkAreas.Active``). A
file of 0.43 kept one (``WorkArea``): it is read as the first of the list, chosen. Both apps show the same ones;
whether it is on is each app's own setting (QGIS: the project; Blender: the scene), as Section Views' switch is.
"Please be very careful building, we had so many issues with the Sections": so each app draws it in one place
(QGIS: one mask layer above Ridge's layers; Blender: one step of ``stage.update``), and the outline itself is
checked here before it is kept.
"""

from __future__ import annotations

import shapely

PSET = "Ridge_Project"
KEY = "WorkArea"  # 0.43's one work area (read as the first of the list)
LIST = "Ridge_WorkAreas"  # 0.44: one property per work area, named by its id: {"name", "wkt"}
ACTIVE = "Active"  # which one is used ("" none)
LEGACY_ID = "1"


def _props(project) -> dict:
    from .pset_cache import cached_pset

    return (cached_pset(project.ifc_project, PSET) or {}) if project is not None else {}


def _list(project) -> dict:
    from .pset_cache import cached_pset

    return (cached_pset(project.ifc_project, LIST) or {}) if project is not None else {}


def _geom(raw):
    try:
        g = shapely.from_wkt(str(raw))
    except Exception:  # noqa: BLE001 (a damaged value: as if none, said by said())
        return None
    return g if (g is not None and not g.is_empty and g.area > 0) else None


def areas(project) -> list:
    """Every work area kept: [{"id", "name", "geom" (None if it can't be read)}], in the order they were made."""
    import json

    out = []
    if _props(project).get(KEY):  # (a 0.43 file's one)
        out.append({"id": LEGACY_ID, "name": "Work area", "geom": _geom(_props(project)[KEY])})
    ps = _list(project)
    for k in sorted((k for k in ps if k not in ("id", ACTIVE) and ps[k]), key=_order):
        try:
            rec = json.loads(ps[k])
        except (TypeError, ValueError):
            rec = {}
        out.append({"id": k, "name": str(rec.get("name") or "Work area"),
                    "geom": _geom(rec.get("wkt")) if rec.get("wkt") else None})  # fmt: skip
    return out


def _order(key) -> tuple:
    return (0, int(key), "") if str(key).isdigit() else (1, 0, str(key))


def active_id(project) -> str:
    """The id of the work area used ("" none). A 0.43 file's one is used as it was."""
    ps = _list(project)
    if ACTIVE in ps:
        return str(ps.get(ACTIVE) or "")
    return LEGACY_ID if _props(project).get(KEY) else ""


def area(project, ident):
    return next((a for a in areas(project) if a["id"] == str(ident)), None)


def outline(project):
    """The work area used (a shapely Polygon or MultiPolygon, local coordinates), or None."""
    if project is None:
        return None
    a = area(project, active_id(project))
    return a["geom"] if a is not None else None


def _new_id(project) -> str:
    used = {a["id"] for a in areas(project)}
    n = 1
    while str(n) in used:
        n += 1
    return str(n)


def add(project, geom, name: str = "") -> str:
    """Keep a new work area (local coordinates), and use it. Returns its id."""
    import json

    g = checked(geom)
    ident = _new_id(project)
    name = str(name or "").strip()[:60] or f"Work area {ident}"
    project.set_pset(project.ifc_project, LIST, {ident: json.dumps(
        {"name": name, "wkt": shapely.to_wkt(g, rounding_precision=4)}, sort_keys=True), ACTIVE: ident})  # fmt: skip
    return ident


def _write(project, ident, rec) -> None:
    import json

    if ident == LEGACY_ID and _props(project).get(KEY):  # (a 0.43 file's one: kept the new way from now on)
        project.set_pset(project.ifc_project, PSET, {KEY: None})
        if ACTIVE not in _list(project):
            project.set_pset(project.ifc_project, LIST, {ACTIVE: LEGACY_ID})
    project.set_pset(project.ifc_project, LIST, {ident: None if rec is None else json.dumps(rec, sort_keys=True)})


def rename(project, ident, name) -> bool:
    a = area(project, ident)
    name = str(name or "").strip()[:60]
    if a is None or not name or name == a["name"]:
        return False
    _write(project, a["id"], {"name": name, "wkt": shapely.to_wkt(a["geom"], rounding_precision=4)} if a["geom"]
           is not None else {"name": name})  # fmt: skip
    return True


def same(a, b) -> bool:
    """Whether two outlines are one, as kept (to 4 decimals: a hair along every edge)."""
    return a.symmetric_difference(b).area <= 1e-3 * max(a.length, b.length, 1.0)


def reshape(project, ident, geom) -> bool:
    """A work area's outline replaced (0.79.0: its drawn rectangle reshaped in the view). True when it changed."""
    a = area(project, ident)
    if a is None:
        return False
    g = checked(geom)
    if a["geom"] is not None and same(g, a["geom"]):
        return False
    _write(project, a["id"], {"name": a["name"], "wkt": shapely.to_wkt(g, rounding_precision=4)})
    return True


def remove(project, ident) -> bool:
    a = area(project, ident)
    if a is None:
        return False
    if a["id"] == LEGACY_ID and _props(project).get(KEY):
        project.set_pset(project.ifc_project, PSET, {KEY: None})
    else:
        _write(project, a["id"], None)
    if active_id(project) == a["id"]:
        project.set_pset(project.ifc_project, LIST, {ACTIVE: ""})
    return True


def use(project, ident) -> None:
    """Use this work area ("" none): only one is used at a time."""
    ident = str(ident or "")
    if ident and area(project, ident) is None:
        raise ValueError("That work area is gone")
    project.set_pset(project.ifc_project, LIST, {ACTIVE: ident})


def property_outline(project):
    """The property boundary (local coordinates) from the context layers (0.44, Fen 261210: "make the work area from
    the property boundary"): the polygons of the layer whose name says property (else boundary, else parcel). Raises
    ValueError in plain words when there is none."""
    from . import context_read as context

    names = context.layers(project)
    for word in ("property", "boundary", "parcel", "lot line"):
        for name in names:
            if word in name.lower():
                polys = []
                for el in context.features(project, name):
                    g = context.feature_geometry_map(project, el)
                    if g is not None and not g.is_empty:
                        polys.append(project.geom_to_local(shapely.force_2d(g)))
                if polys:
                    try:
                        return checked(shapely.union_all(polys)), name
                    except ValueError:
                        continue
    raise ValueError(
        "No property boundary among the context layers (a polygon layer named property or boundary): "
        "select its outline in any layer, then Set from selected"
    )


def checked(geom):
    """The outline as it will be kept: polygons only, made valid, holes kept. Raises ValueError in plain words."""
    if geom is None or geom.is_empty:
        raise ValueError("Nothing to make a work area from: select a closed shape (a property line, any polygon)")
    if geom.geom_type in ("LineString", "LinearRing", "MultiLineString"):  # (a closed line: its inside)
        polys = list(shapely.get_parts(shapely.polygonize(shapely.get_parts(shapely.node(geom)))))
        geom = shapely.union_all(polys) if polys else shapely.Polygon()
    geom = shapely.make_valid(geom)
    parts = [g for g in shapely.get_parts(geom) if g.geom_type == "Polygon" and g.area > 0]
    if not parts:
        raise ValueError("The selection isn't a closed shape: a work area needs an outline with an inside")
    out = shapely.union_all(parts)
    return out


def set_outline(project, geom, name: str = "") -> str:
    """Keep this outline (local coordinates) as a new work area, and use it (0.43's one; 0.44 a new one in the
    list). Returns its id."""
    return add(project, geom, name)


def clear(project) -> None:
    """The work area used taken away (0.44: removed from the list)."""
    a = active_id(project)
    if a:
        remove(project, a)


def area_text(project, geom) -> str:
    """Its area in words: acres where the project is in feet, hectares in meters."""
    a = float(geom.area)
    m = project.length_unit.metres
    sq_m = a * m * m
    if project.length_unit.is_metric:
        return f"{sq_m / 10000.0:.2f} ha"
    return f"{sq_m / 4046.8564224:.2f} acres"


def said(project, on: bool, ground=None) -> str:
    """One line for the panel. ground: where the model's terrain is (an area, local), when the app knows it:
    a work area that misses it altogether is said (0.52: everything disappeared without a word)."""
    g = outline(project)
    if g is None:
        a = area(project, active_id(project)) if project is not None else None
        if a is not None:
            return f"The work area “{a['name']}” couldn't be read: make it again"
        if project is not None and areas(project):
            return "No work area chosen: tick one in the list to use it"
        return "No work area: + makes one (from what is selected, drawn, or the property boundary)"
    name = area(project, active_id(project))["name"]
    if not on:
        return f"“{name}”, {area_text(project, g)}, off: everything is drawn"
    if ground is not None and not ground.is_empty and not g.intersects(ground):
        return (f"“{name}” lies outside the model's terrain, so nothing is drawn: untick Work Area, or choose or "
                "draw another")  # fmt: skip
    return f"“{name}”, {area_text(project, g)}: terrain, lines, points and context drawn only inside it"


def inside(project, xy):
    """For points (local x, y): whether each is inside the work area (all True when there is none)."""
    import numpy as np

    xy = np.asarray(xy, float).reshape(-1, 2)
    g = outline(project)
    if g is None:
        return np.ones(len(xy), bool)
    return shapely.contains_xy(g, xy[:, 0], xy[:, 1]) | shapely.intersects_xy(g.boundary, xy[:, 0], xy[:, 1])


def triangles(geom):
    """The outline as triangles (for Blender's fill): (vertices (n, 2), triangles (m, 3))."""
    import numpy as np

    if not hasattr(shapely, "constrained_delaunay_triangles"):  # (shapely before 2.1, Bonsai's: the TINs' own)
        from .tin import _cdt

        xy, edges, k = [], [], 0
        for r in rings(geom):
            r = r[:-1]
            xy.append(r)
            edges.extend((k + i, k + (i + 1) % len(r)) for i in range(len(r)))
            k += len(r)
        v, tri = _cdt(np.vstack(xy), np.asarray(edges))
        c = v[tri].mean(axis=1)
        tri = tri[shapely.contains_xy(geom, c[:, 0], c[:, 1])]
        return v, tri
    tris = [t for t in shapely.get_parts(shapely.constrained_delaunay_triangles(geom)) if t.area > 0]
    pts, faces, index = [], [], {}
    for t in tris:
        f = []
        for x, y in list(t.exterior.coords)[:3]:
            k = (round(x, 6), round(y, 6))
            if k not in index:
                index[k] = len(pts)
                pts.append((x, y))
            f.append(index[k])
        faces.append(f)
    return np.asarray(pts, float).reshape(-1, 2), np.asarray(faces, int).reshape(-1, 3)


def rings(geom) -> list:
    """Every ring of the outline (outer and holes) as (n, 2) arrays, closed (first point repeated)."""
    import numpy as np

    out = []
    for poly in shapely.get_parts(geom):
        out.append(np.asarray(poly.exterior.coords)[:, :2])
        out.extend(np.asarray(r.coords)[:, :2] for r in poly.interiors)
    return out


def convex_pieces(geom) -> list:
    """The outline as convex pieces that tile it (0.44, Fen 261210: "work area also messes up the geometry of the
    sides. The side should be a clean cut with soils just like the sections"): the section's cut works on convex
    blocks of upright planes, so the work area is given to it as such blocks. [(ring (n, 2) anticlockwise, [True for
    each edge on the outline, False where two pieces meet])]. Triangles from the outline (holes kept), joined while
    the join stays convex (Hertel and Mehlhorn's way: at most four times the fewest pieces)."""
    import numpy as np

    v, tri = triangles(geom)
    if not len(tri):
        return []
    v = np.asarray(v, float)
    polys = []
    for t in tri:
        p = [int(i) for i in t]
        a, b, c = v[p]
        if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) < 0:
            p = [p[0], p[2], p[1]]  # anticlockwise
        polys.append(p)
    boundary = set()
    for r in rings(geom):
        idx = [_nearest_index(v, q) for q in np.asarray(r)[:-1]]
        for i in range(len(idx)):
            e = (idx[i], idx[(i + 1) % len(idx)])
            boundary.add(frozenset(e))

    def convex(p) -> bool:
        n = len(p)
        for i in range(n):
            a, b, c = v[p[i]], v[p[(i + 1) % n]], v[p[(i + 2) % n]]
            if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) < -1e-9:
                return False
        return True

    merged = True
    while merged:
        merged = False
        owner = {}
        for k, p in enumerate(polys):
            if p is None:
                continue
            for i in range(len(p)):
                owner.setdefault(frozenset((p[i], p[(i + 1) % len(p)])), []).append(k)
        for e, ks in owner.items():
            if len(ks) != 2 or e in boundary:
                continue
            k1, k2 = ks
            p1, p2 = polys[k1], polys[k2]
            if p1 is None or p2 is None:
                continue
            a, b = tuple(e)
            j = _join(p1, p2, a, b)
            if j is not None and convex(j):
                polys[k1], polys[k2] = j, None
                merged = True
                break
    out = []
    for p in polys:
        if p is None:
            continue
        ring = v[p]
        flags = [frozenset((p[i], p[(i + 1) % len(p)])) in boundary for i in range(len(p))]
        out.append((ring, flags))
    return out


def _nearest_index(v, q) -> int:
    import numpy as np

    return int(np.argmin(np.hypot(v[:, 0] - q[0], v[:, 1] - q[1])))


def _join(p1, p2, a, b):
    """Two anticlockwise polygons (vertex index lists) sharing edge a-b joined into one, or None."""
    n1, n2 = len(p1), len(p2)
    for i in range(n1):
        if {p1[i], p1[(i + 1) % n1]} == {a, b}:
            break
    else:
        return None
    u, w = p1[i], p1[(i + 1) % n1]  # p1 runs u -> w; p2 runs w -> u
    k = p2.index(w)
    if p2[(k + 1) % n2] != u:
        return None
    rest = [p2[(k + 1 + s) % n2] for s in range(1, n2 - 1)]  # p2 after u, round to before w
    return p1[: i + 1] + rest + p1[i + 1 :]
