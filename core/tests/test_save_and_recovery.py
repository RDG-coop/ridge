"""Saving is safe (never a half-written project), earlier versions are kept as backups, and
work up to the last Refresh can be recovered after a crash, but only when that cannot
overwrite someone else's save."""

import ifcopenshell
import pytest
from conftest import EPSG, ORIGIN

from ridge_core import log, merge, states
from ridge_core import project as project_module
from ridge_core.hostsession import HostSession
from ridge_core.project import RidgeProject


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))


@pytest.fixture
def saved(tmp_path):
    p = RidgeProject.create("Save", EPSG, *ORIGIN)
    p.save(tmp_path / "project" / "site.ifc")
    return tmp_path / "project" / "site.ifc"


class Session(HostSession):
    shown = 0

    def show(self):
        self.shown += 1


def test_a_failed_save_leaves_the_project_file_as_it_was(saved, monkeypatch):
    before = saved.read_bytes()
    p = RidgeProject.open(saved)
    states.create_state(p, "Iteration 1")

    def broken_write(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("ISO-10303-21; half a fi")
        raise OSError("disk full")

    monkeypatch.setattr(p.model, "write", broken_write, raising=False)
    monkeypatch.setattr(
        type(p), "model", property(lambda self: type("M", (), {"write": staticmethod(broken_write)})())
    )
    # (the stand-in model has only write: tidying it fails, said and passed over, as it would be in Ridge)
    with pytest.raises(OSError, match="disk full"), log.expecting(AttributeError):
        p.save()
    assert saved.read_bytes() == before  # untouched
    assert [f.name for f in saved.parent.iterdir()] == ["site.ifc"]  # and no half-written file left beside it


def test_each_save_keeps_the_version_it_replaces_as_a_backup(saved, monkeypatch):
    monkeypatch.setattr(project_module, "BACKUPS_KEPT", 2)
    ticks = iter(range(100))
    monkeypatch.setattr(project_module.time, "strftime", lambda *_: f"20261119-1200{next(ticks):02d}")
    p = RidgeProject.open(saved)
    for n in range(4):
        states.create_state(p, f"Iteration {n}")
        p.save()
    backups = p.backups()
    assert len(backups) == 2  # only the newest two are kept
    newest = RidgeProject(ifcopenshell.open(str(backups[0])))
    assert [s["name"] for s in states.states(newest)][-1] == "Iteration 2"  # the version before the last save
    assert (
        not any(saved.parent.glob("*backup*")) and len(list(saved.parent.iterdir())) == 1
    )  # never beside the project


def test_work_up_to_the_last_refresh_can_be_recovered_after_a_crash(saved):
    s = Session()
    s.project = merge.open_project(saved)
    s.new_state("Option A")
    assert RidgeProject.recovery_status(saved) is None  # nothing refreshed yet
    s.core_refresh()
    del s  # the app crashes: nothing was saved

    assert [x["name"] for x in states.states(RidgeProject.open(saved))] == ["Base", "Base"]
    prompt = HostSession.recovery_prompt(saved)
    assert prompt["safe"] and "can be recovered" in prompt["text"]
    HostSession.recover(saved)
    p = RidgeProject.open(saved)
    assert [x["name"] for x in states.states(p)] == ["Base", "Base", "Option A"]
    assert HostSession.recovery_prompt(saved) is None  # used up
    assert len(p.backups()) == 1  # the file that was replaced is kept


def test_saving_normally_removes_the_recovery_copy(saved):
    s = Session()
    s.project = merge.open_project(saved)
    s.new_state("Option A")
    s.core_refresh()
    assert RidgeProject.recovery_status(saved)["safe"]
    merge.save(s.project)
    assert RidgeProject.recovery_status(saved) is None


def test_recovery_never_overwrites_a_save_made_since(saved):
    s = Session()
    s.project = merge.open_project(saved)
    s.new_state("Mine, unsaved")
    s.core_refresh()
    other = merge.open_project(saved)  # a colleague saves after my last Refresh
    states.create_state(other, "Theirs, saved")
    merge.save(other)

    prompt = HostSession.recovery_prompt(saved)
    assert prompt is not None and not prompt["safe"] and "saved since" in prompt["text"]
    assert RidgeProject.recovery_for(saved) is None
    with pytest.raises(FileNotFoundError):
        HostSession.recover(saved)
    assert [x["name"] for x in states.states(RidgeProject.open(saved))][-1] == "Theirs, saved"
    assert RidgeProject.recovery_status(saved)["path"].exists()  # the unsaved work is still there to open by hand
    HostSession.discard_recovery(saved)
    assert HostSession.recovery_prompt(saved) is None


def test_saving_lays_the_unsaved_work_note_to_rest_and_keeps_the_work_as_a_backup(saved):
    """Fen 261213 (0.56.3): "I continue to get the 'unsaved work' error even after saving." The note was
    looked up once at opening and nothing cleared it at Save; and a copy left by a session that closed
    without saving was never removed, so every opening said it again. Saving with the note showing
    puts the copy among the backups (nothing lost) and the note goes."""
    s = Session()
    s.project = merge.open_project(saved)
    s.new_state("Mine, unsaved")
    s.core_refresh()
    del s  # closed without saving
    other = merge.open_project(saved)  # saved since: the note can only inform
    states.create_state(other, "Saved since")
    merge.save(other)

    s = Session()
    s.project = merge.open_project(saved)
    s.recovery = HostSession.recovery_prompt(saved)
    assert s.recovery and not s.recovery["safe"]
    s.ifc_dirty = True
    merge.save(s.project)
    s.saved_over_recovery()
    assert s.recovery is None
    assert HostSession.recovery_prompt(saved) is None  # not said again at the next opening
    kept = [b for b in s.project.backups() if "-unsaved-" in b.name]
    assert len(kept) == 1 and "Mine, unsaved" in [x["name"] for x in states.states(RidgeProject.open(kept[0]))]


def test_shared_session_behaviour(saved):
    s = Session()
    s.project = merge.open_project(saved)
    it = s.new_state("Option A")
    assert s.sid == it and s.ifc_dirty and s.shown == 1 and s.state_name() == "Option A"
    assert s.state_name("gone") == "?"
    s.ifc_dirty = False
    s.promote()
    assert s.ifc_dirty and states.is_base(s.project, s.sid) and s.shown == 2  # QGIS forgot the flag before 0.8
    s.has_pending_edits = lambda: True
    with pytest.raises(RuntimeError, match="Refresh"):
        s.set_state(it)


def test_a_recovery_copy_is_not_written_on_every_refresh_nor_before_a_save(saved):
    """RDG, testing 0.8.0: Refresh should be snappy. Writing the IFC takes seconds on a large
    project, so a copy is written at most every RECOVERY_EVERY seconds, and never by the
    refresh that is part of a save (Blender's Save wrote one and then saved straight away)."""
    s = Session()
    s.project = merge.open_project(saved)
    s.new_state("Option A")
    written = []
    s.project.write_recovery = lambda: written.append(1)
    s.core_refresh()
    s.core_refresh()
    s.core_refresh(recovery=False)
    assert len(written) == 1  # the first Refresh; the next two are within the interval
    s._recovery_written = (s.project, s._recovery_written[1] - Session.RECOVERY_EVERY - 1)
    s.core_refresh(recovery=False)  # due, but this refresh belongs to a save
    assert len(written) == 1
    s.core_refresh()
    assert len(written) == 2
    s.recovery_copies = False  # the preference
    s._recovery_written = None
    s.core_refresh()
    assert len(written) == 2
