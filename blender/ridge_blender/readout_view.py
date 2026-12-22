"""The HUD's readout in the 3D view (0.28, Fen 261205): volumes and carbon of the selected object
and of the whole project, written in the bottom left, kept up to date as you work. What it says is
Ridge Core's (`session.readout.readout_lines`); here it is only looked at again twice a second (it is
worked out again only when something it is made from changed) and drawn."""

from __future__ import annotations

import bpy

from .ridge_core import log as ridge_log
from .session import SESSION

GUID = "ridge_guid"
EVERY_S = 0.5
STATE = {"lines": [], "handle": None, "ticking": False}


def selected_guid(ctx=None) -> str:
    """The element of the active, selected object ("" none)."""
    ctx = ctx or bpy.context
    obj = getattr(ctx, "active_object", None)
    if obj is None and getattr(ctx, "view_layer", None) is not None:
        obj = ctx.view_layer.objects.active
    try:
        if obj is None or not obj.select_get():
            return ""
    except RuntimeError:  # (not in this view layer)
        return ""
    return str(obj.get(GUID) or "")


def refresh(ctx=None) -> list:
    """What the readout says now; the views are drawn again when it changed."""
    lines = []
    if SESSION.project is not None and SESSION.readout.readout_on and not SESSION.busy:
        try:
            lines = SESSION.readout.readout_lines(selected_guid(ctx))
        except Exception as e:  # (never fail silently; never stop the timer over it)
            ridge_log.caught(e, "the HUD's readout")
            lines = [["The HUD could not work this out: see Advanced, Copy diagnostics"]]
    if lines != STATE["lines"]:
        STATE["lines"] = lines
        wm = getattr(bpy.context, "window_manager", None)
        for win in getattr(wm, "windows", []):
            for area in win.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    return lines


def _tick():
    if not SESSION.readout.readout_on:
        STATE["ticking"] = False
        return None
    refresh()
    return EVERY_S


def _draw():
    """The HUD's table (0.29, Fen 261205): names on the left, each figure's column left-aligned (0.31), the
    heading row colored; its text size and background from the HUD's settings."""
    rows = [list(r) if isinstance(r, (list, tuple)) else [r] for r in STATE["lines"]]
    if not rows:
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader

    scale = bpy.context.preferences.system.ui_scale
    font, size = 0, float(SESSION.readout.readout_text_size) * scale
    pad, gap = 8 * scale, 16 * scale
    blf.size(font, size)
    step = size * 1.45
    ncol = max(len(r) for r in rows)
    table = [r for r in rows if len(r) > 1]
    wide = lambda k: max((blf.dimensions(font, str(r[k]))[0] for r in table if k < len(r)), default=0.0)  # noqa: E731
    widths = [wide(k) for k in range(ncol)]
    width = max(sum(widths) + gap * (ncol - 1), max(blf.dimensions(font, str(r[0]))[0] for r in rows))
    x0, y0 = 20 * scale, 30 * scale
    x1, y1 = x0 + width + pad, y0 + step * len(rows) + pad * 0.5
    quad = [(x0 - pad, y0 - pad), (x1, y0 - pad), (x1, y1), (x0 - pad, y1)]
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    shader.uniform_float("color", (*SESSION.readout.readout_background, float(SESSION.readout.readout_opacity)))
    batch_for_shader(shader, "TRI_FAN", {"pos": quad}).draw(shader)
    for i, row in enumerate(reversed(rows)):
        head = i == len(rows) - 1 and len(row) > 1
        blf.color(font, *((1.0, 0.85, 0.45, 1.0) if head else (0.95, 0.95, 0.95, 1.0)))
        x = x0
        for k, cell in enumerate(row):
            text = str(cell)
            right = x + widths[k] if len(row) > 1 else x
            blf.position(font, x, y0 + i * step, 0)  # (0.31, Fen 261205: every column left-aligned)
            blf.draw(font, text)
            x = right + gap
    gpu.state.blend_set("NONE")


def show(on: bool) -> None:
    """The readout on or off: its drawing in every 3D view, and the look twice a second."""
    SESSION.readout.readout_on = bool(on)
    if on:
        if STATE["handle"] is None and not bpy.app.background:
            STATE["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_PIXEL")
        if not STATE["ticking"]:
            STATE["ticking"] = True
            bpy.app.timers.register(_tick, first_interval=EVERY_S, persistent=True)
    elif STATE["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(STATE["handle"], "WINDOW")
        STATE["handle"] = None
    refresh()


def unregister():
    SESSION.readout.readout_on = False
    if STATE["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(STATE["handle"], "WINDOW")
        STATE["handle"] = None
    STATE["lines"] = []
