"""Structures (0.33, Fen 261206): every building in the project, whatever made it: brought in from Ridge Points,
made here (New building), or from an architect's IFC; add selected parts to one; shown or hidden in both apps."""

import ifcopenshell.api
import ifcopenshell.util.element
import ifcopenshell.validate
import pytest
from ridge_core import fromscan, phases, structures
from ridge_core.fromscan_sample import sample
from ridge_core.hostsession import HostSession
from ridge_core.project import RidgeProject
from ridge_core.units import US_SURVEY_FOOT
from sitecoords import E, N  # (the test site, by distance from its corner)

E0, N0, H0 = E(810), N(950), 900.0


@pytest.fixture
def s(tmp_path):
    p = RidgeProject.create("Structures", 6590, E0, N0, H0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    s = HostSession()
    s.project, s.sid = p, "base-existing"
    return s


def _wall(p, name="Drawn wall"):
    """A wall as Bonsai's tools draw one (in no building yet)."""
    m = p.model
    w = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcWall", name=name)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=w)
    rep = ifcopenshell.api.run("geometry.add_wall_representation", m, context=p.context("Body"), length=3.0,
                               height=2.5, thickness=0.2)  # fmt: skip
    ifcopenshell.api.run("geometry.assign_representation", m, product=w, representation=rep)
    return w


def test_new_building_and_add_selected(s, tmp_path):
    """New building makes an IfcBuilding under the site with a storey; Add selected puts walls in it (and says
    what it didn't put in, and what it moved); its parts are drawn; demolished like a scanned one."""
    p = s.project
    gid = s.structures.new_building()
    b = p.model.by_guid(gid)
    assert b.Name == "Building 1" and ifcopenshell.util.element.get_aggregate(b) == p.site
    assert structures.origin(b) == "here" and structures.storey(p, b).is_a("IfcBuildingStorey")
    (it,) = s.structures.building_items()
    assert it.note == "made here" and it.shown is True
    w = _wall(p)
    said = s.structures.add_to_building(gid, [w.GlobalId, p.site.GlobalId])
    assert said[0] == "1 put in Building 1" and any("a place, not a part" in x for x in said)
    assert structures.building_of(w) == b
    assert s.structures.add_to_building(gid, [w.GlobalId])[1].endswith("already in it")
    other = p.model.by_guid(s.structures.new_building("Barn"))
    assert any("moved from Building 1" in x for x in s.structures.add_to_building(other.GlobalId, [w.GlobalId]))
    with pytest.raises(ValueError):
        s.structures.add_to_building("", [w.GlobalId])
    # drawn from IfcOpenShell's own geometry when Ridge didn't write the shape
    col = ifcopenshell.api.run("root.create_entity", p.model, ifc_class="IfcColumn", name="Post")
    ifcopenshell.api.run("geometry.edit_object_placement", p.model, product=col)
    prof = p.model.createIfcRectangleProfileDef("AREA", None, None, 0.5, 0.5)  # (a shape Ridge doesn't write)
    solid = p.model.createIfcExtrudedAreaSolid(prof, None, p.model.createIfcDirection((0.0, 0.0, 1.0)), 8.0)
    rep = p.model.createIfcShapeRepresentation(p.context("Body"), "Body", "SweptSolid", [solid])
    ifcopenshell.api.run("geometry.assign_representation", p.model, product=col, representation=rep)
    s.structures.add_to_building(other.GlobalId, [col.GlobalId])
    ((_b, parts),) = [(x, q) for x, q in s.structures.buildings_to_draw() if x == other]
    got = {q["name"]: q for q in parts}
    assert set(got) == {"Drawn wall", "Post"} and got["Post"]["kind"] == "other"
    v = got["Post"]["verts"]
    assert v[:, 2].max() - v[:, 2].min() == pytest.approx(8.0, abs=0.01)  # (in the project's units)
    assert "From the IFC" not in " ".join(fromscan.building_lines(p, other))
    assert "Made here (New building)" in fromscan.building_lines(p, other)
    # hidden: not drawn, in both apps (kept in the IFC)
    s.structures.set_building_shown(other.GlobalId, False)
    assert other not in [x for x, _q in s.structures.buildings_to_draw()]
    assert next(i for i in s.structures.building_items() if i.id == other.GlobalId).shown is False
    # demolished like any other
    last = phases.phases(p)[-1]["id"]  # (0.105.55: gone from the phase it is demolished in)
    s.structures.set_building_option(gid, "BuildingDemolished", last)
    s.sid = "base"
    assert b not in [x for x, _q in s.structures.buildings_to_draw()]
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(p.model, log)
    assert not [x for x in log.statements if x.get("level") == "Error"], log.statements[:3]


def test_every_building_is_listed(s, tmp_path):
    """Scanned, made here, and one from an architect's IFC (no Ridge properties) side by side."""
    p = s.project
    s.scan.set_scan_file(sample(tmp_path / "x_points.gpkg", E0, N0, H0, version=5))
    fromscan.set_settings(p, buildings_as="ifc")  # (0.100.0: light by default)
    s.scan.bring_in_scan_buildings()
    s.structures.new_building("Studio")
    arch = ifcopenshell.api.run("root.create_entity", p.model, ifc_class="IfcBuilding", name="Arch")
    ifcopenshell.api.run("aggregate.assign_object", p.model, products=[arch], relating_object=p.site)
    notes = {i.name: i.note for i in s.structures.building_items()}
    assert notes == {"Arch": "from the IFC", "Building 1 (scan)": "Ridge Points", "Studio": "made here"}


def test_tree_settings_and_show(s, tmp_path):
    """From Ridge Points' tree settings are the project's (both apps agree); Show as Plants hides their points."""
    p = s.project
    s.scan.set_scan_file(sample(tmp_path / "x_points.gpkg", E0, N0, H0, version=5))
    s.scan.set_scan_setting("min_height", 10.0)
    s.scan.set_scan_setting("show", "plants")
    assert fromscan.settings(p) == {"within": fromscan.WITHIN_GROUND, "min_height": 10.0, "min_confidence": 0.0,
                                    "show": "plants", "buildings_as": "light", "trees_as": "", "trunks": False}  # fmt: skip
    s.scan.bring_in_scan_trees()
    assert s.scan.scan_hidden_trees() == {"x_points.gpkg": {1, 2}}
    # (0.105.16, Fen 261222, Site E: 2,697 scanned trees, each asking for every tree of its file again: 46 s a
    # Refresh. The trees are read through once, however many there are.)
    from ridge_core import fromscan as _fs

    calls = []
    real = _fs.scanned
    try:
        _fs.scanned = lambda *a, **k: calls.append(1) or real(*a, **k)
        assert s.scan.scan_hidden_trees() == {"x_points.gpkg": {1, 2}} and len(calls) == 1
    finally:
        _fs.scanned = real
    # (0.105.15, Fen 261222: "when I select show trees from points import as point cloud, it shows nothing": with no
    # point cloud in the project there are no points to show: said, and the plants stay drawn)
    said = s.scan.set_scan_setting("show", "points")
    assert "No point cloud in the project" in said and "stay drawn as plants" in said
    assert s.scan.scan_hidden_trees() == {} and not s.scan.scan_plants_hidden()
    from ridge_core import pointclouds

    real = pointclouds.point_clouds
    pointclouds.point_clouds = lambda project: ["a cloud"]
    try:
        assert s.scan.set_scan_setting("show", "points") == "" and s.scan.scan_plants_hidden()
    finally:
        pointclouds.point_clouds = real
    with pytest.raises(ValueError):
        s.scan.set_scan_setting("show", "neither")
    with pytest.raises(KeyError):
        s.scan.set_scan_setting("colour", 1)


def test_structures_are_a_standard_list(s):
    """0.105.11 (the outside review's R4): Structures through the one standard list, as both apps call it: its + an
    empty building (or a linked IFC, which takes a file), a rename, the bin's own words; each row with its eye."""
    from ridge_core import listkinds, panel

    kind = listkinds.get("buildings")
    assert kind.eyes and kind.adds == ("building_new", "link_model")
    assert all(panel.LABELS[h] and panel.TIPS[h] for h in kind.adds)
    gid = s.kept_add("buildings", "building_new", name="Shed")
    assert [it.name for it in s.kept_items("buildings") if it.id == gid] == ["Shed"]
    assert s.kept_options("buildings", gid) is not None
    with pytest.raises(ValueError, match="takes the architect's IFC file"):
        s.kept_add("buildings", "link_model")
    assert s.kept_rename("buildings", gid, "Tool shed") and not s.kept_rename("buildings", gid, "Tool shed")
    assert s.kept_remove("buildings", gid).startswith("Building removed from the project")
    assert gid not in [it.id for it in s.kept_items("buildings")]
