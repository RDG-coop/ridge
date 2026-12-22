"""0.70.0 in Blender."""

import inspect

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_cut_and_fill_by_elevation_has_the_same_checkbox_as_the_others(opened):  # noqa: F811
    """Fen 261215: "in Blender Cut and Fill by Elevation for some reason has a different check box. This should all
    be standardized and object oriented, so please find why this is happening and fix structurally". Its switch was a
    button drawn as a checkbox; now it is a setting like every other analysis's, drawn by the same prop, and Terrain
    Analysis's switch turns it off and back on through the same list as the others."""
    from ridge_blender import switches, ui

    s = opened
    scene = bpy.context.scene
    src = inspect.getsource(ui)
    assert 'operator("ridge.analyses_on"' not in src
    assert 'prop(scene, "ridge_analyses_on", text="")' in src
    assert switches.ANALYSIS_PROPS["analyses"] == "ridge_analyses_on"
    scene.ridge_analyses_on = True
    assert s.analyses.analyses_on
    scene.ridge_show_grading = False  # Terrain Analysis off
    assert not scene.ridge_analyses_on and not s.analyses.analyses_on
    scene.ridge_show_grading = True
    assert scene.ridge_analyses_on and s.analyses.analyses_on
    assert (
        bpy.ops.ridge.analyses_on() == {"FINISHED"} and not s.analyses.analyses_on
    )  # (its shortcut turns the setting)


def test_rail_preview_station_labels_and_limit_of_grading_start_off_and_are_kept(opened):  # noqa: F811
    """Fen 261215: "the limit of grading overlay seems to come on automatically, prefer it to default to off, or what
    it was last saved as. As for rail preview and station labels"."""
    s = opened
    scene = bpy.context.scene
    for p in s.OVERLAYS.values():
        setattr(scene, p, False)
    s.overlays_from_file()
    assert not s.rails.rail_preview_on and not s.station_labels_on and not s.rails.grading_limit_on
    assert bpy.ops.ridge.grading_limit() == {"FINISHED"} and s.rails.grading_limit_on
    assert scene.ridge_overlay_grading_limit  # (kept with the file)
    assert bpy.ops.ridge.station_labels() == {"FINISHED"} and scene.ridge_overlay_station_labels
    assert bpy.ops.ridge.rail_preview(mode="precise") == {"FINISHED"} and scene.ridge_overlay_rail
    s.rails.set_rail_preview("off")
    s.alignments.set_station_labels(False)
    s.rails.set_grading_limit(False)
    s.overlays_from_file()  # (the file opened again)
    assert s.rails.rail_preview_on and s.station_labels_on and s.rails.grading_limit_on
    for p in s.OVERLAYS.values():
        setattr(scene, p, False)
    s.overlays_from_file()


def test_several_of_an_areas_spots_and_break_lines_selected_and_removed_together(opened):  # noqa: F811
    """Fen 261215: "Would be great to have multiple line select in the list of inside area tins, always in lists
    multiselect"."""
    import json

    import numpy as np
    import shapely
    from ridge_blender import lists
    from ridge_blender.ridge_core import areatin, grading

    s = opened
    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    el = grading.add_area(s.project, shapely.box(-20, -20, 20, 20), z, sid=s.sid)
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    guid = el.GlobalId
    for xy in ([0.0, 0.0], [5.0, 5.0], [-5.0, 5.0]):
        assert bpy.ops.ridge.area_inside_draw(area=guid, what="SPOT", above=1.0, points=json.dumps([xy])) == {
            "FINISHED"}  # fmt: skip
    lists.sync()
    assert lists.select("operations", guid)
    lists.sync_list("inside_list")
    rows = [r.ident for r in bpy.context.window_manager.ridge_list_inside_list]
    assert len(rows) == 3 and "inside_list" in lists.MULTI
    assert lists.select("inside_list", rows[0])
    lists.pick_more("inside_list", rows[1])
    assert lists.picked("inside_list") == rows[:2]
    assert bpy.ops.ridge.list_remove(key="inside_list") == {"FINISHED"}
    left = areatin.inputs(s.project, s.project.model.by_guid(guid), s.sid)
    assert [e.GlobalId for e in left] == [rows[2]]


def test_paving_panel_lines_are_drawn_on_its_top(opened):  # noqa: F811
    """Fen 261215: "I am not seeing the seam lines in either QGIS or Blender". Blender drew only the paving's mesh;
    its panel lines are drawn over its top (as QGIS draws them in plan), none with Show panel lines off."""
    import numpy as np
    from ridge_blender.ridge_core import grading, hardscape, profiles

    s = opened
    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    lin = grading.add_linear(s.project, [(-40.0, 0.0, z), (0.0, 0.0, z + 4.0), (40.0, 0.0, z + 4.0)], name="Ramp",
                             ZMode="keep", sid=s.sid, profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(s.project, hardscape.LINEAR, "Ramp paving", follows=grading.tag_of(lin), sid=s.sid)
    s.hardscape.hardscape_pending = True
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    lines = s.panel_lines_world
    assert lines, "no panel lines drawn"
    oh, sc = s.project.origin[2], s.scale
    zs = np.concatenate([ln[:, 2] for ln in lines]) / sc - oh
    assert zs.min() > z - 0.5 and zs.max() < z + 4.5  # (on the ramp's top, not on the ground somewhere)
    s.hardscape.set_hardscape_option(hs.GlobalId, "ShowPanels", False)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert not s.panel_lines_world
