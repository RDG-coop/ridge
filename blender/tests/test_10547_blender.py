"""0.105.47 in Blender (Fen 261224): what is deleted by hand stays deleted when the view is drawn again before
Refresh."""

import shutil

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_what_is_deleted_by_hand_stays_deleted_when_the_view_is_drawn_again_before_refresh(tmp_path):
    """Fen 261224: "When I have an item in entourage, and in Blender delete it from the Collections, it still shows
    in Ridge. Can you make sure all items that are deleted in Blender or QGIS interface are deleted from Ridge too";
    it "stayed after Refresh". A deletion by hand waits for Refresh. Anything that drew the view again before it
    (the season, an eye, a switch) drew the object again, and nothing was left to say it had been deleted: Refresh
    removed nothing. Now (0.105.51) it is applied when the view is next drawn, or at Refresh, whichever is first: an
    entourage object, a plant, an Area, and what stands for a list's item (a section's line)."""
    from ridge_blender import lists, section_view
    from ridge_blender.ridge_core import panel
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        gs = []
        for nm, x in (("Rock", 10.0), ("Bench", 30.0)):
            bpy.ops.mesh.primitive_cube_add(size=4.0, location=(x, 10.0, 2.0))
            o = bpy.context.active_object
            o.name = nm
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            assert bpy.ops.ridge.add_to_ridge(target="group:entourage", kind="auto") == {"FINISHED"}
            gs.append(o["ridge_guid"])
        bpy.context.scene.cursor.location = (30.0, 40.0, 0.0)
        assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
        sec = lists.current("sections")
        plant = next(g for g, st in s.loaded.items() if st["kind"] == "plant")
        s.build_view()
        areas = dict(s.loaded["bundle:areas"]["objects"])
        assert areas, "the test means less: the made-up site has no Area"
        area = next(iter(areas))

        def rows():
            return [r.id for r in panel.object_items(s.project, s.sid)]

        def waiting():
            return {k: v for k, v in s.pending_edits().items() if v}

        def lines():
            return [
                o
                for o in bpy.data.objects
                if o.get("ridge_kind") == section_view.SECTION and o.get("ridge_guid") == sec
            ]

        assert lines() and not waiting()
        n_plants = len([1 for st in s.loaded.values() if st["kind"] == "plant"])
        for name in (s.mapping[gs[0]], s.mapping[plant], lines()[0].name, areas[area]):
            bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
        assert waiting() == {"deleted": 2, "areas": 1, "deleted in the view": 1}
        gone = (s.mapping[gs[0]], s.mapping[plant])
        s.build_view()  # (as the season, an eye or a switch draws it again), and once more
        s.build_view()
        # 0.105.51: what was edited by hand is applied when the view is next drawn, deletions too (0.105.47 kept
        # them waiting and out of the view until Refresh; it failed before that: drawn again, nothing waiting)
        # (a list's row is removed at Refresh: its line is held out of the view until then)
        assert waiting() == {"deleted in the view": 1}
        assert not lines() and not any(n in bpy.data.objects for n in gone)
        assert s.mapping[gs[1]] in bpy.data.objects  # (what was not deleted is drawn)
        assert gs[0] not in rows() and gs[0] not in s.mapping and plant not in s.mapping
        assert sec in [str(r.id) for r in s.kept_items("sections")]
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert rows() == [gs[1]] and gs[0] not in s.mapping and plant not in s.mapping
        assert sec not in [str(r.id) for r in s.kept_items("sections")]
        assert len([1 for st in s.loaded.values() if st["kind"] == "plant"]) == n_plants - 1
        assert not waiting() and area not in s.loaded["bundle:areas"]["objects"]
        s.build_view()
        assert not waiting() and s.mapping[gs[1]] in bpy.data.objects
        # another iteration shown before Refresh (0.105.51): the deletion is applied first, in the iteration it was
        # made in; it was dropped, and the object drawn again
        base = s.sid
        bpy.data.objects.remove(bpy.data.objects[s.mapping[gs[1]]], do_unlink=True)
        sid = s.new_state("Proposed")
        assert not waiting() and gs[1] not in rows()  # (made from the iteration as it was left: without it)
        s.set_state(base)
        assert gs[1] not in rows()
        assert sid != base
    finally:
        SESSION.close()
