"""A project opened again in the same Blender session (0.35, Fen 261207: "the section cut isnt working again ...
when I turn off the soils, then the section cut seems to cut"; his diagnostics: "While drawing the ground as a
solid: AttributeError: 'NoneType' object has no attribute 'by_type'"). The reader of the surveyed ground was kept
by the DEM and the path, so the second opening read through the first, a project already let go."""

import shutil

import bpy
import numpy as np
import shapely
from test_blender import FIXTURE, addon  # noqa: F401 (the fixture)


def _soils(p):
    from ridge_blender.ridge_core import soils

    soils.add_unit(p, "Paxton fine sandy loam", shapely.box(-400, -400, 400, 400),
                   soils.Column("Paxton fine sandy loam", [soils.Horizon("Ap", 0.0, 0.75, "fine sandy loam"),
                                                           soils.Horizon("Bw", 0.75, 2.5, "sandy loam")], water=2.0))  # fmt: skip


def _ground():
    return [o for o in bpy.data.objects if o.get("ridge_kind") == "ground_solid"]


def test_soils_and_the_cut_work_when_a_project_is_opened_again(tmp_path):
    from ridge_blender import lists, ridge_log, section_solid
    from ridge_blender.ridge_core.sectionviews import SectionLine
    from ridge_blender.session import SESSION

    path = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, path)
    scene = bpy.context.scene
    scene.ridge_terrain_view = "FINISHED"
    scene.ridge_soils_on = True
    scene.ridge_sections_on = True  # (0.56.3: a section cuts only with Section Views on; the view's check says so)
    bpy.ops.ridge.open(filepath=str(path))
    try:
        s = SESSION
        sec = SectionLine.create(s.project, "Section 1", (-60.0, 5.0), (60.0, 5.0))
        s.soils.surveyed_ground().sample(np.array([[0.0, 0.0]]))  # (the reader made, as drawing the soils makes it)
        s.ifc_dirty = True
        bpy.ops.ridge.save()
        # the same file opened again in the same session: as reopening the .blend, or Bonsai reloading it, does
        bpy.ops.ridge.open(filepath=str(path))
        # (what failed: the reader kept from the first opening, whose project was let go; with a DEM beside the
        # file, as Fen's has, reading new ground through it raised and every soil step with it)
        assert s.compare_grid().project is s.project
        _soils(s.project)
        ridge_log.clear()
        bpy.ops.ridge.refresh()
        # (0.50: a slow update is said in the log with its slowest step's name: a time, not a failure)
        # (the lines that only say how long the view's steps took are no fault: "The view took", and from 0.56.3
        # "The view after that Refresh")
        said = [
            str(x) for x in ridge_log.recent() if "The view took" not in str(x) and "The view after" not in str(x)
        ]
        assert not [x for x in said if "by_type" in x or "ground as a solid" in x], said
        assert _ground(), "the ground is drawn after the project is opened again"
        lists.sync()
        lists.select("sections", sec.guid)
        lists.set_option("sections", sec.guid, "cut", True)
        assert section_solid._copies(), "the terrain is cut with soils on"
        said = [x for x in map(str, ridge_log.recent()) if "The view took" not in x and "The view after" not in x]
        assert not [x for x in said if "ground" in x or "cutting" in x]
    finally:
        SESSION.close()


def _state():
    from ridge_blender import section_solid

    ground = _ground()
    return {"ground": bool(ground) and ground[0].visible_get(), "copies": len(section_solid._copies()),
            "faces": len(ground[0].data.polygons) if ground else 0}  # fmt: skip


def test_fens_sequence_cut_soils_terrain_refresh_and_a_failure_said(tmp_path, monkeypatch):
    """0.35 (Fen 261207): his steps, one after another, the cut and the ground checked after each: cut with soils
    on, soils off and on, terrain off and on, Refresh; and a step that fails is said in the panel, the rest drawn."""
    from ridge_blender import ground_view, lists, stage
    from ridge_blender.ridge_core.sectionviews import SectionLine
    from ridge_blender.session import SESSION

    path = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, path)
    scene = bpy.context.scene
    scene.ridge_terrain_view, scene.ridge_soils_on, scene.ridge_terrain_on = "FINISHED", True, True
    scene.ridge_sections_on = (
        True  # (Section Views starts off, 0.38: this test stood on an earlier one leaving it on)
    )
    bpy.ops.ridge.open(filepath=str(path))
    try:
        s = SESSION
        _soils(s.project)
        sec = SectionLine.create(s.project, "Section 1", (-60.0, 5.0), (60.0, 5.0))
        bpy.ops.ridge.refresh()
        whole = _state()
        assert whole["ground"] and whole["copies"] == 0
        lists.sync()
        lists.select("sections", sec.guid)
        lists.set_option("sections", sec.guid, "cut", True)
        cut = _state()
        assert cut["ground"] and cut["copies"] > 0 and cut["faces"] < whole["faces"]  # (the ground cut with it)
        scene.ridge_soils_on = False
        off = _state()
        assert off["ground"] and off["copies"] == cut["copies"] and not s.soils.soil_ground()
        scene.ridge_soils_on = True
        assert _state() == cut
        scene.ridge_terrain_on = False  # ("when I turn off the terrain the bottom of the terrain still shows")
        assert not _state()["ground"]
        scene.ridge_terrain_on = True
        assert _state() == cut
        bpy.ops.ridge.refresh()
        assert _state() == cut
        assert scene[stage.CUTTING] == sec.guid  # (kept with the .blend: cutting again when it is opened)

        # Hardscape's own switch: a section's cut copies of it go with it, and come back
        from ridge_blender import section_solid, switches

        hard = [o for o in section_solid._copies() if o.get(switches.SOURCE_KIND) == "hardscape"]
        if hard:
            scene.ridge_show_hardscape = False
            assert all(o.hide_viewport for o in hard)
            scene.ridge_show_hardscape = True
            hard = [o for o in section_solid._copies() if o.get(switches.SOURCE_KIND) == "hardscape"]
            assert hard and not any(o.hide_viewport for o in hard)

        # a step that fails: said in the panel's status line; the cut stays, the steps after it run
        def broken(session):
            raise RuntimeError("made to fail")

        monkeypatch.setattr(ground_view, "_show", broken)
        scene.ridge_soils_on = False
        level, said, _when = s.last_result
        assert level == "WARNING" and "the ground as a solid" in said and "made to fail" in said
        assert _state()["copies"] == cut["copies"]
        monkeypatch.undo()
        scene.ridge_soils_on = True
        assert _state() == cut and not s.stage_problems

        # opened again in the same session: the section that was cutting cuts again, with the ground
        s.ifc_dirty = True
        bpy.ops.ridge.save()
        lists.remember_selection()  # (as saving the .blend does)
        assert sec.guid in scene[lists.SELECTED]
        bpy.ops.ridge.open(filepath=str(path))
        assert lists.current("sections") == sec.guid  # (the row that was picked, picked again)
        again = _state()
        assert again["ground"] and again["copies"] == cut["copies"] and s.sections.section_cutting == sec.guid
    finally:
        SESSION.close()


def test_a_blend_file_finds_its_project_beside_it_on_another_computer(tmp_path):
    """0.56.3 (the review of 0.56, F6). A .blend remembers its IFC by its whole path. Site A' .blend, opened
    on another computer, said "Project file not found: /Users/…/site-a.ifc" with the IFC lying
    beside it: on a shared drive every colleague's path to the same folder is different. The IFC of that name
    beside the .blend is opened, and where it was last is said."""
    from ridge_blender.session import SESSION

    first, second = tmp_path / "on one computer", tmp_path / "on another"
    first.mkdir()
    shutil.copyfile(FIXTURE, first / "site.ifc")
    bpy.ops.ridge.open(filepath=str(first / "site.ifc"))
    bpy.ops.wm.save_as_mainfile(filepath=str(first / "site.blend"))
    SESSION.close()
    shutil.move(str(first), str(second))
    bpy.ops.wm.open_mainfile(filepath=str(second / "site.blend"))
    try:
        assert not (first / "site.ifc").exists()
        assert str(bpy.context.scene.get("ridge_path")).startswith(str(first))  # (what the .blend remembers)
        assert bpy.ops.ridge.reconnect() == {"FINISHED"}
        assert SESSION.project is not None and str(SESSION.project.path) == str(second / "site.ifc")
        assert "from this Blender file's folder" in SESSION.last_result[1]
    finally:
        SESSION.close()
