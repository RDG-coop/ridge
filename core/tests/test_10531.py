"""0.105.31: a Blender Bezier in QGIS as a few arcs (Fen 261223: "how would this be handled in QGIS, as I know QGIS
doesnt have bezier? Can it be made into arcs which QGIS does handle?")."""

import numpy as np
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import arcs

TOL = 0.08  # (an inch, in feet)
PTS = np.array([[0.0, 0.0, 10.0], [60.0, 20.0, 11.0], [120.0, -10.0, 12.0], [200.0, 0.0, 13.0]])
HS = (
    ((0.0, 0.0, 0.0), (25.0, 30.0, 0.0)),
    ((-20.0, 5.0, 0.0), (15.0, -25.0, 0.0)),
    ((-30.0, -10.0, 0.0), (0.0, 0.0, 0.0)),  # (its right side straight: on to the last point in a line)
    None,
)


def _through_qgis(coords, handles, closed=False):
    """As QGIS has it and hands it back: drawn as parts, written as WKT, read again."""
    parts = arcs.to_parts(coords, handles, closed=closed, fit=TOL)
    got, was_closed = arcs.parts_of_wkt(arcs.to_wkt(parts, closed=closed, z=not closed))
    return parts, arcs.from_parts(got, closed=was_closed)


def test_a_bezier_stretch_is_a_few_arcs_near_it():
    """Each stretch that follows no circle is drawn as a few arcs (never hundreds of points), each within an inch of
    the curve in plan, joined end to end; a straight stretch stays a line."""
    parts = arcs.to_parts(PTS, HS, fit=TOL)
    assert [k for k, _g in parts] == ["arc", "arc", "line"]
    for (_kind, g), i in zip(parts[:2], (0, 1)):
        hr = np.asarray(HS[i][1], float)
        hl = np.asarray(HS[i + 1][0], float)
        curve = arcs._cubic(PTS[i], hr, hl, PTS[i + 1], np.linspace(0, 1, 3000))[:, :2]
        n_arcs = (len(g) - 1) // 2
        assert 1 <= n_arcs <= 2**arcs.FIT_MOST and np.allclose(g[0], PTS[i]) and np.allclose(g[-1], PTS[i + 1])
        traced = []
        for k in range(n_arcs):
            a, m, b = g[2 * k], g[2 * k + 1], g[2 * k + 2]
            c, r = arcs._circle(a, m, b)
            t0, sweep = arcs._sweep(c, a, m, b)
            t = t0 + sweep * np.linspace(0, 1, 80)
            traced.append(np.column_stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)]))
        traced = np.vstack(traced)
        far = np.array([np.hypot(*(curve - q).T).min() for q in traced]).max()  # (each arc's points to the curve)
        assert far <= TOL, far  # (within an inch)
    # without `fit`, as before 0.105.31: straight between its points
    assert [k for k, _g in arcs.to_parts(PTS, HS)] == ["line"]


def test_a_bezier_left_alone_in_qgis_comes_back_as_it_was():
    """ "If you don't touch it in QGIS, nothing changes: Blender keeps its exact Bezier and handles": a line whose
    other end was moved in QGIS is read back with the arcs' ends, and the stretches not touched are put back: their
    own points and handles, to the last digit kept."""
    _parts, (coords, handles) = _through_qgis(PTS, HS)
    assert len(coords) > len(PTS)  # (QGIS hands back the arcs' ends too)
    back, hs, kept = arcs.put_back(PTS, HS, coords, handles, fit=TOL)
    assert len(back) == len(PTS) and np.allclose(back[:, :2], PTS[:, :2], atol=1e-9) and len(kept) == len(PTS)
    for got, want in zip(hs, HS):
        if want is None:
            assert got is None or not (np.any(got[0]) or np.any(got[1]))
            continue
        for side in (0, 1):
            if np.any(want[side]):
                assert np.allclose(got[side], want[side], atol=1e-12)  # (the Bezier's own, not a fit of the arcs)
    # the last point moved in QGIS (the straight end): both Bezier stretches as they were
    moved = coords.copy()
    moved[-1, :2] += (15.0, 30.0)
    back, hs, _kept = arcs.put_back(PTS, HS, moved, handles, fit=TOL)
    assert len(back) == len(PTS) and np.allclose(back[-1, :2], PTS[-1, :2] + (15.0, 30.0))
    assert np.allclose(hs[0][1], HS[0][1]) and np.allclose(hs[1][0], HS[1][0]) and np.allclose(hs[1][1], HS[1][1])


def test_a_stretch_reshaped_in_qgis_is_its_arcs_and_the_rest_its_bezier():
    """ "If you reshape it in QGIS, the stretch you changed becomes the arcs you drew ... The rest of the line keeps
    its original handles": one arc end of the first stretch dragged; that stretch is read as arcs (its ends points
    of the line now), the second stretch is put back whole."""
    _parts, (coords, handles) = _through_qgis(PTS, HS)
    first = arcs._fitted(PTS[0], np.asarray(HS[0][1], float), np.asarray(HS[1][0], float), PTS[1], TOL)
    assert len(first) >= 5  # (two arcs or more: an end between its own two points to drag)
    k = int(np.argmin(np.hypot(*(coords[:, :2] - first[2, :2]).T)))
    moved = coords.copy()
    moved[k, :2] += (0.0, 6.0)
    back, hs, kept = arcs.put_back(PTS, HS, moved, handles, fit=TOL)
    second_start = int(np.argmin(np.hypot(*(back[:, :2] - PTS[1, :2]).T)))
    assert len(back) > len(PTS) and k in kept  # (the first stretch's arc ends stay: it is arcs now)
    assert np.allclose(back[second_start + 1, :2], PTS[2, :2])  # (nothing between the second stretch's two points)
    assert np.allclose(hs[second_start][1], HS[1][1]) and np.allclose(hs[second_start + 1][0], HS[2][0])


def test_a_closed_bezier_outline_comes_back_as_it_was():
    """An Area's outline (closed): the stretch from its last point round to its first is put back too."""
    ring = np.array([[0.0, 0.0, 0.0], [80.0, 0.0, 0.0], [80.0, 60.0, 0.0], [0.0, 60.0, 0.0]])
    hs = tuple(((-12.0 * (i % 2), -9.0, 0.0), (12.0 * (i % 2), 9.0, 0.0)) for i in range(4))
    hs = (((0.0, -14.0, 0.0), (20.0, -6.0, 0.0)), ((-20.0, -6.0, 0.0), (0.0, 0.0, 0.0)), None,
          ((0.0, 0.0, 0.0), (-8.0, -20.0, 0.0)))  # fmt: skip
    _parts, (coords, handles) = _through_qgis(ring, hs, closed=True)
    back, got, _kept = arcs.put_back(ring, hs, coords, handles, closed=True, fit=TOL)
    assert len(back) == 4 and np.allclose(back[:, :2], ring[:, :2], atol=1e-9)
    assert np.allclose(got[0][1], hs[0][1]) and np.allclose(got[1][0], hs[1][0])
    assert np.allclose(got[3][1], hs[3][1]) and np.allclose(got[0][0], hs[0][0])  # (round the end to the start)


def test_an_area_clearing_lower_in_the_list_does_not_take_a_solar_clearings_trees(flat):  # noqa: F811
    """Fen 261223, a picture: "When I have a hardscape clearing, and then turn it off, it appears that the trees
    cleared by the hardscape then become invisible to the sun clearing, and therefore arent cleared." A solar
    clearing is worked out against the clearings above it in the list only (0.105.17). An Area clearing below it
    still took its trees away first, so they were never the solar clearing's to cut: switched off, they stood in the
    sun's way. The tree in both is the solar clearing's own cut, whatever the lower one does."""
    import shapely
    from test_093_core import _site
    from test_grading import _session

    from ridge_core import clearing, phases, plants, states

    p = flat
    south, _north = _site(p)
    s = _session(p)
    pid = phases.phase_of_state(p, s.sid)
    sun = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Roof")
    s.kept_set_option("clearing", sun, "Kind", "solar")
    sx, sy, _z = states.position(p, south, states.BASE)
    paving = s.clearings.add_clearing(shapely.box(sx - 8, sy - 8, sx + 8, sy + 8), "Over paving")  # (below it)
    assert [it.name for it in s.kept_items("clearing")] == ["Roof", "Over paving"]
    s.core_refresh(recovery=False)
    key = f"plant:{south.GlobalId}"
    assert key in clearing.cuts(p.model.by_guid(sun))  # (the tree in the sun's way is the Roof's to cut)
    assert plants.status_in(p, south, pid) == "Remove"
    s.kept_set_option("clearing", paving, "SwitchedOn", False)
    s.core_refresh(recovery=False)
    assert plants.status_in(p, south, pid) == "Remove"  # (the paving's clearing off: still cut, for the sun)
    assert key in clearing.cuts(p.model.by_guid(sun)) and not clearing.stale(p.model.by_guid(sun))


def test_an_iterations_copy_of_a_clearing_carries_everything_it_is(flat):  # noqa: F811
    """Fen 261223, in an iteration: "when I moved a structure vertically, the proposed roof clearing area didnt
    follow, and I also cant move it up". A clearing changed in an iteration becomes a copy of itself there, and the
    copy was given a list of its settings that left out where it lies (on faces, on which building, at what
    height): there it lay on the ground, followed nothing and stood in its own building's shade. Every setting a
    clearing has is copied, and one added later can't be forgotten: the list is held to the declared ones."""
    import shapely
    from test_grading import _session

    from ridge_core import clearing, profile, states, structures

    declared = {q.name for ps in profile.PSETS if ps.name == clearing.PSET for q in ps.props}
    assert declared and declared - set(clearing.COPIED) - set(clearing.NOT_COPIED) == set()
    p = flat
    p.set_site_latlon(42.4, -72.6)
    s = _session(p)
    b = structures.new_building(p, "Shed")
    guid = s.clearings.add_clearing(shapely.box(0, 0, 5, 5), "Roof")
    s.kept_set_option("clearing", guid, "Kind", "solar")
    roof = [[(0, 0, 12), (30, 0, 12), (30, 20, 14), (0, 20, 14)]]
    s.clearings.use_faces(guid, roof, b.GlobalId)
    base = p.model.by_guid(guid)
    it = states.create_state(p, "Iteration 1", parent=s.sid)
    s.set_state(it)
    mine = clearing.own(p, base, it)
    assert mine.GlobalId != guid
    assert clearing.placed(mine) == "faces" and clearing.on_building(mine) == b.GlobalId
    assert clearing.plane_of(mine) == clearing.plane_of(base)
    faces, _ref = clearing.faces_of(mine)
    assert faces is not None and len(faces) == 1 and len(faces[0]) == 4
    assert clearing.asks(mine) == clearing.asks(base)  # (the same clearing: nothing to work out again for the copy)
