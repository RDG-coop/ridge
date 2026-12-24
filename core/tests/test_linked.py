"""Architects' IFC buildings, linked (0.46, Fen 261210): read from their file, placed by its map position, moved as
one, its layers shown or hidden here (one hidden in their file starts hidden)."""

import ifcopenshell
import ifcopenshell.api
import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import fromscan, linked, panel, structures


from architects_ifc import _architects_ifc  # noqa: E402,F401


def test_a_linked_building_is_placed_moved_and_its_layers_shown_or_hidden(flat, tmp_path):  # noqa: F811
    p = flat
    p.path = tmp_path / "site" / "Site.ifc"
    p.path.parent.mkdir()
    oe, on, oh = p.origin
    ru = p.length_unit.metres
    # their map position: 10 project units east and 20 north of Ridge's centre, at Ridge's own height
    (tmp_path / "arch").mkdir()
    mm = ru * 1000.0  # (their map position in their own unit, millimetres: no map unit given)
    path = _architects_ifc(tmp_path / "arch" / "House.ifc", (oe + 10.0) * mm, (on + 20.0) * mm, oh * mm)
    b = linked.link(p, path)
    assert b.is_a("IfcBuilding") and b in structures.buildings(p) and structures.origin(b) == "linked"
    assert linked.params(b)["RelativePath"] == "../arch/House.ifc"  # (from the project's folder)
    rows = {name: (n, shown) for name, n, shown in linked.layer_rows(p, b)}
    assert rows == {"A-WALL": (2, True), "A-FURN": (1, False)}  # their file's own visibility, to start with
    parts = fromscan.shapes(p, b)
    assert {q["name"] for q in parts} == {"Wall 1", "Wall 2"}  # the table's layer is off
    xy = np.vstack([q["verts"][:, :2] for q in parts])
    assert xy[:, 0].min() == pytest.approx(10.0, abs=0.05) and xy[:, 1].min() == pytest.approx(20.0, abs=0.5)
    z = np.vstack([q["verts"] for q in parts])[:, 2]
    assert z.min() == pytest.approx(0.0, abs=1e-3) and z.max() == pytest.approx(3.0 / ru, abs=1e-3)  # 3 m tall
    linked.set_param(p, b, "ShiftZ", 2.0)  # moved up as one
    assert min(q["verts"][:, 2].min() for q in fromscan.shapes(p, b)) == pytest.approx(2.0, abs=1e-3)
    linked.set_layer_shown(p, b, "A-FURN", True)  # shown here, still hidden in their file
    assert "Table" in {q["name"] for q in fromscan.shapes(p, b)}
    linked.set_layer_shown(p, b, "A-WALL", False)
    assert {q["name"] for q in fromscan.shapes(p, b)} == {"Table"}
    assert fromscan.footprint(p, b) is not None
    v = panel.building_options(p, b.GlobalId)
    assert [f.key for f, _v in v.fields][-5:] == [
        "ShiftX",
        "ShiftY",
        "ShiftZ",
        "Scale",
        "Rotation",
    ]  # (0.71.0: Scale)
    assert v.sublist == "linked_layers" and any("Linked to House.ifc" in t for t in v.lines)
    items = {it.id: it.shown for it in panel.linked_layer_items(p, b.GlobalId)}
    assert items == {"A-WALL": False, "A-FURN": True}


def test_a_file_that_isnt_an_ifc_is_refused_in_words(flat, tmp_path):  # noqa: F811
    bad = tmp_path / "House.dwg"
    bad.write_text("not an ifc", encoding="utf-8")
    with pytest.raises(linked.LinkError, match="isn't an IFC"):
        linked.link(flat, bad)
    with pytest.raises(linked.LinkError, match="not a file"):
        linked.link(flat, tmp_path / "missing.ifc")


def _ifc2x3(path, mapped=None):
    """A small IFC2X3 house as Revit 2024 exports it (Fen 261215: Site D's architect's Revit export): a wall 3 m tall,
    millimetres; mapped: (eastings, northings, height) in its unit in ePSet_MapConversion on the IfcProject, the IFC2X3 way."""
    import ifcopenshell.api.pset

    import ifcopenshell.api.owner.settings as owner

    m = ifcopenshell.file(schema="IFC2X3")
    person = m.createIfcPerson(None, "Architect")
    org = m.createIfcOrganization(None, "Office")
    user = m.createIfcPersonAndOrganization(person, org)
    app = m.createIfcApplication(org, "2024", "Revit", "Revit")
    was = owner.get_user, owner.get_application
    owner.get_user, owner.get_application = (lambda f: user), (lambda f: app)
    try:
        return _ifc2x3_made(m, path, mapped)
    finally:
        owner.get_user, owner.get_application = was


def _ifc2x3_made(m, path, mapped):
    import ifcopenshell.api.pset

    proj = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcProject", name="House")
    ifcopenshell.api.run("unit.assign_unit", m)
    ctx = ifcopenshell.api.run("context.add_context", m, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", m, context_type="Model", context_identifier="Body",
                                target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    site = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcSite")
    ifcopenshell.api.run("aggregate.assign_object", m, products=[site], relating_object=proj)
    wall = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcWall", name="Wall 1")
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=wall)
    rep = ifcopenshell.api.run("geometry.add_wall_representation", m, context=body, length=5.0, height=3.0,
                               thickness=0.2)  # fmt: skip
    ifcopenshell.api.run("geometry.assign_representation", m, product=wall, representation=rep)
    ifcopenshell.api.run("spatial.assign_container", m, products=[wall], relating_structure=site)
    if mapped is not None:
        ps = ifcopenshell.api.pset.add_pset(m, product=proj, name="ePSet_MapConversion")
        ifcopenshell.api.pset.edit_pset(m, pset=ps, properties={
            "Eastings": mapped[0], "Northings": mapped[1], "OrthogonalHeight": mapped[2],
            "XAxisAbscissa": 1.0, "XAxisOrdinate": 0.0, "Scale": 1.0})  # fmt: skip
    m.write(str(path))
    return path


def test_an_ifc2x3_building_from_revit_is_linked(flat, tmp_path):  # noqa: F811
    """Fen 261215: "I get the attached error when I try to import and architects building": "Entity with name
    'IfcMapConversion' not found in schema 'IFC2X3'". Revit's IFC2X3 has no IfcMapConversion: its map position, when
    it has one, is ePSet_MapConversion; without one it is placed at the project's centre, as an IFC4 file is."""
    p = flat
    p.path = tmp_path / "site" / "Site.ifc"
    p.path.parent.mkdir()
    (tmp_path / "arch").mkdir()
    b = linked.link(p, _ifc2x3(tmp_path / "arch" / "Revit.ifc"))
    info = linked.read(p, linked.locate(p, b))
    assert not info["placed"] and "placed at the project's centre" in info["note"]
    assert {q["name"] for q in fromscan.shapes(p, b)} == {"Wall 1"}
    oe, on, oh = p.origin
    ru = p.length_unit.metres
    mm = ru * 1000.0  # (in their model's unit, millimetres, as no map unit is given)
    b2 = linked.link(p, _ifc2x3(tmp_path / "arch" / "Mapped.ifc", ((oe + 10.0) * mm, (on + 20.0) * mm, oh * mm)))
    assert linked.read(p, linked.locate(p, b2))["placed"]
    xy = np.vstack([q["verts"][:, :2] for q in fromscan.shapes(p, b2)])
    assert xy[:, 0].min() == pytest.approx(10.0, abs=0.5) and xy[:, 1].min() == pytest.approx(20.0, abs=0.5)


def test_a_linked_building_is_put_at_the_propertys_centre(flat, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261215: "Worst case might be good to have an option under anthro structures to locate the building to the
    center of the property": its middle at the property's, its level 0 on the ground there (no map position)."""
    import shapely

    from ridge_core import workarea
    from ridge_core.hostsession import HostSession
    from ridge_core.sampling import GradeSampler

    p = flat
    p.path = tmp_path / "site" / "Site.ifc"
    p.path.parent.mkdir()
    (tmp_path / "arch").mkdir()
    b = linked.link(p, _ifc2x3(tmp_path / "arch" / "Revit.ifc"))
    monkeypatch.setattr(workarea, "property_outline", lambda project: (shapely.box(30, 40, 90, 100), "Property"))
    s = HostSession()
    from ridge_core import states

    s.project, s.sid = p, states.BASE
    said = s.structures.linked_to_property_centre(b.GlobalId)
    assert "property's centre" in said and "level 0 on the ground" in said
    c = fromscan.footprint(p, b).centroid
    assert (c.x, c.y) == (pytest.approx(60.0, abs=0.01), pytest.approx(70.0, abs=0.01))
    z = np.vstack([q["verts"] for q in fromscan.shapes(p, b)])[:, 2]
    g = float(GradeSampler(p, states.BASE).sample(np.array([[60.0, 70.0]]))[0])
    assert z.min() == pytest.approx(g, abs=1e-3)  # (the wall stands on level 0)
    assert "linked_centre" in [k for k, _l in panel.building_options(p, b.GlobalId).buttons]


def test_a_linked_building_scaled_and_a_drawn_shape_made_a_part(flat, tmp_path):  # noqa: F811
    """0.71.0 (Fen 261215): "can you add a "scale" input under shift up?"; a cube drawn as a floor made an IfcSlab in
    the building."""
    from ridge_core import structures

    p = flat
    p.path = tmp_path / "site" / "Site.ifc"
    p.path.parent.mkdir()
    (tmp_path / "arch").mkdir()
    b = linked.link(p, _ifc2x3(tmp_path / "arch" / "Revit.ifc"))
    z = np.vstack([q["verts"] for q in fromscan.shapes(p, b)])[:, 2]
    linked.set_param(p, b, "Scale", 0.3048)
    z2 = np.vstack([q["verts"] for q in fromscan.shapes(p, b)])[:, 2]
    assert np.ptp(z2) == pytest.approx(np.ptp(z) * 0.3048, rel=1e-6)
    house = structures.new_building(p)
    v = np.array(
        [[0, 0, 0], [4, 0, 0], [4, 3, 0], [0, 3, 0], [0, 0, 0.5], [4, 0, 0.5], [4, 3, 0.5], [0, 3, 0.5]], float
    )
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    el = structures.make_part(p, house, "SLAB", "Floor", v, f)
    assert el.is_a("IfcSlab") and structures.building_of(el) == house
    got = [q for q in fromscan.shapes(p, house) if q["guid"] == el.GlobalId]
    assert got and np.ptp(np.vstack([q["verts"] for q in got])[:, 0]) == pytest.approx(4.0)


def test_a_linked_models_own_materials_are_read(flat, tmp_path):  # noqa: F811
    """0.73.0 (Fen 261215: "the IFC import doesnt preserve materials, window transparency, etc. When I import into
    Bonsai it does"): each part keeps its surface styles, by their own names, glass see-through."""
    p = flat
    p.path = tmp_path / "site" / "Site.ifc"
    p.path.parent.mkdir()
    (tmp_path / "arch").mkdir()
    oe, on, oh = p.origin
    mm = p.length_unit.metres * 1000.0
    path = _architects_ifc(tmp_path / "arch" / "House.ifc", oe * mm, on * mm, oh * mm, glass=True)
    b = linked.link(p, path)
    parts = {q["name"]: q for q in fromscan.shapes(p, b)}
    ((name, rgba),) = parts["Wall 2"]["styles"]
    assert name == "Glass" and rgba[3] == pytest.approx(0.25) and rgba[:3] == pytest.approx((0.2, 0.5, 0.8))
    assert len(parts["Wall 2"]["style_ids"]) == len(parts["Wall 2"]["faces"])
