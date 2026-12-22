"""The office coordinate system (0.43, Fen 261209: "our DEMs always come in the 2011 but we usually work in the
2007"; "on Autocad import we'd also have to assign a CRS. As well as the autocad export ... Even though its just an
inch, I want this perfect not an inch off").

The project lives in its DEM's coordinate system: the DEM is the terrain truth and is never reprojected (a raster
reprojected is resampled). What goes out to CAD and what comes in from CAD is converted at the edge:

* `OfficeCrs` on the project (Ridge_Project): the EPSG code CAD work is in. Empty: the project's own.
* QGIS can convert between coordinate systems (pyproj); Blender can't. So where pyproj is, Ridge works out a
  **fit** between the two systems over the site (a straight-line map of x and y, least squares over a grid of
  points across the terrain and a margin round it) and keeps it in the IFC (`OfficeFit`), with how far off it is
  at worst. Over a site the two systems differ by a shift, a turn and a scale to well under a hundredth of a
  foot, so the fit is as good as the conversion itself, and Blender (and any computer) uses it as it is.
* Where pyproj is present the conversion itself is used, not the fit.

Heights are not changed: a coordinate system's vertical side is the project's own.
"""

from __future__ import annotations

import json

import numpy as np

from .pset_cache import cached_pset

PSET = "Ridge_Project"
MARGIN = 0.25  # the fit's grid reaches this much of the site's size beyond it, each way


class OfficeCrsError(RuntimeError):
    """A conversion that can't be made here, in plain words."""


def code(project) -> int | None:
    """The office coordinate system's EPSG code, None when it is the project's own (or not set)."""
    raw = str((cached_pset(project.ifc_project, PSET) or {}).get("OfficeCrs") or "").upper().replace("EPSG:", "")
    if not raw.strip().isdigit():
        return None
    c = int(raw)
    return None if c == int(project.epsg or 0) else c


def set_code(project, value) -> None:
    """Set it (an EPSG code, "EPSG:3586", or empty for the project's own). The fit is worked out again where it
    can be; elsewhere the one kept is dropped when it is for another system."""
    raw = str(value or "").upper().replace("EPSG:", "").strip()
    if raw and not raw.isdigit():
        raise ValueError("A coordinate system is given by its EPSG code, for example 3586")
    project.set_pset(project.ifc_project, PSET, {"OfficeCrs": raw or None})
    kept = fit(project)
    if kept is not None and (not raw or kept["epsg"] != int(raw)):
        project.set_pset(project.ifc_project, PSET, {"OfficeFit": None})
    if raw:
        try:
            work_out_fit(project)
        except OfficeCrsError:
            pass  # (no pyproj here: worked out the next time the project is saved in QGIS)


def fit(project) -> dict | None:
    """The fit kept in the IFC: {"epsg", "to": 2x3 (project map -> office), "error": worst, in map units}."""
    raw = (cached_pset(project.ifc_project, PSET) or {}).get("OfficeFit")
    try:
        d = json.loads(raw) if raw else None
    except ValueError:
        return None
    return d if isinstance(d, dict) and "to" in d and "epsg" in d else None


def _extent(project):
    """(xmin, ymin, xmax, ymax) of the terrain in map coordinates (a square round the origin when there is none)."""
    from . import terrain

    try:
        view = terrain.terrain_view(project, "base")
        pts = np.vstack([terrain.read_surface(e).points[:, :2] for e in view.values()]) if view else None
    except Exception:  # noqa: BLE001 (no terrain to read: the square)
        pts = None
    if pts is None or not len(pts):
        half = 1000.0
        pts = np.array([[-half, -half], [half, half]])
    x, y = project.to_map_xy(pts[:, 0], pts[:, 1])
    return float(np.min(x)), float(np.min(y)), float(np.max(x)), float(np.max(y))


def _transformer(project, to_epsg: int):
    try:
        from pyproj import Transformer
    except ImportError as e:
        raise OfficeCrsError("Converting coordinate systems needs QGIS (Blender can't): save the project once "
                             "in QGIS and the conversion is kept with it") from e  # fmt: skip
    try:
        return Transformer.from_crs(int(project.epsg), int(to_epsg), always_xy=True)
    except Exception as e:  # noqa: BLE001 (an unknown code: said)
        raise OfficeCrsError(f"EPSG:{to_epsg} is not a coordinate system Ridge can convert to ({e})") from e


def work_out_fit(project) -> dict | None:
    """Work the fit out (needs pyproj) and keep it in the IFC when it changed. Returns it (None: no office
    system set). Raises OfficeCrsError where it can't be worked out."""
    to = code(project)
    if to is None:
        return None
    tr = _transformer(project, to)
    x0, y0, x1, y1 = _extent(project)
    mx, my = (x1 - x0) * MARGIN + 1.0, (y1 - y0) * MARGIN + 1.0
    gx, gy = np.meshgrid(np.linspace(x0 - mx, x1 + mx, 9), np.linspace(y0 - my, y1 + my, 9))
    src = np.column_stack([gx.ravel(), gy.ravel()])
    ox, oy = tr.transform(src[:, 0], src[:, 1])
    dst = np.column_stack([ox, oy])
    c = src.mean(axis=0)  # (fitted about the site's middle: the numbers are a million feet from zero)
    a = np.column_stack([src - c, np.ones(len(src))])
    coef, *_ = np.linalg.lstsq(a, dst, rcond=None)  # (3, 2)
    worst = float(np.abs(a @ coef - dst).max())
    d = {"epsg": int(to), "about": [float(c[0]), float(c[1])], "to": np.round(coef.T, 12).tolist(),
         "error": round(worst, 6)}  # fmt: skip
    if fit(project) != d:
        project.set_pset(project.ifc_project, PSET, {"OfficeFit": json.dumps(d)})
    return d


def to_office(project, xy) -> tuple:
    """(points (n, 2) in the office system, how: "converted", "fit" or "same"). Map coordinates in. Raises
    OfficeCrsError when an office system is set and there is neither pyproj nor a fit for it."""
    xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
    to = code(project)
    if to is None:
        return xy.copy(), "same"
    try:
        tr = _transformer(project, to)
        x, y = tr.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y]), "converted"
    except OfficeCrsError:
        d = fit(project)
        if d is None or d["epsg"] != to:
            raise
        m = np.asarray(d["to"], float)  # 2x3
        rel = xy - np.asarray(d["about"], float)
        return rel @ m[:, :2].T + m[:, 2], "fit"


def from_office(project, xy) -> tuple:
    """The other way: office coordinates to the project's map coordinates."""
    xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
    to = code(project)
    if to is None:
        return xy.copy(), "same"
    try:
        from pyproj import Transformer

        tr = Transformer.from_crs(int(to), int(project.epsg), always_xy=True)
        x, y = tr.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y]), "converted"
    except ImportError:
        d = fit(project)
        if d is None or d["epsg"] != to:
            raise OfficeCrsError("Converting coordinate systems needs QGIS (Blender can't): save the project "
                                 "once in QGIS and the conversion is kept with it") from None  # fmt: skip
        m = np.asarray(d["to"], float)
        rel = (xy - m[:, 2]) @ np.linalg.inv(m[:, :2]).T
        return rel + np.asarray(d["about"], float), "fit"


def said(project) -> str:
    """One line for the panel: what goes out to CAD is in which system, and how exactly."""
    to = code(project)
    if to is None:
        return f"CAD in and out in the project's own coordinate system (EPSG:{project.epsg})"
    d = fit(project)
    if d is not None and d["epsg"] == to:
        unit = project.length_unit.name
        return (f"CAD in and out in EPSG:{to} (the project is EPSG:{project.epsg}); the conversion kept with the "
                f"project is within {d['error']:.4f} {unit} across the site")  # fmt: skip
    return f"CAD in and out in EPSG:{to}: save the project once in QGIS to work out the conversion"
