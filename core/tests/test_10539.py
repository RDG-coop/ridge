"""0.105.39: a building's outline is the true shape of its parts (Fen 261223: "there are two separate objects, not
touching, in one structure called Decks ... the outline created does a kind of Convex hull of both, making one big
structure that doesnt exist. Outlines should be true outlines and shouldnt merge separate objects within a
structure... ie. if there are two separate decks, the outline should show two separate decks")."""

import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)


def _slab(pts, z=3.0, t=0.5):
    """A flat slab over a plan outline (its top, its bottom, its sides)."""
    n = len(pts)
    v = [(x, y, z) for x, y in pts] + [(x, y, z + t) for x, y in pts]
    faces = [list(range(n)), list(range(n, 2 * n))] + [[k, (k + 1) % n, n + (k + 1) % n, n + k] for k in range(n)]
    return np.array(v, float), faces


def _part(p, s, b, name, pts):
    import ifcopenshell.api

    from ridge_core import structures

    el = ifcopenshell.api.run("root.create_entity", p.model, ifc_class="IfcBuildingElementProxy", name=name)
    ifcopenshell.api.run("geometry.edit_object_placement", p.model, product=el)
    ifcopenshell.api.run(
        "spatial.assign_container", p.model, products=[el], relating_structure=structures.storey(p, b)
    )
    structures.set_part_shape(p, el, *_slab(pts))
    return el


def test_two_decks_that_do_not_touch_are_two_outlines(flat):  # noqa: F811
    from test_grading import _session

    from ridge_core import fromscan, states

    p = flat
    s = _session(p)
    b = p.model.by_guid(s.structures.new_building("Decks"))
    _part(p, s, b, "Deck 1", [(0, 0), (20, 0), (20, 15), (0, 15)])
    _part(p, s, b, "Deck 2", [(40, 30), (55, 30), (55, 45), (40, 45)])
    g = fromscan.footprint(p, b)
    assert g.geom_type == "MultiPolygon" and len(g.geoms) == 2
    assert g.area == pytest.approx(20 * 15 + 15 * 15)
    assert not g.contains(__import__("shapely").Point(30, 22))  # (the ground between them is not the building's)
    # in an iteration where one was reshaped: still two, as they are there
    it = states.create_state(p, "Iteration 1", parent=s.sid)
    assert fromscan.footprint(p, b, it).geom_type == "MultiPolygon"
    # an L-shaped deck is an L, not the square round it; two that touch are one
    c = p.model.by_guid(s.structures.new_building("Terrace"))
    _part(p, s, c, "L", [(0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30)])
    g = fromscan.footprint(p, c)
    assert g.geom_type == "Polygon" and g.area == pytest.approx(30 * 10 + 10 * 20)
    _part(p, s, c, "Step", [(30, 0), (36, 0), (36, 10), (30, 10)])
    g = fromscan.footprint(p, c)
    assert g.geom_type == "Polygon" and g.area == pytest.approx(30 * 10 + 10 * 20 + 60)
    assert fromscan.building_lines(p, c)[0]  # (said without an error, whatever its shape)


def test_a_parts_shape_seen_from_above():
    from ridge_core import fromscan

    v, f = _slab([(0, 0), (10, 0), (10, 10), (0, 10)])
    assert fromscan.plan_shape(v, f).area == pytest.approx(100.0)
    wall = np.array([(0, 0, 0), (10, 0, 0), (10, 0, 8), (0, 0, 8)], float)  # (upright: it covers nothing)
    assert fromscan.plan_shape(wall, [[0, 1, 2, 3]]) is None
    assert fromscan.plan_shape(np.zeros((2, 3)), []) is None
    many = [[0, 1, 2]] * (fromscan.PLAN_FACES_MOST + 1)  # (very many faces: its hull, at once)
    assert fromscan.plan_shape(v, many).area == pytest.approx(100.0)


def test_an_area_says_when_its_cross_section_has_a_wall_it_does_not_build(flat):  # noqa: F811
    """Fen 261223: "I have an Area that has a cross section called Retaining wall patio assigned to it. That cross
    section has a two foot retaining wall. But that retaining wall doesnt show up in the actual grading after
    refresh?" An Area takes its cross-section's slopes alone; it never said so."""
    from test_grading import _session

    from ridge_core import grading, panel, profiles, xsections

    p = flat
    s = _session(p)
    area = grading.add_area(p, np.array([[20, 20], [40, 20], [40, 35], [20, 35]], float), 0.0, sid=s.sid)
    v = panel.operation_options(p, s.sid, area.GlobalId)
    assert not any("does not build" in x for x in v.lines)  # (a plain cross-section: nothing to say)
    r = xsections.recipe(p, profiles.get(p, grading.params(area)["Profile"]) or profiles.preset("Daylight 1:3", p))
    r.pieces.append(dict(xsections.PIECE_DEFAULTS["wall"], kind="wall", side="both", where="both", at_next="stop"))
    profiles.save(p, xsections.profile_of(p, "Retaining Wall Patio", r))
    grading.edit(p, area, s.sid, Profile="Retaining Wall Patio")
    area = grading.elements(p, grading.AREA, sid=s.sid)[0]
    v = panel.operation_options(p, s.sid, area.GlobalId)
    (said,) = [x for x in v.lines if "does not build" in x]
    assert "retaining wall" in said and "Retaining Wall operation" in said and said.startswith("⚠ ")
    line = grading.add_linear(p, np.array([[60, 0, 0], [120, 0, 0]], float), name="Drive", sid=s.sid)
    grading.edit(p, line, s.sid, Profile="Retaining Wall Patio")
    line = grading.elements(p, grading.LINEAR, sid=s.sid)[0]
    assert not any("does not build" in x for x in panel.operation_options(p, s.sid, line.GlobalId).lines)


def test_traced_trunks_do_not_come_in_unless_asked_for(tmp_path):
    """Fen 261223: "There appears to be trunk data importing with the Ridge Points import, but I dont know where
    its being stored in the IFC, I cant seem to turn them off. We dont need this trunk data, so it shouldnt come
    in with the import"."""
    from test_fromscan import E0, H0, N0

    from ridge_core import fromscan
    from ridge_core.fromscan_sample import sample
    from ridge_core.project import RidgeProject
    from ridge_core.units import US_SURVEY_FOOT

    p = RidgeProject.create("Scan", 6590, E0, N0, H0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    run = fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5))
    assert len(run.rows("trunks")) == 1 and not fromscan.trunks_shown(p)
    fromscan.bring_in_trees(p, run)
    assert all(fromscan.trunks(e) == [] for e in fromscan.scanned(p, "tree"))
    # asked for: brought in at the next bring-in; let go of again: taken off the trees at the next
    fromscan.set_settings(p, trunks=True)
    fromscan.bring_in_trees(p, run)
    assert fromscan.trunks_shown(p) and sum(len(fromscan.trunks(e)) for e in fromscan.scanned(p, "tree")) == 1
    fromscan.set_settings(p, trunks=False)
    fromscan.bring_in_trees(p, run)
    assert not fromscan.trunks_shown(p) and all(fromscan.trunks(e) == [] for e in fromscan.scanned(p, "tree"))


def test_the_diagnostics_keep_three_days_a_trail_and_where_a_hang_is(tmp_path):
    """Fen 261223: "Is there anything else we can be rolling into our diagnostics that would make it better at
    capturing situations? I know our diagnostics dont seem to capture python errors ... Should they self delete
    too after say 3 days"."""
    import time

    from ridge_core import log

    assert log.KEEP_S == 3 * 24 * 3600.0
    was = dict(log._file)
    path = tmp_path / "diagnostics.txt"
    log._file["path"] = path
    try:
        log.did("Refresh")
        with log.hang_watch("Save", seconds=0.3), log.hang_watch("Refresh", seconds=0.3):  # (the outer one watches)
            time.sleep(0.8)  # (a step that runs on: where it is in the code is written by itself, while it runs)
        text = path.read_text(encoding="utf-8")
        with log.hang_watch("Refresh"):
            pass  # (a quick one: nothing but its start)
        after = path.read_text(encoding="utf-8")
        try:
            raise KeyError("an error nothing handled")
        except KeyError as e:
            assert log.uncaught(type(e), e, e.__traceback__, "test_10539")
    finally:
        log._file.update(was)
    lines = text.splitlines()
    assert lines[0].endswith("Did: Refresh") and lines[1].endswith("Started: Save")
    assert lines[2].endswith("Started: Refresh")
    assert "Timeout" in text and "most recent call first" in text  # (Python's own report of where it was)
    assert "test_the_diagnostics_keep_three_days_a_trail_and_where_a_hang_is" in text  # (this very line)
    assert "Save took" in text and after.count("Timeout") == text.count("Timeout")
    assert any("an error nothing handled" in x for x in log.errors())
    assert not any("Did:" in m for _t, _lvl, m in log._recent)  # (the trail is the file's, not a handled problem)
