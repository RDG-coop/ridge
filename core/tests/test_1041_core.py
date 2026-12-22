"""0.104.1: the plants' speed (the outside review of 0.102.0): every plant's status at once, the plants listed once,
the ground sampled once at a redrape. Each gives the same answers as the slower way it replaces."""

from __future__ import annotations

import numpy as np
import shapely

from ridge_core import clearing, phases, plants, states
from ridge_core.project import RidgeProject


class _Ground:
    def __init__(self, z):
        self.z = z
        self.calls = 0

    def sample(self, xy):
        self.calls += 1
        xy = np.asarray(xy, float)
        return np.where(xy[:, 0] < 50, self.z, np.nan)  # (beyond x 50: no ground there)


def _site(n=60):
    p = RidgeProject.create("Speed", 6590, 0.0, 0.0, 100.0)
    tree = plants.add_species(p, "Oak", "Quercus alba")
    shrub = plants.add_species(p, "Hazel", "Corylus americana")
    rng = np.random.default_rng(3)
    pts = np.column_stack([rng.uniform(0, 100, n), rng.uniform(0, 100, n), np.full(n, 100.0)])
    plants.place_plants(p, tree, pts[: n // 2], sid=states.BASE)
    plants.place_plants(p, shrub, pts[n // 2 :], sid=states.BASE)
    return p


def test_every_status_at_once_is_each_ones_status():
    p = _site()
    first = phases.phases(p)[0]["id"]
    later = phases.add_phase(p, "Clearing")
    last = phases.add_phase(p, "Planting")
    els = plants.plants(p)
    clearing.add(p, shapely.box(0, 0, 40, 100), "West", later)
    plants.set_status(p, els[:3], later, "Kill")  # by hand: their own event wins over the clearing
    plants.set_status(p, els[3:6], first, "Remove")
    phases.assign(p, els[7], last)  # planted after the clearing: not cleared
    for pid in (first, later, last):
        each = {el.GlobalId: plants.status_in(p, el, pid) for el in els}
        assert plants.statuses(p, els, pid) == each
    assert set(plants.statuses(p, els, later).values()) >= {"Kill", "Remove"}


def test_the_plants_are_listed_again_when_one_is_added_or_removed():
    p = _site(10)
    assert len(plants.plants(p)) == 10
    got = plants.plants(p)
    got.pop()  # (a caller changing the list it was given changes nothing remembered)
    assert len(plants.plants(p)) == 10
    t = plants.species_types(p)
    plants.place_plants(p, next(iter(t.values())), np.array([[5.0, 5.0, 100.0]]), sid=states.BASE)
    assert len(plants.plants(p)) == 11
    p.model.remove(plants.plants(p)[0])
    assert len(plants.plants(p)) == 10


def test_a_redrape_samples_the_ground_once_and_moves_only_what_moved():
    p = _site(20)
    g = _Ground(101.0)
    west = [el for el in plants.plants(p) if states.position(p, el, states.BASE)[0] < 50]
    assert plants.redrape(p, states.BASE, g) == len(west)
    assert g.calls == 1
    for el in plants.plants(p):  # (where there is no ground, a plant stays as it was)
        assert states.position(p, el, states.BASE)[2] == (101.0 if el in west else 100.0)
    assert plants.redrape(p, states.BASE, g) == 0


# ---------- operations' results kept on disk ----------


def _graded_file(tmp_path, monkeypatch):
    from conftest import EPSG, ORIGIN

    from ridge_core import pads, terrain

    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    rows, cols, cell = 60, 80, 2.0
    jj, ii = np.meshgrid(np.arange(cols), np.arange(rows))
    z = 300 + 0.05 * (jj - cols / 2) * cell + 0.02 * (rows / 2 - ii) * cell
    gt = (ORIGIN[0] - cols * cell / 2, cell, 0.0, ORIGIN[1] + rows * cell / 2, 0.0, -cell)
    p = RidgeProject.create("Kept", EPSG, *ORIGIN, tile_size=40.0)
    for key, t in terrain.dem_to_tiles(z, gt, p, 40.0).items():
        terrain.write_tile(p, key, t, "EXISTING", 40.0)
    pad = pads.add_pad(p, shapely.box(-20, -20, 10, 10), 301.0)
    path = tmp_path / "site.ifc"
    p.save(path)
    return p, pad, path


def test_an_operation_run_in_an_earlier_session_is_replayed_from_disk(tmp_path, monkeypatch):
    """The outside review of 0.102.0 (R7): the first Refresh after opening a project ran every operation again."""
    from ridge_core import kinds, operations, opresults, pads, regrade, terrain

    p, pad, path = _graded_file(tmp_path, monkeypatch)
    regrade.regrade(p, "proposed")
    assert operations.info(p, pad)["reused"] is False
    assert len(list((p.cache_folder() / opresults.FOLDER).glob("*.npz"))) == 1
    ground = {k: terrain.read_surface(e).points.copy() for k, e in terrain.terrain_view(p, states.BASE).items()}
    p.save(path)

    again = RidgeProject.open(path)  # (a new session: nothing in memory)
    pad2 = again.model.by_guid(pad.GlobalId)
    calls = []
    kind = type(kinds.operation(pad2))
    apply = kind.apply
    monkeypatch.setattr(kind, "apply", lambda self, run, el: (calls.append(el.Name), apply(self, run, el))[1])
    later = pads.add_pad(again, shapely.box(15, 15, 30, 30), 299.0)  # (a change below it: a regrade)
    again.set_pset(later, "Ridge_Operation", {"Order": 5000.0})  # (below it in the list)
    regrade.regrade(again, "proposed")
    assert calls == [later.Name]  # the first pad replayed from disk, the new one run
    assert operations.info(again, pad2)["reused"] is True
    replayed = {k: terrain.read_surface(e).points for k, e in terrain.terrain_view(again, states.BASE).items()}

    fresh = RidgeProject.open(path)  # the same change with nothing kept on disk: the same ground, exactly
    monkeypatch.setattr(opresults, "load", lambda *a: None)
    later = pads.add_pad(fresh, shapely.box(15, 15, 30, 30), 299.0)
    fresh.set_pset(later, "Ridge_Operation", {"Order": 5000.0})
    regrade.regrade(fresh, "proposed")
    assert calls == [later.Name, pad.Name, later.Name]
    ran = {k: terrain.read_surface(e).points for k, e in terrain.terrain_view(fresh, states.BASE).items()}
    assert set(ran) == set(replayed) and all(np.array_equal(ran[k], replayed[k]) for k in ran)
    assert ground  # (and the first session's ground was graded)


def test_a_result_kept_on_disk_is_not_read_for_another_version_or_another_dem(tmp_path, monkeypatch):
    import ridge_core
    from ridge_core import opresults, regrade, survey

    p, _pad, _path = _graded_file(tmp_path, monkeypatch)
    regrade.regrade(p, "proposed")
    [f] = (p.cache_folder() / opresults.FOLDER).glob("*.npz")
    salt = opresults.salt(p)
    monkeypatch.setattr(ridge_core, "__version__", "9.9.9")
    assert opresults.salt(p) != salt
    monkeypatch.undo()
    monkeypatch.setattr(survey, "reference", lambda project: {"SHA256": "another DEM"})
    assert opresults.salt(p) != salt
    assert f.exists()


def test_a_damaged_result_on_disk_is_said_and_the_operation_runs(tmp_path, monkeypatch, caplog):
    from ridge_core import log, operations, opresults, regrade

    p, pad, path = _graded_file(tmp_path, monkeypatch)
    regrade.regrade(p, "proposed")
    [f] = (p.cache_folder() / opresults.FOLDER).glob("*.npz")
    f.write_bytes(b"not a result")
    p.save(path)
    again = RidgeProject.open(path)
    from ridge_core import pads

    pads.add_pad(again, shapely.box(15, 15, 30, 30), 299.0)
    with log.expecting(ValueError, OSError):
        regrade.regrade(again, "proposed")
    assert operations.info(again, again.model.by_guid(pad.GlobalId))["reused"] is False


def test_what_an_operation_does_beside_its_tiles_is_kept_as_data_or_not_at_all(tmp_path, monkeypatch):
    from ridge_core import opresults
    from ridge_core.terrain import Tin

    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    p = RidgeProject.create("Kept", 6590, 0.0, 0.0, 100.0)
    p.save(tmp_path / "site.ifc")
    done = []
    monkeypatch.setitem(opresults.ALSO, "test.note", lambda project, what: done.append(what))
    t = Tin(np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1.0]]), np.array([[0, 1, 2]]), None)
    result = {"tiles": [((0, 0), t, True, t, None)], "info": {"report": {"n": np.int64(3)}},
              "region": shapely.box(0, 0, 1, 1), "also": [lambda: None],
              "saved": [["test.note", "outline"]]}  # fmt: skip
    assert opresults.save(p, "chain", "salt", result)
    got = opresults.load(p, "chain", "salt")
    (key, tin, counted, before, recorded) = got["tiles"][0]
    assert key == (0, 0) and counted and recorded is None and np.array_equal(tin.points, t.points)
    assert before is tin  # (one tile written once)
    assert got["info"] == {"report": {"n": 3}} and got["region"].equals(shapely.box(0, 0, 1, 1))
    got["also"][0]()
    assert done == ["outline"]
    # a follow-up that isn't data: kept in memory only
    assert not opresults.save(p, "other", "salt", {**result, "saved": [None]})
    assert opresults.load(p, "other", "salt") is None
    # no file yet (a new project): nothing kept
    assert not opresults.save(RidgeProject.create("New", 6590, 0.0, 0.0, 100.0), "chain", "salt", result)
