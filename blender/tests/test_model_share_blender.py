"""Plant models shared, not copied (0.33.1, Fen 261206: his .blend was 2 GB; 14 trees were one Botaniq tree, each
species with three or four copies of it): one model's meshes, however many species show it; each plant at its
species' height and in its species' colors by its object; an older file's copies shared at open; a species that
takes a new model leaves the others with the old; Advanced › Plant models: kept in Ridge Files and linked."""

import os

import bpy
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)
from test_plant_speed_blender import _kind, _model, _objs


def _heights(s, oak, elm):
    from ridge_blender.ridge_core import plantlife

    plantlife.set_value(s.project, elm, "MatureHeight", plantlife.value(s.project, oak, "MatureHeight")[0] * 0.5)


def test_species_share_one_model(opened, tmp_path):  # noqa: F811
    from ridge_blender import model_library, model_share, plant_models
    from ridge_blender.ridge_core import plantlife

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    from ridge_blender import model_share as _ms

    _ms._set_map({})  # (the plant library collection lives on in this test Blender: a fresh start)
    scene = bpy.context.scene
    scene.ridge_timeline_on = False
    scene.ridge_plant_size_variation = 0.0
    oak, oaks = _kind(s, "Walnut", n=2)
    elm, elms = _kind(s, "Hazel", n=2, at=(-50.0, -40.0))
    ash, _ashes = _kind(s, "Alder", n=1, at=(-30.0, -40.0))
    _heights(s, oak, elm)
    trunk = _model("bq_Tree_Quercus", leaf_name="bq_Leaf_Quercus")
    plant_models.use_selected(s, oak.GlobalId, [trunk, *trunk.children], render=False)
    n_before = len([m for m in bpy.data.meshes if m.name.startswith("Ridge complex")])
    model_library.copy_kind(s, "Walnut", elm)
    model_library.copy_kind(s, "Hazel", ash)  # (given another's that is shared: the one model)
    assert model_share.model_key("Hazel") == "Walnut" and model_share.model_key("Alder") == "Walnut"
    assert len([m for m in bpy.data.meshes if m.name.startswith("Ridge complex")]) == n_before  # no copies
    assert plant_models.model_mesh(elm) is plant_models.model_mesh(oak)
    assert plant_models.has_own_model(elm) and plant_models.has_part(elm, "leaves")
    # each plant at its species' height: the elm's half the oak's
    scene.ridge_plant_level = "COMPLEX"
    s.build_view()
    o_oak, o_elm = _objs(s, oaks)[0], _objs(s, elms)[0]
    assert o_elm.data is o_oak.data
    assert o_elm.scale.z == pytest.approx(o_oak.scale.z * 0.5, rel=1e-3)
    assert o_elm.dimensions.z == pytest.approx(o_oak.dimensions.z * 0.5, rel=1e-3)
    # its own fall colour on its plants, not in the mesh
    plantlife.set_value(s.project, elm, "FallColour", "#cc2200")
    plantlife.set_value(s.project, oak, "FallColour", "#ffaa00")
    look = plant_models.model_mesh(elm, variant="fall")
    elm_slots = model_share.look_slots(s, elm, look, "fall")
    oak_slots = model_share.look_slots(s, oak, look, "fall")
    assert plant_models.model_mesh(oak, variant="fall") is look
    leaf = [i for i, m in enumerate(look.materials) if plant_models.role_of(m) == "leaves"][0]
    assert "#cc2200" in elm_slots[leaf].name and "#ffaa00" in oak_slots[leaf].name
    model_share.dress(o_elm, elm_slots)
    assert o_elm.material_slots[leaf].link == "OBJECT" and o_elm.material_slots[leaf].material == elm_slots[leaf]
    assert look.materials[leaf].name.startswith("bq_Leaf_Quercus") and "Ridge" not in look.materials[leaf].name
    model_share.dress(o_elm, None)
    assert o_elm.material_slots[leaf].link == "DATA"
    # the oak takes another model: the hazel and the alder keep the old one (under the first's name, the alder's)
    trunk2 = _model("bq_Tree_Acer", leaf_name="bq_Leaf_Acer", detail=2)
    plant_models.use_selected(s, oak.GlobalId, [trunk2, *trunk2.children], render=False)
    assert model_share.model_key("Walnut") == "Walnut" and model_share.model_key("Alder") == "Alder"
    assert model_share.model_key("Hazel") == "Alder"
    assert plant_models.model_mesh(elm) is not plant_models.model_mesh(oak)
    assert plant_models.model_mesh(elm).materials[-1].name.startswith("bq_Leaf_Quercus")


def test_a_file_with_copies_saves_smaller(opened, tmp_path):  # noqa: F811
    """An older file: each species its own copy, scaled (as copy_kind made them until 0.33.1). Opening it
    shares them; saved, the file is about one model's size, not three."""
    from mathutils import Matrix

    from ridge_blender import model_share, plant_models

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    from ridge_blender import model_share as _ms

    _ms._set_map({})  # (the plant library collection lives on in this test Blender: a fresh start)
    # (0.105.53: models start out kept in Ridge Files; this is a file that holds them, as every older one did)
    bpy.context.scene.ridge_models_offload = False
    oak, _o = _kind(s, "Pine", n=1)
    others = [_kind(s, n, n=1, at=(-50.0 + 10 * i, -40.0))[0] for i, n in enumerate(("Fir", "Birch", "Holly"))]
    trunk = _model("bq_Tree_Pinus", leaf_name="bq_Leaf_Pinus", detail=5)
    plant_models.use_selected(s, oak.GlobalId, [trunk, *trunk.children], render=False)
    for t in others:  # (the old way: copies)
        for n in model_share._base_names("Pine"):
            me = bpy.data.meshes.get(n)
            if me is None:
                continue
            c = me.copy()
            c.transform(Matrix.Scale(0.7, 4))
            c.name = n.replace("Ridge complex: Pine", f"Ridge complex: {t.Name}")
            c.use_fake_user = True
        plant_models.composed(t, "fall")  # (and a look of its own)
    for o in [o for o in bpy.data.objects if o.type == "MESH" and not o.get("ridge_kind")]:
        bpy.data.objects.remove(o)
    one = tmp_path / "one.blend"  # (one model, as it takes in a file)
    bpy.data.libraries.write(str(one), {m for n in model_share._base_names("Pine") if (m := bpy.data.meshes.get(n))},
                             compress=False)  # fmt: skip
    big = tmp_path / "before.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(big), copy=True, compress=False)
    said = model_share.consolidate(s)
    assert "3 species now show another's model" in said
    assert {model_share.model_key(t.Name) for t in [oak, *others]} == {"Birch"}  # (the first by name keeps it)
    small = tmp_path / "after.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(small), copy=True, compress=False)
    assert os.path.getsize(big) - os.path.getsize(small) > 2.0 * os.path.getsize(
        one
    )  # (three copies gone; one.blend has a file's own overhead)
    assert model_share.consolidate(s) == ""  # (once)


def test_models_kept_in_ridge_files(opened, tmp_path):  # noqa: F811
    """Advanced › Plant models › Keep them in Ridge Files: each model written once beside the IFC and linked;
    off again, back in this file; the older per-species copies offered for removal."""
    from ridge_blender import model_share, plant_models

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    from ridge_blender import model_share as _ms

    _ms._set_map({})  # (the plant library collection lives on in this test Blender: a fresh start)
    # (0.50: and so do the models other tests made, which were written out with this one's: the test passed
    # alone and failed in a run)
    for me in [m for m in bpy.data.meshes if m.name.startswith(f"{plant_models.PREFIX}: ")]:
        bpy.data.meshes.remove(me)
    for lib in list(bpy.data.libraries):
        bpy.data.libraries.remove(lib)
    oak, oaks = _kind(s, "Larch", n=1)
    trunk = _model("bq_Tree_Larix", leaf_name="bq_Leaf_Larix")
    plant_models.use_selected(s, oak.GlobalId, [trunk, *trunk.children], render=False)
    folder = tmp_path / "Ridge Files" / "Plant models"
    assert not folder.exists()  # (0.33.1: no copy a species there any more)
    folder.mkdir(parents=True)
    (folder / "Elm.blend").write_bytes(b"old copy")
    assert [f.name for f in model_share.old_copies(s)] == ["Elm.blend"]
    bpy.context.scene.ridge_models_offload = True
    files = list(folder.glob("Larch *.blend"))
    assert len(files) == 1
    whole = plant_models.model_mesh(oak)
    assert whole is not None and whole.library is not None
    assert any("linked" in x for x in model_share.kept_lines(s))
    assert [f.name for f in model_share.old_copies(s)] == ["Elm.blend"]
    pics = tmp_path / "Ridge Files" / "Plant images"
    pics.mkdir(parents=True, exist_ok=True)
    (pics / "Old copy.png").write_bytes(b"png")
    assert [f.name for f in model_share.old_pictures(s)] == ["Old copy.png"]
    assert "2 older plant files removed" in model_share.remove_old_copies(s)
    bpy.context.scene.ridge_models_offload = False
    assert plant_models.model_mesh(oak).library is None
    # (0.50: only this test's own folder: models other tests linked live on in the same Blender, which made
    # this test pass alone and fail in a run)
    assert not [lib for lib in bpy.data.libraries if str(folder) in bpy.path.abspath(lib.filepath)]
