"""0.105.38 in QGIS: a list that went with its form is never asked to fill itself."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_forests_mix_gone_with_its_form_does_not_break_the_panel(session):  # noqa: F811
    """Fen 261223 (QGIS on a Mac, a click on a status badge): "RuntimeError: wrapped C/C++ object of type
    RidgeList has been deleted" (panel_qt.keep_place, from dock._refresh_ui). A Forest species' mix is a list made
    inside the plant library's settings; another species picked, that form is built again and the list is gone,
    but it stayed among the panel's lists and the next time the panel was brought up to date it was refreshed."""
    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QCoreApplication, QEvent

    from ridge_qgis.ridge_core import plants

    s = session
    maple = plants.add_species(s.project, "Red maple", "Acer rubrum")
    plants.set_plant_type(s.project, maple, "Tree")
    woods = plants.add_species(s.project, "Woods")
    plants.set_plant_type(s.project, woods, plants.FOREST)
    d = _panel(s)
    d.refresh_ui()
    d.show_plant_library(woods.GlobalId)
    mix = d.lists["forest_mix"]
    d.show_plant_library(maple.GlobalId)  # (another species: the Forest's form, and its list, go)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert sip.isdeleted(mix)
    assert "forest_mix" not in d.lists
    d.refresh_ui()  # (as the badge's click did: no error)
    # and however one comes to be gone: taken off the roll, never refreshed
    d.lists["forest_mix"] = mix
    assert mix not in d.live_lists() and "forest_mix" not in d.lists
    mix_refresh = type(mix).refresh
    assert mix_refresh(mix) is None  # (asked directly: nothing, not an error)
    d.show_plant_library(woods.GlobalId)
    assert not sip.isdeleted(d.lists["forest_mix"]) and d.lists["forest_mix"] in d.live_lists()
