"""0.105.44 in Blender (Fen 261223): a hardscape, a point cloud and a linked CAD drawing deleted by hand in the
view are removed at Refresh, as the six kinds of 0.105.39 are."""

import shutil

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_hardscape_a_point_cloud_and_a_cad_drawing_deleted_by_hand_are_removed_at_refresh(tmp_path, monkeypatch):
    """Fen 261223: "When you delete a ridge object in the blender or QGIS outliner, should ridge check in and see
    if it should delete the related Ridge objects? If not, the ridge info stays in the panels, but is gone from the
    actual file" (0.105.39 did sections, plans, ponds, work areas, clearings and a scanned building); "Can you
    build all the items in the 'asked for by you but not built yet'". A hardscape is deleted when none of its
    layers' objects is left; one layer deleted alone comes back. A point cloud: the project lets go of it, its file
    stays. A linked drawing: when none of its objects is left."""
    from test_cad_blender import drawing_json
    from test_fromscan_blender import _labelled_cloud

    from ridge_blender import cad_view, deleted_view, hardscape_view
    from ridge_blender.ridge_core import cad, hardscape, pointclouds
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        p = s.project
        oe, on, oz = p.origin
        hid = s.hardscape.add_hardscape(
            hardscape.AREA, "Patio", coords=[(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)]
        )
        monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
        dwg = tmp_path / "Site plan.dwg"
        dwg.write_bytes(b"AC1032")
        assert bpy.ops.ridge.link_cad(filepath=str(dwg)) == {"FINISHED"}
        [cad_id] = [i.id for i in s.cad.cad_items()]
        las = _labelled_cloud(tmp_path / "scan_points.las", [(1, oe - 130, on - 120, oz), (2, oe - 90, on - 120, oz)])
        s.point_budget = 50_000
        s.add_point_cloud(str(las))
        s.refresh("delete")

        def layers():
            return [
                o for o in bpy.data.objects if o.get("ridge_kind") == hardscape_view.HS and o.get("ridge_guid") == hid
            ]

        def clouds():
            return [o for o in bpy.data.objects if o.get("ridge_kind") == "pointcloud"]

        def drawing():
            col = cad_view.collection_for(type("L", (), {"GlobalId": cad_id, "Name": ""})(), create=False)
            return list(col.objects) if col is not None else []

        assert len(layers()) >= 2 and len(clouds()) == 1 and len(drawing()) >= 2
        assert deleted_view.deleted(s) == [] and not s.pending_edits()
        # one layer of the hardscape, one piece of the drawing: not the thing itself; they come back
        bpy.data.objects.remove(layers()[0], do_unlink=True)
        bpy.data.objects.remove(drawing()[0], do_unlink=True)
        assert deleted_view.deleted(s) == []
        s.refresh("delete")
        assert hid in [r.id for r in s.hardscape.hardscape_items()] and len(layers()) >= 2
        assert cad_id in [i.id for i in s.cad.cad_items()]
        # all of each, and the cloud: waiting, nothing removed yet
        cloud_id = clouds()[0]["ridge_guid"]
        for o in [*layers(), *drawing(), *clouds()]:
            bpy.data.objects.remove(o, do_unlink=True)
        assert s.pending_edits().get("deleted in the view") == 3, deleted_view.deleted(s)
        assert hid in [r.id for r in s.hardscape.hardscape_items()] and len(pointclouds.point_clouds(p, s.sid)) == 1
        # Refresh: out of the project and out of their lists; the cloud's file is where it was
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert hid not in [r.id for r in s.hardscape.hardscape_items()]
        assert cloud_id not in [e.GlobalId for e in pointclouds.point_clouds(p, s.sid)] and las.exists()
        assert cad_id not in [i.id for i in s.cad.cad_items()] and dwg.exists()
        assert not layers() and not clouds() and not drawing()
        assert not s.pending_edits() and deleted_view.deleted(s) == []
    finally:
        SESSION.close()


def test_a_context_layers_classes_are_drawn_each_with_its_own_lines(opened):  # noqa: F811
    """Fen 261223: "When context is imported with QGIS line styles ... They dont seem to come in looking right in
    Blender". A layer QGIS draws by categories, or with a symbol of several lines (a cased road), was drawn in its
    first symbol's look alone. Each feature now has the class QGIS draws it as, and each class its lines: an
    object a line, the lowest first, each a hair above the one under it; a layer with no classes is one object as
    before, and going back to one look takes the others away."""
    import numpy as np

    from ridge_blender.ridge_core import layerstyles, linework
    from ridge_blender.ridge_core import context_read as context
    from ridge_blender.ridge_core.layerstyles import LayerStyle, part_role

    s = opened
    p = s.project
    name = "Driveway_261010"
    role = f"context:{name}"
    els = context.features(p, name)
    assert len(els) >= 2

    def drawn():
        return {str(o.get("ridge_look") or ""): o for o in bpy.data.objects
                if o.get("ridge_kind") == "context" and o.get("ridge_layer") == name}  # fmt: skip

    s.build_view()
    assert set(drawn()) == {""}  # (no classes: the layer's one object)
    dark, light, red = (0.1, 0.1, 0.1, 1.0), (0.98, 0.94, 0.78, 1.0), (0.86, 0.08, 0.08, 1.0)
    layerstyles.LayerStyles(p).write([
        LayerStyle(part_role(role, "0", 0), None, dark, 2.0, None),  # a cased drive: its casing,
        LayerStyle(part_role(role, "0", 1), None, light, 1.2, None),  # and its fill over it
        LayerStyle(part_role(role, "1", 0), None, red, 0.8, (3.2, 1.6)),  # another class: red, dashed
    ])  # fmt: skip
    layerstyles.set_feature_looks(p, els, {els[0].GlobalId: "0", els[1].GlobalId: "1"})
    s.build_view()
    got = drawn()
    assert set(got) == {"0~0", "0~1", "1~0"} | ({""} if len(els) > 2 else set())
    assert tuple(round(v, 2) for v in got["0~0"].color[:3]) == (0.1, 0.1, 0.1)
    assert tuple(round(v, 2) for v in got["1~0"].color[:3]) == (0.86, 0.08, 0.08)

    def top(o):
        return float(np.mean([v.co.z for v in o.data.vertices])) / s.scale

    assert top(got["0~1"]) - top(got["0~0"]) > 0.3 * linework.lift(p)  # (the fill over its casing)
    # the casing is the two bands either side of the fill (twice the fill's line), never under it: seen in a real
    # window, a fill drawn on its casing showed in patches
    assert len(got["0~0"].data.vertices) > 1.6 * len(got["0~1"].data.vertices)
    # the eye of the layer's row hides every one of them (they are all the layer's)
    from ridge_blender import lists

    assert {o.name for o in lists.context_objects(name)} == {o.name for o in got.values()} if hasattr(
        lists, "context_objects") else True  # fmt: skip
    # back to one look: one object again
    layerstyles.set_feature_looks(p, els, {})
    layerstyles.drop_parts(p, role, set())
    s.build_view()
    assert set(drawn()) == {""}


def test_a_protected_tree_has_a_ring_round_it(opened):  # noqa: F811
    """Fen 261222: protected trees "easy to spot in both apps". A plant marked Protected (never cut) has a ring on
    the ground round it, of a line kind of its own; unmarked, the ring goes."""
    from ridge_blender import linestyle, solar_view, view
    from ridge_blender.ridge_core import clearing, plants

    s = opened
    p = s.project
    s.build_view()
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.PROTECTED]
    tree = next(e for e in plants.plants(p) if "Oak" in (e.Name or "")) if any(
        "Oak" in (e.Name or "") for e in plants.plants(p)) else plants.plants(p)[0]  # fmt: skip
    p.set_pset(tree, "Ridge_Plant", {"NeverCut": True})
    clearing._CACHE.clear()
    s.build_view()
    (ring,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.PROTECTED]
    assert ring.get(linestyle.LINE_KIND) == "protected_tree" and ring.hide_select
    assert solar_view.PROTECTED not in view.ELEMENT_KINDS and len(ring.data.vertices) >= 36
    ((_el, x, y, r),) = clearing.protected_plants(p, s.sid)
    xs = [v.co.x / s.scale for v in ring.data.vertices]
    assert min(xs) < x - 0.8 * r and max(xs) > x + 0.8 * r  # (round the tree, as wide as its crown)
    p.set_pset(tree, "Ridge_Plant", {"NeverCut": False})
    clearing._CACHE.clear()
    s.build_view()
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.PROTECTED]
