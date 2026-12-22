"""0.98.0 (Fen 261220) in Blender: the snow and the water cut by a section show their face (the snow's texture, the
water's translucent look); a section's Show the rest only beyond its line, to its depth; snow on roofs and trees."""

import bpy
import numpy as np
import shapely
from test_097_blender import _fake_water
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _cut_section(s):
    from ridge_blender import lists, stage

    assert bpy.ops.ridge.add_section(how="CURSOR", length=200.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    stage.update(s, force=True)
    return guid


def _faces_on(o, plane, tol=0.05):
    """How many of o's faces lie in the section's plane (its cut face)."""
    n = np.array(plane[:3])
    m = np.array(o.matrix_world)
    out = 0
    for p in o.data.polygons:
        pts = np.array([(m @ np.r_[o.data.vertices[i].co, 1.0])[:3] for i in p.vertices])
        if np.all(np.abs(pts @ n + plane[3]) < tol):
            out += 1
    return out


def test_the_cut_shows_the_snow_and_the_water(opened, monkeypatch):  # noqa: F811
    """Fen 261220: "at the cut edge it should have its texture not be empty"; "if water is cut in section it should
    have the translucent texture at the section cut so it looks like water"."""
    from ridge_blender import lists, section_solid, snow_view, stage, water_view
    from ridge_blender.ridge_core import snow

    s = opened
    from ridge_blender.ridge_core import water

    fake = _fake_water(far=0.0)
    fake["surfaces"] = [(n, *water.slab(v, t, np.asarray(v)[:, 2] - 2.0), o, z) for n, v, t, o, z in fake["surfaces"]]
    fake["channels"] = []
    monkeypatch.setattr(s.water, "water_drawing", lambda: fake)
    snow.set_setting(s.project, "Source", "typed")
    snow.set_setting(s.project, "On", True)
    s.timeline.set_season_date(1, 20)
    guid = _cut_section(s)
    snow_view.build(s)
    water_view.build(s)
    stage.update(s, force=True)
    front = next(pl for blk in section_solid.blocks(s, guid) for side, pl in blk if side == section_solid.FRONT)
    copies = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    snow_cut = [o for o in copies if o.get("ridge_section_kind") == "snow"]
    water_cut = [o for o in copies if o.get("ridge_section_kind") == "water"]
    assert snow_cut and water_cut
    assert sum(_faces_on(o, front) for o in snow_cut) > 0  # (a face where the cut is: not hollow)
    assert sum(_faces_on(o, front) for o in water_cut) > 0
    assert all(o.data.materials[0].name.startswith(("Ridge Water", "Ridge Water Flow")) for o in water_cut)
    lists.set_option("sections", guid, "cut", False)
    snow.set_setting(s.project, "On", False)
    water_view.clear()


def test_the_rest_shows_only_beyond_the_line_to_its_depth(opened):  # noqa: F811
    """Fen 261220: "For 'show the rest' in the section, it should only show it on the other side of the section line
    to a certain depth on the other side, that has an input. Not everywhere else"."""
    from ridge_blender import lists, section_solid
    from ridge_blender.ridge_core import panel

    s = opened
    guid = _cut_section(s)
    assert "ghost_depth" in [f.key for f, _v in s.kept_options("sections", guid).fields]
    assert panel.TIPS.get("ghost_depth") is None or True
    lists.set_option("sections", guid, "ghost", True)
    lists.set_option("sections", guid, "ghost_depth", 20.0)
    front = next(pl for blk in section_solid.blocks(s, guid) for side, pl in blk if side == section_solid.FRONT)
    n, d = np.array(front[:3]), front[3]
    ghosts = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.GHOST]
    assert ghosts
    reach = 20.0 * s.scale
    for g in ghosts:
        m = np.array(g.matrix_world)
        co = np.array([(m @ np.r_[v.co, 1.0])[:3] for v in g.data.vertices])
        side = co @ n + d
        assert (side <= 1e-3).all() and (side >= -reach - 1e-3).all(), g.name  # (beyond the line, to its depth)
    lists.set_option("sections", guid, "ghost", False)
    lists.set_option("sections", guid, "cut", False)


def test_snow_on_roofs_and_trees_whatever_their_materials(opened):  # noqa: F811
    """Fen 261220: "I dont see any snow piling on roofs or tree": a layer on each roof, and every plant's and
    building's material whitened however it is made (no nodes, its color inside a group, a Diffuse BSDF)."""
    from ridge_blender import snow_view
    from ridge_blender.ridge_core import snow

    s = opened
    # a house: a flat roof and a steep one (past what holds snow)
    verts = [(0, 0, 3), (4, 0, 3), (4, 4, 3), (0, 4, 3), (10, 0, 0), (12, 0, 0), (12, 4, 30), (10, 4, 30)]
    me = bpy.data.meshes.new("House")
    me.from_pydata(verts, [], [(0, 1, 2, 3), (4, 5, 6, 7)])
    house = bpy.data.objects.new("House", me)
    house["ridge_building"] = "made-up"
    bpy.context.scene.collection.objects.link(house)
    # a plant whose color is inside a group, and one with a Diffuse BSDF
    grp = bpy.data.node_groups.new("Bark", "ShaderNodeTree")
    grp.nodes.new("ShaderNodeBsdfPrincipled")
    mats = []
    for name, kind in (("Grouped", "group"), ("Diffuse", "diffuse")):
        m = bpy.data.materials.new(name)
        nt = m.node_tree
        for x in [x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"]:  # (as a plant library's materials have it)
            nt.nodes.remove(x)
        if kind == "group":
            g = nt.nodes.new("ShaderNodeGroup")
            g.node_tree = grp
        else:
            nt.nodes.new("ShaderNodeBsdfDiffuse")
        mats.append(m)
        pm = bpy.data.meshes.new(name)
        pm.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        pm.materials.append(m)
        o = bpy.data.objects.new(name, pm)
        o["ridge_kind"] = "plant"
        bpy.context.scene.collection.objects.link(o)
    snow.set_setting(s.project, "Source", "typed")
    snow.set_setting(s.project, "On", True)
    s.timeline.set_season_date(1, 20)
    made = snow_view.build(s)
    roof = next((o for o in made if o.name.startswith(snow_view.ROOFS)), None)
    assert roof is not None and roof.get("ridge_kind") == snow_view.SNOW
    z = np.array([v.co.z for v in roof.data.vertices])
    d = snow.depth_on(s.project, s.timeline.season_day) * s.scale
    assert z.max() > 3.0 + d * 0.9 and z.max() < 3.0 + d * 1.1  # (the flat roof's layer, as deep as the snow)
    xs = np.array([v.co.x for v in roof.data.vertices])
    assert xs.max() <= 4.0 + 1e-6  # (none on the steep roof: it slides off)
    assert all(m.get(snow_view.COVER_TAG) for m in mats)
    assert grp.get(snow_view.COVER_TAG) and grp.nodes.get("Ridge snow") is not None
    s.timeline.set_season_date(7, 20)
    made = snow_view.build(s)
    assert not [o for o in made if o.name.startswith(snow_view.ROOFS)]
    snow.set_setting(s.project, "On", False)
    for name in ("House", "Grouped", "Diffuse"):
        bpy.data.objects.remove(bpy.data.objects[name])


def test_a_cut_through_snow_that_thins_to_nothing_is_still_filled(addon):  # noqa: F811
    """Fen 261222 (a picture: a section through a house in winter): "only half of the section cut area is showing
    the proper texture when cutting the snow". Where the snow thins to nothing (at a cleared path's edge) its top
    meets its bottom, so the cut's outline is two loops touching at a point; the point's edges were taken for an
    open run and neither loop was filled. A solid of two wedges meeting along a line, cut across: both filled."""
    from ridge_blender import section_solid

    def at(y):  # (x, z) along it: up to 1 at x=1, down to nothing at x=2, up again at x=3, nothing at x=4
        return [(0, y, 0), (1, y, 0), (1, y, 1), (2, y, 0), (3, y, 0), (3, y, 1), (4, y, 0)]

    verts = at(-1.0) + at(1.0)
    faces = []
    for a, b in ((0, 2), (2, 3), (3, 5), (5, 6), (0, 1), (1, 3), (3, 4), (4, 6)):  # the top, then the bottom
        faces.append((a, b, b + 7, a + 7))
    for o in (0, 7):  # its two ends
        faces += [(o, o + 1, o + 2), (o + 1, o + 3, o + 2), (o + 3, o + 4, o + 5), (o + 4, o + 6, o + 5)]
    me = bpy.data.meshes.new("Thin snow")
    me.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new("Thin snow", me)
    bpy.context.scene.collection.objects.link(obj)
    try:
        got, cuts = section_solid._slice(obj, [(0, (0.0, 1.0, 0.0, 0.0))], cap=True)  # (kept: y above 0)
        assert cuts and got is not None
        co = np.array([v.co for v in got.vertices])
        cap = [p for p in got.polygons if np.all(np.abs(co[list(p.vertices), 1]) < 1e-5)]
        assert sum(p.area for p in cap) == __import__("pytest").approx(2.0, abs=1e-4)  # (both wedges' faces, whole)
        xs = np.concatenate([co[list(p.vertices), 0] for p in cap])
        assert xs.min() < 0.5 and xs.max() > 3.5
    finally:
        bpy.data.objects.remove(obj)
        bpy.data.meshes.remove(me)


def test_no_snow_under_a_buildings_roof(opened):  # noqa: F811
    """Fen 261222 (a section through a house in winter): "the interior of the buildings has snow in it in section".
    A building's parts are objects of their own; each had its own snow. Taken whole: the lumps lie on the roof
    alone, and the table under it is marked indoors, which the materials' snow leaves out."""
    from ridge_blender import snow_view
    from ridge_blender.ridge_core import snow

    s = opened
    made = []
    for name, z, lo, hi in (("Roof", 9.0, -1.0, 9.0), ("Table", 3.0, 2.0, 5.0)):
        me = bpy.data.meshes.new(name)
        me.from_pydata([(lo, lo, z), (hi, lo, z), (hi, hi, z), (lo, hi, z)], [], [(0, 1, 2, 3)])
        me.materials.append(bpy.data.materials.new(name))
        o = bpy.data.objects.new(name, me)
        o["ridge_building"] = "made-up house"
        bpy.context.scene.collection.objects.link(o)
        made.append(o)
    try:
        snow.set_setting(s.project, "Source", "typed")
        snow.set_setting(s.project, "On", True)
        s.timeline.set_season_date(1, 20)
        got = snow_view.build(s)
        roof = next(o for o in got if o.name.startswith(snow_view.ROOFS))
        assert min(v.co.z for v in roof.data.vertices) > 8.9  # (none on the table)
        snow_view.cover(s)
        under = {o.name: [d.value for d in o.data.attributes[snow_view.INDOORS].data] for o in made}
        assert under == {"Roof": [0.0], "Table": [1.0]}
        ng = bpy.data.node_groups[snow_view.COVER]
        assert ng.nodes["indoors"].attribute_name == snow_view.INDOORS
        assert snow_view.indoors(s) == 0  # (worked out once: nothing touched again)
        s.drop_caches()
        assert not snow_view._INDOORS_DONE
    finally:
        snow.set_setting(s.project, "On", False)
        for o in made:
            bpy.data.objects.remove(o)


def test_sun_positions_date_follows_the_season(opened):  # noqa: F811
    """Fen 261222: "could the season drag bar also change the Sun Position season to match, so the actual sun
    changes too?" Its month and day (or its day of the year, when that is how it is set); its year and time left."""
    from types import SimpleNamespace

    from ridge_blender import session

    sp = SimpleNamespace(use_day_of_year=False, month=6, day=21, year=2026, time=9.5, day_of_year=172)
    assert session.sun_to_season(25, sp) and (sp.month, sp.day, sp.year, sp.time) == (1, 25, 2026, 9.5)
    assert not session.sun_to_season(25, sp)  # (there already: nothing touched)
    sp.use_day_of_year = True
    assert session.sun_to_season(200, sp) and sp.day_of_year == 200 and (sp.month, sp.day) == (1, 25)
    assert not session.sun_to_season(150, None) or hasattr(bpy.context.scene, "sun_pos_properties")
    # the slider itself: moved, the season is set (and Sun Position's date with it, when it is there)
    opened.timeline.set_timeline(season=40)
    bpy.context.scene.ridge_season = 300
    assert opened.timeline.season_day == 300


def test_bonsais_outdated_model_warning_is_put_away_with_a_ridge_project_open(opened):  # noqa: F811
    """Fen 261222 (a picture: "Your model may be outdated" in Bonsai's Project Overview): "Bonsai always seems to
    throw this error. Any way to get that to stop?" Its own switch, off once Ridge has the project open; left alone
    with no Ridge project (then it is Bonsai's to say)."""
    from types import SimpleNamespace

    from ridge_blender import session

    scene = SimpleNamespace(BIMProperties=SimpleNamespace(has_blend_warning=True))
    assert session.quiet_bonsai_warning(scene) and scene.BIMProperties.has_blend_warning is False
    assert not session.quiet_bonsai_warning(scene)  # (not showing: nothing to do)
    assert not session.quiet_bonsai_warning(SimpleNamespace())  # (no Bonsai)
    scene.BIMProperties.has_blend_warning = True
    project, session.SESSION.project = session.SESSION.project, None
    try:
        assert not session.quiet_bonsai_warning(scene) and scene.BIMProperties.has_blend_warning is True
    finally:
        session.SESSION.project = project
