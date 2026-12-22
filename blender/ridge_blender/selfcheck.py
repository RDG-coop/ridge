"""The view's self-check (0.50; the review of 0.48). Advanced, Testing, "Check the view".

What the tests cannot see is Ridge in a real Blender window: the viewport's own engine, events arriving while Ridge
draws, Undo. This runs in that window. It changes the display switches at random (the section's cut, the work area,
Soils, cut and fill, the cuts colored by horizon, Show terrain, the earth's depth), and after every change checks
that the scene is what the switches say: nothing left cut when nothing cuts, nothing left hidden, one ground, the
colored cuts there or gone, no material missing, no step of the drawing failed. Then it puts every switch back as
it was. What it finds is said in the status line, kept in the log and copied to the clipboard, with the step that
did it, so a fault seen once can be made to happen again (the same seed gives the same steps)."""

from __future__ import annotations

import random
import time

import bpy


def problems(session) -> list:
    """What is wrong in the scene for the switches as they are ([]: nothing)."""
    from . import ground_view, section_solid, section_view, soil_view, work_area

    scene = bpy.context.scene
    bad = []
    objs = list(bpy.data.objects)

    def kind(o):
        return str(o.get("ridge_kind") or "")

    sections_on = bool(getattr(scene, "ridge_sections_on", True))
    cutting = bool(session.sections.section_cutting) and sections_on
    area = section_solid.work_area_on(session) or section_solid.plan_on(session)  # (0.72.0: a plan cuts as a solid)
    exact = bool(getattr(getattr(session, "sections", None), "section_exact", False))
    solid_cut = area or (cutting and exact)
    ghosts = [o for o in objs if kind(o) == section_solid.GHOST]  # (0.74.0: what a plan took away, faintly)
    if ghosts and section_solid._ghost_setting(session) is None:
        bad.append(f"{len(ghosts)} faint copies over a plan left with no plan showing the rest")
    copies = [o for o in objs if kind(o).startswith("section_cut_copy")]
    offs = [o for o in objs if o.get(section_solid.OFF)]
    drafts = [o for o in objs if o.type == "MESH" and o.modifiers.get(section_view.CUT) is not None]
    if not solid_cut and copies:
        bad.append(f"{len(copies)} cut copies left with nothing cutting")
    if not solid_cut and offs:
        bad.append(f"{len(offs)} objects still switched off by a cut that is off ({offs[0].name} ...)")
    terrain_on = bool(getattr(scene, "ridge_terrain_on", True))
    if solid_cut and terrain_on and not copies and not offs:  # (Show terrain off: there may be nothing to cut)
        # 0.52: nor is there with a work area that holds all of the terrain and no section cutting (a false alarm)
        if not (area and not (cutting and exact) and _holds_everything(session)):
            bad.append("a cut is on but nothing is cut")
    if (not cutting or exact or area) and drafts:
        bad.append(f"{len(drafts)} draft-cut modifiers left")
    if cutting and not exact and not area and not drafts:
        bad.append("the draft cut is on but no object has it")
    if not area:
        if [o for o in objs if hasattr(o, "modifiers") and o.modifiers.get(work_area.GROUP) is not None]:
            bad.append("work-area modifiers left with the work area off")
        if [o for o in objs if o.get(work_area.OFF)]:
            bad.append("objects still hidden by the work area, which is off")

    tk = ground_view.terrain_kind()  # (0.72.0: the starting terrain when nothing is graded)
    terrain = [o for o in objs if kind(o) == tk and o.type == "MESH"]
    # (0.72.0: the terrain's copies only: a building's cut parts have no materials of their own, Fen's log 261215)
    tcopies = [c for c in copies if c.type == "MESH" and str(c.get("ridge_section_kind") or "").startswith("terrain")]
    for o in terrain + tcopies:
        if not len(o.data.materials) or any(m is None for m in o.data.materials):
            bad.append(f"{o.name}: an empty material slot")
    finished = getattr(scene, "ridge_terrain_view", "FINISHED") == "FINISHED"
    # (0.56.1: the cut's copies OF THE TERRAIN. Any copy counted, so a hardscape's stood in for a terrain that was
    # not there: "nothing wrong" on Site A with no terrain on screen)
    terrain_copies = [c for c in copies if str(c.get("ridge_section_kind") or "").startswith("terrain")]
    if terrain and terrain_on and finished:
        if not [o for o in terrain + terrain_copies if not o.hide_viewport and not o.hide_get()]:
            bad.append("Show terrain is on but no terrain is to be seen")
    gone = section_solid.missing()
    if solid_cut and gone:
        bad.append(f"{len(gone)} thing(s) the cut switched off {'has' if len(gone) == 1 else 'have'} no cut copy "
                   f"({gone[0]} ...)")  # fmt: skip
    grounds = [o for o in objs if kind(o) == ground_view.GROUND]
    if len(grounds) > 1:
        bad.append(f"{len(grounds)} grounds")
    wants_ground = bool(getattr(scene, "ridge_soils_on", True)) or float(getattr(scene, "ridge_earth_depth", 0)) > 0
    if terrain and terrain_on and finished and wants_ground and not grounds:
        bad.append("no ground under the terrain")
    if grounds and not terrain_on and not grounds[0].hide_viewport:
        bad.append("Show terrain is off but the ground is shown")
    bad += _ground_open(grounds)
    if solid_cut and terrain_on and finished and grounds and not grounds[0].hide_viewport:
        gap = cut_edge_gap(session)
        if gap is not None and gap["over"]:
            bad.append(f"the terrain's cut edge is off the ground: {gap['over']} of {gap['points']} points by more "
                       f"than {gap['tolerance']:.2f}, the worst {gap['worst']:.2f} (at {gap['at'][0]:.0f}, "
                       f"{gap['at'][1]:.0f})")  # fmt: skip
    # (0.58.0: nor is a section drawn wholly off the terrain: it cuts nothing, as it should)
    misses = cutting and exact and not area and not terrain_copies and _section_misses(session, terrain)
    if (misses or area and _misses_everything(session)) and terrain and terrain_on and finished:
        bad = [
            b
            for b in bad
            if b not in ("Show terrain is on but no terrain is to be seen", "no ground under the terrain")
        ]  # fmt: skip  (said in the panel: no fault)
    colored = [o for o in objs if kind(o) == soil_view.CUT_COLOUR]
    if not soil_view._cut_colours_wanted(session) and colored:
        bad.append("the cuts colored by horizon are drawn with their switch off")
    if len(colored) > 1:
        bad.append(f"{len(colored)} meshes of colored cuts")
    for o in terrain:
        if any(m is not None and m.name.startswith(soil_view.OLD_MATERIAL) for m in o.data.materials):
            bad.append(f"{o.name}: the soil material of before 0.50")
    if getattr(session, "stage_problems", None):
        bad.append("drawing failed: " + "; ".join(session.stage_problems))
    return bad


def _ground_open(grounds) -> list:
    """0.52 (Fen 261212, "bullet proof"): the ground's solid as it was last made is closed: no edge open between
    walls and underside, no slit where two wall steps meet (the core's own checks, which the tests use). On Site
    A it was open along a work area's or a section's cut wherever the edge went from cut to fill."""
    from . import ground_view
    from .ridge_core import ground_solid

    if not grounds or not ground_view._SOLIDS:
        return []
    solid = list(ground_view._SOLIDS.values())[-1]
    if solid is None or not len(solid.faces):
        return []
    # (0.105.18: the same solid checked once: it is checked after every update of the view, and was the largest
    # single part of a redraw that changed nothing on Site E, a third of a second)
    made_of = (len(solid.faces), len(solid.verts))  # (the same solid as it was checked: one changed is checked again)
    done = getattr(solid, "ridge_checked", None)
    if done is not None and done[0] == made_of:
        return list(done[1])
    out = []
    n = ground_solid.edges_open(solid, tol=1e-4)
    if n:
        out.append(f"the ground is open: {n} edges that only one face has")
    n = ground_solid.upright_gaps(solid, tol=1e-4)
    if n:
        out.append(f"the ground is open: {n} slits between wall steps")
    try:
        solid.ridge_checked = (made_of, tuple(out))
    except AttributeError:  # (a solid that takes no note: checked each time, as before)
        pass
    return out


GAP_FT = 0.25  # the terrain's cut edge further than this from the ground's solid is said (Site A: 0.08)
GAP_POINTS = 1500  # at most this many points of the edge are measured (evenly taken)


def cut_edge_gap(session):
    """How well the terrain as drawn sits on the ground as drawn, along a cut: {"points", "worst", "over",
    "tolerance", "at"} in the project's units, or None when there is nothing to measure.

    0.56.1 (the review of 0.56; Fen 261213: the thick terrain "unstable with sections, work areas"). The ground's
    other checks (`_ground_open`) look at the solid as the core last made it; nothing looked at the terrain it
    sits under. This takes the free edges of the terrain that is on screen (the cut's copies and any terrain
    left whole) lying on the outline of the ground shown (so not the holes cut under paving), and measures from
    each point, and each edge's middle, to the nearest face of the ground's mesh in Blender."""
    import numpy as np
    import shapely
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    from . import ground_view, section_solid

    grounds = [o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND and o.type == "MESH"]
    tk = ground_view.terrain_kind()
    shown = [o for o in bpy.data.objects if o.type == "MESH" and not o.hide_viewport and len(o.data.polygons)
             and (str(o.get("ridge_kind") or "").startswith(tk)
                  or (o.get("ridge_kind") == section_solid.COPY
                      and str(o.get("ridge_section_kind") or "").startswith(tk)))]  # fmt: skip
    if not grounds or not len(grounds[0].data.polygons) or not shown:
        return None
    region = ground_view.region(session)
    if region is None or region.is_empty:
        return None
    sc = float(session.scale)
    ft = 0.3048 / session.project.length_unit.metres

    def world(o):
        co = np.empty(len(o.data.vertices) * 3, np.float32)
        o.data.vertices.foreach_get("co", co)
        m = np.array(o.matrix_world)
        return co.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3]

    pts, edges, n = [], [], 0
    for o in shown:
        me = o.data
        ev = np.empty(len(me.edges) * 2, np.int32)
        me.edges.foreach_get("vertices", ev)
        le = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("edge_index", le)
        free = ev.reshape(-1, 2)[np.bincount(le, minlength=len(me.edges)) == 1]  # an edge one face has
        pts.append(world(o))
        edges.append(free + n)
        n += len(me.vertices)
    pts, edges = np.vstack(pts), np.vstack(edges)
    if not len(edges):
        return None
    # an edge two meshes share (two tiles meeting) is no free edge: its ends, rounded, come twice
    r = np.round(pts / 2e-3).astype(np.int64)
    ends = np.sort(np.stack([r[edges[:, 0]], r[edges[:, 1]]], axis=1), axis=1).reshape(len(edges), 6)
    _u, inv, count = np.unique(ends, axis=0, return_inverse=True, return_counts=True)
    edges = edges[count[np.ravel(inv)] == 1]
    if not len(edges):
        return None
    at = np.vstack([pts[np.unique(edges)], (pts[edges[:, 0]] + pts[edges[:, 1]]) / 2])
    on = shapely.distance(region.boundary, shapely.points(at[:, :2] / sc)) < 0.1 * ft
    at = at[on]
    if len(at) > GAP_POINTS:
        at = at[np.linspace(0, len(at) - 1, GAP_POINTS).astype(int)]
    if not len(at):
        return None
    g = grounds[0]
    g.data.calc_loop_triangles()
    tris = np.empty(len(g.data.loop_triangles) * 3, np.int32)
    g.data.loop_triangles.foreach_get("vertices", tris)
    tree = BVHTree.FromPolygons(world(g).tolist(), tris.reshape(-1, 3).tolist())
    far = np.array([(tree.find_nearest(Vector(q))[3] or 0.0) for q in at]) / sc
    tol = GAP_FT * ft
    worst = int(np.argmax(far))
    return {"points": len(at), "worst": float(far[worst]), "over": int((far > tol).sum()), "tolerance": tol,
            "at": (float(at[worst][0] / sc), float(at[worst][1] / sc))}  # fmt: skip


def _work_and_ground(session):
    from .ridge_core import workarea

    work, ground = workarea.outline(session.project), session.terrain_extent()
    if work is None or ground is None or ground.is_empty:
        return None, None
    return work, ground


def _holds_everything(session) -> bool:
    work, ground = _work_and_ground(session)
    return work is not None and bool(work.buffer(1e-6).covers(ground))


def _section_misses(session, meshes) -> bool:
    """Whether the cutting section's blocks miss every one of these meshes (by their boxes)."""
    from . import section_solid

    blocks = section_solid.blocks(session, session.sections.section_cutting)
    for o in meshes:
        c = section_solid._corners(o)
        if any(all(section_solid._side(c, pl) != -1 for _k, pl in blk) for blk in blocks):
            return False
    return True


def _misses_everything(session) -> bool:
    work, ground = _work_and_ground(session)
    return work is not None and not work.intersects(ground)


def switches_said(session) -> str:
    """The switches as they are, short (beside a fault found, so it can be set up again by hand)."""
    scene = bpy.context.scene
    on = [k.replace("ridge_", "") for k in KEPT if isinstance(getattr(scene, k, None), bool) and getattr(scene, k)]
    cut = "exact cut" if getattr(getattr(session, "sections", None), "section_exact", False) else "draft cut"
    return ", ".join(
        on + ([cut] if session.sections.section_cutting else []) + [f"earth {scene.ridge_earth_depth:g}"]
    )


def _actions(session) -> dict:
    """The changes it may make: {name: a function}. Only what is there to change (a section, a work area)."""
    from . import section_view, stage

    scene = bpy.context.scene

    def flip(key):
        return lambda: setattr(scene, key, not getattr(scene, key))

    acts = {
        "Cut and fill": flip("ridge_cutfill"),
        "Cuts colored by horizon": flip("ridge_soil_colour_cuts"),
        "Soils": flip("ridge_soils_on"),
        "Soil crossing lines": flip("ridge_soil_crossings"),
        "Soil lines": flip("ridge_soil_lines"),
        "Show terrain": flip("ridge_terrain_on"),
        "Section Views": flip("ridge_sections_on"),
        "Earth depth": lambda: setattr(scene, "ridge_earth_depth", random.choice([0.0, 3.0, 8.0])),
        "nothing (the view brought up to date)": lambda: stage.update(session),
    }
    if session.workareas.work_area_items():
        acts["Work area"] = flip("ridge_work_area_on")
    items = session.sections.section_items()
    if items:
        guid = items[0].id

        def cut():  # (as the panel allows it: only with Section Views on)
            if getattr(scene, "ridge_sections_on", True):
                section_view.cut(session, guid)

        def exact():
            if getattr(scene, "ridge_sections_on", True):
                session.sections.section_exact = not session.sections.section_exact
                section_view.apply_cut(session)

        acts["Cut the view at a section"] = cut
        acts["Exact cut"] = exact
    return acts


KEPT = ("ridge_cutfill", "ridge_soil_colour_cuts", "ridge_soils_on", "ridge_soil_crossings", "ridge_soil_lines",
        "ridge_terrain_on", "ridge_sections_on", "ridge_earth_depth", "ridge_work_area_on")  # fmt: skip


def run(session, steps: int = 40, seed: int | None = None) -> dict:
    """The check (the module text). Returns {"steps", "seed", "seconds", "slowest": (what, s), "found": [text]}."""
    from . import section_view, stage

    scene = bpy.context.scene
    seed = int(time.time()) % 100000 if seed is None else int(seed)
    rng = random.Random(seed)
    was = {k: getattr(scene, k) for k in KEPT if hasattr(scene, k)}
    was_cut, was_exact = session.sections.section_cutting, bool(session.sections.section_exact)
    acts = _actions(session)
    names = sorted(acts)
    found = [f"before anything was changed: {b}" for b in problems(session)]
    session.checking_view = True  # (the stage's own check after each update stays quiet meanwhile)
    slowest = ("", 0.0)
    t_all = time.perf_counter()
    done = 0
    try:
        for n in range(1, int(steps) + 1):
            name = rng.choice(names)
            t0 = time.perf_counter()
            try:
                acts[name]()
            except Exception as e:  # (said, and the check goes on)
                found.append(f"step {n}, {name}: {type(e).__name__}: {e}")
            took = time.perf_counter() - t0
            if took > slowest[1]:
                slowest = (name, took)
            for b in problems(session):
                found.append(f"step {n}, after {name}: {b} [{switches_said(session)}]")
            done = n
            if len(found) > 12:
                break
    finally:
        for k, v in was.items():
            if getattr(scene, k) != v:
                setattr(scene, k, v)
        session.sections.section_exact = was_exact
        if bool(session.sections.section_cutting) != bool(was_cut) or session.sections.section_cutting != was_cut:
            items = session.sections.section_items()
            if was_cut:
                if session.sections.section_cutting != was_cut:
                    section_view.cut(session, was_cut)
            elif session.sections.section_cutting and items:
                section_view.cut(session, session.sections.section_cutting)
        stage.update(session)
        session.checking_view = False
    for b in problems(session):
        found.append(f"after the switches were put back: {b}")
    return {"steps": done, "seed": seed, "seconds": time.perf_counter() - t_all, "slowest": slowest, "found": found}


def said(result) -> str:
    slow = (
        f"; the slowest change was {result['slowest'][0]} ({result['slowest'][1]:.1f} s)"
        if result["slowest"][0]
        else ""
    )
    head = f"View check: {result['steps']} changes in {result['seconds']:.0f} s (seed {result['seed']}){slow}. "
    if not result["found"]:
        return head + "Nothing wrong found; the switches are back as they were."
    return head + f"{len(result['found'])} thing(s) wrong: " + " | ".join(result["found"][:6])
