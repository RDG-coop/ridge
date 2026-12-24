"""Section Views in Blender (0.26, Fen 261204: "a section with depth and facing direction that
removes objects behind, movable in real time"): a section line as an object, the 3D view's clipping
planes put on it, its camera, and its line taken back into the IFC when it is moved."""

import math

import bpy
import numpy as np
import pytest
from mathutils import Matrix, Vector
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def ground_solid_open(s):
    """How many edges of the drawn ground lie open (its faces read back: walls and underside meet)."""
    from ridge_blender import ground_view
    from ridge_blender.ridge_core import ground_solid

    wall = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    me = wall.data
    verts = np.array([tuple(v.co) for v in me.vertices]) / s.scale
    names = [me.materials[f.material_index].name.removeprefix("Ridge soil: ") for f in me.polygons]
    solid = ground_solid.Solid(verts, [tuple(f.vertices) for f in me.polygons], names)
    return ground_solid.edges_open(solid, tol=1e-4) + ground_solid.upright_gaps(solid, tol=1e-4)


def test_a_section_line_cuts_the_view_follows_its_object_and_has_a_camera(opened):  # noqa: F811
    from ridge_blender import lists, section_view, ui
    from ridge_blender.ridge_core import panel
    from ridge_blender.ridge_core.sectionviews import SectionLine

    s = opened
    sc = s.scale
    assert s.app == "blender" and ui.RIDGE_PT_sections.bl_label == "Sections"  # (0.71.0: renamed)
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    assert (
        s.sections.section_cutting == guid
    )  # (0.44, Fen 261210: "Cut in Viewport ... on by default": it cuts at once)
    section_view.cut(s, "")  # (this test starts from the whole model)
    sec = SectionLine.get(s.project, guid)
    a, b = sec.ends
    assert tuple(a) == pytest.approx((-10.0, 20.0)) and tuple(b) == pytest.approx((70.0, 20.0))
    obj = section_view.object_of(guid)
    assert obj is not None and obj.users_collection[0].name.startswith("Section lines")
    # 0.33 (Fen 261206: "the extra lines that show the direction should be something not part of the line, but
    # something superimposed by the app"): the line's own two points; the arrow the app draws points left
    assert obj.type == "CURVE" and len(obj.data.splines[0].points) == 2  # (0.36: a curve)
    arr = section_view.arrow(s, obj)
    assert len(arr) == 3 and arr[0][1][1] > arr[0][0][1]  # (from the middle, toward the side it faces: +y)
    assert not s.pending_edits()  # (drawn from the IFC: nothing to apply)
    # its options and buttons, as the shared panel says for Blender
    v = lists.options("sections", guid)
    # 0.29 (Fen 261205): Depth, then Flip section and View section camera as switches (0.58.0, Fen 261213: no Cut
    # in viewport, "it should just always be on when the main section is toggled on"; Exact cut always shown)
    assert [f.key for f, _v in v.fields][:4] == ["depth", "flip", "camera", "exact"] and v.buttons == []
    assert [f.key for f, _v in v.fields][-3:] == ["paper", "section_pdf", "section_dxf"]  # (0.105.54)
    log = []
    ui.RIDGE_PT_sections.draw(type("P", (), {"layout": _Layout(log)})(), bpy.context)
    assert (
        any(x[0] == "label" and "Section 1" in str(x[1]) for x in log)
        or lists.items("sections")[0].name == "Section 1"
    )

    # the cut (Fen 261205: "doesn't seem to cut": 0.26 set the 3D view's clipping planes, which Blender
    # only draws after its own Alt+B). Now the model itself is cut, and that can be measured: every
    # point of the terrain as drawn lies on the kept side of the section's planes.
    pl = section_view.planes(s, guid)
    keep = lambda p, x, y: p[0] * x + p[1] * y + p[3] >= 0  # noqa: E731
    assert len(pl) == 2 and keep(pl[0], 0, 25 * sc) and not keep(pl[0], 0, 15 * sc)
    assert keep(pl[1], 0, 45 * sc) and not keep(pl[1], 0, 55 * sc)  # 30 beyond the line: its depth

    def drawn(kinds=("terrain:finished",)):
        """Every point of the terrain as the viewport draws it (its modifiers worked out), and its faces."""
        deps = bpy.context.evaluated_depsgraph_get()
        pts, faces = [], 0
        for o in bpy.data.objects:
            kind = o.get("ridge_kind")
            if kind == "section_cut_copy":  # (0.30: a mesh really cut is shown as its sliced copy)
                kind = bpy.data.objects[o["ridge_section_source"]].get("ridge_kind")
            elif o.hide_viewport:
                continue
            if kind in kinds and o.type == "MESH":
                me = o.evaluated_get(deps).data
                faces += len(me.polygons)
                pts += [o.matrix_world @ v.co for v in me.vertices]
        return pts, faces

    def side(pts, plane):
        return np.array([plane[0] * q.x + plane[1] * q.y + plane[3] for q in pts])

    whole, whole_faces = drawn()
    assert side(whole, pl[0]).min() < -5 * sc and side(whole, pl[1]).min() < -5 * sc  # uncut: on both sides
    lists.set_option("sections", guid, "cut", True)  # (0.29: a switch among its options)
    assert s.sections.section_cutting == guid
    assert lists.in_use("sections", guid) or not bpy.context.scene.ridge_sections_on  # (0.58.0: its dot, no switch)
    cut, cut_faces = drawn()
    assert 0 < cut_faces < whole_faces
    assert side(cut, pl[0]).min() > -1e-3 * sc and side(cut, pl[1]).min() > -1e-3 * sc  # nothing left outside
    assert abs(side(cut, pl[0]).min()) < 1e-3 * sc  # and it ends on the cutting plane itself: a clean edge
    # 0.30 (Fen 261205: "the section doesnt cut the surface, but just deletes triangles. It definitely needs to
    # feel solid, clean cut, soil and terrain match perfectly, and have thickness all the way around"): the
    # terrain is really sliced (no modifier), on the block's four sides
    from ridge_blender import section_solid

    assert not [o for o in bpy.data.objects if o.type == "MESH" and o.modifiers.get(section_view.CUT)]
    block = section_solid.block_planes(s, guid)
    assert len(block) == 4
    for plane in block:  # nothing outside any side, and the terrain reaches each side exactly
        d = side(cut, plane)
        assert d.min() > -1e-3 * sc and abs(d.min()) < 1e-3 * sc
    # 0.33 (Fen 261206: "never open to any side"): the ground is one solid whose edge is the section's block: a
    # wall on each of the four sides, its top on the cut terrain (they meet), an underside; plain earth here
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    from ridge_blender import ground_view

    wall = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    names = [m.name for m in wall.data.materials]
    assert "Ridge soil: Earth" in names and "Ridge soil: Underside" in names
    wv = np.array([tuple(wall.matrix_world @ v.co) for v in wall.data.vertices])
    on_sides = [np.abs(wv @ np.array(pl_[:3]) + pl_[3]) < 1e-3 * sc for pl_ in block]
    assert all(m.sum() >= 4 for m in on_sides)  # a face on each of the four sides
    earth = names.index("Ridge soil: Earth")
    tops = set()
    for f in wall.data.polygons:
        if f.material_index == earth:
            zs_ = sorted(((wall.data.vertices[v].co.z, v) for v in f.vertices), reverse=True)
            tops |= {zs_[0][1], zs_[1][1]}
    copies = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY
              and str(bpy.data.objects[o[section_solid.SOURCE]].get("ridge_kind")).startswith("terrain:")]  # fmt: skip
    trees = []
    for o in copies:
        m = o.matrix_world
        trees.append(BVHTree.FromPolygons([tuple(m @ v.co) for v in o.data.vertices],
                                          [tuple(p.vertices) for p in o.data.polygons]))  # fmt: skip
    gap = []
    for i in sorted(tops):
        p = wv[i]
        hits = [t.ray_cast(Vector((p[0], p[1], p[2] + 50 * sc)), Vector((0, 0, -1))) for t in trees]
        zs_hit = [h[0].z for h in hits if h[0] is not None]
        if zs_hit:
            gap.append(abs(max(zs_hit) - p[2]))
    assert gap and max(gap) < 2e-3 * sc  # (soil and terrain match)
    assert ground_solid_open(s) == 0  # (walls and underside meet: nothing open)
    under = [f for f in wall.data.polygons if f.material_index == names.index("Ridge soil: Underside")]
    assert len(under) > 10
    line = next(o for o in bpy.data.objects if o.get("ridge_kind") == "section_outline")
    # 0.33: a line of the linework hub (its "Section cut outline" weight), not a tube
    assert line.type == "MESH" and line.get("ridge_line_kind") == "section_outline" and len(line.data.edges) >= 8
    assert not s.pending_edits()

    # moved in the view: the cut follows; the IFC takes its line at Refresh
    obj.matrix_world = Matrix.Translation((0.0, 10.0 * sc, 0.0)) @ obj.matrix_world
    bpy.context.view_layer.update()
    section_view.settle(s)  # (a moment after the move, in Blender itself: a timer)
    pl2 = section_view.planes(s, guid)
    assert keep(pl2[0], 0, 35 * sc) and not keep(pl2[0], 0, 25 * sc)
    moved, _n = drawn()
    assert side(moved, pl2[0]).min() > -1e-3 * sc and side(moved, pl[0]).min() > 9.9 * sc
    assert s.pending_edits().get("section lines") == 1
    assert section_view.take_edits(s) == 1 and not s.pending_edits()
    assert tuple(SectionLine.get(s.project, guid).ends[0]) == pytest.approx((-10.0, 30.0))
    # turned a quarter turn about its origin, the middle of the line (0.31, Fen 261205: "can the origin be at
    # the center of the section ... so thats where its gizmos live"): the line runs north now
    assert tuple(obj.matrix_world.translation)[:2] == pytest.approx((30.0 * sc, 30.0 * sc), abs=1e-4)
    obj.matrix_world = Matrix.Translation(obj.matrix_world.translation) @ Matrix.Rotation(math.pi / 2, 4, "Z")
    bpy.context.view_layer.update()
    section_view.take_edits(s)
    a, b = SectionLine.get(s.project, guid).ends
    assert tuple(b - a) == pytest.approx((0.0, 80.0), abs=1e-3)

    # flipped: the arrow and planes on the other side; a rebuild keeps the object (nothing made again)
    name, key = obj.data.name, obj.get(section_view.KEY)
    s.build_view()
    assert section_view.object_of(guid).get(section_view.KEY) == key
    assert section_view.object_of(guid).data.name == name
    before = section_view.arrow(s, section_view.object_of(guid))
    lists.set_option("sections", guid, "flip", True)
    after = section_view.arrow(s, section_view.object_of(guid))
    d0 = np.subtract(before[0][1], before[0][0])
    d1 = np.subtract(after[0][1], after[0][0])
    assert float(np.dot(d0, d1)) < 0  # (it faces the other way now)

    # its camera: orthographic, on the line's middle, looking the way it faces, as deep as its depth
    lists.set_option("sections", guid, "camera", True)
    assert s.sections.section_camera == guid
    cam = next(c for c in section_view.object_of(guid).children if c.get("ridge_kind") == section_view.CAMERA)
    bpy.context.view_layer.update()
    assert cam.data.type == "ORTHO" and cam.data.clip_end == pytest.approx(30.0 * sc)
    assert bpy.context.scene.camera is cam
    at = cam.matrix_world.translation
    assert (at.x / sc, at.y / sc) == pytest.approx((30.0, 30.0), abs=1e-3)  # the middle of the line, now going north
    looks = cam.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
    assert (looks.x, looks.y, looks.z) == pytest.approx((1.0, 0.0, 0.0), abs=1e-4)  # north-going, facing right: east
    assert not s.pending_edits()  # (the camera is display only too)
    # its drawing
    assert bpy.ops.ridge.list_action(key="sections", action="section_pdf") == {"FINISHED"}

    # stop cutting; remove it: its object and camera go
    lists.set_option("sections", guid, "camera", False)
    lists.set_option("sections", guid, "cut", False)
    assert s.sections.section_cutting == ""
    assert not [o for o in bpy.data.objects if o.type == "MESH" and o.modifiers.get(section_view.CUT)]
    assert drawn()[1] == whole_faces  # the whole model again
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "soil_section_wall"]
    lists.select("sections", guid)
    assert bpy.ops.ridge.list_remove(key="sections") == {"FINISHED"}
    assert section_view.objects() == {} and not [
        o for o in bpy.data.objects if o.get("ridge_kind") == section_view.CAMERA
    ]


def test_the_model_for_augmented_reality(opened, tmp_path):  # noqa: F811
    """Advanced > Augmented Reality (0.26, Fen 261204): a USDZ of what shows, its origin at the
    standing point with an arrow to the north, nothing in the scene moved; and the trimmed IFC."""
    import zipfile

    import ifcopenshell
    from ridge_blender import ar
    from ridge_blender.ridge_core import plants
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc = s.scale
    oak = s.project.model.by_guid(s.plants.add_plant_kind("Quercus alba", "Tree"))
    grade = GradeSampler(s.project, s.sid)
    for k in range(3):
        plants.place_plant(s.project, oak, 20.0 + 6.0 * k, 20.0, grade, sid=s.sid)
    s.build_view()
    before = {o.name: tuple(round(v, 5) for row in o.matrix_world for v in row) for o in bpy.data.objects}
    scenes, cols = len(bpy.data.scenes), len(bpy.data.collections)
    objs = ar.objects_to_send(s)
    kinds = {o.get("ridge_kind") for o in objs}
    assert "terrain:finished" in kinds and "plant" in kinds and "section" not in kinds
    bpy.context.scene.cursor.location = (25.0 * sc, 20.0 * sc, 0.0)
    out = ar.export_usdz(s, tmp_path / "site AR")
    assert out["path"].suffix == ".usdz" and out["bytes"] > 1000 and out["triangles"] > 100
    assert out["standing"][:2] == pytest.approx((25.0, 20.0))
    assert "turn it until the red arrow points north" in ar.said(out)
    with zipfile.ZipFile(out["path"]) as z:  # a USDZ: a zip whose first file is the USD
        assert z.namelist()[0].endswith((".usdc", ".usda", ".usd"))
    # nothing of the scene was moved or left behind
    after = {o.name: tuple(round(v, 5) for row in o.matrix_world for v in row) for o in bpy.data.objects}
    assert after == before and len(bpy.data.scenes) == scenes and len(bpy.data.collections) == cols
    assert not s.pending_edits()
    # read back: the standing point is the origin (the ground there at height 0), Y up, in metres
    bpy.ops.wm.usd_import(filepath=str(out["path"]))
    got = [o for o in bpy.data.objects if o.name not in before and o.type == "MESH"]
    mark = next(o for o in got if "Standing" in o.name)
    lo = [min((o.matrix_world @ v.co)[k] for o in [mark] for v in o.data.vertices) for k in range(3)]
    hi = [max((o.matrix_world @ v.co)[k] for o in [mark] for v in o.data.vertices) for k in range(3)]
    assert abs(lo[0] + hi[0]) < 1e-3 and hi[1] == pytest.approx(1.6, abs=1e-3) and abs(hi[2]) < 0.05
    zs = [(o.matrix_world @ v.co) for o in got if o is not mark for v in o.data.vertices]
    near = [p.z for p in zs if abs(p.x) < 1.0 and abs(p.y) < 1.0 and abs(p.z) < 3.0]
    assert near and min(abs(z) for z in near) < 0.3  # the ground under the standing point: at the origin
    for o in got:
        bpy.data.objects.remove(o, do_unlink=True)
    # the trimmed IFC, from the same caret
    assert bpy.ops.ridge.ar_ifc(filepath=str(tmp_path / "site AR.ifc")) == {"FINISHED"}
    m = ifcopenshell.open(str(tmp_path / "site AR.ifc"))
    assert len(m.by_type("IfcAnnotation")) == 0 and len(m.by_type("IfcMapConversion")) >= 1


def test_a_tabletop_model_for_augmented_reality(opened, tmp_path):  # noqa: F811
    """Fen 261210: "the USDZ didnt seem to work ... I'd love to get at least a tabletop version going". Apple's viewer
    stands a model on its lowest point: a tabletop model, scaled, its origin under its middle at its bottom, sits on
    a table anywhere; a full-size one on sloping ground says how far it will float."""
    from ridge_blender import ar

    s = opened
    s.build_view()
    before = set(bpy.data.objects.keys())
    lo, hi = ar._bounds(ar.objects_to_send(s))
    unit = bpy.context.scene.unit_settings.scale_length or 1.0
    out = ar.export_usdz(s, tmp_path / "table", size="200")
    assert out["scale"] == pytest.approx(1 / 200) and "tabletop model at 1:200" in ar.said(out)
    assert out["across_m"] == pytest.approx(max(hi[0] - lo[0], hi[1] - lo[1]) * unit / 200, rel=1e-3)
    bpy.ops.wm.usd_import(filepath=str(out["path"]))
    got = [o for o in bpy.data.objects if o.name not in before and o.type == "MESH" and "Standing" not in o.name]
    pts = np.array([tuple(o.matrix_world @ v.co) for o in got for v in o.data.vertices])
    size = pts.max(axis=0) - pts.min(axis=0)
    assert max(size[0], size[1]) == pytest.approx(out["across_m"], rel=0.02)  # (metres, as written)
    assert abs(pts[:, 2].min()) < 0.01  # sits on the table: its lowest point at the origin
    mid = (pts.max(axis=0) + pts.min(axis=0)) / 2
    assert abs(mid[0]) < 0.02 * out["across_m"] and abs(mid[1]) < 0.02 * out["across_m"]
    for o in [o for o in bpy.data.objects if o.name not in before]:
        bpy.data.objects.remove(o, do_unlink=True)
    # full size where the ground falls away: how far it floats is said
    bpy.context.scene.cursor.location = (float(hi[0]) - 1.0, float(hi[1]) - 1.0, 0.0)
    try:
        full = ar.export_usdz(s, tmp_path / "site", size="full")
    except ValueError:  # (that corner off the terrain: the middle instead)
        bpy.context.scene.cursor.location = (float(lo[0] + hi[0]) / 2, float(lo[1] + hi[1]) / 2, 0.0)
        full = ar.export_usdz(s, tmp_path / "site", size="full")
    assert full["floats_ft"] >= 0
    if full["floats_ft"] > 1:
        assert "lowest point" in ar.said(full)


def test_an_object_the_cut_hides_is_not_read_as_reshaped(opened):  # noqa: F811
    """Review of 0.26 to 0.28 (261205): the cut switches off objects on the viewer's side with
    hide_viewport, and Blender then gives such an object's mesh without its modifiers. An object with
    a modifier (a rock smoothed with Subdivision) read as "reshaped" the moment a section cut hid it,
    and the next Refresh would have written its unsmoothed mesh to the IFC."""
    from test_blender import C, _cube

    from ridge_blender import lists, section_view
    from ridge_blender.ridge_core import objects as ridge_objects

    s = opened
    sc = s.scale
    rock = _cube("Smooth rock", 1.0)
    rock.location = (0.0, -40.0 * sc, 0.0)
    rock.modifiers.new("Smooth", "SUBSURF").levels = 2
    C("group:entourage").objects.link(rock)
    bpy.ops.ridge.refresh()
    assert not s.pending_edits()
    rock = bpy.data.objects[s.mapping[rock["ridge_guid"]]]
    stored = len(ridge_objects.mesh_of(s.project.model.by_guid(rock["ridge_guid"]))[0])
    assert rock.modifiers and stored > 8  # (the IFC holds the smoothed shape)
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    assert s.sections.section_cutting == lists.current("sections")  # (0.44: a new section cuts at once)
    assert rock.hide_viewport  # (on the viewer's side of the cut: switched off)
    assert not s.pending_edits()
    bpy.ops.ridge.refresh()
    assert len(ridge_objects.mesh_of(s.project.model.by_guid(rock["ridge_guid"]))[0]) == stored
    section_view.cut(s, "")
    assert not rock.hide_viewport and not s.pending_edits()


def test_the_draft_cut_and_back_to_the_exact_one(opened):  # noqa: F811
    """0.30 (Fen 261205: "we can always have a draft / exact toggle too defaulted to exact"): Exact cut
    off, the model is cut by the modifier that follows at once (whole triangles dropped) and nothing is
    sliced; on again, it is sliced; stopped, everything the cut made is gone and every mesh is shown."""
    from ridge_blender import lists, section_solid, section_view

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    assert s.sections.section_exact
    lists.set_option("sections", guid, "cut", True)

    def made():
        return [o for o in bpy.data.objects if o.get("ridge_kind") in (section_solid.COPY, section_solid.OUTLINE)]

    def modified():
        return [o for o in bpy.data.objects if o.type == "MESH" and o.modifiers.get(section_view.CUT)]

    assert made() and not modified() and section_solid.LAST["seconds"] < 1.0
    lists.set_option("sections", guid, "exact", False)
    assert not made() and modified()
    assert not [o for o in bpy.data.objects if o.get(section_solid.OFF)]  # (the originals shown again)
    lists.set_option("sections", guid, "exact", True)
    assert made() and not modified()
    # the cut meshes keep what they are drawn with: their materials and UVs
    for c in [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]:
        src = bpy.data.objects[c[section_solid.SOURCE]]
        assert [m.name for m in c.data.materials] == [m.name for m in src.data.materials]
        if c.type == "MESH" and src.type == "MESH":  # (0.31: context and contours are cut too: lines)
            assert len(c.data.uv_layers) == len(src.data.uv_layers)
    lists.set_option("sections", guid, "cut", False)
    assert not made() and not modified() and not [o for o in bpy.data.objects if o.get(section_solid.OFF)]
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "soil_section_wall"]
    assert not s.pending_edits()


def test_the_section_follows_its_points_bends_keeps_soil_under_hardscape_and_cuts_context(opened):  # noqa: F811
    """Fen 261205, with screenshots: moving the section's points in Edit Mode "didnt actually change the
    section cut"; "can a line be not totally straight"; "the soil below hardscape should stay ... right now
    it totally removes it" (and the gaps at the block's corners, the same thing); "Can the sections also cut
    the context information, so that stuff isnt floating around"; and "can it wait until the line is
    finished moving to redraw?"."""
    import shapely

    from ridge_blender import lists, section_solid, section_view

    s = opened
    sc = s.scale
    patio = [(10.0, 10.0), (30.0, 10.0), (30.0, 40.0), (10.0, 40.0)]  # across the line, inside its depth
    s.hardscape.add_hardscape("Area", "Patio", "", patio)
    s.build_view()
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    obj = section_view.object_of(guid)

    # the soil goes on under the patio: the front wall's top runs unbroken from x -10 to 70
    def wall_xs():
        from ridge_blender import ground_view

        wall = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
        front = section_solid.blocks(s, guid)[0][0][1]
        wv = np.array([tuple(wall.matrix_world @ v.co) for v in wall.data.vertices])
        on = np.abs(wv @ np.array(front[:3]) + front[3]) < 1e-3 * sc
        return np.sort(wv[on, 0] / sc)

    xs = wall_xs()
    assert xs.min() < -9.0 and xs.max() > 69.0
    # (no gap under the patio, x 10 to 30: 0.50, a wall has only the points it needs, at most 12 ft apart)
    assert np.diff(np.unique(np.round(xs, 1))).max() < 13.0
    # context is cut too (0.33: by the linework hub, whenever it is drawn): its lines only inside the block
    ctx = [o for o in bpy.data.objects if o.get("ridge_kind") == "context"]
    assert ctx and all(o.get("ridge_line_kind") for o in ctx)
    band = shapely.box(-10.01, 19.99, 70.01, 50.01)
    shown_any = False
    for c in ctx:  # (a layer wholly outside the block: nothing of it drawn)
        co = np.empty(len(c.data.vertices) * 3)
        c.data.vertices.foreach_get("co", co)
        w = co.reshape(-1, 3)[:, :2] / sc
        shown_any |= bool(len(w))
        assert shapely.contains_xy(band, w[:, 0], w[:, 1]).all()
    assert shown_any

    # its points moved (as in Edit Mode): the last one drawn in to x 40; the section is 50 long now
    sp = obj.data.splines[0]
    sp.points[len(sp.points) - 1].co.x -= 30.0 * sc  # (the line's last point: 0.33, no tick after it)
    obj.data.update_tag()
    bpy.context.view_layer.update()
    section_view.settle(s)
    assert section_view.take_edits(s) == 1
    from ridge_blender.ridge_core.sectionviews import SectionLine

    assert SectionLine.get(s.project, guid).length == pytest.approx(50.0, abs=0.01)
    assert wall_xs().max() == pytest.approx(40.0, abs=0.05)  # (the cut followed its points)

    # a bend: a point added in the middle and moved north; two blocks that meet where it bends, no wall there
    s.build_view()
    obj = section_view.object_of(guid)
    cu = obj.data
    pts = [tuple(q.co)[:3] for q in cu.splines[0].points]
    mid = ((pts[0][0] + pts[1][0]) / 2.0, (pts[0][1] + pts[1][1]) / 2.0 + 10.0 * sc, 0.0)
    cu.splines.clear()
    sp = cu.splines.new("POLY")
    sp.points.add(2)
    for q, v in zip(sp.points, [pts[0], mid, pts[1]]):
        q.co = (*v, 1.0)
    cu.update_tag()
    assert section_view.take_edits(s) == 1
    sec = SectionLine.get(s.project, guid)
    assert len(sec.points) == 3 and len(sec.bends) == 1
    s.build_view()
    blks = section_solid.blocks(s, guid)
    assert len(blks) == 2 and [side for side, _p in blks[0]].count(section_solid.JOINT) == 1
    assert section_solid.build(s)["runs"] >= 4  # (front, back and end walls; none where the two meet)
    # 0.34 (Fen 261207: "small gaps in the section cut lines"): nothing of the ground's walls, and no upright outline,
    # on the plane where the two pieces meet (a slit walled on both sides, a double line there)
    from ridge_blender import ground_view

    joint = np.array(next(p_ for side, p_ in blks[0] if side == section_solid.JOINT), float)
    wall = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    on_joint = 0
    for f in wall.data.polygons:
        if len(f.vertices) != 4:
            continue
        q = np.array([tuple(wall.matrix_world @ wall.data.vertices[i].co) for i in f.vertices])
        if (np.abs(q @ joint[:3] + joint[3]) < 1e-3 * sc).all():
            on_joint += 1
    assert on_joint == 0
    out = next(o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.OUTLINE)
    ov = np.array([tuple(out.matrix_world @ v.co) for v in out.data.vertices])
    assert ov.size

    # moving: the quick cut follows at once; the exact one is made once it has stopped
    section_view._moving(s)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    assert [o for o in bpy.data.objects if o.type == "MESH" and o.modifiers.get(section_view.CUT)]
    section_view.settle(s)
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    assert not [o for o in bpy.data.objects if o.type == "MESH" and o.modifiers.get(section_view.CUT)]
    lists.set_option("sections", guid, "cut", False)


def test_section_views_main_switch_turns_the_section_tools_off_and_back(opened):  # noqa: F811
    """Fen 261206: "a main toggle at the top of the section panel that just turns the sections tools as a whole on
    or off": off, no line, cut or camera and the model whole; on, the cut that was on comes back."""
    from ridge_blender import lists, section_solid, section_view, ui, view

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    assert s.sections.section_cutting == guid and [
        o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY
    ]
    ui.RIDGE_PT_sections.draw_header(type("P", (), {"layout": _Layout([])})(), bpy.context)  # (its prop exists)
    bpy.context.scene.ridge_sections_on = False
    assert s.sections.section_cutting == ""
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    col = view.collection(view.SUB + "section_lines")
    lc = next(lc for lc in _walk(bpy.context.view_layer.layer_collection) if lc.collection == col)
    assert lc.hide_viewport or lc.exclude
    bpy.context.scene.ridge_sections_on = True
    assert s.sections.section_cutting == guid and section_view.object_of(guid) is not None
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    lists.set_option("sections", guid, "cut", False)


def test_hardscape_cut_by_a_section_is_solid_in_its_own_material(opened):  # noqa: F811
    """Fen 261213 (0.56.3): "Where sections cut hardscape, they should show as solid hardscape material... now
    theyre 'hollow' or the same color as the soil." The cut faces of a hardscape are filled, in its material."""
    import bmesh

    from ridge_blender import lists, section_solid

    s = opened
    sc = s.scale
    s.hardscape.add_hardscape("Area", "Patio", "", [(10.0, 10.0), (30.0, 10.0), (30.0, 40.0), (10.0, 40.0)])
    s.build_view()
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    try:
        copies = [o for o in section_solid._copies() if str(o.get("ridge_section_kind", "")).startswith("hardscape")]
        assert copies
        front = section_solid.blocks(s, guid)[0][0][1]
        n = np.array(front[:3])
        for c in copies:
            src = bpy.data.objects[c[section_solid.SOURCE]]
            bm = bmesh.new()
            bm.from_mesh(src.data)
            closed = all(not e.is_boundary for e in bm.edges)
            bm.free()
            if not closed:
                continue  # (only a closed solid has an inside to show)
            bm = bmesh.new()
            bm.from_mesh(c.data)
            assert all(not e.is_boundary for e in bm.edges), "the cut left the hardscape hollow"
            mw = c.matrix_world
            # (0.58.0: the cut face stands a hair in front of the plane, where the soil's cut face is: Fen 261213, "Soil
            # should not show through the hardscape")
            ahead = section_solid.CAP_AHEAD_M / s.project.length_unit.metres * sc
            side = [[np.dot(n, tuple(mw @ v.co)) + front[3] for v in f.verts] for f in bm.faces]
            on = [f for f, sd in zip(bm.faces, side) if all(abs(x + ahead) < 1e-3 * sc for x in sd)]
            assert on, "no face on the cut, in front of the soil's"
            used = {f.material_index for f in bm.faces if f not in on}
            assert all(f.material_index in used for f in on)  # (its own material, not a new one)
            bm.free()
    finally:
        lists.set_option("sections", guid, "cut", False)


def test_section_views_switched_on_cuts_by_default(opened):  # noqa: F811
    """Fen 261213 (0.56.3): "Under section, cut in viewport should default to on." Switched on with no cut
    chosen yet in this project, Section Views cuts at the picked section (else the first)."""
    from ridge_blender import lists, props, section_view

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    bpy.context.scene.ridge_sections_on = False
    props._SECTIONS_WERE.update(cutting="", camera="", project=None, on=None)  # as just opened, nothing chosen
    bpy.context.scene.ridge_sections_on = False  # (off when already off is no choice: Site A, 0.56.5)
    bpy.context.scene.ridge_sections_on = True
    assert s.sections.section_cutting == guid and section_view.object_of(guid) is not None
    lists.set_option("sections", guid, "cut", False)  # cut switched off by hand: off stays off
    bpy.context.scene.ridge_sections_on = False
    bpy.context.scene.ridge_sections_on = True
    assert s.sections.section_cutting == ""


def test_one_section_at_a_time_by_its_dot_and_one_work_area_the_same(opened):  # noqa: F811
    """0.58.0 (Fen 261213): "If I make two sections, only one should be able to be selected at a time. When I click
    one, nothing happens, when I double click both get selected but only the last one cuts ... clicking the 'circle'
    ahead of each one ... should turn that one on, and only that one ... Work Area should work exactly the same".
    """
    from ridge_blender import lists, section_solid

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    first = lists.current("sections")
    bpy.context.scene.cursor.location = (30.0 * sc, 60.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    second = lists.current("sections")
    # (its dot is the one in use; 0.102.0: Shift and Ctrl/Cmd still pick several, ARCHITECTURE §9.4)
    assert "sections" not in lists.DOTS and "sections" in lists.MULTI and "sections" in lists.ONE_AT_A_TIME
    try:
        bpy.context.scene.ridge_sections_on = False
        assert bpy.ops.ridge.list_use(key="sections", ident=first) == {"FINISHED"}
        assert bpy.context.scene.ridge_sections_on and s.sections.section_cutting == first
        assert lists.in_use("sections", first) and not lists.in_use("sections", second)
        assert bpy.ops.ridge.list_use(key="sections", ident=second) == {"FINISHED"}
        assert s.sections.section_cutting == second and lists.current("sections") == second
        assert not lists.in_use("sections", first) and section_solid._copies()
        # (Fen 261213: "Im also not seeing the scale bar in the view": it is drawn with the cut, which is now always
        # on with Section)
        from ridge_blender import section_view

        assert [o for o in bpy.data.objects if o.get("ridge_kind") == section_view.BAR] and s.section_bar_labels
        # off with the main switch, on again: the same one cuts
        bpy.context.scene.ridge_sections_on = False
        bpy.context.scene.ridge_sections_on = True
        assert s.sections.section_cutting == second
    finally:
        bpy.context.scene.ridge_sections_on = False
    # a work area: its dot uses it, the Work Area switched on; another's dot uses that one alone
    import shapely

    a1 = s.workareas.add_work_area(shapely.box(0, 0, 40, 40), "One")
    a2 = s.workareas.add_work_area(shapely.box(10, 10, 30, 30), "Two")
    lists.sync_list("work_areas")
    try:
        assert bpy.ops.ridge.list_use(key="work_areas", ident=a1) == {"FINISHED"}
        assert lists.in_use("work_areas", a1) and not lists.in_use("work_areas", a2)
        assert bpy.ops.ridge.list_use(key="work_areas", ident=a2) == {"FINISHED"}
        assert lists.in_use("work_areas", a2) and not lists.in_use("work_areas", a1)
    finally:
        bpy.context.scene.ridge_work_area_on = False


def _walk(lc):
    yield lc
    for c in lc.children:
        yield from _walk(c)


def test_a_touch_that_moves_nothing_keeps_the_exact_cut(opened):  # noqa: F811
    """Fen 261207: "Section cuts are also just not working, you can see from the screenshot that they are turned on,
    but nothings happening." With Bonsai (which touches objects all the time) every touch of the section's object
    counted as a move: the exact cut was taken away for the quick one, again and again, and never came back. Only a
    real move of its line counts now."""
    from ridge_blender import lists, section_view

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    section_view._SOON[0] = False
    obj = section_view.object_of(guid)
    obj["bonsai_touch"] = 1  # what Bonsai does to objects all the time
    obj.update_tag()
    bpy.context.view_layer.update()
    assert not section_view._SOON[0]  # (not read as a move)
    obj.location.x += 5.0 * sc
    bpy.context.view_layer.update()
    assert section_view._SOON[0]  # (a real move: followed)
    section_view.settle(s)
    lists.set_option("sections", guid, "cut", False)


def test_a_file_opened_again_starts_with_nothing_cut(opened):  # noqa: F811
    """Fen 261207: the switch said the model was cut while nothing was: which section cuts the views was kept by the
    session from the file before, so after a file was opened again "Cut in viewport" showed on with nothing cut,
    and ticking it did nothing. A file opened starts with nothing cut, and the switch says so."""
    from ridge_blender import lists, section_view

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    s.sections.section_camera = guid
    assert s.sections.section_cutting == guid
    s.forget()  # (what happens when Blender opens a file)
    assert s.sections.section_cutting == "" and s.sections.section_camera == ""
    assert not section_view._MOVE["draft"] and not section_view._SOON[0]


def test_the_ground_is_cut_only_when_the_terrain_is(opened):  # noqa: F811
    """Fen 261207 (screenshots): a block of ground cut to the section hung under a whole terrain. The ground took
    the section's block whenever a section was set to cut, whether or not the terrain was cut. Now only when it is."""
    from ridge_blender import ground_view, lists, section_view

    s = opened
    sc = s.scale
    whole = ground_view.region(s)
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    section_view.cut(s, "")  # (0.44: a new section cuts at once; this test starts uncut)
    s.sections.section_cutting = guid  # (said to cut, nothing cut yet)
    assert not section_view.is_cut(s)
    assert ground_view.region(s).equals_exact(whole, 1e-6)
    s.sections.section_cutting = ""
    lists.set_option("sections", guid, "cut", True)
    assert section_view.is_cut(s) and ground_view.region(s).area < 0.5 * whole.area
    lists.set_option("sections", guid, "cut", False)


def test_the_terrain_seam_skirts_end_inside_the_ground(opened):  # noqa: F811
    """Fen 261207: "ghost vertical planes are still below the surface": the terrain's seam skirts (short walls hung
    where finer terrain meets coarser) hung below the ground's underside. They end at it now."""
    from ridge_blender import ground_view, view

    s = opened
    s.build_view()
    sc, oh = s.scale, s.project.origin[2]
    tile = next(o for o in bpy.data.objects if o.get("ridge_kind") == "terrain:finished" and o.type == "MESH")
    # a skirt 50 ft deep hung from a point in the middle of a tile, as a seam's would
    v = max(tile.data.vertices, key=lambda q: -abs(q.co.x) - abs(q.co.y))
    p = tile.matrix_world @ v.co
    me = bpy.data.meshes.new("skirt test")
    me.from_pydata([(p.x, p.y, p.z), (p.x + 1.0, p.y, p.z), (p.x + 1.0, p.y, p.z - 50 * sc), (p.x, p.y, p.z - 50 * sc)],
                   [], [(0, 1, 2, 3)])  # fmt: skip
    ob = bpy.data.objects.new("skirt test", me)
    ob["ridge_kind"] = "terrain:finished"
    view.collection("group:terrain").objects.link(ob)
    ground_view._LAST.clear()
    ground_view.show(s)
    low = min((ob.matrix_world @ q.co).z for q in ob.data.vertices)
    assert low > p.z - 20 * sc  # (raised to the underside: the soil there is a few feet deep)
    bpy.data.objects.remove(ob)


def test_a_new_sections_cut_shows_the_seam_skirts_as_raised(opened):  # noqa: F811
    """Fen 261213 ("the underside of the soil is jagged"; a new section, near the edge of the project area, Soils and
    Section on). On his file a block hung 6 ft below the ground's underside where the project's terrain meets the
    background: the cut copied the terrain, then the ground, drawn after it, raised the seam skirts to its new
    underside, and the cut, finding the same meshes, kept its copy of them as they were."""
    from ridge_blender import section_solid, stage, view

    s = opened
    s.build_view()
    sc = s.scale
    tile = next(o for o in bpy.data.objects if o.get("ridge_kind") == "terrain:finished" and o.type == "MESH")
    v = max(tile.data.vertices, key=lambda q: -abs(q.co.x) - abs(q.co.y))
    p = tile.matrix_world @ v.co
    me = bpy.data.meshes.new("skirt test")
    ys = [p.y + k * sc for k in range(-15, 16)]  # (a point every foot across the section's band)
    pts = [(p.x, y, p.z) for y in ys] + [(p.x, y, p.z - 50 * sc) for y in ys]
    n = len(ys)
    me.from_pydata(pts, [], [(k, k + 1, n + k + 1, n + k) for k in range(n - 1)])
    ob = bpy.data.objects.new("skirt test", me)
    ob["ridge_kind"] = "terrain:finished"
    view.collection("group:terrain").objects.link(ob)
    try:
        bpy.context.scene.cursor.location = (p.x + 60 * sc, p.y + 60 * sc, 0.0)  # a section elsewhere first: the
        assert bpy.ops.ridge.add_section(how="CURSOR", length=20.0) == {"FINISHED"}  # skirt is outside its ground
        bpy.context.scene.cursor.location = (p.x, p.y, 0.0)
        assert bpy.ops.ridge.add_section(how="CURSOR", length=60.0) == {"FINISHED"}  # then one through it
        copy = next(o for o in bpy.data.objects if o.get(section_solid.SOURCE) == ob.name)
        low = min((copy.matrix_world @ q.co).z for q in copy.data.vertices)
        assert low > p.z - 20 * sc  # its copy in the cut raised to the ground's underside, not 50 ft down
        kept = (copy.name, copy.data.name)
        stage.update(s, force=True)  # and again: nothing more to do, the copy kept
        assert kept[0] in bpy.data.objects and bpy.data.objects[kept[0]].data.name == kept[1]
    finally:
        bpy.data.objects.remove(ob)


def test_a_section_off_the_terrain_is_no_fault_of_the_view(opened):  # noqa: F811
    """0.58.0 (found looking into Fen's jagged underside): a section drawn wholly off the terrain cuts nothing, as it
    should; the view check called that "no terrain to be seen, no ground under the terrain"."""
    from ridge_blender import selfcheck, stage

    s = opened
    s.build_view()
    sc = s.scale
    bpy.context.scene.cursor.location = (5000.0 * sc, 5000.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=40.0) == {"FINISHED"}
    stage.update(s, force=True)
    said = selfcheck.problems(s)
    assert not [b for b in said if "no terrain is to be seen" in b or "no ground under" in b], said


def test_the_section_line_moves_up_and_down_hides_with_its_switch_and_has_a_scale_bar(opened):  # noqa: F811
    """Fen 261207: "Can the section line be moved vertically, so that I can get it up and out of the way?"; "a little
    scale bar next to say the right side of the section cut ... default to 0-50-100-500 feet"; "Turning off section
    view turns off the section line too (in blender right now the line always shows)"."""
    from ridge_blender import lists, section_view, view
    from ridge_blender.ridge_core.sectionviews import SectionLine

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    obj = section_view.object_of(guid)
    assert not obj.lock_location[2]
    obj.location.z += 20.0 * sc  # moved up in the view
    bpy.context.view_layer.update()
    section_view.take_edits(s)
    assert SectionLine.get(s.project, guid).params["line_height"] == pytest.approx(20.5, abs=0.05)
    section_view.build(s)
    obj = section_view.object_of(guid)
    assert obj.matrix_world.translation.z / sc - s.project.origin[2] - obj["ridge_top"] == pytest.approx(
        20.5, abs=0.05
    )
    # the scale bar beside the cut, its marks as Advanced says
    lists.set_option("sections", guid, "cut", True)
    bars = [o for o in bpy.data.objects if o.get("ridge_kind") == section_view.BAR]
    assert len(bars) == 1 and [q["text"] for q in s.section_bar_labels] == ["0", "25", "50", "100 ft"]
    lists.set_option("sections", guid, "cut", False)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_view.BAR]
    # Section Views off: drawn again (as when a file opens), the line stays hidden
    bpy.context.scene.ridge_sections_on = False
    s.build_view()
    col = view.collection(view.SUB + "section_lines")
    lc = next(lc for lc in _walk(bpy.context.view_layer.layer_collection) if lc.collection == col)
    assert lc.hide_viewport
    bpy.context.scene.ridge_sections_on = True


def test_a_section_line_is_a_curve_drawn_with_blenders_own_tools(opened):  # noqa: F811
    """Fen 261208: "Can the section be a curve object so that when its in edit mode the regular draw tools
    work? Then making a new one should first give the option to draw a new line, and by default include a
    line through the middle of the model." His diagnostics showed the mesh line's reader failing on every
    redraw while he was in Edit Mode ("foreach_get(..) sequence length mismatch", section_view.py:185)."""
    from ridge_blender import lists, section_view
    from ridge_blender.ridge_core import log as ridge_log
    from ridge_blender.ridge_core.sectionviews import SectionLine

    s = opened
    sc = s.scale
    # by default: a line through the middle of the model, from one side of its ground to the other
    assert bpy.ops.ridge.add_section() == {"FINISHED"}
    guid = lists.current("sections")
    a, b = SectionLine.get(s.project, guid).ends
    (x0, y0), (x1, y1) = s.sections.middle_section_ends()
    assert tuple(a) == pytest.approx((x0, y0), abs=0.01) and tuple(b) == pytest.approx((x1, y1), abs=0.01)
    assert y0 == pytest.approx(y1) and x1 - x0 > 50.0
    obj = section_view.object_of(guid)
    assert obj.type == "CURVE" and section_view.one_line(obj) and len(obj.data.splines[0].points) == 2
    assert not s.pending_edits()

    # in Edit Mode nothing fails, redraw after redraw
    ridge_log.clear()
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        assert section_view.pending(s) == 0
        assert section_view.line_of(obj, sc) is not None
        assert section_view.arrow(s, obj)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    assert not [r for r in ridge_log.recent() if "WARNING" in str(r) or "foreach_get" in str(r)]
    # a line drawn beside the first (what Blender's Draw tool does): a Bezier of three points
    sp = obj.data.splines.new("BEZIER")
    sp.bezier_points.add(2)
    for bp, (x, y) in zip(sp.bezier_points, [(-20.0, -10.0), (0.0, 10.0), (20.0, -10.0)]):
        bp.co = (x * sc, y * sc, 0.0)
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    assert not section_view.one_line(obj)
    assert section_view.take_edits(s) == 1  # the line drawn last is the section's line
    pts = SectionLine.get(s.project, guid).points
    m = np.array(obj.matrix_world)
    first = (m @ np.array([-20.0 * sc, -10.0 * sc, 0.0, 1.0]))[:2] / sc
    last = (m @ np.array([20.0 * sc, -10.0 * sc, 0.0, 1.0]))[:2] / sc
    assert tuple(pts[0]) == pytest.approx(tuple(first), abs=0.02)
    assert tuple(pts[-1]) == pytest.approx(tuple(last), abs=0.02)
    assert 3 <= len(pts) <= section_view.SIMPLER_OVER  # (a curve followed with a few bends, not hundreds)
    section_view.build(s)
    obj = section_view.object_of(guid)
    assert section_view.one_line(obj) and not s.pending_edits()  # (put in order: its one plain line)

    # "Draw its line": the same line to start from, in Edit Mode, ready to be drawn again
    assert bpy.ops.ridge.add_section(how="DRAW") == {"FINISHED"}
    new = section_view.object_of(lists.current("sections"))
    assert new is not obj and new.type == "CURVE" and new.mode == "EDIT"
    bpy.ops.object.mode_set(mode="OBJECT")

    # a file from before 0.36: its mesh line becomes a curve where it lay
    old_pts = SectionLine.get(s.project, guid).points.copy()
    name = obj.name
    me = bpy.data.meshes.new("old line")
    me.from_pydata([tuple(p.co)[:3] for p in obj.data.splines[0].points],
                   [(k, k + 1) for k in range(len(obj.data.splines[0].points) - 1)], [])  # fmt: skip
    old = bpy.data.objects.new(name + " old", me)
    old.matrix_world = obj.matrix_world.copy()
    for k in (section_view.KIND, section_view.GUID, section_view.KEY):
        old[k] = obj[k]
    for col in obj.users_collection:
        col.objects.link(old)
    section_view._remove_line(obj)
    assert section_view.object_of(guid).type == "MESH" and not s.pending_edits()
    section_view.build(s)
    assert section_view.object_of(guid).type == "CURVE" and not s.pending_edits()
    assert np.allclose(SectionLine.get(s.project, guid).points, old_pts)


def test_section_views_starts_off_and_a_new_section_turns_it_on(opened):  # noqa: F811
    """Fen 261208: "Can the Section view be turned totally off by default"."""
    from ridge_blender import lists, section_view

    scene = bpy.context.scene
    scene.property_unset("ridge_sections_on")
    assert scene.ridge_sections_on is False  # (as a file that never touched it has it)
    assert bpy.ops.ridge.add_section() == {"FINISHED"}
    assert scene.ridge_sections_on is True
    obj = section_view.object_of(lists.current("sections"))
    assert obj is not None and obj.visible_get()
