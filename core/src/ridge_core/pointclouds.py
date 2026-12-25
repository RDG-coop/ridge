"""Point clouds (laser scans, lidar) as surveys.

Point clouds stay in their own files (ideally COPC, a LAZ organized as a
spatial index with levels of detail). The IFC records each one as a survey:
an IfcAnnotation in the Terrain + Grading chunk with
  * a 3D box showing its extent (visible in any IFC software),
  * Ridge_Survey: date, type, note, phase, design-basis flag,
  * Ridge_PointCloud: file reference, fingerprint, point count, CRS, bounds,
    alignment transform,
  * a standard IfcDocumentReference to the file.

Header parsing is plain Python (no laspy), so every host can register and
inspect clouds. Reading points for display needs laspy (bundled in Blender).
Memory depends on the number of points requested, never on file size.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
from pathlib import Path

import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.util.element
import numpy as np

from . import log as ridge_log
from . import states
from .project import Chunk
from .pset_cache import cached_pset
from .util import portable_rel

KIND = "PointCloud"
SURVEY_TYPES = ("DEM", "STATE_LIDAR", "SCAN")


# ------------------------------------------------------------------ header


def read_header(path) -> dict:
    """LAS/LAZ/COPC header facts without decompressing any points."""
    with open(path, "rb") as f:
        h = f.read(375)
        if h[:4] != b"LASF":
            raise ValueError(f"{path} is not a LAS/LAZ file")
        major, minor = h[24], h[25]
        header_size, offset_points, n_vlrs = struct.unpack_from("<HIi", h, 94)
        fmt = h[104] & 0x3F
        legacy_count = struct.unpack_from("<I", h, 107)[0]
        scale = struct.unpack_from("<3d", h, 131)
        offset = struct.unpack_from("<3d", h, 155)
        maxx, minx, maxy, miny, maxz, minz = struct.unpack_from("<6d", h, 179)
        count = legacy_count
        if (major, minor) >= (1, 4):
            count = struct.unpack_from("<Q", h, 247)[0] or legacy_count
        f.seek(header_size)
        wkt, copc, geokey = None, False, None
        for _ in range(max(n_vlrs, 0)):
            vh = f.read(54)
            if len(vh) < 54:
                break
            user = vh[2:18].split(b"\0")[0].decode("ascii", "ignore")
            rec_id, length = struct.unpack_from("<HH", vh, 18)
            data = f.read(length)
            if user == "copc" and rec_id == 1:
                copc = True
            if user == "LASF_Projection" and rec_id == 2112:
                wkt = data.split(b"\0")[0].decode("utf-8", "ignore")
            if user == "LASF_Projection" and rec_id == 34735:  # GeoTIFF keys (LAS 1.2, and 1.4 formats 0-5)
                geokey = _geokey_epsg(data)
    return {
        "version": f"{major}.{minor}",
        "point_format": fmt,
        "point_count": int(count),
        "scale": scale,
        "offset": offset,
        "mins": (minx, miny, minz),
        "maxs": (maxx, maxy, maxz),
        "wkt": wkt,
        "epsg": epsg_from_wkt(wkt) or geokey,  # 0.43: the GeoTIFF keys too (a cloud's system was missed)
        "copc": copc,
        "has_rgb": fmt in (2, 3, 5, 7, 8, 10),
        "size_bytes": os.path.getsize(path),
    }


def _geokey_epsg(data: bytes):
    """The projected system's EPSG code from a GeoKeyDirectory (key 3072), or None."""
    if len(data) < 8:
        return None
    n = struct.unpack_from("<4H", data, 0)[3]
    for i in range(n):
        if 8 + 8 * (i + 1) > len(data):
            break
        key, where, _count, value = struct.unpack_from("<4H", data, 8 + 8 * i)
        if key == 3072 and where == 0 and 1024 <= value < 32767:
            return int(value)
    return None


def _horizontal_part(wkt: str) -> str:
    """A compound system's map projection's own text (its first PROJCRS/PROJCS/GEOGCRS block), else wkt itself."""
    head = wkt.lstrip()[:12].upper()
    if not (head.startswith("COMPOUNDCRS") or head.startswith("COMPD_CS")):
        return wkt
    m = re.search(r"(PROJCRS|PROJCS|PROJECTEDCRS|GEOGCRS|GEOGCS)\[", wkt[1:])
    if m is None:
        return wkt
    start = m.start() + 1
    depth = 0
    for k in range(start + len(m.group(1)), len(wkt)):
        depth += {"[": 1, "]": -1}.get(wkt[k], 0)
        if depth == 0:
            return wkt[start : k + 1]
    return wkt


def epsg_from_wkt(wkt):
    """EPSG code from a WKT CRS (pyproj if present, else the outermost id).

    0.99.0 (Fen 261220: a Ridge Points cloud in "NAD83(NSRS2007) / Massachusetts Mainland (ftUS) + NAVD88 height
    (ftUS)" was taken to be in EPSG:6360, its heights' system, and "converted" to the project's into an empty copy): a
    compound system's code is its map projection's."""
    if not wkt:
        return None
    try:
        import pyproj

        crs = pyproj.CRS.from_wkt(wkt)
        if crs.is_compound and crs.sub_crs_list:
            crs = crs.sub_crs_list[0]
        e = crs.to_epsg()
        if e:
            return int(e)
    except ImportError:  # (Blender has no pyproj: read from the text below; not a problem to report: 0.42)
        pass
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "pointclouds.epsg_from_wkt")
    ids = re.findall(r'(?:AUTHORITY|ID)\["EPSG",\s*"?(\d+)"?\]', _horizontal_part(wkt))
    return int(ids[-1]) if ids else None  # the outermost (last) id is the CRS itself


def fingerprint(path) -> str:
    """Fast fingerprint for very large files: size plus 33 evenly spaced 128 KB
    samples (about 4 MB read, whatever the file size). Detects a replaced or
    rewritten file; a tiny in-place edit between samples could go unnoticed,
    which is acceptable for write-once survey files."""
    size = os.path.getsize(path)
    h = hashlib.sha256(str(size).encode())
    block = 1 << 17
    with open(path, "rb") as f:
        for k in range(33):
            f.seek(min(int(size * k / 32), max(0, size - block)))
            h.update(f.read(block))
    return h.hexdigest()


# ------------------------------------------------------------------ registration


def _box_curves(m, mins, maxs):
    x0, y0, z0 = mins
    x1, y1, z1 = maxs
    corners = [
        (x0, y0, z0),
        (x1, y0, z0),
        (x1, y1, z0),
        (x0, y1, z0),
        (x0, y0, z1),
        (x1, y0, z1),
        (x1, y1, z1),
        (x0, y1, z1),
    ]
    pl = m.createIfcCartesianPointList3D([list(map(float, c)) for c in corners])
    loops = [[1, 2, 3, 4, 1], [5, 6, 7, 8, 5], [1, 5], [2, 6], [3, 7], [4, 8]]
    return [m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex(l)], False) for l in loops]


def register(
    project,
    path,
    date: str = "",
    note: str = "",
    phase: str = "",
    survey_type: str = "SCAN",
    design_basis: bool = False,
    sid: str = states.BASE,
    name: str | None = None,
):
    """Record a point cloud file in the IFC as a survey. Returns the element."""
    path = Path(path).resolve()
    hdr = read_header(path)
    if hdr["epsg"] and hdr["epsg"] != project.epsg:  # 0.43: an offer to convert a copy (cloudcrs), not a refusal
        from .cloudcrs import OtherCrs

        raise OtherCrs(path, hdr["epsg"], project.epsg)
    m = project.model
    oe, on, oh = project.origin
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name or path.stem)
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = "Ridge point cloud"
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    lo = np.array([*project.to_local_xy(hdr["mins"][0], hdr["mins"][1]), hdr["mins"][2] - oh])
    hi = np.array([*project.to_local_xy(hdr["maxs"][0], hdr["maxs"][1]), hdr["maxs"][2] - oh])
    rep = m.createIfcShapeRepresentation(
        project.context("Body"), "Body", "GeometricCurveSet", [m.createIfcGeometricCurveSet(_box_curves(m, lo, hi))]
    )
    el.Representation = m.createIfcProductDefinitionShape(None, None, [rep])
    rel = None
    if project.path is not None:
        try:
            rel = portable_rel(path, Path(project.path).resolve().parent)
        except ValueError:
            rel = None
    project._set_pset(
        el,
        "Ridge_Survey",
        {
            "RidgeKind": KIND,
            "SurveyId": el.GlobalId,
            "Date": date,
            "Type": survey_type,
            "Note": note,
            "Phase": phase,
            "DesignBasis": bool(design_basis),
        },
    )
    project._set_pset(
        el,
        "Ridge_PointCloud",
        {
            "RelativePath": rel or "",  # nothing about this computer goes in the IFC (see sources)
            "FileName": path.name,
            "Fingerprint": fingerprint(path),
            "SizeBytes": int(hdr["size_bytes"]),
            "PointCount": int(hdr["point_count"]),
            "EPSG": int(hdr["epsg"] or 0),
            "Bounds": json.dumps([list(hdr["mins"]), list(hdr["maxs"])]),
            "COPC": bool(hdr["copc"]),
            "HasRGB": bool(hdr["has_rgb"]),
            "Transform": json.dumps(np.eye(4).tolist()),
        },
    )
    ref = m.createIfcDocumentReference(rel or path.name, None, path.name, "Point cloud survey", None)
    m.createIfcRelAssociatesDocument(ifcopenshell.guid.new(), None, "Ridge point cloud", None, [el], ref)
    project.assign_chunk(el, Chunk.TERRAIN)
    states.mark_added_in_state(project, el, sid, phase=False)  # surveys show in every phase
    from . import sources

    sources.remember(project, el.GlobalId, path)  # for this computer only, in the Ridge cache
    return el


OFF = "clouds off"  # what the project remembers: the clouds not shown now (`in_use`)


def set_off(project, guids) -> None:
    """The point clouds that are switched off in the app now (their eye, or Point Clouds itself): what works from
    the clouds leaves them out (`in_use`). Display state, never in the IFC: the app says it before a work-out."""
    project.keep(OFF, frozenset(str(g) for g in guids or ()))


def in_use(project, sid=None) -> list:
    """The point clouds that count now (0.105.25, Fen 261222: "with these refreshes the point cloud has been off,
    Ive been using the plants. So is it for some reason refreshing the point cloud when its off?": it was: a solar
    clearing read every cloud for its shade and for its limit, 9 s of a 15 s Refresh on Site E): those of the state
    that are not switched off."""
    off = project.recall(OFF) or frozenset()
    return [el for el in point_clouds(project, sid) if getattr(el, "GlobalId", el) not in off]


def point_clouds(project, sid=None):
    """Point cloud survey elements, optionally only those visible in sid."""
    out = []
    for el in project.model.by_type("IfcAnnotation"):
        p = cached_pset(el, "Ridge_Survey")
        if p and p.get("RidgeKind") == KIND and (sid is None or states.visible(project, el, sid)):
            out.append(el)
    return out


def info(el) -> dict:
    """Everything Ridge records about a point cloud survey, as a dict."""
    s = cached_pset(el, "Ridge_Survey") or {}
    c = cached_pset(el, "Ridge_PointCloud") or {}
    return {
        **{k: v for k, v in s.items() if k != "id"},
        **{k: v for k, v in c.items() if k != "id"},
        "Name": el.Name,
        "GlobalId": el.GlobalId,
    }


def locate(project, el):
    """Path to the cloud if it can be found on this computer and is unchanged (fast
    fingerprint), else None (see sources for where it is looked for)."""
    from . import sources

    source = next((s for s in sources.all_sources(project) if s.key == el.GlobalId), None)
    return sources.find(project, source) if source is not None else None


def surveys(project, sid=None) -> list[dict]:
    """All surveys, oldest first: the DEM terrain source (if any) and point clouds."""
    from . import survey

    out = []
    ref = survey.reference(project)
    if ref:
        out.append(
            {
                "Kind": "DEM",
                "Name": ref.get("FileName"),
                "Type": "DEM",
                "Date": ref.get("Date", ""),
                "DesignBasis": True,
            }
        )
    for el in point_clouds(project, sid):
        out.append({"Kind": KIND, **info(el)})
    return sorted(out, key=lambda d: (d.get("Date") or "", d.get("Name") or ""))


# ------------------------------------------------------------------ reading points (needs laspy)


def read_for_display(
    path, origin, budget: int = 3_000_000, bounds=None, seed: int = 0, scale: float = 1.0, tree_ids: bool = False
):
    """Up to `budget` points as (xyz local float64, rgb float32 0-1 or None, classification), and with
    tree_ids, each point's TreeID too (0.33: Ridge Points' labeled clouds; zeros when the file has none).

    COPC: coarse levels first, so the whole extent is covered evenly; the last
    level needed is subsampled to fit the budget. bounds (xmin, ymin, xmax,
    ymax in CRS units) limits the read to a window at full detail (still
    capped by the budget). Plain LAS/LAZ: streamed in chunks, keeping every
    n-th point. Memory never depends on file size."""
    import laspy

    rng = np.random.default_rng(seed)
    oe, on, oh = origin
    parts = []
    hdr = read_header(path)
    if hdr["copc"]:
        from laspy import Bounds, CopcReader

        with CopcReader.open(str(path)) as r:
            b = None if bounds is None else Bounds(mins=np.array(bounds[:2]), maxs=np.array(bounds[2:]))
            total = 0
            for level in range(0, 24):
                pts = r.query(bounds=b, level=level)
                n = len(pts)
                if n == 0 and level > 0:
                    break
                if total + n > budget:
                    keep = np.sort(rng.choice(n, budget - total, replace=False))
                    parts.append(pts[keep])
                    total = budget
                    break
                parts.append(pts)
                total += n
    else:
        with laspy.open(str(path)) as f:
            step = max(1, int(np.ceil(f.header.point_count / budget)))
            start, kept = 0, 0
            for chunk in f.chunk_iterator(2_000_000):
                n = len(chunk)
                sel = np.arange((-start) % step, n, step)  # every step-th point of the whole file
                start += n
                part = chunk[sel]
                if bounds is not None:
                    x, y = np.asarray(part.x), np.asarray(part.y)
                    part = part[(x >= bounds[0]) & (x <= bounds[2]) & (y >= bounds[1]) & (y <= bounds[3])]
                part = part[: max(0, budget - kept)]
                kept += len(part)
                parts.append(part)
                if kept >= budget:
                    break
    if not parts:
        empty = (np.zeros((0, 3)), None, np.zeros(0, np.uint8))
        return (*empty, np.zeros(0, np.uint32)) if tree_ids else empty
    xyz = np.concatenate([np.column_stack([np.asarray(p.x), np.asarray(p.y), np.asarray(p.z)]) for p in parts])
    xyz -= np.array([oe, on, oh])
    xyz[:, :2] /= scale  # map units to local (the project's map_scale; heights not scaled)
    cls = np.concatenate([np.asarray(p.classification, np.uint8) for p in parts])
    rgb = None
    if hdr["has_rgb"]:
        rgb = np.concatenate(
            [np.column_stack([np.asarray(p.red), np.asarray(p.green), np.asarray(p.blue)]) for p in parts]
        ).astype(np.float32)
        rgb /= 65535.0 if rgb.max() > 255 else 255.0
    if not tree_ids:
        return xyz, rgb, cls
    names = set(parts[0].point_format.dimension_names)
    tid = (
        np.concatenate([np.asarray(p["TreeID"], np.uint32) for p in parts])
        if "TreeID" in names
        else np.zeros(len(xyz), np.uint32)
    )
    return xyz, rgb, cls, tid


def _register_kind():
    from . import kinds

    @kinds.register
    class PointCloud(kinds.ElementKind):
        """A point cloud survey: a referenced file with its extent."""

        key = KIND
        label = "Point cloud"
        ifc_class = "IfcAnnotation"
        pset = "Ridge_Survey"
        carries_forward = False


_register_kind()


# ---------- how a cloud is shown (0.18.6, Fen 261130: "settings ... lived in the IFC, so it
# follows the file"): its own property set, Ridge_PointCloudView, one property each so two people's
# changes merge. Lengths in project units.

VIEW_PSET = "Ridge_PointCloudView"
POINTS, MESH = "points", "mesh"
SHOW_AS = ((POINTS, "Points"), (MESH, "Mesh"))
VIEW_DEFAULTS = {
    "ShowAs": POINTS,
    "PointSize": 0.0,  # 0: automatic, from the point spacing
    "VoxelSize": 1.0,  # Mesh: the volume's cell (0.79.0, Fen 261216: 1 ft, 1.5 ft and 0.25; FEET below)
    "Radius": 1.5,  # Mesh: each point's reach
    "Threshold": 0.25,  # Mesh: the surface's density
    "MeshMaterial": "",  # Mesh: a Blender material's name ("" its own colours)
    "CullGround": False,  # leave out the points within GroundDistance of the terrain
    "GroundDistance": 1.0,
    "CullAbove": False,  # leave out the points higher than AboveHeight over the terrain
    "AboveHeight": 50.0,
    # 0.79.0 (Fen 261216: "Leave out the buildings, plus a distance buffer, leave out trees with a distance
    # buffer"): the points on and within a distance of a building's footprint, or of a plant's crown, in plan
    "CullBuildings": False,
    "BuildingDistance": 3.0,
    "CullPlants": False,
    "PlantDistance": 1.0,
}
CULLS = (
    "CullGround",
    "GroundDistance",
    "CullAbove",
    "AboveHeight",
    "CullBuildings",
    "BuildingDistance",
    "CullPlants",
    "PlantDistance",
)  # (what changes which points are drawn: read again)
FEET = ("VoxelSize", "Radius", "BuildingDistance", "PlantDistance")  # defaults in feet: in the project's units


def view_params(el, project=None) -> dict:
    """How a cloud is shown: its own settings over the defaults (those in FEET in the project's units when the
    project is given)."""
    v = dict(VIEW_DEFAULTS)
    if project is not None:
        ft = 0.3048 / project.length_unit.metres
        for k in FEET:
            v[k] = VIEW_DEFAULTS[k] * ft
    for k, x in (cached_pset(el, VIEW_PSET) or {}).items():
        if k in v and x is not None:
            v[k] = type(VIEW_DEFAULTS[k])(x) if not isinstance(VIEW_DEFAULTS[k], bool) else bool(x)
    return v


def set_view_param(project, el, key, value) -> None:
    if key not in VIEW_DEFAULTS:
        raise ValueError(f"{key!r} isn't a point cloud setting")
    d = VIEW_DEFAULTS[key]
    if key == "ShowAs" and value not in dict(SHOW_AS):
        raise ValueError(f"A point cloud shows as {', '.join(dict(SHOW_AS).values())}")
    if isinstance(d, bool):
        value = bool(value)
    elif isinstance(d, float):
        value = float(value)
        if value < 0 or (key in ("VoxelSize", "Radius") and value <= 0):
            raise ValueError("A size or a distance is above 0")
    else:
        value = str(value)
    project._set_pset(el, VIEW_PSET, {key: value})


# ---------- areas of a cloud hidden by hand (0.105.49, Fen 261224: "an option under point clouds to add polygon(s)
# that hide areas of the point cloud"): outlines kept with the cloud (Ridge_PointCloudView.Hidden, a MultiPolygon's
# WKT, local); every point inside one is not drawn, whatever it is. The scan's file is never touched. The cloud's,
# so the same in every iteration and both apps.

HIDDEN = "Hidden"


def hidden_areas(el) -> list:
    """The outlines that hide parts of this cloud: [Polygon], local."""
    import shapely

    wkt = (cached_pset(el, VIEW_PSET) or {}).get(HIDDEN)
    if not wkt:
        return []
    try:
        g = shapely.from_wkt(str(wkt))
    except Exception as e:  # never silently: none hidden, said
        ridge_log.caught(e, f"reading the hidden areas of a point cloud ({el.Name})")
        return []
    return [q for q in shapely.get_parts(g) if q.geom_type == "Polygon" and not q.is_empty and q.area > 0]


def _keep_hidden(project, el, polys) -> None:
    import shapely

    project._set_pset(el, VIEW_PSET, {HIDDEN: shapely.MultiPolygon(polys).wkt if polys else ""})


def hide_area(project, el, outline) -> int:
    """One more outline (a polygon or several, local) whose points are not drawn. Returns how many there are now.
    One with no size is refused (ValueError)."""
    import shapely

    g = shapely.make_valid(shapely.force_2d(outline)) if outline is not None else None
    new = [] if g is None else [q for q in shapely.get_parts(g) if q.geom_type == "Polygon" and q.area > 0]
    if not new:
        raise ValueError("The outline has no size: draw at least three corners, or select a closed shape")
    polys = hidden_areas(el) + new
    _keep_hidden(project, el, polys)
    return len(polys)


def remove_hidden(project, el, k: int) -> int:
    """The k-th hidden area (from 0) shown again (0.105.56: Hide Areas is a list, each one removed from it).
    Returns how many are left; a ValueError when there is no such one."""
    polys = hidden_areas(el)
    if not 0 <= int(k) < len(polys):
        raise ValueError("That hidden area is not there any more")
    del polys[int(k)]
    _keep_hidden(project, el, polys)
    return len(polys)


def set_hidden(project, el, k: int, outline) -> None:
    """The k-th hidden area takes another outline (0.105.56: reshaped where it is drawn). One with no size is
    refused (ValueError); several parts: the largest."""
    import shapely

    polys = hidden_areas(el)
    if not 0 <= int(k) < len(polys):
        raise ValueError("That hidden area is not there any more")
    g = shapely.make_valid(shapely.force_2d(outline)) if outline is not None else None
    parts = [] if g is None else [q for q in shapely.get_parts(g) if q.geom_type == "Polygon" and q.area > 0]
    if not parts:
        raise ValueError("The outline has no size: it needs three corners at least")
    polys[int(k)] = max(parts, key=lambda q: q.area)
    _keep_hidden(project, el, polys)


def show_last(project, el) -> int:
    """The area hidden last shown again. Returns how many are left (ValueError when none was hidden)."""
    polys = hidden_areas(el)
    if not polys:
        raise ValueError("No area of this point cloud is hidden")
    _keep_hidden(project, el, polys[:-1])
    return len(polys) - 1


def show_all(project, el) -> int:
    """Every hidden area shown again. Returns how many there were."""
    polys = hidden_areas(el)
    if polys:
        _keep_hidden(project, el, [])
    return len(polys)


def hidden_key(el) -> str:
    """The hidden areas as a short hash ("" when none): what a drawing of the cloud depends on."""
    import hashlib

    wkt = (cached_pset(el, VIEW_PSET) or {}).get(HIDDEN)
    return hashlib.sha1(str(wkt).encode()).hexdigest()[:12] if wkt else ""


def hidden_said(project, el) -> str:
    polys = hidden_areas(el)
    if not polys:
        return ""
    import shapely

    from .workarea import area_text

    total = area_text(project, shapely.union_all(polys))
    return f"Hidden: {len(polys)} area{'s' if len(polys) != 1 else ''} ({total}); the scan's file is as it was"


def left_out_shapes(project, sid, params) -> list:
    """What the building and plant culls leave out, in plan (local): [buffered shape], as the settings ask.
    Buildings: each footprint standing in this state's phase; plants: each tree's and shrub's crown, today."""
    import datetime

    import shapely

    from . import fromscan, phases, plantlife, plants, structures

    out = []
    if params.get("CullBuildings"):
        pid = phases.phase_of_state(project, sid)
        feet = []
        for b in structures.buildings(project):
            try:
                if structures.hidden(b) or not fromscan.standing(project, b, pid):
                    continue
                g = fromscan.footprint(project, b, sid)  # (0.105.50: as this iteration has it)
            except Exception as e:  # never silently: that building's points kept
                ridge_log.caught(e, f"a building's footprint for a point cloud ({b.Name})")
                continue
            if g is not None and not g.is_empty:
                feet.append(g)
        if feet:
            out.append(shapely.union_all(feet).buffer(float(params["BuildingDistance"]), quad_segs=4))
    if params.get("CullPlants"):
        els = [e for e in plants.plants(project) if states.visible(project, e, sid)]
        today = datetime.date.today()
        crowns = []
        for e, prep in zip(els, plantlife.prepare(project, els), strict=True):
            r = 0.0
            if prep is not None:
                try:
                    r = float(plantlife.at(prep, today)["spread"]) / 2.0
                except Exception as ex:  # never silently: the plant's stem only
                    ridge_log.caught(ex, "a plant's crown for a point cloud")
            x, y, _z = states.position(project, e, sid)
            crowns.append(shapely.Point(float(x), float(y)).buffer(max(r, 0.0) + float(params["PlantDistance"]),
                                                                   quad_segs=6))  # fmt: skip
        if crowns:
            out.append(shapely.union_all(crowns))
    return out


def near(xy, shapes) -> np.ndarray:
    """Which points (n, 2) lie on or inside any of the shapes (a mask)."""
    import shapely

    xy = np.asarray(xy, float)
    hit = np.zeros(len(xy), bool)
    for g in shapes:
        if g is None or g.is_empty:
            continue
        x0, y0, x1, y1 = g.bounds
        box = (xy[:, 0] >= x0) & (xy[:, 0] <= x1) & (xy[:, 1] >= y0) & (xy[:, 1] <= y1)
        idx = np.nonzero(box & ~hit)[0]
        if len(idx):
            shapely.prepare(g)
            hit[idx] |= shapely.intersects_xy(g, xy[idx, 0], xy[idx, 1])
    return hit


def cull(xyz, ground, params) -> np.ndarray:
    """Which points stay (a mask): xyz (n, 3), ground (n,) the terrain's height under each (NaN:
    none known, kept), by the cloud's Cull settings."""
    keep = np.ones(len(xyz), bool)
    g = np.asarray(ground, float)
    dz = xyz[:, 2] - g
    known = np.isfinite(dz)
    if params.get("CullGround"):
        keep &= ~(known & (np.abs(dz) <= float(params["GroundDistance"])))
    if params.get("CullAbove"):
        keep &= ~(known & (dz > float(params["AboveHeight"])))
    return keep
