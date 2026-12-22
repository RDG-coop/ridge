"""Cross-sections as recipes, the Cross-sections list and retaining walls (0.34, Fen 261207)."""

import numpy as np
import pytest
import shapely
from test_grading import proj, z_at  # noqa: F401 (the fixture)
from test_sections_by_station import STRAIGHT, _design

from ridge_core import assemblies, carbon, grading, profiles, retaining, states, stations, xsections
from ridge_core.hostsession import HostSession
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler


@pytest.fixture
def s(proj):  # noqa: F811
    s = HostSession()
    s.project, s.sid = proj, states.BASE
    return s


def test_a_base_with_a_crown_and_a_cross_slope(proj):  # noqa: F811
    r = xsections.Recipe(base_width=10.0, crown_in=1.2, cross_slope=2.0, cross_down="right")
    c = xsections.compile_recipe(proj, r)
    # the crown: 0.1 ft over 5 ft, 2% down each way; the cross slope adds 2% down to the right
    assert c.left == (("EdgeOfBase", 5.0, pytest.approx(-2.0 + 2.0)),)
    assert c.right == (("EdgeOfBase", 5.0, pytest.approx(-2.0 - 2.0)),)
    assert xsections.compile_recipe(proj, xsections.Recipe(base_width=6.0)).left == ()  # flat: graded as before


def test_pieces_in_order_outward_on_their_sides(proj):  # noqa: F811
    r = xsections.default(proj)
    r.pieces = [xsections.new_piece("swale", proj), dict(xsections.new_piece("curb", proj), side="left"),
                dict(xsections.new_piece("shoulder", proj), side="right", at_next="taper")]  # fmt: skip
    c = xsections.compile_recipe(proj, r)
    assert [t for t, _w, _s in c.left] == ["EdgeOfBase", "Swale1In", "Swale1", "Swale1Out", "Curb1Face", "Curb1"]
    assert [t for t, _w, _s in c.right] == ["EdgeOfBase", "Swale1In", "Swale1", "Swale1Out", "Shoulder1"]
    _t, w, sl = c.left[1]
    assert w == pytest.approx(3.0) and sl == pytest.approx(-100 / 3)  # 1 ft deep at 1:3
    face = c.left[4]
    assert face[1] * face[2] / 100 == pytest.approx(0.5)  # a 6 in curb face
    assert ("left", "Swale1") in c.stops and ("right", "Shoulder1") not in c.stops  # Stop is the default


def test_a_cross_section_from_before_0_34_reads_as_a_recipe(proj):  # noqa: F811
    old = profiles.Profile("Old crown", 6.0, 2.0, 4.0, left=(("EdgeOfPath", 3.0, -2.0), ("Verge", 2.0, -5.0)))
    profiles.save(proj, old)
    r = xsections.recipe(proj, profiles.get(proj, "Old crown"))
    assert r.base_width == 6.0 and r.crown_in == pytest.approx(0.72) and (r.cut_run, r.fill_run) == (2.0, 4.0)
    assert [(p["kind"], p["side"], p["shoulder_width"], p["shoulder_slope"]) for p in r.pieces] == [
        ("shoulder", "both", 2.0, -5.0)]  # fmt: skip
    got = profiles.get(proj, "Old crown")  # the same shape, its points named as the list names them
    assert [(w, sl) for _t, w, sl in got.left] == [(3.0, -2.0), (2.0, -5.0)]
    lopsided = profiles.Profile("Lopsided", 6.0, left=(("A", 2.0, 0.0),), right=(("A", 4.0, 0.0),))
    assert xsections.recipe(proj, lopsided).points is not None  # kept as its points


def test_the_list_copies_renames_and_deletes(s, proj):  # noqa: F811
    names = [i.name for i in s.xsections.xsection_items()]
    assert set(names) >= {p.name for p in profiles.PRESETS}
    a = s.xsections.add_xsection("Crown 6', 2%")
    assert a == "Crown 6', 2% copy" and a in profiles.names(proj)
    el = grading.add_linear(proj, STRAIGHT, profile=profiles.get(proj, a))
    el, key = stations.add(proj, el, states.BASE, station=100.0, section=a)
    assert s.xsections.xsection_users(a) == 1
    assert next(i for i in s.xsections.xsection_items() if i.id == a).info == "1"  # "Used by"
    b = s.xsections.set_xsection_option(a, "name", "Main path")
    assert b == "Main path" and grading.params(el)["Profile"] == "Main path"
    assert stations.records(el)[key]["section"] == "Main path"  # its station follows the new name
    s.xsections.set_xsection_option(b, "slopes_as", "percent")
    s.xsections.set_xsection_option(b, "cut_pct", 50.0)
    assert profiles.get(proj, b).cut_run == pytest.approx(2.0)
    assert s.xsections.remove_xsection(b) == 1
    assert b not in profiles.names(proj) and grading.params(el)["Profile"] != b
    assert "section" not in stations.records(el)[key]
    with pytest.raises(ValueError, match="preset"):
        s.xsections.remove_xsection("Crown 6', 2%")


def test_pieces_added_moved_and_set(s, proj):  # noqa: F811
    a = s.xsections.add_xsection()
    assert s.xsections.add_xsection_piece(a, "swale") == 0
    assert s.xsections.add_xsection_piece(a, "wall") == 1
    assert [i.name for i in s.xsections.xsection_piece_items(a)] == ["Swale", "Retaining wall"]
    assert s.xsections.move_xsection_piece(a, 1, -1) == 0
    assert [i.name for i in s.xsections.xsection_piece_items(a)] == ["Retaining wall", "Swale"]
    s.xsections.set_xsection_piece_option(a, 0, "height", 4.0)
    s.xsections.set_xsection_piece_option(a, 0, "side", "left")
    keys = [f.key for f, _v in s.xsections.xsection_piece_options(a, 0).fields]
    assert "height" in keys and "depth" not in keys  # only the wall's own settings
    assert [t for t, _w, _sl in profiles.get(proj, a).right] == ["EdgeOfBase", "Swale1In", "Swale1", "Swale1Out"]
    s.xsections.remove_xsection_piece(a, 0)
    assert [i.name for i in s.xsections.xsection_piece_items(a)] == ["Swale"]


def _two(proj, at_next):  # noqa: F811
    """An Alignment with a 2 ft shoulder each side from its start, and none from station 100."""
    r = xsections.default(proj)
    r.pieces = [dict(xsections.new_piece("shoulder", proj), at_next=at_next)]
    profiles.save(proj, xsections.profile_of(proj, "With", r))
    profiles.save(proj, xsections.profile_of(proj, "Without", xsections.default(proj)))
    el = grading.add_linear(proj, STRAIGHT, profile=profiles.get(proj, "With"))
    el, _k = stations.add(proj, el, states.BASE, station=100.0, section="Without")
    return _design(proj, el)[0]


def test_a_piece_stops_or_tapers_at_the_next_station(proj):  # noqa: F811
    stop = _two(proj, "stop").sections.half_widths([50.0, 99.0, 101.0])[0]
    assert stop == pytest.approx([5.0, 5.0, 3.0])  # held whole, gone at the station
    taper = _two(proj, "taper").sections.half_widths([50.0])[0]
    assert taper == pytest.approx(3.0 + 2.0 * 0.5)  # half way: half as wide (only the shoulder shrinks)


def _walled(proj, where, height=3.0, z=5.0):  # noqa: F811
    r = xsections.default(proj)
    r.pieces = [dict(xsections.new_piece("wall", proj), where=where, height=height, side="left"),
                dict(xsections.new_piece("shoulder", proj), side="left", shoulder_slope=0.0)]  # fmt: skip
    profiles.save(proj, xsections.profile_of(proj, f"Wall {where}", r))
    line = STRAIGHT.copy()
    line[:, 2] = z
    return grading.add_linear(proj, line, profile=profiles.get(proj, f"Wall {where}"))


def test_a_wall_in_cut_and_fill_holds_the_fill_and_the_cut_starts_at_its_top(proj):  # noqa: F811
    """Fen 261210 (14:18, the profile preview): "Cut and fill" drew the same as "Cut only". Wanted: the wall at the
    fill side, its top at the base; the cut slope from the wall's top (the base's edge), the fill slope from its foot
    (the wall drops the fill). Graded: where the ground beyond is lower the wall steps down by its height; where it
    is higher there is no step, and the cut slope starts at the base's level."""
    g = float(z_at(proj, [[0.0, 10.0]])[0])
    cut = _design(proj, _walled(proj, "both", z=g - 6.0))[0]  # the line well below the ground: cut
    fill = _design(proj, _walled(proj, "both", z=g + 6.0))[0]  # well above: fill
    t = 0.67
    for d, drop in ((cut, 0.0), (fill, -3.0)):
        zl = float(d.base_z(np.array([[0.0, 0.0]]))[0])
        beyond = float(d.base_z(np.array([[0.0, 3.0 + t + 0.5]]))[0])
        assert beyond - zl == pytest.approx(drop, abs=0.05)
    only = _design(proj, _walled(proj, "cut", z=g - 6.0))[0]  # Cut only: still steps up, holding the cut
    zl = float(only.base_z(np.array([[0.0, 0.0]]))[0])
    assert float(only.base_z(np.array([[0.0, 3.0 + t + 0.5]]))[0]) - zl == pytest.approx(3.0, abs=0.05)


def test_the_profile_preview_draws_cut_and_fill_as_fen_asked(proj):  # noqa: F811
    """Fen 261210: in the preview, Cut and fill differs from Cut only: the wall on the fill side (down from the base),
    the cut slope from its top, the fill slope from its foot."""
    from ridge_core import xsection_picture as xp

    r = xsections.default(proj)
    r.pieces = [dict(xsections.new_piece("wall", proj), side="right", where="both", height=3.0, thickness=2.0,
                     cap=0.0, batter=0.0)]  # fmt: skip
    pic = xp.picture(proj, r)
    [wall] = [ln for k, ln in pic.lines if k == "wall"]
    assert (min(q[1] for q in wall), max(q[1] for q in wall)) == pytest.approx((-3.0, 0.0))
    cut = [ln for k, ln in pic.lines if k == "cut" and ln[0][0] > 0]
    fill = [ln for k, ln in pic.lines if k == "fill" and ln[0][0] > 0]
    assert cut[0][0] == pytest.approx((5.0, 0.0)) and cut[0][1][1] > 0.0  # the cut from the wall's top
    assert fill[0][0] == pytest.approx((5.0, -3.0)) and fill[0][1][1] < -3.0  # the fill from its foot
    r.pieces[0]["where"] = "cut"
    pic = xp.picture(proj, r)
    [wall] = [ln for k, ln in pic.lines if k == "wall"]
    assert (min(q[1] for q in wall), max(q[1] for q in wall)) == pytest.approx((0.0, 3.0))  # Cut only: up


def test_retaining_walls_are_ifcwalls_with_their_assembly_volume_and_carbon(proj):  # noqa: F811
    t = assemblies.create(proj, assemblies.WALL, "Concrete wall 8 in", [("Concrete", 8.0)])
    el = _walled(proj, "cut", height=3.0, z=float(z_at(proj, [[0.0, 10.0]])[0]) - 6.0)
    r = xsections.recipe(proj, profiles.get(proj, "Wall cut"))
    r.pieces[0]["assembly"] = t.Name
    r.pieces[0]["cap"] = 0.5
    profiles.save(proj, xsections.profile_of(proj, "Wall cut", r))
    refresh(proj)
    [w] = retaining.elements(proj)
    assert w.is_a("IfcWall") and assemblies.of(w) == t
    [solid] = retaining.walls(proj, el, states.BASE)
    assert solid.height == pytest.approx(3.5, abs=0.1)  # the step plus its cap
    assert solid.volume == pytest.approx(180 * 0.67 * 3.5, rel=0.05)
    gid = w.GlobalId
    refresh(proj)
    assert [x.GlobalId for x in retaining.elements(proj)] == [gid]  # the same wall: the same id (it merges)
    tk = carbon.of_project(proj, states.BASE)
    assert tk.volumes.get("Concrete", 0.0) == pytest.approx(solid.volume, rel=0.02)
    r.pieces.pop(0)
    profiles.save(proj, xsections.profile_of(proj, "Wall cut", r))
    refresh(proj)
    assert retaining.elements(proj) == []  # a wall taken out of the cross-section: gone at Refresh


def test_the_profile_preview_draws_a_cross_section_true_to_scale_on_a_grid(s, proj):  # noqa: F811
    """Fen 261207: "a 2D picture of the selected cross-section on a grid" (the "profile preview", under
    Pieces); 261208: QGIS in the panel, Blender a picture, small or large. One drawing for both apps."""
    from ridge_core import xsection_picture as xp

    r = xsections.default(proj)  # a 6 ft base
    r.pieces = [xsections.new_piece("swale", proj), dict(xsections.new_piece("curb", proj), side="right")]
    pic = xp.picture(proj, r)
    kinds = [k for k, _ln in pic.lines]
    assert kinds.count("base") == 2 and kinds.count("swale") == 2 and kinds.count("curb") == 1
    assert kinds.count("cut") == 2 and kinds.count("fill") == 2 and kinds.count("centre") == 1
    # true to scale: 3 ft of base, then the swale 3 + 2 + 3 ft across and 1 ft deep, each side; the curb beyond
    left = next(ln for k, ln in pic.lines if k == "swale" and ln[-1][0] < 0)
    assert [q[0] for q in left] == pytest.approx([-3.0, -6.0, -8.0, -11.0])
    assert [q[1] for q in left] == pytest.approx([0.0, -1.0, -1.0, 0.0])
    curb = next(ln for k, ln in pic.lines if k == "curb")
    assert curb[-1][0] == pytest.approx(11.5) and curb[-1][1] == pytest.approx(0.5)
    assert pic.width == pytest.approx(22.5) and (pic.low, pic.high) == pytest.approx((-1.0, 0.5))
    # the slopes beyond: up 1 in 3 in cut, down 1 in 3 in fill
    cut = next(ln for k, ln in pic.lines if k == "cut" and ln[-1][0] < 0)
    assert cut[1][0] - cut[0][0] == pytest.approx(-3.0) and cut[1][1] - cut[0][1] == pytest.approx(1.0)
    assert pic.grid == 1.0 and "Grid 1 ft" in xp.caption(pic) and "22.5 ft across" in xp.caption(pic)
    assert len(xp.caption_lines(pic)) == 3 and all(len(t) < 48 for t in xp.caption_lines(pic))  # (none cut off)

    img = xp.raster(pic, 256)
    assert img.shape == (256, 256, 4) and img.dtype == np.uint8 and (img[:, :, 3] == 255).all()
    rgb = img[:, :, :3].reshape(-1, 3)

    def painted(colour):
        return int((rgb == np.array(colour, np.uint8)).all(axis=1).sum())

    assert painted(xp.COLOURS["swale"]) > 100 and painted(xp.COLOURS["base"]) > 50 and painted(xp.COLOURS["curb"]) > 5
    assert painted(xp.GRID) > 1000 and painted(xp.BACKGROUND) > painted(xp.GRID)
    # squares, not stretched: a grid square is as many pixels wide as it is tall
    scale, _l, _b = xp._frame(pic, 256)
    cols = np.nonzero((img[5, :, :3] != np.array(xp.BACKGROUND, np.uint8)).any(axis=1))[0]
    rows = np.nonzero((img[:, 5, :3] != np.array(xp.BACKGROUND, np.uint8)).any(axis=1))[0]
    assert np.median(np.diff(cols)) == pytest.approx(scale, abs=1.0)
    assert np.median(np.diff(rows)) == pytest.approx(scale, abs=1.0)
    # by name, through the session (a preset, and one that isn't there)
    name = xsections_name = "Swale 2' bottom, 1' deep, 1:3"
    del xsections_name
    assert s.xsections.xsection_picture(name).width > 2.0
    with pytest.raises(KeyError):
        s.xsections.xsection_picture("No such cross-section")
    # a very wide one: bigger squares, said in the caption
    wide = xp.picture(proj, xsections.Recipe(base_width=400.0))
    assert wide.grid > 1.0 and f"Grid {wide.grid:g} ft" in xp.caption(wide)


def test_a_retaining_wall_turns_a_corner_without_crossing_itself(proj):  # noqa: F811
    """Fen 261208: "this issue with the overlapping rails is definitely coming to a head ... the retaining wall
    gets crossed at the corners, an obvious issue". A wall's faces were set out square to each stretch of the
    Alignment, so inside a bend they ran through each other and outside it they left a notch. Inside: the faces
    meet at one corner. Outside: they follow the bend round at their distance, as the graded ground does."""
    import shapely

    g = float(z_at(proj, [[0.0, 10.0]])[0])
    for side, name in (("left", "inside"), ("right", "outside")):
        r = xsections.default(proj)
        r.pieces = [dict(xsections.new_piece("wall", proj), where="cut", height=3.0, thickness=2.0, side=side)]
        profiles.save(proj, xsections.profile_of(proj, f"Corner {name}", r))  # (in cut: 0.45, Cut only holds it)
        bend = np.array([[-40.0, 0.0, g - 6.0], [0.0, 0.0, g - 6.0], [0.0, 40.0, g - 6.0]])  # a square left turn
        el = grading.add_linear(proj, bend, profile=profiles.get(proj, f"Corner {name}"))
        [w] = retaining.walls(proj, el, states.BASE)
        n = len(w.verts) // 4
        inner, outer = w.verts[:n, :2], w.verts[n : 2 * n, :2]
        ring = shapely.LinearRing(np.vstack([inner, outer[::-1]]))
        assert ring.is_simple and ring.is_valid, f"the wall crosses itself {name} the bend"
        centre = shapely.LineString(bend[:, :2])
        for face, off in ((inner, 3.0), (outer, 5.0)):
            d = shapely.distance(centre, shapely.points(face))
            assert d.min() > off - 0.02, (name, off, d.min())  # (nothing left inside a fold)
            if name == "outside":
                # 0.41 (Fen 261209: "If no fillet is select anywhere the outside corners should be totally
                # sharp"): one corner point, at the mitre's distance; nothing beyond it (no spike)
                assert d.max() == pytest.approx(off * 2**0.5, abs=0.02)
                assert (d > off + 0.02).sum() == 1
            else:
                assert (
                    shapely.LineString(face).distance(shapely.Point(-off, off)) < 0.02
                )  # one corner, where they meet
        # its plan is the two stretches' worth, no more: 2 ft thick
        mid = shapely.LineString((inner + outer) / 2.0).length
        assert w.outline.area == pytest.approx(2.0 * mid, rel=0.03)
        assert w.thickness == pytest.approx(2.0, abs=0.01)


def test_a_retaining_walls_batter_leans_its_exposed_face_back(proj):  # noqa: F811
    """Fen 261208: "Well also want to add a setting for batter angle by %": the face you see leans back into
    the ground it holds, by this percent of its height; its back and its foot stay."""
    g = float(z_at(proj, [[0.0, 10.0]])[0])
    el = _walled(proj, "cut", height=3.0, z=g - 6.0)
    r = xsections.recipe(proj, profiles.get(proj, "Wall cut"))
    r.pieces[0].update(thickness=2.0, cap=0.0, batter=10.0)
    profiles.save(proj, xsections.profile_of(proj, "Wall cut", r))
    [w] = retaining.walls(proj, el, states.BASE)
    n = len(w.verts) // 4
    top_in, top_out, bot_in, bot_out = (w.verts[k * n : (k + 1) * n] for k in range(4))
    # in cut the ground is lower on the Linear's side: that face (the inner one) shows, and leans back 0.3 ft
    lean = np.hypot(*(top_in[:, :2] - bot_in[:, :2]).T)
    assert lean == pytest.approx(0.3, abs=0.02)
    assert np.hypot(*(top_out[:, :2] - bot_out[:, :2]).T).max() < 1e-6  # (its back: upright)
    upright = 180 * 2.0 * 3.0
    assert w.volume == pytest.approx(upright - 180 * 0.5 * 0.3 * 3.0, rel=0.03)
    assert xsections.new_piece("wall", proj)["batter"] == 0.0


def test_the_profile_preview_shows_a_retaining_wall_as_a_wall(proj):  # noqa: F811
    """Fen 261208: "I added a retaining wall, and yet it appears to be terrain at an angle ... Can you show the
    retaining wall in these profiles?" The preview drew the graded step (the ground rising across the wall's
    thickness). It draws the wall: its thickness, from its foot to its top with the cap, its face leaning by
    its batter, and the ground meeting it on each side."""
    from ridge_core import xsection_picture as xp

    r = xsections.default(proj)
    r.pieces = [  # (0.45: Cut only steps up; Cut and fill holds the fill)
        dict(
            xsections.new_piece("wall", proj),
            side="right",
            height=3.0,
            thickness=2.0,
            cap=1.0,
            batter=10.0,
            where="cut",
        )
    ]
    pic = xp.picture(proj, r)
    [wall] = [ln for k, ln in pic.lines if k == "wall"]
    xs, zs = [q[0] for q in wall], [q[1] for q in wall]
    assert wall[0] == wall[-1] and len(wall) == 5  # a closed outline
    assert (min(xs), max(xs)) == pytest.approx((3.0, 5.0)) and (min(zs), max(zs)) == pytest.approx((0.0, 4.0))
    # the exposed face (toward the base, where the ground is lower) leans back 0.4 ft over its 4 ft
    assert sorted(q[0] for q in wall[:-1] if q[1] == pytest.approx(4.0)) == pytest.approx([3.4, 5.0])
    assert not [ln for k, ln in pic.lines if k == "base" and any(0.0 < q[1] < 3.0 and q[0] > 3.01 for q in ln)]
    assert pic.high == pytest.approx(4.0) and pic.width == pytest.approx(8.0)
    assert len(pic.fills) == 1 and pic.fills[0][0] == "wall"
    img = xp.raster(pic, 256)
    rgb = img[:, :, :3].reshape(-1, 3)
    assert int((rgb == np.array(xp.FILLS["wall"], np.uint8)).all(axis=1).sum()) > 200  # (filled: a solid)
    # in fill the wall holds the base up: the ground drops beyond it, and the face on that side shows
    r.pieces[0].update(where="fill", batter=0.0, cap=0.0)
    [wall] = [ln for k, ln in xp.picture(proj, r).lines if k == "wall"]
    assert (min(q[1] for q in wall), max(q[1] for q in wall)) == pytest.approx((-3.0, 0.0))


def test_a_piece_tapers_over_a_set_distance_not_all_the_way(proj):  # noqa: F811
    """Fen 261208: "if there's a retaining wall, the retaining wall either stops directly at a station or
    vertex or smooths all the way to the next one. If there was an option to give it a X distance buffer,
    say 20 feet on one side or the other side ... the tapering down could happen earlier than all the way to
    the next vertex or hard stop." A tapering piece can taper over a distance: ending at the next station
    (full until then), or starting at its own station (gone after that distance). A wall tapers in height,
    its thickness kept."""
    g = float(z_at(proj, [[0.0, 10.0]])[0])
    wall = dict(
        xsections.new_piece("wall", proj),
        where="cut",
        height=4.0,
        thickness=1.0,
        cap=0.0,
        side="left",
        at_next="taper",
        taper_over=20.0,
        taper_at="end",
    )
    r = xsections.default(proj)
    r.pieces = [wall]
    profiles.save(proj, xsections.profile_of(proj, "Walled", r))
    profiles.save(proj, xsections.profile_of(proj, "Plain", xsections.default(proj)))
    line = STRAIGHT.copy()
    line[:, 2] = g - 8.0
    el = grading.add_linear(proj, line, profile=profiles.get(proj, "Walled"))
    el, _k = stations.add(proj, el, states.BASE, kind="number", station=100.0, section="Plain")
    design, _ground = _design(proj, el)
    secs = design.sections

    def step_at(d):
        """The ground's step across the wall (its height) and the wall's thickness at a distance along."""
        ws, ss, masks = secs._points(np.array([d]), "left")
        tags = secs._tags("left")
        for w, s, m, tg in zip(ws, ss, masks, tags):
            if m.any():
                j = tg.index("Retainingwall1")
                return float(w[0, j] * s[0, j] / 100.0), float(w[0, j])
        raise AssertionError("no span")

    assert step_at(10.0) == pytest.approx((4.0, 1.0))
    assert step_at(79.0) == pytest.approx((4.0, 1.0))  # full until 20 ft before the station
    assert step_at(90.0) == pytest.approx((2.0, 1.0))  # half way down, its thickness kept
    assert step_at(99.0)[0] == pytest.approx(0.2, abs=0.01)
    assert step_at(120.0)[0] == pytest.approx(0.0)
    # the wall built is that shape: full height for 80 ft, down to nothing over the last 20
    [w] = retaining.walls(proj, el, states.BASE)
    assert w.length == pytest.approx(100.0, abs=1.5)
    assert w.volume == pytest.approx(80 * 4.0 * 1.0 + 20 * 2.0 * 1.0, rel=0.06)

    # starting at its own station instead: gone 20 ft along, nothing after
    wall["taper_at"] = "start"
    r.pieces = [wall]
    profiles.save(proj, xsections.profile_of(proj, "Walled", r))
    design, _ground = _design(proj, el)
    secs = design.sections
    assert step_at(0.0)[0] == pytest.approx(4.0) and step_at(10.0)[0] == pytest.approx(2.0)
    assert step_at(21.0)[0] == pytest.approx(0.0) and step_at(60.0)[0] == pytest.approx(0.0)

    # no distance: all the way to the next station, as before (a wall's height; its thickness kept)
    wall["taper_over"] = 0.0
    r.pieces = [wall]
    profiles.save(proj, xsections.profile_of(proj, "Walled", r))
    design, _ground = _design(proj, el)
    secs = design.sections
    assert step_at(50.0) == pytest.approx((2.0, 1.0))
    # a swale tapering over a distance narrows and shallows together, as a taper always has
    sw = dict(xsections.new_piece("swale", proj), side="right", at_next="taper", taper_over=10.0, taper_at="end")
    r.pieces = [wall, sw]
    profiles.save(proj, xsections.profile_of(proj, "Walled", r))
    design, _ground = _design(proj, el)
    ws, _ss, masks = design.sections._points(np.array([50.0, 95.0, 100.0]), "right")
    tags = design.sections._tags("right")[0]
    j = tags.index("Swale1")
    assert ws[0][:, j] == pytest.approx([2.0, 1.0, 0.0])
    # the distance counts in what is regraded for
    from ridge_core import kinds

    sig = kinds.operation(el).signature(proj, el, states.BASE)
    sw["taper_over"] = 12.0
    r.pieces = [wall, sw]
    profiles.save(proj, xsections.profile_of(proj, "Walled", r))
    assert kinds.operation(el).signature(proj, el, states.BASE) != sig


def test_fillets_and_tapers_set_from_the_panels(s, proj):  # noqa: F811
    """Fen 261208: the fillet "can be under the vertex and station settings"; a piece's taper "X distance
    buffer ... on one side or the other". Both apps set them through the session, by the panel's fields."""
    from ridge_core import panel

    zig = np.array([[0, 0, 5.0], [40, 0, 5.0], [40, 40, 5.0], [80, 40, 5.0], [80, 80, 5.0]])
    el = grading.add_linear(proj, zig, profile=profiles.preset("Crown 6', 2%"), Fillet=4.0)
    g = el.GlobalId
    # a vertex: as the line's until it is given its own (starting from what it has), then typed
    v = dict((f.key, x) for f, x in panel.vertex_options(proj, el, "2", s.sid).fields)
    assert v["v_fillet_by"] == "" and "v_fillet" not in v
    g = s.alignments.set_vertex_value(g, "2", "v_fillet_by", "own")
    el = proj.model.by_guid(g)
    assert stations.vertex_fillet(el, 2) == 4.0
    g = s.alignments.set_vertex_value(g, "2", "v_fillet", 9.0)
    el = proj.model.by_guid(g)
    v = dict((f.key, x) for f, x in panel.vertex_options(proj, el, "2", s.sid).fields)
    assert v["v_fillet_by"] == "own" and v["v_fillet"] == 9.0
    assert stations.corner_radii(el)[:3] == (None, 9.0, None)
    with pytest.raises(ValueError, match="below 0"):
        s.alignments.set_vertex_value(g, "2", "v_fillet", -1.0)
    g = s.alignments.set_vertex_value(g, "2", "v_fillet_by", "")
    el = proj.model.by_guid(g)
    assert stations.vertex_fillet(el, 2) is None and stations.corner_radii(el) == ()
    ends = panel.vertex_options(proj, el, "1", s.sid)
    assert "v_fillet_by" in ends.disabled  # (an open line's end is no corner)

    # a station: no change, or from here on
    g = s.alignments.add_station(g, {"kind": "vertex", "vertex": "3"})
    el = proj.model.by_guid(g)
    key = s.station_pick
    d = dict((f.key, x) for f, x in panel.station_dialog(proj, el, key, profile=True, sid=s.sid))
    assert d["st_fillet_by"] == "" and "fillet" not in stations.records(el)[key]
    g = s.alignments.set_station_value(g, key, "st_fillet_by", "from")
    g = s.alignments.set_station_value(g, key, "st_fillet", 12.0)
    el = proj.model.by_guid(g)
    assert stations.records(el)[key]["fillet"] == 12.0
    assert stations.corner_radii(el) == (None, None, 12.0, 12.0, 12.0)
    g = s.alignments.set_station_value(g, key, "name", "Bend")  # another field changed: the fillet stays
    assert stations.records(proj.model.by_guid(g))[key]["fillet"] == 12.0
    g = s.alignments.set_station_value(g, key, "st_fillet_by", "")
    assert "fillet" not in stations.records(proj.model.by_guid(g))[key]

    # a piece: how far it tapers over, and from which end; shown only when it tapers
    a = s.xsections.add_xsection()
    s.xsections.add_xsection_piece(a, "wall")
    keys = [f.key for f, _v in s.xsections.xsection_piece_options(a, 0).fields]
    assert "taper_over" not in keys
    s.xsections.set_xsection_piece_option(a, 0, "at_next", "taper")
    opts = dict((f.key, x) for f, x in s.xsections.xsection_piece_options(a, 0).fields)
    assert opts["taper_over"] == 0.0 and opts["taper_at"] == "end"
    s.xsections.set_xsection_piece_option(a, 0, "taper_over", 20.0)
    s.xsections.set_xsection_piece_option(a, 0, "taper_at", "start")
    assert profiles.get(proj, a).tapers and profiles.get(proj, a).tapers[0][2:] == (20.0, "start")
    assert "tapers over 20" in s.xsections.xsection_piece_items(a)[0].note
    with pytest.raises(ValueError, match="below 0"):
        s.xsections.set_xsection_piece_option(a, 0, "taper_over", -5.0)


def test_retaining_walls_are_rows_of_the_hardscape_list(s, proj):  # noqa: F811
    """Fen 261208: "the retaining walls under hardscape with your first recommended option": each wall its own
    row, named by its Linear; its height, thickness, cap and batter edited there and stored on its
    cross-section's piece; its assembly, volume and carbon; never renamed or removed from there."""
    from ridge_core import hardscape, panel

    t = assemblies.create(proj, assemblies.WALL, "Concrete wall 8 in", [("Concrete", 8.0)])
    el = _walled(proj, "cut", height=3.0, z=float(z_at(proj, [[0.0, 10.0]])[0]) - 6.0)
    paving = hardscape.add(proj, "Linear", "Path", grading.tag_of(el), None, states.BASE)
    items = s.hardscape.hardscape_items()
    assert [(i.kind, i.name) for i in items] == [
        ("Linear", "Path"),
        ("Wall", f"{grading.tag_of(el)} Retaining wall 1 (left)"),
    ]
    wall = items[1]
    assert s.hardscape.wall_row(paving.GlobalId) is None and s.hardscape.wall_row(wall.id).section == "Wall cut"
    v = s.hardscape.hardscape_options(wall.id)
    vals = {f.key: x for f, x in v.fields}
    assert (
        list(vals) == ["height", "thickness", "cap", "batter", "embedment", "where", "assembly"]
        and vals["height"] == 3.0
    )
    assert all(not f.depends for f, _x in v.fields)
    said = " ".join(v.lines)
    assert "“Wall cut”" in said and "only this Alignment" in said and "yd³" in said and "CO2e" in said
    # changed here: its cross-section's piece changes (and so every Linear using it)
    assert s.hardscape.set_hardscape_option(wall.id, "height", 4.0) == wall.id
    s.hardscape.set_hardscape_option(wall.id, "batter", 8.0)
    s.hardscape.set_hardscape_option(wall.id, "assembly", t.Name)
    piece = xsections.recipe(proj, profiles.get(proj, "Wall cut")).pieces[0]
    assert (piece["height"], piece["batter"], piece["assembly"]) == (4.0, 8.0, t.Name)
    assert s.assemblies.assembly_of_selected(wall.id) == t.GlobalId
    [solid] = retaining.walls(proj, el, states.BASE)
    assert solid.height == pytest.approx(4.0 + piece["cap"], abs=0.1)
    other = grading.add_linear(proj, STRAIGHT + (0.0, 300.0, 0.0), profile=profiles.get(proj, "Wall cut"))
    assert "all 2 that use it" in " ".join(s.hardscape.hardscape_options(wall.id).lines)
    assert len([i for i in s.hardscape.hardscape_items() if i.kind == "Wall"]) == 2
    assert other is not None
    # the row's id is the wall's own in the IFC and in the HUD's table (its Selected column)
    refresh(proj)
    assert wall.id in [w.GlobalId for w in retaining.elements(proj)]
    assert wall.id in [g for _a, g, _t in carbon.by_assembly(proj, states.BASE)]
    assert s.hardscape.hardscape_options(wall.id) is not None  # (still its options once the IfcWall is written)
    # named by its Linear; taken out only where it is made
    assert s.hardscape.rename_hardscape(wall.id, "My wall") is False
    with pytest.raises(ValueError, match="Cross-sections"):
        s.hardscape.remove_hardscape(wall.id)
    with pytest.raises(ValueError, match="isn't a retaining wall's setting"):
        s.hardscape.set_hardscape_option(wall.id, "side", "right")
    assert len([i for i in s.hardscape.hardscape_items() if i.kind == "Wall"]) == 2


@pytest.mark.parametrize("angle,fillet", [(90, 0.0), (45, 0.0), (25, 0.0), (45, 3.0), (25, 6.0)])
def test_a_cross_sections_lines_never_cross_at_a_sharp_corner(proj, angle, fillet):  # noqa: F811
    """Fen 261208/261209: "where at a sharp corner, the retaining walls overlap and create bad geometry? Of
    course not just for retaining walls, any aspect of the cross section. This is an important issue". At a
    corner sharper than a piece's offset, every line of the cross-section (swale, wall, shoulder, curb) is the
    true offset of the Alignment: round the outside of the corner (it was a straight chord, up to 27 ft long),
    meeting in one corner point inside (it cut the corner, and two lines crossed); none crosses itself or
    another, and the walls' outlines neither."""
    g = float(z_at(proj, [[0.0, 10.0]])[0])
    r = xsections.default(proj)
    r.pieces = [dict(xsections.new_piece(kind, proj), side="both") for kind in ("swale", "wall", "shoulder", "curb")]
    r.pieces[1]["where"] = "cut"
    profiles.save(proj, xsections.profile_of(proj, "Full", r))
    a = np.radians(angle)
    z = g - 6.0
    pts = np.array([[0.0, 300.0, z], [80.0, 300.0, z], [80.0 - 80 * np.cos(a), 300.0 + 80 * np.sin(a), z]])
    el = grading.add_linear(proj, pts, profile=profiles.get(proj, "Full"), Fillet=fillet)
    design = grading.Design(proj, el, GradeSampler(proj, states.BASE).sample)
    lines = design.section_lines(1.0)
    assert len(lines) == 14
    centre = shapely.LineString(design.arm.points[:, :2])
    geoms = {k: shapely.LineString(v[:, :2]) for k, v in lines.items()}
    for name, ln in geoms.items():
        assert ln.is_simple, f"{name} crosses itself"
        pts2 = shapely.points(np.asarray(ln.coords))
        off = float(np.median(shapely.distance(centre, pts2)))
        assert float(shapely.distance(centre, pts2).min()) > off - 0.05, f"{name} cuts inside its offset"
        # the true offset of the Linear at that distance: the same length (no chord, no cut corner)
        outside = "(right)" in name  # (the Alignment turns left: its right is the outside of the corner)
        if outside and (fillet or angle >= 45):
            # Fen 261209, on the first picture: "If no fillet is select anywhere the outside corners should be
            # totally sharp": the two stretches carried on to one corner point (never a chord across, never
            # an arc); only a fillet rounds, and then every line goes round with it
            true = centre.offset_curve(-off, join_style="round" if fillet else "mitre", mitre_limit=10.0)
            assert ln.length == pytest.approx(true.length, rel=0.02 if fillet else 0.002), name
            c = np.asarray(ln.coords)
            v = np.diff(c, axis=0)
            v = v[np.hypot(*v.T) > 1e-6]
            bend = np.degrees(
                np.abs(np.arctan2(v[:-1, 0] * v[1:, 1] - v[:-1, 1] * v[1:, 0], (v[:-1] * v[1:]).sum(axis=1)))
            )
            if not fillet:
                assert bend.max() == pytest.approx(180.0 - angle, abs=0.5), f"{name} is not one sharp corner"
                assert (bend > 1.0).sum() == 1
        # the ground along a line is the piece's own height all the way round the corner (the Alignment is
        # level here): a corner point of the line is on the surface as graded, not beside it
        if fillet or angle >= 45:
            assert float(np.ptp(lines[name][:, 2])) < 0.02, f"{name} changes height at the corner"
    names = sorted(geoms)
    for i, k1 in enumerate(names):
        for k2 in names[i + 1 :]:
            assert not geoms[k1].crosses(geoms[k2]), f"{k1} crosses {k2}"
    walls = retaining.walls(proj, el, states.BASE)
    assert len(walls) == 2 and all(w.outline.is_valid for w in walls)
    assert walls[0].outline.intersection(walls[1].outline).area < 0.01
    for w in walls:  # a wall stands at its own line: nothing of it nearer the Linear (it shot past the corner)
        ring = shapely.points(np.asarray(w.outline.exterior.coords))
        face = float(np.percentile(shapely.distance(centre, ring), 20))  # (its face nearer the Linear)
        assert w.outline.intersection(centre.buffer(face - 0.3)).area < 0.5, f"{w.name} runs on past its corner"


def test_a_walled_alignment_grades_its_tiles_exactly(proj, caplog):  # noqa: F811
    """0.41 (found building the DXF export): a cross-section with lines inside its base (a wall's, a crown's)
    failed in every tile ("only integers, slices ... are valid indices", rails.py) and was graded the rougher
    way: a name used twice in the exact grading. Said in the log only, so nobody saw it."""
    _walled(proj, "cut", height=3.0, z=float(z_at(proj, [[0.0, 10.0]])[0]) - 6.0)
    refresh(proj)
    assert "While grading exact tile" not in caplog.text


def test_a_cut_and_fill_wall_is_built_only_where_it_holds_fill(proj):  # noqa: F811
    """0.45 (Fen 261210): a Cut and fill wall stands where the ground beyond it is lower; where it is higher there is
    nothing to hold (the cut slope starts at the base's edge), so no wall is built there."""
    g = float(z_at(proj, [[0.0, 10.0]])[0])
    in_cut = retaining.walls(proj, _walled(proj, "both", z=g - 6.0), states.BASE)  # mostly in cut
    in_fill = retaining.walls(proj, _walled(proj, "both", z=g + 6.0), states.BASE)  # in fill
    only_cut = retaining.walls(proj, _walled(proj, "cut", z=g - 6.0), states.BASE)  # Cut only: the whole length
    total = lambda ws: sum(w.length for w in ws)  # noqa: E731
    assert total(in_fill) == pytest.approx(total(only_cut), rel=0.05)
    assert total(in_cut) < 0.5 * total(in_fill)  # only the stretch where the ground falls away
    assert all(w.height == pytest.approx(3.0 + 0.5, abs=0.15) for w in in_fill)  # its height and cap


def test_a_cross_sections_wall_embedment_level_bottom_and_footing(proj):  # noqa: F811
    """0.59.0 (Fen 261213): "embedment depth ... from the lowest terrain point in front of the wall (the downhill side)
    to bottom of footing"; the bottom level, "stepped or totally flat"; "a footing with toe and heel widths and depth".
    A cross-section's wall: its bottom that far below the lowest ground in front; its top where it was; a footing
    under it; 0.57.0's foundation depth read as its embedment."""
    g = float(z_at(proj, [[0.0, 10.0]])[0])
    el = _walled(proj, "cut", height=3.0, z=g - 6.0)
    [w0] = retaining.walls(proj, el, states.BASE)
    r = xsections.recipe(proj, profiles.get(proj, "Wall cut"))
    r.pieces[0].update(embedment=1.5, bottom="flat")
    profiles.save(proj, xsections.profile_of(proj, "Wall cut", r))
    [w] = retaining.walls(proj, el, states.BASE)
    lowest = w0.verts[:, 2].min()  # (with no embedment: at the lowest ground in front, level)
    assert w.verts[:, 2].min() == pytest.approx(lowest - 1.5, abs=1e-6)
    assert w.verts[:, 2].max() == pytest.approx(w0.verts[:, 2].max(), abs=1e-6)
    assert w.volume > w0.volume
    r.pieces[0].update(footing_depth=1.0, toe=2.0, heel=1.0)
    profiles.save(proj, xsections.profile_of(proj, "Wall cut", r))
    [wf] = retaining.walls(proj, el, states.BASE)
    assert wf.verts[:, 2].min() == pytest.approx(lowest - 1.5, abs=1e-6) and wf.volume > w.volume
    r.pieces[0].update(embedment=0.0, footing_depth=0.0, toe=0.0, heel=0.0, foundation=1.5)  # (a 0.57.0 recipe)
    profiles.save(proj, xsections.profile_of(proj, "Wall cut", r))
    [wo] = retaining.walls(proj, el, states.BASE)
    assert wo.verts[:, 2].min() == pytest.approx(lowest - 1.5, abs=1e-6)


def test_cross_sections_are_a_standard_list(s, proj):  # noqa: F811
    """0.105.13 (the outside review's R4): Lib › Cross-sections through the one standard list, as both apps call
    it: its + a copy, a setting and a rename that give the row's new id, a name taken said, the bin's own words."""
    from ridge_core import listkinds, panel

    kind = listkinds.get("xsections")
    assert kind.adds == ("xsection_add",) and panel.LABELS["xsection_add"] and panel.TIPS["xsection_add"]
    a = s.kept_add("xsections", "xsection_add")
    b = s.kept_add("xsections", "xsection_add", a)
    assert {a, b} <= {i.id for i in s.kept_items("xsections")} and s.kept_options("xsections", a) is not None
    assert s.kept_set_option("xsections", b, "name", "Lane") == "Lane"
    assert s.kept_rename("xsections", "Lane", "Drive") and not s.kept_rename("xsections", "Drive", "Drive")
    with pytest.raises(ValueError, match="already a cross-section"):
        s.kept_rename("xsections", "Drive", a)
    assert s.kept_remove("xsections", "Drive") == "Cross-section “Drive” deleted"
    assert "Drive" not in [i.id for i in s.kept_items("xsections")]
