import pytest
from conftest import EPSG, ORIGIN

from ridge_core import merge, phases, plants, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.sampling import GradeSampler
from sitecoords import E, N  # (the test site, by distance from its corner)

TILE = 50.0


def _have_ifcmerge():
    try:
        merge.find_ifcmerge()
        return True
    except FileNotFoundError:
        return False


pytestmark = pytest.mark.skipif(not _have_ifcmerge(), reason="ifcmerge not available (set RIDGE_IFCMERGE)")


@pytest.fixture
def saved(synthetic_dem, tmp_path):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Merge test", EPSG, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    g = GradeSampler(p)
    oak = plants.add_species(p, "Oak")
    for i, xy in enumerate([(-120, 60), (80, -90), (130, 100)]):
        plants.place_plant(p, oak, *xy, g, fid=i)
    path = tmp_path / "site.ifc"
    p.save(path)
    return path


def _tree(p, fid):
    return next(t for t in plants.plants(p) if t.Name.endswith(f" {fid}"))


def test_two_apps_edit_different_things(saved):
    a = merge.open_project(saved)  # e.g. QGIS
    b = merge.open_project(saved)  # e.g. Blender
    plants.move_plant(a, _tree(a, 0), -110, 50, GradeSampler(a))
    assert merge.save(a) == "written"
    plants.move_plant(b, _tree(b, 1), 70, -80, GradeSampler(b))
    it = states.create_state(b, "Iteration 1")
    plants.remove_plant(b, _tree(b, 2), it)
    assert merge.save(b) == "merged"

    c = RidgeProject.open(saved)
    assert plants.plant_xyz(_tree(c, 0))[:2] == pytest.approx((-110, 50))  # A's edit kept
    assert plants.plant_xyz(_tree(c, 1))[:2] == pytest.approx((70, -80))  # B's edit kept
    assert [s["name"] for s in phases.states_of(c, "proposed")] == ["Base", "Iteration 1"]
    assert not states.visible(c, _tree(c, 2), states.state_by_name(c, "Iteration 1"))


def test_same_thing_edited_twice_is_a_conflict(saved):
    """0.21 (Fen 261202: "flag in the moment and also have a list"): the same thing changed in both
    versions no longer stops the save. Theirs is kept, yours set aside in the project's Conflicts
    folder and listed in plain words; Use mine puts yours back."""
    a = merge.open_project(saved)
    b = merge.open_project(saved)
    plants.move_plant(a, _tree(a, 0), -110, 50, GradeSampler(a))
    plants.move_plant(a, _tree(a, 1), 60, -60, GradeSampler(a))
    merge.save(a)
    plants.move_plant(b, _tree(b, 0), -130, 70, GradeSampler(b))
    plants.move_plant(b, _tree(b, 2), 120, 90, GradeSampler(b))
    assert merge.save(b) == "merged"
    found = b.last_conflicts
    assert found and all("you and they both changed its position" in c["text"] for c in found)
    assert found[0]["name"].startswith("Oak")
    c = RidgeProject.open(saved)
    assert plants.plant_xyz(_tree(c, 0))[:2] == pytest.approx((-110, 50))  # theirs kept
    assert plants.plant_xyz(_tree(c, 1))[:2] == pytest.approx((60, -60))  # theirs, no conflict
    assert plants.plant_xyz(_tree(c, 2))[:2] == pytest.approx((120, 90))  # yours, no conflict
    listed = merge.conflicts(b)
    assert len(listed) == len(found)
    aside = saved.parent / "Ridge Files" / "Conflicts"
    assert len(list(aside.glob("*/mine.ifc"))) == 1
    for row in listed:
        merge.settle(b, row["id"], use_mine=True)
    assert plants.plant_xyz(_tree(b, 0))[:2] == pytest.approx((-130, 70))  # yours, put back
    assert merge.conflicts(b) == []
    assert merge.save(b) == "written"
    assert plants.plant_xyz(_tree(RidgeProject.open(saved), 0))[:2] == pytest.approx((-130, 70))


def test_someone_else_has_it_open_read_only_and_their_saves(saved, monkeypatch):
    """Fen 261202: a small file per person beside the IFC says who has it open and logs what each
    did; opening a file someone else has open opens it read-only (Edit anyway undoes it); their
    save is announced and Get their changes merges it in, keeping yours."""
    from ridge_core import team

    monkeypatch.setattr(team, "my_name", lambda: "Alex")
    a = merge.open_project(saved)
    assert not a.read_only and (saved.parent / "Ridge Files" / "People").is_dir()
    monkeypatch.setattr(team, "my_name", lambda: "Fen")
    b = merge.open_project(saved)
    assert b.read_only
    assert [p["name"] for p in team.peek(saved)] == ["Alex", "Fen"]
    with pytest.raises(merge.ReadOnly):
        merge.save(b)
    merge.edit_anyway(b)
    plants.move_plant(b, _tree(b, 1), 75, -85, GradeSampler(b))  # Fen's unsaved change
    oak = plants.species_types(a)["Oak"]
    plants.place_plant(a, oak, 10, 10, GradeSampler(a), fid=9)
    assert merge.save(a) == "written"
    [their] = b.team.saves_since(b.base_time, b.base_fp)
    assert their["name"] == "Alex" and their["fingerprint"] == merge.file_hash(saved)
    assert "added" in their["summary"]
    got = merge.get_their_changes(b)
    assert got["conflicts"] == [] and len(plants.plants(b)) == 4  # theirs in
    assert plants.plant_xyz(_tree(b, 1))[:2] == pytest.approx((75, -85))  # yours kept
    assert b.team.saves_since(b.base_time, b.base_fp) == []  # (based on theirs now)
    events = [e["event"] for e in b.team.history()]
    assert "got their changes" in events and "saved" in events and "edit anyway" in events
    merge.close(a)
    assert [p["name"] for p in team.peek(saved)] == ["Fen"]  # Alex closed


def test_a_person_not_seen_lately_no_longer_has_it_open(saved, monkeypatch):
    """A crash or a sleeping laptop never locks anyone out: an entry not seen for ten minutes is
    ignored. And Google Drive's own copies ("site (1).ifc") are found to merge in."""
    import json

    from ridge_core import team

    monkeypatch.setattr(team, "my_name", lambda: "Alex")
    a = merge.open_project(saved)
    f = a.team._file
    d = json.loads(f.read_text(encoding="utf-8"))
    d["seen"] = "2026-01-01T00:00:00+00:00"
    f.write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setattr(team, "my_name", lambda: "Fen")
    assert not merge.open_project(saved).read_only
    (saved.parent / "site (1).ifc").write_bytes(saved.read_bytes())
    (saved.parent / "site (conflicted copy 2026-12-02).ifc").write_bytes(saved.read_bytes())
    (saved.parent / "site plan.ifc").write_bytes(b"")
    assert [p.name for p in team.drive_copies(saved)] == ["site (1).ifc", "site (conflicted copy 2026-12-02).ifc"]


def test_two_people_each_add_an_iteration_and_refresh(saved):
    """Review of 0.7.0: phases, states and regrade fingerprints were single JSON texts on the
    IfcProject, so two people who each added an iteration (or only refreshed) changed the same
    value and the second save was refused. Each state is now its own IfcGroup carrying its own
    fingerprint, so both saves go through and both iterations are there."""
    import shapely

    from ridge_core import pads, refresh

    a = merge.open_project(saved)
    b = merge.open_project(saved)
    ia = states.create_state(a, "Anna's option")
    pads.add_pad(a, shapely.box(-60, -60, -20, -20), 305.0, sid=ia)
    refresh.refresh(a)
    assert merge.save(a) == "written"

    ib = states.create_state(b, "Ben's option")
    plants.remove_plant(b, _tree(b, 2), ib)
    refresh.refresh(b)
    assert merge.save(b) == "merged"

    c = RidgeProject.open(saved)
    assert [s["name"] for s in phases.states_of(c, "proposed")] == ["Base", "Anna's option", "Ben's option"]
    assert len(pads.pads(c, states.state_by_name(c, "Anna's option"))) == 1
    assert not states.visible(c, _tree(c, 2), states.state_by_name(c, "Ben's option"))
    assert states.visible(c, _tree(c, 2), states.state_by_name(c, "Anna's option"))
    assert pads.stale(c) == []  # each state's fingerprint survived the merge


def test_save_keeps_the_same_file_for_a_cloud_drive(tmp_path):
    """Fen 261202: "On google drive it looks like the ifc files are uploading ... as a new file each
    time, rather than a revision". A save now writes into the same file (same inode), with nothing
    written beside it; a save cut short mid-copy is finished from the complete copy on opening."""
    import json

    from ridge_core.merge import cache_dir, file_hash
    from ridge_core.project import RidgeProject, write_in_place

    p = RidgeProject.create("Drive", 2249, 0.0, 0.0, 0.0)
    path = tmp_path / "drive" / "Site.ifc"
    p.save(path)
    inode = path.stat().st_ino
    p.ifc_project.Name = "Changed"
    p.save(path)
    assert path.stat().st_ino == inode  # the same file: a revision, not a new one
    assert sorted(f.name for f in path.parent.iterdir()) == ["Site.ifc"]  # (nothing beside it, even briefly kept)
    assert RidgeProject.open(path).ifc_project.Name == "Changed"
    # a save cut short: the note and the complete copy left in Ridge's folder, the file half written
    p.ifc_project.Name = "Complete"
    done = cache_dir(path) / "Site.ifc.saving"
    p.model.write(str(done))
    note = cache_dir(path) / "Site.ifc.saving.json"
    note.write_text(json.dumps({"target": str(path), "copy": str(done), "hash": file_hash(done)}), encoding="utf-8")
    data = done.read_bytes()
    with open(path, "r+b") as f:
        f.write(data[: len(data) // 2])
        f.truncate()
    assert RidgeProject.open(path).ifc_project.Name == "Complete"
    assert not note.exists() and path.stat().st_ino == inode
    # and the copy itself, in place
    other = tmp_path / "other.ifc"
    other.write_bytes(b"x" * 10)
    write_in_place(path, other)
    assert other.read_bytes() == path.read_bytes()


def test_two_people_hide_different_things(saved):
    """Review of 0.23.1 (261204), on Site B: two people each clicking a different eye was a
    conflict and the second lost theirs, because every hidden item was one JSON list in one value
    on the project. One property per hidden item: both are kept, nothing to settle. And an eye by
    itself doesn't make the project "unsaved" (Fen 261204)."""
    import json

    import ifcopenshell.util.element as ue

    from ridge_core.hostsession import HostSession

    class S(HostSession):
        def __init__(self, project):
            self.project, self.ifc_dirty = project, False

    a, b = S(merge.open_project(saved)), S(merge.open_project(saved))
    a.set_item_hidden("plants", "AAA", True)
    assert a.view_dirty and not a.ifc_dirty
    assert merge.save(a.project) == "written"
    b.set_item_hidden("context", "BBB", True)
    b.set_item_hidden("context", "CCC", True)
    b.set_item_hidden("context", "CCC", False)  # shown again: its property goes
    assert merge.save(b.project) == "merged" and not b.project.last_conflicts
    c = S(RidgeProject.open(saved))
    assert c.view_hidden() == {"plants:AAA", "context:BBB"}
    assert c.item_hidden("plants", "AAA") and not c.item_hidden("context", "CCC")

    # a file from before 0.23.2 keeps its list until the first eye click, which moves it over
    old = S(RidgeProject.open(saved))
    root = old.project.ifc_project
    old.project.set_pset(root, "Ridge_Project", {"Hidden": json.dumps(["cad:X", "plants:AAA"])})
    old.project.forget("hidden")
    assert old.view_hidden() == {"plants:AAA", "context:BBB", "cad:X"}
    old.set_item_hidden("cad", "Y", True)
    assert not (ue.get_pset(root, "Ridge_Project") or {}).get("Hidden")
    kept = {k for k, v in ue.get_pset(root, "Ridge_Hidden").items() if k != "id" and v}
    assert kept == {"plants:AAA", "context:BBB", "cad:X", "cad:Y"} == old.view_hidden()


def test_two_people_both_rebuild_the_terrain(saved):
    """Review of 0.23.1 (261204), on Site B: two people who each changed the grading and
    refreshed could not both save ("0 conflicting change(s); nothing was saved"). The terrain a
    Refresh builds is derived, but it lives in the shared file, so two rebuilt terrains collide
    entity by entity. Their operations merge; the terrain is then built again from both."""
    import shapely

    from ridge_core import pads, refresh, regrade

    first = merge.open_project(saved)  # (a project already refreshed and saved once, as real ones are)
    refresh.refresh(first)
    merge.save(first)
    a = merge.open_project(saved)
    b = merge.open_project(saved)
    pads.add_pad(a, shapely.box(-60, -60, -20, -20), 305.0, name="Anna's pad")
    refresh.refresh(a)
    assert merge.save(a) == "written"
    pads.add_pad(b, shapely.box(-10, -60, 30, -20), 296.0, name="Ben's pad")  # in the same tiles as Anna's
    plants.move_plant(b, _tree(b, 1), 70, -80, GradeSampler(b))
    refresh.refresh(b)
    assert merge.save(b) == "merged" and b.terrain_rebuilt_on_merge
    assert not b.last_conflicts, [(c["name"], c["text"]) for c in b.last_conflicts]

    for c in (b, RidgeProject.open(saved)):  # what Ben has open, and what is on disk
        assert sorted(p.Name for p in pads.pads(c)) == ["Anna's pad", "Ben's pad"]
        g = GradeSampler(c)
        assert g.sample([(-40, -40)])[0] == pytest.approx(305.0, abs=0.01)  # Anna's pad is in the ground
        assert g.sample([(10, -40)])[0] == pytest.approx(296.0, abs=0.01)  # and Ben's
        assert regrade.stale(c) == []
        assert plants.plant_xyz(_tree(c, 1))[:2] == pytest.approx((70, -80))
    # and the next person carries on from it
    a2 = merge.open_project(saved)
    plants.move_plant(a2, _tree(a2, 0), -110, 50, GradeSampler(a2))
    assert merge.save(a2) == "written"


def test_the_cache_is_kept_tidy(tmp_path, monkeypatch):
    """Found 261204: the cache only ever grew (every file ever opened keeps a folder; every drawn
    view of the terrain stays). Once a day at most, what belongs to a project file that is gone
    and what Ridge can work out again are removed after a month unused; backups, recovery files
    and the project in use are never touched."""
    import os
    import time

    from ridge_core import merge

    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    live, gone, mine = tmp_path / "Live.ifc", tmp_path / "Gone.ifc", tmp_path / "Mine.ifc"
    for f in (live, gone, mine):
        f.write_text("ifc", encoding="utf-8")
    folders = {f.name: merge.cache_dir(f) for f in (live, gone, mine)}
    assert (folders["Live.ifc"] / merge.PROJECT_NOTE).read_text(encoding="utf-8") == str(live.resolve())
    for d in folders.values():
        (d / "backups").mkdir()
        (d / "backups" / "20260101-x.ifc").write_text("backup", encoding="utf-8")
        (d / "x.finished.abc.2dm").write_text("mesh" * 100, encoding="utf-8")
        (d / "background-k-1.npz").write_text("bg", encoding="utf-8")
        (d / "x.ifc.s1.base").write_text("snapshot", encoding="utf-8")
        (d / "x.ifc.s1.recovery.ifc").write_text("recovery", encoding="utf-8")
    old = tmp_path / "cache" / "Old-0000000000"  # a folder from before 0.25: no note of its file
    old.mkdir()
    (old / "y.2dm").write_text("mesh", encoding="utf-8")
    gone.unlink()
    now = time.time()

    def age(path, days):
        for f in [path, *path.rglob("*")] if path.is_dir() else [path]:
            os.utime(f, (now - days * 86400, now - days * 86400))

    for d in (*folders.values(), old):
        age(d, 45)
    r = merge.tidy_cache(now=now, keep=[mine])
    assert r["folders"] == 1 and not folders["Gone.ifc"].exists()  # its project file is gone
    assert old.exists()  # (not known whose: kept for half a year)
    d = folders["Live.ifc"]  # the project is still there: only what can be worked out again goes
    assert not (d / "x.finished.abc.2dm").exists() and not (d / "background-k-1.npz").exists()
    assert (d / "backups" / "20260101-x.ifc").exists() and (d / "x.ifc.s1.recovery.ifc").exists()
    assert (d / "x.ifc.s1.base").exists()  # (a session may still be open on it)
    assert all((folders["Mine.ifc"] / n).exists() for n in ("x.finished.abc.2dm", "background-k-1.npz"))  # in use
    assert not (old / "y.2dm").exists()  # (what can be worked out again goes from there too)
    assert r["files"] == 3 and r["bytes"] > 400
    assert merge.tidy_cache(now=now + 3600) == {"folders": 0, "files": 0, "bytes": 0}  # once a day at most
    age(old, 200)
    age(folders["Live.ifc"] / "x.ifc.s1.base", 130)
    r = merge.tidy_cache(now=now, force=True)
    assert r["folders"] == 1 and not old.exists() and not (d / "x.ifc.s1.base").exists()
    assert merge.cache_size() > 0


def test_the_project_folder_is_ridge_files(tmp_path):
    """0.33.1 (Fen 261206: "rather than calling the folder by the filename plus ridge ... just called it Ridge
    Files"): an older project's "Site Ridge" renamed "Ridge Files" at open, and the IFC's paths into it with it;
    two IFCs in one folder share it, each with its own people."""
    from ridge_core import team
    from ridge_core.pset_cache import cached_pset

    p = RidgeProject.create("Folder", 6590, E(810), N(950), 900.0, tile_size=100.0)
    path = tmp_path / "Site.ifc"
    p.save(path)
    old = tmp_path / "Site Ridge" / "Plant images"
    old.mkdir(parents=True)
    (old / "Maple.png").write_bytes(b"png")
    p.model.createIfcImageTexture(True, True, None, None, None, "Site Ridge/Plant images/Maple.png")
    p.set_pset(p.ifc_project, "Ridge_Survey", {"RelativePath": "Site Ridge/Sources/dem.tif"})
    p.save(path)
    q = merge.open_project(path)
    assert (tmp_path / "Ridge Files" / "Plant images" / "Maple.png").exists() and not (
        tmp_path / "Site Ridge"
    ).exists()
    assert q.moved_folder
    assert q.model.by_type("IfcImageTexture")[0].URLReference == "Ridge Files/Plant images/Maple.png"
    assert cached_pset(q.ifc_project, "Ridge_Survey")["RelativePath"] == "Ridge Files/Sources/dem.tif"
    assert team.folder(path, make=False) == tmp_path / "Ridge Files"
    # another IFC in the same folder: its people apart
    other = tmp_path / "Barn.ifc"
    p.save(other)
    r = merge.open_project(other)
    assert r.team.here() == [] and len(list((tmp_path / "Ridge Files" / "People").glob("*.json"))) == 2
    merge.close(q)
    merge.close(r)
