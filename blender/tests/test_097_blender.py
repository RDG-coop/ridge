"""0.97.0 (Fen 261219) in Blender: Geo › Water's Water from, each pond's eye and the bin; the snow cut again when the
season moves it."""

import bpy
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_water_from_the_eye_and_the_bin(opened):  # noqa: F811
    from ridge_blender import lists, water_view
    from ridge_blender.ridge_core import water

    s = opened
    sc = bpy.context.scene
    for k in water.ponds(s.project):
        water.remove(s.project, k["id"])
    assert sc.ridge_water_show == "site"
    assert bpy.ops.ridge.list_action(key="ponds", action="water_site") == {"FINISHED"}
    assert s.water.water_site() is not None
    sc.ridge_water_show = "drawn"
    assert water.show(s.project) == "drawn"
    a = s.kept_add("ponds", "pond_draw", shapely.Point(0.0, 0.0).buffer(40.0), "Basin")
    b = s.kept_add("ponds", "pond_draw", shapely.Point(150.0, 0.0).buffer(40.0), "Other")
    assert lists.shown("ponds", a) is True
    assert bpy.ops.ridge.list_eye(key="ponds", ident=a) == {"FINISHED"}
    assert s.item_hidden("ponds", a) and lists.shown("ponds", a) is False
    lists.select("ponds", a)
    assert bpy.ops.ridge.list_remove(key="ponds") == {"FINISHED"}
    assert [it.id for it in lists.items("ponds")] == [b]
    water_view.clear()


def test_the_snow_is_cut_again_when_the_season_moves(opened):  # noqa: F811
    """Fen 261219: "Snow doesn't melt when I slide to the summer"; "not being cut by sections ... when the slider
    makes it": the work area on, a winter day, then summer: no snow left, neither drawn nor its cut copy."""
    from ridge_blender import section_solid, snow_view, stage
    from ridge_blender.ridge_core import snow, workarea

    s = opened
    sc = bpy.context.scene
    snow.set_setting(s.project, "Source", "typed")
    snow.set_setting(s.project, "On", True)
    if workarea.outline(s.project) is None:
        s.kept_use("work_areas", s.kept_add("work_areas", "work_area_draw", shapely.box(-60, -60, 60, 60), "Middle"))
    sc.ridge_work_area_on = True
    s.timeline.set_season_date(1, 20)
    snow_view.build(s)
    stage.update(s, force=True)
    assert section_solid.cutting(s)
    copies = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY and o.get(section_solid.SOURCE)
              and str(o.get(section_solid.SOURCE)).startswith("Snow")]  # fmt: skip
    assert copies  # (the work area's cut of the snow)
    s.timeline.set_season_date(7, 28)
    snow_view.build(s)
    left = [o for o in bpy.data.objects if str(o.get(section_solid.SOURCE) or "").startswith("Snow")]
    assert not snow_view.objects() and not left
    sc.ridge_work_area_on = False
    snow.set_setting(s.project, "On", False)


def test_snow_on_roofs_and_trees(opened):  # noqa: F811
    """Fen 261219: "snow piling on trees and homes and things, not just the terrain": a building's and a plant's
    materials whitened where they face up, as much as the day's snow; none in summer."""
    from ridge_blender import snow_view
    from ridge_blender.ridge_core import snow

    s = opened
    me = bpy.data.meshes.new("Roof")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0)], [], [(0, 1, 2)])
    mat = bpy.data.materials.new("A roof")
    mat.use_nodes = True
    me.materials.append(mat)
    house = bpy.data.objects.new("House", me)
    house["ridge_building"] = "made-up"
    bpy.context.scene.collection.objects.link(house)
    snow.set_setting(s.project, "Source", "typed")
    snow.set_setting(s.project, "On", True)
    s.timeline.set_season_date(1, 20)
    assert snow_view.cover(s) > 0.5
    assert mat.get(snow_view.COVER_TAG) and mat.node_tree.nodes.get("Ridge snow") is not None
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    assert bsdf.inputs["Base Color"].links[0].from_node.name == "Ridge snow"
    group = bpy.data.node_groups[snow_view.COVER]
    assert group.nodes["amount"].outputs[0].default_value > 0.5
    s.timeline.set_season_date(7, 28)
    assert snow_view.cover(s) == 0.0 and group.nodes["amount"].outputs[0].default_value == 0.0
    snow_view.cover(s)
    assert len([n for n in mat.node_tree.nodes if n.name.startswith("Ridge snow")]) == 2  # (made once)
    snow.set_setting(s.project, "On", False)
    bpy.data.objects.remove(house)


def test_the_seasons_materials_are_in_bio(opened):  # noqa: F811
    """Fen 261219: "They should stay in the bio > seasons, and the material selections should be updated to material
    selections vs the ridge only": Terrain shows Texture (and Material) only; The ground through the year has a
    material picker for each season, the .blend's materials among them."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import textures

    s = opened
    sc = bpy.context.scene
    bpy.data.materials.new("Office meadow")
    sc.ridge_terrain_texture = "season"

    class Props(_Layout):
        def _call(self, name, *a, **k):
            out = super()._call(name, *a, **k)
            if name == "prop":
                self.log.append(("prop", a[1]))
            return Props(self.log) if isinstance(out, _Layout) else out

    log = []
    ui._draw_terrain_looks(Props(log), SimpleNamespace(scene=sc))
    assert not [x for x in log if x[0] == "prop" and x[1].startswith("ridge_season_look")]
    lists.select("seasons", "ground")
    log = []
    lists._draw_options(Props(log), bpy.context, "seasons")
    looks = [x[1] for x in log if x[0] == "prop" and x[1].startswith("ridge_season_look")]
    assert looks == ["ridge_season_look_greenup", "ridge_season_look_leaffall", "ridge_season_look_dormant",
                     "ridge_season_look_thaw"]  # fmt: skip
    sc.ridge_season_look_dormant = textures.OWN + "Office meadow"
    assert textures.season_settings(s.project)["DormantLook"] == "material:Office meadow"
    sc.ridge_terrain_texture = "NONE"


def _fake_water(far=400.0):
    """A pond in the middle, one far outside anything that cuts, and a channel between them (local)."""
    import numpy as np

    from ridge_blender.ridge_core import water

    near, away = shapely.Point(0.0, 0.0).buffer(20.0), shapely.Point(far, 0.0).buffer(20.0)
    nv, nt = water.surface_mesh(near, 5.0)
    av, at = water.surface_mesh(away, 5.0)
    cv = np.array([[0.0, -2, 5], [0, 2, 5], [far, 2, 5], [0.0, -2, 5], [far, 2, 5], [far, -2, 5]])
    ct = np.arange(6, dtype=np.int32).reshape(2, 3)
    return {"surfaces": [("Near", nv, nt, near, 5.0), ("Away", av, at, away, 5.0)],
            "channels": [(cv, ct, water.mesh_outline(cv, ct), 1.0)], "flows": []}  # fmt: skip


def _shown_outside(s, kinds, box_local) -> list:
    """Every object drawn of these kinds (or a cut copy of one) that shows a vertex outside box_local (x0, y0, x1, y1,
    local; a hair of slack)."""
    import numpy as np

    from ridge_blender import section_solid

    x0, y0, x1, y1 = box_local
    out = []
    for o in bpy.data.objects:
        kind = str(o.get("ridge_kind") or "")
        if kind == section_solid.COPY:
            kind = str(o.get("ridge_section_kind") or "")
        if kind not in kinds or o.type != "MESH" or o.hide_viewport or o.hide_get() or not len(o.data.vertices):
            continue
        co = np.array([o.matrix_world @ v.co for v in o.data.vertices])[:, :2] / s.scale
        if ((co[:, 0] < x0 - 0.5) | (co[:, 0] > x1 + 0.5) | (co[:, 1] < y0 - 0.5) | (co[:, 1] > y1 + 0.5)).any():
            out.append(o.name)
    return out


def test_everything_drawn_on_its_own_is_cut_by_work_areas_plans_and_sections(opened, monkeypatch):  # noqa: F811
    """Fen 261219: "the water isnt cut by the section / work area. Just a reminder of the rule. Everything should be
    cut by the plans, work areas, sections. Please add this to your tests": the water (ponds and channels) and the
    snow, drawn again on their own after the cut is on, are cut by each of the three."""
    from ridge_blender import section_solid, snow_view, stage, water_view
    from ridge_blender.ridge_core import plans, snow

    s = opened
    sc = bpy.context.scene
    monkeypatch.setattr(s.water, "water_drawing", lambda: _fake_water())
    snow.set_setting(s.project, "Source", "typed")
    snow.set_setting(s.project, "On", True)
    s.timeline.set_season_date(1, 20)
    box = (-60.0, -60.0, 60.0, 60.0)
    kinds = ("water", "snow")

    def drawn_again():
        water_view.build(s)
        snow_view.build(s)
        assert water_view.objects()

    # the work area
    s.kept_use("work_areas", s.kept_add("work_areas", "work_area_draw", shapely.box(*box), "Middle"))
    sc.ridge_work_area_on = True
    stage.update(s, force=True)
    drawn_again()
    assert section_solid.cutting(s) and not _shown_outside(s, kinds, box)
    sc.ridge_work_area_on = False
    stage.update(s, force=True)
    # a plan, cutting high above everything
    plans.add(s.project, shapely.box(*box), "Plan", elevation=s.project.origin[2] + 500.0)
    sc.ridge_plans_on = True
    stage.update(s, force=True)
    drawn_again()
    assert section_solid.plan_on(s) and not _shown_outside(s, kinds, box)
    sc.ridge_plans_on = False
    stage.update(s, force=True)
    # a section: what it cuts is sliced (the originals off, their copies shown)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=200.0) == {"FINISHED"}
    from ridge_blender import lists

    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    stage.update(s, force=True)
    drawn_again()
    for o in water_view.objects():
        assert o.hide_viewport or o.get(section_solid.OFF), o.name  # (switched off: its cut copy shows)
    copies = {str(o.get(section_solid.SOURCE)) for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY}
    assert {o.name for o in water_view.objects()} & copies
    lists.set_option("sections", guid, "cut", False)
    snow.set_setting(s.project, "On", False)
    water_view.clear()
