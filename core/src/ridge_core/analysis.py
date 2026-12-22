"""Terrain analysis: cut and fill per elevation band (floodplain compensatory storage).

For a drawn area, the change between this phase's refreshed terrain and the chosen reference
terrain (ridge_core.compare: starting terrain, DEM or another phase) is split into elevation
bands (1 ft by default: 1044–1045, 1045–1046 …), and the cut and fill volume of each band is
found in isolation, two ways:

* **Sections (average end area)**: the engineer's method. Sections are cut across a baseline
  every `interval` (10 ft by default), clipped to the area. In each section the cut and fill
  areas are split by band; volumes between neighboring sections are their average times the
  distance between them.
* **Grid (exact)**: every DEM cell is a column between the two surfaces; the part of each
  column inside a band is that band's cut or fill. Exact to the DEM's resolution: a check on
  the section figures.

The definition (area, baseline, settings) is an IFC element (IfcAnnotation with
Ridge_Analysis), so it can be rerun; results are derived and never stored.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely
import shapely.ops

from . import compare
from .project import Chunk
from .pset_cache import cached_pset

KIND = "TerrainAnalysis"
PSET = "Ridge_Analysis"
# against: the terrain measured against (Fen 261130); "" = the one Show cut and fill uses
DEFAULTS = {
    "against": "",
    "interval": 10.0,
    "band": 1.0,
    "use_top": False,
    "top": 0.0,
    # Balance by elevation (0.19.2): its settings kept with the analysis
    # Balance within box (0.19.3; 0.20.0, Fen 261202): regrade inside the box so each band nets out
    "bal_box": "",  # the box (WKT, local coordinates)
    "within_direction": "up",  # "up" or "down" from within_base, or "both" (no base)
    "within_base": 0.0,
    "within_min_slope": 1.0,
    "within_max_slope": 33.0,
    "within_smooth": 0.5,
    "within_variety": 0.7,
    "within_keep": False,  # (Fen 261202: off by default)
}


class AnalysisError(ValueError):
    """Something a person can fix (no area drawn, no change in the area …)."""


# ---------------------------------------------------------------------------- definition


class AnalysisDefinition:
    """One analysis as stored in the IFC: its area, optional baseline and settings."""

    def __init__(self, project, el):
        self.project = project
        self.el = el

    # --- creation and lookup

    @classmethod
    def create(cls, project, name, area, baseline=None, params=None):
        """area: shapely polygon, local coordinates; baseline: LineString or None."""
        m = project.model
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
        el.PredefinedType = "USERDEFINED"
        el.ObjectType = "Ridge terrain analysis"
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
        project.assign_chunk(el, Chunk.TERRAIN)
        d = cls(project, el)
        d.set_params(dict(DEFAULTS, **(params or {})))
        d.set_geometry(area, baseline)
        return d

    @classmethod
    def all(cls, project) -> list:
        out = []
        for el in project.model.by_type("IfcAnnotation"):
            p = cached_pset(el, PSET)
            if p and p.get("RidgeKind") == KIND:
                out.append(cls(project, el))
        return out

    @classmethod
    def get(cls, project, guid):
        return cls(project, project.model.by_guid(guid))

    # --- properties

    @property
    def guid(self) -> str:
        return self.el.GlobalId

    @property
    def name(self) -> str:
        return self.el.Name or "Analysis"

    def rename(self, name: str) -> bool:
        name = (name or "").strip()
        if not name or name == self.el.Name:
            return False
        self.el.Name = name
        return True

    @property
    def params(self) -> dict:
        p = cached_pset(self.el, PSET) or {}
        return dict(DEFAULTS, **json.loads(p.get("Params") or "{}"))

    def set_params(self, prm: dict):
        self.project._set_pset(self.el, PSET, {"RidgeKind": KIND, "Params": json.dumps(prm)})

    def set_param(self, key, value):
        prm = self.params
        prm[key] = value
        self.set_params(prm)

    def remove(self):
        ifcopenshell.api.run("root.remove_product", self.project.model, product=self.el)

    # --- geometry: FootPrint (area) and Axis (baseline), 2D, local coordinates

    def set_geometry(self, area=None, baseline=None):
        m = self.project.model
        reps = []
        area = area if area is not None else self.area
        baseline = baseline if baseline is not None else self.baseline
        if area is not None:
            curves = []
            for poly in shapely.get_parts(area):
                for ring in [poly.exterior, *poly.interiors]:
                    xy = np.round(np.asarray(ring.coords)[:-1, :2], 3)
                    pl = m.createIfcCartesianPointList2D(xy.tolist())
                    idx = list(range(1, len(xy) + 1)) + [1]
                    curves.append(m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex(idx)], False))
            reps.append(
                m.createIfcShapeRepresentation(
                    self.project.context("FootPrint"),
                    "FootPrint",
                    "GeometricCurveSet",
                    [m.createIfcGeometricCurveSet(curves)],
                )
            )
        if baseline is not None:
            xy = np.round(np.asarray(baseline.coords)[:, :2], 3)
            pl = m.createIfcCartesianPointList2D(xy.tolist())
            reps.append(
                m.createIfcShapeRepresentation(
                    self.project.context("Axis"), "Axis", "Curve2D", [m.createIfcIndexedPolyCurve(pl, None, False)]
                )
            )
        from .tin import _set_rep  # the same replace-in-place as TIN inputs

        _set_rep(self.project, self.el, reps)

    def _reps(self):
        return list(self.el.Representation.Representations) if self.el.Representation else []

    @property
    def area(self):
        rings = []
        for rep in self._reps():
            if rep.RepresentationIdentifier == "FootPrint":
                for c in rep.Items[0].Elements:
                    rings.append(np.array(c.Points.CoordList, float)[:, :2])
        if not rings:
            return None
        out = None
        for p in sorted((shapely.Polygon(r).buffer(0) for r in rings), key=lambda q: -q.area):
            out = p if out is None else out.symmetric_difference(p)
        return out

    @property
    def drawn_baseline(self):
        for rep in self._reps():
            if rep.RepresentationIdentifier == "Axis":
                return shapely.LineString(np.array(rep.Items[0].Points.CoordList, float)[:, :2])
        return None

    @property
    def baseline(self):
        """The drawn baseline, else the area's long axis (shown so it can be replaced)."""
        return self.drawn_baseline or long_axis(self.area)


def long_axis(area):
    """The long center line of an area's minimum rotated rectangle: from the middle of one
    short side to the middle of the other."""
    if area is None or area.is_empty:
        return None
    r = np.asarray(shapely.minimum_rotated_rectangle(area).exterior.coords)[:4]
    if np.linalg.norm(r[1] - r[0]) < np.linalg.norm(r[2] - r[1]):  # r0-r1 is a short side
        return shapely.LineString([(r[0] + r[1]) / 2, (r[2] + r[3]) / 2])
    return shapely.LineString([(r[1] + r[2]) / 2, (r[3] + r[0]) / 2])


# ---------------------------------------------------------------------------- the surfaces


MAX_CELLS = 40_000_000  # an analysis grid's most cells (about 0.6 GB for its two surfaces)


@dataclass
class SurfacePair:
    """The refreshed terrain (zf) and the reference terrain (zr) on the DEM grid inside an
    area, as 2D arrays (NaN outside the area), cell centers x0 + i·dx, y0 + j·dy (local plan
    coordinates). Heights are TRUE elevations (the project's origin height added back), so
    bands read 1044–1045, not offsets from the origin (RDG check on Site C, 0.6.7)."""

    x0: float
    y0: float
    dx: float
    dy: float
    zf: np.ndarray
    zr: np.ndarray
    reference: str

    @classmethod
    def build(cls, project, sid, against, grid, area) -> SurfacePair:
        """Only tiles where the two terrains differ are read (elsewhere the change is zero)."""
        parts = compare.depths(project, sid, against, grid)
        pts = [(p, d) for p, d in parts.values()]
        if not pts:
            raise AnalysisError(f"No change against {compare.label(project, sid, against)}: nothing to analyze")
        P = np.vstack([p for p, _ in pts])
        D = np.concatenate([d for _, d in pts])
        inside = shapely.contains_xy(area, P[:, 0], P[:, 1])
        P, D = P[inside], D[inside]
        if not len(P):
            raise AnalysisError("The terrain doesn't change inside the analysis area")
        # the DEM's cell (Fen 261130: taking the smallest gap between the points' x's found 0.0001 ft
        # where two tiles' copies of one column differ in the last digit, international feet, and
        # asked for a 265 TiB grid); points off the lattice (an Exact mesh) average into its cells
        dx, dy = compare.cell_size(project, P)
        x0, y0 = float(P[:, 0].min()), float(P[:, 1].min())
        i = np.round((P[:, 0] - x0) / dx).astype(np.int64)
        j = np.round((P[:, 1] - y0) / dy).astype(np.int64)
        shape = (int(j.max()) + 1, int(i.max()) + 1)
        if shape[0] * shape[1] > MAX_CELLS:
            raise AnalysisError(
                f"The analysis area is too big to analyze at the DEM's {dx:.2g} ft cells "
                f"({shape[1]:,} × {shape[0]:,}): choose a smaller area"
            )
        oh = float(project.origin[2])
        n = np.zeros(shape)
        sf = np.zeros(shape)
        sr = np.zeros(shape)
        np.add.at(n, (j, i), 1.0)
        np.add.at(sf, (j, i), P[:, 2] + oh)
        np.add.at(sr, (j, i), P[:, 2] - D + oh)
        with np.errstate(invalid="ignore", divide="ignore"):
            zf = np.where(n > 0, sf / n, np.nan)
            zr = np.where(n > 0, sr / n, np.nan)
        return cls(x0, y0, dx, dy, zf, zr, compare.label(project, sid, against))

    @property
    def cell_area(self) -> float:
        return abs(self.dx * self.dy)

    def at(self, xy):
        """(zf, zr) at points: the cell they fall in (NaN outside the analyzed cells)."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        i = np.round((xy[:, 0] - self.x0) / self.dx).astype(int)
        j = np.round((xy[:, 1] - self.y0) / self.dy).astype(int)
        ok = (i >= 0) & (j >= 0) & (i < self.zf.shape[1]) & (j < self.zf.shape[0])
        zf = np.full(len(xy), np.nan)
        zr = np.full(len(xy), np.nan)
        zf[ok], zr[ok] = self.zf[j[ok], i[ok]], self.zr[j[ok], i[ok]]
        return zf, zr

    def cell_centres(self):
        jj, ii = np.nonzero(np.isfinite(self.zf))
        return np.column_stack([self.x0 + ii * self.dx, self.y0 + jj * self.dy]), jj, ii


# ---------------------------------------------------------------------------- bands


@dataclass
class ElevationBands:
    """Bands [low_k, low_k + step) covering the change, below an optional top."""

    edges: np.ndarray

    @classmethod
    def covering(cls, surfaces: SurfacePair, step: float, top: float | None = None) -> ElevationBands:
        ok = np.isfinite(surfaces.zf) & np.isfinite(surfaces.zr) & (np.abs(surfaces.zf - surfaces.zr) > 0)
        if not ok.any():
            raise AnalysisError("The terrain doesn't change inside the analysis area")
        z = np.concatenate([surfaces.zf[ok], surfaces.zr[ok]])  # only where something changes
        lo = np.floor(z.min() / step) * step
        hi = np.ceil(z.max() / step) * step
        if top is not None:
            hi = min(hi, np.ceil(top / step) * step if top > lo else lo + step)
        n = max(int(round((hi - lo) / step)), 1)
        edges = lo + np.arange(n + 1) * step
        if top is not None:
            edges = edges[edges <= top + 1e-9]
            if edges[-1] < top - 1e-9:
                edges = np.append(edges, top)
        return cls(edges)

    @property
    def low(self):
        return self.edges[:-1]

    @property
    def high(self):
        return self.edges[1:]

    def __len__(self):
        return len(self.edges) - 1

    def split(self, bottom, top):
        """(n points, n bands) thickness of each column [bottom, top] inside each band."""
        b = np.asarray(bottom, float)[:, None]
        t = np.asarray(top, float)[:, None]
        return np.clip(np.minimum(t, self.high[None]) - np.maximum(b, self.low[None]), 0.0, None)

    def label(self, k, fmt="{:g}") -> str:
        return f"{fmt.format(self.low[k])}–{fmt.format(self.high[k])}"


def cut_fill_thickness(bands: ElevationBands, zf, zr):
    """(cut, fill) thickness per point and band: cut where the ground was lowered (zf < zr)."""
    zf, zr = np.asarray(zf, float), np.asarray(zr, float)
    ok = np.isfinite(zf) & np.isfinite(zr)
    zf, zr = np.where(ok, zf, 0.0), np.where(ok, zr, 0.0)
    lower, upper = np.minimum(zf, zr), np.maximum(zf, zr)
    t = bands.split(lower, upper)
    is_cut = (zf < zr)[:, None]
    return np.where(is_cut, t, 0.0), np.where(~is_cut, t, 0.0)


# ---------------------------------------------------------------------------- results


@dataclass
class BandTable:
    """Cut and fill per band (project units³, both positive)."""

    bands: ElevationBands
    cut: np.ndarray
    fill: np.ndarray
    method: str

    @property
    def net(self):
        return self.fill - self.cut

    def totals(self):
        return float(self.cut.sum()), float(self.fill.sum()), float(self.net.sum())

    def rows(self, convert=lambda v: v):
        return [
            {
                "band": self.bands.label(k),
                "low": float(self.bands.low[k]),
                "high": float(self.bands.high[k]),
                "cut": convert(float(self.cut[k])),
                "fill": convert(float(self.fill[k])),
                "net": convert(float(self.net[k])),
            }
            for k in range(len(self.bands))
        ]


class GridMethod:
    """Exact prisms: each cell's column between the surfaces, split by band."""

    def __init__(self, surfaces: SurfacePair, bands: ElevationBands):
        self.s = surfaces
        self.bands = bands

    def run(self) -> BandTable:
        ok = np.isfinite(self.s.zf)
        cut, fill = cut_fill_thickness(self.bands, self.s.zf[ok], self.s.zr[ok])
        a = self.s.cell_area
        return BandTable(self.bands, cut.sum(axis=0) * a, fill.sum(axis=0) * a, "grid")

    def band_cells(self, k):
        """(xy of cells with cut in band k, xy with fill, cut thickness, fill thickness)."""
        xy, jj, ii = self.s.cell_centres()
        cut, fill = cut_fill_thickness(self.bands, self.s.zf[jj, ii], self.s.zr[jj, ii])
        c, f = cut[:, k] > 1e-9, fill[:, k] > 1e-9
        return xy[c], xy[f], cut[c, k], fill[f, k]


@dataclass
class Section:
    station: float  # distance along the baseline
    line: object  # shapely LineString (or Multi) across the area
    offsets: np.ndarray  # distance along the section of each sample
    zf: np.ndarray
    zr: np.ndarray
    cut_area: np.ndarray = field(default=None)  # per band
    fill_area: np.ndarray = field(default=None)


class SectionMethod:
    """Average end area: sections across the baseline every `interval`, clipped to the area."""

    def __init__(self, surfaces: SurfacePair, bands: ElevationBands, area, baseline, interval: float):
        if baseline is None or baseline.length <= 0:
            raise AnalysisError("The analysis needs a baseline (or an area to take its long axis from)")
        self.s = surfaces
        self.bands = bands
        self.area = area
        self.baseline = baseline
        self.interval = float(interval)
        if self.interval <= 0:
            raise AnalysisError("The section interval must be more than 0")
        self.sections: list[Section] = []

    def stations(self):
        L = self.baseline.length
        st = np.arange(0.0, L + 1e-9, self.interval)
        if L - st[-1] > 1e-6:
            st = np.append(st, L)
        return st

    def cut_sections(self):
        """Sections perpendicular to the baseline at each station, clipped to the area."""
        reach = 2.0 * float(np.hypot(*np.ptp(np.asarray(self.area.exterior.coords), axis=0)))
        step = min(abs(self.s.dx), abs(self.s.dy))
        out = []
        for st in self.stations():
            p = np.asarray(self.baseline.interpolate(st).coords[0])
            a = np.asarray(self.baseline.interpolate(max(st - 0.5, 0)).coords[0])
            b = np.asarray(self.baseline.interpolate(min(st + 0.5, self.baseline.length)).coords[0])
            t = (b - a) / max(np.linalg.norm(b - a), 1e-12)
            n = np.array([-t[1], t[0]])
            full = shapely.LineString([p - n * reach, p + n * reach])
            clip = full.intersection(self.area)
            offs, xy = [], []
            for seg in shapely.get_parts(clip):
                if seg.geom_type != "LineString" or seg.length <= 0:
                    continue
                d = np.arange(0.0, seg.length + 1e-9, step)
                pts = np.array([seg.interpolate(x).coords[0] for x in d])[:, :2]
                start = float(np.dot(pts[0] - (p - n * reach), n))
                offs.append(start + d - reach)
                xy.append(pts)
            if not xy:
                out.append(Section(float(st), clip, np.zeros(0), np.zeros(0), np.zeros(0)))
                continue
            xy = np.vstack(xy)
            zf, zr = self.s.at(xy)
            same = ~np.isfinite(zf)  # unchanged cells: no cut or fill there
            out.append(Section(float(st), clip, np.concatenate(offs), zf, np.where(same, np.nan, zr)))
        self.sections = out
        return out

    def run(self) -> BandTable:
        secs = self.sections or self.cut_sections()
        step = min(abs(self.s.dx), abs(self.s.dy))
        for sec in secs:
            if not len(sec.offsets):
                sec.cut_area = np.zeros(len(self.bands))
                sec.fill_area = np.zeros(len(self.bands))
                continue
            cut, fill = cut_fill_thickness(self.bands, sec.zf, sec.zr)
            sec.cut_area, sec.fill_area = cut.sum(axis=0) * step, fill.sum(axis=0) * step
        cut = np.zeros(len(self.bands))
        fill = np.zeros(len(self.bands))
        for a, b in zip(secs[:-1], secs[1:]):
            gap = b.station - a.station
            cut += (a.cut_area + b.cut_area) / 2 * gap
            fill += (a.fill_area + b.fill_area) / 2 * gap
        return BandTable(self.bands, cut, fill, "sections")


@dataclass
class GroundGrid:
    """The refreshed terrain on a regular grid over the WHOLE analysis area (true elevations,
    NaN outside it): what the report's plans draw their contours from. (SurfacePair holds only
    the tiles that changed, so its contours would stop at tile edges.)"""

    x: np.ndarray  # (ni,) local plan coordinates of the columns
    y: np.ndarray  # (nj,)
    z: np.ndarray  # (nj, ni) the refreshed (ending) terrain
    zr: np.ndarray | None = None  # the terrain it is compared against, on the same grid

    MOST = 240  # cells along the longer side: plenty for a page-sized plan

    @classmethod
    def sample(cls, project, sid, area, cell: float, surfaces=None) -> GroundGrid:
        """surfaces (the SurfacePair) gives the change at each point, so the reference terrain is
        the ending terrain less that change: identical wherever nothing was graded."""
        from .sampling import GradeSampler

        minx, miny, maxx, maxy = area.bounds
        step = max(float(cell), max(maxx - minx, maxy - miny) / cls.MOST)
        x = np.arange(minx, maxx + step, step)
        y = np.arange(miny, maxy + step, step)
        X, Y = np.meshgrid(x, y)
        z = np.asarray(GradeSampler(project, sid).sample(np.column_stack([X.ravel(), Y.ravel()])), float)
        z = z.reshape(X.shape) + float(project.origin[2])
        near = shapely.contains_xy(area.buffer(step), X, Y)
        z = np.where(near, z, np.nan)
        zr = None
        if surfaces is not None:
            sf, sr = surfaces.at(np.column_stack([X.ravel(), Y.ravel()]))
            change = np.where(np.isfinite(sf) & np.isfinite(sr), sf - sr, 0.0).reshape(X.shape)
            zr = z - change
        return cls(x, y, z, zr)

    def contours(self, interval: float, area=None, reference=False) -> dict:
        """{level: lines} at every multiple of interval, joined into long lines and cut to area:
        of the ending terrain, or (reference=True) of the terrain it is compared against."""
        from .terrain import contour_segments

        z = self.zr if reference else self.z
        if z is None:
            return {}
        nj, ni = z.shape
        if nj < 2 or ni < 2 or interval <= 0:
            return {}
        k = np.arange(nj * ni).reshape(nj, ni)
        a, b, c, d = k[:-1, :-1].ravel(), k[:-1, 1:].ravel(), k[1:, 1:].ravel(), k[1:, :-1].ravel()
        tris = np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
        X, Y = np.meshgrid(self.x, self.y)
        pts = np.column_stack([X.ravel(), Y.ravel(), z.ravel()])
        tris = tris[np.isfinite(pts[tris][:, :, 2]).all(axis=1)]
        segs, levels = contour_segments(pts, tris, interval)
        step = float(self.x[1] - self.x[0])
        out = {}
        for level in np.unique(np.round(levels, 6)):
            s = segs[np.isclose(levels, level)][:, :, :2]
            lines = shapely.line_merge(shapely.multilinestrings(shapely.linestrings(s)))
            lines = shapely.simplify(lines, step * 0.25)
            if area is not None:
                lines = shapely.intersection(lines, area)
            if not shapely.is_empty(lines):
                out[float(level)] = lines
        return out


@dataclass
class AnalysisResult:
    definition: AnalysisDefinition
    surfaces: SurfacePair
    bands: ElevationBands
    grid: BandTable
    sections: BandTable
    section_list: list
    baseline: object
    grid_method: GridMethod
    ground: GroundGrid | None = None  # for the report's contours

    def convert(self, project):
        """(function project units³ -> display units, unit name)."""
        return volume_units(project)

    def lines(self, project, limit=None) -> list[str]:
        """Plain-words summary for the panel."""
        conv, unit = self.convert(project)
        c, f, n = (conv(v) for v in self.sections.totals())
        gc, gf, gn = (conv(v) for v in self.grid.totals())
        out = [
            f"Against {self.surfaces.reference}, {len(self.bands)} bands, {len(self.section_list)} sections",
            f"Sections: cut {c:,.1f}, fill {f:,.1f}, net {n:+,.1f} {unit}",
            f"Grid check: cut {gc:,.1f}, fill {gf:,.1f}, net {gn:+,.1f} {unit}",
        ]
        rows = [r for r in self.sections.rows(conv) if r["cut"] or r["fill"]]
        for r in rows[:limit] if limit else rows:
            out.append(f"{r['band']}: cut {r['cut']:,.1f}, fill {r['fill']:,.1f}, net {r['net']:+,.1f}")
        if limit and len(rows) > limit:
            out.append(f"… {len(rows) - limit} more bands in the report")
        return out


def volume_units(project):
    """(function project units³ -> display units, unit name): m³, or cubic yards."""
    if project.length_unit.is_metric:
        return (lambda v: v * project.length_unit.metres**3), "m³"
    from .earthworks import cubic_yards

    return (lambda v: cubic_yards(v, project)), "yd³"


def cell_intervals(res: AnalysisResult):
    """(stations of the sections, each grid cell's section interval (index into stations[:-1])) in
    the order of res.surfaces.cell_centres(): a cell's place along the baseline, between which two
    sections (0.19.2, Fen 261201: the cut and fill of each interval as solids)."""
    xy, _jj, _ii = res.surfaces.cell_centres()
    st = np.array([s.station for s in res.section_list], float)
    if len(st) < 2:
        return st, np.zeros(len(xy), np.int64)
    along = shapely.line_locate_point(res.baseline, shapely.points(xy))
    k = np.clip(np.searchsorted(st, along, side="right") - 1, 0, len(st) - 2)
    return st, k


def map_view(res: AnalysisResult, project) -> dict:
    """What the map shows of a run (0.18.7, Fen 261201: "without opening the preview report ...
    see the cut and fill by elevation"): the ending terrain's contours at the band edges, drawn
    thick, and each band's net (with its cut and fill) written where that band's cut and fill lie.
    {"contours": [(elevation, lines)], "labels": [(point, text, band, net, cut, fill, unit)]};
    volumes from the sections (the report's own numbers)."""
    conv, unit = res.convert(project)
    area = res.definition.area
    step = float(res.definition.params["band"])
    contours = []
    if res.ground is not None:
        for level, lines in sorted(res.ground.contours(step, area).items()):
            if res.bands.edges[0] - 1e-6 <= level <= res.bands.edges[-1] + 1e-6:
                contours.append((level, lines))
    labels = []
    rows = res.sections.rows(conv)
    hx, hy = abs(res.surfaces.dx) / 2, abs(res.surfaces.dy) / 2
    for k in range(len(res.bands)):
        c, f, _tc, _tf = res.grid_method.band_cells(k)
        xy = np.vstack([c, f]) if len(c) and len(f) else (c if len(c) else f)
        r = rows[k]
        if not len(xy) or not (r["cut"] or r["fill"]):
            continue
        where = None
        g = res.ground
        if g is not None:  # between its two contours: where the ending terrain is in the band
            X, Y = np.meshgrid(g.x, g.y)
            inside = (g.z >= res.bands.low[k]) & (g.z < res.bands.high[k])
            if inside.any():
                st = float(g.x[1] - g.x[0]) / 2 if len(g.x) > 1 else hx
                pts = np.column_stack([X[inside], Y[inside]])
                boxes = shapely.box(pts[:, 0] - st, pts[:, 1] - st, pts[:, 0] + st, pts[:, 1] + st)
                region = shapely.union_all(boxes, grid_size=st / 50)
                if area is not None:
                    region = shapely.intersection(region, area)
                polys = [q for q in shapely.get_parts(region) if q.geom_type == "Polygon"]
                if polys:
                    where = shapely.ops.polylabel(max(polys, key=lambda q: q.area), tolerance=st)
        if where is None:  # (the band lies only in the volume: where its cut and fill are)
            boxes = shapely.box(xy[:, 0] - hx, xy[:, 1] - hy, xy[:, 0] + hx, xy[:, 1] + hy)
            cells = shapely.union_all(boxes, grid_size=min(hx, hy) / 50)
            parts = [q for q in shapely.get_parts(cells) if q.geom_type == "Polygon"]
            if not parts:
                continue
            where = max(parts, key=lambda q: q.area).point_on_surface()
        text = f"{res.bands.label(k)}: net {r['net']:+,.1f} {unit}"
        labels.append((where, text, res.bands.label(k), r["net"], r["cut"], r["fill"], unit))
    return {"contours": contours, "labels": labels}


def run(project, sid, definition: AnalysisDefinition, grid, against=None) -> AnalysisResult:
    """Run an analysis on the active state's refreshed terrain."""
    area = definition.area
    if area is None or area.is_empty:
        raise AnalysisError("Draw the analysis area first")
    prm = definition.params
    if prm["band"] <= 0:
        raise AnalysisError("The elevation band must be more than 0")
    surfaces = SurfacePair.build(project, sid, against, grid, area)
    bands = ElevationBands.covering(surfaces, float(prm["band"]), float(prm["top"]) if prm["use_top"] else None)
    gm = GridMethod(surfaces, bands)
    baseline = definition.baseline
    sm = SectionMethod(surfaces, bands, area, baseline, prm["interval"])
    ground = GroundGrid.sample(project, sid, area, min(abs(surfaces.dx), abs(surfaces.dy)), surfaces)
    return AnalysisResult(definition, surfaces, bands, gm.run(), sm.run(), sm.sections, baseline, gm, ground)


__all__ = [
    "AnalysisDefinition",
    "AnalysisError",
    "AnalysisResult",
    "BandTable",
    "ElevationBands",
    "GridMethod",
    "GroundGrid",
    "SectionMethod",
    "map_view",
    "SurfacePair",
    "run",
]


def _register_kind():
    from . import kinds

    @kinds.register
    class TerrainAnalysis(kinds.ElementKind):
        """The definition of a terrain analysis (area, baseline, settings)."""

        key = KIND
        label = "Terrain analysis"
        ifc_class = "IfcAnnotation"
        pset = PSET
        carries_forward = False


_register_kind()
