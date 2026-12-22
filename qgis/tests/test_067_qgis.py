"""0.67.0 in QGIS."""

import numpy as np
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_paving_panel_lines_in_plan_with_their_own_switch(session):  # noqa: F811
    """0.67.0 (Fen 261215: "Im not seeing the seams where grades change", "I would like the seam lines in QGIS too, its
    important in 2D", "a toggle under each paving option, defaulting to on"): paving along an Alignment that climbs
    to a landing has a line across it where the grade changes, in its own layer; Show panel lines off: none."""
    from ridge_qgis.ridge_core import grading, hardscape, profiles

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    from ridge_qgis.ridge_core.sampling import GradeSampler

    z = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    lin = grading.add_linear(p, [(cx - 40, cy, z), (cx, cy, z + 4.0), (cx + 40, cy, z + 4.0)], name="Ramp",
                             ZMode="keep", sid=s.sid, profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Ramp paving", follows=grading.tag_of(lin), sid=s.sid)
    s.hardscape.hardscape_pending = True
    s.ifc_dirty = True
    s.refresh()
    s.load_layers()
    lyr = s.layer("hardscape_panels")
    assert lyr is not None and lyr.featureCount() >= 1
    d = _panel(s)
    assert d is not None
    gid = s.hardscape.set_hardscape_option(hs.GlobalId, "ShowPanels", False)
    s.load_hardscape()
    assert s.layer("hardscape_panels").featureCount() == 0
    assert hardscape.params(p.model.by_guid(gid))["ShowPanels"] is False


def test_cut_and_fill_caret_starts_closed(session):  # noqa: F811
    """0.67.0 (Fen 261215: "under Terrain Analysis, the cut fill analysis carrot is always open by default, it should
    be closed")."""
    d = _panel(session)
    assert d.cutfill_box.isCollapsed()


def test_an_areas_spots_and_break_lines_in_a_list_to_edit_and_remove(session):  # noqa: F811
    """0.68.0 (Fen 261215: "How do I edit or delete the spot and breaklines in an area? Should there be a carrot menu
    above advanced under the areas options with a list that I can add, edit, delete?"; "When I add a spot, it doesnt
    bring up a refresh warning"): the Area's Inside list has its spot and its break line, each its height; a height
    typed changes it; one removed is gone; each marks the terrain out of date."""
    import shapely
    from ridge_qgis.ridge_core import grading, regrade
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    el = grading.add_area(p, shapely.box(cx - 20, cy - 20, cx + 20, cy + 20), z, sid=s.sid)
    from ridge_qgis.ridge_core import phases

    s.refresh()
    pid = phases.phase_of_state(p, s.sid)
    assert pid not in regrade.stale(p)
    spot = s.add_area_inside(el.GlobalId, "spot", [(cx, cy)], 1.0)
    assert pid in regrade.stale(p)  # (Refresh needed, at once)
    brk = s.add_area_inside(el.GlobalId, "break", [(cx - 10, cy - 10), (cx - 10, cy + 10)], -0.5)
    items = {it.id: it for it in s.area_inside_items(el.GlobalId)}
    assert set(items) == {spot, brk} and items[spot].info.startswith("+1.00") and items[brk].info.startswith("-0.50")
    s.set_area_inside(el.GlobalId, spot, "above", 2.0)
    assert {it.id: it for it in s.area_inside_items(el.GlobalId)}[spot].info.startswith("+2.00")
    s.remove_area_inside(el.GlobalId, brk)
    assert [it.id for it in s.area_inside_items(el.GlobalId)] == [spot]


def test_the_ifc_is_opened_again_after_update_from_zip(session):  # noqa: F811
    """0.68.0 (Fen 261215: "when I upgrade the plugin, it disconnects the IFC in QGIS, can it automatically
    reconnect?"): Update from zip leaves a note; the new plugin opens the project's IFC again, once."""
    from unittest import mock

    from qgis.core import QgsProject
    from qgis.PyQt.QtCore import QSettings
    from ridge_qgis import dock as dock_mod

    s = session
    d = _panel(s)
    QSettings().remove(dock_mod.RECONNECT_AFTER_UPDATE)
    assert d.reconnect_after_update() is False  # (no note: nothing)
    QgsProject.instance().writeEntry("ridge", "project_path", str(s.project.path))
    QSettings().setValue(dock_mod.RECONNECT_AFTER_UPDATE, True)
    d.session.project, kept = None, d.session.project  # (as the new plugin starts: nothing open)
    try:
        with mock.patch.object(type(d), "reconnect") as again:
            assert d.reconnect_after_update() is True
            again.assert_called_once()
        assert not QSettings().value(dock_mod.RECONNECT_AFTER_UPDATE, False, type=bool)  # (once)
        assert d.reconnect_after_update() is False
    finally:
        d.session.project = kept
