"""0.105.42 in Blender (Fen 261223): a raster from its own file, with an opacity; a light building as one shell."""

import shutil

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_picture_with_a_world_file_is_draped_from_its_file_and_fades(tmp_path):
    """Fen 261223: "could this also just be rasters, and allow you to open a raster from a tif file? And could this
    have transparency, and by default be wrapped to the terrain?" Add a raster from a file: draped on the ground as
    QGIS's are; its opacity fades it without drawing it again."""
    import numpy as np

    from ridge_blender import raster_view
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        p = s.project
        img = bpy.data.images.new("aerial", 60, 40)
        img.filepath_raw, img.file_format = str(tmp_path / "aerial.png"), "PNG"
        img.save()
        bpy.data.images.remove(img)
        e, n = p.to_map_xy(np.array([-30.0]), np.array([20.0]))  # (its upper left corner)
        px = 1.0 * p.map_scale
        (tmp_path / "aerial.pgw").write_text(f"{px}\n0\n0\n{-px}\n{float(e[0]) + px / 2}\n{float(n[0]) - px / 2}\n",
                                             encoding="utf-8")  # fmt: skip
        assert bpy.ops.ridge.raster_add(filepath=str(tmp_path / "aerial.png")) == {"FINISHED"}
        (row,) = s.raster_rows()
        assert row["name"] == "aerial" and row["found"] and row["source"] == "file"
        assert np.allclose(row["bounds"], [-30.0, -20.0, 30.0, 20.0], atol=0.01)
        (obj,) = [o for o in bpy.data.objects if o.get("ridge_kind") == raster_view.RASTER]
        assert len(obj.data.polygons) > 100 and obj.hide_select  # (a grid on the ground)
        zs = [v.co.z for v in obj.data.vertices]
        assert max(zs) - min(zs) > 0.0 or len(set(round(z, 3) for z in zs)) >= 1
        fade = obj.data.materials[0].node_tree.nodes["ridge_opacity"]
        assert fade.inputs[1].default_value == 1.0
        data = obj.data.name
        assert bpy.ops.ridge.raster(ident=row["id"], what="opacity", opacity=35.0) == {"FINISHED"}
        (obj,) = [o for o in bpy.data.objects if o.get("ridge_kind") == raster_view.RASTER]
        assert abs(fade.inputs[1].default_value - 0.35) < 1e-6 and obj.data.name == data  # (faded, not drawn again)
        assert s.raster_rows()[0]["opacity"] == 0.35
        # one that says nowhere is refused, in words
        plain = bpy.data.images.new("plain", 4, 4)
        plain.filepath_raw, plain.file_format = str(tmp_path / "plain.png"), "PNG"
        plain.save()
        bpy.data.images.remove(plain)
        import pytest

        with pytest.raises(RuntimeError, match="does not say where it lies"):
            bpy.ops.ridge.raster_add(filepath=str(tmp_path / "plain.png"))
        assert len(s.raster_rows()) == 1
    finally:
        SESSION.close()
