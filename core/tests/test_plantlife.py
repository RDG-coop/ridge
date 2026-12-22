"""A plant's life (0.18.6, Fen 261130): defaults by type, growth over the years, leaves over the
seasons, the timeline's marks (not to scale)."""

import datetime

import numpy as np
import pytest
from conftest import EPSG, ORIGIN

from ridge_core import phases, plantlife, plants, states
from ridge_core.project import RidgeProject


@pytest.fixture
def proj():
    p = RidgeProject.create("Life", EPSG, *ORIGIN, tile_size=50.0)
    phases.ensure(p)
    return p


def test_fens_defaults_by_type_noted_and_editable(proj):
    """Fen 261130: Trees 50' × 50', mature at 100, dead at 200, planted 5' × 5' at 5; Shrubs 8' × 8',
    30, 100, 2' × 2' at 3; leaves May 15 to Oct 15. A value taken from them says so; the type's
    defaults are editable (kept in the IFC), and an own value wins."""
    ft = 0.3048 / proj.length_unit.metres
    oak = plants.add_species(proj, "Oak", botanical_name="Quercus alba")
    plants.set_plant_type(proj, oak, "Tree")
    holly = plants.add_species(proj, "Holly", botanical_name="Ilex")
    plants.set_plant_type(proj, holly, "Shrub")
    v = plantlife.values(proj, oak)
    assert v["MatureHeight"] == (pytest.approx(50 * ft), True) and v["DeathAge"] == (200.0, True)
    assert v["PlantedAge"] == (5.0, True) and v["LeafOut"] == ("0515", True) and v["LeafFall"] == ("1015", True)
    h = plantlife.values(proj, holly)
    assert (
        h["MatureSpread"][0] == pytest.approx(8 * ft)
        and h["MatureAge"][0] == 30
        and h["PlantedHeight"][0] == pytest.approx(2 * ft)
    )
    plantlife.set_type_default(proj, "Tree", "MatureAge", 80)
    plantlife.set_type_default(proj, "Tree", "LeafOut", "May 1")
    assert plantlife.value(proj, oak, "MatureAge") == (80.0, True)
    assert plantlife.value(proj, oak, "LeafOut") == ("0501", True)
    assert plantlife.edited_defaults(proj, "Tree") == {"MatureAge", "LeafOut"}
    plantlife.set_value(proj, oak, "MatureAge", 60)
    assert plantlife.value(proj, oak, "MatureAge") == (60.0, False)
    plantlife.set_value(proj, oak, "MatureAge", "")  # back to the default
    assert plantlife.value(proj, oak, "MatureAge") == (80.0, True)
    plantlife.set_type_default(proj, "Tree", "MatureAge", "")
    assert plantlife.value(proj, oak, "MatureAge") == (100.0, True)
    with pytest.raises(ValueError, match="MMDD"):
        plantlife.set_type_default(proj, "Tree", "LeafFall", "soon")


def test_growth_leaves_and_death_over_the_years(proj):
    phases.set_phase_date(proj, "existing", "20270415")
    later = "proposed"
    phases.set_phase_date(proj, later, "20300415")
    oak = plants.add_species(proj, "Oak", botanical_name="Quercus alba")
    plants.set_plant_type(proj, oak, "Tree")

    class Flat:
        def sample(self, xy):
            return [300.0] * len(xy)

    el = plants.place_plant(proj, oak, 0.0, 0.0, Flat(), sid=states.BASE)
    plants.set_status(proj, [el], later, "New")
    ft = 0.3048 / proj.length_unit.metres
    s = plantlife.state(proj, el, datetime.date(2030, 6, 1))
    assert s["height"] == pytest.approx(5 * ft, rel=0.05) and s["leaves"] and not s["dead"]
    mid = plantlife.state(proj, el, datetime.date(2070, 7, 1))
    assert 5 * ft < mid["height"] < 50 * ft and mid["spread"] > 5 * ft
    assert plantlife.state(proj, el, datetime.date(2140, 7, 1))["height"] == pytest.approx(50 * ft)
    assert not plantlife.state(proj, el, datetime.date(2040, 1, 10))["leaves"]  # winter
    assert not plantlife.state(proj, el, datetime.date(2040, 7, 1), day=300)["leaves"]  # Oct 27
    assert plantlife.state(proj, el, datetime.date(2240, 7, 1))["dead"]  # past 200
    plants.set_status(proj, [el], later, "Kill")
    assert plantlife.state(proj, el, datetime.date(2031, 7, 1))["dead"]


def test_the_timeline_gives_each_phase_room_and_squeezes_the_years_after(proj):
    """Fen 261130: 0 to 50 years, the phases marked, not to scale."""
    phases.set_phase_date(proj, "existing", "20260101")
    phases.set_phase_date(proj, "proposed", "20270101")
    p2 = phases.add_phase(proj, "Phase 2")
    phases.set_phase_date(proj, p2, "20280101")
    p3 = phases.add_phase(proj, "Phase 3")
    phases.set_phase_date(proj, p3, "20370101")
    start, marks, top = plantlife.timeline(proj, 50)
    assert start == datetime.date(2026, 1, 1) and top == 50
    ph = [m for m in marks if not m[1].startswith("+")]
    assert [m[1] for m in ph] == ["Existing", "Proposed", "Phase 2", "Phase 3"]
    ph = ph[1:]
    gaps = [b[0] - a[0] for a, b in zip(ph, ph[1:])]
    assert gaps[0] == pytest.approx(gaps[1])  # one year and nine years get the same room
    assert ph[-1][0] < 0.9
    assert [m[1] for m in marks if m[1].startswith("+")] == ["+20 yr", "+30 yr", "+40 yr"]
    for x in (0.0, 0.2, 0.5, 0.7, 0.95, 1.0):  # positions and dates go both ways
        d = plantlife.date_at(proj, x, 50)
        assert plantlife.position_of(proj, d, 50) == pytest.approx(x, abs=2e-3)
    assert plantlife.years_at(proj, 1.0, 50) == pytest.approx(50)
    assert plantlife.day_text(172) == "Jun 21" and plantlife.mmdd_text("1015") == "Oct 15"


def test_point_cloud_settings_live_in_the_ifc_and_cull(proj):
    """Fen 261130: Points or Mesh, its settings, and leaving out the ground and what's high,
    kept in the IFC so they follow the file."""
    import numpy as np

    from ridge_core import panel, pointclouds

    el = proj.model.createIfcAnnotation(__import__("ifcopenshell").guid.new(), None, "Scan")
    assert pointclouds.view_params(el)["ShowAs"] == "points"
    pointclouds.set_view_param(proj, el, "ShowAs", "mesh")
    pointclouds.set_view_param(proj, el, "VoxelSize", 0.25)
    pointclouds.set_view_param(proj, el, "CullGround", True)
    pointclouds.set_view_param(proj, el, "MeshMaterial", "Bark")
    v = pointclouds.view_params(el)
    assert (
        v["ShowAs"] == "mesh" and v["VoxelSize"] == 0.25 and v["CullGround"] is True and v["MeshMaterial"] == "Bark"
    )
    with pytest.raises(ValueError):
        pointclouds.set_view_param(proj, el, "ShowAs", "cubes")
    keys = [f.key for f, _v in panel.point_cloud_options(proj, el).fields]
    assert keys.index("CullGround") < keys.index("ShowAs")  # (just under the list, then Points or Mesh)
    there = panel.point_cloud_options(proj, el, drawn_here=False)  # (0.42, QGIS: drawn in Blender only)
    assert there.fields == [] and there.lines[-1] == panel.POINT_CLOUD_IN_BLENDER
    xyz = np.array([[0, 0, 100.2], [0, 0, 105.0], [0, 0, 200.0], [0, 0, 99.5]], float)
    ground = np.array([100.0, 100.0, 100.0, np.nan])
    assert pointclouds.cull(xyz, ground, v).tolist() == [False, True, True, True]
    v["CullAbove"], v["AboveHeight"] = True, 50.0
    assert pointclouds.cull(xyz, ground, v).tolist() == [False, True, False, True]


def _plane(slope, drop, n=41, size=40.0):
    from scipy.spatial import Delaunay

    from ridge_core.terrain import Tin

    x, y = np.meshgrid(np.linspace(0, size, n), np.linspace(0, size, n))
    pts = np.column_stack([x.ravel(), y.ravel(), 100.7 + slope * x.ravel() - drop])
    return Tin(pts, Delaunay(pts[:, :2]).simplices, None)


def test_new_contours_are_the_ones_that_moved(proj, monkeypatch):
    """Fen 261201: New Contours showed "changed contours that didn't change, and unchanged
    contours that should have changed". A steep bank an inch-scale up or down keeps its contours
    where they were (not new); a flat field lowered a few inches moves them tens of feet (new)."""
    import numpy as np

    from ridge_core import newcontours

    def run(start, end, variance, moved=None):
        a, b = object(), object()
        monkeypatch.setattr(newcontours, "view_of", lambda p, sid, which: {(0, 0): a if which == "a" else b})
        monkeypatch.setattr(newcontours, "_surface", lambda el, grid: start if el is a else end)
        segs, _lev = newcontours.changed(proj, "base", "a", "b", None, 1.0, variance, moved)
        return float(np.linalg.norm(segs[:, 1, :2] - segs[:, 0, :2], axis=1).sum()) if len(segs) else 0.0

    ft = 0.3048 / proj.length_unit.metres
    # a steep bank (1:1) 7 inches lower: its contours 7 inches over; with Moved at least (2 ft) where they were
    assert run(_plane(1.0, 0.0), _plane(1.0, 7 / 12 * ft), 6 / 12 * ft, 2.0 * ft) == 0.0
    # 0.64.0 (Fen 261215: the old contour's thin band decides, Moved at least an option, off): they are new
    assert run(_plane(1.0, 0.0), _plane(1.0, 7 / 12 * ft), 6 / 12 * ft) > 0.0
    # a flat field (1%) 3 inches lower: its contours 25 ft over (0.18.6 left them out at 6")
    assert run(_plane(0.01, 0.0, size=400.0), _plane(0.01, 0.25 * ft, size=400.0), 1 / 12 * ft) > 300.0
    # nothing moved: nothing new
    assert run(_plane(0.01, 0.0, size=400.0), _plane(0.01, 0.0, size=400.0), 1 / 12 * ft) == 0.0


def test_slope_analysis_classes_with_hard_breaks(proj):
    """Fen 261201: Slope Analysis, breaks < 2, 2–5, 5–8.333, 8.333–10, 10–15, 15–25, 25–33, 33–50,
    > 50, each its color; a hard change as a slope passes a break; settable, kept in the IFC."""
    from ridge_core import panel, slope
    from ridge_core.hostsession import HostSession

    b = slope.breaks(proj)
    assert [slope.label(b, i) for i in range(len(b))] == [
        "< 2%", "2–5%", "5–8.333%", "8.333–10%", "10–15%", "15–25%", "25–33%", "33–50%", "> 50%"
    ]  # fmt: skip
    assert slope.classify([1.99, 2.0, 2.01, 8.4, 60.0], b).tolist() == [0, 1, 1, 3, 8]
    s = HostSession.__new__(HostSession)
    s.project, s.ifc_dirty = proj, False
    assert [i.name for i in s.slope.slope_items()][0] == "< 2%" and s.slope.slope_items()[0].note == "#fffaeb"
    # (0.105.12: the classes are a standard list, the outside review's R4: all through kept_*, as both apps call it)
    from ridge_core import listkinds

    kind = listkinds.get("slope_breaks")
    assert kind.eyes and not kind.renamable and panel.LABELS["slope_break_add"] and panel.TIPS["slope_break_add"]
    k = s.kept_add("slope_breaks", "slope_break_add")  # 75%
    assert slope.label(slope.breaks(proj), int(k)) == "50–75%" and s.ifc_dirty
    assert s.kept_set_option("slope_breaks", k, "colour", "#00ff00") == k
    assert slope.breaks(proj)[int(k)][1] == "#00ff00"
    k2 = s.kept_set_option("slope_breaks", "0", "upper", 3.0)  # (the row's id, wherever the break put it)
    assert slope.label(slope.breaks(proj), int(k2)) == "< 3%" and s.kept_options("slope_breaks", k2) is not None
    assert s.kept_remove("slope_breaks", k) is True
    assert len(slope.breaks(proj)) == 9
    with pytest.raises(ValueError, match="color"):
        s.slope.set_slope_break("1", "colour", "greenish")
    assert [f.key for f, _v in s.slope.slope_options("8").fields] == ["colour"]  # (the steepest: no break)
    assert panel.NOTE_HEADERS["slope_breaks"] == "Color"


def test_delete_a_phase_or_a_state_with_what_was_made_in_it(proj):
    """Fen 261201: "an option to delete phases ... And the states for that matter too"."""
    from ridge_core import plants, states
    from ridge_core.hostsession import HostSession

    s = HostSession.__new__(HostSession)
    s.project, s.ifc_dirty, s.sid = proj, False, states.BASE
    s.show = lambda: None
    s.has_pending_edits = lambda: False

    class Flat:
        def sample(self, xy):
            return [300.0] * len(xy)

    t = plants.add_species(proj, "Oak", botanical_name="Quercus alba")
    p2 = s.new_phase("Phase 2")
    el = plants.place_plant(proj, t, 1.0, 1.0, Flat(), sid=s.sid)
    it = s.new_state("Try")
    added = plants.place_plant(proj, t, 5.0, 5.0, Flat(), sid=it)
    states.mark_added_in_state(proj, added, it)
    added_id = added.GlobalId
    q = s.delete_state_question()
    assert "“Try”" in q and "1 thing added only there" in q
    assert s.delete_state() == phases.base_of(proj, p2)
    assert [x["name"] for x in states.states(proj) if x.get("phase") == p2] == ["Base"]
    with pytest.raises(RuntimeError):  # (added only in it: gone with it)
        proj.model.by_guid(added_id)
    with pytest.raises(ValueError, match="Base"):
        states.delete_state(proj, s.sid)
    q = s.delete_phase_question()
    assert "“Phase 2”" in q and "1 thing made in it" in q
    gid = el.GlobalId
    shown = s.delete_phase()
    assert p2 not in [x["id"] for x in phases.phases(proj)] and shown == "proposed"
    with pytest.raises(RuntimeError):
        proj.model.by_guid(gid)
    assert not [t for t in proj.model.by_type("IfcTask") if (t.Identification or "").endswith(p2)]


def test_deleting_one_iteration_keeps_those_made_from_it(proj):
    """Fen 261210: "When I deleted a design state iteration, it appeared to delete all three iterations at
    once": each new iteration is made from the one shown, so 2 was based on 1 and 3 on 2, and deleting 1
    took them all. Now only the one deleted goes; those made from it stay, still showing what it added."""
    from ridge_core import plants, states
    from ridge_core.hostsession import HostSession

    s = HostSession.__new__(HostSession)
    s.project, s.ifc_dirty, s.sid = proj, False, states.BASE
    s.show = lambda: None
    s.has_pending_edits = lambda: False

    class Flat:
        def sample(self, xy):
            return [300.0] * len(xy)

    t = plants.add_species(proj, "Oak", botanical_name="Quercus alba")
    base = s.sid
    one = s.new_state("Iteration 1")
    in_one = plants.place_plant(proj, t, 5.0, 5.0, Flat(), sid=one)
    states.mark_added_in_state(proj, in_one, one)
    moved = plants.place_plant(proj, t, 9.0, 9.0, Flat(), sid=base)
    states.move(proj, moved, one, (12.0, 12.0, 300.0))
    two = s.new_state("Iteration 2")  # made while Iteration 1 was shown: based on it
    three = s.new_state("Iteration 3")  # and this on Iteration 2
    q = s.delete_state_question(one)
    assert "“Iteration 1”" in q and "based on it" not in q
    s.sid = one
    assert s.delete_state() == base
    names = [x["name"] for x in states.states(proj)]
    assert "Iteration 1" not in names and "Iteration 2" in names and "Iteration 3" in names
    assert states.visible(proj, in_one, two) and states.visible(proj, in_one, three)  # still there in 2 and 3
    assert tuple(states.position(proj, moved, three))[:2] == (12.0, 12.0)  # still moved
    assert not states.visible(proj, in_one, base)
    assert next(x["parent"] for x in states.states(proj) if x["id"] == two) == base


def test_contours_overlay_where_the_terrain_differs(proj, monkeypatch):
    """Fen 261201: Contours Overlay, another terrain's contours over this one (drawn where it
    differs from the one shown: elsewhere they'd lie on the normal contours)."""
    from ridge_core import newcontours, terrain

    a, b, same = object(), object(), object()
    surf = {a: _plane(0.01, 0.0, size=400.0), same: _plane(0.01, 0.0, size=400.0)}
    monkeypatch.setattr(newcontours, "view_of", lambda p, sid, which: {(0, 0): a, (1, 0): same})
    monkeypatch.setattr(terrain, "terrain_view", lambda p, sid, kind: {(0, 0): b, (1, 0): same})
    monkeypatch.setattr(newcontours, "_surface", lambda el, grid: surf[el])
    segs, lev = newcontours.overlay(proj, "base", "existing", None, 1.0)
    assert len(segs) and np.allclose(lev + proj.origin[2], np.round(lev + proj.origin[2]))
    monkeypatch.setattr(terrain, "terrain_view", lambda p, sid, kind: {(0, 0): a, (1, 0): same})
    assert len(newcontours.overlay(proj, "base", "existing", None, 1.0)[0]) == 0  # the same terrain: nothing


def test_a_layer_with_a_one_point_line_imports_as_context(proj):
    """Fen 261201: adding a new layer as context stopped with GEOS's "point array must contain 0 or
    >1 elements" (a line of a single point, or one point twice): the rest of the layer comes in."""
    import shapely

    from ridge_core.intake import context

    class Flat:
        def sample(self, xy):
            return np.full(len(xy), 300.0)

    e, n, _ = proj.origin
    geoms = [
        shapely.LineString([(e + 1, n + 1), (e + 50, n + 1)]),
        shapely.LineString([(e + 5, n + 5), (e + 5, n + 5)]),  # one point twice
        shapely.Polygon([(e + 9, n + 9)] * 4),  # a polygon with no area
    ]
    els = context.import_layer(proj, geoms, [{"a": 1}, {"a": 2}, {"a": 3}], "Drawn", {"a": "int"}, grade=Flat())
    assert len(els) == 3 and all(el.Representation is not None for el in els)


def test_a_stored_one_point_line_reads_back(proj):
    """Fen 261201 (0.18.8 still): a context line of one point already in the IFC (0.18.7 stored
    three in "90 Perc Schematic") stopped every layer drawing after it, the terrain too."""
    import shapely

    from ridge_core import context_read
    from ridge_core.intake import context

    class Flat:
        def sample(self, xy):
            return np.full(len(xy), 300.0)

    e, n, _ = proj.origin
    el = context.write_feature(
        proj, shapely.LineString([(e + 1, n + 1), (e + 9, n + 1)]), {}, "Drawn", {}, grade=Flat()
    )
    curve = el.Representation.Representations[0].Items[0].Elements[0]
    curve.Points.CoordList = [curve.Points.CoordList[0]]  # (as 0.18.7 wrote it)
    curve.Segments = None
    g = context_read.feature_geometry_map(proj, el)
    assert g.geom_type == "Point"


def test_bloom_colour_and_bloom_and_fruiting_dates(proj):
    """Fen 261202: "Bloom color (a color picker), Bloom Date range ..., Fruiting Date range (a date
    like the other dates, start and end, range)": on a plant, kept in the IFC, empty unless given."""
    from ridge_core import panel, plants

    oak = plants.add_species(proj, "Quercus alba", "Quercus alba")
    for k in ("BloomColour", "BloomStart", "BloomEnd", "FruitStart", "FruitEnd"):
        assert plantlife.value(proj, oak, k)[0] == ""
    plantlife.set_value(proj, oak, "BloomColour", "E07A9A")
    plantlife.set_value(proj, oak, "BloomStart", "Apr 20")
    plantlife.set_value(proj, oak, "BloomEnd", "5/15")
    plantlife.set_value(proj, oak, "FruitStart", "0901")
    plantlife.set_value(proj, oak, "FruitEnd", "Oct 15")
    assert plantlife.value(proj, oak, "BloomColour") == ("#e07a9a", False)
    assert plantlife.value(proj, oak, "BloomStart") == ("0420", False)
    assert plantlife.value(proj, oak, "FruitEnd") == ("1015", False)
    with pytest.raises(ValueError, match="isn't a color"):
        plantlife.set_value(proj, oak, "BloomColour", "pinkish")
    fields = dict((f.key, (f, v)) for f, v in panel.life_fields(proj, oak))
    assert fields["BloomColour"][0].type == "color" and fields["BloomColour"][1] == "#e07a9a"
    assert fields["BloomStart"][1] == "Apr 20" and fields["FruitStart"][1] == "Sep 1"
    assert "(default)" not in fields["FruitEnd"][0].label
    blank = plants.add_species(proj, "Acer rubrum", "Acer rubrum")
    assert dict((f.key, v) for f, v in panel.life_fields(proj, blank))["BloomStart"] == ""


def test_a_bloom_colour_from_blenders_picker():
    """0.20.1: Blender's color picker gives (r, g, b) from 0 to 1; it's kept as #rrggbb like QGIS's."""
    from ridge_core import plantlife

    assert plantlife.parse_colour((1.0, 0.0, 0.5)) == "#ff0080"
    assert plantlife.parse_colour("E07A9A") == "#e07a9a"
    with pytest.raises(ValueError):
        plantlife.parse_colour("pink")


def test_growth_follows_fens_s_curve():
    """Fen 261202 (a textbook growth curve: "their growth isn't linear"): slow at first (lag), fast
    in the middle (log), slowing (diminishing), then steady (stationary)."""
    from ridge_core import plantlife

    c = plantlife.curve
    assert c(0.0) == 0.0 and c(1.0) == pytest.approx(1.0)
    assert c(0.15) < 0.1  # lag
    assert c(0.5) - c(0.35) > 3 * (c(0.15) - c(0.0))  # the steep middle
    assert c(0.8) > 0.95  # nearly stationary
    assert all(c(a) <= c(b) for a, b in zip(np.linspace(0, 1, 50), np.linspace(0, 1, 50)[1:], strict=False))
    # planted part-way along: starts at its planted size (0), reaches its mature size at its mature age
    assert plantlife.growth(5.0, 5.0, 100.0) == 0.0 and plantlife.growth(100.0, 5.0, 100.0) == pytest.approx(1.0)
    assert plantlife.growth(20.0, 5.0, 100.0) < plantlife.growth(50.0, 5.0, 100.0) - 0.3


def test_trees_shrubs_forbs_grasses_and_fall_colour(proj):
    """Fen 261202: the types are Trees, Shrubs, Forbs and Grasses (a Perennial before is a Forb);
    a fall color (brown unless given) shows the weeks before the leaves fall; bloom and fruit in
    their dates."""
    from ridge_core import landfx_dwg

    assert plantlife.TYPES == ("Tree", "Shrub", "Forb", "Grass")
    yarrow = plants.add_species(proj, "Yarrow", botanical_name="Achillea millefolium")
    proj._set_pset(yarrow, "Ridge_PlantType", {"RidgeType": "Perennial"})  # (a file from before 0.21)
    assert plants.plant_type(yarrow) == "Forb"
    assert landfx_dwg.category_type("Ferns/Grasses", "", "Athyrium filix-femina") == "Forb"
    assert landfx_dwg.category_type("Ferns/Grasses", "", "Panicum virgatum") == "Grass"
    assert plantlife.value(proj, yarrow, "FallColour") == (plantlife.BROWN, True)
    plantlife.set_value(proj, yarrow, "BloomStart", "0601")
    plantlife.set_value(proj, yarrow, "BloomEnd", "0731")
    plantlife.set_value(proj, yarrow, "FallColour", "#c0392b")
    assert plantlife.value(proj, yarrow, "FallColour") == ("#c0392b", False)

    class Flat:
        def sample(self, xy):
            return [300.0] * len(xy)

    el = plants.place_plant(proj, yarrow, 0.0, 0.0, Flat(), sid=states.BASE)
    on = plantlife.state(proj, el, datetime.date(2030, 6, 1), day=200)  # Jul 19
    assert on["bloom"] and on["leaves"] and not on["fall"] and not on["fruit"]
    late = plantlife.state(proj, el, datetime.date(2030, 6, 1), day=280)  # Oct 7, leaf fall Oct 15
    assert late["fall"] and late["leaves"] and not late["bloom"]


def test_plant_dates_are_month_and_day_pickers():
    """Fen 261203: "the inputs for all the date items are just a text box, dont format for date or have
    a date picker"."""
    from ridge_core import panel

    f = next(f for f in panel.FIELDS["Plant"] if f.key == "LeafOut")
    assert f.type == "date"
    assert panel.date_parts("May 15") == (5, 15) and panel.date_parts("0515") == (5, 15)
    assert panel.date_parts("") == (0, 0)
    assert panel.date_value(5, 15) == "0515"
    assert panel.date_value(2, 31) == "0228"  # (kept within its month)
    assert panel.date_value(0, 9) == ""  # no month: none


def test_believable_test_values_differ_by_species(proj):
    """Fen 261203: a test feature under Advanced: "assign random believable values to plants. That would
    just give different plant species different somewhat believable bloom dates, colors, leaf fall dates"."""
    oak = plants.add_species(proj, "Oak", botanical_name="Quercus alba")
    plants.set_plant_type(proj, oak, "Tree")
    holly = plants.add_species(proj, "Holly", botanical_name="Ilex")
    plants.set_plant_type(proj, holly, "Shrub")
    assert plantlife.assign_test_values(proj, seed=3) == 2
    a = {k: v[0] for k, v in plantlife.values(proj, oak).items()}
    b = {k: v[0] for k, v in plantlife.values(proj, holly).items()}
    assert a["BloomColour"] and b["BloomColour"] and a["LeafFall"] and a["FruitStart"]
    assert plantlife.day_of_year(a["BloomEnd"]) > plantlife.day_of_year(a["BloomStart"])
    assert 25 * 0.3048 / proj.length_unit.metres <= a["MatureHeight"] <= 80 * 0.3048 / proj.length_unit.metres
    assert a != b


def test_the_timeline_typed_in(proj):
    """Fen 261203: "over each slider, can there be a manual input. So for years, like an input for the
    years and then a pulldown for which phase its relative to. For season, just a date selector"."""
    from ridge_core.hostsession import HostSession

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = proj, "base"
    v = s.timeline.timeline_view()
    assert [n for _p, n in v["phases"]] == ["Existing", "Proposed"]
    s.timeline.set_timeline_years(10, after=v["phases"][1][0])
    v = s.timeline.timeline_view()
    assert v["after"] == v["phases"][1][0] and v["years"] == pytest.approx(10, abs=0.1)
    s.timeline.set_season_date(10, 20)
    assert s.timeline.timeline_view()["season_text"].startswith("Oct 20")


def test_a_season_comes_and_goes_by_degrees(proj):
    """Fen 261204: the leaves "fade by unevenly removing small splotches" rather than all at once.
    amounts() says how much of each is on, and never disagrees with at()'s yes or no."""
    oak = plants.add_species(proj, "Oak", botanical_name="Quercus alba")
    plants.set_plant_type(proj, oak, "Tree")
    g = states.finished_grade(proj) if hasattr(states, "finished_grade") else None

    class Flat:
        def sample(self, pts):
            return [0.0 for _ in pts]

    el = plants.place_plant(proj, oak, 1.0, 1.0, g or Flat())
    plantlife.set_value(proj, oak, "BloomStart", "0501")
    plantlife.set_value(proj, oak, "BloomEnd", "0520")
    pr = plantlife.prepare(proj, [el])[0]
    when = datetime.date(2030, 7, 1)
    seen = []
    for day in range(1, 366):
        a, yes = plantlife.amounts(pr, day), plantlife.at(pr, when, day)
        assert (a["leaves"] > 0) == yes["leaves"], day
        assert (a["fall"] > 0) == yes["fall"], day
        assert (a["bloom"] > 0) == yes["bloom"], day
        assert all(0.0 <= v <= 1.0 for v in a.values())
        seen.append(a)
    out, fall = plantlife.day_of_year("0515"), plantlife.day_of_year("1015")
    assert seen[out - 1]["leaves"] < seen[out + 5]["leaves"] < seen[out + 20]["leaves"] == 1.0  # opening
    assert seen[fall - 30]["fall"] == 0.0 and seen[fall - 30]["leaves"] == 1.0  # summer
    assert 0 < seen[fall - 20]["fall"] < 1.0 and seen[fall - 20]["leaves"] == 1.0  # turning first
    assert seen[fall - 4]["fall"] == 1.0 and 0 < seen[fall - 4]["leaves"] < 1.0  # then dropping
    assert seen[fall]["leaves"] == 0.0  # down on its Leaf fall day
    assert plantlife.amounts(pr, 200, dead=True) == {"leaves": 0.0, "fall": 0.0, "bloom": 0.0, "fruit": 0.0}
    assert seen[200]["fruit"] == 1.0  # (no fruiting dates: as its model came)


def test_no_two_plants_quite_alike_and_always_the_same():
    """Fen 261204: a random turn and a size variation "so the trees don't look like copies"; each
    plant's stays with it (from its GlobalId: nothing stored, the same on every computer)."""
    import ifcopenshell.guid

    ids = [ifcopenshell.guid.new() for _ in range(2000)]
    v = np.array([plantlife.variation(g) for g in ids])
    assert [plantlife.variation(g) for g in ids[:50]] == [tuple(r) for r in v[:50].tolist()]  # the same again
    assert 0.0 <= v[:, 0].min() and v[:, 0].max() < 1.0 and -1.0 <= v[:, 1].min() and v[:, 1].max() <= 1.0
    assert abs(v[:, 0].mean() - 0.5) < 0.05 and abs(v[:, 1].mean()) < 0.06  # spread evenly
    assert v[:, 0].std() > 0.25 and v[:, 1].std() > 0.5
    sizes = [plantlife.varied_size(g, 15) for g in ids]
    assert 0.85 <= min(sizes) < 0.87 and 1.13 < max(sizes) <= 1.15
    assert plantlife.varied_size(ids[0], 0) == 1.0


def test_an_evergreen_has_no_leaf_dates(proj):
    """Fen 261204: "Can the leaf out and fall dates both be 0 for evergreen?" Leaving a leaf date
    empty (or 0) makes the kind an evergreen: leaves all year, no fall color. The old way (both the
    same day) still is one; picking a date gives it its seasons back."""
    pine = plants.add_species(proj, "Pine", botanical_name="Pinus strobus")
    plants.set_plant_type(proj, pine, "Tree")

    class Flat:
        def sample(self, pts):
            return [0.0 for _ in pts]

    el = plants.place_plant(proj, pine, 1.0, 1.0, Flat())
    when = datetime.date(2030, 7, 1)

    def year():
        pr = plantlife.prepare(proj, [el])[0]
        return [plantlife.at(pr, when, d) for d in (15, 150, 285, 350)], [plantlife.amounts(pr, d) for d in (15, 285)]

    assert [s["leaves"] for s in year()[0]] == [False, True, True, False]  # as its type: May 15 to Oct 15
    for empty in ("", 0, "0", "0000", None):
        plantlife.set_value(proj, pine, "LeafOut", "0601")
        plantlife.set_value(proj, pine, "LeafOut", empty)
        assert plantlife.value(proj, pine, "LeafOut") == (plantlife.NO_DATE, False)
    plantlife.set_value(proj, pine, "LeafFall", "")
    states_, amounts_ = year()
    assert all(s["leaves"] and not s["fall"] for s in states_)
    assert all(a["leaves"] == 1.0 and a["fall"] == 0.0 for a in amounts_)
    assert plantlife.leaves_out(proj, pine, 15)
    from ridge_core import panel

    assert panel.date_parts(plantlife.value(proj, pine, "LeafOut")[0]) == (0, 0)  # shown empty
    assert plantlife.mmdd_text(plantlife.NO_DATE) == ""
    plantlife.set_value(proj, pine, "LeafOut", "0401")  # one date alone: still an evergreen
    assert all(s["leaves"] for s in year()[0])
    plantlife.set_value(proj, pine, "LeafFall", "1101")
    assert [s["leaves"] for s in year()[0]] == [False, True, True, False]
    plantlife.set_value(proj, pine, "LeafFall", "0401")  # the old way: both the same day
    assert all(s["leaves"] for s in year()[0])
    # a whole type evergreen, by its defaults
    plantlife.set_type_default(proj, "Shrub", "LeafOut", "")
    plantlife.set_type_default(proj, "Shrub", "LeafFall", 0)
    holly = plants.add_species(proj, "Holly", botanical_name="Ilex opaca")
    plants.set_plant_type(proj, holly, "Shrub")
    assert (
        plantlife.leaves_out(proj, holly, 15)
        and plantlife.type_defaults(proj, "Shrub")["LeafOut"] == plantlife.NO_DATE
    )


def test_randomize_each_species_around_its_types_defaults(proj):
    """Fen 261204: under Planting's Advanced, "an option to randomize the values per species ... say
    within +/-20% or the colors would be random", to fill a model with data for testing."""
    kinds = {}
    for name, kind in (("Oak", "Tree"), ("Maple", "Tree"), ("Holly", "Shrub"), ("Aster", "Forb")):
        t = plants.add_species(proj, name, botanical_name=f"{name} testii")
        plants.set_plant_type(proj, t, kind)
        kinds[name] = (t, kind)
    plantlife.set_type_default(proj, "Shrub", "LeafOut", "")  # shrubs here are evergreen
    assert plantlife.vary_from_defaults(proj, 20.0, seed=7) == 4
    seen = {}
    for name, (t, kind) in kinds.items():
        d, v = plantlife.type_defaults(proj, kind), plantlife.values(proj, t)
        for key in ("MatureHeight", "MatureSpread", "MatureAge", "DeathAge", "PlantedHeight", "PlantedAge"):
            assert not v[key][1] and 0.8 * d[key] - 1e-9 <= v[key][0] <= 1.2 * d[key] + 1e-9, (name, key)
        for key in ("FallColour", "BloomColour", "FruitColour"):
            assert v[key][0].startswith("#") and len(v[key][0]) == 7
        assert v["BloomStart"][0] and v["BloomEnd"][0]  # (made up: the types have none)
        if kind == "Shrub":
            assert v["LeafOut"][1] and plantlife.leaves_out(proj, t, 15)  # still evergreen
        else:
            off = plantlife.day_of_year(v["LeafOut"][0]) - plantlife.day_of_year(d["LeafOut"])
            assert not v["LeafOut"][1] and abs(off) <= 12
        seen[name] = (round(v["MatureHeight"][0], 3), v["LeafFall"][0], v["BloomColour"][0])
    assert seen["Oak"] != seen["Maple"]  # each species its own
    again = {n: plantlife.value(proj, t, "MatureHeight")[0] for n, (t, _k) in kinds.items()}
    plantlife.vary_from_defaults(proj, 20.0, seed=8)
    assert {n: plantlife.value(proj, t, "MatureHeight")[0] for n, (t, _k) in kinds.items()} != again


def test_a_plants_season_is_said_in_words(proj):
    """Fen 261204: "it doesn't seem like the bloom times are working but it's hard to debug". A
    species' and a plant's options say what it is doing on the season's day, with its dates."""
    cherry = plants.add_species(proj, "Cherry", botanical_name="Prunus serrulata")
    plants.set_plant_type(proj, cherry, "Tree")

    class Flat:
        def sample(self, pts):
            return [0.0 for _ in pts]

    el = plants.place_plant(proj, cherry, 1.0, 1.0, Flat())
    pr = plantlife.prepare(proj, [el])[0]
    when = datetime.date(2030, 7, 1)

    def said(mmdd):
        day = plantlife.day_of_year(mmdd)
        return plantlife.season_said(plantlife.prepare(proj, [el])[0], plantlife.at(pr_now(), when, day), day)

    def pr_now():
        return plantlife.prepare(proj, [el])[0]

    assert "no bloom dates" in said("0510") and "no leaves (out" in said("0510")
    plantlife.set_value(proj, cherry, "BloomStart", "0425")
    plantlife.set_value(proj, cherry, "BloomEnd", "0512")
    text = said("0510")  # in bloom on bare branches, five days before its leaves
    assert (
        text.startswith("On ") and "no leaves (out" in text and "in bloom (" in text and "no fruiting dates" in text
    )
    assert "not in bloom (" in said("0601") and "in leaf (leaves fall" in said("0601")
    assert "in fall color" in said("1010")
    plantlife.set_value(proj, cherry, "LeafOut", "")
    assert "evergreen" in said("0110")
    del pr


def test_phases_and_states_as_lists(proj):
    """Fen 261210: under General, Phases and Design states as lists: reordered, one ticked, their options below."""
    import pytest as _pt

    from ridge_core import panel, phases, states
    from ridge_core.hostsession import HostSession

    s = HostSession.__new__(HostSession)
    s.project, s.ifc_dirty, s.sid = proj, False, states.BASE
    s.show = lambda: None
    s.has_pending_edits = lambda: False
    s.timeline.timeline_pos = None
    assert {"phases", "states"} <= set(panel.section("general").rows)
    first = [it.id for it in s.phase_items()]
    p3 = s.new_phase("Phase 3")
    items = s.phase_items()
    assert [it.id for it in items] == first + [p3] and [it.on for it in items].count(True) == 1 and items[-1].on
    with _pt.raises(ValueError, match="starts from"):  # Phase 3 starts from the one before it
        s.move_in_list("phases", p3, -1)
    s.set_phase_option(p3, "start", phases.SURVEY)
    assert s.move_in_list("phases", p3, -1) and [it.id for it in s.phase_items()][-2] == p3
    assert s.rename_phase(p3, "Early works") and phases.phase(proj, p3)["name"] == "Early works"
    fields = dict((f.key, v) for f, v in s.phase_options(p3).fields)
    assert fields["start"] == phases.SURVEY
    one = s.new_state("Try A")
    two = s.new_state("Try B")  # made from Try A: indented under it
    s.sid = one
    s.new_state("Try C")  # made from Try A too
    rows = s.state_items()
    assert [r.name for r in rows] == ["Base", "Try A", "Try B", "Try C"]
    assert (
        rows[0].prefix == "" and rows[1].prefix == "↳ " and rows[2].prefix.endswith("↳ ") and len(rows[2].prefix) > 2
    )
    assert [r.on for r in rows].count(True) == 1
    assert s.move_in_list("states", two, 1)  # Try B after Try C (made from the same)
    assert [r.name for r in s.state_items()] == ["Base", "Try A", "Try C", "Try B"]
    assert s.rename_state(two, "Try B2") and not s.rename_state(states.base_of_state(proj, one), "X")
    s.use_state(one)
    assert s.sid == one and ("promote", panel.LABELS["promote"]) in s.state_options(one).buttons


def test_new_contours_tie_in_to_the_old_ones(proj, monkeypatch):
    """0.64.0 (Fen 261214: "ideally the new contours that get exported back should fit tight to the original survey
    contours"; 261215: "lets try your idea!"): a pad cut into a slope. Each new contour piece leaves the old
    contour of its level and comes back to it: both its ends lie on the old line (within a hair), the old line
    itself is never drawn again, and there are no scraps."""
    import shapely

    from ridge_core import newcontours
    from ridge_core.terrain import Tin
    from scipy.spatial import Delaunay

    x, y = np.meshgrid(np.linspace(0, 80, 161), np.linspace(0, 80, 161))
    x, y = x.ravel(), y.ravel()
    z0 = 100.2 + 0.1 * x
    pad = np.clip(1.0 - np.maximum(np.abs(x - 40) - 8, np.abs(y - 40) - 8).clip(0) / 6.0, 0, 1)
    z1 = z0 * (1 - pad) + 104.2 * pad  # (a level pad at 104.2, 1:6 slopes back to the ground)
    tri = Delaunay(np.column_stack([x, y])).simplices
    a_t, b_t = Tin(np.column_stack([x, y, z0]), tri, None), Tin(np.column_stack([x, y, z1]), tri, None)
    a, b = object(), object()
    monkeypatch.setattr(newcontours, "view_of", lambda p, sid, which: {(0, 0): a if which == "a" else b})
    monkeypatch.setattr(newcontours, "_surface", lambda el, grid: a_t if el is a else b_t)
    ft = 0.3048 / proj.length_unit.metres
    segs, lev = newcontours.changed(proj, "base", "a", "b", None, 1.0, 1 / 12 * ft)
    assert len(segs)
    from ridge_core.terrain import contour_segments

    old_s, old_l = contour_segments(a_t.points, a_t.triangles, 1.0, (-proj.origin[2]) % 1.0)
    for level in np.unique(np.round(lev, 6)):
        old = shapely.multilinestrings(newcontours.joined(old_s[np.abs(old_l - level) < 1e-6]))
        for line in newcontours.joined(segs[np.abs(lev - level) < 1e-6]):
            assert line.length >= newcontours.MIN_PIECE_FT * ft
            ends = shapely.points(np.asarray(line.coords)[[0, -1], :2])
            assert float(shapely.distance(old, ends).max()) < 0.1 * ft  # (its tie-ins: on the old line)
            mid = line.interpolate(0.5, normalized=True)
            assert old.is_empty or old.distance(mid) > 0.1 * ft  # (it is the new line, not the old one again)
