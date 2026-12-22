"""Wetness Index (0.66.0, Fen 261214–261215; Geo › Terrain Analysis): where water gathers on the ground as designed.

QGIS runs SAGA's Wetness Index (SAGA Next Gen) on the ending terrain with a Weights grid made here: the share of a
design storm that runs off each cell (Option A of the report to Fen). The weight is TR-55's runoff (the SCS curve
number method) over the storm's depth, so a cell that sheds all its rain counts whole toward the catchment of the
cells below it and one that soaks it up counts little:

* hardscape: impervious (curve number 98, about 0.9 of a 3 in storm runs off), or permeable where its top layer or
  its name says so (soilcarbon's words: gravel, stone dust, decking ...; curve number 80, about 0.4);
* the rest by its soil's hydrologic group, from the soil survey's horizons (their saturated hydraulic conductivity,
  Ksat, and the depth to a restrictive layer or the water table, NRCS's rules): open space in good condition, curve
  numbers 39, 61, 74, 80 for groups A to D; where there is no soil data, group B, said beside the result.

The design storm is a setting (a 1 in storm, the 2-year or the 10-year 24-hour storm, or a depth given), kept in
the IFC with the other settings; the results are not (they are worked out again from the terrain and the soils):
they are kept in the project's cache folder (an optional GeoTIFF export), and Blender shows the saved result.

Beside the Topographic Wetness Index (TWI = ln(a / tan β)) the soil-topographic index: ln(a / (T tan β)) = TWI −
ln T, with T the soil's transmissivity (Ksat × the depth of its horizons, m²/day), where water stands because the
ground can't carry it away underneath.

Ground cover in the weights (a meadow's, a forest's) waits for more control and understanding of it (ARCHITECTURE
§18)."""

from __future__ import annotations

import json

import numpy as np
import shapely

from . import log

PSET = "Ridge_Wetness"
STORMS = (
    ("1in", "A 1 in storm", 1.0),
    ("2yr", "2-year, 24-hour (about 3 in)", 3.0),
    ("10yr", "10-year, 24-hour (about 4.5 in)", 4.5),
    ("custom", "A depth of its own", None),
)
DEFAULT_STORM = "2yr"
# (0.68.0, Fen 261215: "Wetness Index (with weights), Wetness Index (without weights), Soil-topographic Index,
# Weights")
SHOW = (
    ("twi", "Wetness Index (with weights)"),
    ("twi_plain", "Wetness Index (without weights)"),
    ("sti", "Soil-topographic Index"),
    ("weights", "Weights"),
)
MIN_WEIGHT = 0.02  # (0.68.0) no cell counts for nothing: ground that soaks up all of a storm gave a TWI of -88
GROUP_CODES = {"A": 1, "B": 2, "C": 3, "D": 4}
CN_IMPERVIOUS = 98.0
CN_PERMEABLE = 80.0
CN_OPEN = {"A": 39.0, "B": 61.0, "C": 74.0, "D": 80.0}  # TR-55 table 2-2a: open space, good condition
NO_SOIL_GROUP = "B"
# NRCS hydrologic groups by the least Ksat (micrometres a second) above 100 cm (40 in); D also where a restrictive
# layer is within 50 cm (20 in) or the water table within 60 cm (24 in)
KSAT_A, KSAT_B, KSAT_C = 40.0, 10.0, 1.0
SHALLOW_RESTRICTION_CM, SHALLOW_WATER_CM = 50.0, 60.0
# the look (Fen 261214, his own map's): transparent below 6, purple at 9, dark blue at 10, black at 11
RAMP = ((6.0, "#6a3dff", 0), (9.0, "#6a3dff", 255), (10.0, "#1800c8", 255), (11.0, "#000000", 255))


# ---------- settings (kept in the IFC)


def settings(project) -> dict:
    from .pset_cache import cached_pset

    p = cached_pset(project.ifc_project, PSET) or {}
    storm = str(p.get("Storm") or DEFAULT_STORM)
    if storm not in {k for k, _l, _d in STORMS}:
        storm = DEFAULT_STORM
    show = str(p.get("Show") or "twi")
    return {"storm": storm, "depth_in": float(p.get("StormDepth") or 3.0), "show": show if show in dict(SHOW)
            else "twi"}  # fmt: skip


def set_setting(project, key: str, value) -> None:
    if key == "storm":
        if value not in {k for k, _l, _d in STORMS}:
            raise ValueError(f"No design storm called {value}")
        project.set_pset(project.ifc_project, PSET, {"Storm": str(value)})
    elif key == "depth_in":
        if float(value) <= 0:
            raise ValueError("The storm's depth must be more than 0")
        project.set_pset(project.ifc_project, PSET, {"StormDepth": float(value)})
    elif key == "show":
        if value not in dict(SHOW):
            raise ValueError(f"No index called {value}")
        project.set_pset(project.ifc_project, PSET, {"Show": str(value)})
    else:
        raise KeyError(key)


def storm_depth_in(project) -> float:
    s = settings(project)
    return next((d for k, _l, d in STORMS if k == s["storm"] and d is not None), s["depth_in"])


# ---------- runoff


def runoff_fraction(cn, p_in: float) -> np.ndarray:
    """TR-55: the share of a storm of p_in inches that runs off ground of curve number cn (0 to 1)."""
    cn = np.clip(np.asarray(cn, float), 1.0, 100.0)
    s = 1000.0 / cn - 10.0
    ia = 0.2 * s
    q = np.where(p_in > ia, (p_in - ia) ** 2 / np.maximum(p_in + 0.8 * s, 1e-9), 0.0)
    return np.clip(q / max(p_in, 1e-9), 0.0, 1.0)


def hydrologic_group(column, project) -> str:
    """A soil column's NRCS hydrologic group (A to D) from its horizons' Ksat and the depths to a restrictive layer
    and the water table; "" when it says nothing (no Ksat). A seasonal high water table within 60 cm makes it D:
    the undrained half of NRCS's dual groups (A/D, B/D, C/D), as the ground is unless it is drained."""
    cm = project.length_unit.metres * 100.0
    if column.rock is not None and float(column.rock) * cm < SHALLOW_RESTRICTION_CM:
        return "D"
    if column.water is not None and float(column.water) * cm < SHALLOW_WATER_CM:
        return "D"
    ks = [float(h.ksat) for h in column.horizons if h.ksat is not None and float(h.top) * cm < 100.0]
    if not ks:
        return ""
    k = min(ks)
    return "A" if k > KSAT_A else "B" if k > KSAT_B else "C" if k > KSAT_C else "D"


def transmissivity(column, project) -> float | None:
    """The column's transmissivity (m²/day): each horizon's Ksat × its thickness, summed; None without Ksat."""
    m = project.length_unit.metres
    t = 0.0
    any_k = False
    for h in column.horizons:
        if h.ksat is None:
            continue
        any_k = True
        t += float(h.ksat) * 1e-6 * 86400.0 * max(float(h.bottom) - float(h.top), 0.0) * m
    return t if any_k and t > 0 else None


def soil_areas(project) -> list:
    """[(footprint (local), group, transmissivity)] of the soil units."""
    from . import soils

    out = []
    for el in soils.units(project):
        try:
            area = soils._area_of(el)
            col = soils.column_of(el)
        except Exception as e:  # (said: that unit as no soil data)
            log.caught(e, f"wetness: soil unit {el.Name}")
            continue
        if area is None or area.is_empty:
            continue
        out.append((area, hydrologic_group(col, project), transmissivity(col, project)))
    return out


def hardscape_areas(project, sid) -> list:
    """[(footprint (local), permeable)] of the hardscape shown in sid."""
    from . import hardscape, soilcarbon

    out = []
    try:
        for el, poly in hardscape.footprints(project, sid):
            if poly is not None and not poly.is_empty:
                out.append((poly, soilcarbon._permeable(project, el)))
    except Exception as e:  # (said: the weights without the hardscape)
        log.caught(e, "wetness: the hardscape's outlines")
    return out


def grids(project, sid, xy, p_in=None) -> dict:
    """At points xy (n, 2) local (a raster's cell centers): {"weight", "cn", "group", "t"} (n,) each, and "notes"."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    p_in = storm_depth_in(project) if p_in is None else float(p_in)
    n = len(xy)
    group = np.full(n, "", dtype=object)
    t = np.full(n, np.nan)
    for area, g, tr in soil_areas(project):
        inside = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
        group[inside] = g
        if tr is not None:
            t[inside] = tr
    unknown = group == ""
    group[unknown] = NO_SOIL_GROUP
    cn = np.array([CN_OPEN[g] for g in group], float)
    paved = np.zeros(n, bool)
    for poly, permeable in hardscape_areas(project, sid):
        inside = shapely.contains_xy(poly, xy[:, 0], xy[:, 1])
        cn[inside] = CN_PERMEABLE if permeable else CN_IMPERVIOUS
        paved |= inside
    notes = []
    if unknown.any():
        share = 100.0 * float(unknown.mean())
        notes.append(f"{share:.0f}% of the ground has no soil data (or none with Ksat): taken as group "
                     f"{NO_SOIL_GROUP}")  # fmt: skip
    if np.isnan(t[~paved]).any():
        notes.append("The soil-topographic index is left out where the soil's Ksat isn't known")
    weight = np.maximum(runoff_fraction(cn, p_in), MIN_WEIGHT)
    code = np.array([GROUP_CODES.get(g, 0) for g in group], float)
    code[paved] = 0.0
    return {"weight": weight, "cn": cn, "group": group, "code": code, "t": t, "notes": notes}


def soil_topographic(twi, t) -> np.ndarray:
    """ln(a / (T tan β)) = TWI − ln T (NaN where T isn't known)."""
    twi = np.asarray(twi, float)
    t = np.asarray(t, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(np.isfinite(t) & (t > 0), twi - np.log(t), np.nan)


def key(project, sid, terrain_key: str) -> str:
    """What a result depends on: the terrain, the storm, the soils, the hardscape's outlines and what they're made
    of (a result is worked out again only when one of these changed)."""
    import hashlib

    parts = [terrain_key, repr(storm_depth_in(project))]
    for area, g, tr in soil_areas(project):
        parts.append((round(area.area, 2), tuple(round(v, 2) for v in area.bounds), g, tr))
    for poly, perm in hardscape_areas(project, sid):
        parts.append((round(poly.area, 2), tuple(round(v, 2) for v in poly.bounds), perm))
    return hashlib.sha1(json.dumps(parts, default=str).encode()).hexdigest()[:12]


# ---------- the saved result (cache folder; Blender reads it)


def saved_path(project, sid):
    """Where a state's last result is (an .npz beside the project's other display files), or None."""
    from pathlib import Path

    from .merge import cache_dir

    if project.path is None:
        return None
    return cache_dir(project.path) / f"{Path(project.path).stem}.wetness.{sid}.npz"


def save(project, sid, twi, sti, gt, notes=(), key_text="", twi_plain=None, weights=None) -> None:
    """Keep the result where Blender finds it: the grids (rows from the north), their geotransform (map)."""
    path = saved_path(project, sid)
    if path is None:
        return
    grids_ = {"twi": twi, "sti": sti, "twi_plain": twi if twi_plain is None else twi_plain,
              "weights": np.full(np.shape(twi), np.nan) if weights is None else weights}  # fmt: skip
    np.savez_compressed(path, gt=np.asarray(gt, float), notes=np.array(list(notes), dtype=object), key=key_text,
                        **{k: np.asarray(v, np.float32) for k, v in grids_.items()})  # fmt: skip


def load(project, sid) -> dict | None:
    path = saved_path(project, sid)
    if path is None or not path.exists():
        return None
    try:
        with np.load(path, allow_pickle=True) as d:
            return {k: d[k] for k in d.files}
    except Exception as e:  # (said: shown as none)
        log.caught(e, "wetness: the saved result")
        return None


def at(project, saved: dict, xy, which="twi") -> np.ndarray:
    """A saved index at local points (the cell's value; NaN off it)."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    grid = np.asarray(saved[which], float)
    x0, dx, _, y0, _, dy = [float(v) for v in saved["gt"]]
    e, n = project.to_map_xy(xy[:, 0], xy[:, 1])
    c = np.floor((np.asarray(e) - x0) / dx).astype(np.int64)
    r = np.floor((np.asarray(n) - y0) / dy).astype(np.int64)
    ok = (c >= 0) & (r >= 0) & (c < grid.shape[1]) & (r < grid.shape[0])
    out = np.full(len(xy), np.nan)
    out[ok] = grid[r[ok], c[ok]]
    return out


WEIGHT_RAMP = ((0.0, "#fff7d6", 0), (0.2, "#f2d98c", 160), (0.5, "#4a90c8", 220), (1.0, "#1b2a80", 255))


def rgba(values, which="twi") -> np.ndarray:
    """The ramp's colors (r, g, b, a 0–1) for index values (transparent below 6 and where unknown); for the
    weights, from see-through (none runs off) to dark blue (all of it)."""
    v = np.asarray(values, float)
    ramp = WEIGHT_RAMP if which == "weights" else RAMP
    stops = np.array([s[0] for s in ramp])
    cols = np.array([[int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16), a] for _s, c, a in ramp], float) / 255.0
    out = np.zeros((len(v), 4))
    ok = np.isfinite(v)
    for ch in range(4):
        out[ok, ch] = np.interp(v[ok], stops, cols[:, ch])
    out[~ok] = 0.0
    out[ok & (v < stops[0])] = 0.0
    return out


def describe(saved: dict | None) -> str:
    if saved is None:
        return "No result yet: run it in QGIS (SAGA Next Gen)"
    twi = np.asarray(saved["twi"], float)
    ok = np.isfinite(twi)
    if not ok.any():
        return "The result is empty"
    wet = float((twi[ok] >= 9.0).mean() * 100.0)
    return f"TWI {np.nanmin(twi):.1f} to {np.nanmax(twi):.1f}; {wet:.0f}% of the cells 9 or more (wet)"
