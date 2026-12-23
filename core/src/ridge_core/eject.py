"""Emergency export ("eject"): everything in a Ridge project as plain files that need no Ridge.

Ridge's data lives in one IFC file, and parts of what that file means (phases, design states,
terrain operations) are only understood by Ridge. If Ridge were ever unavailable (a broken
plugin after an app update, a colleague without it, the project outliving the tool), the
design must still be reachable. ``eject(project, folder)`` writes, for every phase and
design state:

    <phase> - <state>/
        <name>.ifc            a clean, standalone IFC of that state (opens in Bonsai or any IFC software)
        qgis/*.geojson        every element as plain GIS features with its attributes: context
                              layers, plants, Areas and Linears, object outlines, TIN breaks / spot elevations /
                              boundaries, contours. Drag them into QGIS.
        qgis/terrain.asc      the finished terrain of the full-accuracy area as a plain raster
        blender/terrain.obj   the finished terrain as a mesh
        blender/objects.obj   hardscape and entourage objects, each a named object
        blender/plants.csv    plants: species, position, elevation

plus a ``README.txt`` saying what everything is, and a copy of the source DEM when it can be
found. Nothing here depends on the QGIS or Blender plugins: it is Ridge Core only (numpy,
shapely, IfcOpenShell), so it also runs on its own when a plugin is broken:

    python -m ridge_core.eject  project.ifc  output_folder

**The IFC is never changed or removed.** An eject is a copy to fall back on, not a move: the
IFC is itself an open standard file and stays the record.

File formats were chosen to be as dull as possible: GeoJSON, ESRI ASCII grid, Wavefront OBJ,
CSV and plain IFC are text, documented, and read by QGIS, Blender and nearly everything else
without add-ons. GIS files are in the project CRS (map coordinates). Blender files are in
meters with X and Y measured from the project origin and Z the true elevation, exactly as
Ridge shows the project in Blender (state-plane coordinates are too large for Blender).
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import sys
import time
from pathlib import Path

import ifcopenshell.util.element
import numpy as np
import shapely

from . import contours, grading, log, objects, operations, phases, plants, profiles, states, terrain, tin
from .progress import Progress
from .pset_cache import cached_pset

README = """Ridge emergency export
======================

Project: {name}
Written: {when} by Ridge {version}
Coordinate system: EPSG:{epsg} ({unit}); project origin E {oe:,.3f}, N {on:,.3f}, elevation {oh:,.3f}

This folder is a plain copy of everything in the Ridge project, for use WITHOUT Ridge.
The project's own IFC file was not changed.

One folder per phase and iteration:

  <name>.ifc           A clean IFC of that iteration. Opens in Bonsai (Blender), or any IFC software.
  qgis/                Drag the .geojson files and terrain.asc into QGIS. They are in EPSG:{epsg}.
                         context - <layer>.geojson   imported GIS layers, with their attributes
                         plants.geojson              species, elevation
                         areas.geojson               id, elevation, slope %, direction, profile
                         linears.geojson             id, profile, sides (3D lines)
                         objects.geojson             outlines of hardscape and entourage
                         tin breaks / spots / boundaries.geojson
                         contours.geojson            finished terrain, {interval:g} {unit} interval
                         terrain.asc                 finished terrain raster (full-accuracy area)
  blender/             File > Import > Wavefront (.obj). Units are meters; X and Y are measured
                       from the project origin above and Z is true elevation.
                         terrain.obj                 finished terrain
                         objects.obj                 one object per element
                         plants.csv                  species, x, y, z (same coordinates as the .obj)

{dem}

Iterations written:
{states}
"""


def _safe(name: str) -> str:
    return re.sub(r"[^\w .,()+'-]+", "_", name or "unnamed").strip() or "unnamed"


def _write_geojson(path: Path, epsg: int, features: list) -> None:
    """A GeoJSON file in the project CRS. (GeoJSON's current standard assumes longitude and
    latitude; the older "crs" member used here is what QGIS and GDAL read for anything else.)"""
    if not features:
        return
    doc = {
        "type": "FeatureCollection",
        "name": path.stem,
        "crs": {"type": "name", "properties": {"name": f"urn:ogc:def:crs:EPSG::{epsg}"}},
        "features": [
            {"type": "Feature", "properties": props, "geometry": shapely.geometry.mapping(geom)}
            for geom, props in features
            if geom is not None and not geom.is_empty
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, default=str), encoding="utf-8")


def footprint_geometry(project, el):
    """The plan geometry (FootPrint representation) of an element, in map coordinates, or None."""

    def to_map(c):  # local to map, with the map scale (0.11.1)
        c = np.asarray(c, float)
        return np.column_stack(project.to_map_xy(c[:, 0], c[:, 1]))

    rep = next((r for r in states.representations(el) if r.RepresentationIdentifier == "FootPrint"), None)
    if rep is None or not rep.Items:
        return None
    if rep.RepresentationType == "Point":
        pts = [shapely.Point(to_map([p.Coordinates[:2]])[0]) for p in rep.Items]
        return pts[0] if len(pts) == 1 else shapely.MultiPoint(pts)
    rings = []
    for curve in getattr(rep.Items[0], "Elements", None) or []:
        c = to_map(np.array(curve.Points.CoordList)[:, :2])
        idx = curve.Segments[0].wrappedValue if curve.Segments else None
        closed = bool(idx) and idx[0] == idx[-1]
        rings.append((np.vstack([c, c[:1]]) if closed else c, closed))
    if not rings:
        return None
    src = cached_pset(el, "Ridge_Source") or {}
    if not all(closed for _, closed in rings) or src.get("GeometryKind") == "Line":
        lines = [shapely.LineString(r) for r, _ in rings if len(r) >= 2]
        return shapely.MultiLineString(lines) if len(lines) != 1 else lines[0]
    polys = [shapely.Polygon(r) for r, _ in rings if len(r) >= 4]
    polys = [p if p.is_valid else p.buffer(0) for p in polys]
    return shapely.union_all(polys) if polys else None  # holes are not rebuilt: outlines are enough here


class Eject:
    """One emergency export of a project (see the module docstring)."""

    def __init__(self, project, folder, contour_interval: float = 1.0):
        self.project, self.folder, self.interval = project, Path(folder), float(contour_interval)
        self.origin = np.array(project.origin, float)
        self.metres = project.length_unit.metres
        self.written: list[str] = []

    # ---------------------------------------------------------------- the whole project

    def run(self, progress=None) -> dict:
        """Write everything. Returns {"folder", "states": [names], "seconds", "files"}."""
        from . import __version__, sources

        progress = Progress.of(progress)
        t0 = time.perf_counter()
        p = self.project
        self.folder.mkdir(parents=True, exist_ok=True)
        jobs = [(ph, s) for ph in phases.phases(p) for s in phases.states_of(p, ph["id"])]
        names = []
        for step, (ph, s) in progress.part(0.0, 0.95).each(
            jobs, lambda j, i, n: f"Emergency export: {j[0]['name']}, {j[1]['name']}"
        ):
            name = f"{ph['name']} - {s['name']}"
            if name in names:  # two states with one name in a phase: keep both
                name = f"{name} ({s['id']})"
            names.append(name)
            self.state(s["id"], self.folder / _safe(name), _safe(name))
            del step
        dem = sources.dem_source(p)
        dem_path = sources.find(p, dem) if dem is not None else None
        if dem_path is not None:
            shutil.copy2(dem_path, self.folder / dem_path.name)
            dem_note = f"{dem_path.name} is the survey DEM the terrain was built from (a copy)."
        elif dem is not None:
            dem_note = f"The survey DEM ({dem.name}) was not found on this computer, so it is not copied here."
        else:
            dem_note = "This project refers to no DEM."
        unit = p.length_unit
        oe, on, oh = p.origin
        (self.folder / "README.txt").write_text(
            README.format(
                name=p.ifc_project.Name,
                when=time.strftime("%Y-%m-%d %H:%M"),
                version=__version__,
                epsg=p.epsg,
                unit=unit.name,
                oe=oe,
                on=on,
                oh=oh,
                interval=self.interval,
                dem=dem_note,
                states="\n".join(f"  {n}" for n in names),
            ),
            encoding="utf-8",
        )
        progress.done("Emergency export written")
        files = sum(1 for f in self.folder.rglob("*") if f.is_file())
        return {
            "folder": str(self.folder),
            "states": names,
            "seconds": round(time.perf_counter() - t0, 1),
            "files": files,
        }

    # ---------------------------------------------------------------- one design state

    def state(self, sid: str, folder: Path, name: str) -> None:
        p = self.project
        folder.mkdir(parents=True, exist_ok=True)
        try:
            states.flatten(p, sid).save(folder / f"{name}.ifc")
        except Exception as e:  # the plain files below are still worth having
            log.caught(e, f"writing the standalone IFC of {name}")
            (folder / "IFC NOT WRITTEN.txt").write_text(
                f"The standalone IFC could not be written: {e}\n", encoding="utf-8"
            )
        self._gis(sid, folder / "qgis")
        self._blender(sid, folder / "blender")

    def _visible(self, elements, sid):
        return [el for el in elements if states.visible(self.project, el, sid)]

    def _gis(self, sid: str, folder: Path) -> None:
        p, epsg = self.project, self.project.epsg
        oh = p.origin[2]
        to_map = lambda g: shapely.transform(g, lambda c: np.column_stack(p.to_map_xy(c[:, 0], c[:, 1])))  # noqa: E731

        def xyz(pts):  # local points (n, 3) to map, with the map scale (0.11.1; heights not scaled)
            pts = np.asarray(pts, float)
            return np.column_stack([*p.to_map_xy(pts[:, 0], pts[:, 1]), pts[:, 2] + oh])

        # context layers, with their attributes
        by_layer: dict = {}
        for el in self._visible(p.model.by_type("IfcAnnotation"), sid):
            src = cached_pset(el, "Ridge_Source")
            if src and src.get("Layer"):
                attrs = p.pset_values(el, "Ridge_Attributes")
                by_layer.setdefault(src["Layer"], []).append((footprint_geometry(p, el), attrs))
        for layer, feats in by_layer.items():
            _write_geojson(folder / f"context - {_safe(layer)}.geojson", epsg, feats)

        feats = []
        for el in self._visible(plants.plants(p), sid):
            x, y, z = states.position(p, el, sid)
            species = ifcopenshell.util.element.get_type(el)
            feats.append(
                (
                    shapely.Point(*p.to_map_xy(x, y)),
                    {"species": species.Name if species else el.Name, "elevation": z + oh},
                )
            )
        _write_geojson(folder / "plants.geojson", epsg, feats)

        for kind, name in ((grading.AREA, "areas"), (grading.LINEAR, "linears")):  # RDG request 0.8.6
            feats = []
            for el in grading.elements(p, kind, sid):
                prm = grading.params(el)
                prof = profiles.get(p, prm["Profile"]) or grading.DEFAULT_PROFILE
                props = {
                    "id": grading.tag_of(el),
                    "name": el.Name,
                    "profile": prof.name,
                    "base_width": prof.base_width,
                    "cut_slope": f"1:{prof.cut_run:g}",
                    "fill_slope": f"1:{prof.fill_run:g}",
                    "runs": operations.enabled(p, el, sid),
                }
                pts = xyz(prm["points"])
                if kind == grading.AREA:
                    props.update(elevation=prm["Elevation"] + oh, slope=prm["Slope"], direction=prm["Direction"])
                    geom = shapely.Polygon(pts[:, :2])
                else:
                    props.update(sides=prm["Sides"], side_width=prm["SideWidth"])
                    geom = shapely.LineString(pts)
                feats.append((geom, props))
            _write_geojson(folder / f"{name}.geojson", epsg, feats)

        feats = []
        for el in self._visible(objects.mesh_elements(p), sid):
            verts, _tris = objects.mesh_of(el)
            if not len(verts):
                continue
            m = objects.placement_matrix(el).copy()
            m[:3, 3] = states.position(p, el, sid)
            world = verts @ m[:3, :3].T + m[:3, 3]
            hull = shapely.MultiPoint(xyz(world)[:, :2]).convex_hull
            props = {
                "name": el.Name,
                "type": objects.label_of(el),
                "kind": objects.kind_label(el),
                "ifc_class": el.is_a(),
                "base_elevation": float(world[:, 2].min()) + oh,
            }
            feats.append((hull, props))
        _write_geojson(folder / "objects.geojson", epsg, feats)

        breaks, spots, bounds = [], [], []
        for op in operations.operations(p, sid):
            if operations.kind(op) != operations.TIN:
                continue
            for inp in tin.input_elements(p, op, sid):
                role = tin.role(inp)
                if role == "break":
                    pts = tin.break_points(inp)
                    if len(pts) >= 2:
                        breaks.append((shapely.LineString(xyz(pts)), {"tin": op.Name, "name": inp.Name}))
                elif role == "spot":
                    x, y, z = tin.spot_point(inp)
                    spots.append((shapely.Point(*p.to_map_xy(x, y), z + oh), {"tin": op.Name, "elevation": z + oh}))
                elif role == "boundary":
                    poly = tin.boundary_polygon(inp)
                    if poly is not None:
                        bounds.append((to_map(poly), {"tin": op.Name, "automatic": tin.is_automatic(inp)}))
        _write_geojson(folder / "tin breaks.geojson", epsg, breaks)
        _write_geojson(folder / "tin spot elevations.geojson", epsg, spots)
        _write_geojson(folder / "tin boundaries.geojson", epsg, bounds)

        pts, tris = self._terrain(sid)
        if len(tris):
            segs, levels = terrain.contour_segments(
                pts, tris, self.interval, offset=-oh % self.interval, snap=contours.snap(self.project)
            )
            feats = []
            for level in np.unique(np.round(levels, 6)):
                sel = segs[np.abs(levels - level) < 1e-6][:, :, :2]
                sel = np.stack(p.to_map_xy(sel[..., 0], sel[..., 1]), axis=-1)
                lines = shapely.line_merge(shapely.MultiLineString(list(sel)))
                feats.append((lines, {"ELEV": round(float(level + oh), 3)}))
            _write_geojson(folder / "contours.geojson", epsg, feats)
            self._ascii_grid(pts, folder / "terrain.asc")

    def _terrain(self, sid):
        """(points local, triangles) of the finished full-accuracy terrain in a state."""
        view = terrain.terrain_view(self.project, sid)
        if not view:
            return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
        return terrain.merged_view(view)

    def _ascii_grid(self, pts, path: Path) -> None:
        """The terrain's points as an ESRI ASCII grid (they lie on the DEM's own grid) with a .prj."""
        xs, ys = np.unique(np.round(pts[:, 0], 3)), np.unique(np.round(pts[:, 1], 3))
        if len(xs) < 2 or len(ys) < 2:
            return
        dx, dy = float(np.median(np.diff(xs))), float(np.median(np.diff(ys)))
        cols, rows = int(round((xs[-1] - xs[0]) / dx)) + 1, int(round((ys[-1] - ys[0]) / dy)) + 1
        # the exact spacing: the span over the number of steps (the median of rounded coordinates
        # is a hair off, which would drift across hundreds of columns)
        dx, dy = float(xs[-1] - xs[0]) / (cols - 1), float(ys[-1] - ys[0]) / (rows - 1)
        grid = np.full((rows, cols), -9999.0)
        ci = np.round((pts[:, 0] - xs[0]) / dx).astype(int)
        ri = np.round((ys[-1] - pts[:, 1]) / dy).astype(int)
        ok = (ci >= 0) & (ci < cols) & (ri >= 0) & (ri < rows)
        grid[ri[ok], ci[ok]] = pts[ok, 2] + self.origin[2]
        s = self.project.map_scale  # the grid in map units (international feet on a survey-foot CRS: 0.11.1)
        llx, lly = self.project.to_map_xy(xs[0] - dx / 2, ys[0] - dy / 2)
        header = (
            f"ncols {cols}\nnrows {rows}\nxllcorner {llx:.4f}\nyllcorner {lly:.4f}\n"
            f"dx {dx * s:.8f}\ndy {dy * s:.8f}\nNODATA_value -9999\n"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(header)
            np.savetxt(f, grid, fmt="%.3f")
        try:
            import pyproj

            path.with_suffix(".prj").write_text(
                pyproj.CRS.from_epsg(self.project.epsg).to_wkt("WKT1_ESRI"), encoding="utf-8"
            )
        except ImportError:  # Blender has no pyproj: the README names the EPSG code to choose in QGIS
            pass

    def _blender(self, sid: str, folder: Path) -> None:
        p, k = self.project, self.metres
        oh = self.origin[2]
        folder.mkdir(parents=True, exist_ok=True)
        pts, tris = self._terrain(sid)
        if len(tris):
            self._obj(folder / "terrain.obj", [("Terrain", (pts + [0, 0, oh]) * k, tris)])
        meshes = []
        for el in self._visible(objects.mesh_elements(p), sid):
            verts, t = objects.mesh_of(el)
            if not len(t):
                continue
            m = objects.placement_matrix(el).copy()
            m[:3, 3] = states.position(p, el, sid)
            world = verts @ m[:3, :3].T + m[:3, 3]
            meshes.append((el.Name or "Object", (world + [0, 0, oh]) * k, t))
        if meshes:
            self._obj(folder / "objects.obj", meshes)
        rows = []
        for el in self._visible(plants.plants(p), sid):
            x, y, z = states.position(p, el, sid)
            species = ifcopenshell.util.element.get_type(el)
            rows.append(
                [species.Name if species else el.Name, round(x * k, 4), round(y * k, 4), round((z + oh) * k, 4)]
            )
        if rows:
            with open(folder / "plants.csv", "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows([["species", "x_m", "y_m", "z_m"], *rows])

    @staticmethod
    def _obj(path: Path, meshes) -> None:
        """Wavefront OBJ: [(name, vertices (n, 3), triangles (m, 3) zero-based)], one object each."""
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Ridge emergency export: meters; X, Y from the project origin; Z true elevation\n")
            base = 1
            for name, v, t in meshes:
                f.write(f"o {_safe(name)}\n")
                np.savetxt(f, v, fmt="v %.4f %.4f %.4f")
                np.savetxt(f, np.asarray(t) + base, fmt="f %d %d %d")
                base += len(v)


def eject(project, folder, progress=None, contour_interval: float = 1.0) -> dict:
    """Write the emergency export of a project into folder. See Eject."""
    return Eject(project, folder, contour_interval).run(progress)


def default_folder(project) -> Path:
    """Where an emergency export goes unless the person chooses: the project's own folder beside
    the IFC ("Site Ridge/Emergency export", 0.21)."""
    from . import team

    return team.folder(project.path, team.EXPORT, make=False)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python -m ridge_core.eject  project.ifc  output_folder")
    from .project import RidgeProject

    result = eject(
        RidgeProject.open(sys.argv[1]), sys.argv[2], progress=lambda pct, text: print(f"{pct:5.1f}%  {text}")
    )
    print(
        f"Written to {result['folder']}: {len(result['states'])} iterations, {result['files']} files, "
        f"{result['seconds']} s"
    )
