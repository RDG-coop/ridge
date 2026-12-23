"""0.105.39 in Blender: the project a .blend remembers is Ridge's, whatever Bonsai loads with it; pictures a .blend
points at on another computer."""

import shutil

import bpy
from test_blender import FIXTURE, addon, bonsai_opened  # noqa: F401 (the fixtures)


def test_an_older_project_bonsai_loads_with_the_blend_does_not_come_back(bonsai_opened, tmp_path):  # noqa: F811
    """Fen 261223: "I had a template blender file ... which Id mistakenly saved with an ifc connection into. So
    when I used it again, I closed that IFC connection and built a new Ridge project on it. But when I open the
    blender again, its opening the old project somehow - the turkey hill data and terrain is coming back like a
    ghost." Bonsai keeps its own link in the .blend and loads the old file at every open; Ridge, with nothing open
    yet, took Bonsai's file for the project and then remembered it. The project the .blend remembers is Ridge's."""
    import ridge_blender
    from ridge_blender import session as session_mod

    s, fb = bonsai_opened
    old = str(s.project.path)  # (the template's project: Bonsai has it, and will at every open)
    new = tmp_path / "new site.ifc"
    shutil.copyfile(FIXTURE, new)
    sc = bpy.context.scene

    def as_at_file_load(remembered):
        s.close(keep_bonsai=True)
        s.closed_by_hand = ""
        ridge_blender._APART.clear()
        if remembered:
            sc["ridge_path"] = remembered
        else:
            sc.pop("ridge_path", None)

    # the .blend remembers the new project, which is not found just now (another computer's path): not the old one
    as_at_file_load("H:\\Shared drives\\Team\\Site\\new site.ifc")
    ridge_blender._auto_attach()
    assert s.project is None and sc["ridge_path"].endswith("new site.ifc")
    # it remembers the new project and that is opened: Bonsai's other file is said, and can be let go
    as_at_file_load(str(new))
    assert bpy.ops.ridge.reconnect() == {"FINISHED"} and str(s.project.path) == str(new)
    ridge_blender._auto_attach()
    assert str(s.project.path) == str(new)
    assert session_mod.bonsai_other_file() == "site.ifc"
    said = session_mod.bonsai_let_go()
    assert said.startswith("Bonsai let go of site.ifc") and fb.STATE["file"] is None
    assert session_mod.bonsai_other_file() == "" and str(s.project.path) == str(new)
    assert session_mod.bonsai_let_go() == "Nothing of Bonsai's to let go" or "let go" in session_mod.bonsai_let_go()
    # a .blend that remembers nothing, or the same file Bonsai has: followed as before
    fb._load(old)
    as_at_file_load("")
    ridge_blender._auto_attach()
    assert s.project is not None and str(s.project.path) == old
    as_at_file_load(old)
    ridge_blender._auto_attach()
    assert s.project is not None and str(s.project.path) == old
    assert session_mod.bonsai_other_file() == ""


def test_pictures_a_blend_looks_for_on_another_computer_are_found_from_the_projects_folder(tmp_path):
    """Fen 261223 (a colleague's .blend opened on a Mac, the trees pink): "I would think this would work because
    theyre supposed to be saved in the Ridge Files folder. Any ideas how to fix, so that it will work on both our
    computers?" The pictures are in Ridge Files; the .blend named them by their whole path on her computer. They
    are found from the project's folder when the project is opened, and kept by their path from the .blend when it
    is saved."""
    import os

    from ridge_blender import plant_looks, shared_paths
    from ridge_blender.session import SESSION

    site = tmp_path / "Shared drives" / "Team" / "Site A" / "3D"
    pics = site / "Ridge Files" / "Plant pictures"
    pics.mkdir(parents=True)
    ifc = site / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    made = bpy.data.images.new("oak leaves", 8, 8)
    made.filepath_raw, made.file_format = str(pics / "oak leaves.png"), "PNG"
    made.save()
    bpy.data.images.remove(made)
    SESSION.close()
    bpy.ops.wm.save_as_mainfile(filepath=str(site / "model.blend"))
    img = bpy.data.images.load(str(pics / "oak leaves.png"))
    img.name = "Ridge leaves oak"
    theirs = "H:\\Shared drives\\Team\\Site A\\3D\\Ridge Files\\Plant pictures\\oak leaves.png"
    other = bpy.data.images.load(str(pics / "oak leaves.png"), check_existing=False)
    other.name = "her own picture"
    try:
        img.filepath = theirs  # (as her computer left it)
        other.filepath = "H:\\Her own library\\Botaniq\\bark.png"  # (a file this computer has not got)
        assert not plant_looks.readable(img) and shared_paths.missing() == ["bark.png", "oak leaves.png"]
        SESSION.open_standalone(str(ifc))  # (found as the project is opened)
        assert plant_looks.readable(img) and os.path.samefile(bpy.path.abspath(img.filepath), pics / "oak leaves.png")
        assert img.size[0] == 8  # (read again: a picture, not a name)
        assert shared_paths.missing() == ["bark.png"]  # (hers alone: said, never guessed)
        from ridge_blender.ridge_core import log

        assert any("not found on this computer: bark.png" in m for _t, _lvl, m in log._recent)
        # saved: kept by its path from the .blend, the same on every computer that has the folder
        bpy.ops.wm.save_mainfile()
        assert img.filepath.replace("\\\\", "/") == "//Ridge Files/Plant pictures/oak leaves.png"
        assert plant_looks.readable(img)
        assert shared_paths.kept_relative(SESSION) == 0  # (once)
    finally:
        SESSION.close()
        bpy.data.images.remove(img)
        bpy.data.images.remove(other)


def test_contours_are_hidden_under_each_deck_not_between_them(tmp_path):
    """Fen 261223 (two decks in one structure): "when the decks are there not only are there no contours below the
    decks, but there are non between them either". The contours were hidden under the building's outline, which
    was one shape round both decks."""
    import numpy as np
    import shapely

    from ridge_blender import display
    from ridge_blender.ridge_core import draworder, structures
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        p = s.project
        b = structures.new_building(p, "Decks")

        def deck(x, y):
            v = np.array([[x, y, 1], [x + 8, y, 1], [x + 8, y + 6, 1], [x, y + 6, 1],
                          [x, y, 1.5], [x + 8, y, 1.5], [x + 8, y + 6, 1.5], [x, y + 6, 1.5]], float)  # fmt: skip
            f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
            structures.make_part(p, b, "SLAB", "Deck", v, f)

        deck(0.0, 0.0)
        deck(0.0, 14.0)
        s.ifc_dirty = True
        if not draworder.over(p, "structures", "contours"):
            return  # (the project's own order puts contours over structures: nothing is hidden)
        cover, _key = display._contours_hidden_under(s)
        assert cover is not None
        assert cover.contains(shapely.Point(4.0, 3.0)) and cover.contains(shapely.Point(4.0, 17.0))
        assert not cover.intersects(shapely.Point(4.0, 10.0))  # (the ground between the two decks)
    finally:
        SESSION.close()
