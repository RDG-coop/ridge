"""GIS context features in IFC.

Each imported feature becomes an IfcAnnotation in the Main chunk:
  - FootPrint representation: the authored 2D geometry, exact XY (local coords)
  - Body representation: a derived 3D outline draped on finished grade
  - Ridge_Source pset: layer name, source file, feature id, field schema
  - Ridge_Attributes pset: the feature's attribute values

Null attribute values are stored as absent properties, so they round-trip.
Readers (pyogrio, QGIS) live in host adapters; this module takes shapely
geometries in map coordinates plus plain attribute dicts.
"""

from __future__ import annotations

import json

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from .. import context_read
from ..context_read import feature_geometry_map, features, layers  # noqa: F401 (read side, shared)
from ..project import Chunk, RidgeProject
from ..pset_cache import cached_pset
from ..util import clean_value as _clean
from ..util import fingerprint


def _rings(geom):
    """Yield (coords, closed) for every line or ring in a geometry that has a length: a line of one
    point (or of one point repeated) is left out (Fen 261201: a newly drawn layer with such a line
    stopped its import with GEOS's "point array must contain 0 or >1 elements")."""
    for g in getattr(geom, "geoms", [geom]):
        if g.is_empty:
            continue
        if g.geom_type == "Polygon":
            parts = [(np.asarray(g.exterior.coords), True)] + [(np.asarray(r.coords), True) for r in g.interiors]
        elif g.geom_type == "LineString":
            parts = [(np.asarray(g.coords), False)]
        else:
            continue
        for c, closed in parts:
            if len(c) >= 2 and len(np.unique(np.round(c[:, :2], 9), axis=0)) >= 2:
                yield c, closed


def _curve(m, coords, dims):
    # closed only when it really returns to its first point, with at least a triangle (0.23.2,
    # review 261204: "allclose" called a line a few thousandths long closed, leaving a curve of
    # one point and no segments, which fails buildingSMART's schema check; Site B had two)
    closed = len(coords) >= 4 and bool(np.array_equal(coords[0], coords[-1]))
    pts = coords[:-1] if closed else coords
    plist = (m.createIfcCartesianPointList2D if dims == 2 else m.createIfcCartesianPointList3D)(pts.tolist())
    n = len(pts)
    idx = list(range(1, n + 1)) + ([1] if closed else [])
    return m.createIfcIndexedPolyCurve(plist, [m.createIfcLineIndex(idx)], False)


DRAPE_SPACING = 2.0  # project units between draped points


def _draped_runs(xy, grade, spacing=DRAPE_SPACING):
    """Densify a line so its drape follows the terrain, then split it into
    runs where terrain exists. Parts beyond the terrain are left out of the
    3D outline (the 2D footprint still holds the full geometry)."""
    line = shapely.LineString(xy)
    dense = np.asarray(shapely.segmentize(line, spacing).coords)[:, :2]
    z = grade.sample(dense)
    ok = ~np.isnan(z)
    runs, start = [], None
    for i, good in enumerate(np.append(ok, False)):
        if good and start is None:
            start = i
        elif not good and start is not None:
            if i - start >= 2:
                runs.append(np.column_stack([dense[start:i], z[start:i]]))
            start = None
    return runs


def source_heights(geom) -> str | None:
    """The heights a feature's lines or points came with, as JSON: one list per line (as `_rings` gives
    them) or one for the points; None when it has none, or only zeros (0.36, Fen 261208: survey lines
    brought in as context kept their plan only, and a TIN made from them took a field of ids as the
    elevation). Polygons keep none. In the map's own units, as they were read."""
    if geom is None or geom.is_empty or not geom.has_z:
        return None
    if geom.geom_type in ("Point", "MultiPoint"):
        out = [[float(p.z) for p in getattr(geom, "geoms", [geom])]]
    elif geom.geom_type in ("LineString", "MultiLineString"):
        out = [[float(v) for v in c[:, 2]] for c, _ in _rings(geom)]
    else:
        return None
    flat = np.array([v for part in out for v in part], float)
    if not len(flat) or not np.isfinite(flat).any() or not np.any(np.nan_to_num(flat) != 0.0):
        return None
    return json.dumps([[None if not np.isfinite(v) else round(v, 6) for v in part] for part in out])


def _build_shape(project, local, grade):
    m = project.model
    reps = []
    if local.geom_type in ("Point", "MultiPoint"):
        pts = [m.createIfcCartesianPoint(list(p.coords[0])[:2]) for p in getattr(local, "geoms", [local])]
        reps.append(m.createIfcShapeRepresentation(project.context("FootPrint"), "FootPrint", "Point", pts))
    else:
        rings = list(_rings(local))
        if not rings:  # (nothing with a length: kept as the point it is, so the feature isn't lost)
            if local.is_empty:
                return None
            p = local.representative_point()
            reps.append(m.createIfcShapeRepresentation(project.context("FootPrint"), "FootPrint", "Point",
                                                       [m.createIfcCartesianPoint([p.x, p.y])]))  # fmt: skip
            return m.createIfcProductDefinitionShape(None, None, reps)
        curves2d = [_curve(m, c[:, :2], 2) for c, _ in rings]
        reps.append(
            m.createIfcShapeRepresentation(
                project.context("FootPrint"),
                "FootPrint",
                "GeometricCurveSet",
                [m.createIfcGeometricCurveSet(curves2d)],
            )
        )
        if grade is not None:
            curves3d = []
            for c, _ in rings:
                for run in _draped_runs(c[:, :2], grade):
                    curves3d.append(_curve(m, run, 3))
            if curves3d:
                reps.append(
                    m.createIfcShapeRepresentation(
                        project.context("Body"), "Body", "GeometricCurveSet", [m.createIfcGeometricCurveSet(curves3d)]
                    )
                )
    return m.createIfcProductDefinitionShape(None, None, reps)


def write_feature(
    project: RidgeProject, geom_map, attrs: dict, layer: str, schema: dict, source: str = "", fid=None, grade=None
):
    """Write one GIS feature. geom_map is a shapely geometry in map coordinates.
    grade is an optional sampler with .sample(xy) used to drape the 3D outline."""
    m = project.model
    local = shapely.transform(geom_map, lambda c: np.column_stack(project.to_local_xy(c[:, 0], c[:, 1])))

    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=f"{layer} {fid}")
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = layer
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)

    el.Representation = _build_shape(project, local, grade)
    clean = {k: context_read.no_folders(_clean(v)) for k, v in attrs.items()}  # (no computer's folders)
    project._set_pset(
        el,
        "Ridge_Source",
        {
            "RidgeKind": "ContextFeature",
            "Layer": layer,
            "SourceFile": context_read.source_name(source),
            "SourceFID": int(fid) if fid is not None else -1,
            "FieldSchema": json.dumps(schema),
            "Fingerprint": fingerprint(shapely.to_wkt(local, rounding_precision=6), clean),
            # closed lines and polygon outlines are both stored as closed curves: keep which
            "GeometryKind": geometry_kind(geom_map),
            "SourceZ": source_heights(geom_map),
        },
    )
    values = {k: v for k, v in clean.items() if v is not None}
    if values:
        project._set_pset(el, "Ridge_Attributes", values)
    project.assign_chunk(el, Chunk.MAIN)
    return el


def import_layer(project, geoms, records: list[dict], layer: str, schema: dict, source="", grade=None):
    """Write every feature of a GIS layer as context elements; returns the elements."""
    return [
        write_feature(project, g, r, layer, schema, source, fid=i, grade=grade)
        for i, (g, r) in enumerate(zip(geoms, records))
    ]


def export_layer(project, layer: str):
    """Rebuild (geometries in map coords, records, schema) for one layer."""
    oe, on, _ = project.origin
    feats = []
    for el in project.model.by_type("IfcAnnotation"):
        src = cached_pset(el, "Ridge_Source")
        if not src or src.get("Layer") != layer:
            continue
        schema = json.loads(src["FieldSchema"])
        vals = project.pset_values(el, "Ridge_Attributes")  # a field may itself be called "id"
        rec = {k: vals.get(k) for k in schema}
        rep = next(r for r in el.Representation.Representations if r.RepresentationIdentifier == "FootPrint")
        if rep.RepresentationType == "Point":
            pts = [shapely.Point(*project.to_map_xy(*p.Coordinates[:2])) for p in rep.Items]
            geom = pts[0] if len(pts) == 1 else shapely.MultiPoint(pts)
        else:
            rings = []
            for curve in rep.Items[0].Elements:
                c = np.array(curve.Points.CoordList)[:, :2]
                c = np.column_stack(project.to_map_xy(c[:, 0], c[:, 1]))
                rings.append(np.vstack([c, c[:1]]))
            # rebuild polygons: rings in order, exterior followed by its holes
            polys, current = [], None
            for r in rings:
                ring = shapely.LinearRing(r)
                if current is not None and shapely.Polygon(current[0]).contains(shapely.Polygon(ring)):
                    current[1].append(ring)
                else:
                    if current:
                        polys.append(shapely.Polygon(*current))
                    current = (ring, [])
            polys.append(shapely.Polygon(*current))
            geom = polys[0] if len(polys) == 1 else shapely.MultiPolygon(polys)
        feats.append((src["SourceFID"], geom, rec))
    feats.sort(key=lambda f: f[0])
    return [f[1] for f in feats], [f[2] for f in feats], schema


def update_feature(project, el, geom_map, attrs: dict, grade=None):
    """Replace a feature's geometry and attributes in place (same GlobalId)."""
    m = project.model
    local = shapely.transform(geom_map, lambda c: np.column_stack(project.to_local_xy(c[:, 0], c[:, 1])))
    old = el.Representation
    el.Representation = _build_shape(project, local, grade)
    if old is not None:
        for r in old.Representations:
            ifcopenshell.api.run("geometry.remove_representation", m, representation=r)
        m.remove(old)
    clean = {k: context_read.no_folders(_clean(v)) for k, v in attrs.items()}  # (no computer's folders)
    project._set_pset(
        el,
        "Ridge_Source",
        {
            "Fingerprint": fingerprint(shapely.to_wkt(local, rounding_precision=6), clean),
            "GeometryKind": geometry_kind(geom_map),
            "SourceZ": source_heights(geom_map),
        },
    )
    vals = cached_pset(el, "Ridge_Attributes")
    if vals:
        ifcopenshell.api.run("pset.remove_pset", m, product=el, pset=m.by_id(vals["id"]))
    values = {k: v for k, v in clean.items() if v is not None}
    if values:
        project._set_pset(el, "Ridge_Attributes", values)
    return el


def geometry_kind(geom) -> str:
    """ "Point", "Line" or "Polygon" (the family of a shapely geometry)."""
    t = geom.geom_type.replace("Multi", "")
    return {"LineString": "Line", "LinearRing": "Line"}.get(t, t)


def feature_record(el) -> dict:
    """A context element's attributes, in its layer's field order."""
    src = cached_pset(el, "Ridge_Source")
    schema = json.loads(src["FieldSchema"])
    vals = RidgeProject.pset_values(el, "Ridge_Attributes")  # a field may itself be called "id"
    return {k: vals.get(k) for k in schema}
