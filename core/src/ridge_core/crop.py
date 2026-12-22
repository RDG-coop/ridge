"""Crop project (0.100.0, Fen 261220: "an option to draw a rectangle from a center point and crop everything in the
project down (DEM, points, plants, ridge points buildings and plants, etc)"; "crop into a new file").

The open project is written, cropped, to a new file; the open one and every file it refers to stay as they are.
Inside the rectangle (project coordinates) everything is kept; outside it:

* **The DEM**: the part of it the project uses (its window) is made the rectangle's, with every tile kept; the
  surroundings, Draft's ground and the terrain's rasters are made from that part. The DEM's file is not touched.
* **The ground**: tiles wholly outside are taken out (a tile across the edge is kept whole: tiles share their edge
  points, so cutting one would open the ground); the coarse surfaces (the property's, the surroundings') keep only
  their triangles that reach into the rectangle. The project area and the property are cut to it.
* **Point clouds**: a cropped copy of each, beside its original (`<name>_cropped.copc.laz`), made with PDAL and
  used by the new project; a cloud wholly inside is used as it is, one wholly outside is let go. Without PDAL the
  cloud is kept whole, and that is said.
* **Plants, buildings and the GIS context** wholly outside are taken out (a building by its footprint, a
  context feature by its extent; one across the edge is kept whole).
* **Design work** (operations, hardscape, ponds, sections, plans, analyses, soils) is never taken out: what lies
  wholly outside is listed, to remove by hand if it should go.

What was done is returned in plain words (`Cropped.said`)."""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.util.placement
import numpy as np
import shapely

from .pset_cache import cached_pset


class CropError(ValueError):
    """Something the person can fix (no rectangle, the same file)."""


@dataclass
class Cropped:
    path: Path
    tiles: int = 0  # ground tiles taken out
    trimmed: int = 0  # coarse surfaces trimmed
    removed: dict = field(default_factory=dict)  # what -> how many taken out
    clouds: list = field(default_factory=list)  # what was done with each cloud
    outside: list = field(default_factory=list)  # design work wholly outside, kept
    notes: list = field(default_factory=list)

    def said(self) -> list[str]:
        out = [f"Cropped into {self.path.name}: the open project is as it was"]
        ground = []
        if self.tiles:
            ground.append(f"{self.tiles} ground tiles taken out")
        if self.trimmed:
            ground.append(f"{self.trimmed} coarse surfaces trimmed")
        if ground:
            out.append("The ground: " + ", ".join(ground) + " (tiles across the edge kept whole)")
        if self.removed:
            out.append("Taken out, wholly outside: " + ", ".join(f"{n} {w}" for w, n in self.removed.items()))
        out += self.clouds
        if self.outside:
            out.append(
                f"Kept, though wholly outside (design work is never taken out): {', '.join(self.outside[:8])}"
                + ("…" if len(self.outside) > 8 else "")
            )
        return out + self.notes


def _count(c: Cropped, what: str, n: int = 1) -> None:
    c.removed[what] = c.removed.get(what, 0) + n


def _plan_box(el):
    """An element's extent in plan (local coordinates) from its placement and every point of its shapes, or None."""
    if el.ObjectPlacement is None:
        return None
    m = np.asarray(ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement), float)
    pts = []

    def walk(item, depth=0):
        if depth > 8 or item is None:
            return
        if item.is_a("IfcCartesianPointList"):
            pts.extend(tuple(p[:2]) for p in item.CoordList)
            return
        if item.is_a("IfcCartesianPoint"):
            pts.append(tuple(item.Coordinates[:2]))
            return
        for v in item:
            if isinstance(v, ifcopenshell.entity_instance):
                walk(v, depth + 1)
            elif isinstance(v, tuple):
                for q in v:
                    if isinstance(q, ifcopenshell.entity_instance):
                        walk(q, depth + 1)

    for rep in el.Representation.Representations if el.Representation else []:
        for it in rep.Items:
            walk(it)
    xy = np.asarray(pts, float).reshape(-1, 2) if pts else np.zeros((1, 2))
    xy = xy @ m[:2, :2].T + m[:2, 3]
    return shapely.box(*xy.min(axis=0), *xy.max(axis=0))


def _remove(project, el) -> None:
    ifcopenshell.api.run("root.remove_product", project.model, product=el)


def _remove_many(project, els) -> None:
    """Many products taken out at once (0.105.17, Fen 261222, Site E: a crop with thousands of trees took minutes).
    Measured there, core only: 6,441 plants taken out one at a time took about two minutes of a 122 s crop, because
    each removal rewrote the lists it was in (the site's elements, its species' plants, each several thousand long)
    with one fewer: thousands of rewrites of lists thousands long. Here each such list is rewritten once without
    all of them, then each plant goes with what is its alone (its placement, its shape, its own property sets).
    Should that fail part way, what is left is taken out one at a time as before, said."""
    import ifcopenshell.util.element

    from . import log

    m = project.model
    els = list(els)
    gone = {e.id() for e in els}
    try:
        rels, own = {}, []
        for e in els:
            for r in m.get_inverse(e):
                if r.is_a("IfcRelationship"):
                    rels[r.id()] = r
        for r in rels.values():
            for attr in ("RelatedElements", "RelatedObjects"):
                have = getattr(r, attr, None)
                if not have or not any(x.id() in gone for x in have):
                    continue
                keep = [x for x in have if x.id() not in gone]
                if keep:
                    setattr(r, attr, keep)
                else:  # (it was theirs alone: a plant's own property set, say)
                    pdef = getattr(r, "RelatingPropertyDefinition", None)
                    m.remove(r)
                    if pdef is not None and not m.get_inverse(pdef):
                        own.append(pdef)
                break
        for pdef in own:
            ifcopenshell.util.element.remove_deep2(m, pdef)
        for e in els:
            for part in (e.ObjectPlacement, e.Representation):
                if part is not None and len(m.get_inverse(part)) <= 1:
                    setattr(e, "ObjectPlacement" if part == e.ObjectPlacement else "Representation", None)
                    ifcopenshell.util.element.remove_deep2(m, part)
            m.remove(e)
    except Exception as e:  # noqa: BLE001 (said; the slow way is still right)
        log.caught(e, "taking many things out of the cropped project at once")
        for el in els:
            try:
                el.id()
                _remove(project, el)
            except Exception:  # noqa: BLE001, S112 (already gone)
                continue
    from . import pset_cache

    pset_cache.forget(m)


def _ground(new, rect, c: Cropped) -> None:
    from . import terrain, zones

    for el in list(terrain.surfaces(new)):
        tin = terrain.read_surface(el)
        pts = np.asarray(tin.points, float)
        if not len(pts):
            continue
        if terrain.tile_key(el) is not None:
            if not shapely.box(*pts[:, :2].min(axis=0), *pts[:, :2].max(axis=0)).intersects(rect):
                _remove(new, el)
                c.tiles += 1
            continue
        tris = np.asarray(tin.triangles, np.int64)
        x0, y0, x1, y1 = rect.bounds
        tx, ty = pts[tris][:, :, 0], pts[tris][:, :, 1]
        keep = ~((tx.max(axis=1) < x0) | (tx.min(axis=1) > x1) | (ty.max(axis=1) < y0) | (ty.min(axis=1) > y1))
        if keep.all():
            continue
        if not keep.any():
            _remove(new, el)
            _count(c, "coarse surfaces")
            continue
        used, inv = np.unique(tris[keep], return_inverse=True)
        item = next(i for r in el.Representation.Representations for i in r.Items
                    if i.is_a("IfcTriangulatedIrregularNetwork"))  # fmt: skip
        item.Coordinates.CoordList = np.round(pts[used], 3).tolist()
        item.CoordIndex = (inv.reshape(-1, 3) + 1).tolist()
        item.Flags = np.asarray(tin.flags, np.int64)[keep].tolist()
        c.trimmed += 1
    terrain.forget_surfaces(new.model)
    _dem(new, rect, c)
    z = zones.get(new)
    cut = {}
    for k in ("project_area", "property"):
        g = z[k]
        if g is not None:
            g2 = g.intersection(rect)
            cut[k] = g2 if not g2.is_empty else None
    if cut:
        p = dict(cached_pset(new.ifc_project, "Ridge_Zones") or {})
        p.pop("id", None)
        for k, g in cut.items():
            p[k.title().replace("_", "")] = g.wkt if g is not None else ""
        new._set_pset(new.ifc_project, "Ridge_Zones", p)


def dem_window(window, geotransform, bounds) -> list | None:
    """The part of a DEM's window (column, row, columns, rows) that covers `bounds` (map x0, y0, x1, y1), whole
    cells, never outside the window it had. None when they don't meet."""
    col, row, ncols, nrows = (int(v) for v in window)
    x0, dx, _rx, y0, _ry, dy = (float(v) for v in geotransform)
    if not dx or not dy:
        return None
    cs = sorted(((bounds[0] - x0) / dx, (bounds[2] - x0) / dx))
    rs = sorted(((bounds[1] - y0) / dy, (bounds[3] - y0) / dy))
    c0, c1 = max(col, int(np.floor(cs[0]))), min(col + ncols, int(np.ceil(cs[1])))
    r0, r1 = max(row, int(np.floor(rs[0]))), min(row + nrows, int(np.ceil(rs[1])))
    if c1 - c0 < 2 or r1 - r0 < 2:
        return None
    return [c0, r0, c1 - c0, r1 - r0]


def _dem(new, rect, c: Cropped) -> None:
    """The DEM's part the cropped project uses (0.105.15, Fen 261222: "tried to crop it, but cropping doesn't seem to
    do anything": the ground is made from the DEM again whenever it is drawn or graded, the surroundings and Draft's
    ground from all of the part the project uses, so the cropped project looked as it did). The part is made the
    rectangle's, with every ground tile kept (a tile across the edge is whole); the DEM's file is as it was."""
    from . import survey, terrain

    ref = survey.reference(new) or {}
    try:
        window, gt = json.loads(ref.get("Window") or "null"), json.loads(ref.get("GeoTransform") or "null")
    except ValueError:
        window = gt = None
    if not window or not gt:
        return
    x0, y0, x1, y1 = rect.bounds
    for el in terrain.surfaces(new):
        if terrain.tile_key(el) is not None:
            pts = np.asarray(terrain.read_surface(el).points, float)
            if len(pts):
                x0, y0 = min(x0, pts[:, 0].min()), min(y0, pts[:, 1].min())
                x1, y1 = max(x1, pts[:, 0].max()), max(y1, pts[:, 1].max())
    corners = np.array([new.to_map_xy(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], float)
    got = dem_window(window, gt, (*corners.min(axis=0), *corners.max(axis=0)))
    if got is None:
        c.notes.append("The DEM: none of it lies within the crop; all of it is still used")
        return
    if got == [int(v) for v in window]:
        return
    p = dict(ref)
    p.pop("id", None)
    p["Window"] = json.dumps(got)
    new._set_pset(new.ifc_project, "Ridge_Survey", p)
    was, now = int(window[2]) * int(window[3]), got[2] * got[3]
    c.notes.append(f"The DEM: {now / was:.0%} of the part the project used is used now (the surroundings and the "
                   "ground are made from that; the DEM's file is as it was)")  # fmt: skip


def _clouds(new, old, rect, c: Cropped, pdal=None) -> None:
    from . import pointclouds as pcs

    rmap = shapely.box(*new.to_map_xy(*rect.bounds[:2]), *new.to_map_xy(*rect.bounds[2:]))
    for el in list(pcs.point_clouds(new)):
        inf = pcs.info(el)
        name = inf.get("Name") or inf.get("FileName") or "a cloud"
        try:
            (lo, hi) = json.loads(inf.get("Bounds") or "null")
            box = shapely.box(lo[0], lo[1], hi[0], hi[1])
            if box.area <= 0:  # (0.105.15: a cloud registered without its extent, all zeros, was "wholly outside")
                box = None
        except (TypeError, ValueError):
            box = None
        if box is not None and rmap.covers(box):
            continue
        if box is not None and not box.intersects(rmap):
            _remove(new, el)
            c.clouds.append(f"{name}: wholly outside, let go (its file is as it was)")
            continue
        path = pcs.locate(old, old.model.by_guid(el.GlobalId))
        if path is None:
            c.clouds.append(f"{name}: not found on this computer, kept whole")
            continue
        if pdal is None:
            from .pdaltools import PdalTools

            pdal = PdalTools()
        if not pdal.available:
            c.clouds.append(f"{name}: kept whole (PDAL, which crops a cloud, wasn't found)")
            continue
        stem = Path(path).name
        for ext in (".copc.laz", ".laz", ".las"):
            if stem.lower().endswith(ext):
                stem = stem[: -len(ext)]
                break
        out = Path(path).with_name(f"{stem}_cropped.copc.laz")
        x0, y0, x1, y1 = rmap.bounds
        try:
            pdal.run([
                {"type": "readers.las", "filename": str(path)},
                {"type": "filters.crop", "bounds": f"([{x0},{x1}],[{y0},{y1}])"},
                {"type": "writers.copc", "filename": str(out)},
            ], label=f"Cropping {name}")  # fmt: skip
            keep = {k: inf.get(k) for k in ("Date", "Note", "Phase", "Type", "DesignBasis")}
            view = dict(cached_pset(el, pcs.VIEW_PSET) or {})
            view.pop("id", None)
            _remove(new, el)
            got = pcs.register(new, out, keep.get("Date") or "", keep.get("Note") or "", keep.get("Phase") or "",
                               survey_type=keep.get("Type") or "SCAN", design_basis=bool(keep.get("DesignBasis")),
                               name=name)  # fmt: skip
            if view:
                new._set_pset(got, pcs.VIEW_PSET, view)
            c.clouds.append(f"{name}: cropped into {out.name}, beside the original")
        except Exception as e:  # (never silently: the cloud kept whole, said)
            c.clouds.append(f"{name}: kept whole (cropping it failed: {e})")


def _things(new, rect, c: Cropped) -> None:
    from . import fromscan, kinds, linked, structures

    for b in list(structures.buildings(new)):
        fp = linked.footprint(new, b) if linked.is_linked(b) else fromscan.footprint(new, b)
        if fp is None:
            pl = b.ObjectPlacement
            if pl is None:
                continue
            m = np.asarray(ifcopenshell.util.placement.get_local_placement(pl), float)
            fp = shapely.Point(m[:2, 3])
        if not fp.intersects(rect):
            fromscan._remove_building(new, b)
            _count(c, "buildings")
    # 0.105.16 (Fen 261222, Site E: a crop with 6,521 trees took minutes; measured, core only: 122 s, nearly all of
    # it taking the plants out one at a time, each removal looking through the whole file for what points at it).
    # They are found first, all tested against the rectangle at once, and taken out in one batch.
    found = []
    for el in new.model.by_type("IfcGeographicElement"):
        k = kinds.of(el)
        if k is None or k.key != "Plant" or el.ObjectPlacement is None:
            continue
        m = np.asarray(ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement), float)
        found.append((el, float(m[0, 3]), float(m[1, 3])))
    if found:
        xy = np.array([(x, y) for _el, x, y in found], float)
        inside = shapely.covers(rect, shapely.points(xy))
        gone = [el for (el, _x, _y), ok in zip(found, inside, strict=True) if not ok]
        if gone:
            _remove_many(new, gone)
            _count(c, "plants", len(gone))
    for el in list(new.model.by_type("IfcAnnotation")):
        if not (cached_pset(el, "Ridge_Source") or {}).get("Layer"):
            continue
        box = _plan_box(el)
        if box is not None and not box.intersects(rect):
            _remove(new, el)
            _count(c, "context features")
    design = ("IfcAnnotation", "IfcPavement", "IfcAlignment", "IfcCourse", "IfcEarthworksFill", "IfcEarthworksCut")
    for cls in design:
        for el in new.model.by_type(cls):
            k = kinds.of(el)
            if el.is_a("IfcAnnotation") and (k is None or k.key in ("PointCloud",)):
                continue
            box = _plan_box(el)
            if box is not None and not box.intersects(rect):
                c.outside.append(el.Name or el.is_a())


def crop(project, corners, dest, pdal=None) -> Cropped:
    """The open project cropped to the rectangle `corners` (local x, y) into a new file, dest. Returns Cropped."""
    from . import sources
    from .project import RidgeProject

    rect = shapely.Polygon([tuple(map(float, p[:2])) for p in corners])
    if not rect.is_valid or rect.area <= 0:
        raise CropError("Draw the rectangle to crop to first")
    dest = Path(dest)
    if dest.suffix.lower() != ".ifc":
        dest = dest.with_suffix(".ifc")
    if project.path is not None and dest.resolve() == Path(project.path).resolve():
        raise CropError("Crop into a new file: the open project's own file is left as it is")
    with tempfile.TemporaryDirectory(prefix="ridge-crop-") as tmp:
        work = Path(tmp) / "cropped.ifc"
        project.model.write(str(work))
        new = RidgeProject.open(work)
        new.path = project.path  # (its files found from where the open project is, until it is saved)
        c = Cropped(dest)
        _ground(new, rect, c)
        _clouds(new, project, rect, c, pdal)
        _things(new, rect, c)
        sources.save_as(new, dest)
    return c
