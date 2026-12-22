"""0.50, the stabilising build (review of 0.48 on Site A, 261211): what Ridge draws is never read as the user's
work, nothing is done again unless what it is made from changed, and the view follows Blender's Undo."""

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _walled_path(s):
    """A cut path with a retaining wall on its left (as test_xsections_blender makes one)."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, profiles
    from ridge_blender.ridge_core.sampling import GradeSampler

    p = s.project
    lists.sync()
    lists.select("xsections", "Crown 6', 2%")
    assert bpy.ops.ridge.add_xsection() == {"FINISHED"}
    lists.rename("xsections", "Crown 6', 2% copy", "Walled path")
    assert bpy.ops.ridge.add_xsection_piece(kind="wall") == {"FINISHED"}
    lists.set_option("xsection_pieces", "0", "side", "left")
    lists.set_option("xsection_pieces", "0", "where", "cut")
    xy = np.array([[-60.0, 0.0], [40.0, 0.0]])
    z = GradeSampler(p, s.sid).sample(xy)
    return grading.add_linear(p, np.column_stack([xy, z - 4.0]), "Cut path", ZMode="keep",
                              profile=profiles.get(p, "Walled path"), sid=s.sid)  # fmt: skip


def test_the_wall_ridge_draws_is_never_written_as_an_object(opened):  # noqa: F811
    """On Site A every Refresh and every Save in Blender added an IfcWall "Retain (retaining wall)", ".001" …
    to the IFC, and said "1 added": the wall Ridge had drawn was not on the list of drawn kinds to pass over. Now
    only an element's own kinds can be read as the user's (view.ELEMENT_KINDS)."""
    from ridge_blender import view, walls_view
    from ridge_blender.ridge_core import objects

    s = opened
    p = s.project
    _walled_path(s)
    s.refresh("delete")
    [wall] = [o for o in bpy.data.objects if o.get("ridge_kind") == walls_view.WALL]
    assert s._diff()["added"] == [] and wall not in s._diff()["ignored"]
    n_objects, n_walls = len(objects.mesh_elements(p)), len(p.model.by_type("IfcWall"))
    ids = {e.id() for e in p.model}
    for _ in range(2):
        s.refresh("delete")
        assert len(objects.mesh_elements(p)) == n_objects and len(p.model.by_type("IfcWall")) == n_walls
        assert {e.id() for e in p.model} == ids  # a Refresh with nothing changed changes nothing in the file
        [wall] = [o for o in bpy.data.objects if o.get("ridge_kind") == walls_view.WALL]
        assert wall.get("ridge_kind") == walls_view.WALL  # (it was turned into an "object" before)
    # every kind Ridge gives an object it draws is passed over, whatever it is called: a made-up one too
    me = bpy.data.meshes.new("made up")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    odd = bpy.data.objects.new("A thing Ridge drew", me)
    odd["ridge_kind"] = "a_kind_of_0_51"
    wall.users_collection[0].objects.link(odd)
    d = s._diff()
    assert odd not in d["added"] and odd not in d["ignored"]
    # the user's own mesh in the same collection still is theirs
    del odd["ridge_kind"]
    assert odd in s._diff()["added"]
    assert set(view.ELEMENT_KINDS) == {"plant", "object"}


def test_the_view_check_finds_nothing_wrong_and_puts_the_switches_back(opened):  # noqa: F811
    """Advanced, Testing, Check the view: random changes of the display switches, the scene checked after each, every
    switch back as it was; and a fault put there by hand is found and said."""
    from ridge_blender import selfcheck, stage

    s = opened
    scene = bpy.context.scene
    s.sections.add_middle_section()
    stage.update(s)
    before = {k: getattr(scene, k) for k in selfcheck.KEPT}
    result = selfcheck.run(s, steps=25, seed=7)
    assert result["steps"] == 25 and result["found"] == [], result["found"]
    assert {k: getattr(scene, k) for k in selfcheck.KEPT} == before and not s.sections.section_cutting
    assert "Nothing wrong found" in selfcheck.said(result)
    assert selfcheck.run(s, steps=25, seed=7)["steps"] == 25  # (the same seed: the same steps, again)
    # a fault: a second ground left behind
    from ridge_blender import ground_view

    ground = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    twin = ground.copy()
    ground.users_collection[0].objects.link(twin)
    assert any("2 grounds" in b for b in selfcheck.problems(s))
    bpy.data.objects.remove(twin)
    assert selfcheck.problems(s) == []
    assert bpy.ops.ridge.view_check(steps=5, seed=3) == {"FINISHED"} and s.view_check["steps"] == 5
    assert stage.times_said()  # (each step of the last update timed: in Copy diagnostics)


def test_ridge_follows_undo(opened):  # noqa: F811
    """0.50 (review 261211): Blender's Undo puts the scene back, not what Ridge remembers of it. After an Undo the
    ground Blender had put back to an older shape was left alone, its key unchanged. Ridge forgets what it drew.
    0.52: and draws NOTHING then (Blender's Redo counts on what the step held still being there; the ground re-made
    after an Undo brought Blender down at the next Redo): the next thing Ridge does draws it."""
    from ridge_blender import undo
    from ridge_blender import ground_view, linestyle, stage

    s = opened
    stage.update(s)
    ground = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    key = ground_view._LAST.get("key")
    assert key and linestyle._CUT_AS  # (what was drawn, and from what, is remembered)
    assert undo.after in bpy.app.handlers.undo_post and undo.after in bpy.app.handlers.redo_post
    # what an Undo does: the scene goes back, the object with what is written on it (here: the ground's mesh
    # emptied and its own key an older one, as an older scene would have them); what Ridge remembers does not
    ground.data.clear_geometry()
    ground["ridge_view_key"] = "as it was before"
    stage.update(s)
    assert len(ground.data.polygons) == 0  # (its key unchanged: left alone. This is what went wrong after Undo)
    n_objects, n_meshes = len(bpy.data.objects), len(bpy.data.meshes)
    undo.after()
    undo.settle()  # (with a window: a moment later, by a timer)
    assert not ground_view._LAST and not linestyle._CUT_AS  # forgotten
    assert (len(bpy.data.objects), len(bpy.data.meshes)) == (n_objects, n_meshes)  # nothing made, nothing removed
    stage.update(s)  # 0.58.0 (Fen's crash report: Blender died drawing in the second after an Undo): not yet
    assert len(ground.data.polygons) == 0 and (len(bpy.data.objects), len(bpy.data.meshes)) == (n_objects, n_meshes)
    undo._STATE["at"] -= 1.0  # (a moment later: Undo has settled)
    stage.update(s)  # the next thing Ridge does
    ground = next(o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND)
    assert len(ground.data.polygons) > 0 and ground_view._LAST.get("key") == key and not s.stage_problems


def _scene_as_drawn():
    """Every object of the Ridge tree: itself, what it shows, its name."""
    from ridge_blender import view

    return {o.name: (o.as_pointer(), o.data.as_pointer() if o.data is not None else 0, o.get("ridge_kind"))
            for o, _c in view.tree_objects()}  # fmt: skip


def _differences(a, b):
    gone = sorted(f"{a[k][2]}: {k}" for k in a if k not in b)
    new = sorted(f"{b[k][2]}: {k}" for k in b if k not in a)
    remade = sorted(f"{a[k][2]}: {k}" for k in a if k in b and a[k][:2] != b[k][:2])
    return {"gone": gone, "new": new, "made again": remade}


def test_the_quiet_refresh(opened):  # noqa: F811
    """Principle 15, guarded for everything at once (0.51; Fen 261211: "Nothing should refresh that hasn't been
    changed, unless necessary"): with nothing changed, a Refresh writes nothing to the file and draws nothing
    again, and even a whole redraw leaves every object, what it shows and its name as they were. Both reviews
    found most faults and most slowness here, one kind of thing at a time (the wall, hardscape, the stations
    and rail previews' names, the context layers, the Alignments' curves). A new kind of thing Ridge draws is
    added to this project."""
    from ridge_blender.ridge_core import hardscape, pset_cache

    s = opened
    p = s.project
    line = _walled_path(s)
    hardscape.add(p, hardscape.AREA, "Terrace", sid=s.sid,
                  coords=[(60, 0, 0), (80, 0, 0), (80, 10, 0), (60, 10, 0), (60, 0, 0)])  # fmt: skip
    assert line is not None
    import shapely

    from ridge_blender.ridge_core import areatin, grading

    pad = grading.add_area(p, shapely.box(-70, -40, -50, -20), 0.0, sid=s.sid)  # (0.59.0: a spot inside an Area)
    areatin.add_spot(p, pad, (-60.0, -30.0, 0.5), sid=s.sid)
    s.workareas.add_work_area(shapely.box(-90, -60, 90, 60), "Most of it")  # (the view cut to it: the ground's walls)
    s.sections.add_middle_section()
    # (0.105.15: a solar clearing, worked out by the first Refresh; its outline and its solar banana)
    if p.site_latlon() is None:
        p.set_site_latlon(42.4, -72.6)
    sun = s.clearings.add_clearing(shapely.box(40, -50, 60, -30), "Sun")
    s.clearings.set_clearing_option(sun, "Kind", "solar")
    s.clearings.set_clearing_option(sun, "ShowBanana", True)
    s.ifc_dirty = True
    s.refresh("delete")
    s.refresh("delete")  # (what settles over two Refreshes has settled)
    ids, writes, drawn = {e.id() for e in p.model}, pset_cache.writes(p.model), _scene_as_drawn()
    kinds = {v[2] for v in drawn.values()}
    assert {
        "areas",
        "clearing_outline",
        "context",
        "contours",
        "earthworks",
        "ground_solid",
        "hardscape",
        "linears",
        "plant",
        "rail_preview",
        "retaining_wall",
        "solar_banana",
        "stations",
        "targets",
        "terrain:finished",
        "tin_spots",
    } <= kinds, sorted(map(str, kinds))
    assert len(drawn) > 5
    s.refresh("delete")
    assert {e.id() for e in p.model} == ids and pset_cache.writes(p.model) == writes  # nothing written
    assert _differences(drawn, _scene_as_drawn()) == {"gone": [], "new": [], "made again": []}
    assert "othing changed" in s.last_refresh_said, s.last_refresh_said
    s.build_view()  # a whole redraw, with nothing changed
    assert _differences(drawn, _scene_as_drawn()) == {"gone": [], "new": [], "made again": []}
    assert {e.id() for e in p.model} == ids


def test_the_ground_under_a_point_cloud_is_kept_for_the_next_opening(opened, tmp_path):  # noqa: F811
    """0.51 (second review): opening Site A looked the ground up under 3 million cloud points every time
    (10.7 of 34 s). It is kept in the project's cache folder, in a file named from the cloud, the points shown
    and every terrain tile's id: another terrain is another file, and the cloud's older ones are removed."""
    from ridge_blender import display
    from ridge_blender.ridge_core import grading
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    grade = GradeSampler(s.project, s.sid)
    gkey = ("guid", 100, 4, "", 0)
    f = s._ground_under_cache("f" * 20, grade, gkey)
    assert f is not None and display._read_ground_under(f, 4) is None  # nothing kept yet
    display._write_ground_under(f, np.array([1.0, 2.0, np.nan, 4.5]))
    back = display._read_ground_under(f, 4)
    assert np.allclose(back, [1.0, 2.0, np.nan, 4.5], equal_nan=True)
    assert display._read_ground_under(f, 5) is None  # another count of points: not this
    assert s._ground_under_cache("f" * 20, GradeSampler(s.project, s.sid), gkey) == f  # the same terrain
    assert s._ground_under_cache("f" * 20, grade, ("guid", 100, 4, "cleared", 0)) != f  # other points shown
    # the terrain graded: other tiles, another file, and the old one goes when the new is written
    xy = np.array([[-20.0, -20.0], [20.0, -20.0], [20.0, 20.0], [-20.0, 20.0], [-20.0, -20.0]])
    z = grade.sample(xy)
    grading.add_area(s.project, xy, float(np.nanmin(z)) - 3.0, "Pit", sid=s.sid)
    s.ifc_dirty = True
    s.refresh("delete")
    g = s._ground_under_cache("f" * 20, GradeSampler(s.project, s.sid), gkey)
    assert g != f
    display._write_ground_under(g, np.zeros(4))
    assert g.exists() and not f.exists()


# Things at a module's top that are kept between calls and are NOT about a project's objects (so a project
# closing has nothing to let go of), each with why.
NOT_A_PROJECTS = {
    "__init__._EXT_PROBLEMS": "RDG's own add-ons that failed to load",
    "undo._STATE": "where Undo's marking stands (reset by undo.forget when a project is let go)",
    "__init__._EXT_LOADED": "RDG's own add-ons that are loaded",
    "cloud_save._OUT": "between before and after a .blend is saved",
    "enum_items._KEEP": "strings Blender needs kept alive for its pulldowns (bounded)",
    "labels._HANDLE": "Blender's draw handler", "labels._WARNED": "what was already said once",
    "material_preview._STATE": "a preview image of Ridge's own",
    "xsection_preview._STATE": "a preview image of Ridge's own",
    "model_library._ENTRIES": "the shared library folder's listing, by its modified time",
    "plant_models._LIB_CACHE": "the shared library folder's listing",
    "plant_looks._BOUNCES": "the user's own render setting, put back when Ridge's is switched off",
    "plant_looks._TURN": "let go by forget_turning", "plant_looks._LOD": "where the eye was",
    "plant_looks._PLACES": "let go with _TURN", "plant_looks._FACTS": "let go by forget_facts (keyed by the model)",
    "props._AGAINST_ITEMS": "pulldown strings", "props._UNIT_ITEMS": "pulldown strings",
    "props._OVERLAY_ITEMS": "pulldown strings", "props._SECTIONS_WERE": "switches as they were",
    "props._TEXTURE_ITEMS": "pulldown strings",  # (0.95.0: the catalogue, the same for every project)
    "ridge_menu._KEYMAPS": "Blender's keymap entries", "list_ops._VERTEX_ITEMS": "pulldown strings",
    "list_ops._LIBRARY_ITEMS": "pulldown strings", "switches._WERE": "switches as they were",
    "ops._PHASE_PLACES": "pulldown strings", "ui._MEMO": "the panel's values, by generation and age",
    "section_view._MOVE": "when the section last moved", "session._ITEMS": "pulldown strings",
    "stage._BUSY": "a flag", "stage._AGAIN": "a flag", "stage._LATER": "a flag",
}  # fmt: skip


def test_everything_remembered_is_let_go(opened):  # noqa: F811
    """Rule 6 of ARCHITECTURE 2.2, as one list (0.51, second review: some 40 things are kept at the top of 20
    modules, and nothing said which of them a closing project must let go). Every dict, list or set kept at a
    module's top is emptied when the project closes (`RidgeBlenderSession.drop_caches`, `stage.reset`), or is on
    the list above with why it is not a project's. A new one that is in neither fails here."""
    import ast
    from pathlib import Path

    import ridge_blender
    from ridge_blender.session import SESSION

    root = Path(ridge_blender.__file__).parent
    kept = {}
    for f in sorted(root.glob("*.py")):
        for node in ast.parse(f.read_text()).body:
            target = value = None
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target, value = node.targets[0], node.value
            elif isinstance(node, ast.AnnAssign):
                target, value = node.target, node.value
            if not isinstance(target, ast.Name) or not isinstance(value, (ast.Dict, ast.List, ast.Set)):
                continue
            name = target.id
            empty = not (getattr(value, "keys", None) or getattr(value, "elts", None))
            holds_none = isinstance(value, ast.Dict) and any(
                isinstance(v, ast.Constant) and v.value in (None, "", 0.0, False) for v in value.values
            )
            if name.startswith("_") and name.isupper() and (empty or holds_none):
                kept[f"{f.stem}.{name}"] = getattr(__import__(f"ridge_blender.{f.stem}", fromlist=[name]), name)
    assert len(kept) > 25, sorted(kept)
    for mod, name in (("analysis_view", "BUILT"),):  # (kept under a public name)
        kept[f"{mod}.{name}"] = getattr(__import__(f"ridge_blender.{mod}", fromlist=[name]), name)
    projects = {k: v for k, v in kept.items() if k not in NOT_A_PROJECTS}
    assert len(projects) >= 12, sorted(projects)
    for v in projects.values():  # something in each, as after a while of work
        if isinstance(v, dict):
            v.setdefault("left over from a test", {})
        elif isinstance(v, list):
            v.append("left over from a test")
        else:
            v.add("left over from a test")
    SESSION.drop_caches()
    left = sorted(k for k, v in projects.items() if "left over from a test" in v)
    assert not left, f"kept after the project closed: {left} (empty them in drop_caches or stage.reset)"


def test_the_ground_is_closed_under_odd_work_areas_and_the_view_check_says_so(opened):  # noqa: F811
    """0.52 (Fen 261212: "make sure that whole soils, soil thickness, work area, section feature is bullet proof").
    Work areas of odd shapes, the earth's depth changed, a section cutting exactly: after each, the view check
    finds nothing, and it now looks at the ground itself (closed: the core's own checks). A work area that holds
    everything is no alarm; one that misses everything is said in the panel and is no alarm either; a ground left
    open by hand is found."""
    import shapely

    from ridge_blender import ground_view, selfcheck, stage

    s = opened
    scene = bpy.context.scene
    g = s.terrain_extent()
    assert g is not None and not g.is_empty
    c = g.centroid
    box = lambda w, h, dx=0.0, dy=0.0: shapely.box(
        c.x + dx - w / 2, c.y + dy - h / 2, c.x + dx + w / 2, c.y + dy + h / 2
    )  # noqa: E731
    span = max(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1])
    shapes = {
        "a sliver": box(span * 0.6, 4),
        "an L": shapely.union(box(30, span * 0.5, -40), box(span * 0.5, 30, 0, -40)),
        "one with a hole": box(span * 0.6, span * 0.6).difference(box(span * 0.15, span * 0.15)),
        "two pieces": shapely.union(box(40, 40, -span * 0.2), box(40, 40, span * 0.2)),
        "all of it and more": box(span * 3, span * 3),
    }
    s.sections.add_middle_section()
    sec = s.sections.section_items()[0].id
    for i, (name, shape) in enumerate(shapes.items()):
        s.workareas.use_work_area(s.workareas.add_work_area(shape, name))
        scene.ridge_work_area_on = True
        scene.ridge_earth_depth = (0.0, 8.0, 3.0)[i % 3]
        if i % 2 and not s.sections.section_cutting:
            from ridge_blender import section_view

            section_view.cut(s, sec)
            s.sections.section_exact = True
            section_view.apply_cut(s)
        stage.update(s, force=True)
        assert selfcheck.problems(s) == [], (name, selfcheck.problems(s))
        assert "drawn only inside it" in s.workareas.work_area_said(True)
    s.workareas.use_work_area(s.workareas.add_work_area(box(50, 50, span * 5, span * 5), "Far away"))
    stage.update(s, force=True)
    assert "outside the model's terrain" in s.workareas.work_area_said(True)
    assert selfcheck.problems(s) == [], selfcheck.problems(s)
    # a ground left open by hand: found
    scene.ridge_work_area_on = False
    stage.update(s, force=True)
    solid = list(ground_view._SOLIDS.values())[-1]
    kept = [(f, n) for f, n in zip(solid.faces, solid.names, strict=True) if n != "Underside"]
    solid.faces[:], solid.names[:] = [f for f, _n in kept], [n for _f, n in kept]
    assert any("the ground is open" in b for b in selfcheck.problems(s))
    ground_view._SOLIDS.clear()


def test_after_blenders_undo_a_collections_remembered_list_is_let_go(addon):  # noqa: F811
    """Blender (5.3) keeps, after its own Undo or Redo, the list a collection remembers of everything under it
    when a collection UNDER it changed and it did not: the list names objects that are gone, and reading it stops
    Blender (Site A, 0.53: Redo of a Refresh, then `Context.all_objects`). Ridge's handler has Blender drop
    the lists before anything reads them. Without that this very test stops Blender at the first Undo (it does
    in plain Blender, Ridge not loaded)."""
    scene = bpy.context.scene
    above = bpy.data.collections.new("Above")
    scene.collection.children.link(above)
    under = bpy.data.collections.new("Under")
    above.children.link(under)

    def add(name):
        bpy.data.collections["Under"].objects.link(bpy.data.objects.new(name, bpy.data.meshes.new(name)))

    def redraw(*names):  # (as a redraw does: what was there removed, new things made)
        for o in list(bpy.data.collections["Under"].objects):
            mesh = o.data
            bpy.data.objects.remove(o)
            bpy.data.meshes.remove(mesh)
        for name in names:
            add(name)

    def read():
        return sorted(o.name for o in bpy.data.collections["Above"].all_objects)

    try:
        add("a")
        bpy.ops.ed.undo_push(message="start")
        assert read() == ["a"]
        for i in range(3):
            redraw(f"b{i}", f"c{i}")
            assert read() == [f"b{i}", f"c{i}"]
            bpy.ops.ed.undo_push(message="redrawn")
            before = [f"d{i - 1}", f"e{i - 1}"] if i else ["a"]
            bpy.ops.ed.undo()
            assert read() == before
            bpy.ops.ed.redo()
            assert read() == [f"b{i}", f"c{i}"]
            bpy.ops.ed.undo()
            redraw(f"d{i}")  # (a new branch after an Undo)
            bpy.ops.ed.undo_push(message="branch")
            add(f"e{i}")
            bpy.ops.ed.undo_push(message="more")
            bpy.ops.ed.undo()
            assert read() == [f"d{i}"]
            bpy.ops.ed.redo()
            assert read() == [f"d{i}", f"e{i}"]
    finally:
        redraw()
        for name in ("Under", "Above"):
            if name in bpy.data.collections:
                bpy.data.collections.remove(bpy.data.collections[name])


def test_a_retaining_wall_leaves_the_ground_closed_and_the_view_sound(opened):  # noqa: F811
    """Fen 261212 (0.52, Site A): "The retaining wall feature seems to be constantly breaking the terrain ie.
    removing the top from the ground so I see the inside of the soil and base." Not reproduced without a window; this
    is what can be held to here: with a wall between two pads the terrain has its faces as break lines, the ground
    under it is a closed solid, the wall is drawn, and nothing is found wrong; the same after its options change,
    after it is switched off, and on again."""
    import numpy as np
    import shapely
    from ridge_blender import selfcheck
    from ridge_blender.ridge_core import grading, operations, states, wallop
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    p = s.project
    g = float(GradeSampler(p, s.sid).sample([[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="High", sid=s.sid)
    grading.add_area(p, shapely.box(3, -40, 30, 40), g - 4.0, name="Low", sid=s.sid)
    wall = grading.add_linear(p, np.array([[1.0, -20.0, g], [-1.0, 0.0, g], [1.0, 20.0, g]]), name="Wall", sid=s.sid)
    wall = grading.edit(p, wall, s.sid, Role="wall")
    guid = wall.GlobalId
    s.ifc_dirty = True
    bpy.ops.ridge.refresh()

    def sound(tag):
        assert selfcheck.problems(s) == [], tag
        info = operations.info(p, s._operation(guid))
        assert not info.get("error") and "could not" not in str(info.get("note") or ""), (tag, info)

    sound("a wall between two pads")
    walls = [
        o for o in bpy.data.objects if o.get("ridge_kind") == "retaining_wall" or "retaining wall" in o.name.lower()
    ]
    assert walls, sorted({str(o.get("ridge_kind")) for o in bpy.data.objects})
    z = GradeSampler(p, s.sid)
    # each pad flat to the wall, between its ends' tapers (0.56.2: an operation is held back wholly there and less
    # and less along each taper, 12 ft for this 8 ft wall; until then over 10 ft from each end, whatever the wall)
    assert z.sample([[-2.7, 2.0]])[0] - z.sample([[2.5, 2.0]])[0] > 7.5
    for key, value in (("WallStart", "outside"), ("WallTopOffset", 0.5), ("WallFootOffset", -0.5), ("WallTop", "step"),
                       ("WallEndMeet", 25.0), ("WallEndSlopeBehind", 1.5), ("Fillet", 3.0)):  # fmt: skip
        s.set_operation_option(guid, key, value)
    bpy.ops.ridge.refresh()
    sound("its options changed")
    prm = grading.params(s._operation(guid))
    assert prm["WallStart"] == "outside" and prm["WallTop"] == "step" and prm["WallTopOffset"] == 0.5
    # the panel shows every one of its settings in their order, with a property for each (0.55: its Top, each
    # end's group, its fillet), and the Rail Preview its faces and how far it grades
    from ridge_blender import lists

    fields = [f for f, _v in s.operation_options(guid).fields]
    assert [f.key for f in fields] == list(wallop.OPTION_KEYS)
    lists.sync()
    lists.select("operations", guid)
    opts = bpy.context.window_manager.ridge_options_operations
    missing = [
        f.key
        for f in fields
        if not hasattr(opts, lists.prop_name(f)) and ("operations", f.key) not in lists.LIST_CHOICES
    ]  # fmt: skip  (0.59.0: a menu, not a property)
    assert not missing, missing
    prev = s.rails.rail_preview(guids=[guid])[guid]
    assert not prev["note"] and {"BaseEdge", "DaylightLine"} <= set(prev["lines"])
    s.set_operation_enabled(guid, False)
    bpy.ops.ridge.refresh()
    sound("switched off")
    s.set_operation_enabled(guid, True)
    bpy.ops.ridge.refresh()
    sound("switched on again")
    assert wallop.is_wall(s._operation(guid)) and states  # (still a wall)
    # 0.57.0: Freestanding, with benches, its right retained: the ground still closed and the view sound, and the
    # panel's every field a property (the Freestanding ones too)
    for key, value in (("WallType", "free"), ("WallRetains", "right"), ("WallHeight", 4.0), ("WallBenchBehind", 2.0),
                       ("WallBenchFrontSlope", 5.0)):  # fmt: skip
        s.set_operation_option(guid, key, value)
    bpy.ops.ridge.refresh()
    sound("made Freestanding")
    lists.sync()
    lists.select("operations", guid)
    fields = [f for f, _v in s.operation_options(guid).fields]
    missing = [
        f.key
        for f in fields
        if not hasattr(opts, lists.prop_name(f)) and ("operations", f.key) not in lists.LIST_CHOICES
    ]  # fmt: skip  (0.59.0: a menu, not a property)
    assert not missing and "WallRetains" in [f.key for f in fields], missing


def _cut_terrain_and_terrace(s):
    """A work area that cuts through the terrain and through a terrace, switched on (what Site A has)."""
    import shapely
    from ridge_blender.ridge_core import hardscape

    hardscape.add(s.project, hardscape.AREA, "Terrace", sid=s.sid,
                  coords=[(-10, 0, 0), (30, 0, 0), (30, 10, 0), (-10, 10, 0), (-10, 0, 0)])  # fmt: skip
    s.workareas.add_work_area(shapely.box(-40, -30, 12, 30), "Part of it")
    bpy.context.scene.ridge_work_area_on = True
    s.ifc_dirty = True
    s.refresh("delete")
    s.refresh("delete")


def _terrain_seen():
    """(the terrain's own meshes that are shown, the cut's copies of the terrain that are shown)"""
    from ridge_blender import section_solid

    own = [o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain:finished")
           and o.type == "MESH" and not o.hide_viewport]  # fmt: skip
    copies = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY
              and str(o.get("ridge_section_kind") or "").startswith("terrain") and not o.hide_viewport]  # fmt: skip
    return own, copies


def test_a_whole_redraw_keeps_the_terrain_under_a_cut(opened):  # noqa: F811
    """0.56.1 (the review of 0.56; what Fen saw on Site A in 0.52, 261212: the terrain's surface gone after a
    contour switch, back after Draft/Exact). With a work area (or an exact section) cutting through the terrain and
    through a hardscape, a whole redraw with nothing changed took the terrain's cut copies away (they live in the
    terrain's collection, which the redraw clears of what it did not just make) and the cut was not made again,
    because its key was the same and the hardscape's copies were still there. The terrain itself stays switched
    off by the cut: nothing of it was to be seen. A second redraw and a contour switch did not bring it back."""
    s = opened
    scene = bpy.context.scene
    try:
        _cut_terrain_and_terrace(s)
        own, copies = _terrain_seen()
        assert not own and copies, "the test's cut should go through the terrain"
        names = sorted(o.name for o in copies)
        s.build_view()  # a whole redraw, with nothing changed
        own, copies = _terrain_seen()
        assert sorted(o.name for o in copies) == names, "the terrain's cut copies are gone after a whole redraw"
        scene.ridge_contours_minor = not scene.ridge_contours_minor  # (a switch that draws the view again)
        scene.ridge_contours_minor = not scene.ridge_contours_minor
        own, copies = _terrain_seen()
        assert sorted(o.name for o in copies) == names, "the terrain's cut copies are gone after a contour switch"
    finally:
        scene.ridge_work_area_on = False


def test_the_view_check_sees_a_terrain_that_is_not_shown(opened):  # noqa: F811
    """0.56.1: Check the view said "nothing wrong" on Site A with no terrain on screen: it asked whether any
    cut copy was there (the hardscape's were), not whether the terrain's were. It now looks at what is shown: with
    a cut on, the terrain's own copies; and for every mesh the cut made copies of, that they are still there."""
    from ridge_blender import section_solid, selfcheck

    s = opened
    scene = bpy.context.scene
    try:
        _cut_terrain_and_terrace(s)
        assert selfcheck.problems(s) == []
        _own, copies = _terrain_seen()
        for o in copies:  # (what the fault did)
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.meshes.remove(data)
        assert any(o.get(section_solid.COPY) is None and o.get(section_solid.OFF) for o in bpy.data.objects)
        found = selfcheck.problems(s)
        assert any("no terrain is to be seen" in b for b in found), found
        assert any("has no cut copy" in b or "have no cut copy" in b for b in found), found
    finally:
        scene.ridge_work_area_on = False


def test_the_view_check_measures_the_terrains_cut_edge_against_the_ground(opened):  # noqa: F811
    """0.56.1 (Fen 261213: the thick terrain "unstable with sections, work areas"): the ground's own checks look at
    the solid as the core last made it, never at the terrain it sits under. Check the view now measures what is
    drawn: along a cut, the terrain's free edge lies on the ground's solid (on Site A within 0.08 ft under
    the work area, the section and both). A ground that stands off the terrain is said, with how far."""
    from ridge_blender import ground_view, selfcheck

    s = opened
    scene = bpy.context.scene
    try:
        _cut_terrain_and_terrace(s)
        gap = selfcheck.cut_edge_gap(s)
        assert gap is not None and gap["points"] > 20 and gap["worst"] < 0.1 and not gap["over"], gap
        assert selfcheck.problems(s) == []
        [ground] = [o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND]
        for v in ground.data.vertices:  # (the ground pulled a foot and a half down off the terrain)
            v.co.z -= 1.5 * s.scale
        found = selfcheck.problems(s)
        assert any("the terrain's cut edge is off the ground" in b for b in found), found
    finally:
        scene.ridge_work_area_on = False


# noqa: F811
def test_the_view_is_checked_after_every_update_and_a_fault_goes_in_the_diagnostics(opened, monkeypatch):
    """0.56.3 (Fen 261213: "Re the 'check view' button, would it make sense to keep this data on a rolling basis in
    the diagnostic files?"): what Check the view looks for in the scene is looked for after every update of the
    view; a fault is written once, with the switches as they were, and once more when the view is right again."""
    from ridge_blender import selfcheck, stage
    from ridge_blender.ridge_core import log

    s = opened
    stage.update(s)
    log.clear()
    stage.update(s)
    assert not [x for x in log.recent() if "switches say" in x]  # nothing wrong: nothing said
    real = selfcheck.problems
    monkeypatch.setattr(selfcheck, "problems", lambda session: [*real(session), "a made-up fault"])
    stage.update(s)
    stage.update(s)  # (the same fault again: not said twice)
    said = [x for x in log.recent() if "The view is not as its switches say" in x]
    assert len(said) == 1 and "a made-up fault" in said[0] and "earth" in said[0], log.recent()
    monkeypatch.setattr(selfcheck, "problems", real)
    stage.update(s)
    assert [x for x in log.recent() if "as its switches say again" in x]
    # Check the view itself says its own findings: the stage's check stays quiet while it runs
    log.clear()
    monkeypatch.setattr(selfcheck, "problems", lambda session: [*real(session), "a made-up fault"])
    result = selfcheck.run(s, steps=2, seed=1)
    assert result["found"] and not [x for x in log.recent() if "The view is not as its switches say" in x]


def test_entourage_put_in_by_hand_follows_the_ground_when_it_is_moved(opened):  # noqa: F811
    """0.56.4 (Fen 261213: "The plants in general do a good job of hugging the terrain when they're moved around.
    Entourage items dont seem to hug the surface. The goal is for their origin point at their base to stay on the
    ground, and for them to retain their scale and rotate"). Only an object drawn from the IFC, or applied by
    Refresh, said it followed the ground; one just put in Entourage + Objects said nothing and stayed where it was
    dropped (on Site A a car and two people, one 0.7 ft under the ground). Now it follows unless told not
    to; its scale and turns are its own."""
    import math

    from ridge_blender import view
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc, oh = s.scale, s.project.origin[2]
    me = bpy.data.meshes.new("bench")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (1, 0.4, 0), (0, 0.4, 0)], [], [(0, 1, 2, 3)])
    bench = bpy.data.objects.new("Bench", me)
    view.collection("group:entourage").objects.link(bench)
    bench.scale = (2.0, 2.0, 2.0)
    bench.rotation_euler = (0.0, 0.0, math.radians(30.0))
    assert bench.get("ridge_follow_ground") is None and view.follows_ground(bench)
    bench.location = (12.0 * sc, -7.0 * sc, 500.0 * sc)  # (dropped far above the ground)
    bpy.context.view_layer.update()  # (Blender's depsgraph: Ridge's handler puts it down)
    z = float(GradeSampler(s.project, s.sid).sample([[12.0, -7.0]])[0])
    if abs(bench.location.z / sc - (z + oh)) > 1e-3:  # (headless, the handler may not run: call what it calls)
        s.snap_to_ground([o for o in [bench] if view.follows_ground(o)])
    assert bench.location.z / sc == pytest.approx(z + oh, abs=1e-3)
    assert tuple(bench.scale) == pytest.approx((2.0, 2.0, 2.0))
    assert bench.rotation_euler.z == pytest.approx(math.radians(30.0))
    # told not to (its Follow ground off): it stays where it is put
    bench["ridge_follow_ground"] = False
    assert not view.follows_ground(bench)
    # something that is not Ridge's and not in Entourage: left alone
    lamp = bpy.data.objects.new("A lamp", None)
    bpy.context.scene.collection.objects.link(lamp)
    assert not view.follows_ground(lamp)


def test_feet_or_inches_beside_each_length_in_blender(opened):  # noqa: F811
    """0.56.5 (Fen 261213: "can the units be selectable between feet and inches with a pulldown to the right of the
    input?"; "choice is remembered with the project"): each length of an option form has a pulldown beside it;
    with inches chosen the number is shown and typed times 12 and stored in feet; the choice is the project's."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, inputunits

    s = opened
    g = 0.0
    wall = grading.add_linear(s.project, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall", sid=s.sid)
    wall = grading.edit(s.project, wall, s.sid, Role="wall")
    lists.sync()
    lists.select("operations", wall.GlobalId)
    opts = bpy.context.window_manager.ridge_options_operations
    f = next(f for f, _v in s.operation_options(wall.GlobalId).fields if f.key == "WallThickness")
    shown, pulldown = lists.length_shown(opts, f)
    assert shown == lists.prop_name(f) and getattr(opts, pulldown) == "ft"
    setattr(opts, pulldown, "in")  # inches: kept with the project
    assert inputunits.unit_of(s.project, "WallThickness") == "in"
    shown, _p = lists.length_shown(opts, f)
    assert shown.endswith(lists.LENGTH_SMALL) and getattr(opts, shown) == pytest.approx(0.67 * 12)
    setattr(opts, shown, 9.0)  # 9 inches typed
    assert grading.params(s._operation(wall.GlobalId))["WallThickness"] == pytest.approx(0.75)
    setattr(opts, pulldown, "ft")
    assert inputunits.unit_of(s.project, "WallThickness") == "ft"
