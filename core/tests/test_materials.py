"""Lib › Materials (0.44, Fen 261210: "Would like to display different materials for the hardscapes - right now they
are preset by you ... a 'materials' carrot, so the materials can be set separately and across the project ... the
same list features, relationship to the office folder ... a little material preview too with scale ... and the
material should be able to set the scale of the material")."""

import numpy as np
import pytest

from conftest import EPSG, ORIGIN

from ridge_core import assemblies as asm
from ridge_core import materials, panel
from ridge_core.project import RidgeProject


@pytest.fixture
def p():
    return RidgeProject.create("Materials", EPSG, *ORIGIN)


def test_a_materials_look_kept_with_the_project_and_offered_to_layers(p):
    assert "Pavers" in materials.names(p) and not materials.look(p, "Pavers")["own"]
    lk = materials.set_look(p, "Pavers", color="#aa5533", size=0.5, pattern="brick")
    assert lk["own"] and lk["rgb"] == pytest.approx((0xAA / 255, 0x55 / 255, 0x33 / 255)) and lk["size"] == 0.5
    new = materials.add(p, "Bluestone", like="Pavers")
    assert new == "Bluestone" and materials.look(p, new)["size"] == 0.5
    items = {it.name: it for it in panel.material_items(p)}
    assert items["Pavers"].info == "Project" and items["Concrete"].info == "Ridge" and items["Bluestone"].renamable
    # the assemblies' layers offer it, with the pencil to Lib › Materials
    t = asm.create(p, asm.HARDSCAPE, "Bluestone walk", [("Bluestone", 2.0), ("Gravel base", 6.0)])
    v = panel.assembly_layer_options(p, t, 0)
    f, val = v.fields[0]
    assert val == "Bluestone" and ("Bluestone", "Bluestone") in f.choices and f.buttons[0][0] == "lib_material"
    assert panel.LIB_OF["lib_material"] == "materials" and "materials" in panel.TAB_SECTIONS["lib"]
    assert materials.users(p, "Bluestone") == 1
    # renamed: the layers follow
    assert materials.rename(p, "Bluestone", "Blue stone")
    assert (
        asm.layers(p, t)[0][0] == "Blue stone" or asm.layers(p, asm.find(p, "Bluestone walk"))[0][0] == "Blue stone"
    )
    # a picture: its options say where it is missing
    materials.set_look(p, "Blue stone", pattern="picture", picture="bluestone.jpg")
    v = panel.material_options(p, "Blue stone")
    assert [f.key for f, _v in v.fields] == ["color", "pattern", "picture", "size", "category"]
    assert any("isn't found" in line for line in v.lines)
    with pytest.raises(ValueError, match="more than 0"):
        materials.set_look(p, "Pavers", size=0)


def test_the_preview_shows_the_pattern_at_its_scale_with_a_bar(p):
    img = materials.swatch(p, "Pavers", px=96)
    assert img.shape == (96, 96, 4) and img.dtype == np.uint8
    assert img[:80, :, :3].std() > 5  # (a pattern, not a flat color)
    assert (img[-6:-3, 4:52, :3] == 255).any() and (img[-6:-3, 4:52, :3] == 30).any()  # (the bar)
    assert materials.swatch_caption(p, "Pavers").startswith("Bar 1 ft")
    materials.set_look(p, "Pavers", size=2.0)
    assert materials.swatch_caption(p, "Pavers") == "Bar 2 ft · one repeat 2 ft"
    pic = np.zeros((4, 4, 3), np.uint8)
    pic[:2] = 255
    materials.set_look(p, "Pavers", pattern="picture", picture="x.png")
    img = materials.swatch(p, "Pavers", picture=pic)
    assert set(np.unique(img[:80, :, 0])) == {0, 255}  # (the picture, repeated)


def test_the_office_library_push_and_pull(p, tmp_path):
    lib = materials.Library(tmp_path)
    materials.set_look(p, "Gravel", color="#777766", size=0.2)
    assert materials.status(p, "Gravel", lib) == ""
    materials.push(p, "Gravel", lib)
    lib = materials.Library(tmp_path)
    assert materials.status(p, "Gravel", lib) == "same" and lib.rows["Gravel"]["color"] == "#777766"
    q = RidgeProject.create("Other", EPSG, *ORIGIN)
    items = {it.name: it for it in panel.material_items(q, lib)}
    assert items["Gravel"].info == "Ridge"  # (Ridge's own name: listed once)
    materials.pull(q, "Gravel", lib)
    assert materials.look(q, "Gravel")["size"] == pytest.approx(0.2)
    materials.set_look(q, "Gravel", size=0.3)
    assert materials.status(q, "Gravel", lib) == "changed"
    assert [b for b, _l in panel.material_options(q, "Gravel", lib).buttons] == ["material_push", "material_pull"]


def test_materials_are_a_standard_list(p):
    """0.105.11 (the outside review's R4): Lib › Materials through the one standard list, as both apps call it: its
    + a copy of the one picked, a look, a rename, the bin's own words, and why it can't when a layer uses it."""
    from ridge_core import listkinds
    from ridge_core.hostsession import HostSession

    s = HostSession()
    s.project = p
    assert listkinds.get("materials").adds == ("material_add",) and panel.LABELS["material_add"]
    assert "Pavers" in [it.id for it in s.kept_items("materials")]
    new = s.kept_add("materials", "material_add", "Pavers")
    assert new == "Pavers (copy)" and new in [it.id for it in s.kept_items("materials")]
    s.kept_set_option("materials", new, "size", 1.5)
    assert materials.look(p, new)["size"] == 1.5 and s.kept_options("materials", new) is not None
    assert s.kept_rename("materials", new, "Granite") and "Granite" in materials.names(p)
    with pytest.raises(ValueError, match="nothing to take away"):  # (Ridge's own, untouched: said, never silently)
        s.kept_remove("materials", "Gravel")
    s.ifc_dirty = False
    assert s.kept_remove("materials", "Granite") == "“Granite” removed" and s.ifc_dirty
    assert "Granite" not in materials.names(p)
