"""0.105.53 in Blender (Fen 261224): Edit on a paving that follows an Area edits the Area."""

import bpy
import pytest
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_edit_on_a_paving_that_follows_an_area_edits_the_area(opened):  # noqa: F811
    """Fen 261224: "I cant seem to edit hardscapes ... howabout just an 'edit' icon next to the trash on the right
    side above each list ... in Blender it would select the object and hit edit mode". A paving that follows an
    Area or an Alignment is drawn from it at every Refresh: the Area is what goes into Edit Mode, and it is said.
    One whose Area is not in the iteration shown has nothing to edit, and says why."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, hardscape, panel

    s = opened
    p = s.project
    assert {"hardscape", "clearing", "buildings", "planting_areas"} <= set(panel.EDIT_LISTS)
    area = grading.add_area(p, [(10.0, 10.0), (40.0, 10.0), (40.0, 30.0), (10.0, 30.0)], 0.0, name="Court")
    guid = s.hardscape.add_hardscape(hardscape.AREA, "Terrace", follows=grading.tag_of(area))
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert s.edit_target("hardscape", guid)[0] == area.GlobalId
    lists.sync_list("hardscape")
    lists.select("hardscape", guid)
    assert bpy.ops.ridge.list_edit(key="hardscape") == {"FINISHED"}
    active = bpy.context.view_layer.objects.active
    assert bpy.context.mode == "EDIT_CURVE" and active.get("ridge_guid") == area.GlobalId
    bpy.ops.object.mode_set(mode="OBJECT")
    # the Area it follows is not there: nothing to edit, and it says so
    hardscape.edit(p, p.model.by_guid(guid), s.sid, Follows="A99")
    with pytest.raises(RuntimeError, match="not in this iteration"):
        bpy.ops.ridge.list_edit(key="hardscape")
    assert bpy.context.mode == "OBJECT"


def test_plant_models_start_out_linked_from_ridge_files(opened, tmp_path):  # noqa: F811
    """Fen 261224: "I think linked from disk is the move, and by disk I mean the Ridge Files folder that comes with
    each project" (a colleague's .blend held its models, and their pictures were on her computer alone). "Keep
    them in Ridge Files" starts on: a model given to a species goes to Ridge Files › Plant models, with its
    pictures, when the .blend is saved, and the .blend links it. A project whose IFC has no folder yet is saved as
    it is, with nothing said."""
    from test_plant_speed_blender import _kind, _model

    from ridge_blender import model_share, plant_models
    from ridge_blender.ridge_core import log

    s = opened
    assert bpy.types.Scene.bl_rna.properties["ridge_models_offload"].default is True
    assert bpy.context.scene.ridge_models_offload
    for me in [m for m in bpy.data.meshes if m.name.startswith(f"{plant_models.PREFIX}: ")]:
        bpy.data.meshes.remove(me)
    for lib in list(bpy.data.libraries):
        bpy.data.libraries.remove(lib)
    model_share._set_map({})
    s.project.path = tmp_path / "Site.ifc"
    kind, _plants = _kind(s, "Rowan", n=1)
    trunk = _model("bq_Tree_Sorbus", leaf_name="bq_Leaf_Sorbus")
    plant_models.use_selected(s, kind.GlobalId, [trunk, *trunk.children], render=False)
    assert plant_models.model_mesh(kind).library is None  # (in this file until it is saved)
    n = len(log._recent)
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "model.blend"))
    folder = tmp_path / "Ridge Files" / "Plant models"
    assert len(list(folder.glob("Rowan *.blend"))) == 1
    assert plant_models.model_mesh(kind).library is not None  # (linked from Ridge Files)
    assert not [m for _t, lvl, m in list(log._recent)[n:] if lvl == "WARNING" and "plant models" in m]
    # switched off: back in this file, for a .blend sent on its own
    bpy.context.scene.ridge_models_offload = False
    assert plant_models.model_mesh(kind).library is None
    bpy.context.scene.ridge_models_offload = True


def test_an_existing_tree_sized_by_hand_in_the_view_keeps_that_size(opened):  # noqa: F811
    """Fen 261224: "for existing trees, I may be adding a lot of them quickly and custom, so it would be great if I
    could use blenders scale without a lot of data entry"; "If I scaled it to a size, I would want the existing tree
    to retain that exact size". An existing plant scaled by hand is read as an edit, as a move is: it is that size
    on the date shown, its age at the first phase worked out from its height, and Ridge draws it so from then on.
    A drawing before that is applied leaves it as it was put. A planted one's size is how it was planted."""
    from ridge_blender import plant_looks
    from ridge_blender.ridge_core import plantbrowser, plantlife

    s = opened
    p = s.project
    bpy.context.scene.ridge_timeline_on = True
    bpy.context.scene.ridge_plant_size_variation = 0.0
    objs = s.plant_objects()
    old = next((o for o in objs if plantlife.planted_on(p, p.model.by_guid(o["ridge_guid"]))[1]), None)
    if old is None:  # (none existing in the fixture: one marked so)
        s.plants.set_plant_status([objs[0]["ridge_guid"]], "Existing")
        s.build_view()
        objs = s.plant_objects()
        old = next(o for o in objs if plantlife.planted_on(p, p.model.by_guid(o["ridge_guid"]))[1])
    guid = old["ridge_guid"]
    plant_looks.apply_life(s)
    assert old.get(plant_looks.DRAWN) is not None and not s.pending_edits().get("resized")
    el = p.model.by_guid(guid)
    h0 = plantbrowser._size_now(p, el, s.timeline.timeline_date())["height"]
    z0 = float(old.scale[2])

    def height():
        mine = p.model.by_guid(old["ridge_guid"])
        return plantbrowser._size_now(p, mine, s.timeline.timeline_date())["height"]

    # half the size, by hand
    old.scale = [q * 0.5 for q in old.scale]
    assert s.pending_edits().get("resized") == 1
    plant_looks.apply_life(s, [old])  # (a drawing before it is applied: left as it was put)
    assert float(old.scale[2]) == pytest.approx(z0 * 0.5, rel=1e-4)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    old = next(o for o in s.plant_objects() if o["ridge_guid"] == guid)
    assert height() == pytest.approx(h0 * 0.5, rel=0.01)  # (that size, on the date shown)
    assert float(old.scale[2]) == pytest.approx(z0 * 0.5, rel=0.01)  # (and drawn so by Ridge)
    assert not s.pending_edits().get("resized")
    assert "PlantedAge" in plantbrowser.own_values(p.model.by_guid(guid))  # (its age, from its height)
    # larger than its species grows: full grown, at that size
    old.scale = [q * 4.0 for q in old.scale]
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    old = next(o for o in s.plant_objects() if o["ridge_guid"] == guid)
    assert height() == pytest.approx(h0 * 2.0, rel=0.01)
    assert float(old.scale[2]) == pytest.approx(z0 * 2.0, rel=0.01)
    assert not s.pending_edits().get("resized")
    # a planted one sized by hand: put back, nothing to apply
    new = next((o for o in s.plant_objects()
                if not plantlife.planted_on(p, p.model.by_guid(o["ridge_guid"]))[1]), None)  # fmt: skip
    if new is not None:
        plant_looks.apply_life(s, [new])
        z = float(new.scale[2])
        new.scale = [q * 3.0 for q in new.scale]
        assert not s.pending_edits().get("resized")
        plant_looks.apply_life(s, [new])
        assert float(new.scale[2]) == pytest.approx(z, rel=1e-4)
