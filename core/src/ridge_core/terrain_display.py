"""How each terrain zone is drawn, and the person's own defaults (RDG request 0.8.7).

The terrain is stored in the IFC by zone (``zones``): the project area as tiles simplified to a
tight tolerance, the property and the surrounding land as single surfaces simplified to looser
ones. How each zone is *drawn* is a separate, display-only choice:

    Triangles   the IFC's own simplified surface (light; long triangles where the ground is plain)
    Grid        an even grid read straight from the DEM, every N-th point (smooth contours, heavier)

Graded tiles are always drawn from the IFC (they are the design). The choice lives with the
viewer (Blender's scene; QGIS draws terrain as a raster, so it has no use for it) and never in the
IFC. "Use these as my defaults" keeps the current tolerances, buffer and display choices in a small
file on this computer (``defaults.json`` in Ridge's cache folder, kept when the cache is cleared);
new projects and new scenes start from it, and Copy diagnostics prints it so it can be written into
Ridge's own defaults below.
"""

from __future__ import annotations

import json
from pathlib import Path

from .pset_cache import cached_pset

ZONES = ("project", "property", "background")  # "background" is shown as Surroundings (Fen 0.9.0)
ZONE_LABELS = {"project": "Project area", "property": "Property", "background": "Surroundings"}
MODES = (  # a zone's mesh (0.79.0, Fen 261216: "I think the best bet here is for me to just test a bunch of types")
    ("grid", "Grid"),
    ("coarse", "Coarse grid"),
    ("triangles", "TIN"),
    ("quality", "Quality TIN"),
    ("lidar", "TIN from lidar points"),
    # 0.81.0 (Fen 261217: "Can we add triangular lattice"; "Can we try the isotropic adaptive remesh"; Grid with each
    # square split along the diagonal that follows the contours)
    ("grid_fit", "Grid (fitted diagonals)"),
    ("lattice", "Triangular lattice"),
    ("isotropic", "Isotropic adaptive"),
)
SMOOTH_TIP = (
    "How widely the survey is evened out before the mesh is made (the Gaussian's width, in feet; 0: not at all): "
    "the lidar's own noise (about 0.3 ft) goes, the ground's shape stays. 2 ft is light"
)
LIDAR_TIP = (
    "The point cloud the lidar mesh is built from: its ground points (class 2), within each zone's tolerance. Add "
    "it under Point Clouds first"
)

# Ridge's own defaults: how 0.8.6 drew the terrain (tiles as triangles, the rest as a DEM grid)
DEFAULT_DISPLAY = {
    "project": {"mode": "triangles", "spacing": 0},
    "property": {"mode": "grid", "spacing": 0},
    "background": {"mode": "grid", "spacing": 0},
}
SPACING_TIP = "Grid: use every N-th DEM point (1: every point, the finest; 0: automatic, so the zone stays light)"
MODE_TIP = (
    "Grid: an even mesh from the DEM (smooth contours). Triangles: the IFC's simplified surface "
    "(lighter; long triangles where the ground is plain). Graded tiles always show the design itself."
)


def defaults_path() -> Path:
    from .merge import user_cache_root

    return user_cache_root() / "defaults.json"


def user_defaults() -> dict:
    """{"tolerances": {...}, "buffer": float, "display": {zone: {mode, spacing}}} saved on this
    computer, or {} (then Ridge's own defaults apply)."""
    try:
        data = json.loads(defaults_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_user_defaults(tolerances: dict, buffer: float, display: dict, precision_settings=None) -> Path:
    """Use these as my defaults: written on this computer, for new projects and scenes."""
    data = user_defaults()  # presets kept
    data.update({
        "tolerances": {k: float(v) for k, v in tolerances.items()},
        "buffer": float(buffer),
        "display": {z: {"mode": str(d["mode"]), "spacing": int(d.get("spacing", 0))} for z, d in display.items()},
    })  # fmt: skip
    if precision_settings is not None:
        data["precision"] = precision_settings
    return _save(data)


def display_defaults() -> dict:
    """The display choices to start from: this computer's defaults, else Ridge's."""
    mine = user_defaults().get("display") or {}
    out = {}
    for z in ZONES:
        d = dict(DEFAULT_DISPLAY[z])
        d.update({k: v for k, v in (mine.get(z) or {}).items() if k in d})
        out[z] = d
    return out


def diagnostics_lines(current_display: dict | None = None, project=None) -> list[str]:
    """For Copy diagnostics: the settings in use and this computer's defaults, written so they
    can be pasted into Ridge's defaults."""
    from . import zones

    lines = []
    if project is not None:
        zs = zones.get(project)
        lines.append(f"zone tolerances: {json.dumps(zs['tolerances'])}; buffer {zs['buffer']:g}")
        lines.append(f"terrain mode: {terrain_mode(project)}; precision {json.dumps(precision(project))}")
    if current_display:
        lines.append(f"terrain display: {json.dumps(current_display)}")
    mine = user_defaults()
    lines.append(f"my defaults ({defaults_path()}): {json.dumps(mine) if mine else 'none (Ridge’s own)'}")
    return lines


# ------------------------------------------------------------------ Terrain Mode (Fen 0.9.0)
#
# "Terrain Mode" Draft or Exact, and under Advanced terrain a "Terrain Precision" setting for each
# mode and zone: a tolerance (the most the drawn terrain may differ in height from the DEM) and a
# mesh type (Grid: an even grid from the DEM, as coarse as the tolerance allows; Triangles: a
# simplified surface within the tolerance), and for the property a buffer around its line.
#
#   Exact   what is stored: Exact's tolerances and buffer are the zones' (Ridge_Zones), the stored
#           terrain is built with them, and Refresh grades at full precision.
#   Draft   lighter for designing: the terrain drawn at Draft's tolerances, and Refresh works out
#           rails more coarsely. Graded tiles made in Draft are marked so (Ridge_Terrain Quality);
#           Exact rebuilds them at any time (nothing is lost: the inputs are the same).

TERRAIN_MODES = (("draft", "Draft"), ("exact", "Exact"))
PRECISION_PSET = "Ridge_TerrainPrecision"
# Ridge's own defaults, in feet (metric projects: converted)
# (0.79.0, Fen 261216: "it doesnt really matter to have the surrounding land at a precise or not precise resolution
# because its not refreshing anyways"): Draft and Exact for the project area; the property and the surroundings one
# setting each (their "exact"; "draft" kept the same). smoothing: an amount for any mesh (0 off); "smooth" was 0.77's
# width for the "smoothed" mesh, read only for it.
PRECISION_FT = {
    "draft": {
        "project": {"tolerance": 0.5, "mesh": "grid", "smoothing": 0.0, "smooth": 2.0},
        "property": {"tolerance": 1.0, "mesh": "grid", "smoothing": 0.0, "smooth": 2.0, "buffer": 0.0},
        "background": {"tolerance": 3.0, "mesh": "grid", "smoothing": 0.0, "smooth": 2.0},
    },
    "exact": {
        # (0.77.0: grid for the project area: grading on every DEM cell, as until 0.77)
        "project": {"tolerance": 0.25, "mesh": "grid", "smoothing": 0.0, "smooth": 2.0},
        "property": {"tolerance": 1.0, "mesh": "grid", "smoothing": 0.0, "smooth": 2.0, "buffer": 0.0},
        "background": {"tolerance": 3.0, "mesh": "grid", "smoothing": 0.0, "smooth": 2.0},
    },
}
DEFAULT_MODE = "exact"
# 0.87.0 (Fen 261217: "I want to make sure grid is not being defaulted to anywhere"): the mesh a NEW project's zones
# are given, written into it when it is made (`new_project_meshes`), unless this computer's own defaults name one.
# PRECISION_FT's "grid" stays what a file made before 0.87 with no mesh stored is read as: it was built as a grid,
# and saying otherwise would rebuild its ground at its first Refresh without its owner asking.
NEW_PROJECT_MESH = "quality"
# 0.90.0 (Fen 261217, his screenshot, then "can you make property smoothing 1 and surroundings smoothing 2?"): a new
# project's Terrain Precision, in feet. Exact's tolerances are the New project dialog's (it starts at these): they
# are the zones' own. Graded ground starts as Meshed once ("Meshed once can just be the default for new projects").
NEW_PROJECT_FT = {
    "draft": {"project": {"tolerance": 0.20, "smoothing": 0.0}},
    "exact": {"project": {"tolerance": 0.10, "smoothing": 0.0}, "property": {"tolerance": 0.50, "smoothing": 1.0},
              "background": {"tolerance": 1.00, "smoothing": 2.0}},
}  # fmt: skip
NEW_PROJECT_GRADED_GROUND = "once"


def new_project_meshes(project) -> None:
    """Give a project just made its Terrain Precision: Quality TIN in every zone, Draft and Exact, Draft's tolerance
    and every zone's smoothing (NEW_PROJECT_FT), and Graded ground Meshed once, each where this computer's own
    defaults (Use these as my defaults) name none."""
    mine = user_defaults().get("precision") or {}
    k = _scale(project)
    for mode, _label in TERRAIN_MODES:
        for zone in ZONES:
            own = (mine.get(mode) or {}).get(zone) or {}
            if "mesh" not in own:
                set_precision(project, mode, zone, "mesh", NEW_PROJECT_MESH)
            new = (NEW_PROJECT_FT.get(mode) or {}).get(zone) or {}
            if "smoothing" in new and "smoothing" not in own:
                set_precision(project, mode, zone, "smoothing", new["smoothing"] * k)
            if mode == "draft" and "tolerance" in new and "tolerance" not in own:
                set_precision(project, mode, zone, "tolerance", new["tolerance"] * k)
    if not user_defaults().get("graded_ground"):
        set_graded_ground(project, NEW_PROJECT_GRADED_GROUND)
    if not user_defaults().get("graded_band"):  # (0.92.0)
        set_graded_band(project, GRADED_BAND_FT * k)


TOLERANCE_TIP = (
    "The most the terrain drawn may differ in height from the DEM. Grid: the grid is as coarse as this allows; "
    "Triangles: the surface is simplified to this"
)
MESH_TIP = (
    "How this zone's ground is built from the survey. Grid: every DEM cell. Coarse grid: regular triangles at the "
    "widest spacing the tolerance allows. TIN: the DEM simplified within the tolerance (long triangles where the "
    "ground is plain). Quality TIN: the same, without slivers or fans along the tiles' edges. TIN from lidar points: "
    "a point cloud's ground points, as a Quality TIN. The project area's mesh is also the ground grading starts from "
    "(Draft's in Draft, Exact's in Exact); the DEM stays the record, and the line below says how far the ground is "
    "from it"
)
BUFFER_TIP = "This much beyond the property line is treated as property"


def _scale(project) -> float:
    """Feet to project units."""
    return 1.0 if project is None else 0.3048 / project.length_unit.metres


def _defaults(project) -> dict:
    """Ridge's defaults, then this computer's (Use these as my defaults), in project units."""
    import copy

    k = _scale(project)
    out = copy.deepcopy(PRECISION_FT)
    for mode in out.values():
        for z in mode.values():
            for key in ("tolerance", "buffer", "smooth", "smoothing"):
                if key in z:
                    z[key] = round(z[key] * k, 4)
    mine = user_defaults().get("precision") or {}
    for mode, zs in mine.items():
        for z, vals in (zs or {}).items():
            if mode in out and z in out[mode]:
                out[mode][z].update({key: v for key, v in vals.items() if key in out[mode][z]})
    return out


def _stored(project) -> dict:

    return cached_pset(project.ifc_project, PRECISION_PSET) or {}


def terrain_mode(project) -> str:
    """'draft' or 'exact' (Exact unless chosen)."""
    m = _stored(project).get("Mode") or DEFAULT_MODE
    return m if m in dict(TERRAIN_MODES) else DEFAULT_MODE


def precision(project) -> dict:
    """{mode: {zone: {"tolerance", "mesh", ("buffer")}}} in project units. Exact's tolerances and
    buffer are the zones' own (what the stored terrain is built with)."""
    from . import zones

    out = _defaults(project)
    raw = _stored(project).get("Settings")
    if raw:
        try:
            for mode, zs in json.loads(raw).items():
                for z, vals in zs.items():
                    if mode in out and z in out[mode]:
                        out[mode][z].update({k: v for k, v in vals.items() if k in out[mode][z]})
        except (ValueError, AttributeError):
            pass  # a damaged setting: the defaults (said nowhere else: it is only display)
    zs = zones.get(project)
    for z in ZONES:
        out["exact"][z]["tolerance"] = float(zs["tolerances"][z])
    out["exact"]["property"]["buffer"] = float(zs["buffer"])
    for mode in out.values():  # (0.77's Smoothed TIN: a TIN, smoothed by its width)
        for z in mode.values():
            if z.get("mesh") == "smoothed":
                z["mesh"], z["smoothing"] = "triangles", float(z.get("smooth") or 0.0)
    for z in ("property", "background"):  # (0.79.0: one setting each, in both modes)
        out["draft"][z] = dict(out["exact"][z])
    return out


def smoothing_of(zone_settings: dict) -> float:
    """A zone's smoothing width (project units; 0: none)."""
    try:
        return max(0.0, float(zone_settings.get("smoothing") or 0.0))
    except (TypeError, ValueError):
        return 0.0


def active(project) -> dict:
    """The precision of the mode in use: {zone: {...}}."""
    return precision(project)[terrain_mode(project)]


def _write(project, mode=None, settings=None):
    cur = _stored(project)
    data = {"Mode": mode or cur.get("Mode") or DEFAULT_MODE, "Settings": cur.get("Settings") or "{}"}  # (others kept)
    if settings is not None:
        keep = {m: {z: {k: v for k, v in vals.items() if not (m == "exact" and k in ("tolerance", "buffer"))}
                    for z, vals in zs.items()} for m, zs in settings.items()}  # fmt: skip
        data["Settings"] = json.dumps(keep, sort_keys=True)
    project._set_pset(project.ifc_project, PRECISION_PSET, data)


def set_terrain_mode(project, mode: str) -> None:
    if mode not in dict(TERRAIN_MODES):
        raise ValueError(f"terrain mode {mode!r}")
    _write(project, mode=mode)


def set_precision(project, mode: str, zone: str, key: str, value) -> bool:
    """Change one setting. Returns True when the stored terrain must be rebuilt for it to apply
    (Exact's tolerances and buffer: Apply and rebuild terrain)."""
    from . import zones

    if mode not in dict(TERRAIN_MODES) or zone not in ZONES:
        raise ValueError(f"terrain precision {mode}/{zone}")
    if zone != "project":  # (0.79.0: the property and the surroundings have one setting, Exact's)
        mode = "exact"
    if key == "mesh":
        value = str(value)
        if value not in dict(MODES):
            raise ValueError(f"mesh type {value!r}")
        if value == "lidar" and lidar_cloud(project) is None:
            from . import pointclouds

            clouds = pointclouds.point_clouds(project)
            if not clouds:
                raise ValueError("This project has no point clouds: add the lidar under Point Clouds first")
            set_lidar_cloud(project, clouds[0].GlobalId)
    elif key in ("smooth", "smoothing"):
        key = "smoothing"
        value = float(value)
        if value < 0:
            raise ValueError("The smoothing can't be less than 0")
    elif key in ("tolerance", "buffer"):
        value = max(0.0, float(value))
        if key == "tolerance" and value <= 0:
            raise ValueError("A tolerance must be more than 0")
    else:
        raise ValueError(f"terrain precision setting {key!r}")
    if mode == "exact" and key == "tolerance":
        zones.set_zones(project, tolerances={zone: value})
        return True
    if mode == "exact" and key == "buffer":
        zones.set_zones(project, buffer=value)
        return True
    prec = precision(project)
    before = _stored_as(prec[mode][zone])
    prec[mode][zone][key] = value
    _write(project, settings=prec)
    # Exact's settings are what the stored ground is built from: when what would be stored changes, Apply and
    # rebuild terrain; Grid and TIN store the same ground (Refresh regrades from the one chosen)
    return mode == "exact" and _stored_as(prec[mode][zone]) != before


def _stored_as(zone_settings: dict) -> tuple:
    """What a zone's stored ground is built as: its mesh as stored (Grid is stored as a TIN within the tolerance),
    where its heights come from (the DEM or lidar points) and its smoothing."""
    m = zone_settings.get("mesh", "grid")
    shape = {"grid": "triangles", "smoothed": "triangles", "lidar": "quality"}.get(m, m)
    return (shape, "lidar" if m == "lidar" else "dem", round(smoothing_of(zone_settings), 4))


def _source(zone_settings: dict) -> tuple:  # (0.77's name, kept for presets read by it)
    return _stored_as(zone_settings)


def lidar_cloud(project):
    """The point cloud the lidar mesh is built from, or None."""
    from . import pointclouds

    guid = _stored(project).get("LidarCloud")
    clouds = pointclouds.point_clouds(project)
    return next((c for c in clouds if c.GlobalId == guid), None)


def set_lidar_cloud(project, guid: str) -> bool:
    """Choose the lidar points. Returns whether the stored ground must be rebuilt (a zone uses them)."""
    from . import pointclouds

    if guid not in {c.GlobalId for c in pointclouds.point_clouds(project)}:
        raise ValueError("That isn't one of this project's point clouds")
    if _stored(project).get("LidarCloud") == guid:
        return False
    project._set_pset(project.ifc_project, PRECISION_PSET, {"LidarCloud": guid})
    return any(z.get("mesh") == "lidar" for z in precision(project)["exact"].values())


def lidar_choices(project) -> list:
    """[(GlobalId, name)] of the project's point clouds."""
    from . import pointclouds

    return [(c.GlobalId, c.Name or "Point cloud") for c in pointclouds.point_clouds(project)]


# ---- what the stored ground was built with (0.77.0): shown under each zone


def set_built(project, built: dict) -> None:
    project._set_pset(project.ifc_project, PRECISION_PSET, {"Built": json.dumps(built, sort_keys=True)})


def built(project) -> dict:
    """{zone: {mesh, tolerance, triangles, p95, max}} of the stored ground, or {} (built before 0.77)."""
    try:
        return json.loads(_stored(project).get("Built") or "{}")
    except ValueError:
        return {}


def rebuild_keys(project) -> dict:
    """{zone: what its stored ground is built from now} (0.82.0, Fen 261216: "can we do away with the Apply terrain
    precision button, and just have that as a refresh"): its Exact mesh, tolerance and smoothing, its outline (the
    project area's, the property's and its buffer), the lidar points it is built from and Survey accuracy. Compared
    with what it was built with (`built_with`), a zone whose settings changed is rebuilt at the next Refresh."""
    import hashlib

    from . import zones

    zs = zones.get(project)
    prec = precision(project)["exact"]

    def wkt(g):
        return hashlib.sha1(g.wkt.encode()).hexdigest()[:12] if g is not None else ""

    out = {}
    for z in ZONES:
        s = prec[z]
        cloud = lidar_cloud(project) if s.get("mesh") == "lidar" else None
        key = [s.get("mesh"), round(float(zs["tolerances"][z]), 4), round(smoothing_of(s), 4),
               cloud.GlobalId if cloud is not None else "", bool(zs["all_fine"])]  # fmt: skip
        if z == "project":
            key += [wkt(zs["project_area"]), bool(zs["auto"])]
        elif z == "property":
            key += [wkt(zs["property"]), round(float(zs["buffer"]), 4)]
        out[z] = json.dumps(key)
    return out


def built_with(project) -> dict:
    """{zone: key} the stored ground was last built with, or {} (built before 0.82: taken as up to date)."""
    try:
        return json.loads(_stored(project).get("BuiltWith") or "{}")
    except ValueError:
        return {}


def set_built_with(project) -> None:
    """The stored ground has just been built with the settings as they are now."""
    project._set_pset(project.ifc_project, PRECISION_PSET, {"BuiltWith": json.dumps(rebuild_keys(project))})


def rebuild_due(project) -> list:
    """The zones whose stored ground was built with other settings than they have now ([] for a file whose ground was
    built before 0.82: nothing to compare with)."""
    was = built_with(project)
    if not was:
        return []
    now = rebuild_keys(project)
    return [z for z in ZONES if was.get(z) != now[z]]


def built_line(project, zone: str) -> str:
    """One line for the panel: what this zone's stored ground is and how far it is from the DEM."""
    b = built(project).get(zone)
    if not b:
        return ""
    ft = 0.3048 / project.length_unit.metres
    name = dict(MODES).get(b.get("mesh"), b.get("mesh") or "")
    out = f"Built: {name}, {int(b.get('triangles', 0)):,} triangles"
    if b.get("p95") is not None:
        out += f"; from the DEM: 95% within {b['p95'] / ft:.2f} ft, at most {b['max'] / ft:.2f} ft"
    if b.get("note"):
        out += f" ({b['note']})"
    return out


def set_all(project, prec: dict) -> bool:
    """Every setting at once (a preset). Returns whether the stored terrain must be rebuilt."""
    rebuild = False
    for mode, zs in prec.items():
        for z, vals in zs.items():
            for k, v in vals.items():
                cur = precision(project)[mode][z].get(k)
                if cur != v:
                    rebuild |= set_precision(project, mode, z, k, v)
    return rebuild


def draft_region(project, zone_settings=None):
    """The property region Draft draws with (its own buffer), local, or None."""
    from . import zones

    zs = zone_settings or zones.get(project)
    prop = zs["property"]
    buf = float(precision(project)["draft"]["property"].get("buffer") or 0.0)
    if prop is None or not buf:
        return prop
    return prop.buffer(buf, join_style="mitre")


# ---- presets (Fen 0.9.0: "maybe saved presets"): named Terrain Precision settings on this computer


def presets() -> dict:
    return dict(user_defaults().get("presets") or {})


def save_preset(name: str, prec: dict) -> Path:
    name = str(name).strip()
    if not name:
        raise ValueError("A preset needs a name")
    data = user_defaults()
    data.setdefault("presets", {})[name] = prec
    return _save(data)


def delete_preset(name: str) -> Path:
    data = user_defaults()
    (data.get("presets") or {}).pop(name, None)
    return _save(data)


def _save(data: dict) -> Path:
    path = defaults_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


# ---- what the ground was last graded with (0.79.0): a change regrades every phase at the next Refresh


# 0.85.0 (Fen 261217: "if we can add the options as pulldowns ... so that I can trial them side by side, rather than
# rebuilding over and over"): how the ground the operations graded is meshed in the end (ridge_core.finish)
# 0.90.0 (Fen 261217: "change the name of 'as the operation leave it' to 'Cumulative meshing', and reorder the
# pulldown so that Meshed Once is at the top"; a new project starts on Meshed once, NEW_PROJECT_GRADED_GROUND)
GRADED_GROUND = (
    ("once", "Meshed once"),
    ("quality", "Meshed once, quality"),
    ("operations", "Cumulative meshing"),
)  # fmt: skip (quality: 0.86.0)
DEFAULT_GRADED_GROUND = "operations"  # (a file with none stored: as it was graded, never regraded for this)
GRADED_LONGEST_FT = 15.0  # "Longest edge": no fixed edge of the graded ground longer than this (quality)


def graded_tolerance(project) -> float:
    """Graded ground tolerance (project units; 0.87.0, Fen 261217: "Can we have another setting for that as I think
    that will want to be much higher resolution"): how near the design the ground your operations shape is held, in
    every phase after Existing. 0 (not set): as until 0.87 (TIN operations at the project area's tolerance, the
    Meshed once pass at finish.DESIGN_TOL_FT)."""
    v = _stored(project).get("GradedTolerance")
    return max(float(v), 0.0) if v else 0.0


def set_graded_tolerance(project, value: float) -> None:
    value = max(float(value or 0.0), 0.0)
    if abs(graded_tolerance(project) - value) > 1e-9:
        project._set_pset(project.ifc_project, PRECISION_PSET, {"GradedTolerance": value})


def design_tolerance(project, sid) -> float:
    """The tolerance for ground an operation shapes in this state, or 0 for "as until 0.87": the Graded ground
    tolerance, in every phase but Existing (there the operations build the ground as surveyed: a survey's TIN is
    held to the project area's tolerance, as the ground is)."""
    from . import phases

    tol = graded_tolerance(project)
    if not tol:
        return 0.0
    try:
        if phases.phase_of_state(project, sid) == "existing":
            return 0.0
    except KeyError:
        pass
    return tol


def graded_band(project) -> float:
    """Band beside the design (project units; 0.92.0, Fen 261217: "lets build in a finer band of natural ground beside
    the design"): within this of the ground a phase's operations shape, the survey's ground is held to the Graded
    ground tolerance too (finish.apply, with Meshed once). 0 (none stored): off."""
    v = _stored(project).get("GradedBand")
    return max(float(v), 0.0) if v else 0.0


def set_graded_band(project, value: float) -> None:
    value = max(float(value or 0.0), 0.0)
    if abs(graded_band(project) - value) > 1e-9:
        project._set_pset(project.ifc_project, PRECISION_PSET, {"GradedBand": value})


GRADED_BAND_FT = 15.0  # (0.92.0) a new project's band


def graded_longest(project) -> float:
    """Longest edge (project units): with Graded ground "Meshed once, quality", no fixed edge is left longer."""
    v = _stored(project).get("GradedLongest")
    ft = 0.3048 / project.length_unit.metres
    return float(v) if v else GRADED_LONGEST_FT * ft


def set_graded_longest(project, value: float) -> None:
    value = float(value)
    if not value > 0:
        raise ValueError("the longest edge must be more than nothing")
    if abs(graded_longest(project) - value) > 1e-9:
        project._set_pset(project.ifc_project, PRECISION_PSET, {"GradedLongest": value})


def graded_ground(project) -> str:
    """'operations' (as until 0.85, the default), 'once' or 'quality' (finish.apply, the last pass of every
    regrade; quality: with points added for the triangles' shape, 0.86.0)."""
    v = _stored(project).get("GradedGround") or DEFAULT_GRADED_GROUND
    return v if v in dict(GRADED_GROUND) else DEFAULT_GRADED_GROUND


def set_graded_ground(project, value: str) -> None:
    if value not in dict(GRADED_GROUND):
        raise ValueError(f"graded ground {value!r}")
    if graded_ground(project) != value:
        project._set_pset(project.ifc_project, PRECISION_PSET, {"GradedGround": value})


def grading_key(project) -> str:
    """The Terrain Precision grading starts from now: the mode, its project area's settings, and how the graded
    ground is meshed (0.85.0)."""
    mode = terrain_mode(project)
    s = precision(project)[mode]["project"]
    cloud = lidar_cloud(project) if s.get("mesh") == "lidar" else None
    key = [mode, s.get("mesh"), round(float(s.get("tolerance") or 0), 4), round(smoothing_of(s), 4),
           cloud.GlobalId if cloud is not None else ""]  # fmt: skip
    if graded_ground(project) != DEFAULT_GRADED_GROUND:  # (the key as it was while it is the default: no regrade
        key.append(graded_ground(project))  # of every file at its first Refresh in 0.85)
        if graded_ground(project) == "quality":
            key.append(round(graded_longest(project), 4))
    if graded_tolerance(project):  # (0.87.0; the key as it was while it is not set)
        key.append(["graded tolerance", round(graded_tolerance(project), 4)])
    if graded_band(project):  # (0.92.0; the key as it was while it is off)
        key.append(["band", round(graded_band(project), 4)])
    return json.dumps(key)


def graded_with(project):
    """The key the ground was last graded with, or None (never, or before 0.79)."""
    return _stored(project).get("GradedWith")


def set_graded_with(project, key: str) -> None:
    if graded_with(project) != key:
        project._set_pset(project.ifc_project, PRECISION_PSET, {"GradedWith": key})
