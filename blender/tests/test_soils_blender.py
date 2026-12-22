"""Soils in Blender (0.27, Fen 261204): the Soils caret in Terrain, a test pit at the 3D cursor, and
what is drawn from the soils: outlines, the lines where grading crosses a horizon, the ground as a solid
(0.33), and cuts colored by the horizon they lie in. None of it is ever an edit."""

import bpy
import numpy as np
import pytest
import shapely
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def _kinds():
    out = {}
    for o in bpy.data.objects:
        k = str(o.get("ridge_kind") or "")
        if k.startswith("soil_"):
            out.setdefault(k, []).append(o)
    return out


def test_the_soils_caret_a_test_pit_and_what_is_drawn(opened):  # noqa: F811
    from ridge_blender import lists, soil_view, ui
    from ridge_blender.ridge_core import pads, panel, soils
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc = s.scale
    scene = bpy.context.scene
    p = s.project
    assert not s.soils.has_soils() and _kinds() == {}
    # 0.36 (Fen 261208: "Lets have the show soil lines and labels off by default"): asked for here
    assert not scene.ridge_soil_lines and not scene.ridge_soil_labels
    scene.ridge_soil_lines = scene.ridge_soil_labels = True
    log = []
    lists.draw_soils(_Layout(log), bpy.context)
    assert ("operator", "ridge.info", "INFO") in log  # (no soils yet: where they come from, said)
    soils.add_unit(p, "Paxton fine sandy loam", shapely.box(-400, -400, 0, 400),
                   soils.Column("Paxton fine sandy loam", [soils.Horizon("Ap", 0.0, 0.75, "fine sandy loam"),
                                                           soils.Horizon("Bw", 0.75, 2.5, "sandy loam")], water=2.0))  # fmt: skip
    soils.add_unit(p, "Hinckley loamy sand", shapely.box(0, -400, 400, 400),
                   soils.Column("Hinckley loamy sand", [soils.Horizon("A", 0.0, 0.5, "loamy sand"),
                                                        soils.Horizon("C", 0.5, 5.0, "gravelly sand")],
                                water=3.0, rock=6.0, rock_kind="Bedrock"))  # fmt: skip
    z = float(GradeSampler(p, s.sid).sample(np.array([[60.0, 0.0]]))[0])
    pads.add_pad(p, shapely.box(45, -15, 75, 15), z - 4.0, sid=s.sid)
    bpy.ops.ridge.refresh()
    lists.sync_list("soils")
    assert [it.name for it in lists.items("soils")] == ["Paxton fine sandy loam", "Hinckley loamy sand"]
    outlines = _kinds()[soil_view.OUTLINE]
    assert len(outlines) == 2 and outlines[0].users_collection[0].name.startswith("Soils")
    assert not s.pending_edits()  # (display only: never read as something drawn to add)

    # a test pit at the 3D cursor: the survey's horizons there to begin with; typed over, they replace it
    scene.cursor.location = (-50.0 * sc, 10.0 * sc, 0.0)
    assert bpy.ops.ridge.add_test_pit() == {"FINISHED"}
    pit = lists.current("soils")
    assert [f.key for f, _v in lists.options("soils", pit).fields][:2] == ["Horizon1", "Horizon1Bottom"]
    lists.set_option("soils", pit, "Horizon1", "Dark loam")
    assert soils.ground(p).column_at(-200.0, -100.0).horizons[0].name == "Dark loam"
    assert len(_kinds()[soil_view.PIT]) == 1 and not s.pending_edits()

    # the switches: each drawn at once, and taken away again
    assert soil_view.CROSSING not in _kinds() and soil_view.SKIRT not in _kinds()
    scene.ridge_soil_crossings = True
    lines = {o["ridge_soil_line"]: o for o in _kinds()[soil_view.CROSSING]}
    assert set(lines) == {"horizon", "water"} and len(lines["horizon"].data.edges) > 10
    # 0.33 (Fen 261206: "small 3d hollow tubes ... we should use those or normal lines as a standard"): lines of
    # the linework hub, in their colour (the water table blue), not tubes
    assert all(o.type == "MESH" and o.get("ridge_line_kind") for o in lines.values())
    assert lines["water"].get("ridge_line_kind") == "water_table"
    assert tuple(round(v, 2) for v in lines["water"].color[:3]) == (0.18, 0.44, 0.82)
    # 0.33 (Fen 261206: "it should never show as planes, always as thickness that is cut through ... the terrain all
    # the way around should have essentially a section cut at the edges"): the ground is one solid, its walls on the
    # terrain's own edge with no section, on the section's block with one; nothing else stands
    from ridge_blender import ground_view, section_view
    from test_sections_blender import ground_solid_open

    assert not hasattr(scene, "ridge_soil_skirt")
    solid = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    names = [m.name for m in solid.data.materials]
    assert "Ridge soil: Dark loam" in names and "Ridge soil: Underside" in names
    assert ground_solid_open(s) == 0
    bpy.context.scene.cursor.location = (0.0, 0.0, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=360.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    solid = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    names = [m.name for m in solid.data.materials]
    assert "Ridge soil: C gravelly sand" in names and "Ridge soil: Bedrock" in names
    assert ground_solid_open(s) == 0
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.WATER]  # (the water table on it)
    under = solid.data.materials.find("Ridge soil: Underside")
    cap = [f for f in solid.data.polygons if f.material_index == under]
    from ridge_blender.ridge_core.sampling import GradeSampler as Grade

    # 0.33.3 (Fen 261207: "the bottom would just be a cap on the complex terrain side sections"): the underside
    # as deep as each soil goes, never higher than the ground round it
    for x, y, deep in ((-150.0, 15.0, 2.5), (150.0, 15.0, 6.0 + 1.0)):  # the loam's Bw; the sand's bedrock at 6
        near = min(cap, key=lambda f: (f.center.x / sc - x) ** 2 + (f.center.y / sc - y) ** 2)
        c = near.center
        ground = float(Grade(p, s.sid).sample(np.array([[c.x / sc, c.y / sc]]))[0]) + p.origin[2]
        assert deep - 0.6 < ground - c.z / sc < deep + 3.0, (x, deep)
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == "section_outline"]
    # Soils off: the ground still a solid, in plain earth Earth depth deep (Terrain, Advanced)
    scene.ridge_soils_on = False
    solid = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    assert {m.name for m in solid.data.materials} == {"Ridge soil: Earth", "Ridge soil: Underside"}
    scene.ridge_earth_depth = 5.0
    zz = [v.co.z for v in solid.data.vertices]
    assert ground_solid_open(s) == 0 and (max(zz) - min(zz)) / sc > 5.0
    scene.ridge_soils_on = True
    lists.set_option("sections", guid, "cut", False)
    assert section_view.objects()
    scene.ridge_cutfill = True
    s.build_view()
    scene.ridge_soil_colour_cuts = True
    # 0.33 (Fen 261206: "texture mapping the terrain within those cut areas such that the areas between those
    # lines match the color of that horizon"). 0.50 (Fen 261211: that feature "has been unstable"; it asked more of
    # Blender's viewport than a material may have): the cut ground is a mesh of its own over the terrain, cut along
    # the lines where the grading crosses from one horizon into the next, each piece a plain material of its
    # horizon's color: the same in Solid, Material Preview and Rendered. The terrain is left alone.
    from ridge_blender.ridge_core import soils as soils_mod

    def cut_meshes():
        return [o for o in bpy.data.objects if o.get("ridge_kind") == soil_view.CUT_COLOUR]

    terrain = [o for o in bpy.data.objects if o.get("ridge_kind") == "terrain:finished" and o.type == "MESH"]
    [cuts] = cut_meshes()
    me = cuts.data
    assert len(me.polygons) > 20 and len(me.materials) >= 1
    for m in me.materials:  # plain: its color, no values read from the mesh
        assert m.name.startswith("Ridge soil: cut ") and not any(n.type == "ATTRIBUTE" for n in m.node_tree.nodes)
    for o in terrain:  # nothing of the soils on the terrain: not its material, not a value on its points
        assert not any(m.name.startswith(soil_view.OLD_MATERIAL) for m in o.data.materials)
        assert not [a.name for a in o.data.attributes if a.name.startswith(("Ridge hz", "Ridge hc", "Ridge dug"))]
        assert "Soil" not in o.data.color_attributes
    # it lies on the terrain, a hair over it, and only where the grading cut
    g = soils_mod.ground(p)
    co = np.array([tuple(cuts.matrix_world @ v.co) for v in me.vertices]) / sc - (0.0, 0.0, p.origin[2])
    ground = Grade(p, s.sid).sample(co[:, :2])
    lift = soil_view.CUT_LIFT_FT
    assert np.nanmax(np.abs(co[:, 2] - ground - lift)) < 0.05
    was = s.soils.surveyed_ground().sample(co[:, :2])
    assert (was - ground > -1e-6).all()  # (cut ground: never where it was filled)
    # each piece has the color of the horizon the cut lies in at its middle
    tri = np.array([[v for v in f.vertices] for f in me.polygons])
    mid = co[tri].mean(axis=1)
    dug = s.soils.surveyed_ground().sample(mid[:, :2]) - Grade(p, s.sid).sample(mid[:, :2])
    bottoms, rgb = soils_mod.layers_at(p, g, mid[:, :2])
    band = np.argmax(dug[:, None] < bottoms, axis=1)
    want = rgb[np.arange(len(mid)), band]
    slot = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", slot)
    have = np.array([me.materials[i].diffuse_color[:3] for i in slot])
    same = np.abs(have - want).max(axis=1) < 0.01
    assert same.mean() > 0.9, same.mean()  # (all but pieces on a line between two soils, a hair either way)
    assert len({tuple(np.round(c, 3)) for c in have}) >= 2  # (the pad cuts through more than one horizon)
    # made once: the same mesh while nothing it is made from changed; made again when the grading is
    name, pieces = me.name, len(me.polygons)
    soil_view.colour_cuts(s)
    assert cut_meshes()[0].data.name == name
    scene.ridge_cutfill = False  # and it shows without cut and fill
    s.build_view()
    assert cut_meshes() and len(cut_meshes()[0].data.polygons) == pieces
    # what was on a terrain mesh from 0.33 to 0.48 is taken off (it was saved with the .blend)
    old = terrain[0].data if terrain[0].name in bpy.data.objects else None
    live = next(o for o in bpy.data.objects if o.get("ridge_kind") == "terrain:finished" and o.type == "MESH").data
    live.attributes.new("Ridge dug", "FLOAT", "POINT")
    live.attributes.new("Ridge hz 0", "FLOAT", "POINT")
    live["ridge_soil_key"] = "from 0.48"
    soil_view.colour_cuts(s)
    assert "Ridge dug" not in live.attributes and "Ridge hz 0" not in live.attributes and "ridge_soil_key" not in live
    del old
    # 0.37 (Fen 261208: "try to figure out why the color cuts are undependable"): with a section cutting, what is
    # on screen is the cut's copies. The colored cuts are cut like the terrain, in whatever order things are
    # switched on, and go when the switch is off.
    from ridge_blender import switches

    def shown_cuts():  # the mesh itself, or the section's copy of it
        return cut_meshes() + [o for o in bpy.data.objects if o.get("ridge_kind") == "section_cut_copy"
                               and str(o.get(switches.SOURCE_KIND) or "") == soil_view.CUT_COLOUR]  # fmt: skip

    scene.ridge_soil_colour_cuts = False
    assert not shown_cuts()
    lists.set_option("sections", guid, "cut", True)
    assert not shown_cuts()
    scene.ridge_soil_colour_cuts = True  # (switched on with the cut already made)
    assert cut_meshes() and not s.stage_problems

    def outside_section():  # 0.79.0 (Fen 261216: "sections dont cut it"): nothing of the colors shown outside
        from ridge_blender import section_solid

        blks = section_solid.blocks(s, guid)
        far = 0
        for o in shown_cuts():
            if o.hide_viewport or not o.visible_get():
                continue
            m = np.array(o.matrix_world)
            co = np.zeros(len(o.data.vertices) * 3)
            o.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            ok = np.zeros(len(co), bool)
            for blk in blks:
                ok |= section_solid._inside(co, list(blk), None)
            far += int((~ok).sum())
        return far

    assert shown_cuts() and outside_section() == 0
    scene.ridge_soil_colour_cuts = False
    assert not shown_cuts()
    scene.ridge_soil_colour_cuts = True
    scene.ridge_cutfill = True
    assert cut_meshes() and not s.stage_problems
    scene.ridge_cutfill = False
    lists.set_option("sections", guid, "cut", False)
    assert len(cut_meshes()) == 1 and not cut_meshes()[0].hide_viewport
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "section_cut_copy"]
    # the Key (0.31): every colour the soils use, one changed is kept in the project and drawn
    from ridge_blender.ridge_core import soils as soils_mod

    rows = [it.name for it in bpy.context.window_manager.ridge_soil_key]
    assert "Dark loam" in rows and "Fill" in rows and "Water table" in rows and "Bedrock" in rows
    it = next(it for it in bpy.context.window_manager.ridge_soil_key if it.name == "Dark loam")
    it.colour = (0.8, 0.1, 0.1)
    assert soils_mod.custom_colours(p)["Dark loam"] == pytest.approx((0.8, 0.1, 0.1), abs=0.003)
    assert not s.pending_edits()
    scene.ridge_soil_colour_cuts = False
    assert not cut_meshes()
    scene.ridge_soil_crossings = False
    assert soil_view.CROSSING not in _kinds() and soil_view.SKIRT not in _kinds()

    # the caret says what the grading cuts; the Terrain panel draws it just above Advanced
    log = []
    lists.draw_soils(_Layout(log), bpy.context)
    said = s.soils.soil_said()
    assert said[0].startswith("Hinckley loamy sand, A loamy sand: ")
    assert sum(1 for x in log if x[:2] == ("operator", "ridge.info")) >= len(said)  # each a line of the caret
    # (0.40, Fen 261209: Soils is a caret of its own in Geo, out of Terrain)
    assert "soils" not in panel.section("terrain").rows and panel.section("soils").rows == ("soils",)
    # removed: its marker goes
    lists.select("soils", pit)
    assert bpy.ops.ridge.list_remove(key="soils") == {"FINISHED"}
    assert soil_view.PIT not in _kinds() and len(lists.items("soils")) == 2
    del ui


def test_the_ground_stands_on_the_terrain_edge_and_nothing_of_it_shows_above(opened):  # noqa: F811
    """Fen 261207 (Site B): "Edges are peeling away in some areas ... weird lumps in the mesh". The walls stood
    round the terrain surfaces' boxes, out past where the coarser terrain really ends, alone off the ground; the
    underside came up through the terrain. Every wall's top is on the terrain shown, and nothing of the solid
    is above it."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    from ridge_blender import ground_view

    s = opened
    sc = s.scale
    s.build_view()
    solid = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    terr = [o for o in bpy.data.objects if o.get("ridge_kind") == "terrain:finished" and o.type == "MESH"]
    trees = []
    for o in terr:
        me = o.data
        me.calc_loop_triangles()
        co = [o.matrix_world @ v.co for v in me.vertices]
        trees.append(BVHTree.FromPolygons(co, [tuple(t.vertices) for t in me.loop_triangles]))
    top = max(max(v.co.z for v in o.data.vertices) for o in terr) + 10.0 * sc

    def ground_at(x, y):
        hits = [t.ray_cast(Vector((x, y, top)), Vector((0, 0, -1)))[0] for t in trees]
        hits = [h.z for h in hits if h is not None]
        return max(hits) if hits else None

    me = solid.data
    co = np.array([tuple(solid.matrix_world @ v.co) for v in me.vertices])
    # each point along the walls: its highest is the ground there
    by_xy = {}
    walls = {i for f in me.polygons if len(f.vertices) == 4 for i in f.vertices}  # (the walls' points)
    for x, y, z in co[sorted(walls)]:
        k = (round(x, 4), round(y, 4))
        by_xy[k] = max(by_xy.get(k, -np.inf), z)
    off = 0
    worst = []
    for (x, y), z in list(by_xy.items())[::7]:
        g = ground_at(x, y)
        if g is not None:
            worst.append((z - g) / sc)
        if g is None or not (-1.0 * sc < z - g <= 1e-4 * sc):  # (on it, tucked under it where it dips: 0.34)
            off += 1
    assert off == 0, f"{off} wall tops not on the terrain {min(worst):.3f} {max(worst):.4f}"
    # 0.34 (Fen 261207: the far wall "shows through the top of the terrain"): between its points too, a wall's top
    # stays under the terrain drawn
    peek = 0
    for f in list(me.polygons)[::5]:
        if len(f.vertices) != 4:
            continue
        a, b = (
            (solid.matrix_world @ me.vertices[f.vertices[0]].co),
            (solid.matrix_world @ me.vertices[f.vertices[1]].co),
        )
        m = (a + b) / 2
        g = ground_at(m.x, m.y)
        if g is not None and m.z > g + 1e-4 * sc:
            peek += 1
    assert peek == 0, f"{peek} wall tops above the terrain between their points"
    # nothing of the solid above the ground (beyond a hair)
    for x, y, z in co[::11]:
        g = ground_at(x, y)
        assert g is None or z <= g + 0.01 * sc
