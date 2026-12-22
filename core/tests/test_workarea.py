"""The work area (0.43, Fen 261209): an outline kept with the project, display only."""

import numpy as np
import pytest
import shapely
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import workarea


def test_the_work_area_kept_with_the_project_and_checked(proj):  # noqa: F811
    p = proj
    assert workarea.outline(p) is None and "No work area" in workarea.said(p, True)
    assert workarea.inside(p, [(0, 0), (1e6, 0)]).all()  # (none: everything)
    workarea.set_outline(p, shapely.box(-50, -50, 50, 50))
    g = workarea.outline(p)
    assert g.area == pytest.approx(10000.0)
    assert workarea.inside(p, [(0, 0), (60, 0), (50, 0)]).tolist() == [True, False, True]
    assert "acres" in workarea.said(p, True) or "ha" in workarea.said(p, True)
    assert "off: everything is drawn" in workarea.said(p, False)
    # a closed line (a property line drawn as a line) gives its inside
    ring = shapely.LineString([(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)])
    assert workarea.checked(ring).area == pytest.approx(100.0)
    with pytest.raises(ValueError, match="closed shape"):
        workarea.checked(shapely.LineString([(0, 0), (10, 0)]))
    with pytest.raises(ValueError):
        workarea.checked(None)
    # triangles for Blender's fill, holes kept
    holed = shapely.box(0, 0, 10, 10).difference(shapely.box(4, 4, 6, 6))
    v, t = workarea.triangles(holed)
    tri_area = sum(shapely.Polygon(v[f]).area for f in t)
    assert tri_area == pytest.approx(96.0)
    assert len(workarea.rings(holed)) == 2
    workarea.clear(p)
    assert workarea.outline(p) is None


def test_triangles_without_shapelys_own(proj, monkeypatch):  # noqa: F811
    """Bonsai's shapely (before 2.1) has no constrained triangulation: the TINs' own is used."""
    monkeypatch.delattr(shapely, "constrained_delaunay_triangles")
    holed = shapely.box(0, 0, 10, 10).difference(shapely.box(4, 4, 6, 6))
    v, t = workarea.triangles(holed)
    assert sum(shapely.Polygon(v[f]).area for f in t) == pytest.approx(96.0)
    assert np.isfinite(v).all()


def test_a_work_area_that_misses_the_terrain_is_said(proj):  # noqa: F811
    """0.52 (Site A' stress, Fen 261212): a work area wholly outside the model's terrain drew nothing, and
    the panel said "drawn only inside it" as if all were well."""
    import shapely

    from ridge_core import workarea

    workarea.add(proj, shapely.box(5000, 5000, 5100, 5100), "Far away")
    ground = shapely.box(-200, -200, 200, 200)
    assert "drawn only inside it" in workarea.said(proj, True)  # (the app cannot say where the terrain is)
    said = workarea.said(proj, True, ground)
    assert "outside the model's terrain" in said and "Far away" in said
    assert "off: everything is drawn" in workarea.said(proj, False, ground)
    workarea.add(proj, shapely.box(-50, -50, 50, 50), "Here")
    assert "drawn only inside it" in workarea.said(proj, True, ground)
