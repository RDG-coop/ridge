"""Spot elevations (0.45, Fen 261210): a point labelled with the elevation of what is on top there (hardscape, else
the finished grade), worked out each time; free, or tied to a terrain operation's vertex or station."""

import pytest
from conftest import EPSG, ORIGIN
from test_hardscape import TILE, _flat

from ridge_core import grading, hardscape, panel, profiles, spots, states, stations, terrain
from ridge_core.hostsession import HostSession
from ridge_core.project import RidgeProject


@pytest.fixture
def site():
    z, gt = _flat(slope=0.1)  # rising 1 ft in 10 to the east
    p = RidgeProject.create("Spots", EPSG, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    s = HostSession.__new__(HostSession)
    s.project, s.ifc_dirty, s.sid = p, False, states.BASE
    s.show = lambda: None
    s.has_pending_edits = lambda: False
    return s


def test_a_free_spot_reads_the_terrain_and_then_the_hardscape_over_it(site):
    s = site
    p = s.project
    oz = float(p.origin[2])
    g = s.spots.add_spot(xy=(10.0, 0.0))
    [m] = s.spots.spot_marks()
    assert m.guid == g and m.problem == "" and m.tied == spots.FREE
    assert m.z is not None and m.text == f"{m.z + oz:.2f}"
    east = s.spots.add_spot(xy=(20.0, 0.0))
    assert next(x for x in s.spots.spot_marks() if x.guid == east).z == pytest.approx(m.z + 1.0, abs=0.05)  # 1 in 10
    s.spots.remove_spot(east)
    ground = m.z
    hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, -5), (20, -5), (20, 5), (0, 5)], Offset=6.0)
    [m2] = s.spots.spot_marks()
    assert m2.z == pytest.approx(ground + 0.5, abs=1e-3)  # on the patio: its top, 6" above the grade
    assert m2.text == f"{m2.z + oz:.2f}"
    items = s.spots.spot_items()
    assert items[0].info == m2.text and items[0].kind == "spot_free"
    s.spots.set_spot_option(g, "decimals", 1)
    assert s.spots.spot_marks()[0].text == f"{m2.z + oz:.1f}"


def test_a_spot_tied_to_a_vertex_follows_it_and_says_when_it_is_gone(site):
    s = site
    p = s.project
    lin = grading.add_linear(p, [(-60.0, 0.0, 0.0), (0.0, 0.0, 0.0), (60.0, 0.0, 0.0)], name="Path",
                             ZMode="project", profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    g = s.spots.add_spot(op=lin.GlobalId, at="2")  # its second vertex
    [m] = s.spots.spot_marks()
    assert m.tied == spots.VERTEX and m.xy == pytest.approx((0.0, 0.0)) and "V2" in m.what and m.text
    ids = stations.vertex_ids(lin)
    prm = grading.params(lin)
    pts = prm["points"].copy()
    pts[1, 0] = 20.0  # the vertex moved
    grading.edit(p, lin, states.BASE, coords=pts)
    [m] = s.spots.spot_marks()
    assert m.xy[0] == pytest.approx(20.0) and stations.vertex_ids(lin)[1] == ids[1]
    opts = s.spots.spot_options(g)
    keys = [f.key for f, _v in opts.fields]
    assert keys == ["tied", "op", "at", "decimals"] and any("Elevation" in t for t in opts.lines)
    grading.edit(p, lin, states.BASE, coords=pts[[0, 2]])  # the vertex deleted
    [m] = s.spots.spot_marks()
    assert m.text == "" and "vertex was deleted" in m.problem  # no made-up number
    assert s.spots.spot_items()[0].error


def test_labels_is_below_section_views_in_general():
    keys = [x.key for x in panel.tab_sections("views", "qgis")]  # (0.91.0: the Views tab)
    assert (
        keys.index("labels") == keys.index("work_area") + 1 == keys.index("plans") + 2 == keys.index("sections") + 3
    )  # (0.58.0: Work Area between; 0.71.0: Plans beneath Sections, Fen 261215)
    assert panel.section("labels").rows == ("spots",)
    assert spots.symbol_lines((0.0, 0.0), 1.0)[1] == [(-1.0, 0.0), (1.0, 0.0)]


def test_spot_elevations_are_a_standard_list(site):
    """0.105.10 (the outside review's R4): Spot elevations through the standard list (listkinds.Spots): rows,
    options, + at a place or on a vertex, rename and the bin, as the session's spots service does them."""
    import shapely

    from ridge_core import listkinds

    s = site
    p = s.project
    assert listkinds.get("spots").adds == ("spot_click", "spot_on_selected")
    with pytest.raises(ValueError, match="takes a place"):
        s.kept_add("spots", "spot_click", None)
    g = s.kept_add("spots", "spot_click", shapely.Point(10.0, 0.0))
    assert [r.id for r in s.kept_items("spots")] == [r.id for r in s.spots.spot_items()] == [g]
    assert {f.key for f, _v in s.kept_options("spots", g).fields} == {
        f.key for f, _v in s.spots.spot_options(g).fields
    }
    lin = grading.add_linear(p, [(-60.0, 0.0, 0.0), (0.0, 0.0, 0.0), (60.0, 0.0, 0.0)], name="Path",
                             ZMode="project", profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    tied = s.kept_add("spots", "spot_on_selected", (lin.GlobalId, "2"))
    assert {m.tied for m in s.spots.spot_marks()} >= {spots.VERTEX}
    assert s.kept_rename("spots", g, "Corner") and [r.name for r in s.kept_items("spots") if r.id == g] == ["Corner"]
    assert s.kept_remove("spots", tied) and [r.id for r in s.kept_items("spots")] == [g]
    with pytest.raises(KeyError):
        s.kept_add("spots", "no_such_way", None)
