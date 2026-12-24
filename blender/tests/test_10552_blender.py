"""0.105.52 in Blender (Fen 261224): a plant model's pictures from another library are found on this computer and go
with the .blend."""

import shutil

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_plant_models_pictures_from_another_library_are_found_and_go_with_the_blend(tmp_path):
    """Fen 261224: "my trees lost their texture again. Can you debug why this is happening?" (the log: "11 files
    this Blender file reads not found on this computer: bq_Bark_...": a library's own pictures). A plant's model
    taken from a library reads its pictures from that library's folder on the computer that took it, outside the
    project: on another computer they were not found and the trees were pink. They are looked for by name in this
    computer's own asset libraries when the project is opened, and packed into the .blend when it is saved."""
    from ridge_blender import plant_looks, plant_models, shared_paths
    from ridge_blender.ridge_core import log
    from ridge_blender.session import SESSION

    site = tmp_path / "Shared drives" / "Team" / "Site A" / "3D"
    site.mkdir(parents=True)
    ifc = site / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    library = tmp_path / "My libraries" / "Plants" / "textures" / "trees"
    library.mkdir(parents=True)
    made = bpy.data.images.new("bark", 8, 8)
    made.filepath_raw, made.file_format = str(library / "bq_Bark_Test_Diffuse.png"), "PNG"
    made.save()
    bpy.data.images.remove(made)
    SESSION.close()
    bpy.ops.wm.save_as_mainfile(filepath=str(site / "model.blend"))
    libs = bpy.context.preferences.filepaths.asset_libraries
    mine = libs.new(name="Ridge test library", directory=str(tmp_path / "My libraries" / "Plants"))
    img = bpy.data.images.load(str(library / "bq_Bark_Test_Diffuse.png"))
    img.name = "bq_Bark_Test_Diffuse"
    gone = bpy.data.images.load(str(library / "bq_Bark_Test_Diffuse.png"), check_existing=False)
    gone.name = "bq_Leaf_Nowhere"
    mat = bpy.data.materials.new("bq_Bark_Test")
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    me = bpy.data.meshes.new(plant_models.PREFIX + ":Test tree")
    me.materials.append(mat)
    before = set(shared_paths.missing())
    try:
        assert str(tmp_path / "My libraries" / "Plants") in shared_paths.library_folders()
        img.filepath = "H:\\Her libraries\\Botaniq\\textures\\bq_Bark_Test_Diffuse.png"  # (as her computer left it)
        gone.filepath = "H:\\Her libraries\\Botaniq\\textures\\bq_Leaf_Nowhere.png"  # (in no library here)
        assert not plant_looks.readable(img)
        assert sorted(set(shared_paths.missing()) - before) == ["bq_Bark_Test_Diffuse.png", "bq_Leaf_Nowhere.png"]
        SESSION.open_standalone(str(ifc))  # (looked for as the project is opened)
        assert plant_looks.readable(img) and img.size[0] == 8
        assert sorted(set(shared_paths.missing()) - before) == ["bq_Leaf_Nowhere.png"]  # (said, never guessed)
        assert any("found by name in this computer's asset libraries" in m for _t, _lvl, m in log._recent)
        assert any("not found on this computer" in m and "bq_Leaf_Nowhere.png" in m for _t, _lvl, m in log._recent)
        # saved: the model's picture is inside the .blend now (its file is outside the project's folder)
        assert img.packed_file is None
        bpy.ops.wm.save_mainfile()
        assert img.packed_file is not None
        assert shared_paths.kept_with_models(SESSION) == 0  # (once)
        # and with its file taken away, as on a computer that has no such library, it is still a picture
        (library / "bq_Bark_Test_Diffuse.png").unlink()
        assert plant_looks.readable(img)
    finally:
        SESSION.close()
        bpy.data.meshes.remove(me)
        bpy.data.materials.remove(mat)
        bpy.data.images.remove(img)
        bpy.data.images.remove(gone)
        libs.remove(mine)


def test_a_plant_object_with_no_id_does_not_stop_the_plants_being_shown(opened):  # noqa: F811
    """A colleague's project, Fen 261224 (the log): "While showing the plants in another style: ValueError: invalid
    null reference in method 'file_by_guid'". An object among the plants with no id of Ridge's (a copy made by
    hand) is one the IFC doesn't know: passed over, and the others are shown."""
    from ridge_blender import plant_looks

    s = opened
    real = s.plant_objects()[0]
    stray = real.copy()
    del stray["ridge_guid"]
    for col in real.users_collection:
        col.objects.link(stray)
    try:
        facts = plant_looks._facts(s, [real, stray])
        assert (
            facts[stray.name] is None and facts[real.name] is not None and facts[real.name][0] == real["ridge_guid"]
        )
    finally:
        bpy.data.objects.remove(stray)
