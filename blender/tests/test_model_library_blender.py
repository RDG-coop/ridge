"""The plant model library (0.25, Fen 261204): a model is worked on once and kept, under its own
name, in one shared folder; giving it to another species takes a copy, with nothing worked out or
rendered again; the picker shows each model's thumbnail; a model made by an older Ridge is made
again the next time it is used."""

import json
import time

import bpy
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)
from test_plant_speed_blender import _kind, _model, _objs, _tris


def test_a_model_is_worked_on_once_and_kept_for_everyone(opened, tmp_path, monkeypatch):  # noqa: F811
    from ridge_blender import lists, model_library, plant_looks, plant_models
    from ridge_blender.ridge_core import plantlife, plantmodels

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    scene = bpy.context.scene
    scene.ridge_timeline_on = False
    scene.ridge_plant_size_variation = 0.0
    lib = tmp_path / "Plant model library"
    lib.mkdir()
    monkeypatch.setattr(model_library, "folder", lambda: lib)
    model_library.forget()
    assert model_library.entries() == [] and model_library.summary().startswith("0 models")
    oak, oaks = _kind(s, "Oak", n=2)
    elm, elms = _kind(s, "Elm", n=2, at=(-50.0, -40.0))
    plantlife.set_value(s.project, elm, "MatureHeight", plantlife.value(s.project, oak, "MatureHeight")[0] * 0.5)
    s.build_view()
    lists.sync()

    # a model given to the oak: worked on (its pictures rendered), then kept in the library under its own name
    trunk = _model("bq_Tree_Quercus-robur_A_summer", leaf_name="bq_Leaf_Quercus")
    assert model_library.clean_name([trunk]) == "bq_Tree_Quercus-robur_A_summer"
    dup = bpy.data.objects.new("bq_Tree_Quercus-robur_A_summer.001", trunk.data)
    assert model_library.clean_name([dup]) == "bq_Tree_Quercus-robur_A_summer"  # (Blender's .001 left off)
    t0 = time.time()
    plant_models.use_selected(s, oak.GlobalId, [trunk, *trunk.children])
    worked = time.time() - t0
    f = model_library.put(s, oak, model_library.clean_name([trunk]))
    assert f == lib / "bq_Tree_Quercus-robur_A_summer.blend" and f.exists()
    info = json.loads(f.with_suffix(".json").read_text())
    assert info["process"] == model_library.PROCESS and info["triangles"] > 0 and not info["evergreen"]
    assert f.with_suffix(".png").exists()  # its thumbnail
    [e] = model_library.entries()
    assert e["name"] == "bq_Tree_Quercus-robur_A_summer" and not e["stale"] and e["thumb"] is not None
    assert not any(m.name.startswith("Ridge complex: ⟪") for m in bpy.data.meshes)  # nothing of it left here
    items = model_library.picker_items()
    assert [i[0] for i in items] == [e["name"]]  # the picker's item (its thumbnail an icon, in a window)

    # given to the elm from the library: nothing worked out, nothing rendered
    rendered = []
    monkeypatch.setattr(plant_looks, "render_image", lambda *a, **k: rendered.append(a) or None)
    monkeypatch.setattr(plant_looks, "render_views", lambda *a, **k: rendered.append(a) or None)
    monkeypatch.setattr(plant_models, "use_selected", lambda *a, **k: pytest.fail("worked on again"))
    t0 = time.time()
    r = model_library.give(s, elm.GlobalId, e["name"])
    took = time.time() - t0
    assert not r["remade"] and rendered == [] and took < max(2.0, worked)
    whole_oak = plant_models.model_mesh(oak)
    whole_elm = plant_models.model_mesh(elm)
    # (0.33.1: the library's model itself, once in this file, shown by the elm at its own height)
    from ridge_blender import model_share

    assert whole_elm is not None and whole_elm.name == "Ridge complex: ⟪bq_Tree_Quercus-robur_A_summer⟫"
    assert _tris(whole_elm) == _tris(whole_oak)
    assert model_share.factor(s, elm) * model_library._height(whole_elm) == pytest.approx(
        model_library._height(whole_oak) * 0.5, rel=1e-3)  # fmt: skip
    assert plantmodels.has_model(elm) and r["height"] == pytest.approx(plantmodels.target_height(s.project, elm))
    assert plant_models.has_part(elm, "leaves")
    img = bpy.data.images.get(plant_looks.image_name("Elm", "leaves"))  # its pictures came with it
    assert img is not None and img.size[0] > 0
    # (0.33.1: one picture file a model, named for the library's model, whichever species shows it)
    assert (tmp_path / "Ridge Files" / "Plant images" / "bq_Tree_Quercus-robur_A_summer.png").exists()
    assert plantmodels.texture_of(elm) == "Ridge Files/Plant images/bq_Tree_Quercus-robur_A_summer.png"
    assert bpy.data.images.get(plant_looks.preview_name("Elm")) is not None
    assert not (tmp_path / "Ridge Files" / "Plant models").exists()  # (0.33.1: kept in this file only)
    scene.ridge_plant_level = "COMPLEX"
    assert _objs(s, elms)[0].data is whole_elm
    assert _objs(s, elms)[0].dimensions.z == pytest.approx(model_library._height(whole_oak) * 0.5, rel=1e-2)
    scene.ridge_plant_level = "SIMPLE"
    assert _objs(s, elms)[0].data.materials[0].name == "Ridge plant: Elm"  # textured with its picture
    monkeypatch.undo()

    # a model made by an older Ridge: worked on again the next time it is used, and kept
    monkeypatch.setattr(model_library, "folder", lambda: lib)
    info["process"] = model_library.PROCESS - 1
    f.with_suffix(".json").write_text(json.dumps(info))
    model_library.forget()
    assert model_library.entries()[0]["stale"] and "made by an older Ridge" in model_library.summary()
    ash, _ashes = _kind(s, "Ash", n=1, at=(-50.0, -20.0))
    s.build_view()
    r = model_library.give(s, ash.GlobalId, e["name"], render=False)
    assert r["remade"] and plant_models.model_mesh(ash) is not None
    assert not model_library.entries()[0]["stale"]
    with pytest.raises(ValueError, match="no model called"):
        model_library.give(s, ash.GlobalId, "Not there")


def test_a_types_model_is_worked_on_once_for_all_its_species(opened, tmp_path, monkeypatch):  # noqa: F811
    """0.24.1 gave a type's model to each of its species by working on it again for each (and
    rendering its pictures again): one species is worked on, the others show it at their height (0.33.1: the
    one model, not copies)."""
    from ridge_blender import plant_models

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    for name in ("Lime", "Plane", "Rowan"):
        _kind(s, name, n=1)
    s.build_view()
    trunk = _model("Street tree")
    calls = []
    real = plant_models.use_selected
    monkeypatch.setattr(plant_models, "use_selected", lambda *a, **k: calls.append(a[1]) or real(*a, **k))
    before = {t.Name for t in plant_models.species_of_type(s, "Tree") if plant_models.has_own_model(t)}
    r = plant_models.use_selected_for_type(s, "Tree", [trunk, *trunk.children], render=False)
    assert len(calls) == 1 and len(r["given"]) >= 3 and set(r["kept"]) == before
    for name in r["given"]:
        t = next(t for t in plant_models.species_of_type(s, "Tree") if t.Name == name)
        me = plant_models.model_mesh(t)
        assert me is not None and me.get(plant_models.FROM_TYPE) == "Tree"
