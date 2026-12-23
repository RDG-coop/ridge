"""The ground stage (0.35): the terrain's cut, the ground as a solid, the soils' lines and colors, the lines cut to
the section, drawn by ONE routine, in ONE order, from the settings as they are now.

Fen 261207: "The section cut and soils are still very shakey, they work in one release and are broken in the
next ... really try to fix is so they're robust and reliable." Until 0.34 each of these was redrawn from a dozen
places (every checkbox, every list, Refresh, a moved section line), each calling its own choice of the others in
its own order, each keeping its own note of what it last drew and guessing the rest from what lay in the scene; a
setting such as Soils on was kept twice (the scene's checkbox, the session's copy) and the two could differ; and a
step that failed said so only in the log, leaving a half-drawn view.

Now:
* ``update(session)`` is the only way any of it is drawn. Every switch, list, Refresh and move calls it; the old
  names (soil_view.show, section_view.apply_cut, section_view._soil_wall, ground_view.show) are this.
* The settings are read in one place (``settings``), from the scene, every time; the session's copies are
  written from them there and nowhere else.
* The order is fixed: the cuts' colors (0.37: before the cut, which copies the terrain as it looks), the cut,
  the soils' lines, every line cut to the section, the ground,
  what Show terrain hides, the scale bar. The ground is drawn after the cut, always, so its edge is the cut's.
* A step that can't be done is said in the panel's status line (and the log), and the steps after it still run.
* ``reset()`` lets go of everything any of them remembered: called whenever the project is closed, opened or let
  go, so nothing of one project (or one opening of it) is ever read by the next.
* While the view is being built (build_view) nothing is drawn here; build_view calls it once, at its end.
"""

from __future__ import annotations

import time

import bpy

from . import ridge_log

CUTTING = "ridge_section_cutting"  # on the scene: the section cutting the view (kept with the .blend)
EXACT = "ridge_section_exact"
CAMERA = "ridge_section_camera"
_BUSY = [False]
_AGAIN = [False]


def reset(remove: bool = True) -> None:
    """Everything remembered about what was drawn, let go (the module text). remove=False after Blender's Undo:
    nothing is taken out of Blender then, only forgotten (display.forget_kept_meshes)."""
    from . import ground_view, section_solid, section_view, soil_view

    ground_view._LAST.clear()
    ground_view._BVH.clear()
    ground_view._LOW.clear()
    ground_view._FOOT.clear()
    ground_view._SOLIDS.clear()
    ground_view.SKIRTS_MOVED.clear()
    from . import display

    display.forget_kept_meshes(remove)
    soil_view._SAMPLERS.clear()
    section_solid._READ.clear()
    section_solid.LAST.clear()
    section_solid.LAST.update(seconds=0.0, copies=0, key=None)
    section_view.forget()
    from . import linestyle

    linestyle.forget()


def settings(session) -> None:
    """The settings as the scene has them, written to the session (the one place they are read)."""
    scene = bpy.context.scene
    session.soils.soils_on = bool(getattr(scene, "ridge_soils_on", True))
    session.soils.soil_crossings = bool(getattr(scene, "ridge_soil_crossings", False))
    session.soils.soil_colour_cuts = bool(getattr(scene, "ridge_soil_colour_cuts", False))
    session.soils.soil_lines = bool(getattr(scene, "ridge_soil_lines", False))
    session.soils.soil_labels = bool(getattr(scene, "ridge_soil_labels", False))
    session.terrain_on = bool(getattr(scene, "ridge_terrain_on", True))
    restore(session)
    if not bool(getattr(scene, "ridge_sections_on", True)):
        return
    # (what the section tools are doing is kept with the .blend, so it is there when the file is opened again)
    sec = session.sections
    for key, value in ((CUTTING, sec.section_cutting or ""), (EXACT, bool(sec.section_exact)),
                       (CAMERA, sec.section_camera or "")):  # fmt: skip
        if scene.get(key) != value:
            scene[key] = value


def restore(session) -> None:
    """Once for each opening of a project: the section that was cutting when the .blend was saved cuts again
    (Fen 261207: "Id really like to make sure ALL visibility settings get saved with the file")."""
    if getattr(session, "_stage_restored", None) is session.project:
        return
    session._stage_restored = session.project
    scene = bpy.context.scene
    from . import section_view

    if EXACT in scene:
        session.sections.section_exact = bool(scene[EXACT])
    guid = scene.get(CUTTING) or ""
    if not bool(getattr(scene, "ridge_sections_on", True)):
        return  # (Section Views is off: nothing cuts until it is on again)
    if guid and not session.sections.section_cutting and section_view.object_of(guid) is not None:
        session.sections.section_cutting = guid


def busy() -> bool:
    """Whether the stage is drawing right now."""
    return bool(_BUSY[0])


_LATER = [False]  # a pass asked for just after an Undo, waiting


def _later(session) -> None:
    """One pass a moment after an Undo has settled (a window's Blender only: in a script it is the caller's)."""
    if _LATER[0] or bpy.app.background:
        return
    _LATER[0] = True

    def go():
        from . import undo

        if undo.just_now():
            return 0.25  # (still settling: wait on)
        _LATER[0] = False
        try:
            update(session)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the view after Undo")
        return None

    bpy.app.timers.register(go, first_interval=0.5)


def redrawn(session) -> None:
    """Something the cut cuts was drawn again on its own (the snow at a new season, the water, a planting area's
    ground): cut again now (0.97.0, Fen 261219: "Snow doesn't melt when I slide to the summer"; "its also still not
    being cut by sections ... when the slider makes it isnt"). The cut's copy of the old drawing stayed on screen,
    the new drawing uncut beneath it, switched on."""
    from . import section_solid

    if session.project is not None and section_solid.cutting(session):
        # (a new drawing can have the old one's name, size, even its freed mesh's address: cut again, whatever the
        # cut remembers of what it cut last)
        section_solid.LAST["key"] = None
        update(session)


def update(session, force: bool = False) -> list:
    """Draw the ground stage as the settings are now. Returns what couldn't be drawn ([] when all of it was)."""
    if session.project is None:
        return []
    if getattr(session, "building_view", False) and not force:
        return []  # (build_view draws it once, at its end)
    from . import undo

    if undo.just_now() and not force:
        # 0.58.0 (Fen 261213, a crash report: Blender died working out what to draw, on a mesh whose list of materials
        # was empty, in the second after an Undo; the diagnostics show this routine had just redrawn): Blender is
        # putting the scene back, and nothing is drawn while it does. Whatever asked (a timer queued before the
        # Undo, the scene-changed call) is drawn a moment later, once, from the scene as Undo left it
        _later(session)
        return []
    if _BUSY[0]:
        _AGAIN[0] = True  # (asked for from inside itself: once more when this pass is done)
        return []
    _BUSY[0] = True
    problems = []
    try:
        for _ in range(3):
            _AGAIN[0] = False
            problems = _pass(session)
            if not _AGAIN[0]:
                break
    finally:
        _BUSY[0] = False
    session.stage_problems = problems
    total = sum(s for _w, s in TIMES)
    if total > SLOW_S and TIMES:
        what, most = max(TIMES, key=lambda t: t[1])
        ridge_log.note(f"The view took {total:.1f} s to bring up to date, {most:.1f} s of it {what}")
    if problems:
        said = "Couldn't draw " + "; ".join(problems) + ". The rest is drawn; what went wrong is in Copy diagnostics"
        session.last_result = ("WARNING", said, time.time())
    _check(session)
    from . import deleted_view

    deleted_view.note(session)  # (0.105.39: the stage's own drawings, as they are now)
    return problems


def _check(session) -> None:
    """The view checked after every update of it (0.56.3, Fen 261213: "would it make sense to keep this data on a
    rolling basis in the diagnostic files?"): what Check the view looks for in the scene (`selfcheck.problems`, a
    tenth of a second on Site A), written to the rolling diagnostics when it finds something, with the
    switches as they were, and once more when it is right again. Not while Check the view itself runs (it says
    its own), nor while a section's line is being moved (many updates a second)."""
    from . import section_view, selfcheck

    if getattr(session, "checking_view", False) or section_view._MOVE.get("draft"):
        return
    try:
        found = tuple(selfcheck.problems(session))
    except Exception as e:  # never in the way of the view
        ridge_log.caught(e, "checking the view after it was brought up to date")
        return
    if found == getattr(session, "view_check_found", ()):
        return
    session.view_check_found = found
    if found:
        ridge_log.note("The view is not as its switches say: " + " | ".join(found)
                       + f" [{selfcheck.switches_said(session)}]", "WARNING")  # fmt: skip
    else:
        ridge_log.note("The view is as its switches say again")


TIMES: list = []  # the last pass: [(step, seconds)] (0.50: in Copy diagnostics, so "slow" comes with where)
SLOW_S = 0.5  # a pass slower than this is said in the log, with its slowest step


def times_said() -> str:
    """The last pass's steps, slowest first, as one line (those that took a hundredth of a second or more)."""
    took = sorted(TIMES, key=lambda t: -t[1])
    return "; ".join(f"{what} {s:.2f}" for what, s in took if s >= 0.01) or "nothing took time"


def _pass(session) -> list:
    from . import ground_view, linestyle, section_solid, section_view, soil_view, switches, work_area

    problems = []
    TIMES.clear()

    def step(what, fn):
        t0 = time.perf_counter()
        try:
            fn()
        except Exception as e:  # never silently, never in the way of the steps after it
            ridge_log.caught(e, f"drawing {what}")
            problems.append(f"{what} ({type(e).__name__}: {e})"[:160])
        TIMES.append((what, time.perf_counter() - t0))

    step("the settings", lambda: settings(session))
    # 0.43: the work area before the cut (the exact cut copies the terrain as it looks)
    step("the work area", lambda: work_area.apply(session))
    # the colors first (0.37): the cut copies what it cuts as it looks, so the terrain is colored before it
    step("the cuts colored by horizon", lambda: soil_view._colours(session))
    step("the section's cut", lambda: section_view._apply_cut(session))
    if section_solid.LAST.get("error"):
        problems.append(f"the section's cut ({section_solid.LAST['error']})"[:160])
    step("the sections' own switches", switches.apply)  # (what the cut made or put back, shown as they say)
    step("the soils' outlines and crossing lines", lambda: soil_view._lines(session))
    step("the lines cut to the section", lambda: linestyle.reclip_all(session))
    step("the rail preview cut to the section", lambda: _rail_preview_cut(session))  # (0.69.0)
    ground_view.SKIRTS_MOVED.clear()
    step("the ground as a solid", lambda: ground_view._draw(session))
    # 0.58.0 (Fen 261213, "the underside of the soil is jagged", a new section near the edge of the project area): the
    # ground, drawn after the cut, raises the terrain's seam skirts to its own underside; a mesh the cut has a copy of
    # is cut again, or its copy keeps the skirt as it hung (on his file 6 ft under the ground, at the seam)
    moved = set(ground_view.SKIRTS_MOVED) & set(section_solid.LAST.get("copied") or ())
    ground_view.SKIRTS_MOVED.clear()
    if moved:
        section_solid.LAST["key"] = None
        step("the section's cut, the terrain's skirts raised", lambda: section_view._apply_cut(session))
        step("the sections' own switches", switches.apply)
    step("what Show terrain hides", lambda: shown(session))
    step("the section's scale bar", lambda: section_view.bar(session))
    return problems


def _rail_preview_cut(session) -> None:
    """The rail preview (and the limit of grading in it) drawn again when the section it is cut to changed."""
    import bpy

    from . import linestyle

    if not any(o.get("ridge_kind") == "rail_preview" for o in bpy.data.objects):
        return
    key = linestyle._blocks_key(linestyle.section_blocks(session))
    if key != getattr(session, "_rail_cut_key", None):
        session.build_rail_preview(
            edited=getattr(getattr(session, "alignments", None), "pending_lines", None) or {}, stations=False
        )


TERRAIN_OFF = "ridge_terrain_off"  # on an object Show terrain switched off


def shown(session) -> None:
    """Show terrain off: the ground under it, its water table, the cut's copies of the terrain and its outline go
    with it (0.35, Fen 261207: "when I turn off the terrain the bottom of the terrain still shows")."""
    from . import ground_view, section_solid

    on = bool(getattr(session, "terrain_on", True))
    for o in bpy.data.objects:
        kind = str(o.get("ridge_kind") or "")
        # (the cut's copies of the terrain lie in the terrain's own collections, and go with them)
        if kind not in (ground_view.GROUND, ground_view.WATER, section_solid.OUTLINE):
            continue
        if not on and not o.hide_viewport:
            o.hide_viewport = o.hide_render = True
            o[TERRAIN_OFF] = True
        elif on and o.get(TERRAIN_OFF):
            o.hide_viewport = o.hide_render = False
            del o[TERRAIN_OFF]
