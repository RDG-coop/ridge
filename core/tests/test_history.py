"""Undo and Redo of what Ridge changes in the IFC (0.53; Fen 261212: joined to Blender's Undo "if it can be made
safe and stable"). The model is recorded all the time and cut into named steps; each step back or forward leaves
the file exactly as it was, whatever the step did (an Alignment drawn, the terrain graded and written again, a
station, a property). The apps' parts are tested in each app's suite."""

import pytest
from test_grading import proj  # noqa: F401 (the fixture)
from test_stations import _linear

from ridge_core import grading, history, hostsession, states, stations
from ridge_core.refresh import refresh


def _file(p):
    """The whole model as text, entity by entity: two models the same give the same."""
    return sorted(str(e) for e in p.model)


def test_every_step_is_undone_and_done_again_exactly(proj):  # noqa: F811
    p = proj
    refresh(p)
    h = history.History(p)
    assert not h.can_undo() and not h.can_redo() and h.mark("nothing") is None
    was = [_file(p)]
    keys = [h.key]
    el = _linear(p, Fillet=20.0)
    refresh(p)  # (the terrain graded and written again: thousands of the model's own changes)
    keys.append(h.mark("An Alignment"))
    was.append(_file(p))
    el, _k = stations.add(p, el, states.BASE, station=125.0)
    keys.append(h.mark("A station"))
    was.append(_file(p))
    p.set_pset(el, "Ridge_Test", {"A": 1})
    refresh(p)
    keys.append(h.mark())
    was.append(_file(p))
    assert len(set(keys)) == 4 and None not in keys and was[0] != was[1] != was[2] != was[3]
    assert h.undo_label() == "Change"  # (nothing said what it was)
    for i in (2, 1, 0):
        assert h.undo() in ("Change", "A station", "An Alignment")
        assert _file(p) == was[i] and h.key == keys[i]
    assert h.undo() is None and not h.can_undo() and h.redo_label() == "An Alignment"
    for i in (1, 2, 3):
        assert h.redo() is not None
        assert _file(p) == was[i] and h.key == keys[i]
    assert h.redo() is None
    # straight to any step, back or forward, as Blender's own Undo asks for it
    assert h.go_to(keys[0]) == 3 and _file(p) == was[0]
    assert h.go_to(keys[2]) == 2 and _file(p) == was[2]
    assert h.go_to(keys[2]) == 0
    assert h.go_to("no such step") is None and _file(p) == was[2]  # (nothing touched)
    # a change after stepping back: what was stepped back from can no longer be done again
    p.set_pset(p.model.by_guid(el.GlobalId), "Ridge_Test", {"B": 2})
    assert h.mark("Another way") and not h.can_redo() and h.go_to(keys[3]) is None
    # the model still works as Ridge uses it: Refresh settles (what it remembered of the model was let go), and
    # then a Refresh with nothing changed changes nothing
    refresh(p)
    h.mark()
    n = _file(p)
    refresh(p)
    assert h.mark() is None and _file(p) == n


def test_a_change_not_yet_marked_is_a_step_when_undone_and_the_tidy_up_joins_the_step_before(proj):  # noqa: F811
    p = proj
    refresh(p)
    h = history.History(p)
    a = _file(p)
    el = _linear(p)
    assert h.changed() and h.undo() == "Change" and _file(p) == a  # (marked first, then stepped back)
    assert h.redo() == "Change"
    b = _file(p)
    # the tidy-up at Save: part of the step before it, never one of its own
    p.set_pset(p.model.by_guid(el.GlobalId), "Ridge_Test", {"Tidied": True})
    key = h.key
    assert h.absorb() and h.key == key and len(h.steps) == 1
    c = _file(p)
    assert c != b
    assert h.undo() == "Change" and _file(p) == a
    assert h.redo() == "Change" and _file(p) == c
    assert not h.absorb()  # (nothing changed: nothing folded in)


def test_only_so_many_steps_are_kept_and_a_new_model_starts_again(proj, tmp_path):  # noqa: F811
    import ifcopenshell

    p = proj
    h = history.History(p)
    el = _linear(p)
    h.mark("line")
    keys = []
    for i in range(history.LIMIT + 5):
        p.set_pset(el, "Ridge_Test", {"A": i})
        keys.append(h.mark(f"A = {i}"))
    assert len(h.steps) == history.LIMIT == len(p.model.history)
    assert h.go_to(keys[0]) is None  # (older than what is kept: nothing touched)
    assert h.go_to(keys[10]) is not None and grading.params(el) is not None
    out = tmp_path / "m.ifc"
    p.model.write(str(out))
    p.model = ifcopenshell.open(str(out))  # (as a merge at Save does)
    assert not h.can_undo() and h.go_to(keys[10]) is None and h.steps == []
    p.set_pset(p.model.by_guid(el.GlobalId), "Ridge_Test", {"A": -1})
    assert h.mark("after") and h.undo() == "after"


def test_what_the_session_calls_a_change_names_the_step(proj):  # noqa: F811
    """The label of a step is what the session's own function is called ("Set wall option"), unless the app
    said (an operator's name); Undo in the panel says what it will undo."""
    assert hostsession.step_label("set_wall_option") == "Set wall option"
    assert hostsession.step_label("add_middle_section") == "Add middle section"
    assert hostsession.step_label("work_area_said") == ""  # (it changes nothing)
    assert pytest.approx(1) == 1


def test_a_model_someone_else_records_is_left_alone(proj):  # noqa: F811
    """0.105.15 (Fen 261222, a project opened through Bonsai: Tab on a clearing's outline gave "Trying to override
    existing transaction, possible IFC undo data loss"): Bonsai records its own model, a transaction an operator,
    and Ridge's recording left open on it stopped every one of Bonsai's. With recording off Ridge sets nothing on
    the model, empties nothing of it, and has nothing to undo."""
    from ridge_core.history import History

    m = proj.model
    m.transaction = None
    m.history, m.future = ["theirs"], ["theirs too"]
    h = History(proj, on=False)
    assert m.transaction is None and m.history == ["theirs"] and m.future == ["theirs too"]
    assert not getattr(m, "_ridge_guarded", False)
    m.createIfcCartesianPoint((1.0, 2.0, 3.0))
    assert h.mark("A point") is None and not h.can_undo() and not h.can_redo() and m.transaction is None
    m.history, m.future = [], []
