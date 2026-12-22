"""0.92.0: a finer band of natural ground beside the design (Fen 261217: "lets build in a finer band of natural ground
beside the design")."""

import numpy as np
import pytest
import shapely
from sitecoords import E, N
from test_zones import DATA, HOUSE, _zoned

from ridge_core import finish, pads, regrade, states, terrain
from ridge_core import terrain_display as td
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler

pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")


def _dem_at(p, xy):
    from ridge_core.survey import SurveyGrid

    g = SurveyGrid(p)
    from ridge_core.sampling import TinSampler

    keep = []
    for el in terrain.surfaces(p, "EXISTING"):
        if terrain.tile_key(el) is None:
            continue
        keep.append(el)
    zs = np.full(len(xy), np.nan)
    from ridge_core.survey import block_tin, full_grid
    from ridge_core.pset_cache import cached_pset

    for el in keep:
        q = cached_pset(el, "Ridge_Terrain")
        zb = g.reader.read(q["BlockCol"], q["BlockRow"], q["BlockCols"], q["BlockRows"])
        v, tr = full_grid(zb)
        tin = block_tin(zb, v, tr, q["BlockCol"], q["BlockRow"], p.local_gt(g.gt), p.local_origin)
        z = TinSampler(tin).sample(xy)
        zs = np.where(np.isfinite(z), z, zs)
    return zs


def test_the_band_beside_the_design_is_held_to_the_graded_tolerance(tmp_path):
    oe, on, oh = E(810), N(710), 950.0
    pad = shapely.box(HOUSE[0] - oe + 20, HOUSE[1] - on + 20, HOUSE[0] - oe + 60, HOUSE[1] - on + 50)
    out = {}
    for width in (0.0, 15.0):
        (tmp_path / str(width)).mkdir()
        p, _ = _zoned(tmp_path / str(width))
        td.set_precision(p, "exact", "project", "mesh", "quality")
        td.set_precision(p, "exact", "project", "tolerance", 0.5)
        td.set_graded_ground(p, "once")
        td.set_graded_tolerance(p, 0.05)
        td.set_graded_band(p, width)
        z0 = float(np.nanmedian(GradeSampler(p, states.BASE).sample(np.asarray(pad.exterior.coords)[:, :2])))
        pads.add_pad(p, pad, z0 - 1.5, name="Shed")  # (a shallow cut: natural ground close beside it)
        refresh(p)
        rep = regrade.last_finish(p, states.BASE)
        assert rep is not None and not rep["left"], rep
        # the natural ground 3 to 12 ft beyond what the pad shaped
        g = GradeSampler(p, states.BASE)
        x0, y0, x1, y1 = pad.buffer(40).bounds
        gx, gy = np.meshgrid(np.arange(x0, x1, 1.0), np.arange(y0, y1, 1.0))
        xy = np.column_stack([gx.ravel(), gy.ravel()])
        z, dem = np.asarray(g.sample(xy), float), _dem_at(p, xy)
        ok = np.isfinite(z) & np.isfinite(dem)
        out[width] = (z[ok], dem[ok], xy[ok], rep, sum(len(terrain.read_surface(e).triangles)
                                                     for e in terrain.surfaces(p, "NEW")))  # fmt: skip
    z0, d0, xy0, rep0, n0 = out[0.0]
    z1, d1, xy1, rep1, n1 = out[15.0]
    assert rep1.get("band_points", 0) > 0 and "band_points" not in rep0
    # off the DEM, where the ground is natural beside the pad (within the ground's tolerance of it both times): closer
    # with the band
    assert np.allclose(xy0, xy1)
    err0, err1 = np.abs(z0 - d0), np.abs(z1 - d1)
    natural = (err0 < 0.75) & (err1 < 0.75)
    assert natural.sum() > 100
    assert err1[natural].mean() < err0[natural].mean(), (err0[natural].mean(), err1[natural].mean())
    assert n1 > n0  # (more triangles: the band's)
