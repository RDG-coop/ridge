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
    before = set(shared_paths.missing())  # (pictures other tests in this run left without their files)

    def missing():
        return sorted(set(shared_paths.missing()) - before)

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
        assert not plant_looks.readable(img) and missing() == ["bark.png", "oak leaves.png"]
        SESSION.open_standalone(str(ifc))  # (found as the project is opened)
        assert plant_looks.readable(img) and os.path.samefile(bpy.path.abspath(img.filepath), pics / "oak leaves.png")
        assert img.size[0] == 8  # (read again: a picture, not a name)
        assert missing() == ["bark.png"]  # (hers alone: said, never guessed)
        from ridge_blender.ridge_core import log

        assert any("not found on this computer" in m and "bark.png" in m for _t, _lvl, m in log._recent)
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


def test_a_building_under_a_sections_cut_is_selected_and_moved_whole(tmp_path):
    """Fen 261223 (the architect's IFC, a section cutting it, to set its height): "I do a section cut and then
    under Structures select its objects to select all of the building. But not all of the objects select. After
    hitting select its objects and moving, you can see it leaves behind a bunch of the building elements". The
    parts the cut slices are seen as trimmed copies, their originals switched off: only the uncut parts were
    selected, and moved."""
    import numpy as np
    from mathutils import Matrix
    from test_071_blender import _linked, _parts

    from ridge_blender import lists, scan_view, section_solid, section_view
    from ridge_blender.ridge_core import fromscan
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    bpy.context.scene.ridge_sections_on = True
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        guid = _linked(s, tmp_path)
        b = s.project.model.by_guid(guid)
        parts = _parts(guid)
        world = np.vstack([np.array([o.matrix_world @ v.co for v in o.data.vertices]) for o in parts])
        mid = (world.min(axis=0) + world.max(axis=0)) / 2
        # a section along one of its walls, through the wall's thickness (so the cut slices it)
        wall = parts[-1]
        wv = np.array([wall.matrix_world @ v.co for v in wall.data.vertices])
        wmid = (wv.min(axis=0) + wv.max(axis=0)) / 2
        assert mid is not None
        bpy.context.scene.cursor.location = (float(wmid[0]), float(wmid[1]), 0.0)
        assert bpy.ops.ridge.add_section(how="CURSOR", length=80.0) == {"FINISHED"}
        sec = lists.current("sections")
        s.sections.section_exact = True
        section_view.cut(s, "")  # (cut again, exactly: it may be cutting already, as a draft)
        section_view.cut(s, sec)
        parts = _parts(guid)
        cut_off = [o for o in parts if o.get(section_solid.OFF)]
        assert cut_off, "the test means nothing: the cut slices none of the building"
        lists.select("buildings", guid)
        assert bpy.ops.ridge.list_action(key="buildings", action="building_select") == {"FINISHED"}
        picked = list(bpy.context.selected_objects)
        seen = [x for o in parts for x in section_solid.stand_ins(o) if x.visible_get()]
        assert {o.name for o in picked} == {o.name for o in seen}  # (all of it that is seen, copies included)
        assert any(o.get("ridge_kind") == section_solid.COPY for o in picked)
        # moved 3 up, as G then Z would
        before = np.vstack([q["verts"] for q in fromscan.shapes(s.project, b)])
        lift = Matrix.Translation((0.0, 0.0, 3.0 * s.scale))
        for o in picked:
            o.matrix_world = lift @ o.matrix_world
        assert s.pending_edits().get("buildings moved") == 1
        # every part of it went, the ones switched off too
        zs = {round(float(o.matrix_world.translation.z), 4) for o in _parts(guid)}
        assert len(zs) == 1
        assert bpy.ops.ridge.refresh() == {"FINISHED"} and not s.pending_edits()
        after = np.vstack([q["verts"] for q in fromscan.shapes(s.project, b)])
        assert np.abs(after - (before + (0.0, 0.0, 3.0))).max() < 1e-3  # (the whole building, 3 up; nothing left)
        assert scan_view.moved(s) == {}
    finally:
        section_view.cut(s, "")
        SESSION.close()


def test_a_click_on_a_panel_over_the_view_ends_the_click_tools(tmp_path, monkeypatch):
    """Fen 261223: "When youre adding a new spot elevation, you can click the first one, but if you click off of
    the terrain, say in the Npanel, it should stop. Right now ... it keeps placing Spot Elevations on the terrain
    behind the NPanel". The sidebar is drawn over the view, so a click on it is inside the view's rectangle."""
    from types import SimpleNamespace

    from ridge_blender import lists
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        sc = s.scale
        monkeypatch.setattr(lists, "_spot_ground", lambda ctx, r, rv, mouse: (5.0 * sc, 5.0 * sc, 0.0))
        view = SimpleNamespace(type="WINDOW", x=0, y=0, width=800, height=600)
        sidebar = SimpleNamespace(type="UI", x=560, y=0, width=240, height=600)  # (over the view's right side)
        folded = SimpleNamespace(type="TOOLS", x=0, y=0, width=1, height=600)  # (closed: nothing to click on)
        area = SimpleNamespace(
            header_text_set=lambda t: None, tag_redraw=lambda: None, regions=[view, sidebar, folded]
        )
        ctx = SimpleNamespace(area=area, window=SimpleNamespace(cursor_modal_restore=lambda: None))

        def ev(x, y=300):
            return SimpleNamespace(type="LEFTMOUSE", value="PRESS", mouse_x=x, mouse_y=y)

        assert lists.click_in_view(ctx, view, ev(200)) and not lists.click_in_view(ctx, view, ev(700))
        assert lists.click_in_view(ctx, view, ev(0)) and not lists.click_in_view(ctx, view, ev(900))
        op = SimpleNamespace(_region=view, _rv3d=None, placed=0, report=lambda *a: None)
        op._end = lambda c: lists.RIDGE_OT_spot_click._end(op, c)
        modal = getattr(lists.RIDGE_OT_spot_click.modal, "__wrapped__", lists.RIDGE_OT_spot_click.modal)
        before = len(lists._items_raw("spots"))
        assert modal(op, ctx, ev(200)) == {"RUNNING_MODAL"} and len(lists._items_raw("spots")) == before + 1
        got = modal(op, ctx, ev(700))  # (on the sidebar)
        assert got == {"FINISHED", "PASS_THROUGH"} and len(lists._items_raw("spots")) == before + 1
    finally:
        SESSION.close()


def test_bring_in_all_brings_the_buildings_and_the_trees(tmp_path):
    """Fen 261223: "Import > Ridge points, before the bring in trees and buildings, can you add a bring in all
    button"."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import fromscan, panel, plants
    from ridge_blender.ridge_core.fromscan_sample import sample
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        assert panel.LABELS["scan_all"] == "Bring in all" and panel.TIPS["scan_all"]
        oe, on, oz = s.project.origin
        s.scan.set_scan_file(sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5))
        fromscan.set_settings(s.project, within=fromscan.WITHIN_ALL)
        trees, buildings = len(plants.plants(s.project)), len(fromscan.scanned(s.project, "building"))
        assert bpy.ops.ridge.scan_bring(what="all") == {"FINISHED"}
        assert len(plants.plants(s.project)) > trees and len(fromscan.scanned(s.project, "building")) > buildings
        assert "Ridge Points" in {i.note for i in lists.items("buildings")}
        assert "Buildings:" in s.last_result[1] and "Trees:" in s.last_result[1]  # (both said, in one line)
    finally:
        SESSION.close()


def test_a_plus_beside_each_pulldown_at_the_top_and_a_new_iteration_is_based_on_the_base(tmp_path):
    """Fen 261223: "At the top most menu, on the right of design states / iterations, can you add little plus mark
    to add a new iteration right from there? Same for phases"; "By default when you make a new iteration, base
    should always be default that its based on, not the selected iteration"."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ops, ui
    from ridge_blender.ridge_core import phases, states
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        log = []
        ui.RIDGE_PT_bar.draw(SimpleNamespace(layout=_Layout(log), bl_label="", bl_order=0), bpy.context)
        drawn = [x[1] for x in log if x[0] == "operator"]
        at = drawn.index("ridge.new_phase")  # (beside the phase's pulldown, then the iteration's beside its own)
        assert drawn[at : at + 2] == ["ridge.new_phase", "ridge.new_state"]
        base = phases.base_of(s.project, s.phase_id())
        it = states.create_state(s.project, "Iteration 1", parent=base)
        s.set_state(it)
        op = SimpleNamespace(name="", parent="")
        wm = SimpleNamespace(invoke_props_dialog=lambda o: {"RUNNING_MODAL"})
        invoke = getattr(ops.RIDGE_OT_new_state.invoke, "__wrapped__", ops.RIDGE_OT_new_state.invoke)
        invoke(op, SimpleNamespace(window_manager=wm), None)
        assert op.parent == base and s.sid == it  # (the Base, though an iteration is shown)
    finally:
        SESSION.close()


def test_no_picture_of_ridges_is_left_for_blender_to_ask_about(tmp_path):
    """Fen 261223: Blender's own "Images are not automatically saved with the file. Save 1 modified image(s)" at
    saving, after an assembly had been picked in Lib: its cross-section's picture, written in memory and left
    "modified"."""
    from ridge_blender import list_ops, lists
    from ridge_blender.ridge_core import assemblies
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    try:
        t = assemblies.create(
            SESSION.project, assemblies.HARDSCAPE, "Generic 8 in", [("Concrete", 4.0), ("Gravel base", 4.0)]
        )
        lists.sync_list("assemblies")
        lists.select("assemblies", t.GlobalId)
        img = list_ops.assembly_section_image()
        assert img is not None and not img.is_dirty
        assert [i.name for i in bpy.data.images if i.is_dirty] == []
    finally:
        SESSION.close()


def test_a_copy_of_a_buildings_part_is_a_part_of_its_own(tmp_path):
    """Fen 261223: "When in a structure that has an object in that structure… if I want to duplicate that object
    and do so by copying that object and pasting, then adding to the structure, it gets confused, I think the two
    might conflict in Ridge because of some ID and then one gets deleted haphazardly"."""
    import numpy as np
    from mathutils import Matrix

    from ridge_blender import lists, scan_view
    from ridge_blender.ridge_core import fromscan, structures
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        p = s.project
        b = structures.new_building(p, "Decks")
        v = np.array(
            [[0, 0, 1], [8, 0, 1], [8, 6, 1], [0, 6, 1], [0, 0, 1.5], [8, 0, 1.5], [8, 6, 1.5], [0, 6, 1.5]], float
        )
        f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
        first = structures.make_part(p, b, "SLAB", "Deck", v, f)
        s.ifc_dirty = True
        s.build_view()
        lists.sync_list("buildings")
        lists.select("buildings", b.GlobalId)
        (orig,) = [o for o in bpy.data.objects if o.get(scan_view.BUILDING) == b.GlobalId]
        assert not scan_view.is_copy(orig) and not s.pending_edits()
        # copied and pasted, then moved 14 north: everything Ridge wrote on the original is on the copy too
        copy = orig.copy()
        copy.data = orig.data.copy()
        for col in orig.users_collection:
            col.objects.link(copy)
        copy.matrix_world = Matrix.Translation((0.0, 14.0 * s.scale, 0.0)) @ copy.matrix_world
        assert copy["ridge_guid"] == orig["ridge_guid"] and scan_view.is_copy(copy) and not scan_view.is_copy(orig)
        assert s.pending_edits().get("buildings moved") == 1  # (said as a change waiting, not the original moved)
        # added to the structure: a part of its own; the original is where it was, and is still itself
        for o in bpy.context.selected_objects:
            o.select_set(False)
        copy.select_set(True)
        assert bpy.ops.ridge.structure_add(what="SLAB") == {"FINISHED"}
        parts = fromscan.shapes(p, b)
        assert len(parts) == 2 and first.GlobalId in {q["guid"] for q in parts}
        ys = sorted(round(float(np.asarray(q["verts"])[:, 1].min()), 2) for q in parts)
        assert ys == [0.0, 14.0]
        assert len([o for o in bpy.data.objects if o.get(scan_view.BUILDING) == b.GlobalId]) == 2
        assert not scan_view.copies() and not s.pending_edits()
        # a copy left as it is: a part of its own at Refresh
        orig = next(o for o in bpy.data.objects if o.get("ridge_guid") == first.GlobalId)
        again = orig.copy()
        again.data = orig.data.copy()
        for col in orig.users_collection:
            col.objects.link(again)
        again.matrix_world = Matrix.Translation((20.0 * s.scale, 0.0, 0.0)) @ again.matrix_world
        # (0.105.51: a redraw before Refresh applies it, as Refresh does: a part of its own, neither removed nor
        # taken for the other)
        s.build_view()
        assert len(fromscan.shapes(p, b)) == 3 and not scan_view.copies() and not s.pending_edits()
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert len(fromscan.shapes(p, b)) == 3 and not scan_view.copies() and not s.pending_edits()
        assert fromscan.footprint(p, b).geom_type == "MultiPolygon" and len(fromscan.footprint(p, b).geoms) == 3
    finally:
        SESSION.close()


def test_what_stands_for_a_lists_item_deleted_by_hand_removes_the_item_at_refresh(tmp_path):
    """Fen 261223: "When you delete a ridge object in the blender or QGIS outliner, should ridge check in and see
    if it should delete the related Ridge objects? If not, the ridge info stays in the panels, but is gone from the
    actual file"; and the building from a scan he deleted in Blender, still in the project, that QGIS's plan cut
    beside the architect's ("two full copies of the building")."""
    import shapely

    from ridge_blender import deleted_view, display, lists, scan_view
    from ridge_blender.ridge_core import fromscan
    from ridge_blender.ridge_core.fromscan_sample import sample
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        oe, on, oz = s.project.origin
        s.scan.set_scan_file(sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5))
        fromscan.set_settings(s.project, within=fromscan.WITHIN_ALL)
        assert bpy.ops.ridge.scan_bring(what="buildings") == {"FINISHED"}
        (b,) = fromscan.scanned(s.project, "building")
        cl = s.clearings.add_clearing(shapely.box(5, 5, 25, 25), "Glade")
        s.build_view()
        body = next(o for o in bpy.data.objects if o.get(scan_view.BUILDING) == b.GlobalId
                    and o.get("ridge_part") == scan_view.JOINED)  # fmt: skip
        outline = next(
            o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING and o.get("ridge_guid") == cl
        )
        assert not s.pending_edits() and deleted_view.deleted(s) == []
        # Ridge taking its own drawing away is not a deletion: the clearing's eye closed, its outline goes
        lists.set_shown("clearing", cl, False)
        assert not [
            o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING and o.get("ridge_guid") == cl
        ]
        deleted_view.note(s)  # (as the end of the eye's operator does)
        assert deleted_view.deleted(s) == [] and not s.pending_edits()
        lists.set_shown("clearing", cl, True)
        s.build_view()
        outline = next(
            o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING and o.get("ridge_guid") == cl
        )
        # deleted by hand (X in the view, Delete in the Outliner): waiting, nothing removed yet
        bpy.data.objects.remove(body, do_unlink=True)
        bpy.data.objects.remove(outline, do_unlink=True)
        assert s.pending_edits().get("deleted in the view") == 2
        assert len(fromscan.scanned(s.project, "building")) == 1 and cl in [
            r.id for r in s.clearings.clearing_items()
        ]
        # Refresh: the building and the clearing are out of the project, and out of their lists
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        # (0.105.55: in a phase after the one it was built in, the building is demolished there, not taken out)
        from ridge_blender.ridge_core import phases as _phases

        if s.phase_id() != _phases.phases(s.project)[0]["id"]:
            assert fromscan.demolished_in(s.project, b) == _phases.phases(s.project)[0]["id"]  # (it stands there)
            assert not [bb for bb, _parts in s.structures.buildings_to_draw() if bb.GlobalId == b.GlobalId]
        else:
            assert fromscan.scanned(s.project, "building") == []
            assert b.GlobalId not in [i.id for i in lists.items("buildings")]
        assert cl not in [r.id for r in s.clearings.clearing_items()]
        assert not s.pending_edits() and deleted_view.deleted(s) == []
    finally:
        SESSION.close()


def test_an_operators_error_is_in_the_diagnostics_and_save_says_how_far_it_is(tmp_path):
    """Fen 261223: "I know our diagnostics dont seem to capture python errors"; "Saving in blender just took
    forever and I force quit". An error an operator does not handle is written whole to Ridge's file (it went to
    Blender's console alone); what was done is written as a trail; Save reports its Refresh's progress."""
    import pytest

    from ridge_blender import undo
    from ridge_blender.ridge_core import log
    from ridge_blender.session import SESSION

    path = tmp_path / "p.ifc"
    shutil.copy(FIXTURE, path)
    SESSION.open_standalone(str(path))
    was = dict(log._file)
    log._file["path"] = tmp_path / "diagnostics.txt"
    try:

        class RIDGE_OT_breaks(bpy.types.Operator):
            bl_idname = "ridge.test_breaks"
            bl_label = "Breaks"

            def execute(self, ctx):
                raise KeyError("an operator's own fault")

        class RIDGE_OT_works(bpy.types.Operator):
            bl_idname = "ridge.test_works"
            bl_label = "Works here"

            def execute(self, ctx):
                return {"FINISHED"}

        undo.watch([RIDGE_OT_breaks, RIDGE_OT_works])
        with pytest.raises(KeyError):
            RIDGE_OT_breaks.execute(None, bpy.context)
        assert RIDGE_OT_works.execute(None, bpy.context) == {"FINISHED"}
        said = []
        assert SESSION.save(progress=lambda pct, text=None: said.append((pct, text))) == "written"
        text = log._file["path"].read_text(encoding="utf-8")
    finally:
        log._file.update(was)
        SESSION.close()
    assert "an operator's own fault" in text and "Traceback" in text
    assert any("an operator's own fault" in e for e in log.errors())
    assert "Did: Works here" in text and "Did: Breaks" not in text
    assert "Started: Save" in text and "Started: Refresh" in text
    assert len(said) > 3 and any(t == "Saving the IFC" for _p, t in said), said
    assert [p for p, _t in said] == sorted(p for p, _t in said), said  # (never backwards)


def test_the_iteration_pulldown_asked_with_no_project_open_has_the_base():
    """Seen in a real window with the real Bonsai (0.105.39): with no project open the pulldown's items raised an
    error in Blender's console at every redraw."""
    from ridge_blender import session as session_mod
    from ridge_blender.session import SESSION

    SESSION.close()
    assert SESSION.project is None
    assert [i[:2] for i in session_mod.state_items(None, bpy.context)] == [("base", "Base")]
