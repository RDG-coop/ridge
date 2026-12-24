"""0.105.53 in QGIS (Fen 261224): Edit on more lists, a paving's Alignment edited in its place; Tab toggles editing
from a list's picked item; nothing switches the vertex tool on; a grading edit is regraded by Refresh's own step."""

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY
from test_session import PAD, _draw_pad, _panel, session, site_layers  # noqa: F401 (the fixtures)


def _row(lst, ident):
    from qgis.PyQt.QtCore import Qt

    return next(lst.tree.topLevelItem(k) for k in range(lst.tree.topLevelItemCount())
                if lst.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole) == ident)  # fmt: skip


def test_edit_on_a_paving_edits_what_it_follows_and_tab_edits_the_picked_item(session):  # noqa: F811
    """Fen 261224: "I cant seem to edit hardscapes ... howabout just an 'edit' icon next to the trash on the right
    side above each list, and when you click that, it edits the feature you have selected? In QGIS it would open
    edit mode on the proper layer with the object selected". A paving that follows an Area is drawn from it: the
    Area is what is put into editing, and it is said. "Nothing should ever open the vertex editor by default." "if
    the 'Tab' in QGIS could toggle edit mode more reliably": with a layer Ridge works out current, Tab edits the
    item picked in a Ridge list."""
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import grading, hardscape, panel

    s = session
    _draw_pad(s)
    area = grading.elements(s.project, grading.AREA, s.sid)[0]
    guid = s.hardscape.add_hardscape(hardscape.AREA, "Terrace", follows=grading.tag_of(area))
    s.refresh()
    assert {"hardscape", "clearing", "buildings", "planting_areas"} <= set(panel.EDIT_LISTS)
    assert s.edit_target("hardscape", guid)[0] == area.GlobalId and "follows" in s.edit_target("hardscape", guid)[1]
    assert s.edit_target("operations", area.GlobalId) == (area.GlobalId, "")
    d = _panel(s)
    lst = d.lists["hardscape"]
    assert "edit" in lst.buttons  # (the button is there)
    panel_qt.LAST_EDITABLE[0] = None
    lst.tree.setCurrentItem(None)
    lst.tree.setCurrentItem(_row(lst, guid))
    assert panel_qt.LAST_EDITABLE[0] is lst
    got = lst.edit_current()
    areas = s.layer("areas")
    assert got is areas and areas.isEditable()
    assert [f["ridge_guid"] for f in areas.selectedFeatures()] == [area.GlobalId]
    assert s.layer("hardscape").readOnly() and not s.layer("hardscape").isEditable()  # (worked out: never edited)
    areas.rollBack()
    # Tab: no layer of Ridge's to edit is current (none at all here): the picked item's is edited
    assert d.toggle_editing() is True and areas.isEditable()
    areas.rollBack()
    # a layer Ridge works out, asked for by name, is still refused
    assert not d.toggle_editing(s.layer("hardscape"))
    # nothing in Ridge switches QGIS's vertex tool on
    import pathlib

    import ridge_qgis

    for f in pathlib.Path(ridge_qgis.__file__).parent.glob("*.py"):
        assert "actionVertexTool" not in f.read_text(encoding="utf-8"), f.name
    # a Tab that is not for the map is never sent on as a key: it came back to Ridge's own shortcut and never
    # ended (seen in a real window before 0.105.53 was delivered); the keyboard is moved to the next field
    import inspect

    from ridge_qgis.dock import RidgeDock

    assert "sendEvent" not in inspect.getsource(RidgeDock._tab_pressed)


def test_a_grading_edit_is_regraded_by_refreshs_own_step_not_while_edits_are_applied(session, monkeypatch):  # noqa: F811
    """Site E, Fen 261224: "very long grading refresh times". Applying a grading edit regraded the phase on the
    spot (on the main thread, the window not answering, no progress), and Refresh, finding the terrain graded,
    said "terrain untouched" and timed nothing. It is Refresh's own step now; only when something is placed in the
    same Refresh (a plant) is the ground regraded first, so it stands on the new ground."""
    from ridge_qgis.ridge_core import regrade

    s = session
    _draw_pad(s)
    calls = []
    real = regrade.regrade
    monkeypatch.setattr(regrade, "regrade", lambda *a, **k: calls.append(1) or real(*a, **k))

    def mid():
        from ridge_qgis.ridge_core.sampling import GradeSampler

        xy = s.project.to_local_xy((PAD[0] + PAD[2]) / 2, (PAD[1] + PAD[3]) / 2)
        return float(GradeSampler(s.project, s.sid).sample([xy])[0])

    def raise_pad(by):
        lyr = s.layer("areas")
        f = next(q for q in lyr.getFeatures() if q["name"] == "House pad")
        lyr.startEditing()
        lyr.changeAttributeValue(f.id(), lyr.fields().indexOf("elevation"), float(f["elevation"]) + by)

    z0 = mid()
    raise_pad(2.0)
    s.apply_edits()
    assert not calls  # (not regraded while the edit is applied)
    report = s.core_refresh()
    assert any(not t.get("skipped") for t in report["terrain"].values())  # (Refresh's own step did it)
    z1 = mid()
    assert z1 > z0 + 1.9
    # with a plant placed on the pad in the same Refresh: the ground is regraded first, and it stands on it
    s.load_layers()
    calls.clear()
    raise_pad(3.0)
    pl = s.layer("plants")
    pl.startEditing()
    f = QgsFeature(pl.fields())
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY((PAD[0] + PAD[2]) / 2, (PAD[1] + PAD[3]) / 2)))
    f["species"] = "Oak"
    pl.addFeature(f)
    s.apply_edits()
    assert calls
    from ridge_qgis.ridge_core import plants, states

    new = max(plants.plants(s.project), key=lambda e: e.id())
    assert states.position(s.project, new, s.sid)[2] > z0 + 4.9 - 0.2


def test_a_hardscape_with_its_own_outline_is_edited_in_its_layer(session):  # noqa: F811
    """Fen 261224, three times: "I cant seem to edit hardscapes ... the Edit options are greyed out"; "Still not
    seeing the hardscape edit options for items that arent attached to an alignment/area". An Area hardscape with
    its own outline is the person's shape: the Hardscape layer can be edited when there is one, Edit puts it into
    editing, its reshaped outline is taken at Refresh, and one deleted there is removed. One that follows an Area is
    drawn from it: changed in the layer, it is said and drawn again as it was."""
    import numpy as np

    from ridge_qgis.ridge_core import grading, hardscape

    s = session
    _draw_pad(s)
    p = s.project
    area = grading.elements(p, grading.AREA, s.sid)[0]
    x0, y0 = p.to_local_xy(PAD[0] - 90.0, PAD[1])
    own = s.hardscape.add_hardscape(hardscape.AREA, "Court", coords=[(x0, y0), (x0 + 30, y0), (x0 + 30, y0 + 20),
                                                                     (x0, y0 + 20)])  # fmt: skip
    tied = s.hardscape.add_hardscape(hardscape.AREA, "Terrace", follows=grading.tag_of(area))
    s.refresh()
    lyr = s.layer("hardscape")
    assert not lyr.readOnly() and hardscape.own_outline(p.model.by_guid(own))
    assert not hardscape.own_outline(p.model.by_guid(tied))
    d = _panel(s)
    lst = d.lists["hardscape"]
    lst.tree.setCurrentItem(None)
    lst.tree.setCurrentItem(_row(lst, own))
    assert lst.edit_current() is lyr and lyr.isEditable()  # (Edit: its own layer, in editing)
    assert [f["ridge_guid"] for f in lyr.selectedFeatures()] == [own]

    def feat(guid):
        return next(f for f in s.layer("hardscape").getFeatures() if f["ridge_guid"] == guid)

    before = np.asarray(hardscape.params(p.model.by_guid(own))["points"], float)[:, :2]
    tied_before = feat(tied).geometry().asWkt(3)
    for guid in (own, tied):  # (both moved 5 east in the layer)
        f = feat(guid)
        g = f.geometry()
        g.translate(5.0, 0.0)
        lyr.changeGeometry(f.id(), g)
    assert s.pending_edits().get("hardscape")
    s.refresh()
    after = np.asarray(hardscape.params(p.model.by_guid(own))["points"], float)[:, :2]
    assert sorted(map(tuple, np.round(after - (5.0, 0.0), 2))) == sorted(map(tuple, np.round(before, 2)))
    assert feat(tied).geometry().asWkt(3) == tied_before  # (drawn again from its Area: as it was)
    assert not s.pending_edits().get("hardscape")
    # deleted in the layer: removed
    lyr = s.layer("hardscape")
    lyr.startEditing()
    lyr.deleteFeature(feat(own).id())
    s.refresh()
    assert own not in [e.GlobalId for e in hardscape.elements(p, s.sid)]
    assert s.layer("hardscape").readOnly()  # (only the one that follows its Area is left: worked out)
