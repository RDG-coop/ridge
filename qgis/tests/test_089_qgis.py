"""0.89.0 in QGIS: paving graded over by a later operation is said, and can hold its ground."""

import numpy as np
import shapely
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_paving_graded_over_is_said_and_can_hold_its_ground(session):  # noqa: F811
    """Fen 261217: "is there anything that can be done such that one hardscape option doesnt interfere with
    another". A path's paving, then a court graded after it over the path's end, 1.5 ft lower."""
    from ridge_qgis.ridge_core import grading, hardscape, pavinghold, profiles
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    path = grading.add_linear(p, [(cx - 40, cy, z), (cx + 40, cy, z + 4.0)], name="Path", ZMode="keep", sid=s.sid,
                              profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(path), sid=s.sid)
    hs = hardscape.edit(
        p, hs, s.sid, HoldsGround="bends"
    )  # (as every paving was until 0.105.16: a wall holds it now)
    court = grading.add_area(p, shapely.box(cx + 30, cy - 20, cx + 70, cy + 20), z + 2.5, name="Court", sid=s.sid)
    s.hardscape.hardscape_pending = True
    s.ifc_dirty = True
    s.refresh()
    who = f"Court ({grading.tag_of(court)})"
    d = _panel(s)
    view = s.hardscape.hardscape_options(hs.GlobalId)
    assert any(who in line for line in view.lines), view.lines
    assert any(f.key == pavinghold.KEY and v == "bends" and f.type == "choice" for f, v in view.fields)
    row = next(it for it in d.lists["hardscape"].provider.items() if it.id == hs.GlobalId)
    assert who in row.error
    inside = np.array([[cx + 36.0, cy]])
    assert abs(float(GradeSampler(p, s.sid).sample(inside)[0]) - (z + 2.5)) < 1e-3
    gid = s.hardscape.set_hardscape_option(hs.GlobalId, pavinghold.KEY, True)
    s.refresh()
    assert abs(float(GradeSampler(p, s.sid).sample(inside)[0]) - (z + 3.8)) < 5e-3  # (the path's own design again)
    assert "holds its ground" in pavinghold.note(p, s.sid, gid)
    assert not next(it for it in d.lists["hardscape"].provider.items() if it.id == gid).error
