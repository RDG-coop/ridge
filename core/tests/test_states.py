import ifcopenshell
import ifcopenshell.api
import ifcopenshell.geom
import ifcopenshell.util.element
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import phases, plants, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.sampling import GradeSampler
from test_hardscape import flat  # noqa: F401 (the fixture)

TILE = 50.0


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("States test", EPSG, *ORIGIN, tile_size=TILE)
    existing = terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata)
    for key, tin in existing.items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE, survey="synthetic")
    # base design: a pad
    for key, tin in terrain.pad_tiles(existing, shapely.box(-40, -20, 20, 20), 4.0).items():
        terrain.write_tile(p, key, tin, "NEW", TILE)
    grade = GradeSampler(p)
    oak = plants.add_species(p, "Oak")
    pine = plants.add_species(p, "Pine")
    p.trees = [
        plants.place_plant(p, oak, x, y, grade, fid=i) for i, (x, y) in enumerate([(-120, 60), (80, -90), (130, 100)])
    ]
    p.existing, p.oak, p.pine = existing, oak, pine
    return p


def view_signature(p, sid):
    """Everything a state shows: tiles (key -> element) and plant positions."""
    tiles = {k: e.GlobalId for k, e in terrain.terrain_view(p, sid).items()}
    pl = {
        e.GlobalId: tuple(np.round(states.position(p, e, sid), 6))
        for e in plants.plants(p)
        if states.visible(p, e, sid)
    }
    return tiles, pl


def test_tiles_are_full_resolution_and_watertight(proj, synthetic_dem):
    z, _, nodata = synthetic_dem
    tins = proj.existing
    assert sum(len(t.triangles) for t in tins.values()) == len(
        terrain.dem_to_tin(*synthetic_dem[:2], proj, nodata).triangles
    )
    # neighbouring tiles share identical edge vertices
    a, b = tins[(0, 0)], tins[(1, 0)]
    shared = set(map(tuple, np.round(a.points, 9))) & set(map(tuple, np.round(b.points, 9)))
    assert len(shared) > 10


def test_iteration_overrides(proj):
    p = proj
    it = states.create_state(p, "Iteration 1")
    grade_it = GradeSampler(p, it)
    moved, removed = p.trees[0], p.trees[1]
    plants.move_plant(p, moved, -100, 40, grade_it, it)
    plants.remove_plant(p, removed, it)
    added = plants.place_plant(p, p.pine, 0, 120, grade_it, fid=9, sid=it)

    assert states.visible(p, removed, states.BASE) and not states.visible(p, removed, it)
    assert not states.visible(p, added, states.BASE) and states.visible(p, added, it)
    assert states.position(p, moved, it)[:2] == [-100, 40]
    assert plants.plant_xyz(moved)[:2] == pytest.approx((-120, 60))  # base untouched

    # a nested iteration inherits Iteration 1 and overrides further
    it_b = states.create_state(p, "Iteration 1b", parent=it)
    assert states.visible(p, added, it_b) and not states.visible(p, removed, it_b)


def test_state_only_elements_are_invisible_to_standard_viewers(proj):
    p = proj
    it = states.create_state(p, "Iteration 1")
    added = plants.place_plant(p, p.pine, 0, 120, GradeSampler(p, it), fid=9, sid=it)
    assert added.Representation is None  # nothing to draw; still in the site (SPS005, 0.11)
    assert ifcopenshell.util.element.get_container(added) == p.site
    shown = set()
    it_geom = ifcopenshell.geom.iterator(ifcopenshell.geom.settings(), p.model, include=plants.plants(p))
    if it_geom.initialize():
        while True:
            shown.add(it_geom.get().guid)
            if not it_geom.next():
                break
    assert added.GlobalId not in shown
    assert all(t.GlobalId in shown for t in p.trees)
    # state-only terrain tiles are skipped too, and still readable by Ridge
    key, tin = next(iter(p.existing.items()))
    tile = terrain.write_tile(p, key, tin, "NEW", TILE, state_id=it)
    g = ifcopenshell.geom.iterator(ifcopenshell.geom.settings(), p.model, include=[tile])
    assert not g.initialize()
    np.testing.assert_allclose(terrain.read_surface(tile).points, tin.points, atol=6e-4)  # stored to 0.001


def test_iteration_terrain(proj):
    p = proj
    it = states.create_state(p, "Lower pad")
    base_view = terrain.terrain_view(p, states.BASE)
    # Lower pad: hide base proposed tiles, add its own
    for el in terrain.surfaces(p, "NEW"):
        states.set_override(p, el, it, vis=False)
    for key, tin in terrain.pad_tiles(p.existing, shapely.box(-40, -20, 20, 20), 1.0).items():
        terrain.write_tile(p, key, tin, "NEW", TILE, state_id=it)
    it_view = terrain.terrain_view(p, it)
    assert set(it_view) == set(base_view)
    z_base = GradeSampler(p).sample([(0, 0)])[0]
    z_it = GradeSampler(p, it).sample([(0, 0)])[0]
    assert z_base == pytest.approx(4.0) and z_it == pytest.approx(1.0)
    # trees re-drape to the iteration's grade only in the iteration
    n = plants.redrape(p, it)
    assert all(states.visible(p, t, it) for t in p.trees)
    assert n >= 0


def test_promote_preserves_every_view(proj):
    p = proj
    it = states.create_state(p, "Iteration 1")
    it_b = states.create_state(p, "Iteration 1b", parent=it)
    other = states.create_state(p, "Other")
    g = GradeSampler(p, it)
    plants.move_plant(p, p.trees[0], -100, 40, g, it)
    plants.remove_plant(p, p.trees[1], it)
    added = plants.place_plant(p, p.pine, 0, 120, g, fid=9, sid=it)
    plants.move_plant(p, added, 10, 125, GradeSampler(p, it_b), it_b)
    plants.remove_plant(p, p.trees[2], other)
    for el in terrain.surfaces(p, "NEW"):  # Iteration 1 regrades
        states.set_override(p, el, it, vis=False)
    for key, tin in terrain.pad_tiles(p.existing, shapely.box(-60, -20, 0, 30), 2.0).items():
        terrain.write_tile(p, key, tin, "NEW", TILE, state_id=it)

    before = {s: view_signature(p, s) for s in (states.BASE, it, it_b, other)}
    former = states.promote(p, it)
    assert [s for s in states.states(p) if s["id"] == it] == []
    assert view_signature(p, states.BASE) == before[it]  # new base = iteration
    assert view_signature(p, former) == before[states.BASE]  # old base preserved
    assert view_signature(p, it_b) == before[it_b]  # child unchanged
    assert view_signature(p, other) == before[other]  # sibling unchanged
    assert ifcopenshell.util.element.get_container(added) is not None  # now standard


def _schema_errors(path):
    import ifcopenshell.validate

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(str(path), log, express_rules=True)
    return [x for x in log.statements if x.get("level", "").lower() == "error"]


def test_files_with_states_are_valid_ifc(proj, tmp_path):
    p = proj
    it = states.create_state(p, "Iteration 1")
    plants.remove_plant(p, p.trees[1], it)
    plants.place_plant(p, p.pine, 0, 120, GradeSampler(p, it), fid=9, sid=it)
    key, tin = next(iter(p.existing.items()))
    terrain.write_tile(p, key, tin, "NEW", TILE, state_id=it)
    path = p.save(tmp_path / "states.ifc")
    assert _schema_errors(path) == []
    q = RidgeProject.open(path)  # states survive save/open
    assert [s["name"] for s in phases.states_of(q, "proposed")] == ["Base", "Iteration 1"]
    assert view_signature(q, it) == view_signature(p, it)


def test_flatten_is_clean_ifc(proj, tmp_path):
    p = proj
    it = states.create_state(p, "Iteration 1")
    plants.remove_plant(p, p.trees[1], it)
    plants.place_plant(p, p.pine, 0, 120, GradeSampler(p, it), fid=9, sid=it)
    flat = states.flatten(p, it)
    path = flat.save(tmp_path / "flat.ifc")
    assert _schema_errors(path) == []
    f = ifcopenshell.open(str(path))
    assert not [t for t in f.by_type("IfcTypeProduct") if t.Name == states.HOLDER_NAME]
    assert "Ridge_StateOverrides" not in f.to_string() and "Ridge_States" not in f.to_string()
    names = sorted(e.Name for e in plants.plants(flat))
    assert len(names) == 3 and any(n.startswith("Pine") for n in names)
    # the original project is untouched
    assert len(phases.states_of(p, "proposed")) == 2


def test_every_element_is_in_the_site_even_an_iterations_own(proj):
    """buildingSMART's rules, run on a Ridge file (0.11): SPS005 (an iteration's proposed-grade
    tiles in no spatial structure) and SPS007 (an iteration's Area outline, an annotation, not in
    the site). Each is placed in the site, still with no shape of its own (so drawn nowhere); an
    older file is put right by the tidy before each save."""
    from ridge_core import grading, housekeeping

    p = proj
    it = states.create_state(p, "Iteration 1")
    area = grading.add_area(p, shapely.box(-10, 60, 10, 80), 2.0, name="House pad", sid=it)
    tiles = {k: e for k, e in terrain.terrain_view(p, it).items()}
    for el in [area, *tiles.values()]:
        assert ifcopenshell.util.element.get_container(el) == p.site, el
    # an older file: taken out of the site, as 0.10 did; the tidy puts it back
    ifcopenshell.api.run("spatial.unassign_container", p.model, products=[area])
    assert housekeeping.tidy(p).get("contained") == 1
    assert ifcopenshell.util.element.get_container(area) == p.site
    assert not housekeeping.tidy(p).get("contained")  # nothing left
    cuts = p.model.by_type("IfcEarthworksCut")
    assert all(not c.ContainedInStructure for c in cuts)


def test_an_empty_iteration_starts_with_none_of_its_phases_elements(proj, tmp_path):
    """Fen 261201: "the option to base it on 'empty' so it comes with none of the other states items",
    [Empty] last in Based on. What it adds shows in it (and in iterations based on it); the context
    still shows; it can be promoted; it is kept in the file."""
    from ridge_core import grading, hostsession, panel

    p = proj
    area = grading.add_area(p, shapely.box(30, 30, 40, 40), 6.0)
    phases.assign(p, area, phases.phase_of_state(p, states.BASE))
    designed = [e for e in states.stateful_elements(p) if phases.phase_of(p, e) is not None
                and states.visible(p, e, states.BASE)]  # fmt: skip
    assert designed and area in designed

    class S(hostsession.HostSession):
        def __init__(self, p):
            self.project, self.sid, self.ifc_dirty = p, states.BASE, False

        def show(self):
            pass

    s = S(p)
    choices = panel.state_base_choices(s.state_list())
    assert choices[-1] == (panel.EMPTY_STATE, "[Empty]")
    empty = s.new_state("Clean slate", panel.EMPTY_STATE)
    assert states.is_empty(p, empty) and s.sid == empty
    assert not any(states.visible(p, e, empty) for e in designed)
    assert all(states.visible(p, e, states.BASE) for e in designed)  # Base untouched
    new = grading.add_area(p, shapely.box(0, 0, 10, 10), 5.0, sid=empty)
    phases.assign(p, new, phases.phase_of_state(p, empty))
    assert states.visible(p, new, empty) and not states.visible(p, new, states.BASE)
    child = states.create_state(p, "Based on it", empty)
    assert states.visible(p, new, child) and not states.visible(p, area, child)
    p.save(tmp_path / "e.ifc")
    q = RidgeProject.open(tmp_path / "e.ifc")
    assert states.is_empty(q, empty) and not states.visible(q, q.model.by_guid(area.GlobalId), empty)
    states.promote(p, empty)
    assert states.visible(p, new, states.BASE) and not states.visible(p, area, states.BASE)


def test_an_empty_iteration_has_its_phases_starting_terrain(proj):
    """An [Empty] iteration has no terrain operations of its own: its ending terrain is its start."""
    from ridge_core import grading
    from ridge_core.refresh import refresh

    p = proj
    grading.add_area(p, shapely.box(-40, -20, 20, 20), 4.0)  # Base's own grading
    refresh(p)
    assert any(terrain.status_of(e) == "NEW" for e in terrain.terrain_view(p, states.BASE, "FINISHED").values())
    empty = states.create_state(p, "Empty", states.BASE, empty=True)
    refresh(p, sid=empty)
    fin = terrain.terrain_view(p, empty, "FINISHED")
    start = terrain.terrain_view(p, empty, "EXISTING")
    assert fin.keys() == start.keys()
    assert all(terrain.status_of(fin[k]) != "NEW" or terrain.same(fin[k], start[k]) for k in fin)


def test_while_a_promote_regrades_the_session_already_shows_the_base(proj, monkeypatch):
    """0.61.1 (Fen 261214, promoting a design state to Base in QGIS: "While the terrain section's info: KeyError:
    '82601ddd'"): QGIS promotes in the background and its panel redraws meanwhile; the promoted state's id was
    already gone while the session still showed it. Now the session shows the Base before it is regraded."""
    from ridge_core import hostsession, refresh as refresh_mod

    class S(hostsession.HostSession):
        pass

    s = S()
    s.project = proj
    it = states.create_state(proj, "Lower")
    s.sid = it
    seen = []
    real = refresh_mod.refresh

    def watching(project, *a, **k):
        seen.append(phases.phase_of_state(project, s.sid))  # (what the panel reads while it runs)
        return real(project, *a, **k)

    monkeypatch.setattr(refresh_mod, "refresh", watching)
    s.promote(show=False)
    assert seen and s.sid == states.BASE


def test_settings_changed_in_an_iteration_are_that_iterations_alone(flat):  # noqa: F811
    """0.105.27, the design-state audit (Fen 261222: "Everything in the Lib panel is independent of design states,
    everything else is by design state"): an object's Follow ground and a Planting Area's land cover, changed in an
    iteration, are that iteration's; the Base keeps its own; an iteration made after inherits its parent's."""
    from ridge_core import objects, plantareas, soilcarbon
    from ridge_core.project import Chunk
    from ridge_core.pset_cache import cached_pset

    p = flat
    verts = np.array([[0, 0, 0], [4, 0, 0], [0, 4, 0], [0, 0, 4]], float)
    tris = np.array([[0, 1, 2], [0, 1, 3], [1, 2, 3], [0, 2, 3]])
    el = objects.add_mesh_element(p, Chunk.ENTOURAGE, "Bench", verts, tris, np.eye(4))
    objects.set_follows_ground(p, el, False)
    a = states.create_state(p, "A")
    assert states.value(p, el, a, "FollowGround", False) is False
    objects.set_follows_ground(p, el, True, a)
    assert objects.follows_ground(el, p, a) and not objects.follows_ground(el, p, states.BASE)
    assert not objects.follows_ground(el)  # (the element itself: the Base's)
    b = states.create_state(p, "B", parent=a)
    assert objects.follows_ground(el, p, b)  # (inherited from A)
    objects.set_follows_ground(p, el, False, b)
    assert not objects.follows_ground(el, p, b) and objects.follows_ground(el, p, a)

    area = plantareas.add(p, shapely.box(10, 10, 40, 40), "Meadow", plantareas.MODES[0][0], states.BASE)
    soilcarbon.set_area(p, area, cover="deciduous")
    copy = plantareas.edit(p, area, a, Seed=3)
    assert copy is not area and (cached_pset(copy, soilcarbon.PSET) or {}).get("DesignCover") == "deciduous"
    soilcarbon.set_area(p, copy, cover="meadow")
    assert (cached_pset(area, soilcarbon.PSET) or {}).get("DesignCover") == "deciduous"
    assert states.visible(p, copy, a) and not states.visible(p, area, a) and states.visible(p, area, states.BASE)


def test_a_plant_changed_in_an_iteration_is_that_iterations_plant(flat):  # noqa: F811
    """0.105.27, the design-state audit: one plant's own planted size, its species and Never cut, changed in an
    iteration, are that iteration's: a copy of the plant there (where it stands there, its species, its own values,
    its phase), the original hidden there and as it was everywhere else. In a Base, and for a plant added in the
    iteration, the plant itself is changed."""
    from ridge_core import plantbrowser
    from ridge_core.pset_cache import cached_pset

    p = flat
    grade = GradeSampler(p)
    oak, elm = plants.add_species(p, "Oak"), plants.add_species(p, "Elm")
    tree = plants.place_plant(p, oak, 50.0, 60.0, grade)
    plantbrowser.set_plant_value(p, tree, "PlantedHeight", 6.0)
    assert plants.own(p, tree, states.BASE) is tree
    a = states.create_state(p, "A")
    states.set_override(p, tree, a, pos=[70.0, 80.0, 300.0])  # (moved in A)
    mine = plants.own(p, tree, a)
    assert mine is not tree and mine.GlobalId != tree.GlobalId
    assert states.visible(p, mine, a) and not states.visible(p, tree, a)
    assert states.visible(p, tree, states.BASE) and not states.visible(p, mine, states.BASE)
    assert [round(v, 3) for v in states.position(p, mine, a)[:2]] == [70.0, 80.0]
    assert ifcopenshell.util.element.get_type(mine) == oak and phases.phase_of(p, mine) == phases.phase_of(p, tree)
    assert plantbrowser.plant_own(mine)["PlantedHeight"] == 6.0
    plantbrowser.set_plant_value(p, mine, "PlantedHeight", 9.0)
    assert plants.set_species(p, [mine], elm) == 1
    assert plantbrowser.plant_own(tree)["PlantedHeight"] == 6.0 and ifcopenshell.util.element.get_type(tree) == oak
    assert (cached_pset(tree, "Ridge_Plant") or {}).get("Species") == "Oak"
    assert plants.own(p, mine, a) is mine  # (it exists only there: itself)
    shown = [e for e in plants.plants(p) if states.visible(p, e, a)]
    assert shown == [mine] and [e for e in plants.plants(p) if states.visible(p, e, states.BASE)] == [tree]
