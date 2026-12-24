"""0.105.51 in Blender (Fen 261224): what is edited by hand is never put back by a drawing of the view, and belongs
to the iteration it was made in."""

import shutil

import bpy
import pytest
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_move_made_by_hand_survives_a_redraw_and_stays_in_its_iteration(tmp_path):
    """Fen 261224: "could you take a deep look at how the iterations works ... I really need to be able to rely on
    it. It seems like sometimes theres an issue when I move something, and if I dont refresh, itll revert the move.
    Or sometimes refreshing seems to reset the move." Every drawing of the view (the season, an eye, a switch, an
    option) puts each object where the project has it: a plant, an entourage object or an Area moved since the last
    Refresh went back, and Refresh then had nothing to apply. Now what was edited by hand is applied before the view
    is drawn again, and before another iteration is shown or made: it is in the project, in the iteration it was
    made in, and nowhere else."""
    from mathutils import Vector

    from ridge_blender.ridge_core import objects as ridge_objects
    from ridge_blender.ridge_core import plants, states
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        p = s.project
        bpy.ops.mesh.primitive_cube_add(size=4.0, location=(10.0, 10.0, 2.0))
        o = bpy.context.active_object
        o.name = "Rock"
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        assert bpy.ops.ridge.add_to_ridge(target="group:entourage", kind="auto") == {"FINISHED"}
        rock = o["ridge_guid"]
        assert len(ridge_objects.mesh_elements(p)) == 1  # (added once: not again by the drawing inside Refresh)
        base = s.sid
        it = s.new_state("Proposed")
        s.refresh("delete")
        plant = next(g for g, st in s.loaded.items() if st["kind"] == "plant")
        (area,) = list(s.loaded["bundle:areas"]["objects"].values())[:1]
        el_plant = p.model.by_guid(plant)

        def waiting():
            return {k: v for k, v in s.pending_edits().items() if v}

        def where(sid):
            return tuple(round(float(v), 3) for v in states.position(p, el_plant, sid)[:2])

        p0 = where(base)
        names = {"plant": s.mapping[plant], "rock": s.mapping[rock], "area": area}
        was = {k: bpy.data.objects[n].location.copy() for k, n in names.items()}
        shift = Vector((3.0 * s.scale, 2.0 * s.scale, 0.0))
        for n in names.values():
            bpy.data.objects[n].location += shift
        bpy.context.view_layer.update()
        assert waiting() == {"moved": 2, "areas": 1}
        s.build_view()  # (as the season, an eye, a switch or an option draws it again: no Refresh)
        assert not waiting()
        for k, n in names.items():  # (each still where it was put: it failed here, all three back where they were)
            n = n if k != "area" else next(iter(s.loaded["bundle:areas"]["objects"].values()))
            d = bpy.data.objects[n].location - was[k]  # (in plan: what follows the ground settles on it)
            assert (d.x, d.y) == pytest.approx((shift.x, shift.y), abs=1e-3), k
        # in the project, in this iteration only
        assert where(it) == pytest.approx((p0[0] + 3.0, p0[1] + 2.0), abs=1e-2) and where(base) == p0
        assert s.ifc_dirty
        # Refresh after it changes nothing more of them; drawn again and again, they stay
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        s.build_view()
        assert where(it) == pytest.approx((p0[0] + 3.0, p0[1] + 2.0), abs=1e-2) and not waiting()
        # a move made, then another iteration shown without a Refresh: it belongs to the one it was made in
        ob = bpy.data.objects[s.mapping[plant]]
        ob.location += shift
        bpy.context.view_layer.update()
        assert waiting() == {"moved": 1}
        s.set_state(base)  # (it was refused, "Refresh before switching iteration")
        assert where(it) == pytest.approx((p0[0] + 6.0, p0[1] + 4.0), abs=1e-2) and where(base) == p0
        assert not waiting()
        # a move made in Base, then an iteration made from it without a Refresh: the new one has it too
        ob = bpy.data.objects[s.mapping[plant]]
        ob.location += shift
        bpy.context.view_layer.update()
        new = s.new_state("Option C")
        assert where(base) == pytest.approx((p0[0] + 3.0, p0[1] + 2.0), abs=1e-2)
        assert where(new) == where(base) and not waiting()
        assert plants.plant_xyz(el_plant)[0] == pytest.approx(where(base)[0], abs=1e-2)
        # what is dragged out of Ridge's tree is not removed from the project by a redraw (Refresh asks about it)
        ob = bpy.data.objects[s.mapping[rock]]
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        bpy.context.scene.collection.objects.link(ob)
        assert waiting() == {"moved_out": 1}
        s.build_view()
        assert rock in [e.GlobalId for e in ridge_objects.mesh_elements(p)] and rock in s.mapping
    finally:
        SESSION.close()
