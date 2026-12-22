"""How fast the plants draw on this computer (0.25, Fen 261204; first as "Time each way of drawing
the plants", 0.21): each style drawn while the view orbits (so the Billboards turn, as they do when
you look round), and the timeline's two sliders stepped, each with the view drawn. Ridge's own
tests have no graphics card: this is what says how a style really performs on yours."""

from __future__ import annotations

import math
import time

import bpy

FRAMES = 24  # drawn per style, the view turned 15 degrees between each (once round)
STEPS = 6  # slider steps timed


def find_view(ctx):
    """(the biggest 3D view's region_3d, its space), or (None, None) without a window."""
    best, space, size = None, None, -1
    for win in getattr(ctx.window_manager, "windows", []):
        for area in win.screen.areas:
            if area.type != "VIEW_3D":
                continue
            r3d = getattr(area.spaces.active, "region_3d", None)
            if r3d is not None and area.width * area.height > size:
                best, space, size = r3d, area.spaces.active, area.width * area.height
    return best, space


def _draw_once():
    bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)


def triangles_shown(objs) -> int:
    """The triangles of the plants now shown (each mesh counted once per plant showing it)."""
    count, total = {}, 0
    for o in objs:
        me = o.data
        if me is None or o.hide_viewport:
            continue
        if me.name not in count:
            count[me.name] = sum(len(p.vertices) - 2 for p in me.polygons)
        total += count[me.name]
    return total


SNOWY = ("COMPLEX", "SIMPLE", "BILLBOARD")  # (0.102.0) the styles measured again with snow on the plants


def measure(session, ctx, view=None, draw=None, frames=FRAMES, steps=STEPS, levels=None) -> dict:
    """{"plants", "rows": [(style, frames a second, triangles)], "sliders": {"years": ms a step,
    "season": ms a step}, "where": what it was measured on}. The plants, the view and the timeline
    are left as they were. view, draw: the 3D view and what draws it once (the tests' own)."""
    from mathutils import Quaternion

    from . import plant_looks
    from .lists import plant_level_items

    scene = ctx.scene
    space = None
    if view is None and not bpy.app.background:
        view, space = find_view(ctx)
    if view is None:
        raise RuntimeError("Measuring needs a 3D view on screen (Blender is running without a window)")
    draw = draw or _draw_once
    was_level, was_rot = scene.ridge_plant_level, view.view_rotation.copy()
    was_tl = (scene.ridge_timeline_on, scene.ridge_timeline, scene.ridge_season)
    step = Quaternion((0.0, 0.0, 1.0), 2 * math.pi / frames)
    rows = []
    objs = session.plant_objects()
    try:
        for level, label, _tip in levels or plant_level_items():
            t_switch = time.perf_counter()
            scene.ridge_plant_level = level
            draw()
            switch = time.perf_counter() - t_switch  # (0.100.0: how long changing to it takes, its first frame drawn)
            draw()  # (the first frames of a style compile its materials: not counted)
            t0 = time.perf_counter()
            for _ in range(frames):
                view.view_rotation = step @ view.view_rotation
                plant_looks.keep_eye()  # (the Billboards turned to the new eye, as the timer does)
                draw()
            took = time.perf_counter() - t0
            rows.append((label, frames / max(took, 1e-9), triangles_shown(objs), switch))
        # 0.102.0 (Fen 261220: "One thing to look at too is performance"): the styles that show the snow, with it
        # (the IFC untouched: plant_looks.SNOW_NOW). Changing to it the first time makes the snowy model and pictures,
        # once a species, kept in the .blend: its seconds say what that took
        for level, label, _tip in levels or plant_level_items():
            if level not in SNOWY:
                continue
            plant_looks.SNOW_NOW[0] = True
            try:
                t_switch = time.perf_counter()
                scene.ridge_plant_level = level
                plant_looks.apply_life(session)
                draw()
                switch = time.perf_counter() - t_switch
                draw()
                t0 = time.perf_counter()
                for _ in range(frames):
                    view.view_rotation = step @ view.view_rotation
                    plant_looks.keep_eye()
                    draw()
                took = time.perf_counter() - t0
                rows.append((f"{label}, with snow", frames / max(took, 1e-9), triangles_shown(objs), switch))
            finally:
                plant_looks.SNOW_NOW[0] = False
                plant_looks.apply_life(session)
        scene.ridge_plant_level = was_level
        sliders = {}
        scene.ridge_timeline_on = True
        draw()
        years = [0.1 + 0.8 * k / (steps - 1) for k in range(steps)]
        days = [20 + int(320 * k / (steps - 1)) for k in range(steps)]
        for key, prop, values in (("years", "ridge_timeline", years), ("season", "ridge_season", days)):
            t0 = time.perf_counter()
            for v in values:
                setattr(scene, prop, v)
                draw()
            sliders[key] = (time.perf_counter() - t0) / steps * 1000
    finally:
        scene.ridge_plant_level = was_level
        view.view_rotation = was_rot
        scene.ridge_timeline, scene.ridge_season, scene.ridge_timeline_on = was_tl[1], was_tl[2], was_tl[0]
    return {"plants": len(objs), "rows": rows, "sliders": sliders, "where": where(space)}


def where(space=None) -> str:
    """What it was measured on: Blender, the graphics card, the view's shading."""
    parts = [f"Blender {bpy.app.version_string}"]
    try:
        import gpu

        parts.append(gpu.platform.renderer_get())
    except Exception:  # (no graphics at all: said as that)
        parts.append("no graphics card found")
    shading = getattr(getattr(space, "shading", None), "type", "")
    if shading:
        parts.append({"SOLID": "Solid view", "MATERIAL": "Material Preview", "RENDERED": "Rendered view",
                      "WIREFRAME": "Wireframe"}.get(shading, shading))  # fmt: skip
    return ", ".join(parts)


def report(result: dict) -> str:
    """The measurement as text: a line a style (slowest first is no help: in the list's order), then
    the sliders; plain enough to paste to someone."""
    lines = [f"Plant display speed: {result['plants']:,} plants ({result['where']})"]
    for label, fps, tris, *more in result["rows"]:
        how = "smooth" if fps >= 30 else ("usable" if fps >= 12 else "slow")
        switch = f", {more[0]:.1f} s to change to" if more else ""
        lines.append(f"  {label}: {fps:.0f} frames a second ({how}), {tris:,} triangles{switch}")
    s = result["sliders"]
    if s:
        lines.append(f"  Timeline slider: {s['years']:.0f} ms a step; Season slider: {s['season']:.0f} ms a step")
    return "\n".join(lines)


def write_csv(result: dict, path) -> None:
    """The measurement as a spreadsheet (0.100.0, Fen 261220: "a button to test the performance of all the different
    plant model types under 'plant show' and throw a spreadsheet"): a row a style, then the sliders."""
    import csv

    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Plants show", "Frames a second", "Rated", "Triangles", "Seconds to change to it", "Plants",
                    "Measured on"])  # fmt: skip
        for label, fps, tris, *more in result["rows"]:
            how = "smooth" if fps >= 30 else ("usable" if fps >= 12 else "slow")
            w.writerow([label, round(fps, 1), how, tris, round(more[0], 2) if more else "", result["plants"],
                        result["where"]])  # fmt: skip
        s = result.get("sliders") or {}
        if s:
            w.writerow([])
            w.writerow(["Slider", "Milliseconds a step"])
            w.writerow(["Timeline (years)", round(s["years"], 1)])
            w.writerow(["Season", round(s["season"], 1)])
