"""Soils (0.27, Fen 261204): the survey read over the site, the layer cake under a section, test
pits, the cut by horizon with its flags, the lines where grading crosses a horizon, the skirt."""

import ifcopenshell.validate
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import pads, sectionviews, soils, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.survey import SurveyGrid

TILE = 100.0
FT = 30.48  # centimetres in a foot


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Soils", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    soils.set_blend_width(p, 0.0)  # (a sharp line between soil units here: the blend has a test of its own)
    return p


def _loam(water=2.0, rock=None, kind=""):
    return soils.Column(
        "Paxton fine sandy loam",
        [soils.Horizon("Ap", 0.0, 0.75, "fine sandy loam"), soils.Horizon("Bw", 0.75, 2.5, "sandy loam"),
         soils.Horizon("Cd", 2.5, 5.5, "gravelly sandy loam")],
        water=water, rock=rock, rock_kind=kind, component="Paxton", share=85.0, others="Woodbridge 10%",
    )  # fmt: skip


def _sand():
    return soils.Column("Hinckley loamy sand", [soils.Horizon("A", 0.0, 0.5, "loamy sand"),
                                               soils.Horizon("C", 0.5, 5.0, "gravelly sand")])  # fmt: skip


def _two_units(p):
    """The site's west half one soil, its east half another (split at x = 0)."""
    west = soils.add_unit(p, "Paxton fine sandy loam", shapely.box(-200, -150, 0, 150), _loam(), "101", "PaB", "test")
    east = soils.add_unit(p, "Hinckley loamy sand", shapely.box(0, -150, 200, 150), _sand(), "102", "HkC", "test")
    return west, east


def test_soil_units_are_standard_ifc_and_read_back(proj, tmp_path):
    p = proj
    west, east = _two_units(p)
    assert west.is_a("IfcGeomodel") and len(soils.units(p)) == 2
    strata = [e for e in p.model.by_type("IfcGeotechnicalStratum")]
    assert len(strata) == 5 and {e.PredefinedType for e in strata} == {"SOLID"}
    f = tmp_path / "s.ifc"
    p.save(f)
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(ifcopenshell.open(str(f)), logger)
    assert [s["message"] for s in logger.statements] == []
    q = RidgeProject.open(f)
    g = soils.ground(q)
    col = g.column_at(-50.0, 0.0)
    assert col.name == "Paxton fine sandy loam" and [h.name for h in col.horizons] == ["Ap", "Bw", "Cd"]
    assert (col.water, col.rock, col.component, col.share) == (2.0, None, "Paxton", 85.0)
    assert col.horizons[1].label == "Bw sandy loam" and col.depth == 5.5
    assert g.column_at(50.0, 0.0).name == "Hinckley loamy sand" and g.column_at(5000.0, 0.0) is None
    said = col.said(q)
    assert said[0] == "Main component: Paxton (85% of the map unit)" and "Also in it: Woodbridge 10%" in said
    assert "0.8 to 2.5 ft: Bw sandy loam" in said and "Water table (seasonal high): 2 ft down" in said
    # 0.33 (Fen 261206: "more simple, just which horizon, bedrock, water table"): a horizon takes its group's colour
    # (A, B, C ...: its first letter); a group's own colour reaches every horizon of it; a horizon's own wins
    top, deep = soils.horizon_rgb(q, col.horizons[0]), soils.horizon_rgb(q, col.horizons[2])
    assert top == soils.GROUPS["A"][1] and deep == soils.GROUPS["C"][1]
    assert soils.group_of(soils.Horizon("2Cd", 0, 1)) == "C" and soils.group_of(soils.Horizon("BC", 0, 1)) == "B"
    soils.set_colour(q, soils.GROUPS["C"][0], (0.1, 0.2, 0.3))
    assert soils.horizon_rgb(q, col.horizons[2]) == pytest.approx((0.1, 0.2, 0.3), abs=0.003)
    soils.set_colour(q, col.horizons[2].label, (0.9, 0.9, 0.9))
    assert soils.horizon_rgb(q, col.horizons[2]) == pytest.approx((0.9, 0.9, 0.9), abs=0.003)
    rows = soils.key(q)
    # (0.35, Fen 261207: the key is the groups and the rest, not each horizon; those only when asked for)
    assert "horizon" not in [w for _n, _c, w in rows]  # (every horizon here is in a group)
    whats = [w for _n, _c, w in soils.key(q, detailed=True)]
    assert whats.index("horizon") > whats.index("line")
    assert [n for n, _c, w in rows if w == "group"] == ["A horizons (topsoil)", "B horizons (subsoil)",
                                                         "C horizons (parent material)"]  # fmt: skip


def test_a_test_pit_replaces_the_surveys_horizons_round_it_and_the_nearest_wins(proj):
    p = proj
    _two_units(p)
    dug = soils.Column("TP-1", [soils.Horizon("Topsoil", 0.0, 1.0, "loam"), soils.Horizon("Till", 1.0, 4.0, "dense till")],
                       water=3.0, rock=4.0, rock_kind="Ledge")  # fmt: skip
    pit = soils.add_pit(p, "TP-1", -100.0, 20.0, dug, date="2026-11-30")
    assert pit.is_a("IfcBorehole") and soils.pit_xy(pit) == (-100.0, 20.0)
    g = soils.ground(p)
    assert g.column_at(-20.0, -100.0).name == "TP-1"  # anywhere in its soil unit: the pit's
    assert g.column_at(50.0, 0.0).name == "Hinckley loamy sand"  # the other unit keeps the survey's
    other = soils.Column("TP-2", [soils.Horizon("Topsoil", 0.0, 0.5, "loam")])
    soils.add_pit(p, "TP-2", -20.0, 20.0, other)
    g = soils.ground(p)
    assert g.column_at(-90.0, 0.0).name == "TP-1" and g.column_at(-30.0, 0.0).name == "TP-2"  # the nearest
    soils.remove(p, pit)
    assert soils.ground(p).column_at(-190.0, 0.0).name == "TP-2" and len(soils.pits(p)) == 1
    assert soils.remove_survey(p) == 2 and len(soils.pits(p)) == 1  # (pits stay when the survey is read again)
    assert not soils.ground(p)


def test_the_layer_cake_in_a_section(proj):
    p = proj
    pads.add_pad(p, shapely.box(20, -15, 40, 15), 305.0 - p.origin[2])  # a cut of several feet into the hill
    refresh(p)
    soils.add_unit(p, "Paxton fine sandy loam", shapely.box(-200, -150, 0, 150), _loam(rock=4.0, kind="Lithic bedrock"),
                   "101")  # fmt: skip
    soils.add_unit(p, "Hinckley loamy sand", shapely.box(0, -150, 200, 150), _sand(), "102")
    sec = sectionviews.SectionLine.create(p, "A-A", (-60.0, 0.0), (80.0, 0.0))
    sec.set_param("against", "")  # (0.29: Cut/Fill is not shown unless chosen; here, as Show cut and fill)
    c = sectionviews.cut(p, states.BASE, sec, SurveyGrid(p))
    a, u, _look = sec.frame()
    strata, lines = soils.along(p, soils.ground(p), a + np.outer(c.d, u), c.z_before)
    c.strata, c.lines = strata, lines
    names = [s["name"] for s in strata]
    assert names == ["Ap fine sandy loam", "Bw sandy loam", "Cd gravelly sandy loam", "Lithic bedrock",
                     "A loamy sand", "C gravelly sand"]  # fmt: skip
    west = c.d < 59.0  # stations 0 to 60 are x -60 to 0
    bw = strata[1]
    assert np.isfinite(bw["top"][west]).all() and np.isnan(bw["top"][~west & (c.d > 61)]).all()
    assert np.allclose((c.z_before - bw["top"])[west], 0.75) and np.allclose((c.z_before - bw["bottom"])[west], 2.5)
    cd = strata[2]  # rock at 4 is its bottom, though the survey's horizon went to 5.5
    assert np.allclose((c.z_before - cd["bottom"])[west], 4.0) and strata[3].get("rock")
    (water,) = lines
    assert water["dash"] == soils.WATER_DASH and np.allclose((c.z_before - water["z"])[west], 2.0)
    assert np.isnan(water["z"][~west & (c.d > 61)]).all()  # (no water table known in the sand: no line there)
    svg = sectionviews.page(p, c).svg()
    assert "Bw sandy loam" in svg and "Water table (seasonal high)" in svg and "Lithic bedrock" in svg
    assert c.z_range()[0] > c.z_before.min() - 20  # (rock runs down off the sheet without stretching it)
    # a restrictive layer that is not rock (the survey's dense till): a line; the horizons carry on under it
    till = soils.Column("Till", [soils.Horizon("A", 0.0, 1.0), soils.Horizon("Cd", 1.0, 5.0)], rock=1.0,
                        rock_kind="Densic material")  # fmt: skip
    assert till.floor is None
    soils.remove_survey(p)
    soils.add_unit(p, "Till", shapely.box(-200, -150, 200, 150), till)
    strata, lines = soils.along(p, soils.ground(p), a + np.outer(c.d, u), c.z_before)
    assert [s["name"] for s in strata] == ["A", "Cd"] and np.allclose(c.z_before - strata[1]["bottom"], 5.0)
    assert [ln["name"] for ln in lines] == ["Densic material (restrictive)"]


def test_the_cut_by_horizon_its_flags_and_where_it_crosses(proj):
    p = proj
    pads.add_pad(p, shapely.box(20, -15, 40, 15), 305.0 - p.origin[2])
    refresh(p)
    grid = SurveyGrid(p)
    empty = soils.cut_report(p, states.BASE, grid)
    assert empty.rows == [] and empty.no_soil > 100  # no soils yet: said as such, never silently nothing
    soils.add_unit(p, "Hinckley loamy sand", shapely.box(0, -150, 200, 150),
                   soils.Column("Hinckley loamy sand", [soils.Horizon("A", 0.0, 0.5, "loamy sand"),
                                                        soils.Horizon("C", 0.5, 3.0, "gravelly sand")],
                                water=2.0, rock=4.0, rock_kind="Bedrock"), "102")  # fmt: skip
    r = soils.cut_report(p, states.BASE, grid)
    by = {x["horizon"]: x["volume"] for x in r.rows}
    # (the survey's horizons end at 3 ft and bedrock is at 4: what lies between is said to be not described)
    assert list(by) == ["A loamy sand", "C gravelly sand", "Not described by the survey"]
    assert by["C gravelly sand"] > by["A loamy sand"] > 0 and r.no_soil == 0 and r.below > 0
    total = sum(by.values()) + r.below
    from ridge_core import compare

    vol = compare.volumes(p, states.BASE, compare.default(p, states.BASE), grid)
    assert total == pytest.approx(abs(vol["cut"]), rel=0.03)  # every cubic foot of cut is in one horizon or below
    assert len(r.flags) == 2 and r.flags[0].startswith("The cut reaches the seasonal high water table over ")
    assert "bedrock in Hinckley loamy sand" in r.flags[1]
    said = r.said(lambda v: v / 27.0, "cu yd")
    assert said[0].startswith("Hinckley loamy sand, A loamy sand: ") and said[0].endswith(" cu yd cut")
    # what a path's build-up digs under the graded surface, by horizon too (8 in of concrete walk)
    from ridge_core import assemblies as asm
    from ridge_core import hardscape

    asm.add_starter(p)
    walk = hardscape.add(p, hardscape.LINEAR, "Walk", coords=[(100.0, -20.0, 0.0), (100.0, 20.0, 0.0)], Width=6.0)
    asm.assign(p, walk, asm.find(p, "Concrete walk"))
    dug = soils.hardscape_dug(p, states.BASE, grid)
    h = soils.cut_report(p, states.BASE, grid, dug=dug)
    hv = {x["horizon"]: x["volume"] for x in h.rows}
    assert sum(hv.values()) == pytest.approx(40.0 * 6.0 * 8.0 / 12.0, rel=0.05) and h.fill == 0
    assert hv["A loamy sand"] == pytest.approx(40.0 * 6.0 * 0.5, rel=0.05)  # its top half foot is the A horizon
    assert "excavated" in h.said(what="excavated")[0]
    # the lines on the graded ground where it passes each horizon's bottom, the water table and rock
    cross = soils.crossings(p, states.BASE, grid)
    kinds = {(c["kind"], c["name"]) for c in cross}
    assert kinds == {("horizon", "Bottom of A loamy sand"), ("horizon", "Bottom of C gravelly sand"),
                     ("water", "Water table (seasonal high)"), ("rock", "Bedrock")}  # fmt: skip
    for c in cross:
        assert c["lines"].length > 20 and shapely.box(-1, -70, 90, 70).contains(
            c["lines"]
        )  # round the pad and its side slopes
    # the horizon each cut place now lies in
    rgb, names = soils.exposed(
        p, soils.ground(p), [(30.0, 0.0), (30.0, 0.0), (30.0, 0.0), (-50.0, 0.0)], [0.2, 1.0, 9.0, 1.0]
    )
    assert list(names) == ["A loamy sand", "C gravelly sand", "Bedrock", ""] and np.isnan(rgb[3]).all()
    assert tuple(rgb[2]) == soils.ROCK_RGB


def test_the_skirt_and_a_rails_marks(proj):
    p = proj
    _two_units(p)
    g = soils.ground(p)
    xy = np.column_stack([np.linspace(-40, 40, 9), np.zeros(9)])
    zg = np.full(9, 10.0)
    sk = soils.skirt(p, g, xy, zg)
    names = {q[2] for q in sk["quads"]}
    assert {"Ap fine sandy loam", "Bw sandy loam", "A loamy sand", "C gravelly sand"} <= names
    top = [q for q in sk["quads"] if q[2] == "Ap fine sandy loam"][0][0]
    assert top.shape == (4, 3) and top[:, 2].max() == 10.0 and top[:, 2].min() == pytest.approx(9.25)
    # Fen 261205 (second thought): no block down to a floor; the wall ends where what is known ends
    assert "Below the survey" not in names and sk["bottom"][0] == pytest.approx(10.0 - 5.5)  # the loam's Cd
    assert sk["bottom"][-1] == pytest.approx(10.0 - 5.0)  # the sand's C
    bare = soils.skirt(p, None, xy, zg)  # no soils at all: a thin band of plain earth, so a cut still has a face
    assert {q[2] for q in bare["quads"]} == {"Earth"} and np.allclose(bare["bottom"], 9.0)
    assert np.allclose(soils.bottom_depth(p, g, [(-30.0, 0.0), (30.0, 0.0), (9000.0, 0.0)]), [5.5, 5.0, 1.0])
    # graded lower than the first horizon: its panel is gone there
    low = soils.skirt(p, g, xy, zg, z_now=zg - 1.0)
    assert not [q for q in low["quads"] if q[2] == "Ap fine sandy loam"]
    # a previewed rail going down through the loam: a mark at each horizon's bottom and at the water table
    rail = np.column_stack([np.linspace(-40, -10, 31), np.zeros(31), np.linspace(10.0, 7.0, 31)])
    marks = soils.rail_marks(p, g, rail, np.full(31, 10.0))
    assert len(marks["SoilCrossing"]) == 2 and len(marks["WaterTable"]) == 1  # 0.75 and 2.5 down; water at 2
    assert marks["WaterTable"][0][:, 2].mean() == pytest.approx(8.0, abs=0.01)


def test_the_survey_read_from_a_geodatabase(proj, tmp_path):
    """The reader, through GDAL, on a small file laid out as SSURGO's (its tables and keys)."""
    pyogrio = pytest.importorskip("pyogrio")
    import pyproj
    from pyogrio.raw import write

    from ridge_core.intake import ssurgo

    p = proj
    albers = pyproj.CRS.from_epsg(5070)
    to = pyproj.Transformer.from_crs(EPSG, albers, always_xy=True)

    def box(x0, y0, x1, y1):
        g = p.geom_to_map(shapely.segmentize(shapely.box(x0, y0, x1, y1), 50.0))
        return shapely.transform(g, lambda c: np.column_stack(to.transform(c[:, 0], c[:, 1])))

    f = str(tmp_path / "gSSURGO_XX.gpkg")
    geoms = [box(-1000, -1000, 0, 1000), box(0, -1000, 1000, 1000), box(5000, 5000, 6000, 6000)]
    write(f, shapely.to_wkb(np.array(geoms)), [np.array(["101", "102", "999"], dtype=object)], ["MUKEY"],
          layer="MUPOLYGON", driver="GPKG", geometry_type="Polygon", crs=albers.to_wkt())  # fmt: skip

    def table(name, **cols):
        write(f, None, [np.array(v, dtype=object if isinstance(v[0], str) else float) for v in cols.values()],
              list(cols), layer=name, driver="GPKG", geometry_type=None, append=True)  # fmt: skip

    table("mapunit", mukey=["101", "102", "999"], musym=["PaB", "HkC", "Zz"],
          muname=["Paxton fine sandy loam, 3 to 8 percent slopes", "Hinckley loamy sand", "Far away"])  # fmt: skip
    table("component", mukey=["101", "101", "102"], cokey=["c1", "c2", "c3"],
          compname=["Paxton", "Woodbridge", "Hinckley"], comppct_r=[85.0, 10.0, 90.0])  # fmt: skip
    table("chorizon", cokey=["c1", "c1", "c1", "c2", "c3"], chkey=["h1", "h2", "h3", "h4", "h5"],
          hzname=["Ap", "Bw", "Cd", "Ap", "A"], hzdept_r=[0.0, 0.75 * FT, 2.5 * FT, 0.0, 0.0],
          hzdepb_r=[0.75 * FT, 2.5 * FT, 5.5 * FT, 20.0, 5.0 * FT], sandtotal_r=[60.0, 62.0, 65.0, 50.0, 85.0],
          claytotal_r=[8.0, 7.0, 6.0, 9.0, 2.0], om_r=[4.0, 1.0, 0.2, 3.0, 1.0], ksat_r=[9.0, 9.0, 0.4, 9.0, 90.0])  # fmt: skip
    table("chtexturegrp", chkey=["h1", "h1", "h2", "h3", "h5"], rvindicator=["No", "Yes", "Yes", "Yes", "Yes"],
          texdesc=["Loam", "Fine sandy loam", "Sandy loam", "Gravelly sandy loam", "Loamy sand"])  # fmt: skip
    table("muaggatt", mukey=["101", "102"], wtdepannmin=[2.0 * FT, np.nan], wtdepaprjunmin=[2.0 * FT, np.nan],
          brockdepmin=[np.nan, np.nan])  # fmt: skip
    table("corestrictions", cokey=["c1"], reskind=["Densic material"], resdept_r=[2.5 * FT])
    assert "MUPOLYGON" in {n for n, _g in pyogrio.list_layers(f)}

    found = ssurgo.read(f, p)
    assert [u["name"] for u in found] == ["Hinckley loamy sand", "Paxton fine sandy loam, 3 to 8 percent slopes"] or \
        {u["key"] for u in found} == {"101", "102"}  # fmt: skip
    pax = next(u for u in found if u["key"] == "101")
    col = pax["column"]
    assert (col.component, col.share, col.others) == ("Paxton", 85.0, "Woodbridge 10%")
    assert [(h.name, h.texture) for h in col.horizons] == [("Ap", "fine sandy loam"), ("Bw", "sandy loam"),
                                                           ("Cd", "gravelly sandy loam")]  # fmt: skip
    assert [round(h.bottom, 2) for h in col.horizons] == [0.75, 2.5, 5.5] and col.water == pytest.approx(2.0)
    assert (round(col.rock, 2), col.rock_kind) == (2.5, "Densic material")
    site = ssurgo.site_area(p)
    assert pax["area"].within(site.buffer(0.01)) and pax["area"].bounds[2] == pytest.approx(0.0, abs=0.5)  # clipped
    out = ssurgo.bring_in(p, f)
    assert out["units"] == 2 and out["replaced"] == 0 and out["source"] == "gSSURGO_XX"
    assert soils.ground(p).column_at(-50.0, 0.0).component == "Paxton"
    assert ssurgo.bring_in(p, f)["replaced"] == 2 and len(soils.units(p)) == 2  # read again: replaced, not doubled
    with pytest.raises(ssurgo.SurveyError, match="no soil map units over this site"):
        ssurgo.read(f, p, shapely.box(20000, 20000, 20100, 20100))


def test_soils_in_the_shared_panel_sections_and_the_rail_preview(proj, tmp_path):
    from ridge_core import grading, panel
    from ridge_core.hostsession import HostSession

    class S(HostSession):
        def show(self):
            pass

    p = proj
    s = S()
    s.project, s.sid = p, states.BASE
    s.rails.set_rail_preview("precise")  # (the tests were written with these on: 0.70.0 starts them off)
    assert panel.section("soils").rows == ("soils",) and panel.tab_of("soils") == "geo"  # (0.40: its own caret)
    assert not s.soils.has_soils() and s.soils.soil_said() == [] and s.soils.soil_items() == []
    _two_units(p)
    items = s.soils.soil_items()
    assert [(it.name, it.note) for it in items] == [
        ("Paxton fine sandy loam", "Survey"),
        ("Hinckley loamy sand", "Survey"),
    ]
    assert items[0].info.endswith(" ac") and not s.soils.soil_options(items[0].id).lines
    # 0.31 (Fen 261205: "put all the soils text information at the bottom under a caret called Info")
    info = panel.soil_info(p, items[0].id, ["(the cut)"])
    assert (
        info[0] == "Paxton fine sandy loam:"
        and info[1].startswith("Main component: Paxton")
        and info[-1] == "(the cut)"
    )
    # the Key (0.31): every colour the soils use; one changed is the project's, and drawn so
    rows = [f.label for f, _v in panel.soil_key_fields(p)]
    assert rows[0] == "A horizons (topsoil)" and "Ap fine sandy loam" not in rows  # (0.35: the groups, no litany)
    assert {"Fill", "Earth", "Water table", "Horizon crossed"} <= set(rows)
    s.soils.set_soil_colour("Fill", "#ff0000")
    assert dict((f.label, v) for f, v in panel.soil_key_fields(p))["Fill"] == "#ff0000"
    s.soils.set_soil_colour("Fill", None)
    assert dict((f.label, v) for f, v in panel.soil_key_fields(p))["Fill"] != "#ff0000"
    # a test pit: it starts as the survey's horizons there; typed over, it replaces them round it
    # (0.105.11: Soils is a standard list, the outside review's R4: its + through kept_add, as both apps call it)
    from ridge_core import listkinds

    assert listkinds.get("soils").eyes and all(panel.LABELS[h] and panel.TIPS[h] for h in listkinds.get("soils").adds)
    with pytest.raises(ValueError, match="takes a place"):
        s.kept_add("soils", "soil_pit_click")
    pit = s.kept_add("soils", "soil_pit_click", (-50.0, 10.0))
    assert pit in [it.id for it in s.kept_items("soils")]
    gone = s.kept_add("soils", "soil_pit_selected", (-40.0, 12.0), "TP-gone")
    assert s.kept_rename("soils", gone, "TP-out") and s.kept_remove("soils", gone) == "“TP-out” removed"
    assert gone not in [it.id for it in s.kept_items("soils")]
    v = s.kept_options("soils", pit)
    vals = {f.key: val for f, val in v.fields}
    assert vals["Horizon1"] == "Ap fine sandy loam" and vals["Horizon3Bottom"] == 5.5 and vals["WaterTable"] == 2.0
    assert "Horizon4" in vals and "Horizon5" not in vals  # (one empty slot after the last)
    s.soils.set_soil_option(pit, "Horizon1Bottom", 1.5)
    s.soils.set_soil_option(pit, "Horizon4", "Ledge rubble")
    s.soils.set_soil_option(pit, "Horizon4Bottom", 7.0)
    # (emptied: that horizon goes; the next starts where the one above ends)
    s.soils.set_soil_option(pit, "Horizon2", "")
    s.soils.set_soil_option(pit, "WaterTable", 0)
    s.soils.set_soil_option(pit, "Restriction", 7.0)
    col = soils.ground(p).column_at(-150.0, -100.0)
    assert [(h.name, h.top, h.bottom) for h in col.horizons] == [
        ("Ap fine sandy loam", 0.0, 1.5), ("Cd gravelly sandy loam", 1.5, 5.5), ("Ledge rubble", 5.5, 7.0)]  # fmt: skip
    assert col.water is None and (col.rock, col.rock_kind, col.floor) == (7.0, "Bedrock", 7.0)
    assert (
        s.soils.rename_soil(pit, "TP-A")
        and s.soils.soil_items()[-1].name == "TP-A"
        and not s.soils.rename_soil(items[0].id, "x")
    )
    # the grading's cut by horizon, said once worked out, and worked out again only when something changed
    pads.add_pad(p, shapely.box(20, -15, 40, 15), 305.0 - p.origin[2])
    refresh(p)
    said = s.soils.soil_said()
    assert said[0].startswith("Hinckley loamy sand, A loamy sand: ") and " yd³ cut" in said[0]
    assert s.soils.soil_report() is s.soils.soil_report()
    kept = s.soils.soil_report()
    s.soils.set_soil_option(pit, "WaterTable", 3.0)
    assert s.soils.soil_report() is not kept
    # a section shows the cake; its drawing names the horizons
    g = s.sections.add_section((-60.0, 0.0), (80.0, 0.0))
    c = s.sections.section_cut(g)
    assert {"Ap fine sandy loam", "A loamy sand", "Bedrock"} <= {x["name"] for x in c.strata} and len(c.lines) == 1
    assert s.sections.section_pdf(g, tmp_path).read_bytes().startswith(b"%PDF")
    # the rail preview: marks where a rail passes a horizon, only when the switch is on
    area = grading.elements(p, grading.AREA, s.sid)[0]
    plain = s.rails.rail_preview([area.GlobalId])[area.GlobalId]
    assert "SoilCrossing" not in plain["lines"]
    key = s.rails.rail_preview_key([area.GlobalId])
    s.soils.soil_crossings = True
    assert s.rails.rail_preview_key([area.GlobalId]) != key
    marked = s.rails.rail_preview([area.GlobalId])[area.GlobalId]
    line = max(
        marked["lines"]["SoilCrossing"], key=len
    )  # round the pad's side slopes, at the bottom of the A horizon
    assert len(line) > 10 and line.shape[1] == 3
    zg = np.asarray(s.rails._rail_ground()[1](line[:, :2]), float)
    assert np.allclose(zg - line[:, 2], 0.5, atol=0.15)
    names = {c["name"] for c in s.soils.soil_crossing_lines()}
    assert "Bottom of A loamy sand" in names
    assert s.soils.remove_soil(pit) == "“TP-A” removed" and len(s.soils.soil_items()) == 2


def test_the_survey_covers_all_the_terrain_not_the_project_area_alone(proj):
    """Fen 261205: the soils were placed "in a random area smaller than the dem": only where the
    project's graded tiles are. The site is all its terrain, the coarser ground round the tiles too."""
    from ridge_core.intake import ssurgo
    from ridge_core.terrain import Tin

    p = proj
    tiles = soils.site_extent(p)
    assert tiles.bounds == pytest.approx((-200.0, -150.0, 198.0, 150.0), abs=2.5)
    # the ground round the project area, as a zoned project keeps it: one coarse surface out to the DEM's edge
    pts = np.array([[-900.0, -700.0, 0.0], [900.0, -700.0, 0.0], [900.0, 700.0, 0.0], [-900.0, 700.0, 0.0]])
    el = terrain.write_surface(p, Tin(pts, np.array([[0, 1, 2], [0, 2, 3]]), None), "Background", "EXISTING")
    p.set_pset(el, "Ridge_Terrain", {"Zone": "background"})
    assert soils.site_extent(p).bounds == pytest.approx((-900.0, -700.0, 900.0, 700.0))
    assert ssurgo.site_area(p).bounds == pytest.approx((-900.0, -700.0, 900.0, 700.0))


def test_one_soil_turns_into_the_next_over_a_distance(proj):
    """Fen 261205: a seam showed where two soil units met; "ideally we'd blend between them for some
    distance, maybe that's just an input with the default say 25'". Half the width each side of the
    line: depths go from one soil's to the other's; a horizon the other has no match for thins to
    nothing at the line; the water table and bedrock blend where both soils have them."""
    p = proj
    assert soils.blend_width(p) == 0.0
    p.set_pset(p.ifc_project, "Ridge_Project", {"SoilBlend": None})
    assert soils.blend_width(p) == 25.0  # unless the project says otherwise
    soils.add_unit(p, "West", shapely.box(-200, -150, 0, 150), soils.Column("West", [
        soils.Horizon("A", 0.0, 1.0), soils.Horizon("B", 1.0, 3.0), soils.Horizon("C", 3.0, 6.0)], water=2.0))  # fmt: skip
    soils.add_unit(p, "East", shapely.box(0, -150, 200, 150), soils.Column("East", [
        soils.Horizon("A", 0.0, 2.0), soils.Horizon("C", 2.0, 4.0)], water=4.0, rock=4.0, rock_kind="Bedrock"))  # fmt: skip
    soils.set_blend_width(p, 20.0)
    g = soils.ground(p)
    xs = np.array([-50.0, -10.0, -5.0, -0.01, 0.01, 5.0, 10.0, 50.0])
    xy = np.column_stack([xs, np.zeros(len(xs))])
    west, east = g.here(xy)
    assert west.column.name == "West" and list(west.index) == [0, 1, 2, 3]
    # West's A: 1 deep at home, 1.5 at the line (half way to East's 2); East's A the same from its side
    assert west.bottom[0] == pytest.approx([1.0, 1.0, 1.25, 1.5], abs=2e-3)
    assert east.bottom[0] == pytest.approx([1.5, 1.75, 2.0, 2.0], abs=2e-3)
    # West's B (3) meets East's C (4): the second horizon of each
    assert west.bottom[1] == pytest.approx([3.0, 3.0, 3.25, 3.5], abs=2e-3) and east.bottom[1][0] == pytest.approx(
        3.5, abs=2e-3
    )
    # West's C has no match in East: 3 thick at home, thinning to nothing at the line
    thick = west.bottom[2] - west.bottom[1]
    assert thick == pytest.approx([3.0, 3.0, 1.5, 0.0], abs=5e-3)
    # where what is known ends is the same from both sides of the line: East's bedrock (West has none) gives
    # way toward the line, and is all there (its top at 4, a foot of it shown) half the width inside East
    assert west.end[3] == pytest.approx(3.5, abs=5e-3) and east.end[0] == pytest.approx(3.5, abs=5e-3)
    assert east.end[2:] == pytest.approx(5.0) and east.floor[2:] == pytest.approx(4.0)
    assert west.water == pytest.approx([2.0, 2.0, 2.5, 3.0], abs=2e-3) and east.water[0] == pytest.approx(
        3.0, abs=2e-3
    )
    assert np.isnan(west.rock).all() and east.rock == pytest.approx(4.0)  # (only East has bedrock: nothing to blend)
    # the wall along a line across it has no step at the line
    line = np.column_stack([np.linspace(-30, 30, 61), np.zeros(61)])
    sk = soils.skirt(p, g, line, np.full(61, 10.0))
    a_top_bottoms = [q[0][2:, 2] for q in sk["quads"] if q[2] == "A"]  # each panel's two bottom corners
    joins = [abs(a_top_bottoms[k][0] - a_top_bottoms[k + 1][1]) for k in range(len(a_top_bottoms) - 1)]
    assert max(joins) < 0.06  # (a sharp line would step half a foot here)
    soils.set_blend_width(p, 0.0)
    w0 = soils.ground(p).here(xy)[0]
    assert w0.bottom[0] == pytest.approx(1.0) and w0.water == pytest.approx(
        2.0
    )  # 0: a sharp line, as the survey draws it


def test_a_section_says_blended_soil_is_interpolated(proj):
    """Review 261205 (Fen agreed): mark the blended zone between soil units as interpolated in sections, so
    nobody reads it as measured."""
    from ridge_core.hostsession import HostSession

    p = proj
    soils.add_unit(p, "Paxton fine sandy loam", shapely.box(-200, -150, 0, 150), _loam(), "101")
    soils.add_unit(p, "Hinckley loamy sand", shapely.box(0, -150, 200, 150), _sand(), "102")

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    g = s.sections.add_section((-60.0, 0.0), (80.0, 0.0))
    assert not any(
        "interpolated" in n for n in s.sections.section_cut(g).notes
    )  # (this project's blend is 0: a sharp line)
    soils.set_blend_width(p, 25.0)
    c = s.sections.section_cut(g)
    assert c.strata and any("interpolated over 25" in n for n in c.notes)
    s.soils.soils_on = False  # Soils' own checkbox: no soil in the section at all
    c = s.sections.section_cut(g)
    assert not c.strata and not any("interpolated" in n for n in c.notes)


def test_triangles_between_many_points_are_found_at_once():
    """Fen 261208: "when I turn on lines where grazing crosses, it takes quite a while to turn on": each
    of half a million triangles was looked up corner by corner (8 s a time on his terrain, twice a redraw)."""
    import time

    import shapely

    from ridge_core import soils as so

    rng = np.random.default_rng(3)
    xy = rng.uniform(0.0, 500.0, (60_000, 2))
    t0 = time.perf_counter()
    tri = so._triangles(xy)
    took = time.perf_counter() - t0
    assert took < 3.0, took
    assert tri.shape[1] == 3 and tri.min() >= 0 and tri.max() < len(xy) and len(tri) > 100_000
    # the same triangles as shapely's own, corner for corner
    geoms = shapely.get_parts(shapely.delaunay_triangles(shapely.multipoints(xy)))
    k = [0, len(geoms) // 2, len(geoms) - 1]
    for i in k:
        assert np.allclose(xy[tri[i]], np.asarray(geoms[i].exterior.coords)[:3])
    assert len(so._triangles(xy[:2])) == 0


def test_the_deep_c_horizon_and_ground_with_no_survey_are_told_apart(proj):
    """Fen 261209 (Site A, a screenshot of the ground's side: "the soil horizons are blending into a soil horizon
    that just seems to have grey and nothing else"): the C horizon, the thickest band from about 2.5 ft to 5.4 ft in
    his soils, was a grey-tan that read as grey; ground with no survey (Urban land) was a grey too. Each now has a
    colour of its own, clearly coloured, and neither is the other's."""
    import colorsys

    c = soils.GROUPS["C"][1]
    b = soils.GROUPS["B"][1]
    hue_c, _l, sat_c = colorsys.rgb_to_hls(*c)
    assert sat_c > 0.35  # (a colour, not a grey)
    assert max(abs(x - y) for x, y in zip(c, b, strict=True)) > 0.15  # (unlike the B above it)
    no = soils.NO_SURVEY_RGB
    assert max(abs(x - y) for x, y in zip(no, c, strict=True)) > 0.2
    assert max(abs(x - y) for x, y in zip(no, soils.DEEP_RGB, strict=True)) > 0.2
    names = [name for name, _rgb, _what in soils.key(proj)]
    assert soils.NO_SURVEY in names
    # the side of the ground where no soil is known: that colour, under that name
    soils.add_unit(proj, "Urban land", shapely.box(0, 0, 50, 50), soils.Column("Urban land"))  # (no horizons)
    g = soils.ground(proj)
    assert g
    sk = soils.skirt(proj, g, np.array([[20.0, 20.0], [30.0, 20.0]]), np.array([10.0, 10.0]))
    assert sk["quads"] and all(q[2] == soils.NO_SURVEY for q in sk["quads"])
    assert sk["quads"][0][1] == pytest.approx(soils.NO_SURVEY_RGB)


def test_horizon_crossing_lines_are_dotted_green_not_contour_brown():
    """Fen 261213 (0.56.3): "the soil horizons color is a brown the same as the contours ... if they could be a
    dotted green like that would be great." """
    from ridge_core import linework, soils

    k = linework.KINDS["soil_crossing"]
    r, g, b = k.rgb
    assert g > r + 0.2 and g > b + 0.2 and k.dash
    assert soils.LINE_RGB["Horizon crossed"] == k.rgb
    for c in ("contour_major", "contour_minor"):
        assert k.rgb != linework.KINDS[c].rgb


def test_every_contour_is_one_dark_brown_and_the_major_heavier():
    """0.58.0 (Fen 261213): "the contours higher up the slope are showing as black or dark brown, but the lower
    contours are showing as a kind of umber / orange color. They should all be the dark brown color. And min and
    maj contours should be the same color, just with the maj being a thicker line weight." """
    from ridge_core import linework

    major, minor = linework.KINDS["contour_major"], linework.KINDS["contour_minor"]
    assert major.rgb == minor.rgb == linework.CONTOUR_RGB and max(linework.CONTOUR_RGB) < 0.4  # (dark)
    assert major.mm > minor.mm and major.blender > minor.blender
