"""Terrain Mode (Draft / Exact) and Terrain Precision (Fen's request, 0.9.0)."""

import numpy as np
import pytest
import shapely
from test_grading import _session, proj  # noqa: F401 (the fixture)

from ridge_core import grading, panel, regrade, states, terrain, zones
from ridge_core import terrain_display as td
from ridge_core.refresh import refresh


@pytest.fixture(autouse=True)
def _cache(tmp_path, monkeypatch):
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))


def test_precision_defaults_and_exact_is_the_zones(proj):  # noqa: F811
    assert td.terrain_mode(proj) == "exact"
    prec = td.precision(proj)
    assert set(prec) == {"draft", "exact"} and set(prec["draft"]) == set(td.ZONES)
    assert prec["exact"]["project"]["tolerance"] == zones.get(proj)["tolerances"]["project"]
    assert prec["draft"]["project"]["tolerance"] > prec["exact"]["project"]["tolerance"]
    assert td.ZONE_LABELS["background"] == "Surroundings"
    # a Draft setting is stored at once; an Exact tolerance waits for a rebuild (and is the zones')
    assert not td.set_precision(proj, "draft", "project", "tolerance", 4.0)
    assert td.precision(proj)["draft"]["project"]["tolerance"] == 4.0
    # 0.79.0 (Fen 261216: "if Draft mode only applies to the project area, maybe it just needs that one settings"):
    # the property and the surroundings have one setting each, Exact's, the same in both modes
    assert td.set_precision(proj, "draft", "property", "tolerance", 1.25)
    assert td.precision(proj)["draft"]["property"] == td.precision(proj)["exact"]["property"]
    assert td.set_precision(proj, "exact", "property", "tolerance", 1.5)
    assert zones.get(proj)["tolerances"]["property"] == 1.5
    assert td.set_precision(proj, "exact", "property", "buffer", 20.0) and zones.get(proj)["buffer"] == 20.0
    assert not td.set_precision(proj, "exact", "background", "mesh", "triangles")  # (stored the same as Grid)
    assert td.precision(proj)["exact"]["background"]["mesh"] == "triangles"
    with pytest.raises(ValueError):
        td.set_precision(proj, "draft", "project", "tolerance", 0.0)
    # units on every field
    labels = [panel.field_label(f, "ft") for z in td.ZONES for f in panel.precision_fields(z)]
    assert "Tolerance (ft)" in labels and "Buffer around property line (ft)" in labels


def test_draft_grades_marked_and_exact_rebuilds(proj):  # noqa: F811
    s = _session(proj)
    grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    refresh(proj)
    assert regrade.draft_tiles(proj) == 0 and not s.export_warning()
    s.precision.set_terrain_mode("draft")
    assert s.precision.terrain_mode() == "draft" and s.ifc_dirty
    refresh(proj)
    n = regrade.draft_tiles(proj)
    assert n > 0 and "Draft" in s.export_warning() and s.precision.draft_note()
    view = terrain.terrain_view(proj, states.BASE)
    z_draft = {k: terrain.read_surface(e).points.copy() for k, e in view.items() if terrain.status_of(e) == "NEW"}
    assert z_draft
    s.precision.set_terrain_mode("exact")
    assert "Draft" in s.precision.draft_note()  # tiles still Draft until a Refresh
    refresh(proj)
    assert regrade.draft_tiles(proj) == 0 and not s.precision.draft_note() and not s.export_warning()
    # the base is the same either way (only the rails' precision differs)
    pts = terrain.read_surface(terrain.terrain_view(proj, states.BASE)[next(iter(z_draft))]).points
    inside = shapely.contains_xy(shapely.box(-19, -19, 19, 19), pts[:, 0], pts[:, 1])
    assert np.allclose(pts[inside, 2], 6.0, atol=1e-6)


def test_presets_on_this_computer(proj):  # noqa: F811
    s = _session(proj)
    s.precision.set_terrain_precision("draft", "background", "tolerance", 9.0)
    s.precision.save_preset("Light")
    assert s.precision.preset_names() == ["Light"]
    s.precision.set_terrain_precision("draft", "background", "tolerance", 3.0)
    s.precision.set_terrain_precision("exact", "project", "tolerance", 0.5)
    assert s.precision.apply_preset("Light")  # an Exact tolerance differs: the terrain must be rebuilt
    p = s.precision.terrain_precision()
    assert p["draft"]["background"]["tolerance"] == 9.0 and p["exact"]["project"]["tolerance"] == 0.25
    td.delete_preset("Light")
    assert s.precision.preset_names() == []
