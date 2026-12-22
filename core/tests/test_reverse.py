"""Reverse Direction (0.64.0, Fen 261215: "can there be an option to reverse which direction they start in? Keeping
all the stations the same, just flipping the origin to the other side?"): nothing on the ground moves."""

import numpy as np
import pytest
import shapely
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import grading, hardscape, profiles, reverse, stations, states
from ridge_core.hostsession import HostSession


@pytest.fixture
def s(proj, tmp_path):  # noqa: F811
    proj.path = tmp_path / "site" / "Site.ifc"
    proj.path.parent.mkdir()
    s = HostSession()
    s.project, s.sid = proj, states.BASE
    return s


def _places(p, el):
    """Each station's place on the ground (by its key)."""
    lay = stations.layout(p, el)
    line = shapely.LineString(np.asarray(lay.line, float)[:, :2])
    return {st.key: np.asarray(line.interpolate(st.distance).coords[0][:2]) for st in lay.stations
            if st.distance is not None}  # fmt: skip


def test_reversed_the_stations_stay_where_they_are_and_nothing_moves(s):
    p = s.project
    el = grading.add_linear(p, [(-60.0, 0.0, 2.0), (0.0, 0.0, 3.0), (30.0, 40.0, 5.0)], name="Path", ZMode="keep",
                            BaseLine="left", profile=profiles.Profile("Cross slope", 6.0, 3.0, 3.0,
                            left=(("EdgeOfPath", 3.0, 2.0),), right=(("EdgeOfPath", 3.0, -2.0),)))  # fmt: skip
    el, k1 = stations.add(p, el, states.BASE, station=20.0, name="A")
    el, k2 = stations.add(p, el, states.BASE, stations.VERTEX, vertex=2, offset=5.0, name="B", fillet=8.0)
    hs = hardscape.add(p, hardscape.LINEAR, "Curb", follows=grading.tag_of(el))
    hardscape.edit(p, hs, states.BASE, Side="left", Width=0.5)
    before = _places(p, el)
    first = np.asarray(grading.params(el)["points"], float)[0]
    gid, said = s.alignments.reverse_alignment(el.GlobalId)
    el = p.model.by_guid(gid)
    assert "Reversed" in said
    after = _places(p, el)
    for k in (k1, k2):
        assert np.hypot(*(after[k] - before[k])) < 0.05, k  # (each station where it was)
    prm = grading.params(el)
    assert np.allclose(np.asarray(prm["points"], float)[-1], first)  # (it starts at the other end)
    assert prm["BaseLine"] == "right"
    assert hardscape.params(p.model.by_guid(hs.GlobalId))["Side"] == "right"


def test_reversed_a_profile_by_station_keeps_its_heights(s):
    p = s.project
    el = grading.add_linear(p, [(-90.0, 0.0, 0.0), (110.0, 0.0, 0.0)], ZMode="profile", StartFrom="elevation",
                            StartElevation=4.0, ProfileBase="keep")  # fmt: skip
    el, _ = stations.add(p, el, states.BASE, station=60.0, grade_by="slope", slope=5.0, curve_by="length", curve=0.0)
    el, _ = stations.add(p, el, states.BASE, station=140.0, grade_by="elevation", elevation=3.0)
    before = reverse.snapshot(p, el, states.BASE)
    gid, _said = s.alignments.reverse_alignment(el.GlobalId)
    assert reverse.differs(p, p.model.by_guid(gid), states.BASE, before) == ""


def test_a_retaining_wall_is_not_reversed_and_nothing_changes(s):
    p = s.project
    el = grading.add_linear(p, [(-20.0, 0.0, 0.0), (20.0, 0.0, 0.0)], Role="wall")
    pts = np.asarray(grading.params(el)["points"], float).copy()
    with pytest.raises(reverse.ReverseError):
        s.alignments.reverse_alignment(el.GlobalId)
    assert np.allclose(np.asarray(grading.params(el)["points"], float), pts)
