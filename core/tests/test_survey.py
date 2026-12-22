"""Large-DEM pipeline on the real site DEM. Skipped unless RIDGE_SITE_DATA is set."""

import glob
import os
import shutil

import numpy as np
import pytest
import shapely

from ridge_core import pads, states, survey, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.units import US_SURVEY_FOOT
from sitecoords import E, N  # (the test site, by distance from its corner)

DATA = os.environ.get("RIDGE_SITE_DATA")
pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")
TOL = 0.25
AREA = (E(518), N(413), E(1095), N(1012))  # house area + 150 ft
PAD = (E(540), N(725), E(610), N(775))


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("survey")
    dem = d / "dem.tif"
    shutil.copyfile(glob.glob(os.path.join(DATA, "*.tif"))[0], dem)
    cx, cy = (AREA[0] + AREA[2]) / 2, (AREA[1] + AREA[3]) / 2
    p = RidgeProject.create(
        "Survey test", 6590, round(cx, -1), round(cy, -1), 950.0, tile_size=100.0, unit=US_SURVEY_FOOT
    )
    p.path = d / "site.ifc"  # so the DEM reference can be relative
    stats = survey.build_existing(p, dem, AREA, 100.0, TOL, log=lambda *a: None)
    p.save(d / "site.ifc")
    return p, dem, stats


def _interp_error(tin, reader, block):
    """Max |TIN - DEM| over every DEM cell centre in the tile's block."""
    import matplotlib.tri as mtri

    c0, r0, nc, nr = block
    z = reader.read(c0, r0, nc, nr)
    tri = mtri.Triangulation(tin.points[:, 0], tin.points[:, 1], tin.triangles)
    f = mtri.LinearTriInterpolator(tri, tin.points[:, 2])
    full = survey.SurveyGrid  # noqa
    return f, z


def test_compression_and_reference(built):
    p, dem, stats = built
    full_tris = 2 * stats["cells"]
    print(
        f"\n  {stats['tiles']} tiles, {stats['triangles']:,} triangles vs ~{full_tris:,} full "
        f"({100 * stats['triangles'] / full_tris:.1f}%)"
    )
    assert stats["triangles"] < 0.25 * full_tris
    ref = survey.reference(p)
    assert ref["RelativePath"] == "dem.tif" and ref["Tolerance"] == TOL
    assert survey.locate_dem(p) is not None


def test_every_dem_cell_within_tolerance(built):
    import matplotlib.tri as mtri

    p, dem, _ = built
    reader = survey.DemReader(dem)
    x0, dx, _, y0, _, dy = p.local_gt(reader.geotransform)  # local cells (0.11.1: the map scale)
    oe, on, oh = p.local_origin
    worst = 0.0
    for el in terrain.surfaces(p, "EXISTING"):
        t = terrain.read_surface(el)
        b = terrain.ifcopenshell.util.element.get_pset(el, "Ridge_Terrain")
        z = reader.read(b["BlockCol"], b["BlockRow"], b["BlockCols"], b["BlockRows"])
        cols, rows = np.meshgrid(np.arange(z.shape[1]), np.arange(z.shape[0]))
        x = np.round(x0 + (b["BlockCol"] + cols + 0.5) * dx - oe, 3)  # same rounding as stored coordinates
        y = np.round(y0 + (b["BlockRow"] + rows + 0.5) * dy - on, 3)
        f = mtri.LinearTriInterpolator(
            mtri.Triangulation(t.points[:, 0], t.points[:, 1], t.triangles), t.points[:, 2]
        )
        zi = np.asarray(f(x, y).filled(np.nan)) + oh
        err = np.nanmax(np.abs(zi - z))
        assert np.isfinite(zi).all(), "tile does not cover its block"
        worst = max(worst, err)
    print(f"\n  worst deviation from DEM over every cell: {worst:.4f} ft (tolerance {TOL})")
    assert worst <= TOL + 1e-4


def test_tiles_are_watertight(built):
    """Along every shared tile edge, every DEM grid point is a vertex of both tiles."""
    p, _, _ = built
    els = {terrain.tile_key(e): e for e in terrain.surfaces(p, "EXISTING")}
    meta = {k: terrain.ifcopenshell.util.element.get_pset(e, "Ridge_Terrain") for k, e in els.items()}
    grid = {}
    for k, e in els.items():  # vertices as integer DEM (col, row)
        t, b = terrain.read_surface(e), meta[k]
        ref = survey.reference(p)
        x0, dx, _, y0, _, dy = p.local_gt(__import__("json").loads(ref["GeoTransform"]))
        oe, on, _ = p.local_origin
        c = np.round((t.points[:, 0] + oe - x0) / dx - 0.5).astype(int)
        r = np.round((t.points[:, 1] + on - y0) / dy - 0.5).astype(int)
        grid[k] = set(zip(c.tolist(), r.tolist()))
    checked = 0
    for (i, j), b in meta.items():
        right, below = (i + 1, j), (i, j - 1)  # tile j decreases downward (rows increase)
        if right in meta:
            col = b["BlockCol"] + b["BlockCols"] - 1
            rows = range(b["BlockRow"], b["BlockRow"] + b["BlockRows"])
            edge = {(col, r) for r in rows}
            assert edge <= grid[(i, j)] and edge <= grid[right]
            checked += 1
        if below in meta:
            row = b["BlockRow"] + b["BlockRows"] - 1
            cols = range(b["BlockCol"], b["BlockCol"] + b["BlockCols"])
            edge = {(c, row) for c in cols}
            assert edge <= grid[(i, j)] and edge <= grid[below]
            checked += 1
    assert checked > 20


def test_proposed_tiles_are_full_resolution_and_seamless(built):
    p, _, _ = built
    oe, on, oh = p.origin
    pad = pads.add_pad(p, shapely.box(PAD[0] - oe, PAD[1] - on, PAD[2] - oe, PAD[3] - on), 958.9 - oh)
    refresh(p)
    view = terrain.terrain_view(p, states.BASE)
    new = {k: e for k, e in view.items() if e in terrain.surfaces(p, "NEW")}
    assert new
    for key, el in new.items():
        t = terrain.read_surface(el)
        b = terrain.ifcopenshell.util.element.get_pset(
            next(e for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e) == key), "Ridge_Terrain"
        )
        assert len(t.points) == b["BlockCols"] * b["BlockRows"]  # full DEM resolution
        # every vertex on edges shared with an unchanged neighbour exists in that neighbour
        for nb in ((key[0] + 1, key[1]), (key[0] - 1, key[1]), (key[0], key[1] + 1), (key[0], key[1] - 1)):
            if nb in view and nb not in new:
                n = terrain.read_surface(view[nb])
                a = {tuple(v) for v in np.round(t.points[:, :2], 6)}
                bset = {tuple(v): z for v, z in zip(map(tuple, np.round(n.points[:, :2], 6)), n.points[:, 2])}
                shared = a & set(bset)
                assert shared
                za = {tuple(v): z for v, z in zip(map(tuple, np.round(t.points[:, :2], 6)), t.points[:, 2])}
                assert all(abs(za[v] - bset[v]) < 1e-6 for v in shared)  # same heights on the seam
    from ridge_core.sampling import GradeSampler

    mid = ((PAD[0] + PAD[2]) / 2 - oe, (PAD[1] + PAD[3]) / 2 - on)
    assert GradeSampler(p).sample([mid])[0] + oh == pytest.approx(958.9)


def test_missing_or_changed_dem_falls_back(built, tmp_path):
    p, dem, _ = built
    moved = dem.with_suffix(".bak")
    dem.rename(moved)
    try:
        assert survey.locate_dem(p) is None
        g = survey.SurveyGrid(p)
        assert not g.available
        el = terrain.surfaces(p, "EXISTING")[0]
        assert len(g.full_res_tile(el).points) == len(terrain.read_surface(el).points)  # IFC tile
    finally:
        moved.rename(dem)


class _FlippedDelatin:
    """Simulates a pydelatin build that counts rows from the top instead of the bottom."""

    def __init__(self, arr, max_error):
        from pydelatin import Delatin

        t = Delatin(arr, max_error=max_error)
        v = np.array(t.vertices, dtype=float)
        v[:, 1] = arr.shape[0] - 1 - v[:, 1]
        self.vertices, self.triangles = v, t.triangles


class _BrokenDelatin:
    def __init__(self, arr, max_error):
        self.vertices = np.array([[0, 0, -1e6], [1, 0, -1e6], [0, 1, -1e6]], float)
        self.triangles = np.array([[0, 1, 2]])


def test_orientation_is_detected_automatically(monkeypatch):
    import rasterio

    with rasterio.open(glob.glob(os.path.join(DATA, "*.tif"))[0]) as dem:
        # a 70 x 88 cell block: at this place on RDG's DEM, in the middle of a smaller one (the sample site)
        r0, c0 = (2400, 2300) if dem.height >= 2470 and dem.width >= 2388 else (dem.height // 2, dem.width // 2)
        z = dem.read(1, window=((r0, r0 + 70), (c0, c0 + 88))).astype(float)
    v1, t1, m1 = survey.simplify_block(z, TOL)
    monkeypatch.setattr(survey, "_delatin", lambda: _FlippedDelatin)
    v2, t2, m2 = survey.simplify_block(z, TOL)
    assert m1 == m2 == "delatin" and survey.tin_max_error(v2, t2, z) <= TOL


def test_stops_early_when_simplification_fails_everywhere(monkeypatch, tmp_path):
    monkeypatch.setattr(survey, "_delatin", lambda: _BrokenDelatin)
    p = RidgeProject.create("x", 6590, E(810), N(710), 950.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "x.ifc"
    dem = glob.glob(os.path.join(DATA, "*.tif"))[0]
    with pytest.raises(RuntimeError, match="failing on every tile"):
        survey.build_existing(p, dem, AREA, 100.0, TOL, log=lambda *a: None)
