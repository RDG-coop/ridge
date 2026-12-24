"""0.105.55 in QGIS (Fen 261224): a built thing's Name, Created in and Demolished in, first in its options."""

from test_session import PAD, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_hardscapes_name_created_in_and_demolished_in_from_its_options(session):  # noqa: F811
    """Fen 261224: "Could additive objects ... all have under the list their first input be name, second be
    'Created in', and third be 'Demolished In'". The panel asks the session for them once, for every list; set
    from there, the hardscape is renamed, put in the first phase, and gone from the phase it is demolished in."""
    from ridge_qgis.ridge_core import hardscape, panel, phases

    s = session
    p = s.project
    first, last = phases.phases(p)[0]["id"], phases.phases(p)[-1]["id"]
    assert first != last and s.phase_id() == last
    x0, y0 = p.to_local_xy(PAD[0], PAD[1])
    guid = s.hardscape.add_hardscape(hardscape.AREA, "Court", coords=[(x0, y0), (x0 + 30, y0), (x0 + 30, y0 + 20),
                                                                      (x0, y0 + 20)])  # fmt: skip
    s.refresh()
    d = _panel(s)
    lst = d.lists["hardscape"]
    view = lst._with_life(guid, lst.provider.options(guid))
    keys = [f.key for f, _v in view.fields]
    assert keys[:3] == [panel.NAME_KEY, panel.PHASE_KEY, panel.DEMOLISHED_KEY]
    vals = {f.key: v for f, v in view.fields}
    assert vals[panel.NAME_KEY] == "Court" and vals[panel.PHASE_KEY] == last and vals[panel.DEMOLISHED_KEY] == "never"
    el = p.model.by_guid(guid)
    lst._set_option(guid, panel.NAME_KEY, "Old court")
    assert el.Name == "Old court"
    lst._set_option(guid, panel.PHASE_KEY, first)  # (it was there already: the first phase's)
    assert phases.phase_of(p, el) == first
    lst._set_option(guid, panel.DEMOLISHED_KEY, last)  # (and taken away in this one)
    assert phases.demolished_in(el) == last
    s.refresh()
    assert guid not in [f["ridge_guid"] for f in s.layer("hardscape").getFeatures()]  # (gone from this phase)
    assert el in hardscape.all_elements(p)  # (and still the first phase's)
    # one of the list's own options still goes to the list
    assert not s.set_list_life("hardscape", guid, "Offset", 1.0)
