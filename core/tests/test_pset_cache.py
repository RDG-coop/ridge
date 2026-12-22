"""Each element's property sets, read once and remembered (0.24.0, ridge_core.pset_cache)."""

import ifcopenshell.api
import ifcopenshell.util.element as ue
import pytest
from conftest import EPSG, ORIGIN

from ridge_core import plants, pset_cache
from ridge_core.project import RidgeProject
from ridge_core.pset_cache import cached_pset


class _Flat:
    def sample(self, pts):
        return [0.0 for _ in pts]


def _project():
    p = RidgeProject.create("Remembered", EPSG, *ORIGIN)
    oak = plants.add_species(p, "Oak")
    trees = [plants.place_plant(p, oak, 10.0 * k, 5.0, _Flat()) for k in range(3)]
    return p, oak, trees


def test_a_set_is_read_once_and_answers_as_ifcopenshell_does():
    p, oak, trees = _project()
    p.set_pset(trees[0], "Ridge_Test", {"A": 1, "B": "two"})
    first = cached_pset(trees[0], "Ridge_Test")
    assert first == ue.get_pset(trees[0], "Ridge_Test")  # the same answer, "id" and all
    before = pset_cache.reads()
    for _ in range(50):
        assert cached_pset(trees[0], "Ridge_Test") == first
        assert cached_pset(trees[0], "Ridge_Test", "A") == 1
        assert cached_pset(trees[1], "Ridge_Test") is None  # "no such set" is remembered too
    assert pset_cache.reads() - before == 1  # (tree 1's, once)
    got = cached_pset(trees[0], "Ridge_Test")
    got["A"] = 99  # the caller's own copy: changing it changes nothing remembered
    assert cached_pset(trees[0], "Ridge_Test")["A"] == 1
    # reached through another element (`element.file` is a new Python object each time): still remembered
    again = p.model.by_guid(trees[0].GlobalId)
    before = pset_cache.reads()
    assert cached_pset(again, "Ridge_Test")["B"] == "two" and pset_cache.reads() == before


def test_a_write_is_seen_at_once():
    p, oak, trees = _project()
    p.set_pset(trees[0], "Ridge_Test", {"A": 1})
    assert cached_pset(trees[0], "Ridge_Test")["A"] == 1 and cached_pset(trees[1], "Ridge_Test") is None
    n = pset_cache.writes(p.model)
    p.set_pset(trees[0], "Ridge_Test", {"A": 2})  # edited
    p.set_pset(trees[1], "Ridge_Test", {"A": 5})  # a set where there was none
    assert pset_cache.writes(p.model) > n
    assert cached_pset(trees[0], "Ridge_Test")["A"] == 2 and cached_pset(trees[1], "Ridge_Test")["A"] == 5
    p.set_pset(trees[0], "Ridge_Test", {"A": None})  # the property removed
    assert "A" not in (cached_pset(trees[0], "Ridge_Test") or {})
    # written with IfcOpenShell's API directly, as Bonsai does: seen all the same
    pset = p.model.by_id(cached_pset(trees[1], "Ridge_Test")["id"])
    ifcopenshell.api.run("pset.edit_pset", p.model, pset=pset, properties={"A": 7})
    assert cached_pset(trees[1], "Ridge_Test")["A"] == 7
    ifcopenshell.api.run("pset.remove_pset", p.model, product=trees[1], pset=pset)
    assert cached_pset(trees[1], "Ridge_Test") is None


def test_a_types_set_reaches_its_occurrences_and_a_project_write_forgets_only_that():
    p, oak, trees = _project()
    p.set_pset(oak, "Ridge_Test", {"Height": 40.0})
    assert all(cached_pset(t, "Ridge_Test")["Height"] == 40.0 for t in trees)  # inherited
    p.set_pset(oak, "Ridge_Test", {"Height": 55.0})
    assert all(cached_pset(t, "Ridge_Test")["Height"] == 55.0 for t in trees)
    assert cached_pset(trees[0], "Ridge_Test", should_inherit=False) is None  # its own: none
    p.set_pset(p.ifc_project, "Ridge_Test", {"Note": "x"})  # nothing inherits from the project
    before = pset_cache.reads()
    assert all(cached_pset(t, "Ridge_Test")["Height"] == 55.0 for t in trees)
    assert pset_cache.reads() == before
    assert cached_pset(p.ifc_project, "Ridge_Test")["Note"] == "x"


def test_a_new_model_starts_from_nothing_and_a_model_ridge_does_not_hold_is_not_remembered(tmp_path):
    p, oak, trees = _project()
    p.set_pset(trees[0], "Ridge_Test", {"A": 1})
    assert cached_pset(trees[0], "Ridge_Test")["A"] == 1
    out = tmp_path / "m.ifc"
    p.save(out)
    import ifcopenshell

    other = ifcopenshell.open(str(out))  # not held by a RidgeProject
    el = other.by_guid(trees[0].GlobalId)
    before = pset_cache.reads()
    assert cached_pset(el, "Ridge_Test")["A"] == 1 and pset_cache.reads() == before  # read straight through
    q = RidgeProject.open(out)
    t0 = q.model.by_guid(trees[0].GlobalId)
    assert cached_pset(t0, "Ridge_Test")["A"] == 1
    q.set_pset(t0, "Ridge_Test", {"A": 2})  # (not saved)
    assert cached_pset(t0, "Ridge_Test")["A"] == 2 and pset_cache.writes(q.model) > 0
    q.model = ifcopenshell.open(str(out))  # replaced (a merge, a reload): the old one's memory is dropped
    assert pset_cache.writes(q.model) == 0
    assert cached_pset(q.model.by_guid(trees[0].GlobalId), "Ridge_Test")["A"] == 1
    p.release()
    q.release()


def test_listeners_cleared_by_someone_else_never_leave_a_stale_answer():
    """Bonsai can clear every IfcOpenShell listener (ifcopenshell.api.remove_all_listeners). A
    write made after that would not be heard; the next read notices, drops what it remembered and
    listens again."""
    p, oak, trees = _project()
    p.set_pset(trees[0], "Ridge_Test", {"A": 1})
    assert cached_pset(trees[0], "Ridge_Test")["A"] == 1
    ifcopenshell.api.remove_all_listeners()
    p.set_pset(trees[0], "Ridge_Test", {"A": 2})  # not heard
    assert cached_pset(trees[0], "Ridge_Test")["A"] == 2
    p.set_pset(trees[0], "Ridge_Test", {"A": 3})  # heard again
    assert cached_pset(trees[0], "Ridge_Test")["A"] == 3


def test_a_project_dropped_without_release_leaves_nothing_for_the_next_file_at_its_place(tmp_path):
    """GitHub's check, 22 Dec 2026: a bare file read through memory left by an earlier test's project, which was
    dropped without `release` (18,091 reads where 18,090 were expected). IfcOpenShell puts a new file where the last
    one was let go, so whatever was remembered under that place must go when its file does: a file opened there
    later, here the same project saved and opened again by hand, would otherwise be answered with the old values."""
    import gc

    import ifcopenshell

    p, oak, trees = _project()
    p.set_pset(trees[0], "Ridge_Test", {"A": 1})
    out = tmp_path / "m.ifc"
    p.save(out)
    guid = trees[0].GlobalId
    p.set_pset(trees[0], "Ridge_Test", {"A": 2})  # (not saved: the file says 1)
    remembered = cached_pset(trees[0], "Ridge_Test")["A"]
    place = p.model.file_pointer()
    del p, oak, trees
    assert remembered == 2
    gc.collect()
    opened = []  # (each kept open, so the next lands elsewhere, until one lands at the old place)
    for _ in range(50):
        opened.append(ifcopenshell.open(str(out)))  # not held by a RidgeProject
        if opened[-1].file_pointer() == place:
            break
    else:
        pytest.skip("IfcOpenShell did not put a new file at the old one's place")
    other = opened[-1]
    el = other.by_guid(guid)
    before = pset_cache.reads()
    assert cached_pset(el, "Ridge_Test")["A"] == 1  # what the file says, not what was remembered
    assert pset_cache.reads() == before  # read straight through: a file nobody holds is not remembered
