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
