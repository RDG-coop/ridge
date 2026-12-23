"""0.105.30 in Blender (Fen 261223, testing 0.105.29 on his Mac): Open on Ridge's own with Bonsai installed, a row
with a setting of its own drawn, every icon Ridge names one this Blender has, an Alignment's Vehicle offered."""

import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import bpy
from test_blender import FIXTURE, _Layout, addon, opened  # noqa: F401 (the fixtures)


def _ctx():
    return SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                           region=SimpleNamespace(width=1600), active_object=None,
                           view_layer=bpy.context.view_layer)  # fmt: skip


def test_open_is_on_ridges_own_with_bonsai_installed(addon, tmp_path):  # noqa: F811
    """ "when I have a template open and then open a Ridge file into it, it makes a totally new blender file"; "I
    imported the ridge points buildings, but nothing comes into the layer or the viewport": the panel's Open went
    through Bonsai whenever Bonsai was installed (Bonsai mode: Ridge draws no building; a second project there
    starts a new Blender file). Open is Ridge's own, whatever is installed; the Blender file open stays the one."""
    import fake_bonsai

    from ridge_blender.session import SESSION

    fake_bonsai.install()
    try:
        path = tmp_path / "site.ifc"
        shutil.copyfile(FIXTURE, path)
        blend = bpy.data.filepath
        assert bpy.ops.ridge.open_project(filepath=str(path)) == {"FINISHED"}
        assert SESSION.mode == "standalone" and SESSION.project is not None
        assert bpy.data.filepath == blend  # (the Blender file open is still the one open)
    finally:
        SESSION.close()
        fake_bonsai.uninstall()


def test_a_row_with_a_setting_of_its_own_is_drawn(opened):  # noqa: F811
    """A Python error in Planting whenever the picked plant had a setting of its own: Blender 5.3 has no icon
    SEQUENCE_COLOR_04 (now STRIP_COLOR_04), the green mark beside such a setting."""
    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import plants
    from ridge_blender.session import SESSION

    els = plants.plants(SESSION.project)
    if not els:
        oak = plants.add_species(SESSION.project, "Own Oak", botanical_name="Quercus alba")
        els = [plants.place_plant(SESSION.project, oak, 0.0, 0.0, SESSION.grade(), sid=SESSION.sid)]
    one = els[0].GlobalId
    SESSION.plants.set_plant_option(one, "PlantedHeight", 6.0)
    lists.sync()
    lists.select("plants", one)
    assert any(f.own for f, _v in lists.options("plants", one).fields)
    log = []
    ui.RIDGE_PT_planting.draw(SimpleNamespace(layout=_Layout(log)), _ctx())  # (_Layout refuses an unknown icon)
    assert lists.OWN_ICON in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys()
    assert lists.OWN_ICON != "NONE"


def test_every_icon_ridge_names_is_one_this_blender_has():
    """Every icon="..." written out in Ridge for Blender exists here: a name Blender renames is found by the suite,
    not by the person whose panel stops drawing."""
    import ridge_blender

    have = set(bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys())
    root = Path(ridge_blender.__file__).parent
    missing = {}
    for f in sorted(root.glob("*.py")):
        text = f.read_text(encoding="utf-8")
        text = re.sub(r"invoke_confirm\((?:[^()]|\([^()]*\))*\)", "", text)  # (a dialog's icon: another list)
        for name in re.findall(r"""icon\s*=\s*["']([A-Z][A-Z0-9_]+)["']""", text):
            if name not in have:
                missing.setdefault(f.name, set()).add(name)
    assert not missing, f"icons this Blender does not have: {missing}"
    from ridge_blender.ridge_core import panel

    named = {v["blender"] for v in panel.FIELD_ICONS.values() if isinstance(v, dict) and v.get("blender")}
    assert not named - have, named - have


def test_an_alignments_vehicle_is_offered_in_its_dropdown(opened):  # noqa: F811
    """ "I see vehicles in the Lib, but under an alignment, no vehicles show up as options": the field's choices
    change (Lib's list), so it is a menu of them, never a fixed dropdown made when Ridge loads."""
    from ridge_blender import list_ops, lists
    from ridge_blender.ridge_core import grading, profiles, vehicles

    s = opened
    el = grading.add_linear(s.project, [(-60.0, -40.0, 0.0), (20.0, -40.0, 0.0), (20.0, 40.0, 0.0)], sid=s.sid,
                            Fillet=30.0, profile=profiles.Profile("Drive", 12.0, 12.0, 3.0, 3.0))  # fmt: skip
    bpy.ops.ridge.refresh()
    lists.sync()
    lists.select("operations", el.GlobalId)
    menu = lists.LIST_CHOICES[("operations", "Vehicle")]
    assert hasattr(bpy.types, menu)
    offered = []

    class Lay:
        def operator(self, idname, text="", icon=""):
            offered.append(text)
            return SimpleNamespace()

    getattr(bpy.types, menu).draw(SimpleNamespace(layout=Lay()), bpy.context)
    assert offered == ["None", *(v["name"] for v in vehicles.defaults())]
    assert any(c.__name__ == menu for c in list_ops.CHOICE_MENUS)
    assert bpy.ops.ridge.set_option_value(key="operations", field="Vehicle", value="fire") == {"FINISHED"}
    assert vehicles.of(s.project.model.by_guid(el.GlobalId)) == "fire"
    assert bpy.ops.ridge.set_option_value(key="operations", field="Vehicle", value="") == {"FINISHED"}
    assert vehicles.of(s.project.model.by_guid(el.GlobalId)) == ""
