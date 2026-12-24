"""From the point cloud plugin (0.32, Fen 261206): Ridge-PCC's GeoPackage brought in. Made-up files shaped as
its contract says (v1's trees; v4's walls, roofs and openings, a proposal), since the real ones are private."""

import json

import ifcopenshell.api
import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.validate
import numpy as np
import pytest
import shapely
from ridge_core import fromscan, phases, plants
from ridge_core.fromscan_sample import house, write_gpkg
from ridge_core.project import RidgeProject
from ridge_core.units import US_SURVEY_FOOT
from sitecoords import E, N  # (the test site, by distance from its corner)

E0, N0, H0 = E(810), N(950), 900.0


def _house():
    return house(E0 + 100, N0 + 100, H0)


@pytest.fixture
def site(tmp_path):
    p = RidgeProject.create("Scan", 6590, E0, N0, H0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    return p


def faces_of(p, b, cls):
    parts = ifcopenshell.util.element.get_decomposition(b)
    holes = [r.RelatedOpeningElement for w in parts for r in (getattr(w, "HasOpenings", None) or ())]
    return [
        e for e in (*parts, *(r.RelatedBuildingElement for h in holes for r in h.HasFillings or ())) if e.is_a(cls)
    ]


def test_trees_and_buildings_from_ridge_pcc(site, tmp_path):
    """Fen 261206: the trees and "the house and barn in his scans built automatically as real, editable Bonsai
    building elements: IfcWall, IfcRoof, IfcWindow, IfcDoor"; walls "oriented from the outside in so that
    changes in thickness dont change the location to the exterior"; a design can demolish one."""
    p = site
    gp = tmp_path / "site_pcc.gpkg"
    trees = [(shapely.Point(E0 + 20, N0 + 30), 1, H0 + 1, 60.0, 40.0, 12.0, 1.5, 0.9, "stem"),
             (shapely.Point(E0 + 60, N0 + 30), 2, H0 + 1, 45.0, 30.0, None, None, 0.3, "under_top")]  # fmt: skip
    write_gpkg(gp, trees, *_house())
    run = fromscan.open_run(gp)
    assert run.version == 4 and run.epsg == 6590 and len(run.rows("building_walls")) == 4
    # trees: Existing plants of "Unknown tree", their own height and canopy, their trunk kept
    got = fromscan.bring_in_trees(p, run)
    assert (got.added, got.to_check) == (2, 1)
    els = fromscan.scanned(p, "tree")
    one = next(e for e in els if e.Name.startswith("Tree 1"))
    first = phases.phases(p)[0]["id"]
    assert plants.status_in(p, one, first) == "Existing"
    k = (1200.0 / 3937.0) / p.length_unit.metres
    from ridge_core import plantbrowser

    assert plantbrowser.own_values(one)["MatureHeight"] == pytest.approx(60.0 * k)
    pset = ifcopenshell.util.element.get_pset(one, fromscan.PSET)
    assert pset["Dbh"] == pytest.approx(1.5 * k) and pset["SourceId"] == "1"
    # buildings: an IfcBuilding under the site, a storey, four walls joined at the corners
    got = fromscan.bring_in_buildings(p, run, as_="ifc")
    assert got.added == 1 and got.to_check == 1  # (the less sure wall and the unsure door)
    b = fromscan.scanned(p, "building")[0]
    assert ifcopenshell.util.element.get_aggregate(b) == p.site
    parts = ifcopenshell.util.element.get_decomposition(b)
    walls = [e for e in parts if e.is_a("IfcWall")]
    assert len(walls) == 4 and len(p.model.by_type("IfcRelConnectsPathElements")) == 4
    usage = ifcopenshell.util.element.get_material(walls[0], should_skip_usage=False)
    assert usage.is_a("IfcMaterialLayerSetUsage") and usage.DirectionSense == "POSITIVE"
    assert usage.OffsetFromReferenceLine == 0.0  # (its line is the outside face; the thickness goes inward)
    t = ifcopenshell.util.element.get_type(walls[0])
    assert t.is_a("IfcWallType") and t.Name == "Existing wall"
    assert ifcopenshell.util.element.get_pset(walls[0], "Pset_WallCommon")["Status"] == "EXISTING"
    fp = fromscan.footprint(p, b)
    assert fp.area == pytest.approx(30.0 * 20.0 * k * k, rel=0.01)  # (the outside faces: the house's outline)
    # the thickness goes inward: every wall's solid lies inside the outline, touching it
    gs = ifcopenshell.geom.settings()
    gs.set("use-world-coords", True)
    for w in walls:
        v = np.asarray(ifcopenshell.geom.create_shape(gs, w).geometry.verts).reshape(-1, 3) / p.length_unit.metres
        assert fp.buffer(0.01).contains(shapely.MultiPoint(v[:, :2])), w.Name
        assert min(fp.exterior.distance(shapely.Point(q)) for q in v[:, :2]) < 0.01
    for e in [*faces_of(p, b, "IfcWindow"), *faces_of(p, b, "IfcDoor"), *faces_of(p, b, "IfcSlab")]:
        v = np.asarray(ifcopenshell.geom.create_shape(gs, e).geometry.verts).reshape(-1, 3) / p.length_unit.metres
        assert fp.buffer(1.5).contains(shapely.MultiPoint(v[:, :2])), e.Name  # (in the house, eaves 1 ft; not 3x off)
    roof = next(e for e in parts if e.is_a("IfcRoof"))
    faces = [e for e in ifcopenshell.util.element.get_decomposition(roof) if e.is_a("IfcSlab")]
    assert len(faces) == 2 and all(
        ifcopenshell.util.element.get_predefined_type(f) == "ROOF" for f in faces
    )  # (said by their type)
    assert len(p.model.by_type("IfcRelVoidsElement")) == 2 and len(p.model.by_type("IfcRelFillsElement")) == 2
    assert {e.is_a() for e in parts} >= {"IfcWindow", "IfcDoor", "IfcRoof", "IfcWall", "IfcBuildingStorey"}
    assert any("door 2" in why for _e, why in fromscan.to_check(p))
    # brought in again: unchanged, so updated in place; the same ids
    run = fromscan.open_run(gp)
    assert fromscan.bring_in_buildings(p, run, as_="ifc").updated == 1 and len(fromscan.scanned(p, "building")) == 1
    assert fromscan.bring_in_trees(p, run).updated == 2
    # changed here since: left alone, and said
    b = fromscan.scanned(p, "building")[0]
    wall = next(e for e in ifcopenshell.util.element.get_decomposition(b) if e.is_a("IfcWall"))
    ifcopenshell.api.run("geometry.edit_object_placement", p.model, product=wall,
                         matrix=np.eye(4), is_si=False)  # fmt: skip
    again = fromscan.bring_in_buildings(p, fromscan.open_run(gp), as_="ifc")
    assert again.updated == 0 and again.kept and "left as they are" in " ".join(again.said())
    # a design can demolish it
    last = phases.phases(p)[-1]["id"]
    assert last != first and fromscan.standing(p, b, last)
    fromscan.demolish(p, b, last)  # (0.105.55: demolished in the last phase: there in the first, gone from the last)
    assert fromscan.standing(p, b, first) and not fromscan.standing(p, b, last)
    # a project saved before 0.105.55 said it as an event in the phase that takes it down, "drawn in that phase,
    # gone after it": read as gone from the phase after, which is what it showed
    p.set_pset(b, fromscan.BUILDING_PSET, {"GoneIn": None, "Events": json.dumps({first: "Remove"})})
    assert fromscan.demolished_in(p, b) == last
    assert fromscan.standing(p, b, first) and not fromscan.standing(p, b, last)
    p.set_pset(b, fromscan.BUILDING_PSET, {"Events": json.dumps({last: "Remove"})})
    assert fromscan.demolished_in(p, b) == "" and fromscan.standing(p, b, last)  # (no phase after it: it stays)
    fromscan.demolish(p, b, last)
    # a valid IFC, and kept in the file
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(p.model, log)
    assert not [s for s in log.statements if s.get("level") == "Error"], log.statements[:3]
    f = tmp_path / "scan.ifc"
    p.save(f)
    q = RidgeProject.open(f)
    assert len(fromscan.scanned(q, "building")) == 1 and len(fromscan.scanned(q, "tree")) == 2


def test_a_file_ridge_cant_read_is_said_plainly(site, tmp_path):
    gp = tmp_path / "new_pcc.gpkg"
    write_gpkg(gp, version=9)
    with pytest.raises(fromscan.ScanFileError, match="contract version 9"):
        fromscan.open_run(gp)
    other = tmp_path / "metres_pcc.gpkg"
    write_gpkg(other, units="furlong")
    with pytest.raises(fromscan.ScanFileError, match="units"):
        fromscan.bring_in_trees(site, fromscan.open_run(other))


def test_a_buildings_shapes_are_what_ifcopenshell_draws(site, tmp_path):
    """Both apps draw from fromscan.shapes; each part's box agrees with IfcOpenShell's own geometry."""
    p, gp = site, tmp_path / "s_pcc.gpkg"
    write_gpkg(gp, [], *_house())
    fromscan.bring_in_buildings(p, fromscan.open_run(gp), as_="ifc")
    b = fromscan.scanned(p, "building")[0]
    gs = ifcopenshell.geom.settings()
    gs.set("use-world-coords", True)
    parts = fromscan.shapes(p, b)
    assert sorted(q["kind"] for q in parts) == [
        "door",
        "opening",
        "opening",
        "roof",
        "roof",
        "wall",
        "wall",
        "wall",
        "wall",
        "window",
    ]  # (each once)
    for q in parts:
        el = p.model.by_guid(q["guid"])
        v = np.asarray(ifcopenshell.geom.create_shape(gs, el).geometry.verts).reshape(-1, 3) / p.length_unit.metres
        assert np.allclose(q["verts"].min(0), v.min(0), atol=0.01), q["name"]
        assert np.allclose(q["verts"].max(0), v.max(0), atol=0.01), q["name"]
    assert "4 walls, 2 roof faces, 1 windows, 1 doors" in fromscan.building_lines(p, b)[0]
    first, last = (ph["id"] for ph in phases.phases(p)[:2])
    fromscan.set_demolished(p, b, last)
    assert fromscan.demolished_in(p, b) == last and not fromscan.standing(p, b, last)
    fromscan.set_demolished(p, b, "")
    assert fromscan.demolished_in(p, b) == "" and fromscan.standing(p, b, last)


def test_the_panel_brings_in_and_lists_and_demolishes(site, tmp_path):
    """The From the Point Cloud Plugin caret (Fen 261206): choose the file, bring in, the buildings list, a phase
    that demolishes one; what is drawn follows."""
    from ridge_core import panel
    from ridge_core.hostsession import HostSession

    gp = tmp_path / "s_pcc.gpkg"
    write_gpkg(gp, [(shapely.Point(E0 + 50, N0 + 50), 1, H0, 40.0, 20.0, 10.0, 1.0, 0.3, "stem")], *_house())
    s = HostSession()
    s.project, s.sid = site, "base-existing"  # (the Existing phase's base)
    assert s.scan.scan_lines() == [panel.LABELS["scan_none"]]
    with pytest.raises(fromscan.ScanFileError):
        s.scan.bring_in_scan_trees()
    s.scan.set_scan_file(gp)
    assert "1 tree, 1 building" in s.scan.scan_lines()[0]
    s.scan.bring_in_scan_trees()
    fromscan.set_settings(site, buildings_as="ifc")  # (0.100.0: light by default; full IFC is what this checks)
    s.scan.bring_in_scan_buildings()
    assert "Buildings: 1 added, 0 updated" in s.scan.scan_lines()
    assert any("confidence 0.30" in line for line in s.check_lines())
    (it,) = s.structures.building_items()
    assert it.info == "—" and len(s.structures.buildings_to_draw()) == 1
    v = s.structures.building_options(it.id)
    f, val = v.fields[1]  # (0.105.30: Built in first: from the start, for a scanned building)
    assert v.fields[0][1] == panel.EXISTING_BUILDING
    assert val == panel.KEEP_BUILDING and f.choices[0] == (panel.KEEP_BUILDING, "Never")
    first, last = phases.phases(site)[0]["id"], phases.phases(site)[-1]["id"]
    assert [c for c, _l in f.choices] == [panel.KEEP_BUILDING, last]  # (only a phase after the one it is built in)
    s.structures.set_building_option(it.id, "BuildingDemolished", last)
    assert s.structures.building_items()[0].info == phases.phases(site)[-1]["name"]
    s.sid = phases.base_of(site, first)
    assert len(s.structures.buildings_to_draw()) == 1  # (0.105.55: there in the phase before)
    s.sid = "base"  # (Proposed)
    assert s.structures.buildings_to_draw() == []  # (gone from the phase it is demolished in)
    s.structures.set_building_option(it.id, "BuildingDemolished", panel.KEEP_BUILDING)
    assert s.structures.building_items()[0].info == "—"
    # (0.105.55: removed while a later phase than the one it was built in is shown, it is demolished in that phase,
    # not taken out of the project; removed in the phase it was built in, it is gone)
    s.structures.remove_building(it.id)
    assert s.structures.building_items()[0].info == phases.phases(site)[-1]["name"]  # (demolished in this one)
    assert s.structures.buildings_to_draw() == []
    s.structures.set_building_option(it.id, "BuildingDemolished", panel.KEEP_BUILDING)
    s.sid = phases.base_of(site, first)
    s.structures.remove_building(it.id)
    assert s.structures.building_items() == []


def test_ridge_points_contract_5(site, tmp_path):
    """RidgePoints 0.7 (contract 5, Fen 261206): the new file name; trees within an outline, as tall and as sure
    as asked, with how each was found and its traced trunk; walls up to the roof's underside from their faces
    (gable ends to the ridge); the steps between roof levels; a scanned tree's points hidden where its plant is."""
    from ridge_core.fromscan_sample import sample

    p = site
    gp = sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5)
    assert fromscan.find_file(tmp_path) == gp  # (the new name; the old _pcc.gpkg still read)
    run = fromscan.open_run(gp)
    assert run.version == 5 and run.label.endswith("(Ridge Points 0.4.0)")
    assert len(run.rows("trunks")) == 1 and len(run.rows("building_wall_faces")) == 4
    # trees at least 10 ft tall (not tree 3), said
    fromscan.set_settings(p, min_height=10.0, trunks=True)  # (0.105.39: its traced trunks only when asked for)
    got = fromscan.bring_in_trees(p, run)
    assert got.added == 2 and got.left_out == 1
    said = " ".join(got.said())
    assert "1 left out" in said and "shorter than 10" in said, said
    one = next(e for e in fromscan.scanned(p, "tree") if e.Name.startswith("Tree 1"))
    pset = ifcopenshell.util.element.get_pset(one, fromscan.PSET)
    assert pset["Method"] == "traced"
    trunk = fromscan.trunks(one)
    k = (1200.0 / 3937.0) / p.length_unit.metres
    assert (
        len(trunk) == 1 and len(trunk[0]) == 2 and trunk[0][1][2] - trunk[0][0][2] == pytest.approx(29.0 * k, abs=0.1)
    )
    # within an outline (local), and as sure as 0.5: tree 1 only (2 is outside and unsure; 3 too short)
    q = RidgeProject.create("Scan", 6590, E0, N0, H0, tile_size=100.0, unit=US_SURVEY_FOOT)
    ring = [(E0, N0), (E0 + 30, N0), (E0 + 30, N0 + 80), (E0, N0 + 80)]
    loc = shapely.Polygon([q.to_local_xy(x, y) for x, y in ring])
    got = fromscan.bring_in_trees(q, run, within=loc, min_height=10.0, min_confidence=0.5)
    assert got.added == 1 and got.left_out == 2
    assert "outside the outline" in " ".join(got.said())
    # the points of the trees brought in are what Plants hides
    assert fromscan.tree_ids(p, gp.name) >= {1}
    # buildings: four walls to the roof's underside, the gable ends to the ridge, and a roof step
    fromscan.bring_in_buildings(p, run, as_="ifc")
    b = fromscan.scanned(p, "building")[0]
    parts = ifcopenshell.util.element.get_decomposition(b)
    walls = [e for e in parts if e.is_a("IfcWall")]
    steps = [w for w in walls if fromscan.is_roof_step(w)]
    assert len(walls) == 5 and len(steps) == 1
    gs = ifcopenshell.geom.settings()
    gs.set("use-world-coords", True)
    fp = fromscan.footprint(p, b)
    assert fp.area == pytest.approx(30.0 * 20.0 * k * k, rel=0.01)  # (the step is not part of the outline)
    tops = {}
    for w in walls:
        v = np.asarray(ifcopenshell.geom.create_shape(gs, w).geometry.verts).reshape(-1, 3) / p.length_unit.metres
        tops[w.Name] = v[:, 2].max() - v[:, 2].min()
        if w not in steps:
            assert fp.buffer(0.01).contains(shapely.MultiPoint(v[:, :2])), w.Name  # (inward from the face)
    assert tops["Wall 1"] == pytest.approx(10.0 * k, abs=0.05) and tops["Wall 2"] == pytest.approx(15.0 * k, abs=0.05)
    drawn = {d["name"] for d in fromscan.shapes(p, b)}
    assert "Roof step 1" in drawn
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(p.model, log)
    assert not [s for s in log.statements if s.get("level") == "Error"], log.statements[:3]


def test_the_outline_does_not_depend_on_the_walls_order(site):
    """Found on RDG's house (0.33): the outline joined the walls' corners in the order the file lists the
    building's parts, which is not the order round it (3,229 sq ft for a 3,935 sq ft house)."""
    p = site
    c = [(0, 0), (30, 0), (30, 10), (20, 10), (20, 20), (0, 20)]  # (an L: a wrong order shows)
    walls = [
        {"a": c[k], "b": c[(k + 1) % 6], "base": 0.0, "top": 10.0, "thickness": 0.5, "id": k + 1} for k in range(6)
    ]
    for order in ([0, 1, 2, 3, 4, 5], [0, 3, 1, 4, 2, 5]):
        b = fromscan.build_building(p, "L", [walls[i] for i in order])
        assert fromscan.footprint(p, b).area == pytest.approx(500.0, abs=0.5)


def test_a_file_in_metres_stands_at_its_heights_in_a_project_in_feet(site, tmp_path):
    """0.105.15 (Fen 261222, Site E, a file from an older Ridge Points: "the building came up far below the
    terrain"): a height in the file is in the file's unit. Taken as the project's, a house whose ground is 274.32 m
    up (900 ft) stood at 274 ft in a project whose ground is at 900 ft: 626 ft under it."""
    import json

    from ridge_core.fromscan_sample import sample
    from ridge_core.pset_cache import cached_pset

    m_ft = 1.0 / US_SURVEY_FOOT.metres
    gp = sample(tmp_path / "metres.gpkg", E0, N0, H0 / m_ft, units="metre", version=5)
    got = fromscan.bring_in_buildings(site, fromscan.open_run(gp), as_="light")
    assert got.added == 1
    (b,) = fromscan.scanned(site, "building")
    data = json.loads((cached_pset(b, fromscan.BUILDING_PSET) or {})["Light"])
    base = [w["base"] for w in data["walls"]]
    top = [w["top"] for w in data["walls"]]
    assert min(base) == pytest.approx(2 * m_ft, abs=0.05)  # (2 m above the ground, which is the origin's height)
    assert max(top) > 12 * m_ft - 0.05 and max(top) < 25 * m_ft  # (its walls 10 m high, its gables above)
    roof = np.array([q for r in data["roofs"] for q in r["points"]])
    assert roof[:, 2].min() > 10 * m_ft and roof[:, 2].max() < 25 * m_ft
    assert abs(data["ground"] - min(base)) < 0.1  # (the house's own ground, where its walls start)


def test_ridge_points_own_results_file_comes_in_whole():
    """0.105.19: Ridge Points' own shared results file (contract 6, made by its code at a made-up place, its release
    0.8.9.3; `core/tests/data/golden_contract6.gpkg`), so a change on either side that breaks what the two agreed
    shows here, not on a site. Every tree and building in it comes in, each tree where the file has it: all that is
    expected is read from the file, no place written here. When Ridge Points says its file changed, copy it again."""
    import sqlite3
    from pathlib import Path

    gp = Path(__file__).parent / "data" / "golden_contract6.gpkg"
    con = sqlite3.connect(f"file:{gp}?mode=ro", uri=True)
    try:
        major = con.execute("select contract_version from run_info").fetchone()[0]
        srs, x0, y0 = con.execute(
            "select srs_id, min_x, min_y from gpkg_contents where table_name = 'trees'"
        ).fetchone()
        trees = {int(i): (z, h) for i, z, h in con.execute("select tree_id, ground_z, height from trees")}
        walls = con.execute("select count(*) from building_walls").fetchone()[0]
        roofs = con.execute("select count(*) from building_roofs").fetchone()[0]
        low = min(z for z, _h in trees.values())
    finally:
        con.close()
    assert major == 6 and len(trees) >= 4 and walls >= 4
    e, n = np.floor(np.array([x0, y0]) / 100.0) * 100.0  # (a round corner of its own)
    p = RidgeProject.create("Golden", srs, float(e), float(n), float(np.floor(low)), tile_size=100.0,
                            unit=US_SURVEY_FOOT)  # fmt: skip
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    run = fromscan.open_run(gp)
    assert run.version == 6
    where = {int(r["tree_id"]): shapely.get_coordinates(r["geom"])[0][:2] for r in run.rows("trees")}
    got = fromscan.bring_in_trees(p, run)
    assert got.added == len(trees) and not got.left_out
    from ridge_core import states

    seen = set()
    for el in fromscan.scanned(p, "tree"):
        pset = ifcopenshell.util.element.get_pset(el, fromscan.PSET)
        k = int(pset["SourceId"])
        seen.add(k)
        x, y, _z = states.position(p, el, states.BASE)
        assert np.allclose((x, y), p.to_local_xy(*where[k]), atol=0.01), k
    assert seen == set(trees)
    assert fromscan.bring_in_buildings(p, run, as_="ifc").added == 1
    (b,) = fromscan.scanned(p, "building")
    parts = ifcopenshell.util.element.get_decomposition(b)
    assert len([w for w in parts if w.is_a("IfcWall") and not fromscan.is_roof_step(w)]) == walls and roofs >= 2
    assert not fromscan.bring_in_trees(p, run).added  # (again: nothing twice)
