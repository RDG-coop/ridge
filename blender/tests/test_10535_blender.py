"""0.105.35 in Blender: a tree the section's cut trims is never read as moved; one part of a building taken out;
scanned and linked buildings' origin under the building."""

import bpy
import numpy as np
import pytest
from test_071_blender import _linked, _parts
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_trees_the_cut_trims_or_switches_off_are_never_read_as_moved(opened):  # noqa: F811
    """Fen 261223 (a colleague's project: 648 of 693 scanned trees written onto the project's origin, seen in QGIS
    as "some kind of like weird layered plant"): with a section cutting the view, a tree the cut trims had the
    middle of what was left of it taken for where it stands, so it counted as moved and Refresh wrote that place.
    Where a plant stands is read from its own settings and mesh, never from the shape Blender shows."""
    from ridge_blender import edits, lists, section_view
    from ridge_blender.ridge_core import plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc = s.scale
    oak = s.project.model.by_guid(s.plants.add_plant_kind("Quercus alba", "Tree"))
    grade = GradeSampler(s.project, s.sid)
    made = [plants.place_plant(s.project, oak, 14.0 + 2.0 * k, 20.0 + 3.0 * (k % 5 - 2), grade, sid=s.sid)
            for k in range(16)]  # fmt: skip
    s.build_view()
    was = {e.GlobalId: tuple(states.position(s.project, e, s.sid)[:2]) for e in made}
    assert not s.pending_edits()
    bpy.context.scene.cursor.location = (30.0 * sc, 20.0 * sc, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
    guid = lists.current("sections")
    for exact in (True, False):
        s.sections.section_exact = exact
        section_view.cut(s, "")
        section_view.cut(s, guid)
        objs = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
        # (the test means something: the cut does trim or switch off some of them)
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        off = [o for o in objs if o.hide_viewport]
        trimmed = [o for o in objs if not o.hide_viewport and len(o.evaluated_get(dg).data.vertices)
                   != len(o.data.vertices)]  # fmt: skip
        assert off or trimmed
        for o in objs:
            assert edits.plant_where(o) == pytest.approx((o.location.x, o.location.y), abs=1e-5)
        assert not s.pending_edits().get("moved")
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        now = {e.GlobalId: tuple(states.position(s.project, e, s.sid)[:2]) for e in made}
        assert now == was
    # one really moved by hand, with the cut on, is still read: and one switched off is not
    shown = next(o for o in bpy.data.objects if o.get("ridge_kind") == "plant" and not o.hide_viewport)
    shown.location.x += 1.5 * sc
    assert s.pending_edits().get("moved") == 1
    shown.location.x -= 1.5 * sc
    section_view.cut(s, "")


def test_a_part_of_a_linked_building_is_taken_out_by_its_button_or_by_deleting_it(opened, tmp_path):  # noqa: F811
    """Fen 261223: "is the ability to delete specific structures elements in one of these upcoming builds?";
    "delete only a part"; "If an IFC is refreshed, that portion of the IFC should stay deleted"."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import fromscan, linked

    s = opened
    guid = _linked(s, tmp_path)
    b = s.project.model.by_guid(guid)
    parts = _parts(guid)
    n = len(parts)
    assert n >= 2 and len(fromscan.shapes(s.project, b)) >= n
    buttons = [a for a, _label in s.structures.building_options(guid).buttons]
    assert "building_remove_part" in buttons and "building_restore_parts" not in buttons
    # the button: nothing selected is said, and nothing is taken out
    bpy.ops.object.select_all(action="DESELECT")
    assert bpy.ops.ridge.list_action(key="buildings", action="building_remove_part") == {"FINISHED"}
    assert len(_parts(guid)) == n and not linked.params(b)["removed"]
    # one selected: out of the view and kept with the link
    first = parts[0]
    gone = first["ridge_guid"]
    first.select_set(True)
    assert bpy.ops.ridge.list_action(key="buildings", action="building_remove_part") == {"FINISHED"}
    assert linked.params(b)["removed"] == {gone}
    assert gone not in {o["ridge_guid"] for o in _parts(guid)} and len(_parts(guid)) == n - 1
    assert not s.pending_edits()
    # another deleted in the view (X): an edit, taken at Refresh
    second = _parts(guid)[0]
    gone2 = second["ridge_guid"]
    bpy.data.objects.remove(second, do_unlink=True)
    assert s.pending_edits().get("buildings moved") == 1
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert linked.params(b)["removed"] == {gone, gone2} and len(_parts(guid)) == n - 2
    assert not s.pending_edits()
    # their file read again (the project opened again): they stay out
    linked.drop_cache() if hasattr(linked, "drop_cache") else None
    s.build_view()
    assert {gone, gone2}.isdisjoint({o["ridge_guid"] for o in _parts(guid)}) and len(_parts(guid)) == n - 2
    # Put back removed parts
    assert "building_restore_parts" in [a for a, _label in s.structures.building_options(guid).buttons]
    assert bpy.ops.ridge.list_action(key="buildings", action="building_restore_parts") == {"FINISHED"}
    assert len(_parts(guid)) == n and not linked.params(b)["removed"]
    assert lists.current("buildings") == guid


def test_a_scanned_buildings_origin_is_under_it_and_a_move_is_measured_from_there(opened, tmp_path):  # noqa: F811
    """Fen 261223: "for structures, when you select them all, their origin is still at the 0,0,0": a building from
    a scan (one object) has its origin under its middle, at its foot, and stays in place across Refresh."""
    from mathutils import Matrix

    from ridge_blender import scan_view
    from ridge_blender.ridge_core import fromscan
    from ridge_blender.ridge_core.fromscan_sample import sample

    s = opened
    sc = s.scale
    oe, on, oz = s.project.origin
    s.scan.set_scan_file(sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5))
    fromscan.set_settings(s.project, within=fromscan.WITHIN_ALL, buildings_as="ifc")
    assert bpy.ops.ridge.scan_bring(what="buildings") == {"FINISHED"}
    b = fromscan.scanned(s.project, "building")[0]
    body = next(
        o for o in bpy.data.objects if o.get(scan_view.BUILDING) == b.GlobalId and o["ridge_part"] == "building"
    )
    world = np.array([body.matrix_world @ v.co for v in body.data.vertices])
    at = np.array(body.matrix_world.translation)
    lo, hi = world.min(axis=0), world.max(axis=0)
    assert np.allclose(at[:2], ((lo + hi) / 2)[:2], atol=1e-3) and at[2] == pytest.approx(lo[2], abs=1e-3)
    assert np.linalg.norm(at[:2]) > 1.0 * sc  # (not the world's zero)
    foot = fromscan.footprint(s.project, b)
    assert np.allclose(np.array(foot.envelope.centroid.coords[0]) * sc, at[:2], atol=0.05 * sc)  # (drawn where it is)
    assert not s.pending_edits()
    assert bpy.ops.ridge.refresh() == {"FINISHED"} and not s.pending_edits()
    # moved 4 east by hand: read from its origin, applied, and its origin is under it again
    body.matrix_world = Matrix.Translation((4.0 * sc, 0.0, 0.0)) @ body.matrix_world
    assert s.pending_edits().get("buildings moved") == 1
    assert bpy.ops.ridge.refresh() == {"FINISHED"} and not s.pending_edits()
    moved = fromscan.footprint(s.project, b)
    assert moved.centroid.x - foot.centroid.x == pytest.approx(4.0, abs=1e-2)
    body = next(
        o for o in bpy.data.objects if o.get(scan_view.BUILDING) == b.GlobalId and o["ridge_part"] == "building"
    )
    assert body.matrix_world.translation.x == pytest.approx(at[0] + 4.0 * sc, abs=1e-2 * sc)
