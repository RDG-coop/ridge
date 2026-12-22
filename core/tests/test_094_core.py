"""0.94.0 (Fen 261218): General › Import › IFC. An outside IFC is never opened as a Ridge project; brought into one,
its trees become Ridge plants and the rest is linked in Structures, and a report says where each category went. The
outside file here is made up: millimetres, a map position with Scale 0.001 (as buildingSMART's samples have), two
trees, a lawn (vegetation in IFC, ground in Ridge), an apple (too small to be a plant) and a wall."""

import ifcopenshell
import ifcopenshell.api
import numpy as np
import pytest
from test_hardscape import ORIGIN, flat  # noqa: F401 (the fixture)

from ridge_core import ifcimport, linked, panel, plants, states
from ridge_core.project import NotRidgeError, RidgeProject


def _box(m, body, el, x, y, w, d, h, z=0.0):
    """A w × d × h box (mm) at (x, y, z) in el's own placement."""
    pts = [(x, y, z), (x + w, y, z), (x + w, y + d, z), (x, y + d, z)]
    pts = [*pts, *[(a, b, c + h) for a, b, c in pts]]
    faces = [(1, 2, 3), (1, 3, 4), (5, 7, 6), (5, 8, 7), (1, 5, 6), (1, 6, 2), (2, 6, 7), (2, 7, 3), (3, 7, 8),
             (3, 8, 4), (4, 8, 5), (4, 5, 1)]  # fmt: skip
    fs = m.createIfcTriangulatedFaceSet(m.createIfcCartesianPointList3D(pts), None, None, faces, None)
    rep = m.createIfcShapeRepresentation(body, "Body", "Tessellation", [fs])
    ifcopenshell.api.run("geometry.assign_representation", m, product=el, representation=rep)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)


def outside_ifc(path, east, north, schema="IFC4X3"):
    m = ifcopenshell.api.run("project.create_file", version=schema)
    proj = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcProject", name="Outside")
    ifcopenshell.api.run("unit.assign_unit", m, length={"is_metric": True, "raw": "MILLIMETERS"})
    ctx = ifcopenshell.api.run("context.add_context", m, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", m, context_type="Model", context_identifier="Body",
                                target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    crs = m.createIfcProjectedCRS("EPSG:6590", None, None, None, None, None, m.createIfcSIUnit(None, "LENGTHUNIT",
                                  None, "METRE"))  # fmt: skip
    m.createIfcMapConversion(ctx, crs, east, north, 0.0, 1.0, 0.0, 0.001)
    site = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcSite", name="Site")
    ifcopenshell.api.run("aggregate.assign_object", m, products=[site], relating_object=proj)
    els = []
    for cls, name, box in (
        ("IfcGeographicElement", "Oak tree 1", (0, 0, 6000, 6000, 12000)),
        ("IfcGeographicElement", "Oak tree 2", (10000, 0, 6000, 6000, 12000)),
        ("IfcGeographicElement", "Lawn", (0, 10000, 20000, 8000, 50)),
        ("IfcGeographicElement", "Apple", (0, 0, 80, 80, 80)),
        ("IfcWall", "Garden wall", (-5000, -3000, 20000, 300, 1200)),
    ):
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class=cls, name=name)
        if (name == "Lawn" or "tree" in name) and schema == "IFC4X3":
            el.PredefinedType = "VEGETATION"
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=site)
        _box(m, body, el, *box)
        els.append(el)
    m.write(str(path))
    return els


def test_an_outside_ifc_is_never_opened_as_a_project(tmp_path):
    outside_ifc(tmp_path / "theirs.ifc", 0.0, 0.0)
    before = (tmp_path / "theirs.ifc").read_bytes()
    with pytest.raises(NotRidgeError, match="General › Import › IFC"):
        RidgeProject.open(tmp_path / "theirs.ifc")
    assert (tmp_path / "theirs.ifc").read_bytes() == before  # (nothing written)


def test_its_categories_land_in_ridge(flat, tmp_path):  # noqa: F811
    p = flat
    p.path = tmp_path / "site.ifc"
    e, n, _ = ORIGIN  # (the project's CRS is in feet: their map position in metres, 30 m east of its centre)
    ft = 0.3048
    tree1, tree2, lawn, apple, wall = outside_ifc(tmp_path / "theirs.ifc", e * ft + 30.0, n * ft)
    rep = ifcimport.run(p, tmp_path / "theirs.ifc", states.BASE)
    lines = rep.lines()
    assert rep.where == "Placed by its map position" and rep.plants == 2 and rep.species == 1
    assert any(t.startswith("Plants: oak tree ×2 → Plants, species Oak tree") for t in lines), lines
    assert any(t.startswith("Geographic elements: lawn ×1") and "Structures" in t for t in lines), lines
    assert any(t.startswith("Geographic elements: apple ×1 (Apple) → Structures") for t in lines), lines
    assert any(t.startswith("Walls ×1 (Garden wall) → Structures, linked as theirs") for t in lines), lines
    oak = plants.species_types(p)["Oak tree"]
    got = plants.plants_of(p, oak)
    assert len(got) == 2 and plants.plant_type(oak) == "Tree"
    xs = sorted(states.position(p, q, states.BASE)[0] for q in got)
    # their middles: 3 m and 13 m east of their origin, which is 30 m east of the project's centre (in feet here)
    assert xs == pytest.approx([(30 + 3) / ft, (30 + 13) / ft], abs=0.1)
    b = p.model.by_guid(rep.building)
    drawn = {q["guid"] for q in linked.shapes(p, b)}
    assert drawn == {lawn.GlobalId, apple.GlobalId, wall.GlobalId}  # (the trees are Ridge's now, not drawn twice)
    v = np.vstack([q["verts"] for q in linked.shapes(p, b) if q["guid"] == wall.GlobalId])
    assert v[:, 0].max() - v[:, 0].min() == pytest.approx(20.0 / ft, abs=0.01)  # (mm, Scale 0.001: its true size)
    assert ifcimport.said(b) == lines
    again = ifcimport.run(p, tmp_path / "theirs.ifc", states.BASE)
    assert again.plants == 0 and again.again == 2  # (brought in before: not added twice)


def test_one_far_away_or_with_no_map_position_is_put_at_the_centre(flat, tmp_path):  # noqa: F811
    p = flat
    p.path = tmp_path / "site.ifc"
    outside_ifc(tmp_path / "far.ifc", 729011.0, 9063960.0)  # (buildingSMART's samples: another system)
    rep = ifcimport.run(p, tmp_path / "far.ifc", states.BASE)
    assert rep.where.startswith("Put at the project's centre") and "another coordinate system" in rep.where
    b = p.model.by_guid(rep.building)
    v = np.vstack([q["verts"] for q in linked.shapes(p, b)])
    mid = (v.min(axis=0) + v.max(axis=0)) / 2
    assert abs(mid[0]) < 1.0 and abs(mid[1]) < 1.0  # (its middle at the centre)
    oaks = plants.plants_of(p, plants.species_types(p)["Oak tree"])
    assert all(abs(states.position(p, q, states.BASE)[0]) < 100 for q in oaks)  # (the plants came with it)


def test_the_import_section_and_a_ridge_file_refused(flat, tmp_path):  # noqa: F811
    from test_grading import _session

    # (0.104.2: together; 0.105.15, Fen 261222: "Advanced should be at the bottom (always at the bottom)")
    assert panel.TAB_SECTIONS["general"][-3:] == ("exports", "imports", "advanced")
    assert "point_clouds" not in panel.TAB_SECTIONS["geo"]  # (0.105.18: in Views, at the top)
    # 0.105.18 (Fen 261222: Ridge Points "under General > Imports ... as a separate carrot from IFC")
    assert panel.section("from_scan").parent == "imports" and panel.section("from_scan").title == "Ridge Points"
    assert panel.tab_of("from_scan") == "general"
    assert panel.section("imports").rows == ("ifc_import",) and panel.TIPS["ifc_import"]
    p = flat
    p.save(tmp_path / "ridge.ifc")
    with pytest.raises(ifcimport.IfcImportError, match="is a Ridge project"):
        ifcimport.run(p, tmp_path / "ridge.ifc")
    s = _session(p)
    outside_ifc(tmp_path / "theirs.ifc", 0.0, 0.0, schema="IFC4")
    lines = s.import_ifc(tmp_path / "theirs.ifc")
    assert s.last_import == lines and lines[0] == "theirs.ifc (IFC4)"
