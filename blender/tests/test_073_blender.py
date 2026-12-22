"""0.73.0 in Blender: an architect's own materials."""

import importlib.util
from pathlib import Path

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_linked_buildings_materials_and_glass_are_drawn(opened, tmp_path):  # noqa: F811
    """Fen 261215: "the IFC import doesnt preserve materials, window transparency, etc. When I import into Bonsai it
    does, can Ridge's import preserve materials?"."""
    from ridge_blender import scan_view

    spec = importlib.util.spec_from_file_location("architects_ifc", Path(__file__).parents[2] / "core" / "tests"
                                                  / "architects_ifc.py")  # fmt: skip
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    s = opened
    oe, on, oh = s.project.origin
    mm = s.project.length_unit.metres * 1000.0
    (tmp_path / "arch").mkdir()
    path = mod._architects_ifc(tmp_path / "arch" / "House.ifc", oe * mm, on * mm, oh * mm, glass=True)
    assert bpy.ops.ridge.link_model(filepath=str(path)) == {"FINISHED"}
    glass = next(o for o in bpy.data.objects if o.get("ridge_kind") == scan_view.PART and o.name.endswith("Wall 2"))
    mats = [m for m in glass.data.materials if m is not None]
    assert mats and "Glass" in mats[0].name
    bsdf = mats[0].node_tree.nodes.get("Principled BSDF")
    assert bsdf.inputs["Alpha"].default_value < 0.5  # (see-through)
    assert tuple(round(c, 2) for c in bsdf.inputs["Base Color"].default_value[:3]) == (0.2, 0.5, 0.8)
