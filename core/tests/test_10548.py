"""0.105.48 (Fen 261224): the clearings' labels can be switched off; Refresh's late steps are said one by one."""

from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, log, profile, refresh, states
from ridge_core.hostsession import HostSession


def test_the_clearings_labels_are_on_until_switched_off_and_kept_with_the_project(flat):  # noqa: F811
    """Fen 261224: "add a toggle for clearing labels ... at the top of the clearing panel above the list"."""
    s = HostSession()
    s.project, s.sid = flat, states.BASE
    assert clearing.labels_shown(flat) and s.clearings.labels_shown()
    assert not s.clearings.set_labels_shown(True)  # (as it was: nothing changed)
    s.ifc_dirty = False
    assert s.clearings.set_labels_shown(False) and s.ifc_dirty
    assert not clearing.labels_shown(flat)
    assert s.clearings.set_labels_shown(True) and clearing.labels_shown(flat)
    assert any(p.name == "ClearingLabelsOff" for ps in profile.PSETS for p in ps.props if ps.name == "Ridge_Project")


def test_refreshs_late_steps_are_each_said_to_the_diagnostics_file(flat, tmp_path):  # noqa: F811
    """Fen 261224: "I just had a long hang when saving a QGIS file". Its diagnostics file had "Started: Save" and,
    92 seconds later, "Saved", and nothing between: all that Refresh does after the terrain was one step. Each is
    said before it starts, so the last one named is where a hang is; and a hang is written after 30 seconds."""
    path = tmp_path / "diagnostics.txt"
    was = log.followed()
    log.follow(path)
    try:
        refresh.refresh(flat, sid=states.BASE)
    finally:
        log.follow(was)
    said = path.read_text(encoding="utf-8")
    for what in ("objects put on the ground", "the alignments written", "the hardscape's bodies written",
                 "the retaining walls' bodies written", "which phases are stale"):  # fmt: skip
        assert f"Started: {what}" in said, said
    assert log.HANG_S <= 30.0
