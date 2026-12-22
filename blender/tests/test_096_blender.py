"""0.96.0 (Fen 261219: "When I set I am in Hardscape and click the option to 'draw a curve first', the curve is placed
in blender, but it never connects to the hardscape list. This seems to be happening in Blender a lot, can you check
that in all lists the add in blender options are working?"): every way a Blender list's + draws or takes a shape puts
the new item in its list at once, and picks it."""

import bpy
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)

SQUARE = [(10.0, 10.0), (40.0, 10.0), (40.0, 40.0), (10.0, 40.0)]
PATH = [(10.0, 10.0), (40.0, 12.0), (70.0, 30.0)]


def _curve(points, closed, sc):
    cu = bpy.data.curves.new("Drawn by hand", "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for q, (x, y) in zip(sp.points, points):
        q.co = (x * sc, y * sc, 0.0, 1.0)
    sp.use_cyclic_u = closed
    obj = bpy.data.objects.new("Drawn by hand", cu)
    bpy.context.scene.collection.objects.link(obj)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj


@pytest.mark.parametrize(
    "into, pts, closed, key",
    [
        ("HARDSCAPE", SQUARE, True, "hardscape"),
        ("HARDSCAPE_LINE", PATH, False, "hardscape"),  # (the one Fen found)
        ("PLANTING", SQUARE, True, "planting_areas"),
        ("ANALYSIS", SQUARE, True, "analyses"),
        ("AREA", SQUARE, True, "operations"),
        ("LINEAR", PATH, False, "operations"),
    ],
)
def test_every_drawing_lands_in_its_list(opened, into, pts, closed, key):  # noqa: F811
    from ridge_blender import draw_tool, lists

    before = {it.id for it in lists.items(key)}
    said = draw_tool.commit(bpy.context, into, list(pts), closed)
    lists.sync()
    new = [it.id for it in lists.items(key) if it.id not in before]
    assert len(new) == 1, (into, said)
    assert lists.current(key) == new[0], (into, "picked")


@pytest.mark.parametrize(
    "op, kwargs, pts, closed, key",
    [
        ("add_hardscape", {"shape": "Linear", "follows": ""}, PATH, False, "hardscape"),
        ("add_hardscape", {"shape": "Area", "follows": ""}, SQUARE, True, "hardscape"),
        ("add_hardscape", {"shape": "Stairs", "follows": ""}, PATH[:2], False, "hardscape"),
        ("add_planting_area", {}, SQUARE, True, "planting_areas"),
    ],
)
def test_every_add_from_the_selected_curve_lands_in_its_list(opened, op, kwargs, pts, closed, key):  # noqa: F811
    from ridge_blender import lists

    s = opened
    _curve(pts, closed, s.scale)
    before = {it.id for it in lists.items(key)}
    assert getattr(bpy.ops.ridge, op)(**kwargs) == {"FINISHED"}
    lists.sync()
    new = [it.id for it in lists.items(key) if it.id not in before]
    assert len(new) == 1, op
    assert lists.current(key) == new[0], (op, "picked")


@pytest.mark.parametrize(
    "key, how",
    [
        ("plans", "plan_selected"),
        ("ponds", "pond_selected"),
        ("seasons", "snow_pile_selected"),
        ("work_areas", "work_area_set_new"),
    ],
)
def test_every_standard_list_takes_the_selected_shape(opened, key, how):  # noqa: F811
    from ridge_blender import lists
    from ridge_blender.ridge_core import snow

    s = opened
    _curve(SQUARE, True, s.scale)
    before = {it.id for it in lists.items(key)}
    if key == "work_areas":
        assert bpy.ops.ridge.work_area_set() == {"FINISHED"}
    else:
        assert bpy.ops.ridge.kept_add(key=key, how=how) == {"FINISHED"}
    lists.sync()
    if key == "seasons":  # (its rows are fixed: the pile area is kept with Snow)
        assert len(snow.settings(s.project)["PileAreas"]) == 1
        return
    new = [it.id for it in lists.items(key) if it.id not in before]
    assert len(new) == 1, key


def test_snow_is_cut_by_the_section_and_the_rest_shows_faintly(opened):  # noqa: F811
    """Fen 261219: "snow should be cut with section, similar to soils"; "re sections would it be possible to, like
    plans, have a "show the rest" option with an opacity and distance"."""
    from ridge_blender import lists, section_solid, snow_view

    s = opened
    lists.set_option("seasons", "snow", "On", True)
    s.timeline.set_season_date(1, 20)
    [snow] = snow_view.build(s)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=200.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    from ridge_blender import stage

    stage.update(s)
    cut = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY
           and o.get(section_solid.SOURCE) == snow.name]  # fmt: skip
    assert cut and snow.hide_viewport  # (the snow sliced like the terrain, its original switched off)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.GHOST]
    lists.set_option("sections", guid, "ghost", True)
    lists.set_option("sections", guid, "ghost_opacity", 30.0)
    ghosts = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.GHOST]
    assert ghosts and any(o.get(section_solid.SOURCE) == snow.name for o in ghosts)
    assert all(abs(g.color[3] - 0.3) < 1e-6 for g in ghosts)
    lists.set_option("sections", guid, "ghost", False)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.GHOST]


def test_the_top_rows_year_season_then_the_switches(opened):  # noqa: F811
    """Fen 261219: "move section and work area to the next line, and add plan. And where they were, on the other half
    of the years row, add a seasons row": Year and the season's month and day on one row; Section, Work Area and Plan
    on the next; the month typed there is the season everywhere."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui
    from ridge_blender.ridge_core import panel, plantlife

    class Rows(_Layout):
        def _call(self, name, *a, **k):
            out = super()._call(name, *a, **k)
            if name in ("row", "split"):
                self.log.append(("row",))
            elif name == "prop":
                self.log.append(("prop", a[1]))
            return Rows(self.log) if isinstance(out, _Layout) else out

    bpy.context.window_manager.ridge_tab = "general"
    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                          region=SimpleNamespace(width=300))  # fmt: skip
    ui.RIDGE_PT_bar.draw(SimpleNamespace(layout=Rows(log)), ctx)
    props = [x[1] for x in log if x[0] == "prop"]
    i = props.index("ridge_tl_years")
    # (0.97.0: the season a slider, half the row)
    assert props[i : i + 5] == ["ridge_tl_years", "ridge_season", "ridge_sections_on", "ridge_work_area_on",
                                "ridge_plans_on"]  # fmt: skip
    at = {p: n for n, x in enumerate(log) if x[0] == "prop" for p in [x[1]]}
    rows_between = sum(1 for x in log[at["ridge_season"] : at["ridge_sections_on"]] if x[0] == "row")
    assert rows_between >= 1  # (the switches on a row of their own)
    sc = bpy.context.scene
    sc.ridge_season_month = "1"
    sc.ridge_season_day = 20
    assert opened.timeline.season_day == plantlife.day_of_year("0120")
    sc.ridge_plans_on = True
    sc.ridge_plans_on = False


def test_the_terrain_by_material_and_by_the_season(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261219: "Terrain > Texture should be a pull down: None, Set materials, By Season, each season a material";
    "are materials easy to make sure they are scaled"; "the material tiling repeats ... break up tiling": Ridge's
    textures are ready-made materials (their repeats broken up), any material of the .blend can be chosen (the
    terrain gets a UV map in metres), and each season takes a material: an own one switches on its day."""
    from test_095_blender import _library

    from ridge_blender import textures_view
    from ridge_blender.ridge_core import textures

    _library(tmp_path, monkeypatch)
    s = opened
    sc = bpy.context.scene
    mine = bpy.data.materials.new("Office lawn")
    sc.ridge_terrain_texture = "material"
    lawn = bpy.data.materials["Ridge Texture lawn"]
    kinds = {n.bl_idname for n in lawn.node_tree.nodes}
    assert {"ShaderNodeTexVoronoi", "ShaderNodeVectorRotate"} <= kinds  # (anti-tiling: two layers of patches)
    assert sum(1 for n in lawn.node_tree.nodes if n.bl_idname == "ShaderNodeTexVoronoi") == 4
    assert sum(1 for n in lawn.node_tree.nodes if n.bl_idname == "ShaderNodeTexImage") >= 5
    sc.ridge_anti_tiling = False
    assert not textures.anti_tiling(s.project)
    plain = bpy.data.materials["Ridge Texture lawn"].node_tree.nodes
    assert not any(n.bl_idname == "ShaderNodeTexVoronoi" for n in plain)
    sc.ridge_anti_tiling = True
    sc.ridge_terrain_look = textures.OWN + "Office lawn"
    assert textures.terrain(s.project) == "material:Office lawn"
    terrain = [o for o in bpy.data.objects
               if str(o.get("ridge_kind") or "").startswith("terrain") and o.type == "MESH"]  # fmt: skip
    assert terrain and all(o.data.materials[0] == mine for o in terrain)
    o = terrain[0]
    uv = o.data.uv_layers[textures_view.UV_NAME]
    import numpy as np

    have = np.empty(len(o.data.loops) * 2, np.float32)
    uv.data.foreach_get("uv", have)
    co = np.array([o.data.vertices[o.data.loops[i].vertex_index].co[:2] for i in range(2)])
    span_bu = np.linalg.norm(co[1] - co[0])
    span_uv = np.linalg.norm(have[2:4] - have[0:2])
    assert span_uv == pytest.approx(span_bu / s.scale * s.project.length_unit.metres, rel=1e-3)  # (metres)
    # Texture none, then Material again: the material last chosen comes back
    sc.ridge_terrain_texture = "NONE"
    assert textures.terrain(s.project) == ""
    sc.ridge_terrain_texture = "material"
    assert textures.terrain(s.project) == "material:Office lawn"
    # by the season: the summer's look an own material, switching on its day; Ridge's own blend
    sc.ridge_terrain_texture = "season"
    sc.ridge_season_look_greenup = textures.OWN + "Office lawn"
    assert textures.season_settings(s.project)["GreenUpLook"] == "material:Office lawn"
    sc.ridge_season_month, sc.ridge_season_day = "7", 15
    assert all(o.data.materials[0] == mine for o in terrain)
    sc.ridge_season_month, sc.ridge_season_day = "10", 13  # (a week before leaf fall: no blend from an own one)
    assert all(o.data.materials[0] == mine for o in terrain)
    sc.ridge_season_month, sc.ridge_season_day = "10", 25
    assert all(o.data.materials[0].name == textures_view.SEASON_MAT for o in terrain)
    assert list(bpy.data.materials[textures_view.SEASON_MAT]["ridge_order"]) == ["leaf_litter"]
    sc.ridge_season_month, sc.ridge_season_day = "11", 5  # (five days before dormant: Ridge's two blend)
    assert list(bpy.data.materials[textures_view.SEASON_MAT]["ridge_order"]) == ["dormant", "leaf_litter"]
    sc.ridge_terrain_texture = "NONE"
