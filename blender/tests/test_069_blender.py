"""0.69.0 in Blender."""

import bpy
import numpy as np
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_rail_preview_is_cut_by_the_section_like_the_lines(opened):  # noqa: F811
    """0.69.0 (Fen 261215: "the various rail preview and extent of cut overlays are not cut by section cuts. Ideally
    they would be cut like the rest of the linework to only show what appears inside the section area")."""
    from ridge_blender import lists, section_view
    from ridge_blender.ridge_core import grading
    from ridge_blender.ridge_core.sectionviews import SectionLine

    s = opened
    sc = s.scale
    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    grading.add_area(s.project, shapely.box(-30, -30, 30, 30), z + 3.0, sid=s.sid)
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    s.rails.set_rail_preview(mode="precise")
    s.rails.set_rail_preview_scope("all")
    s.build_rail_preview()

    def ys():
        out = []
        for o in bpy.data.objects:
            if o.get("ridge_kind") == "rail_preview" and o.type == "CURVE":
                for sp in o.data.splines:
                    co = np.empty(len(sp.points) * 4)
                    sp.points.foreach_get("co", co)
                    out.append(co.reshape(-1, 4)[:, 1] / sc)
        return np.concatenate(out) if out else np.zeros(0)

    whole = ys()
    assert len(whole) and whole.min() < -20.0  # (the Area's rails all round it)
    bpy.context.scene.cursor.location = (0.0, 0.0, 0.0)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=200.0) == {"FINISHED"}
    guid = lists.current("sections")
    assert s.sections.section_cutting == guid
    sec = SectionLine.get(s.project, guid)
    depth = float(sec.params["depth"])
    cut = ys()
    assert len(cut) and cut.min() > -0.5 and cut.max() < depth + 0.5  # (only what lies in the section's band)
    section_view.cut(s, "")
    s.build_rail_preview()
    assert ys().min() < -20.0  # (whole again with no section cutting)
