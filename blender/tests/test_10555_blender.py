"""0.105.55 in Blender (Fen 261224): a built thing's Name, Created in and Demolished in; a deletion by hand."""

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_hardscapes_first_options_and_a_deletion_in_a_later_phase(opened):  # noqa: F811
    """Fen 261224: "all have under the list their first input be name, second be 'Created in', and third be
    'Demolished In'"; "if you manually delete ... an object in a phase after it was created ... it becomes
    demolished in that phase, and still exists in prior phases". The list's options start with the three; a
    hardscape of the first phase taken out from its list in a later one is demolished there, not removed."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import hardscape, panel, phases

    s = opened
    p = s.project
    first, last = phases.phases(p)[0]["id"], phases.phases(p)[-1]["id"]
    assert first != last and s.phase_id() == last
    guid = s.hardscape.add_hardscape(hardscape.AREA, "Court", coords=[(10.0, 10.0), (40.0, 10.0), (40.0, 30.0),
                                                                      (10.0, 30.0)])  # fmt: skip
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    lists.sync_list("hardscape")
    lists.select("hardscape", guid)
    keys = [f.key for f, _v in lists.options("hardscape", guid).fields]
    assert keys[:3] == [panel.NAME_KEY, panel.PHASE_KEY, panel.DEMOLISHED_KEY]
    el = p.model.by_guid(guid)
    lists.set_option("hardscape", guid, panel.NAME_KEY, "Old court")
    assert el.Name == "Old court"
    lists.set_option("hardscape", guid, panel.PHASE_KEY, first)
    assert phases.phase_of(p, el) == first and not phases.demolished_in(el)
    # taken out from its list while the later phase is shown: demolished there, still the first phase's
    s.hardscape.remove_hardscape(guid)
    assert phases.demolished_in(el) == last and el in hardscape.all_elements(p)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert el not in hardscape.elements(p, s.sid)
    assert el in hardscape.elements(p, phases.base_of(p, first))
    # never again, from its options in the first phase
    s.set_list_life("hardscape", guid, panel.DEMOLISHED_KEY, panel.NEVER)
    assert not phases.demolished_in(el) and el in hardscape.elements(p, s.sid)
