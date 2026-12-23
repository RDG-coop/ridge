"""0.105.37 in Blender: a .blend made on another computer finds its Ridge project; a clearing of a later phase."""

import shutil

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_blend_made_on_another_computer_finds_its_project(tmp_path):
    """Fen 261223 (a colleague's .blend, made on Windows, opened on a Mac): "many of the paths stored in the
    blender are full paths vs relative, including the Ridge file. So when I open the Blend file, Im seeing this"
    (This file used H:\\Shared drives\\...ifc, and nothing opened). The project is looked for from where the
    .blend is; the .blend keeps the project's path from itself each time it is saved."""
    from ridge_blender.session import SESSION

    site = tmp_path / "Shared drives" / "Team" / "Site A"
    (site / "3D").mkdir(parents=True)
    (site / "Blender").mkdir()
    ifc = site / "3D" / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.close()
    bpy.ops.wm.save_as_mainfile(filepath=str(site / "Blender" / "model.blend"))
    sc = bpy.context.scene
    try:
        # as the colleague's computer left it: a whole Windows path, nothing else
        sc["ridge_path"] = "H:\\Shared drives\\Team\\Site A\\3D\\site.ifc"
        sc.pop("ridge_path_rel", None)
        assert bpy.ops.ridge.reconnect() == {"FINISHED"}
        assert SESSION.project is not None and str(SESSION.project.path) == str(ifc)
        assert sc["ridge_path"] == str(ifc) and sc["ridge_path_rel"] == "../3D/site.ifc"
        # saved: its path from the .blend is kept; a project somewhere this computer has not got is said
        SESSION.close()
        sc["ridge_path"], sc["ridge_path_rel"] = "H:\\Elsewhere\\other.ifc", ""
        try:
            got = bpy.ops.ridge.reconnect()
        except RuntimeError as e:  # (an operator's ERROR report)
            got = str(e)
        assert got != {"FINISHED"} and SESSION.project is None
        sc["ridge_path"], sc["ridge_path_rel"] = "H:\\Nowhere\\gone.ifc", "../3D/site.ifc"
        assert bpy.ops.ridge.reconnect() == {"FINISHED"}  # (by its path from the .blend alone)
        assert str(SESSION.project.path) == str(ifc)
    finally:
        SESSION.close()
        sc.pop("ridge_path", None)
        sc.pop("ridge_path_rel", None)


def test_a_clearing_of_a_later_phase_is_not_drawn_in_an_earlier_one(opened):  # noqa: F811
    """Fen 261223: "I have a clearing thats in the proposed phase, but when Im viewing existing, I still see it"."""
    import shapely

    from ridge_blender import display
    from ridge_blender.ridge_core import phases

    s = opened
    ids = [q["id"] for q in phases.phases(s.project)]
    later = ids[1] if len(ids) > 1 else phases.add_phase(s.project, "Proposed")
    s.set_phase(later)
    guid = s.clearings.add_clearing(shapely.box(5, 5, 25, 25), "Proposed roof")
    s.build_view()

    def drawn():
        return [
            o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING and o.get("ridge_guid") == guid
        ]

    assert drawn()
    s.set_phase(ids[0])
    s.build_view()
    assert not drawn()
    s.set_phase(later)
    s.build_view()
    assert drawn()
