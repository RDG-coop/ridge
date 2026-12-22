"""0.94.0 (Fen 261218): General › Import › IFC in QGIS: an outside IFC's tree a Ridge plant, its wall linked in
Structures, the report under the button; an outside IFC opened as a project is refused in words."""

import pytest
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def outside_ifc(path, east, north):
    """A made-up IFC from other software: millimetres, a map position (Scale 0.001), an oak tree and a wall."""
    import ifcopenshell
    import ifcopenshell.api

    m = ifcopenshell.api.run("project.create_file", version="IFC4X3")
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
    for cls, name, (x, y, w, d, h) in (("IfcGeographicElement", "Oak tree 1", (0, 0, 6000, 6000, 12000)),
                                       ("IfcWall", "Garden wall", (-5000, -3000, 20000, 300, 1200))):  # fmt: skip
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class=cls, name=name)
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=site)
        pts = [(x, y, 0), (x + w, y, 0), (x + w, y + d, 0), (x, y + d, 0)]
        pts = [*pts, *[(a, b, h) for a, b, _c in pts]]
        faces = [(1, 2, 3), (1, 3, 4), (5, 7, 6), (5, 8, 7), (1, 5, 6), (1, 6, 2), (2, 6, 7), (2, 7, 3), (3, 7, 8),
                 (3, 8, 4), (4, 8, 5), (4, 5, 1)]  # fmt: skip
        fs = m.createIfcTriangulatedFaceSet(m.createIfcCartesianPointList3D(pts), None, None, faces, None)
        rep = m.createIfcShapeRepresentation(body, "Body", "Tessellation", [fs])
        ifcopenshell.api.run("geometry.assign_representation", m, product=el, representation=rep)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    m.write(str(path))


def test_import_an_ifc_in_qgis(session, tmp_path):  # noqa: F811
    from ridge_qgis.ridge_core import panel, plants

    s = session
    e, n, _ = s.project.origin
    ft = s.project.length_unit.metres
    outside_ifc(tmp_path / "theirs.ifc", e * ft + 10.0, n * ft)
    d = _panel(s)
    d.refresh_ui()
    assert d.ifc_import_btn.text() == panel.LABELS["ifc_import"] and d.ifc_import_btn.toolTip()
    lines = d.import_ifc(str(tmp_path / "theirs.ifc"))
    assert lines[0] == "theirs.ifc (IFC4X3)" and lines[1] == "Placed by its map position"
    assert "Oak tree" in plants.species_types(s.project)
    assert any(t.startswith("Walls ×1 (Garden wall) → Structures") for t in lines)
    assert d.ifc_import_said.text().splitlines() == lines
    assert "theirs" in [it.name for it in d.lists["buildings"].provider.items()]


def test_an_outside_ifc_opened_as_a_project_is_refused(tmp_path):
    from ridge_qgis.ridge_core.project import NotRidgeError
    from ridge_qgis.session import RidgeSession

    outside_ifc(tmp_path / "theirs.ifc", 0.0, 0.0)
    s = RidgeSession(log=lambda *a: None)
    with pytest.raises(NotRidgeError, match="General › Import › IFC"):
        s.open(str(tmp_path / "theirs.ifc"))
