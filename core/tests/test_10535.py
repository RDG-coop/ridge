"""0.105.35: one part of a building taken out (Fen 261223: "is the ability to delete specific structures elements in
one of these upcoming builds?"; "delete only a part"; "If an IFC is refreshed, that portion of the IFC should stay
deleted")."""

import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)


def _box(x):
    v = [(x, 0, 0), (x + 10, 0, 0), (x + 10, 8, 0), (x, 8, 0), (x, 0, 9), (x + 10, 0, 9), (x + 10, 8, 9), (x, 8, 9)]
    f = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    return np.array(v, float), f


def _building_of_two(p, s):
    """A building made here of two volumes, as Add selected to building leaves it."""
    import ifcopenshell.api

    from ridge_core import structures

    b = p.model.by_guid(s.structures.new_building("Studio"))
    parts = []
    for n, x in enumerate((0.0, 20.0)):
        el = ifcopenshell.api.run(
            "root.create_entity", p.model, ifc_class="IfcBuildingElementProxy", name=f"Volume {n + 1}"
        )
        ifcopenshell.api.run("geometry.edit_object_placement", p.model, product=el)
        ifcopenshell.api.run(
            "spatial.assign_container", p.model, products=[el], relating_structure=structures.storey(p, b)
        )
        structures.set_part_shape(p, el, *_box(x))
        parts.append(el)
    return b, parts


def test_one_part_of_a_building_is_taken_out_and_the_rest_stays(flat):  # noqa: F811
    from test_grading import _session

    from ridge_core import fromscan, states

    p = flat
    s = _session(p)
    b, (one, two) = _building_of_two(p, s)
    assert {q["guid"] for q in fromscan.shapes(p, b)} == {one.GlobalId, two.GlobalId}
    v = s.structures.building_options(b.GlobalId)
    assert "building_remove_part" in [a for a, _label in v.buttons]
    # in an iteration: gone there, still in the Base
    it = states.create_state(p, "Iteration 1", parent=s.sid)
    s.set_state(it)
    said = s.structures.remove_parts(b.GlobalId, [two.GlobalId])
    assert "in this design state" in said and s.ifc_dirty
    assert {q["guid"] for q in fromscan.shapes(p, b, it)} == {one.GlobalId}
    assert {q["guid"] for q in fromscan.shapes(p, b, states.BASE)} == {one.GlobalId, two.GlobalId}
    assert fromscan.building_lines(p, b)[0].startswith("2 objects")  # (the Base's line)
    # in the Base: deleted from the file; the building and its other part stay
    s.set_state(states.BASE)
    said = s.structures.remove_parts(b.GlobalId, [two.GlobalId])
    assert said.startswith("Volume 2 removed from Studio")
    with pytest.raises(RuntimeError):
        p.model.by_guid(two.GlobalId)
    assert {q["guid"] for q in fromscan.shapes(p, b)} == {one.GlobalId}
    assert fromscan.building_lines(p, b)[0].startswith("1 object") and fromscan.footprint(p, b).area == pytest.approx(
        80.0
    )
    # what can't be is said: nothing selected; a part of another building; one gone already
    assert s.structures.remove_parts(b.GlobalId, []).startswith("Nothing selected")
    assert "not in the project any more" in s.structures.remove_parts(b.GlobalId, [two.GlobalId])
    other, (theirs, _x) = _building_of_two(p, s)
    assert "is not a part of Studio" in s.structures.remove_parts(b.GlobalId, [theirs.GlobalId])
    assert theirs.GlobalId in {q["guid"] for q in fromscan.shapes(p, other)}
    # the last part out: the building stays, and says it is empty
    s.structures.remove_parts(b.GlobalId, [one.GlobalId])
    assert fromscan.shapes(p, b) == [] and fromscan.building_lines(p, b)[0].startswith("Nothing in it yet")


def test_a_linked_models_part_stays_out_when_its_file_is_read_again(flat, monkeypatch):  # noqa: F811
    """ "If an IFC is refreshed, that portion of the IFC should stay deleted": the architect's file is never
    changed; the part's id in it is kept with the link and it is left out each time the file is read."""
    from test_grading import _session

    from ridge_core import linked, structures

    p = flat
    s = _session(p)
    b = structures.new_building(p, "House")
    p.set_pset(b, linked.PSET, {"RelativePath": "house.ifc", "FileName": "house.ifc"})
    assert linked.is_linked(b)
    va, fa = _box(0.0)
    vb, fb = _box(30.0)
    info = {"parts": [{"guid": "WALL-A", "name": "Wall", "layer": "A", "verts": va, "faces": np.array(fa)},
                      {"guid": "ROOF-B", "name": "Roof", "layer": "A", "verts": vb, "faces": np.array(fb)}],
            "layers": {"A": True}, "placed": True, "note": ""}  # fmt: skip
    reads = []
    monkeypatch.setattr(linked, "locate", lambda project, bb: __import__("pathlib").Path("house.ifc"))
    monkeypatch.setattr(linked, "read", lambda project, path: reads.append(1) or info)
    monkeypatch.setattr(linked, "_to_local", lambda project, bb, verts, i: np.asarray(verts, float))
    assert [q["guid"] for q in linked.shapes(p, b)] == ["WALL-A", "ROOF-B"]
    v = s.structures.building_options(b.GlobalId)
    assert "building_remove_part" in [a for a, _l in v.buttons]
    assert "building_restore_parts" not in [a for a, _l in v.buttons]
    said = s.structures.remove_parts(b.GlobalId, ["ROOF-B"])
    assert said.startswith("Taken out of the linked model here") and s.ifc_dirty
    assert [q["guid"] for q in linked.shapes(p, b)] == ["WALL-A"]
    # their file read again (a new version, the same part still in it): it stays out
    info["parts"][0]["name"] = "Wall, revised"
    n = len(reads)
    assert [q["guid"] for q in linked.shapes(p, b)] == ["WALL-A"] and len(reads) > n
    assert linked.footprint(p, b).area == pytest.approx(80.0)
    assert any("1 of its parts taken out here" in x for x in linked.said(p, b))
    assert "building_restore_parts" in [a for a, _l in s.structures.building_options(b.GlobalId).buttons]
    assert s.structures.remove_parts(b.GlobalId, ["ROOF-B"]) == "It was taken out already"
    assert s.structures.restore_parts(b.GlobalId) == "1 part put back"
    assert [q["guid"] for q in linked.shapes(p, b)] == ["WALL-A", "ROOF-B"]


def test_a_light_building_has_no_part_to_take_out(flat, monkeypatch):  # noqa: F811
    from test_grading import _session

    from ridge_core import fromscan, structures

    p = flat
    s = _session(p)
    b = structures.new_building(p, "Barn (scan)")
    monkeypatch.setattr(fromscan, "is_light", lambda bb: bb == b)
    assert "Make IFC" in s.structures.remove_parts(b.GlobalId, ["anything"]) and not s.ifc_dirty


def test_trees_stacked_on_one_spot_are_put_back_when_brought_in_again(tmp_path):
    """Fen 261223 (a colleague's project): "some kind of like weird layered plant, almost looks like all the plant
    sizes are overlaid": most of the scanned trees stood on the project's origin. Bringing in again puts those
    back where the scan has them; a tree a person moved alone stays where they put it."""
    from test_fromscan import E0, H0, N0

    from ridge_core import fromscan, plants, states
    from ridge_core.fromscan_sample import sample
    from ridge_core.project import RidgeProject
    from ridge_core.units import US_SURVEY_FOOT

    p = RidgeProject.create("Scan", 6590, E0, N0, H0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    run = fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5))
    assert fromscan.bring_in_trees(p, run).added == 3
    trees = plants.plants(p)
    was = {e.GlobalId: tuple(states.position(p, e, states.BASE)[:2]) for e in trees}
    alone, *rest = trees
    states.move(p, alone, states.BASE, (was[alone.GlobalId][0] + 7.0, was[alone.GlobalId][1], 0.0))  # (by a person)
    for e in rest:
        states.move(p, e, states.BASE, (0.0, 0.0, 0.0))  # (the fault)
    got = fromscan.bring_in_trees(p, run)
    assert got.unstacked == 2 and "2 that stood on one spot put back where the scan has them" in " ".join(got.said())
    for e in rest:
        assert tuple(states.position(p, e, states.BASE)[:2]) == pytest.approx(was[e.GlobalId], abs=1e-6)
    assert states.position(p, alone, states.BASE)[0] == pytest.approx(was[alone.GlobalId][0] + 7.0)
    again = fromscan.bring_in_trees(p, run)
    assert again.unstacked == 0 and again.updated == 2  # (once; they are the scan's again)
