"""Assemblies in Blender (0.26, Fen 261204): the list with its filter, the picked one's
cross-section, its options, a hardscape's Assembly, and the push that asks twice."""

import bpy
import pytest
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def test_the_assemblies_list_its_cross_section_and_a_hardscapes_assembly(opened, tmp_path, monkeypatch):  # noqa: F811
    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import assemblies as asm
    from ridge_blender.ridge_core import hardscape, panel, plantlibrary

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    s = opened
    wm = bpy.context.window_manager
    assert bpy.ops.ridge.add_assembly(starter=True) == {"FINISHED"}
    lists.sync_list("assemblies")
    names = [it.name for it in lists.items("assemblies")]
    assert "Concrete walk" in names and "Mulch 3 in" in names and len(names) == len(asm.STARTER)
    wm.ridge_assembly_use = "planting"
    assert all(asm.info(s.project.model.by_guid(it.id))["Use"] == "planting" for it in lists.items("assemblies"))
    wm.ridge_assembly_use = "ALL"
    wm.ridge_assembly_search = "asphalt"
    assert [it.name for it in lists.items("assemblies")] == ["Asphalt drive", "Asphalt path"]
    wm.ridge_assembly_search = ""
    assert bpy.ops.ridge.add_assembly(use="hardscape") == {"FINISHED"}
    guid = lists.current("assemblies")
    assert s.project.model.by_guid(guid).Name == "New hardscape assembly"
    lists.rename("assemblies", guid, "RDG walk")
    # 0.33 (Fen 261206): the row's icons Duplicate and Delete; its layers after its name; Edit between the list
    # and its information; in Edit, a draft until Save (local), its layers a list of their own
    row = next(r for r in bpy.context.window_manager.ridge_list_assemblies if r.ident == guid)
    assert row.actions == "assembly_duplicate:duplicate;assembly_delete:delete"
    assert row.suffix.startswith(" (Concrete 4 in")
    v = lists.options("assemblies", guid)
    assert [a for a, _l in v.buttons_top] == ["assembly_edit"] and not v.fields
    log = []
    lists._draw_options(_Layout(log), bpy.context, "assemblies")
    assert ("operator", "ridge.list_action", None) in log
    lists.select("assemblies", guid)
    assert bpy.ops.ridge.list_action(key="assemblies", action="assembly_edit") == {"FINISHED"}
    assert [a for a, _l in lists.options("assemblies", guid).buttons_top] == ["assembly_close", "assembly_save",
                                                                             "assembly_push"]  # fmt: skip
    assert [it.name for it in lists.items("assembly_layers")] == ["Concrete", "Gravel base"]
    lists.set_option("assembly_layers", "0", "Thickness", 5.0)
    assert asm.summary(s.project, s.project.model.by_guid(guid)) == "8 in: Concrete 4 in / Gravel base 4 in"
    assert bpy.ops.ridge.add_assembly_layer() == {"FINISHED"}
    assert len(lists.items("assembly_layers")) == 3
    assert bpy.ops.ridge.list_move(key="assembly_layers", step=-1) == {"FINISHED"}
    assert bpy.ops.ridge.list_remove(key="assembly_layers") == {"FINISHED"}
    # another clicked while it has changes not saved: it stays picked, and that's said
    other = next(it.id for it in lists.items("assemblies") if it.name == "Concrete walk")
    lists.select("assemblies", other)
    assert lists.current("assemblies") == guid
    assert bpy.ops.ridge.list_action(key="assemblies", action="assembly_save") == {"FINISHED"}
    assert asm.summary(s.project, s.project.model.by_guid(guid)) == "9 in: Concrete 5 in / Gravel base 4 in"
    assert bpy.ops.ridge.list_action(key="assemblies", action="assembly_edit") == {"FINISHED"}
    # its cross-section: a picture (the same one QGIS shows), made again when its layers change
    img = lists.assembly_section_image()
    assert img is not None and tuple(img.size) == (256, 128)
    px = [round(v, 2) for v in img.pixels[:4]]  # (bottom left: the ground beside it)
    assert px == [round(96 / 255, 2), round(84 / 255, 2), round(70 / 255, 2), 1.0]
    key = img["ridge_key"]
    lists.set_option("assembly_layers", "1", "Thickness", 6.0)
    assert lists.assembly_section_image()["ridge_key"] != key
    assert bpy.ops.ridge.list_action(key="assemblies", action="assembly_save") == {"FINISHED"}
    # drawn under Hardscape and under Planting Areas, behind a caret
    log = []
    lists.draw_assemblies(_Layout(log), bpy.context, use="hardscape")
    # 0.30 (Fen 261205): its layers are named on its own row, in grey after its name; no text under the picture
    row = next(it for it in s.assemblies.assembly_items() if it.id == guid)
    assert "Concrete" in row.suffix and "6 in" in row.suffix
    assert not [x for x in log if x[0] == "label" and str(x[1]) == "Concrete"]
    # a hardscape takes it; editing the assembly changes the hardscape
    hid = s.hardscape.add_hardscape(hardscape.LINEAR, "Path", coords=[(0.0, 0.0, 0.0), (30.0, 0.0, 0.0)])
    lists.sync_list("hardscape")
    hid = s.hardscape.set_hardscape_option(hid, "Assembly", guid)
    assert hardscape.layers(s.project, s.project.model.by_guid(hid))[1][1] == pytest.approx(6.0)
    # pushed to the office library (in a window it asks twice; here it is done)
    lists.select("assemblies", guid)
    assert bpy.ops.ridge.list_action(key="assemblies", action="assembly_push") == {"FINISHED"}
    assert asm.Library(tmp_path / "Office").names() == ["RDG walk"]
    assert asm.OFFICE in next(it for it in lists.items("assemblies") if it.id == guid).note_tip  # (on hover: 0.30)
    assert panel.TIPS["assembly_push"].count("twice") == 1
    op = lists.RIDGE_OT_list_action
    assert "asked" in op.__annotations__ and hasattr(op, "invoke") and hasattr(op, "draw")
    del ui


def test_the_ground_round_plants_is_drawn(opened):  # noqa: F811
    """A plant type's ground treatment (a planting assembly and a radius): a surface on the ground
    in the Planting folder, one an assembly, made again only when it changes, gone when switched off."""
    from ridge_blender import lists, planting_view
    from ridge_blender.ridge_core import assemblies as asm
    from ridge_blender.ridge_core import plants
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    asm.add_starter(s.project)
    oak = s.project.model.by_guid(s.plants.add_plant_kind("Quercus alba", "Tree"))
    grade = GradeSampler(s.project, s.sid)
    for k in range(3):
        plants.place_plant(s.project, oak, 20.0 + 4.0 * k, 20.0, grade, sid=s.sid)
    s.build_view()

    def rings():
        return [o for o in bpy.data.objects if o.get("ridge_kind") == planting_view.GROUND]

    assert rings() == []  # off until asked for
    lists.set_option("plant_defaults", "Tree", "GroundTreatment", "Mulch 3 in")
    lists.set_option("plant_defaults", "Tree", "GroundRadius", 3.0)
    (ring,) = rings()
    assert ring["ridge_assembly"] == "Mulch 3 in" and len(ring.data.polygons) > 10
    assert ring.users_collection[0].name.startswith("Ground round plants") and ring.hide_select
    # 0.26: it is display only: never read as a new object of the Planting folder (a plant to add)
    assert not s.pending_edits()
    mesh = ring.data.name
    s.build_view()
    assert rings()[0].data.name == mesh  # nothing changed: not made again (principle 15)
    lists.set_option("plant_defaults", "Tree", "GroundRadius", 5.0)
    assert rings()[0].data.name != mesh or len(rings()[0].data.polygons) != len(ring.data.polygons)
    lists.set_option("plant_defaults", "Tree", "GroundTreatment", asm.NONE)
    assert rings() == []
