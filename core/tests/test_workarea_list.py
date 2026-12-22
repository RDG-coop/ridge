"""Work areas as a list (0.44, Fen 261210: "make them a list, where you can save multiple work areas, using our
standard list features. Obviously only one would be on at a time")."""

import shapely
from conftest import EPSG, ORIGIN

from ridge_core import panel, workarea
from ridge_core.project import RidgeProject


def test_several_work_areas_one_used_at_a_time_and_a_043_file_read():
    p = RidgeProject.create("Areas", EPSG, *ORIGIN)
    # a 0.43 file's one work area: the first of the list, used
    p.set_pset(p.ifc_project, workarea.PSET, {workarea.KEY: shapely.to_wkt(shapely.box(0, 0, 100, 100))})
    assert [a["name"] for a in workarea.areas(p)] == ["Work area"] and workarea.outline(p).area == 10000.0
    b = workarea.add(p, shapely.box(0, 0, 50, 50), "Pickleball")
    assert workarea.active_id(p) == b and workarea.outline(p).area == 2500.0
    items = panel.work_area_items(p)
    assert [(it.name, it.on) for it in items] == [("Work area", False), ("Pickleball", True)]
    assert items[1].info.endswith("acres")
    workarea.use(p, workarea.LEGACY_ID)
    assert workarea.outline(p).area == 10000.0 and [it.on for it in panel.work_area_items(p)] == [True, False]
    assert workarea.rename(p, workarea.LEGACY_ID, "Whole site")
    assert workarea.KEY not in {k for k, v in (workarea._props(p)).items() if v}  # kept the new way from then on
    assert [a["name"] for a in workarea.areas(p)] == ["Whole site", "Pickleball"]
    assert workarea.remove(p, workarea.LEGACY_ID)
    assert workarea.outline(p) is None and workarea.said(p, True).startswith("No work area chosen")
    workarea.use(p, b)
    assert "Pickleball" in workarea.said(p, True)
    workarea.use(p, "")
    assert workarea.outline(p) is None


def test_a_work_area_from_the_property_boundary():
    """Fen 261210: "An option under work area should be to make the work area from the property boundary"."""
    import pytest

    p = RidgeProject.create("Areas", EPSG, *ORIGIN)
    with pytest.raises(ValueError, match="No property boundary"):
        workarea.property_outline(p)


def test_a_work_area_in_convex_pieces_for_the_cut():
    """Fen 261210: "work area also messes up the geometry of the sides. The side should be a clean cut with soils
    just like the sections": the section's cut works on convex blocks; an L-shaped work area (and one with a hole)
    is given to it as convex pieces that tile it exactly, each edge marked as on the outline or between pieces."""
    import numpy as np

    ell = shapely.Polygon([(0, 0), (100, 0), (100, 40), (40, 40), (40, 100), (0, 100)])
    pieces = workarea.convex_pieces(ell)
    assert 2 <= len(pieces) <= 4
    polys = [shapely.Polygon(r) for r, _f in pieces]
    assert sum(p.area for p in polys) == pytest_approx(ell.area)
    assert shapely.union_all(polys).symmetric_difference(ell).area < 1e-6
    for ring, flags in pieces:
        n = len(ring)
        cross = [(ring[(i + 1) % n][0] - ring[i][0]) * (ring[(i + 2) % n][1] - ring[(i + 1) % n][1])
                 - (ring[(i + 1) % n][1] - ring[i][1]) * (ring[(i + 2) % n][0] - ring[(i + 1) % n][0])
                 for i in range(n)]  # fmt: skip
        assert min(cross) >= -1e-9  # convex, anticlockwise
        for i, on in enumerate(flags):
            mid = (np.asarray(ring[i]) + np.asarray(ring[(i + 1) % n])) / 2.0
            assert on == (ell.exterior.distance(shapely.Point(mid)) < 1e-6)
    holed = shapely.box(0, 0, 100, 100).difference(shapely.box(40, 40, 60, 60))
    pieces = workarea.convex_pieces(holed)
    assert shapely.union_all([shapely.Polygon(r) for r, _f in pieces]).symmetric_difference(holed).area < 1e-6


def pytest_approx(v):
    import pytest

    return pytest.approx(v, rel=1e-9)
