"""0.105.45 in Blender: a section's cut never takes a copy nobody touched for one moved by hand."""

import shutil

import bpy
import numpy as np
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_cut_copy_nobody_touched_never_moves_its_original(addon, tmp_path):  # noqa: F811
    """Fen 261223 (a section on, a building from an architect's model and scanned ones): "It just reproduced tons
    of copies of the building all over ... appears it did something similar to the trees ... make sure its fixed for
    all objects". What the cut slices is seen as a copy, and a copy found away from where it was put carries its
    original with it (0.105.39). Where it was put was kept as the world matrix it was given, and Blender works that
    out again from the copy's place, turn and size: a matrix those cannot say (a skewed one) came back another, the
    copy was read as moved by hand, and its original was moved. Now only its own place, turn and size are read."""
    from mathutils import Matrix
    from test_071_blender import _linked, _parts

    from ridge_blender import lists, section_solid, section_view
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        guid = _linked(s, tmp_path)
        wall = _parts(guid)[-1]
        wv = np.array([wall.matrix_world @ v.co for v in wall.data.vertices])
        wmid = (wv.min(axis=0) + wv.max(axis=0)) / 2
        bpy.context.scene.cursor.location = (float(wmid[0]), float(wmid[1]), 0.0)
        assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
        sec = lists.current("sections")
        s.sections.section_exact = True
        section_view.cut(s, "")  # (cut again, exactly: it may be cutting already, as a draft)
        section_view.cut(s, sec)
        o = next(bpy.data.objects[c[section_solid.SOURCE]] for c in section_solid._copies()
                 if not str(c.get("ridge_section_kind")).startswith("terrain"))  # fmt: skip
        # skewed, as a turned child of an unevenly scaled parent is: no place, turn and size say this matrix
        o.matrix_world = Matrix(((1, 0.4, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))) @ o.matrix_world
        was = np.array(o.matrix_world)
        for _again in range(3):
            section_view.cut(s, "")
            section_view.cut(s, sec)
            bpy.context.view_layer.update()  # (Blender works the copies' world matrices out again, as a window does)
            mine = [c for c in section_solid._copies() if c.get(section_solid.SOURCE) == o.name]
            assert mine, "the test means nothing: the cut made no copy of it"
            assert section_solid.carry_moves() == 0
            assert np.abs(np.array(o.matrix_world) - was).max() < 1e-9  # (where it was: not moved by its copy)
        # far from the origin a place is held less finely: the same place within that is not a move
        far = Matrix.Translation((250000.0, 250000.0, 900.0))
        near = far.copy()
        near[0][3] += 0.01
        assert section_solid._same_place(near, far) and not section_solid._same_place(Matrix.Translation((1, 0, 0)),
                                                                                      Matrix.Identity(4))  # fmt: skip
        # a copy that IS moved by hand still carries its original (0.105.39)
        from ridge_blender import view

        lift = Matrix.Translation((0.0, 0.0, 3.0 * s.scale))
        base = np.array(view.world_of(o))  # (where its own place, turn and size say it is)
        for c in mine:
            c.matrix_world = lift @ c.matrix_world
        assert section_solid.carry_moves() == 1
        assert np.abs(np.array(o.matrix_world) - np.array(lift) @ base).max() < 1e-5
        assert section_solid.carry_moves() == 0  # (once)
    finally:
        section_view.cut(s, "")
        SESSION.close()


def test_what_is_switched_off_in_the_view_is_never_read_as_moved_after_the_blend_is_opened_again(addon, tmp_path):  # noqa: F811
    """Fen 261223 (a section on; "Edits not refreshed: 51 buildings moved" with nothing moved, then copies of the
    buildings all over): "it seems to be doing something almost the same as when the trees were all stacked up".
    Blender works out a world matrix only for what is shown: what a cut switched off came back from the .blend, and
    from Undo, with none, and was read as standing on the project's origin."""
    from mathutils import Matrix
    from test_071_blender import _linked, _parts

    from ridge_blender import lists, scan_view, section_solid, section_view, view
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        guid = _linked(s, tmp_path)
        wall = _parts(guid)[-1]
        wv = np.array([wall.matrix_world @ v.co for v in wall.data.vertices])
        wmid = (wv.min(axis=0) + wv.max(axis=0)) / 2
        bpy.context.scene.cursor.location = (float(wmid[0]), float(wmid[1]), 0.0)
        assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
        sec = lists.current("sections")
        s.sections.section_exact = True
        section_view.cut(s, "")  # (cut again, exactly: it may be cutting already, as a draft)
        section_view.cut(s, sec)
        off = [o for o in _parts(guid) if o.get(section_solid.OFF) and o.get(scan_view.AT) is not None]
        assert off, "the test means nothing: the cut switched off no part that has a place of its own"
        assert not s.pending_edits()
        # as Blender hands them back from a .blend opened again: no world matrix worked out
        was = {o.name: np.array(o.matrix_world) for o in off}
        assert all(o.parent is None and np.allclose(np.array(o.matrix_basis), was[o.name], atol=1e-6) for o in off)
        for o in off:
            place = o.location.copy()
            o.matrix_world = Matrix.Identity(4)  # (the world matrix gone ...)
            o.location = place  # (... its own place kept; switched off, Blender works nothing out again)
        bpy.context.view_layer.update()
        if all(np.allclose(np.array(o.matrix_world), was[o.name]) for o in off):
            import pytest

            pytest.skip("this Blender keeps the world matrix: nothing to put back")
        # read through their own settings: nothing moved, even where nothing can be written (as while drawing)
        assert all(np.allclose(np.array(view.world_of(o)), was[o.name], atol=1e-6) for o in off)
        assert scan_view.moved(s) == {}
        # and put back before edits are read
        assert not s.pending_edits()
        assert all(np.allclose(np.array(o.matrix_world), was[o.name], atol=1e-6) for o in off)
        assert bpy.ops.ridge.refresh() == {"FINISHED"} and not s.pending_edits()
    finally:
        section_view.cut(s, "")
        SESSION.close()


def test_an_object_switched_off_keeps_no_world_matrix_in_a_blend_and_ridge_puts_it_back(addon, tmp_path):  # noqa: F811
    """What the fix rests on, held to Blender itself: saved switched off, an object comes back with no world
    matrix; `view.settle_switched_off` gives it the one its place says."""
    from mathutils import Matrix

    from ridge_blender import view

    me = bpy.data.meshes.new("ridge test mesh")
    o = bpy.data.objects.new("ridge test switched off", me)
    bpy.context.scene.collection.objects.link(o)
    o.matrix_world = Matrix.Translation((100.0, 200.0, 30.0))
    o.hide_viewport = True
    f = tmp_path / "off.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(f), copy=True)
    with bpy.data.libraries.load(str(f)) as (src, dst):
        dst.objects = [n for n in src.objects if n == o.name]
    back = dst.objects[0]
    try:
        bpy.context.scene.collection.objects.link(back)
        back.hide_viewport = True
        assert tuple(view.world_of(back).translation) == (100.0, 200.0, 30.0)
        view.settle_switched_off()
        assert tuple(back.matrix_world.translation) == (100.0, 200.0, 30.0)
    finally:
        bpy.data.objects.remove(back)
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)


def test_a_dimension_and_a_leader_each_have_a_line_that_is_moved_and_taken(addon, tmp_path):  # noqa: F811
    """Fen 261223: "It would be great if dimensions were based on an actual line that shows up in blender, and that
    can be TAB edited to change its location and size after the dimension is created ... Similarly for leaders ...
    move the arrow head and the text location independently ... the arrow head tip, the elbow ... and the text
    location independently"."""
    from ridge_blender import note_view
    from ridge_blender.ridge_core import annotate
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        sc = s.scale
        dim = s.annotations.add_dimension([(10.0, 10.0), (50.0, 10.0), (30.0, 16.0)], tol=0.0)
        lead = s.annotations.add_leader([(20.0, -20.0), (30.0, -10.0)], tol=0.0, text="Oak")
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        by = {o[note_view.GUID]: o for o in note_view._objects()}
        assert set(by) == {dim, lead} and not s.pending_edits()
        d, q = by[dim], by[lead]
        assert len(d.data.vertices) == 4 and len(d.data.edges) == 3 and len(q.data.vertices) == 3
        (m,) = s.annotations.marks(annotate.DIMENSION)
        got = np.array([tuple(v.co)[:2] for v in d.data.vertices]) / sc
        assert np.allclose(got, np.array(m.handle), atol=1e-4)  # (on the lines drawn: nothing new is seen)
        # a Refresh that changes nothing draws neither again
        names = (d.name, d.data.name)
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert note_view.sync(s) == 0 and (by[dim].name, by[dim].data.name) == names
        # its second point pulled 10 further, as in Edit Mode: waiting for Refresh, then taken
        d.data.vertices[3].co.x += 10.0 * sc
        assert s.pending_edits().get("dimensions and leaders moved") == 1
        assert bpy.ops.ridge.refresh() == {"FINISHED"} and not s.pending_edits()
        (m,) = s.annotations.marks(annotate.DIMENSION)
        assert abs(m.value - 50.0) < 1e-3
        got = np.array([tuple(v.co)[:2] for v in d.data.vertices]) / sc
        assert np.allclose(got, np.array(m.handle), atol=1e-4)  # (its line drawn again as the dimension now is)
        # the whole line moved (G in Object Mode): the dimension goes with it
        d.location.y += 5.0 * sc
        assert bpy.ops.ridge.refresh() == {"FINISHED"} and not s.pending_edits()
        (m,) = s.annotations.marks(annotate.DIMENSION)
        assert abs(m.handle[0][1] - 15.0) < 1e-3 and abs(m.value - 50.0) < 1e-3
        # the leader: its text moved alone, then its tip alone
        (k,) = s.annotations.marks(annotate.LEADER)
        q.data.vertices[2].co.x, q.data.vertices[2].co.y = 5.0 * sc, 0.0
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        (k2,) = s.annotations.marks(annotate.LEADER)
        assert np.allclose(k2.handle[:2], k.handle[:2], atol=1e-3) and np.allclose(
            k2.handle[2], (5.0, 0.0), atol=1e-3
        )
        assert k2.align == "right"
        q.data.vertices[0].co.x += 3.0 * sc
        assert bpy.ops.ridge.refresh() == {"FINISHED"} and not s.pending_edits()
        (k3,) = s.annotations.marks(annotate.LEADER)
        assert np.allclose(k3.handle[0], (23.0, -20.0), atol=1e-3) and np.allclose(
            k3.handle[1:], k2.handle[1:], atol=1e-3
        )
        # a point deleted from a line: said, and the line drawn again as it was
        import bmesh

        bm = bmesh.new()
        bm.from_mesh(q.data)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.verts[1]], context="VERTS")
        bm.to_mesh(q.data)
        bm.free()
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert len(q.data.vertices) == 3 and not s.pending_edits()
        # its line deleted by hand: the leader is removed at Refresh
        bpy.data.objects.remove(q, do_unlink=True)
        assert s.pending_edits().get("deleted in the view") == 1
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert not annotate.Note.all(s.project, annotate.LEADER) and len(note_view._objects()) == 1
    finally:
        SESSION.close()


def test_the_secondary_and_the_steps_are_lines_on_the_ground_and_the_banana_is_drawn_by_energy(opened):  # noqa: F811
    """Fen 261223: "the line that I was looking for was the one on the ground, not the solar banana"; "that
    gradation in preview rail lines of different colors"; and the banana of a clearing measured by solar access
    drawn by where the energy comes from."""
    import json

    import shapely

    from ridge_blender import display, linestyle, lists, solar_view
    from ridge_blender.ridge_core import clearing, plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    if s.project.site_latlon() is None:
        s.project.set_site_latlon(42.4, -72.6)
    p = s.project
    g = GradeSampler(p, states.BASE)
    oak = plants.add_species(p, "Quercus alba", "White oak", 60.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    for x, y in ((10.0, -22.0), (-25.0, 5.0), (45.0, 5.0), (10.0, -55.0), (-30.0, -30.0), (50.0, -30.0)):
        el_ = plants.place_plant(p, oak, x, y, g)
        p.set_pset(el_, "Ridge_Plant", {"Status": "Existing", "OwnValues": json.dumps({"PlantedAge": 90})})
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    for k, v in (("Kind", "solar"), ("Measure", "access"), ("AccessSurface", "flat"), ("AccessTarget", 80.0),
                 ("ShowBanana", True), ("ShowSteps", True), ("ShowSecondary", True)):  # fmt: skip
        lists.set_option("clearing", guid, k, v)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    el = p.model.by_guid(lists.current("clearing"))
    limits = {o.get("ridge_limit"): o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LIMIT
              and o.get("ridge_guid") == el.GlobalId}  # fmt: skip
    want = {k for k, _l, _g in clearing.limits(p, el)}
    assert set(limits) == want and "second" in want and any(k.startswith("step:") for k in want)
    assert limits["second"].get(linestyle.LINE_KIND) == "solar_secondary_limit"
    for k, o in limits.items():
        if k.startswith("step:"):
            assert o.get(linestyle.LINE_KIND) == "access_step_" + k[5:] and o.show_in_front
    # the banana: more than one strength of its months' colors
    (banana,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    levels = {m.name.rsplit(" ", 1)[-1] for m in banana.data.materials if " energy " in m.name}
    assert len(levels) >= 3
    alphas = sorted({round(m.diffuse_color[3], 2) for m in banana.data.materials})
    assert alphas[0] < 0.1 < alphas[-1]
    # by hours again: one strength, as it was
    lists.set_option("clearing", guid, "Measure", "hours")
    (banana,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    assert not [m for m in banana.data.materials if " energy " in m.name]
    # a Refresh that changes nothing draws none of the lines again
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    names = {o.name: o.data.name for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LIMIT}
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert {o.name: o.data.name for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LIMIT} == names
