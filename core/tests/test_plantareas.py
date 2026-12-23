"""Planting Areas (0.14, docs/briefs: design-planting-areas): grass, groundcover or a mix scattered over an
outline or a painted grid. Only the area is stored; the plants' places come from its seed."""

import json

import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN
from scipy.spatial import cKDTree

from ridge_core import hardscape, hostsession, panel, phases, plantareas, plants, states, terrain
from ridge_core.project import RidgeProject

TILE = 50.0


@pytest.fixture
def flat():
    rows, cols, cell = 150, 200, 2.0
    z = np.full((rows, cols), 300.0)
    gt = (ORIGIN[0] - cols * cell / 2, cell, 0.0, ORIGIN[1] + rows * cell / 2, 0.0, -cell)
    p = RidgeProject.create("Planting", EPSG, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    return p


def _kinds(p, *names):
    return [plants.add_species(p, n, botanical_name=n, height=1.5, spread=1.0) for n in names]


def test_an_outline_gets_its_density_with_a_minimum_spacing_the_same_every_time(flat):
    """40 × 25 ft less a 5 × 5 ft hole at 2 per sq ft: about 1,950 blades, none closer than half the
    average spacing, on the ground, and the same places each time (the seed)."""
    poly = shapely.box(0, 0, 40, 25).difference(shapely.box(10, 10, 15, 15))
    el = plantareas.add(flat, poly, "Meadow", Density=2.0)
    s = plantareas.scatter(flat, el, states.BASE)
    assert abs(len(s) - 1950) < 40
    assert not shapely.contains_xy(shapely.box(10, 10, 15, 15), s.xy[:, 0], s.xy[:, 1]).any()
    d, _ = cKDTree(s.xy).query(s.xy, 2)
    assert d[:, 1].min() >= 0.5 / np.sqrt(2.0) - 1e-6
    assert np.allclose(s.z, 300.0 - flat.origin[2])
    assert np.array_equal(s.xy, plantareas.scatter(flat, el, states.BASE).xy)
    other = plantareas.scatter(flat, plantareas.edit(flat, el, Seed=7), states.BASE)
    assert not np.array_equal(other.xy[:50], s.xy[:50])


def test_a_mix_shares_its_plants_and_counts_go_to_the_plant_list(flat):
    a, b = _kinds(flat, "Carex pensylvanica", "Festuca rubra")
    el = plantareas.add(flat, shapely.box(0, 0, 30, 30), "Groundcover", Level=plantareas.SIMPLE, Density=1.0,
                        Mix=json.dumps([{"plant": a.GlobalId, "share": 70}, {"plant": b.GlobalId, "share": 30}]))  # fmt: skip
    c = plantareas.scatter(flat, el, states.BASE).counts()
    total = c[a.GlobalId] + c[b.GlobalId]
    assert abs(total - 900) < 20 and abs(c[a.GlobalId] / total - 0.7) < 0.04
    from ridge_core.plantbrowser import Browser

    # (0.29: the list starts with only the types; here, every species)
    items = {i.id: i for i in panel.plant_items(flat, states.BASE, browser=Browser(open_all=True))}
    assert int(items[a.GlobalId].info) == c[a.GlobalId]
    assert "Carex pensylvanica" in plantareas.summary(flat, el, states.BASE)


def test_plants_keep_clear_of_hardscape_and_an_edge_feather_thins_the_edge(flat):
    el = plantareas.add(flat, shapely.box(0, 0, 40, 20), "Lawn", Density=2.0)
    n0 = len(plantareas.scatter(flat, el, states.BASE))
    hardscape.add(flat, hardscape.AREA, "Patio", coords=[(20, 0), (40, 0), (40, 10), (20, 10)])
    s = plantareas.scatter(flat, el, states.BASE)
    assert not shapely.contains_xy(shapely.box(20.01, 0.01, 39.99, 9.99), s.xy[:, 0], s.xy[:, 1]).any()
    assert abs((n0 - len(s)) - 400) < 30
    s_off = plantareas.scatter(flat, plantareas.edit(flat, el, KeepClear=False), states.BASE)
    assert len(s_off) == n0
    f = plantareas.scatter(flat, plantareas.edit(flat, el, EdgeFeather=5.0, KeepClear=False), states.BASE)
    near = shapely.distance(shapely.box(0, 0, 40, 20).boundary, shapely.points(f.xy)) < 2.5
    assert near.sum() < 0.5 * (shapely.distance(shapely.box(0, 0, 40, 20).boundary, shapely.points(s_off.xy)) < 2.5).sum()  # fmt: skip


def test_a_painted_area_follows_its_weights_and_keeps_them_in_the_file(flat, tmp_path):
    el = plantareas.add(flat, shapely.box(-40, -40, -10, -10), "Painted", mode=plantareas.PAINTED, Density=1.0)
    assert len(plantareas.scatter(flat, el, states.BASE)) > 800  # (starts fully on inside its outline)
    g = plantareas.grid(el)
    w = np.zeros_like(g["weights"])
    w[:, : w.shape[1] // 2] = 1.0
    plantareas.set_weights(flat, el, w)
    s = plantareas.scatter(flat, el, states.BASE)
    assert s.xy[:, 0].max() < -23.0 and 380 < len(s) < 520
    flat.save(tmp_path / "p.ifc")
    q = RidgeProject.open(tmp_path / "p.ifc")
    (el2,) = plantareas.all_elements(q)
    assert np.allclose(plantareas.grid(el2)["weights"], w, atol=1 / 255)
    assert plantareas.tag_of(el2) == "P1" and plants.plants(q) == []  # (not a single plant)


def test_in_an_iteration_a_change_is_a_copy_with_the_same_id(flat):
    el = plantareas.add(flat, shapely.box(0, 0, 10, 10), "Lawn")
    sid = states.create_state(flat, "Iteration 1")
    new = plantareas.edit(flat, el, sid, Density=4.0)
    assert new != el and plantareas.tag_of(new) == "P1"
    assert [e.GlobalId for e in plantareas.elements(flat, states.BASE)] == [el.GlobalId]
    assert [e.GlobalId for e in plantareas.elements(flat, sid)] == [new.GlobalId]


def test_status_is_an_event_and_removed_areas_leave_later_phases(flat):
    el = plantareas.add(flat, shapely.box(0, 0, 10, 10), "Old lawn")
    first = phases.phases(flat)[0]["id"]
    later = phases.add_phase(flat, "Phase 2")
    assert plantareas.status_in(flat, el, first) in ("New", "Existing")
    plantareas.set_status(flat, [el], first, "Remove")
    assert plantareas.status_in(flat, el, first) == "Remove"
    assert plantareas.status_in(flat, el, later) == plants.GONE


def test_the_panel_and_session_change_the_mix_and_mode():
    from ridge_core.plantingservice import PlantingService

    assert hasattr(hostsession.HostSession, "planting") and hasattr(PlantingService, "set_planting_area_option")
    keys = [f.key for f in panel.FIELDS["PlantingArea"]]
    assert {"Mode", "Level", "Density", "Plant1", "Share1", "Seed"} <= set(keys)


def test_session_options(flat):
    class S:  # (0.105.2: a stand-in session; Planting Areas' part is its service)
        project, sid, ifc_dirty = flat, states.BASE, False

        def _element(self, guid):
            return flat.model.by_guid(guid)

        def phase_id(self):
            return phases.phases(flat)[0]["id"]

    (a,) = _kinds(flat, "Carex pensylvanica")
    s = S()
    s.planting = __import__("ridge_core.plantingservice", fromlist=["x"]).PlantingService(s)
    guid = s.planting.add_planting_area(shapely.box(0, 0, 20, 20), "Bed")
    guid = s.planting.set_planting_area_option(guid, "Level", "simple")
    guid = s.planting.set_planting_area_option(guid, "Plant1", a.GlobalId)
    el = flat.model.by_guid(guid)
    assert plantareas.mix(el) == [{"plant": a.GlobalId, "share": 100.0}]
    items = s.planting.area_mix_items(guid)  # (its mix: a list of its own, 0.18.6)
    assert [i.label for i in items] == ["Carex pensylvanica"] and items[0].note == "100%"
    guid = s.planting.set_planting_area_option(guid, "Mode", "painted")
    assert plantareas.grid(flat.model.by_guid(guid))["weights"].max() == 1.0
    ok, bad = s.planting.planting_area_scatters()
    assert len(ok) == 1 and not bad and len(ok[0][1]) > 300


def test_status_feather_side_and_slender_blades(flat):
    """Fen 261130: a Status dropdown (not four buttons); the edge feather inward or outward (on the
    feather's line); and the Draft blades' base width, to make them more slender."""

    class S:  # (0.105.2: a stand-in session; Planting Areas' part is its service)
        project, sid, ifc_dirty = flat, states.BASE, False

        def _element(self, guid):
            return flat.model.by_guid(guid)

        def phase_id(self):
            return phases.phases(flat)[0]["id"]

    s = S()
    s.planting = __import__("ridge_core.plantingservice", fromlist=["x"]).PlantingService(s)
    box = shapely.box(0, 0, 40, 20)
    guid = s.planting.add_planting_area(box, "Lawn")
    v = s.planting.planting_area_options(guid)
    keys = [f.key for f, _ in v.fields]
    assert keys[0] == "AreaStatus" and not [b for b, _ in v.buttons if b.startswith("status_")]
    side = next(f for f, _ in v.fields if f.key == "EdgeFeatherSide")
    assert side.beside == "EdgeFeather" and [c for c, _ in side.choices] == ["inside", "outside"]
    guid = s.planting.set_planting_area_option(guid, "AreaStatus", "Existing")
    assert dict((f.key, val) for f, val in s.planting.planting_area_options(guid).fields)["AreaStatus"] == "Existing"
    guid = s.planting.set_planting_area_option(guid, "KeepClear", False)
    hard = plantareas.scatter(flat, flat.model.by_guid(guid), states.BASE)
    guid = s.planting.set_planting_area_option(guid, "EdgeFeather", 5.0)
    inward = plantareas.scatter(flat, flat.model.by_guid(guid), states.BASE)
    guid = s.planting.set_planting_area_option(guid, "EdgeFeatherSide", "outside")
    outward = plantareas.scatter(flat, flat.model.by_guid(guid), states.BASE)
    out_of = ~shapely.contains_xy(box, outward.xy[:, 0], outward.xy[:, 1])
    assert out_of.sum() > 100 and shapely.distance(box, shapely.points(outward.xy[out_of])).max() <= 5.0
    assert shapely.contains_xy(box, inward.xy[:, 0], inward.xy[:, 1]).all() and len(inward) < len(hard)
    assert (~out_of).sum() == pytest.approx(len(hard), rel=0.02)  # (all of it inside)
    wide, _ = plantareas.blade_mesh(0.5)
    slim, _ = plantareas.blade_mesh(0.5, 0.02)
    assert np.ptp(slim[:3, 0]) < np.ptp(wide[:3, 0])


def test_a_mix_is_a_list_of_any_length_with_weights(flat):
    """Fen 261130: "a list ... with the ability to weight the species, not just 4 options"."""

    class S:  # (0.105.2: a stand-in session; Planting Areas' part is its service)
        project, sid, ifc_dirty = flat, states.BASE, False

        def _element(self, guid):
            return flat.model.by_guid(guid)

        def phase_id(self):
            return phases.phases(flat)[0]["id"]

    kinds = _kinds(flat, "Carex pensylvanica", "Festuca rubra", "Aster", "Phlox", "Viola", "Iris")
    s = S()
    s.planting = __import__("ridge_core.plantingservice", fromlist=["x"]).PlantingService(s)
    guid = s.planting.add_planting_area(shapely.box(0, 0, 30, 30), "Mix", Level=plantareas.SIMPLE, Density=1.0)
    v = s.planting.planting_area_options(guid)
    assert v.sublist == "area_mix" and not [f for f, _ in v.fields if f.key.startswith("Plant")]
    for t in kinds:
        guid, k = s.planting.add_area_mix(guid, t.GlobalId)
    assert k == 5
    guid = s.planting.set_area_mix(guid, 0, "share", 400.0)  # weights: 400, 100 × 5 → 4/9, 1/9 each
    items = s.planting.area_mix_items(guid)
    assert [i.label for i in items][:2] == ["Carex pensylvanica", "Festuca rubra"] and len(items) == 6
    assert items[0].info == "400" and items[0].note == "44%" and items[1].note == "11%"
    c = plantareas.scatter(flat, flat.model.by_guid(guid), states.BASE).counts()
    assert c[kinds[0].GlobalId] / sum(c.values()) == pytest.approx(4 / 9, abs=0.04) and len(c) == 6
    f, val = s.planting.area_mix_options(guid, 1).fields[0]
    assert f.key == "plant" and val == kinds[1].GlobalId and len(f.choices) == 6
    guid = s.planting.set_area_mix(guid, 1, "plant", kinds[5].GlobalId)
    guid = s.planting.remove_area_mix(guid, 0)
    assert [i.label for i in s.planting.area_mix_items(guid)][0] == "Iris"
    with pytest.raises(ValueError):
        for _ in range(10):
            guid, _k = s.planting.add_area_mix(guid)  # (every plant in it already)


def test_a_model_added_to_the_scene_becomes_a_plant_named_from_it(flat):
    """Fen 261130: a Botaniq model added to the scene, "add as plant": its name gives the species
    and type; adding the same model twice gives the same plant."""
    from ridge_core import plantmodels, plants

    assert plantmodels.name_from_model("bq_Tree_Acer-pseudoplatanus_C_summer") == ("Acer pseudoplatanus", "Tree")
    assert plantmodels.name_from_model("bq_Flower_Bunias-orientalis_A_summer.001") == (
        "Bunias orientalis",
        "Forb",
    )
    assert plantmodels.name_from_model("My_oak") == ("My oak", "Tree")

    from ridge_core.plantingservice import PlantingService
    from ridge_core.plantservice import PlantService

    class S:  # (a stand-in for the session: its plants and Planting Areas, services since 0.105)
        project, sid, ifc_dirty = flat, states.BASE, False

    s = S()
    s.planting, s.plants = PlantingService(s), PlantService(s)
    guid = s.plants.plant_from_model("bq_Shrub_Cornus-sericea_B_summer")
    t = flat.model.by_guid(guid)
    assert t.Name == "Cornus sericea" and plants.plant_type(t) == "Shrub" and s.ifc_dirty
    assert s.plants.plant_from_model("bq_Shrub_Cornus-sericea_A_autumn") == guid


def test_a_clearing_removes_the_plants_of_its_types_inside_from_its_phase_on(flat, tmp_path):
    """Fen 261205: "the concept of 'clearing' ... draw a polygon onto the terrain to remove the trees ...
    remove the trees where the trunk hits within the polygon"; "you can select clearing by type too, so it
    could just be trees and not shrubs ... It would also apply to point cloud"."""
    import numpy as np

    from ridge_core import clearing, panel, phases, plants, states
    from ridge_core.hostsession import HostSession
    from ridge_core.project import RidgeProject
    from ridge_core.sampling import GradeSampler

    p = flat
    g = GradeSampler(p, states.BASE)
    oak = plants.add_species(p, "Quercus alba", "White oak", 40.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    holly = plants.add_species(p, "Ilex verticillata", "Winterberry", 8.0, 6.0)
    plants.set_plant_type(p, holly, "Shrub")
    inside = plants.place_plant(p, oak, 10.0, 10.0, g)
    outside = plants.place_plant(p, oak, 60.0, 10.0, g)
    shrub = plants.place_plant(p, holly, 12.0, 12.0, g)
    kept = plants.place_plant(p, oak, 15.0, 15.0, g)
    pid = phases.phases(p)[-1]["id"]
    plants.set_status(p, [kept], pid, "Kill")  # (its own status in that phase: kept as it is)
    el = clearing.add(p, shapely.box(0, 0, 30, 30), "North woods", pid, types=("Tree",))
    assert el.is_a("IfcAnnotation") and clearing.types_of(el) == ("Tree",)
    assert plants.status_in(p, inside, pid) == "Remove"
    assert plants.status_in(p, outside, pid) != "Remove" and plants.status_in(p, shrub, pid) != "Remove"
    assert plants.status_in(p, kept, pid) == "Kill"
    assert not plants._events(inside)  # (nothing written on the plant: worked out from the clearing)
    clearing.set_type(p, el, "Shrub", True)
    assert plants.status_in(p, shrub, pid) == "Remove"
    assert clearing.cleared(p, el)[0] == 2
    # the point clouds: vegetation of its types inside, and points with no class; never the ground
    xy = np.array([[5, 5], [5, 5], [5, 5], [5, 5], [50, 50]], float)
    cls = np.array([5, 4, 2, 1, 5])
    assert clearing.point_mask(p, pid, xy, cls).tolist() == [True, True, False, True, False]
    # the shared panel and the session
    s = HostSession()
    s.project, s.sid = p, states.BASE
    rows = s.clearings.clearing_items()
    assert [(r.name, r.note) for r in rows] == [("North woods", "Tree, Shrub")]
    v = s.clearings.clearing_options(el.GlobalId)
    vals = {f.key: val for f, val in v.fields}
    assert vals["ClearingPhase"] == pid and vals["ClearTree"] and vals["ClearShrub"] and not vals["ClearGrass"]
    assert v.lines[0].startswith("Removes 2 plants")
    s.clearings.set_clearing_option(el.GlobalId, "ClearTree", False)
    assert plants.status_in(p, inside, pid) == "Remove"  # (0.105.15: held until Refresh)
    clearing.release(p)
    assert plants.status_in(p, inside, pid) != "Remove"
    assert panel.section("clearing").title == "Clearing"
    keys = panel.SECTION_KEYS
    assert keys.index("clearing") == keys.index("planting_areas") + 1  # (under Planting Areas)
    # kept in the IFC
    f = tmp_path / "c.ifc"
    p.save(f)
    q = RidgeProject.open(f)
    assert [e.Name for e in clearing.all_clearings(q)] == ["North woods"]
    s.clearings.remove_clearing(el.GlobalId)
    assert clearing.all_clearings(p) == []


def test_clearings_are_a_standard_list(flat):
    """0.105.9 (the outside review's R4): the Clearings list through the standard list (listkinds.Clearings): its
    rows, options, +, rename, a button and the bin, as the session's clearings service does them."""
    from ridge_core import listkinds, panel, phases, plants, states
    from ridge_core.hostsession import HostSession
    from ridge_core.sampling import GradeSampler

    p = flat
    oak = plants.add_species(p, "Quercus alba", "White oak", 40.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    tree = plants.place_plant(p, oak, 10.0, 10.0, GradeSampler(p, states.BASE))
    s = HostSession()
    s.project, s.sid = p, states.BASE
    assert listkinds.get("clearing") is not None and listkinds.get("clearing").adds == (
        "clearing_draw",
        "clearing_outline",
        "clearing_from_faces",  # (0.105.23: a roof's faces, selected in Blender)
        "clearing_hardscape",  # (0.105.28, experimental: one for each hardscape, following it)
    )
    assert "clearing_outline" in panel.LABELS and "clearing_outline" in panel.TIPS
    with pytest.raises(ValueError, match="takes an outline"):
        s.kept_add("clearing", "clearing_outline", None)
    guid = s.kept_add("clearing", "clearing_outline", shapely.box(0, 0, 30, 30), "North woods")
    assert [r.id for r in s.kept_items("clearing")] == [r.id for r in s.clearings.clearing_items()] == [guid]
    v = s.kept_options("clearing", guid)
    assert v is not None and {f.key for f, _v in v.fields} == {
        f.key for f, _v in s.clearings.clearing_options(guid).fields
    }
    pid = phases.phases(p)[-1]["id"]
    s.kept_set_option("clearing", guid, "ClearingPhase", pid)
    from ridge_core import clearing as _clearing

    _clearing.release(p)  # (0.105.15: what Refresh does)
    assert plants.status_in(p, tree, pid) == "Remove"
    assert s.kept_rename("clearing", guid, "South woods") and s.kept_items("clearing")[0].name == "South woods"
    with pytest.raises(KeyError):
        s.kept_action("clearing", guid, "no_such_button")
    assert s.kept_remove("clearing", guid) and s.kept_items("clearing") == []
    _clearing.release(p)
    assert plants.status_in(p, tree, pid) != "Remove"  # (what it cleared comes back, at Refresh)
