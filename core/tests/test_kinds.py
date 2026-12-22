"""The element-kind registry (ARCHITECTURE §4.2): a new kind of terrain operation is one class
and one register call; the regrade, change detection, phases and the panel pick it up."""

import ifcopenshell.guid
import ifcopenshell.util.element
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import kinds, operations, pads, panel, phases, regrade, states, terrain, tin
from ridge_core.project import Chunk, RidgeProject
from ridge_core.terrain import Tin

TILE = 50.0


class RaiseOperation(kinds.OperationKind):
    """A test kind: lifts the ground inside a rectangle by a height."""

    key = "TestRaise"
    label = "Raise"
    pset = "Ridge_TestRaise"

    @staticmethod
    def add(project, box, height, sid=states.BASE):
        el = project.new_element("IfcAnnotation", "Raise", Chunk.TERRAIN, object_type="Ridge test raise")
        tin._set_rep(project, el, [tin._polyline_rep(project, np.array([[*box[:2], 0.0], [*box[2:], 0.0]]))])
        project.set_pset(
            el, "Ridge_TestRaise", {"RidgeKind": "TestRaise", "Box": shapely.box(*box).wkt, "Height": float(height)}
        )
        project.set_pset(el, "Ridge_Operation", {"RidgeKind": "TestRaise", "Order": 50.0, "Enabled": True})
        states.mark_added_in_state(project, el, sid)
        return el

    def _params(self, el):
        p = ifcopenshell.util.element.get_pset(el, "Ridge_TestRaise")
        return shapely.from_wkt(p["Box"]), p["Height"]

    def signature(self, project, el, sid):
        area, height = self._params(el)
        return [area.wkt, height]

    def apply(self, run, el):
        area, height = self._params(el)
        if height < 0:
            raise kinds.OperationError("A raise can't go down")
        for key in run.keys():
            if not area.intersects(run.start.box(key)):
                continue
            before = run.before(key)
            inside = shapely.contains_xy(area, before.points[:, 0], before.points[:, 1])
            if inside.any():
                pts = before.points.copy()
                pts[inside, 2] += height
                run.replace(key, Tin(pts, before.triangles.copy(), None), source=el, before=before)


@pytest.fixture
def raise_kind():
    kinds.register(RaiseOperation)
    yield kinds.get("TestRaise")
    kinds.REGISTRY._kinds.pop("TestRaise")


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Kinds", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    return p


def test_the_built_in_kinds_are_registered_and_recognise_their_elements(proj):
    keys = {k.key for k in kinds.REGISTRY.all()}
    assert {"Area", "Linear", "TIN", "TinInput", "TerrainSurface", "Plant", "Object", "Earthworks"} <= keys
    pad = pads.add_pad(proj, shapely.box(-20, -20, 20, 20), 5.0)
    op = tin.add_operation(proj, "Survey")
    brk = tin.add_break(proj, op, np.array([[0, 0, 1.0], [10, 0, 1.0]]))
    assert kinds.of(pad).key == "Area" and operations.kind(pad) == "Area"  # pads are Areas (0.8.6)
    assert kinds.of(op).key == "TIN" and kinds.of(brk).key == "TinInput"
    assert kinds.operation(brk) is None  # an input is not itself an operation
    assert kinds.of(terrain.surfaces(proj)[0]).key == "TerrainSurface"
    assert kinds.of(proj.site) is None  # not something Ridge manages
    # operations and their inputs stay in their own phase; terrain carries into later ones
    assert not phases.carries_forward(pad) and not phases.carries_forward(brk)
    assert phases.carries_forward(terrain.surfaces(proj)[0])


def test_a_new_operation_kind_needs_no_change_to_the_regrade(proj, raise_kind):
    el = RaiseOperation.add(proj, (-30, -30, 30, 30), 2.0)
    assert operations.kind(el) == "TestRaise" and el in operations.operations(proj, states.BASE)
    report = regrade.regrade(proj, "proposed")
    assert report[states.BASE]["written"] > 0
    view = terrain.terrain_view(proj, states.BASE)
    before = terrain.terrain_view(proj, states.BASE, status="EXISTING")
    key = terrain.tile_key(next(e for e in view.values() if terrain.status_of(e) == "NEW"))
    dz = terrain.read_surface(view[key]).points[:, 2] - terrain.read_surface(before[key]).points[:, 2]
    assert dz.max() == pytest.approx(2.0, abs=1e-3) and dz.min() >= -1e-9
    # its change shows in cut and fill, attributed to it
    from ridge_core import earthworks

    [row] = earthworks.summary(proj, states.BASE)
    assert row["name"] == "Raise" and row["fill"] > 0 and row["cut"] == 0
    # unchanged: skipped; changed: rebuilt (its signature is what decides)
    assert regrade.regrade(proj, "proposed")[states.BASE].get("skipped")
    proj.set_pset(el, "Ridge_TestRaise", {"Height": 3.0})
    assert not regrade.regrade(proj, "proposed")[states.BASE].get("skipped")


def test_an_operation_that_cannot_be_built_says_so_and_the_rest_still_run(proj, raise_kind):
    bad = RaiseOperation.add(proj, (-30, -30, 30, 30), -1.0)
    pad = pads.add_pad(proj, shapely.box(40, 40, 60, 60), 310.0)
    regrade.regrade(proj, "proposed")
    assert operations.info(proj, bad)["error"] == "A raise can't go down"
    assert operations.info(proj, pad)["error"] is None
    assert "Problem: A raise can't go down" in panel.operation_options(proj, states.BASE, bad.GlobalId).lines
    assert terrain.surfaces(proj, "NEW")  # the pad was still built


def test_names_from_before_the_regrade_module_still_work(proj):
    assert pads.regrade is regrade.regrade and pads.stale is regrade.stale
    assert pads._Existing is regrade.StartingTerrain and pads.GROUPS is regrade.GROUPS


def test_an_operation_whose_inputs_did_not_change_is_not_run_again(proj, raise_kind, monkeypatch):
    """RDG, testing 0.8.0: switching the pads off took 22 s, most of it rebuilding the TIN above
    them, which had not changed. Each operation's result is now remembered under a fingerprint
    of the terrain it starts from and its own inputs, and replayed."""
    from ridge_core import earthworks

    first = RaiseOperation.add(proj, (-30, -30, 30, 30), 2.0)
    pad = pads.add_pad(proj, shapely.box(40, 40, 60, 60), 310.0)
    proj.set_pset(first, "Ridge_Operation", {"Order": 1.0})
    calls = []
    apply = RaiseOperation.apply
    monkeypatch.setattr(
        RaiseOperation, "apply", lambda self, run, el: (calls.append(el.Name), apply(self, run, el))[1]
    )

    regrade.regrade(proj, "proposed")
    assert calls == ["Raise"]
    with_pad = {k: terrain.read_surface(e).points.copy() for k, e in terrain.terrain_view(proj, states.BASE).items()}
    fill_before = earthworks.summary(proj, states.BASE)

    operations.set_value(proj, pad, states.BASE, "enabled", False)  # change only the pad
    regrade.regrade(proj, "proposed")
    assert calls == ["Raise"]  # the raise above it was replayed, not run
    assert operations.info(proj, first)["reused"] is True
    operations.set_value(proj, pad, states.BASE, "enabled", True)
    regrade.regrade(proj, "proposed")
    assert calls == ["Raise"]
    again = {k: terrain.read_surface(e).points for k, e in terrain.terrain_view(proj, states.BASE).items()}
    assert set(again) == set(with_pad) and all(np.array_equal(again[k], with_pad[k]) for k in again)
    assert earthworks.summary(proj, states.BASE) == fill_before  # replayed results still count their cut and fill

    proj.set_pset(first, "Ridge_TestRaise", {"Height": 3.0})  # its own input changed: run again
    regrade.regrade(proj, "proposed")
    assert calls == ["Raise", "Raise"] and operations.info(proj, first)["reused"] is False
    proj.forget()  # a reloaded or merged model starts clean
    proj.set_pset(first, "Ridge_TestRaise", {"Height": 4.0})
    regrade.regrade(proj, "proposed")
    assert calls == ["Raise", "Raise", "Raise"]


def test_an_element_looked_at_before_its_marking_is_added_is_still_recognised(proj):
    """0.20.1 remembers kinds (and their absence) so a redraw doesn't read every property set again
    (Fen 261202: switching phases hung). An element marked after it was first looked at is still seen."""
    from ridge_core import grading

    el = proj.model.createIfcAnnotation(ifcopenshell.guid.new(), None, "Later")
    assert kinds.of(el) is None and grading.kind_of(el) is None
    proj.set_pset(el, "Ridge_Area", {"RidgeKind": "Area"})
    assert kinds.of(el).key == "Area" and grading.kind_of(el) == "Area"


def test_a_tin_is_read_once_and_shared_read_only(proj):
    """0.20.1: a phase switch read the same tiles five times over (Fen 261202). Now each is read once;
    the arrays are shared, so they can't be changed by mistake, and a replaced model is read afresh."""
    el = terrain.surfaces(proj)[0]
    a, b = terrain.read_surface(el), terrain.read_surface(el)
    assert a.points is b.points and a is not b
    with pytest.raises(ValueError):
        a.points[0, 2] += 1.0
    proj.model = proj.model  # (as a merge does: the model replaced)
    assert terrain.read_surface(el).points is not a.points
