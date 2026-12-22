import time

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.validate
import numpy as np
import shapely
from conftest import EPSG, ORIGIN

from ridge_core.project import Chunk, RidgeProject
from ridge_core.terrain import HOLE, NORMAL, dem_to_tin, proposed_pad, read_surface, surfaces, write_surface
from ridge_core.units import INTERNATIONAL_FOOT, US_SURVEY_FOOT
from sitecoords import E, N  # (the test site, by distance from its corner)


def _validate(path):
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(str(path), logger, express_rules=True)
    return [s for s in logger.statements if s.get("level", "").lower() == "error"]


def test_project_units_and_georef(tmp_path):
    p = RidgeProject.create("Test Site", EPSG, *ORIGIN)
    path = p.save(tmp_path / "site.ifc")
    q = RidgeProject.open(path)
    assert q.epsg == EPSG
    assert q.length_unit == INTERNATIONAL_FOOT  # drawn in international feet on a survey-foot CRS (0.11.1)
    assert q.model.by_type("IfcProjectedCRS")[0].MapUnit.Name == US_SURVEY_FOOT.name
    assert q.origin == ORIGIN
    for chunk in Chunk:
        q.chunk_group(chunk)
    assert _validate(path) == []


def test_existing_and_proposed_terrain_roundtrip(tmp_path, synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Test Site", EPSG, *ORIGIN)

    existing = dem_to_tin(z, gt, p, nodata=nodata)
    valid_cells = z != nodata
    assert len(existing.points) == valid_cells.sum()  # full resolution, no loss
    write_surface(p, existing, "Existing grade", "EXISTING", survey_date="2026-10-01", source="synthetic")

    pad = shapely.box(-40, -20, 20, 20)  # local coordinates
    proposed = proposed_pad(existing, pad, pad_z=4.0)
    assert (proposed.flags == HOLE).any() and (proposed.flags == NORMAL).any()
    write_surface(p, proposed, "Proposed pad", "NEW")

    t0 = time.perf_counter()
    path = p.save(tmp_path / "site.ifc")
    t_save = time.perf_counter() - t0
    q = RidgeProject.open(path)
    t_open = time.perf_counter() - t0 - t_save

    ex = surfaces(q, "EXISTING")[0]
    pr = surfaces(q, "NEW")[0]
    back = read_surface(ex)
    np.testing.assert_allclose(back.points, existing.points, atol=6e-4)  # stored to 0.001
    np.testing.assert_array_equal(back.triangles, existing.triangles)
    np.testing.assert_array_equal(read_surface(pr).flags, proposed.flags)
    assert ex in q.chunk_group(Chunk.TERRAIN).IsGroupedBy[0].RelatedObjects

    # pad interior is flat at pad elevation
    inside = shapely.contains_xy(pad, proposed.points[:, 0], proposed.points[:, 1])
    np.testing.assert_allclose(proposed.points[inside, 2], 4.0)

    # IfcOpenShell's geometry engine can tessellate both surfaces
    settings = ifcopenshell.geom.settings()
    for el in (ex, pr):
        shape = ifcopenshell.geom.create_shape(settings, el)
        assert len(shape.geometry.faces) > 0

    errors = _validate(path)
    assert errors == [], errors[:3]
    size_mb = path.stat().st_size / 1e6
    print(
        f"\n  {len(existing.triangles)} triangles existing, {len(proposed.triangles)} proposed;"
        f" file {size_mb:.1f} MB; save {t_save:.2f}s; open {t_open:.2f}s"
    )


def test_coordinates_are_stored_to_a_thousandth(tmp_path):
    """Short numbers make large projects much faster to save."""
    import ifcopenshell.util.element

    from ridge_core import terrain as t
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("Round", 6590, E(810), N(710), 950.0, tile_size=50.0)
    pts = np.array([[0.123456789, 0.0, 1.000049], [1.0, 0.0, 2.0], [0.0, 1.0, 3.0]])
    t.write_tile(p, (0, 0), t.Tin(pts, np.array([[0, 1, 2]]), None), "EXISTING", 50.0)
    p.save(tmp_path / "r.ifc")
    q = RidgeProject.open(tmp_path / "r.ifc")
    assert np.allclose(np.array(q.model.by_type("IfcCartesianPointList3D")[0].CoordList), np.round(pts, 3))
    assert not q.round_coordinates()  # already marked
    q.model.by_type("IfcCartesianPointList3D")[0].CoordList = pts.tolist()
    q._set_pset(q.ifc_project, "Ridge_Project", {"CoordinateDecimals": 0})
    q.save(tmp_path / "old.ifc")
    r = RidgeProject.open(tmp_path / "old.ifc")  # an older file is rounded once on open
    assert np.allclose(np.array(r.model.by_type("IfcCartesianPointList3D")[0].CoordList), np.round(pts, 3))
    assert ifcopenshell.util.element.get_pset(r.ifc_project, "Ridge_Project")["CoordinateDecimals"] == 3
