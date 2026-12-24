"""0.105.50 in QGIS (Site E, Fen 261224): a building's outline follows the iteration shown; the site's latitude and
longitude are the project's that is open, never the one before's."""

import pytest
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_buildings_outline_is_drawn_where_the_iteration_shown_has_it(session):  # noqa: F811
    """Fen 261224 (a building in another place in each of three iterations): "When I open it now, and change the
    iterations, in QGIS only the clearing moves, and in Blender, only the structure and clearing move". QGIS drew
    each building's outline from Base, whatever iteration was shown."""
    import numpy as np
    from test_session import CX, CY

    from ridge_qgis.ridge_core import states, structures
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    d = _panel(s)
    d.refresh_ui()
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z0 = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    b = structures.new_building(p, "House")
    v = np.array(
        [[0, 0, 0], [20, 0, 0], [20, 14, 0], [0, 14, 0], [0, 0, 9], [20, 0, 9], [20, 14, 9], [0, 14, 9]], float
    )
    v += (cx - 10, cy - 7, z0)
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    structures.make_part(p, b, "WALL", "Box", v, f)
    base = s.sid
    it = states.create_state(p, "Upper", parent=base)
    assert structures.move(p, b, 60.0, 40.0, sid=it) == 1

    def middle():
        s.load_layers()
        (feat,) = [x for x in s.layer("buildings").getFeatures()]
        c = feat.geometry().centroid().asPoint()
        return p.to_local_xy(c.x(), c.y())

    assert middle() == pytest.approx((cx, cy), abs=0.05)
    s.set_state(it)
    assert middle() == pytest.approx((cx + 60.0, cy + 40.0), abs=0.05)  # (it was Base's here too)
    s.set_state(base)
    assert middle() == pytest.approx((cx, cy), abs=0.05)


def test_the_latitude_and_longitude_saved_are_the_open_projects(session, tmp_path):  # noqa: F811
    """Fen's diagnostics, 261224: two projects far apart, each saved with the other's latitude and longitude (one
    file's log said one place at a Save and another at the next day's). They were worked out once and kept; a
    project opened without `open` (a task, Reconnect) was saved with those of the one open before. They feed
    Blender's sun and every solar clearing."""
    from ridge_qgis.ridge_core import merge

    s = session
    d = _panel(s)
    d.refresh_ui()
    mine = s._latlon
    assert mine is not None
    s._latlon = (10.0, 20.0)  # (as left by another project open before this one)
    s.load_file(s.path)  # (opened again as a task or Reconnect opens it)
    assert s._latlon is None
    s.ifc_dirty = True
    s.persist()
    assert merge.open_project(s.path).site_latlon() == pytest.approx(mine, abs=1e-4)
    d.refresh_ui()
    assert s._latlon == pytest.approx(mine, abs=1e-6)


def test_every_label_of_ridges_layers_is_in_arial(session):  # noqa: F811
    """Fen 261224: "can you use Open Sans font for all labels? Its more universal. Or even better Arial". Every
    labelled layer of Ridge's, whichever way it is labelled, and one styled before this (its style is current, so it
    is not styled again: only its font is put right). Size, weight and color are left as they were."""
    from qgis.core import QgsProject, QgsRuleBasedLabeling, QgsVectorLayerSimpleLabeling

    from ridge_qgis import styles

    s = session
    d = _panel(s)
    d.refresh_ui()
    s.load_layers()
    simple = rules = 0
    mine = [x for x in QgsProject.instance().mapLayers().values() if x.customProperty("ridge/role")]
    for lyr in mine:
        lab = lyr.labeling() if hasattr(lyr, "labeling") else None
        if lab is None:
            continue
        if isinstance(lab, QgsVectorLayerSimpleLabeling):
            simple += 1
            assert lab.settings().format().font().family() == "Arial", lyr.name()
        elif isinstance(lab, QgsRuleBasedLabeling):
            got = [r.settings().format().font().family() for r in lab.rootRule().descendants() if r.settings()]
            rules += bool(got)
            assert set(got) <= {"Arial"}, (lyr.name(), got)
    assert simple >= 3 and rules >= 1, (simple, rules)
    # one whose labels are in another font (styled by an older Ridge, its style still current): put right, its
    # size kept, and not touched again
    lyr = next(x for x in mine if isinstance(getattr(x, "labeling", lambda: None)(), QgsVectorLayerSimpleLabeling))
    st = lyr.labeling().settings()
    fmt = st.format()
    font = fmt.font()
    font.setFamily("Courier")
    fmt.setFont(font)
    fmt.setSize(13.0)
    st.setFormat(fmt)
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(st))
    assert styles.label_font(lyr) is True
    now = lyr.labeling().settings().format()
    assert now.font().family() == "Arial" and now.size() == 13.0
    assert styles.label_font(lyr) is False
