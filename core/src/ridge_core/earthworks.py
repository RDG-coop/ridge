"""Cut and fill: volumes from grading, as IFC earthworks.

When pads (later, armatures) regrade the terrain, every changed DEM grid point
has a height before and after. Volume is the sum of (after - before) x cell
area (the grid or "prismatic" method, at full DEM resolution). Points on
shared tile edges are counted once.

Each grading source gets, per state, an IfcEarthworksCut and an
IfcEarthworksFill in the Terrain + Grading chunk, with:
  * a footprint of the area it changes (standard viewers can see it),
  * the standard quantity sets: Qto_EarthworksCutBaseQuantities.UndisturbedVolume
    and Qto_EarthworksFillBaseQuantities.CompactedVolume (in the file's
    volume unit: cubic feet in a feet project, cubic meters in a metric one),
  * Ridge_Earthworks: the source element and the volume in project units cubed.
They are derived data: rebuilt whenever that state regrades.
"""

from __future__ import annotations

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from . import states
from .project import Chunk
from .pset_cache import cached_pset

KIND = "Earthworks"


def solid(parts, kind: str):
    """A closed 3D solid of cut or fill between two TINs on the same vertices.

    parts: [(before Tin, after Tin)] for one grading source. For cut the solid
    lies between the existing surface (top) and the lower of the two; for fill
    between the higher and the existing surface (bottom). Triangles with any
    changed vertex are included; edges used by one included triangle get side
    walls, so the solid is watertight. Returns (vertices, triangles)."""
    tops, bots, xys, tri_parts = [], [], [], []
    offset = 0
    for before, after in parts:  # vectorised (0.8.7: this was a Python loop over every vertex)
        z0, z1 = before.points[:, 2], after.points[:, 2]
        changed = np.abs(z1 - z0) > 1e-6
        use = changed[before.triangles].any(axis=1)
        if not use.any():
            continue
        top = np.maximum(z0, z1) if kind == "FILL" else z0
        bot = z0 if kind == "FILL" else np.minimum(z0, z1)
        tri = before.triangles[use]
        used = np.unique(tri)
        remap = np.full(len(before.points), -1, np.int64)
        remap[used] = np.arange(len(used)) + offset
        xys.append(np.round(after.points[used, :2], 6))
        tops.append(top[used])
        bots.append(bot[used])
        tri_parts.append(remap[tri])
        offset += len(used)
    if not tri_parts:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    xy = np.vstack(xys)
    # a point shared by two tiles (their common edge) is one vertex of the solid
    _uniq, first, inverse = np.unique(xy, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first)  # keep the first-seen order
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    new_id = rank[inverse.ravel()]
    keep = first[order]
    verts_top = np.column_stack([xy[keep], np.concatenate(tops)[keep]])
    verts_bot = np.column_stack([xy[keep], np.concatenate(bots)[keep]])
    tris = new_id[np.vstack(tri_parts)]
    n = len(verts_top)
    t = np.asarray(tris, np.int64)
    edges = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    uniq, counts = np.unique(edges, axis=0, return_counts=True)
    border = uniq[counts == 1]
    walls = (
        np.vstack(
            [
                np.column_stack([border[:, 0], border[:, 1], border[:, 1] + n]),
                np.column_stack([border[:, 0], border[:, 1] + n, border[:, 0] + n]),
            ]
        )
        if len(border)
        else np.zeros((0, 3), np.int64)
    )
    v = np.vstack([verts_top, verts_bot])
    return v, np.vstack([t, t[:, ::-1] + n, walls])


def on_cells(points) -> np.ndarray:
    """Which of a tile's points are its DEM cells' (a mask): those in a column and a row of the tile's grid. A
    breakline's points in an Exact tile (a TIN's own edges, 0.65.0; an Area's rails) are on no cell: each cell's
    height counts once in the volumes, and theirs not at all."""
    pts = np.asarray(points, float)
    if not len(pts):
        return np.zeros(0, bool)
    rx, ry = np.round(pts[:, 0], 4), np.round(pts[:, 1], 4)
    xs, cx = np.unique(rx, return_counts=True)
    ys, cy = np.unique(ry, return_counts=True)
    if len(xs) * len(ys) == len(pts):
        return np.ones(len(pts), bool)
    return _on_lattice(rx, xs, cx) & _on_lattice(ry, ys, cy)


def _on_lattice(v, u, c) -> np.ndarray:
    """Which values v lie on the grid's lines along one axis: the step and phase of the most used values (a cell's
    column holds a point in every row; a breakline's points share a value only now and then)."""
    many = c[c >= 3]
    strong = u[c >= max(3.0, 0.5 * float(np.median(many)) if len(many) else 3.0)]
    if len(strong) < 2:
        return np.isin(v, strong)
    step = float(np.median(np.diff(strong)))
    if step <= 0:
        return np.isin(v, strong)
    k = (v - strong[0]) / step
    return np.abs(k - np.round(k)) < 1e-3 * max(1.0, 1.0 / step)


def changes(before, after) -> tuple[np.ndarray, np.ndarray]:
    """(xy, dz) of grid points whose height changed between two TINs on the
    same vertices (a tile before and after a grading source); only the DEM's cells (on_cells)."""
    dz = after.points[:, 2] - before.points[:, 2]
    moved = (np.abs(dz) > 1e-6) & on_cells(after.points)
    return after.points[moved, :2], dz[moved]


def at_cells(project, before, after, dem=None, noise: float = 0.0, region=None):
    """A tile before and after an operation, read at every one of the DEM's cells inside it (0.77.0): with Terrain
    Precision's TIN meshes a tile's own points are a few of the cells, and a change counted only there would leave
    most of the ground out. Returns two objects with .points on the same cells, as changes() takes them."""
    import json
    from types import SimpleNamespace

    from .sampling import TinSampler
    from .survey import reference

    ref = reference(project)
    if not ref or not len(after.points):
        return before, after
    x0, dx, _, y0, _, dy = project.local_gt(json.loads(ref["GeoTransform"]))
    lo, hi = after.points[:, :2].min(axis=0), after.points[:, :2].max(axis=0)

    def cells(v0, v1, origin, step):  # the cell numbers whose centres lie between v0 and v1
        k = sorted(((v0 - origin) / step - 0.5, (v1 - origin) / step - 0.5))
        return np.arange(np.ceil(k[0] - 1e-6), np.floor(k[1] + 1e-6) + 1)

    ci, rj = cells(lo[0], hi[0], x0, dx), cells(lo[1], hi[1], y0, dy)
    gx, gy = np.meshgrid(x0 + (ci + 0.5) * dx, y0 + (rj + 0.5) * dy)
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    zb, za = TinSampler(before).sample(xy), TinSampler(after).sample(xy)
    ok = np.isfinite(zb) & np.isfinite(za)
    if region is not None:  # (0.79.0) only on the ground the operation shapes (a cell round it)
        import shapely

        ok &= shapely.contains_xy(region.buffer(1.5 * max(abs(dx), abs(dy))), xy[:, 0], xy[:, 1])
    elif noise > 0:  # (0.79.0) only where the ground really changed: a TIN made afresh moves within its tolerance
        moved = (ok & (np.abs(za - zb) > noise)).reshape(gx.shape)
        grown = moved.copy()
        for _ in range(2):  # (two cells round it: the edge of a cut or fill shallower than the tolerance)
            g = grown.copy()
            g[1:, :] |= grown[:-1, :]
            g[:-1, :] |= grown[1:, :]
            g[:, 1:] |= grown[:, :-1]
            g[:, :-1] |= grown[:, 1:]
            grown = g
        ok &= grown.ravel()
    if dem is not None and getattr(dem, "reader", None) is not None and len(ci) and len(rj):
        # (0.79.0) where the operation changed ground nothing graded before it, measured from the DEM itself, not
        # from the simplified ground it was graded on (on Site A a TIN start nearly doubled the volumes)
        changed = ok & (np.abs(za - zb) > 1e-4)
        c0, c1, r0, r1 = int(ci.min()), int(ci.max()), int(rj.min()), int(rj.max())
        try:
            block = np.asarray(dem.reader.read(c0, r0, c1 - c0 + 1, r1 - r0 + 1), float) - project.origin[2]
            gc, gr = np.meshgrid(ci.astype(int) - c0, rj.astype(int) - r0)
            zd = block[gr.ravel(), gc.ravel()]
            use = changed & np.isfinite(zd)
            zb = np.where(use, zd, zb)
            ok = ok & (changed | ~np.isfinite(zd)) if noise <= 0 else ok
        except Exception as e:  # (said: measured from the ground it was graded on)
            from . import log

            log.caught(e, "cut and fill against the DEM")
    return (SimpleNamespace(points=np.column_stack([xy[ok], zb[ok]])),
            SimpleNamespace(points=np.column_stack([xy[ok], za[ok]])))  # fmt: skip


def dedupe(parts: list[tuple[np.ndarray, np.ndarray]]):
    """Merge (xy, dz) parts from several tiles, counting each grid point once."""
    if not parts:
        return np.zeros((0, 2)), np.zeros(0)
    xy = np.vstack([p[0] for p in parts])
    dz = np.concatenate([p[1] for p in parts])
    _, first = np.unique(np.round(xy, 6), axis=0, return_index=True)
    return xy[first], dz[first]


def volumes(dz: np.ndarray, cell_area: float) -> tuple[float, float]:
    """(cut, fill) in project units cubed, both positive."""
    return float(-dz[dz < 0].sum() * cell_area), float(dz[dz > 0].sum() * cell_area)


def _footprint_rep(project, xy):
    m = project.model
    if len(xy) >= 3:
        hull = shapely.MultiPoint(xy).convex_hull
        ring = np.asarray(hull.exterior.coords)[:-1] if hull.geom_type == "Polygon" else xy[:3]
    else:
        ring = np.array(xy) if len(xy) else np.zeros((3, 2))
    pl = m.createIfcCartesianPointList2D(np.asarray(ring, float).tolist())
    curve = m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex(list(range(1, len(ring) + 1)) + [1])], False)
    return m.createIfcShapeRepresentation(
        project.context("FootPrint"), "FootPrint", "GeometricCurveSet", [m.createIfcGeometricCurveSet([curve])]
    )


def change_key(xy, dz, tin_pairs=None) -> str:
    """What one grading source's earthworks are made from (0.60.0): its changed points and how much each moved, and
    with the 3D bodies, the tiles' surfaces before and after. The same key: its earthworks as they are."""
    import hashlib

    h = hashlib.sha1()
    order = np.lexsort((np.round(xy[:, 1], 3), np.round(xy[:, 0], 3))) if len(xy) else np.zeros(0, int)
    h.update(np.round(np.asarray(xy, float)[order], 3).tobytes())
    h.update(np.round(np.asarray(dz, float)[order], 4).tobytes())
    h.update(b"bodies" if tin_pairs else b"volumes")
    for before, after in tin_pairs or ():
        h.update(np.round(before.points, 4).tobytes())
        h.update(np.round(after.points, 4).tobytes())
        h.update(np.asarray(after.triangles, np.int64).tobytes())
    return h.hexdigest()


def key_of(el) -> str:
    return str((cached_pset(el, "Ridge_Earthworks") or {}).get("Key") or "")


def write(project, source_el, xy, dz, cell_area: float, sid: str, tin_pairs=None, key: str = ""):
    """Create the cut and fill elements for one grading source in one state.
    tin_pairs ([(before, after)] per tile) adds each element's 3D solid; key (change_key) is kept with them."""
    m = project.model
    cut, fill = volumes(dz, cell_area)
    out = []
    for cls, qto, qname, vol, kind in (
        ("IfcEarthworksCut", "Qto_EarthworksCutBaseQuantities", "UndisturbedVolume", cut, "CUT"),
        ("IfcEarthworksFill", "Qto_EarthworksFillBaseQuantities", "CompactedVolume", fill, "FILL"),
    ):
        sel = xy[dz < 0] if kind == "CUT" else xy[dz > 0]
        if vol <= 0:
            continue
        el = ifcopenshell.api.run(
            "root.create_entity", m, ifc_class=cls, name=f"{'Cut' if kind == 'CUT' else 'Fill'}: {source_el.Name}"
        )
        if kind == "FILL":  # a cut is a feature of the terrain it cuts, not a thing in the site
            ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
        reps = [_footprint_rep(project, sel)]
        if tin_pairs:
            v, t = solid(tin_pairs, kind)
            if len(t):
                from .housekeeping import is_closed

                body = m.createIfcTriangulatedFaceSet(
                    m.createIfcCartesianPointList3D(v.tolist()), None, is_closed(v, t), (t + 1).tolist(), None
                )  # closed only when it truly is (GEM001)
                reps.append(m.createIfcShapeRepresentation(project.context("Body"), "Body", "Tessellation", [body]))
        el.Representation = m.createIfcProductDefinitionShape(None, None, reps)
        q = ifcopenshell.api.run("pset.add_qto", m, product=el, name=qto)
        ifcopenshell.api.run("pset.edit_qto", m, qto=q, properties={qname: project.to_file_volume(vol)})
        project._set_pset(
            el,
            "Ridge_Earthworks",
            {
                "RidgeKind": KIND,
                "Kind": kind,
                "Source": source_el.GlobalId,
                "Volume": vol,
                "Points": int(len(sel)),
                "Key": key,
            },
        )
        project.assign_chunk(el, Chunk.TERRAIN)
        states.mark_added_in_state(project, el, sid)
        if kind == "CUT":
            from .housekeeping import attach_cut

            attach_cut(project, el)  # it voids the terrain it cuts (IfcEarthworksCut.VoidsElements)
        out.append(el)
    return out


def terrain_under(project, el):
    """The survey terrain tile a cut removes most from (by its plan outline's points), or None."""
    from . import terrain

    rep = next((r for r in states.representations(el) if r.RepresentationIdentifier == "FootPrint"), None)
    size = terrain.tile_size(project)
    if rep is None or not size:
        return None
    pts = []
    for item in rep.Items:
        for curve in getattr(item, "Elements", None) or [item]:
            if curve.is_a("IfcIndexedPolyCurve"):
                pts.extend(curve.Points.CoordList)
    if not pts:
        return None
    xy = np.asarray(pts, float)[:, :2]
    tiles = {}
    for t in terrain.surfaces(project):
        key = terrain.tile_key(t)
        if key is not None and terrain.status_of(t) != "NEW":
            tiles[key] = t
    if not tiles:
        return None
    centre = xy.mean(axis=0)
    key = (int(np.floor(centre[0] / size)), int(np.floor(centre[1] / size)))
    if key in tiles:
        return tiles[key]
    near = min(tiles, key=lambda k: (k[0] + 0.5 - centre[0] / size) ** 2 + (k[1] + 0.5 - centre[1] / size) ** 2)
    return tiles[near]


def elements(project, sid=None):
    """Ridge's earthworks elements, optionally only those visible in state sid."""
    out = []
    for cls in ("IfcEarthworksCut", "IfcEarthworksFill"):
        for el in project.model.by_type(cls):
            p = cached_pset(el, "Ridge_Earthworks")
            if p and p.get("RidgeKind") == KIND and (sid is None or states.visible(project, el, sid)):
                out.append(el)
    return out


def summary(project, sid=states.BASE) -> list[dict]:
    """Per grading source in a state: cut, fill and net (project units cubed; fill positive)."""
    by_source = {}
    for el in elements(project, sid):
        p = cached_pset(el, "Ridge_Earthworks")
        src = project.model.by_guid(p["Source"])
        row = by_source.setdefault(
            p["Source"], {"source": p["Source"], "name": src.Name if src else "?", "cut": 0.0, "fill": 0.0}
        )
        row["cut" if p["Kind"] == "CUT" else "fill"] += p["Volume"]
    rows = sorted(by_source.values(), key=lambda r: r["name"])
    rows += _hardscape_rows(project, sid)
    for r in rows:
        r["net"] = r["fill"] - r["cut"]
    return rows


def _hardscape_rows(project, sid) -> list[dict]:
    """The ground dug out for hardscape with Cut the terrain on (0.12): one row each, worked out
    from its outline and layers (the terrain itself stays the finished grade)."""
    from . import hardscape, phases
    from .sampling import GradeSampler

    els = hardscape.elements(project, sid)
    if not els and not any(phases.demolished_in(e) for e in hardscape.all_elements(project)):
        return []
    grade = GradeSampler(project, sid)
    out = []
    for el in els:
        try:
            v = hardscape.excavation(project, el, sid, grade)
        except hardscape.HardscapeError:
            continue
        if v > 0:
            out.append({"source": el.GlobalId, "name": f"{el.Name} (dug out for it)", "cut": v, "fill": 0.0})
    # 0.105.55 (Fen 261224, of a hardscape demolished in a later phase: "Put it back"): the ground under it is the
    # finished grade all along (only its dig-out was counted), so what goes back in is that same volume, as fill,
    # in the phase it is demolished in
    pid = phases.phase_of_state(project, sid)
    for el in hardscape.all_elements(project):
        if phases.demolished_in(el) != pid or not states.is_standard(project, el):
            continue
        try:
            v = hardscape.excavation(project, el, phases.base_of(project, phases.phase_of(project, el)), grade)
        except (hardscape.HardscapeError, StopIteration):
            continue
        if v > 0:
            out.append({"source": el.GlobalId, "name": f"{el.Name} (demolished: the ground put back)", "cut": 0.0,
                        "fill": v})  # fmt: skip
    return out


def cubic_yards(volume_project_units3: float, project) -> float:
    """Convert a volume in project units cubed to cubic yards."""
    return volume_project_units3 * project.length_unit.metres**3 / 0.764554857984


def _register_kind():
    from . import kinds

    @kinds.register
    class Earthworks(kinds.ElementKind):
        """The cut or the fill of one grading source in one state (derived)."""

        key = KIND
        label = "Cut and fill"
        ifc_class = "IfcEarthworksElement"
        pset = "Ridge_Earthworks"
        carries_forward = False

        def matches(self, el) -> bool:
            return el.is_a("IfcEarthworksCut") or el.is_a("IfcEarthworksFill")


_register_kind()
