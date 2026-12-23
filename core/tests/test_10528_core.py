"""0.105.28: a clearing that follows a hardscape (experimental)."""

import pytest
import shapely
from test_grading import _session
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, hardscape, plants
from ridge_core.sampling import GradeSampler


def test_a_clearing_over_each_hardscape_follows_it_with_its_buffer(flat):  # noqa: F811
    """Fen 261222: "one clearing following the hardscape with a buffer (5 ft default), a list with a checkbox and
    buffer per piece; for Solar each piece gets its own sun". + › Over hardscape makes a clearing for each
    hardscape that has none: its outline the hardscape's and 5 ft more; each is a row of the list with its own
    switch and its own Buffer; moved or widened, the hardscape takes its clearing with it at Refresh; a tree
    inside the buffer is cleared, one outside it is not."""
    p = flat
    s = _session(p)
    patio = hardscape.add(p, hardscape.AREA, "Patio", coords=[(100, 100), (120, 100), (120, 110), (100, 110)])
    path = hardscape.add(p, hardscape.LINEAR, "Path", coords=[(40, 50, 0), (80, 50, 0)], Width=4.0)
    oak = plants.add_species(p, "Oak")
    plants.set_plant_type(p, oak, "Tree")
    grade = GradeSampler(p)
    near = plants.place_plant(p, oak, 123.0, 105.0, grade)  # (3 ft past the patio: inside its buffer)
    far = plants.place_plant(p, oak, 135.0, 105.0, grade)
    first = s.kept_add("clearing", "clearing_hardscape")
    rows = {clearing.follows(el): el for el in clearing.all_clearings(p)}
    assert set(rows) == {patio.GlobalId, path.GlobalId} and first in {el.GlobalId for el in rows.values()}
    el = rows[patio.GlobalId]
    assert el.Name == "Over Patio" and clearing.buffer_of(p, el) == 5.0
    assert clearing.outline(el).bounds == pytest.approx((95.0, 95.0, 125.0, 115.0))
    assert clearing.outline(rows[path.GlobalId]).bounds == pytest.approx((35.0, 43.0, 85.0, 57.0))
    with pytest.raises(clearing.ClearingError, match="has its clearing already"):
        s.kept_add("clearing", "clearing_hardscape")
    inside = {q.GlobalId for q, _keep in clearing.plants_inside(p, el)}
    assert near.GlobalId in inside and far.GlobalId not in inside
    # its Buffer, in its options: wider at once
    keys = [f.key for f, _v in s.kept_options("clearing", el.GlobalId).fields]
    assert "HardscapeBuffer" in keys
    s.kept_set_option("clearing", el.GlobalId, "HardscapeBuffer", 16.0)
    assert clearing.outline(el).bounds == pytest.approx((84.0, 84.0, 136.0, 126.0))
    assert far.GlobalId in {q.GlobalId for q, _keep in clearing.plants_inside(p, el)}
    # the patio reshaped: its clearing follows at Refresh; nothing changes the second time
    patio = hardscape.edit(p, patio, coords=[(100, 100), (150, 100), (150, 110), (100, 110)])
    assert s.clearings.follow_hardscape() == 1 and s.clearings.follow_hardscape() == 0
    assert clearing.outline(el).bounds == pytest.approx((84.0, 84.0, 166.0, 126.0))
    # a clearing drawn by hand has no Buffer and follows nothing
    own = p.model.by_guid(s.clearings.add_clearing(shapely.box(0, 0, 10, 10), "Garden"))
    assert not clearing.follows(own)
    assert "HardscapeBuffer" not in [f.key for f, _v in s.kept_options("clearing", own.GlobalId).fields]


def test_a_hold_left_by_a_project_let_go_is_never_another_projects(flat):  # noqa: F811
    """0.105.28: what the clearings clear is held under the model's place in memory; a project let go without a
    Refresh left its hold there, and a later project whose model took the same place read it as its own (its
    clearings then cleared nothing). The hold knows its model: another's is dropped."""
    p = flat
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Garden")
    key = id(p.model)
    gone = type("Model", (), {})()
    clearing._HELD[key] = (clearing._model_ref(gone), [])  # (as a project long gone left it, in the same place)
    assert not clearing.held(p) and key not in clearing._HELD
    assert [r[0] for r in clearing._applied(p)] == [el]
    assert clearing.hold(p) and clearing.held(p) and not clearing.hold(p)
    with clearing.as_they_are(p):
        assert not clearing.held(p)
    assert clearing.held(p) and clearing.release(p) and not clearing.release(p)
