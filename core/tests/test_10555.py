"""0.105.55 (Fen 261224): a built thing's Name, Created in and Demolished in; deleting it in a later phase."""

import pytest
from test_fromscan import site  # noqa: F401 (the fixture)
from test_sectionviews import proj  # noqa: F401 (the fixture)

from ridge_core import earthworks, edits, hardscape, panel, phases, states
from ridge_core.hostsession import HostSession


def _session(p):
    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    return s


def _two_phases(p):
    if len(phases.phases(p)) < 2:
        phases.add_phase(p, "Proposed")
    first, last = phases.phases(p)[0]["id"], phases.phases(p)[-1]["id"]
    return first, last, phases.base_of(p, first), phases.base_of(p, last)


def test_a_hardscapes_name_created_in_and_demolished_in(proj):  # noqa: F811
    """Fen 261224: "Could additive objects ... all have under the list their first input be name, second be
    'Created in', and third be 'Demolished In'"; "the 'created in' phase would always default to the one that you
    created it in, the Demolished in would always default to 'Never'". A thing stands from the phase it was
    created in up to the one it is demolished in; demolished, its dig-out goes back in as fill ("Put it back")."""
    p = proj
    first, last, b_first, b_last = _two_phases(p)
    s = _session(p)
    s.sid = b_first
    barn = hardscape.add(p, hardscape.AREA, "Barn pad", sid=b_first,
                         coords=[(0.0, 0.0), (20.0, 0.0), (20.0, 12.0), (0.0, 12.0)])  # fmt: skip
    phases.assign(p, barn, first)
    keys = [
        f.key
        for f, _v in s.list_life("hardscape", barn.GlobalId, s.hardscape.hardscape_options(barn.GlobalId)).fields
    ]
    assert keys[:3] == [panel.NAME_KEY, panel.PHASE_KEY, panel.DEMOLISHED_KEY]  # (the first three)
    vals = {
        f.key: (f, v)
        for f, v in s.list_life("hardscape", barn.GlobalId, s.hardscape.hardscape_options(barn.GlobalId)).fields
    }
    assert vals[panel.NAME_KEY][1] == "Barn pad" and vals[panel.PHASE_KEY][1] == first
    f, gone = vals[panel.DEMOLISHED_KEY]
    assert gone == panel.NEVER and [c for c, _l in f.choices] == [panel.NEVER, last]  # (Never, or a later phase)
    assert states.visible(p, barn, b_first) and states.visible(p, barn, b_last)
    # its name
    s.set_list_life("hardscape", barn.GlobalId, panel.NAME_KEY, "Old barn pad")
    assert barn.Name == "Old barn pad"
    with pytest.raises(ValueError, match="name"):
        s.set_list_life("hardscape", barn.GlobalId, panel.NAME_KEY, "  ")
    # demolished in Proposed: there in Existing, gone from Proposed on
    s.set_list_life("hardscape", barn.GlobalId, panel.DEMOLISHED_KEY, last)
    assert phases.demolished_in(barn) == last
    assert states.visible(p, barn, b_first) and not states.visible(p, barn, b_last)
    assert barn in hardscape.elements(p, b_first) and barn not in hardscape.elements(p, b_last)
    it = states.create_state(p, "Try", parent=b_last)
    assert not states.visible(p, barn, it)  # (nor in that phase's iterations)
    # its dig-out goes back in, as fill, in the phase it is demolished in
    dug = [r for r in earthworks._hardscape_rows(p, b_first) if r["source"] == barn.GlobalId]
    back = [r for r in earthworks._hardscape_rows(p, b_last) if r["source"] == barn.GlobalId]
    assert len(dug) == 1 and dug[0]["cut"] > 0 and len(back) == 1
    assert back[0]["fill"] == pytest.approx(dug[0]["cut"]) and back[0]["cut"] == 0 and "put back" in back[0]["name"]
    # never again: it stays
    s.set_list_life("hardscape", barn.GlobalId, panel.DEMOLISHED_KEY, panel.NEVER)
    assert states.visible(p, barn, b_last) and not phases.demolished_in(barn)
    # it cannot be demolished in the phase it was created in, or before it
    with pytest.raises(ValueError, match="after the one it was created in"):
        phases.set_demolished(p, barn, first)
    # created later than it was demolished: no longer demolished
    s.set_list_life("hardscape", barn.GlobalId, panel.DEMOLISHED_KEY, last)
    s.set_list_life("hardscape", barn.GlobalId, panel.PHASE_KEY, last)
    assert phases.phase_of(p, barn) == last and not phases.demolished_in(barn) and states.visible(p, barn, b_last)


def test_deleting_a_built_thing_in_a_later_phase_demolishes_it_there(proj):  # noqa: F811
    """Fen 261224: "if you manually delete (using blender or qgis) an object in a phase after it was created....
    Id say it becomes demolished in that phase, and still exists in prior phases it was created in, but if you
    manually delete in the phase it was created in, it outright deleted." In an iteration of the later phase it is
    gone from that iteration only."""
    p = proj
    first, last, b_first, b_last = _two_phases(p)
    shed = hardscape.add(p, hardscape.AREA, "Shed", sid=b_first, coords=[(0.0, 0.0), (9.0, 0.0), (9.0, 9.0)])
    walk = hardscape.add(p, hardscape.AREA, "Walk", sid=b_first, coords=[(20.0, 0.0), (29.0, 0.0), (29.0, 9.0)])
    for el in (shed, walk):
        phases.assign(p, el, first)
    it = states.create_state(p, "Try", parent=b_last)
    edits.delete(p, walk, it)  # (in an iteration of Proposed: gone there only)
    assert not states.visible(p, walk, it) and states.visible(p, walk, b_last) and not phases.demolished_in(walk)
    edits.delete(p, shed, b_last)  # (in Proposed's Base: demolished in Proposed)
    assert phases.demolished_in(shed) == last and shed in hardscape.all_elements(p)
    assert (
        states.visible(p, shed, b_first) and not states.visible(p, shed, b_last) and not states.visible(p, shed, it)
    )
    guid = shed.GlobalId
    edits.delete(p, shed, b_first)  # (in the phase it was created in: deleted)
    assert guid not in [e.GlobalId for e in hardscape.all_elements(p)]


def test_the_other_lists_have_their_name_and_created_in_first(site, tmp_path):  # noqa: F811
    """Fen 261224: terrain operations, plants, planting areas and clearings have their Name and Created in first
    (an operation and a clearing are never demolished; "Re plants, their status can stay"); a structure has its
    Name before the Built in and Demolished in it had. A row that is not a built thing of its own (a species) is
    as it was."""
    import shapely
    from test_fromscan import E0, H0, N0

    from ridge_core import fromscan, pads, plants
    from ridge_core.fromscan_sample import sample

    p = site
    first, last, b_first, b_last = _two_phases(p)
    s = _session(p)
    s.sid = b_last
    run = fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5))
    fromscan.bring_in_trees(p, run)
    fromscan.bring_in_buildings(p, run)

    def keys(key, ident, view):
        return [f.key for f, _v in s.list_life(key, ident, view).fields]

    # a plant: Name, Created in, then what it had (its Status among it); no Demolished in
    tree = fromscan.scanned(p, "tree")[0]
    k = keys("plants", tree.GlobalId, s.plants.plant_options(tree.GlobalId))
    assert k[:2] == [panel.NAME_KEY, panel.PHASE_KEY] and "PlantStatus" in k and panel.DEMOLISHED_KEY not in k
    assert s.set_list_life("plants", tree.GlobalId, panel.NAME_KEY, "The old oak") and tree.Name == "The old oak"
    t = next(iter(plants.species_types(p).values()))
    v = s.plants.plant_options(t.GlobalId)
    before = [f.key for f, _v in v.fields]
    assert keys("plants", t.GlobalId, v) == before  # (a species' row: as it was)
    assert not s.set_list_life("plants", t.GlobalId, panel.NAME_KEY, "x")
    # a structure: its Name, then its own Created in ("Built in") and Demolished in
    b = fromscan.buildings(p)[0]
    if b is not None:
        k = keys("buildings", b.GlobalId, s.structures.building_options(b.GlobalId))
        assert k[:3] == [panel.NAME_KEY, "BuildingBuilt", "BuildingDemolished"]
        f = next(f for f, _v in s.structures.building_options(b.GlobalId).fields if f.key == "BuildingBuilt")
        assert f.label == "Created in"
    # a terrain operation: Name and Created in; it is put in the other phase from there
    pad = pads.add_pad(p, shapely.box(5, 5, 15, 15), 0.0, sid=b_last)
    phases.assign(p, pad, last)
    k = keys("operations", pad.GlobalId, s.operation_options(pad.GlobalId))
    assert k[:2] == [panel.NAME_KEY, panel.PHASE_KEY] and panel.DEMOLISHED_KEY not in k
    assert s.set_list_life("operations", pad.GlobalId, panel.PHASE_KEY, first) and phases.phase_of(p, pad) == first
    # a list that has none: untouched
    assert s.list_life("sections", "x", None) is None and not s.set_list_life("sections", "x", panel.NAME_KEY, "y")


def test_a_section_draws_the_buildings_it_sees_and_cuts(site, tmp_path):  # noqa: F811
    """Fen 261224, of a section drawing: "the building doesnt show up at all" and "The trees arent using their
    profiles, many of them are those lollipop style". A building beyond the line within its depth is drawn as it
    is seen from the line; one the line passes through is drawn where it is cut; in the PDF and the DXF. A tree
    whose species has no model is an uneven crown on a trunk, turned by where it stands."""
    import numpy as np
    from test_fromscan import E0, H0, N0

    from ridge_core import cadexport, fromscan, plantmodels, sectionviews, terrain
    from ridge_core.fromscan_sample import sample

    p = site
    z, gt = np.full((40, 40), 300.0), (E0 - 200.0, 10.0, 0.0, N0 + 200.0, 0.0, -10.0)
    for key, tin in terrain.dem_to_tiles(z, gt, p, 100.0, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", 100.0)
    run = fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5))
    fromscan.bring_in_buildings(p, run)
    b = fromscan.buildings(p)[0]
    x0, y0, x1, y1 = fromscan.footprint(p, b).bounds
    cy = (y0 + y1) / 2.0
    s = _session(p)

    def cut_at(y, name):
        # (west to east: looking to the left of the line is looking north)
        g = s.sections.add_section((x0 - 20.0, y), (x1 + 20.0, y), name=name)
        return g, s.sections.section_cut(g)

    # the line through the building: cut where it passes, and what stands beyond it seen
    g, c = cut_at(cy, "Through")
    (mine,) = [q for q in c.buildings if q["name"] == (b.Name or "")]
    assert mine["cut"] and mine["seen"] and mine["behind"] == 0.0
    xs = [q[0] for sg in mine["cut"] for q in sg]
    assert min(xs) == pytest.approx(20.0, abs=2.0) and max(xs) == pytest.approx(20.0 + (x1 - x0), abs=2.0)  # (eaves)
    top = max(q[1] for sg in mine["cut"] for q in sg)
    assert c.z_range()[1] >= top  # (the sheet takes its roof in)
    page = s.sections.section_page(g)
    assert any(k == "text" and a[2] == (b.Name or "") for k, a in page.ops)
    got = cadexport.read_dxf(s.sections.section_dxf(g, tmp_path / "s.dxf"))
    assert {"RIDGE-SECT-BUILDINGS", "RIDGE-SECT-BUILDINGS-CUT"} <= set(got["layers"])
    # the line in front of it: seen whole, nothing cut
    _g, c = cut_at(y0 - 10.0, "In front")
    (mine,) = [q for q in c.buildings if q["name"] == (b.Name or "")]
    assert not mine["cut"] and mine["seen"] and mine["behind"] == pytest.approx(10.0, abs=2.0)
    ring = np.vstack(mine["seen"])
    assert ring[:, 0].min() == pytest.approx(20.0, abs=2.0) and ring[:, 0].max() == pytest.approx(
        20.0 + x1 - x0, abs=2
    )
    # the line behind it: it is on the viewer's side, not drawn
    _g, c = cut_at(y1 + 10.0, "Behind")
    assert not [q for q in c.buildings if q["name"] == (b.Name or "")]
    # a tree with no model: one high and one wide, not a circle, and not the same turned another way
    a1 = plantmodels.profile_for(None, "Tree", 40.0, 30.0, seed=1)
    a2 = plantmodels.profile_for(None, "Tree", 40.0, 30.0, seed=2)
    assert a1[:, 1].max() == pytest.approx(40.0) and np.ptp(a1[:, 0]) == pytest.approx(30.0, abs=1.5)
    assert a1.shape == a2.shape and not np.allclose(a1, a2)
    assert sectionviews  # (the module the cut is worked out in)


def test_a_lists_bin_follows_the_same_rule(site, tmp_path):  # noqa: F811
    """The rule for a deletion by hand holds for a list's bin too: a hardscape or a building removed in a phase
    after the one it was created in is demolished there and stands before it; in its own phase it is removed."""
    from test_fromscan import E0, H0, N0

    from ridge_core import fromscan
    from ridge_core.fromscan_sample import sample

    p = site
    first, last, b_first, b_last = _two_phases(p)
    s = _session(p)
    pad = hardscape.add(p, hardscape.AREA, "Pad", sid=b_first, coords=[(0.0, 0.0), (9.0, 0.0), (9.0, 9.0)])
    phases.assign(p, pad, first)
    fromscan.bring_in_buildings(p, fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5)))
    barn = fromscan.buildings(p)[0]
    s.sid = b_last
    s.hardscape.remove_hardscape(pad.GlobalId)
    assert (
        phases.demolished_in(pad) == last and states.visible(p, pad, b_first) and not states.visible(p, pad, b_last)
    )
    n = len(fromscan.buildings(p))
    s.structures.remove_building(barn.GlobalId)
    # (a building's own Demolished in names the last phase it stands in: the first, gone from the later one)
    assert fromscan.demolished_in(p, barn) == first and len(fromscan.buildings(p)) == n  # (not removed)
    assert fromscan.standing(p, barn, first) and not fromscan.standing(p, barn, last)
    s.sid = b_first
    guid = pad.GlobalId
    s.hardscape.remove_hardscape(guid)
    assert guid not in [e.GlobalId for e in hardscape.all_elements(p)]  # (in its own phase: removed)


def test_a_forests_trees_are_drawn_in_a_section_as_the_species_the_view_draws_them_as(site, tmp_path):  # noqa: F811
    """Fen 261224, of the stand-in trees in a section: "thats odd because they are assigned a model and working
    properly in my 3d view". They were a Forest's trees: the view draws each as one of the Forest's species
    (`plants.forest_pick`); the section asked the Forest, which has no model. Each has its picked species'
    outline and name."""
    import numpy as np
    from test_fromscan import E0, H0, N0

    from ridge_core import fromscan, plantmodels, plants, terrain
    from ridge_core.fromscan_sample import sample

    p = site
    z, gt = np.full((40, 40), 300.0), (E0 - 200.0, 10.0, 0.0, N0 + 200.0, 0.0, -10.0)
    for key, tin in terrain.dem_to_tiles(z, gt, p, 100.0, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", 100.0)
    fromscan.bring_in_trees(p, fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5)))
    trees = fromscan.scanned(p, "tree")
    import ifcopenshell.util.element

    forest = ifcopenshell.util.element.get_type(trees[0])
    if not plants.is_forest(forest):
        pytest.skip("the made-up scan's trees are not a Forest's here")
    for name in ("Red oak", "White pine"):  # (the Forest's mix: two species of its own)
        plants.set_plant_type(p, plants.add_species(p, name), "Tree")
    plants.set_forest_mix(p, forest, "Red oak 60, White pine 40")
    picked = {plants.forest_pick(p, forest, t.GlobalId) for t in trees}
    picked.discard(None)
    assert picked  # (the Forest has a mix: its trees are drawn as its species)
    rng = np.random.default_rng(2)
    zz = rng.uniform(0.0, 20.0, 3000)
    r = (20.0 - zz) / 4.0 * np.sqrt(rng.uniform(0, 1, 3000))
    a = rng.uniform(0, 2 * np.pi, 3000)
    cone = np.column_stack([r * np.cos(a), r * np.sin(a), zz])
    for sp in picked:  # (each of its species given a model: a cone)
        plantmodels.set_model(p, sp, 20.0, 10.0, points=cone)
    xy = np.array([states.position(p, t, states.BASE)[:2] for t in trees])
    s = _session(p)
    g = s.sections.add_section((xy[:, 0].min() - 5, xy[:, 1].min() - 5), (xy[:, 0].max() + 5, xy[:, 1].min() - 5))
    s.sections.set_section_option(g, "depth", 500.0)
    c = s.sections.section_cut(g)
    assert c.plants and {q["name"] for q in c.plants} <= {sp.Name for sp in picked}  # (never the Forest's own name)
    stock = plantmodels.profile_for(None, "Tree", 1.0, 1.0)
    for q in c.plants:  # (a cone's outline, not the stand-in's)
        assert len(q["profile"]) != len(stock) or not np.allclose(q["profile"] / (q["spread"], q["height"]), stock)
