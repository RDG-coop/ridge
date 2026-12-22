"""0.95.0 (Fen 261218) in Blender: Geo › Water's panel and list; Work out the water from the list's button; the water
drawn as surfaces at their levels and flow lines, display only (never an edit)."""

import bpy
import numpy as np
import pytest
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_water_panel_and_its_drawing(opened, monkeypatch):  # noqa: F811
    from ridge_blender import lists, ui, water_view
    from ridge_blender.ridge_core import panel

    s = opened
    assert ui.RIDGE_PT_water.bl_label == panel.section("water").title
    poly = shapely.Point(0.0, 0.0).buffer(40.0)
    ident = s.kept_add("ponds", "pond_draw", poly, "Basin")
    lists.select("ponds", ident)
    assert bpy.ops.ridge.list_action(key="ponds", action="water_work_out") == {"FINISHED"}
    assert s.water.water_result() is not None
    from ridge_blender.ridge_core import water

    low = shapely.Point(90, 10).buffer(5)
    bv, bt = water.surface_mesh(poly, 5.0)
    lv, lt = water.surface_mesh(low, 1.0)
    cv = np.array([[0.0, -1, 5], [0, 1, 5], [50, 1, 3], [0.0, -1, 5], [50, 1, 3], [50, -1, 3]])
    ct = np.arange(6, dtype=np.int32).reshape(2, 3)  # (0.97.0: the water in its channel)
    fake = {"surfaces": [("Basin", bv, bt, poly, 5.0), ("Low spot", lv, lt, low, 1.0)],
            "channels": [(cv, ct, water.mesh_outline(cv, ct), 2.0)],
            "flows": [np.array([[0.0, 0, 5], [50, 0, 3], [90, 10, 1]])]}  # fmt: skip
    monkeypatch.setattr(s.water, "water_drawing", lambda: fake)
    made = water_view.build(s)
    assert len(made) == 3 and all(o.get("ridge_kind") == "water" for o in made)
    surf = next(o for o in made if o.name.startswith("Basin"))
    zs = {round(v.co.z / s.scale - s.project.origin[2], 2) for v in surf.data.vertices}
    assert zs == {round(5.0 + water_view.LIFT_FT, 2)}  # (flat, at its level)
    assert not s.pending_edits()  # (display only)
    water_view.clear()
    assert not water_view.objects()


def test_snow_in_blender(opened):  # noqa: F811
    """Bio › Seasons › Snow: Show snow on, a January day: a white surface over the ground; summer: none."""
    from ridge_blender import lists, snow_view, ui
    from ridge_blender.ridge_core import panel, plantlife

    s = opened
    assert ui.RIDGE_PT_seasons.bl_label == panel.section("seasons").title
    assert [it.name for it in lists.items("seasons")] == ["Snow", "The ground through the year"]
    lists.set_option("seasons", "snow", "On", True)
    s.timeline.set_season_date(1, 20)
    [obj] = snow_view.build(s)
    assert obj.get("ridge_kind") == "snow" and len(obj.data.polygons) > 0
    s.timeline.season_day = plantlife.day_of_year("0720")
    assert snow_view.build(s) == [] and not snow_view.objects()
    assert not s.pending_edits()


def _library(tmp_path, monkeypatch, keys=("lawn", "pavers", "dormant", "leaf_litter", "mud", "snow")):
    """A made-up texture library: small real images for each key (nothing is downloaded)."""
    import json

    from ridge_blender.ridge_core import textures

    monkeypatch.setenv("RIDGE_TEXTURES", str(tmp_path / "textures"))
    for key in keys:
        d = textures.path_of(key, tmp_path / "textures")
        d.mkdir(parents=True, exist_ok=True)
        for m in textures.MAPS:
            img = bpy.data.images.new(f"t_{key}_{m}", 4, 4)
            img.filepath_raw = str(d / f"{m}.png")
            img.file_format = "PNG"
            img.save()
            bpy.data.images.remove(img)
        (d / "meta.json").write_text(json.dumps({"maps": {m: f"{m}.png" for m in textures.MAPS}, "size_m": 2.0}))


def test_textures_in_blender(opened, tmp_path, monkeypatch):  # noqa: F811
    """Terrain › Texture, a hardscape's Texture and the terrain by the season, drawn as materials of the maps in the
    library, laid on in world coordinates at their real size."""
    from ridge_blender import display, lists, textures_view, ui
    from ridge_blender.ridge_core import hardscape, panel, plantlife, textures

    _library(tmp_path, monkeypatch)
    s = opened
    assert ui.RIDGE_PT_textures.bl_label == panel.section("textures").title
    assert [it.id for it in lists.items("textures")][:2] == ["lawn", "meadow"]
    scene = bpy.context.scene
    scene.ridge_terrain_texture = "material"  # (0.96.0: None, Material, By the season; Ridge's lawn at first)
    assert textures.terrain(s.project) == "lawn" and scene.ridge_terrain_look == "lawn"
    terrain = [
        o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain") and o.type == "MESH"
    ]
    assert terrain and all(o.data.materials[0].name == "Ridge Texture lawn" for o in terrain)
    mat = bpy.data.materials["Ridge Texture lawn"]
    scale = next(n for n in mat.node_tree.nodes if n.type == "VECT_MATH")
    assert scale.inputs["Scale"].default_value == pytest.approx(1.0 / (2.0 / 0.3048 * s.scale), rel=1e-6)
    # by the season: a mix, its weights from the season's day
    scene.ridge_terrain_texture = "season"
    assert all(o.data.materials[0].name == textures_view.SEASON_MAT for o in terrain)
    s.timeline.set_season_date(10, 13)  # (a week before leaf fall: half lawn, half leaf litter)
    textures_view.season_moved(s)
    sm = bpy.data.materials[textures_view.SEASON_MAT]
    order = list(sm["ridge_order"])
    fac = sm.node_tree.nodes[f"mix color {order[1]}"].inputs["Factor"].default_value
    assert order[:2] == ["lawn", "leaf_litter"] and fac == pytest.approx(0.5)
    scene.ridge_terrain_texture = "NONE"
    assert all(not o.data.materials[0].name.startswith("Ridge Texture") for o in terrain)
    # a hardscape's own
    patio = hardscape.add(s.project, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    s.build_view()
    lists.set_option("hardscape", patio.GlobalId, "HardscapeTexture", "pavers")
    top = next(o for o in bpy.data.objects if o.get("ridge_guid") == patio.GlobalId and o.get("ridge_layer") == 0)
    assert top.data.materials[0].name == "Ridge Texture pavers"
    lists.set_option("hardscape", patio.GlobalId, "HardscapeTexture", "")
    assert not top.data.materials[0].name.startswith("Ridge Texture")
    assert plantlife.day_of_year("1013") and display
