"""Reading the GIS context layers stored in the IFC (pure: no pyproj or GDAL, so Blender can use
it too; the importing side is ridge_core.intake.context). RDG request (0.8.7): Blender sets the
terrain zones from the same context layers as QGIS."""

from __future__ import annotations

import json

import numpy as np
import shapely

from .pset_cache import cached_pset


def _by_layer(project) -> dict:
    """{layer: [its elements]}, in import order: one pass over the annotations (remembered while a
    view is drawn, terrain.viewing: Fen 261202, every context layer read every annotation's
    property sets again on a phase switch)."""
    from . import terrain

    def build():
        out = {}
        for el in project.model.by_type("IfcAnnotation"):
            src = cached_pset(el, "Ridge_Source")
            if src and src.get("Layer") is not None:
                out.setdefault(src["Layer"], []).append(el)
        return out

    held = terrain._VIEWING
    if held is None:
        return build()
    key = ("context layers", hash(project.model))
    if key not in held:
        held[key] = build()
    return held[key]


def layers(project) -> list[str]:
    """Names of the GIS context layers in the project, in import order."""
    return list(_by_layer(project))


def features(project, layer: str):
    """Context elements of a layer (any state)."""
    return list(_by_layer(project).get(layer, []))


def _heights(src):
    """Ridge_Source.SourceZ as lists of floats (a missing height: nan), or None."""
    raw = src.get("SourceZ")
    if not raw:
        return None
    try:
        return [np.array([np.nan if v is None else float(v) for v in part], float) for part in json.loads(raw)]
    except (ValueError, TypeError):
        return None


def feature_geometry_map(project, el, heights=False):
    """Authored geometry of one context element, in map coordinates. Closed lines come back
    as lines (not polygons) when the element records that it was a line. heights: lines and points
    come back with the heights they were brought in with, when they had any (0.36)."""
    from . import states

    def to_map(c):  # local to map (with the map scale: international feet on a survey-foot CRS)
        c = np.asarray(c, float)
        return np.column_stack(project.to_map_xy(c[:, 0], c[:, 1]))

    rep = next(r for r in states.representations(el) if r.RepresentationIdentifier == "FootPrint")
    src = cached_pset(el, "Ridge_Source") or {}
    heights = _heights(src) if heights else None
    if rep.RepresentationType == "Point":
        xy = [to_map(np.array([p.Coordinates[:2]]))[0] for p in rep.Items]
        if heights is not None and len(heights) == 1 and len(heights[0]) == len(xy):
            pts = [shapely.Point(x, y, z) for (x, y), z in zip(xy, heights[0])]
        else:
            pts = [shapely.Point(c) for c in xy]
        return pts[0] if len(pts) == 1 else shapely.MultiPoint(pts)
    rings = []
    for curve in rep.Items[0].Elements:
        if len(curve.Points.CoordList) < 2:  # (a line of one point, as 0.18.7 could store: Fen 261201)
            continue
        c = to_map(np.array(curve.Points.CoordList)[:, :2])
        idx = curve.Segments[0].wrappedValue if curve.Segments else None
        closed = bool(idx) and idx[0] == idx[-1]
        rings.append((np.vstack([c, c[:1]]) if closed else c, closed))
    # the heights the lines came with (0.36): only when they fit what is stored, line for line
    fits = heights is not None and len(heights) == len(rings)
    if fits and all(len(z) == len(r) for z, (r, _) in zip(heights, rings)):
        if not rings or not rings[0][1] or src.get("GeometryKind") == "Line":
            rings = [(np.column_stack([r, z]), closed) for z, (r, closed) in zip(heights, rings)]
    if not rings:  # nothing with a length: the point it is (it was drawn as one click)
        pts = [to_map(np.array(curve.Points.CoordList)[:, :2])[0] for curve in rep.Items[0].Elements
               if len(curve.Points.CoordList)]  # fmt: skip
        return shapely.Point(pts[0]) if pts else shapely.GeometryCollection()
    if not rings[0][1] or src.get("GeometryKind") == "Line":
        lines = [shapely.LineString(r) for r, _ in rings]
        return lines[0] if len(lines) == 1 else shapely.MultiLineString(lines)
    polys, current = [], None
    for r, _ in rings:
        ring = shapely.LinearRing(r)
        if current is not None and shapely.Polygon(current[0]).contains(shapely.Polygon(ring)):
            current[1].append(ring)
        else:
            if current:
                polys.append(shapely.Polygon(*current))
            current = (ring, [])
    polys.append(shapely.Polygon(*current))
    return polys[0] if len(polys) == 1 else shapely.MultiPolygon(polys)


def source_name(source) -> str:
    """The name of the file a layer was read from, without its folders (0.56.3). QGIS gives a layer's whole
    source: on Site A 124 context features each carried "/Users/<name>/Library/CloudStorage/GoogleDrive-<the
    account>/Shared drives/…": one computer's folders and its user's account, in a file that goes to clients.
    CONTRIBUTING rule 8: nothing about one computer goes in the IFC."""
    text = str(source or "").split("|")[0].strip()  # (QGIS: "path|layername=…")
    if "://" in text or text.lower().startswith(("dbname=", "host=", "service=")):
        return ""  # (a database or a web service: its address is nobody else's business either)
    return text.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


_FOLDER = ("/Users/", "/home/", "/Volumes/", "/mnt/", "/media/", "/private/", "/var/", "/tmp/", "/opt/", "file:")


def no_folders(value):
    """A layer's own attribute that holds a computer's folder path, emptied (0.56.3, Fen 261213: "sure blank them,
    we dont need that data once its in ridge"). Site A' survey contours came with a field "path" (QGIS's
    merge tool writes one): 98 values of "/Users/<name>/Library/CloudStorage/GoogleDrive-<the account>/…", in a
    file that goes to clients. Anything else is returned as it is: a text is a path here only when it starts as
    one (a drive letter, a network share, a folder every computer has at its root, or two folders deep from "/")."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if len(text) < 4:
        return value
    drive = len(text) > 2 and text[0].isalpha() and text[1] == ":" and text[2] in "\\/"
    share = text.startswith("\\\\")
    rooted = text.startswith(_FOLDER) or (text.startswith("/") and text.count("/") >= 3 and " = " not in text)
    return "" if drive or share or rooted else value
