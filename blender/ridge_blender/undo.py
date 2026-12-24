"""Ridge joined to Blender's Undo (0.53; Fen 261212: "what would it take to join with Blender's undo? That would
definitely be my preference if it can be made safe and stable"). The way Bonsai does it, with Ridge's own history
(`ridge_core.history`): Fen never opens a project through Bonsai.

Blender's Undo puts the SCENE back to how it was at one of its own steps. The IFC is not in the scene. So:

1. **Every Ridge action ends by marking a step** (`done`): what the IFC changed by since the last mark becomes one
   named step with a key, and the key is written on the scene (`KEY`). Every operator of Ridge's is wrapped to do
   this when it finishes (`watch`), and every panel field's own function too (`marks`): a test reads the code for
   one that is not.
2. **Blender then records its step, with the key in it**, itself: for a panel field as always, and for an
   operator because every operator of Ridge's that can change anything is given Blender's own "UNDO" option
   (`watch`), so Blender records a step when it has FINISHED. Ridge never asks for a step from inside a running
   operator (`ed.undo_push` there): a step recorded so is not sound to come back to, and on Site A Redo
   after it left the scene's collections pointing at objects that were gone (Blender stopped). Only what ends
   outside any operator asks for its own step: a Refresh that ran in the background (`done(push=True)`).
3. **After Undo or Redo** (`after`) the scene holds the key of the step it went back to, and the IFC is stepped
   there (`History.go_to`). One press, one step: the scene and the file together.

What Ridge itself remembers and Blender does not put back is kept per step (`_keep`): what each object was loaded
as (so an edit not yet applied by Refresh is still seen as one, and nothing else is), which object is which, and
what each line was drawn from.

Safe when it cannot follow: a key that is not in Ridge's history (older than the 30 steps kept, or from before a
merge at Save replaced the model), or an Undo during a background Refresh, changes NOTHING in the file; the panel
says so (`SESSION.undo_said`) and the log has it. Advanced, "Ridge joins Blender's Undo" switches all of this off
(Ridge then only redraws after an Undo, as 0.50 did).
"""

from __future__ import annotations

import copy
import functools

import bpy

from .ridge_core import log as ridge_log

KEY = "ridge_undo_key"  # on the scene: the key of Ridge's step the scene is at
SWITCH = "ridge_undo_on"  # the scene's switch (Advanced)
_STATE = {
    "depth": 0,
    "pending": False,
    "playing": False,
}  # operators running; a key set and not yet in a Blender step
_KEPT: dict = {}  # key -> what Ridge remembered at that step (see _keep)
KEPT_MOST = 40
# Operators that change nothing Undo could put back (they show, copy, measure, export or watch): no "UNDO"
# option, so pressing one adds no step that a press of Ctrl+Z would seem to do nothing for.
NO_STEP = {
    "ridge.info", "ridge.section_info", "ridge.copy_text", "ridge.diagnostics", "ridge.copy_latlon",
    "ridge.view_check", "ridge.hud_watch", "ridge.station_watch", "ridge.station_click", "ridge.undo", "ridge.redo",
    "ridge.library_open", "ridge.update_addon", "ridge.show_tab", "ridge.go_lib", "ridge.lib_back",
    "ridge.list_caret", "ridge.time_plant_levels", "ridge.export_analysis", "ridge.ar_ifc", "ridge.ar_usdz",
    "ridge.emergency_export", "ridge.clear_cache", "ridge.toggle_extension", "ridge.open_section",
    "ridge.export_landfx", "ridge.collect_sources",
}  # fmt: skip
# Saving is no step of Blender's either (after Save, the first press of Ctrl+Z would seem to do nothing): it is
# watched all the same, so what Save itself marked has its key on the scene for the next step.
SAVES = {"ridge.save", "ridge.save_keep_mine", "ridge.save_as"}


def on() -> bool:
    scene = getattr(bpy.context, "scene", None)
    return bool(getattr(scene, SWITCH, False)) if scene is not None else False


def _session():
    from .session import SESSION

    return SESSION


def forget() -> None:
    """A project let go: nothing of its steps is kept."""
    _KEPT.clear()
    _STATE.update(depth=0, pending=False, playing=False, settle=False)


def _keep(key: str) -> None:
    """What Ridge remembers at this step and Blender's Undo does not put back."""
    from . import linestyle

    s = _session()
    _KEPT[key] = (copy.deepcopy(s.loaded), dict(s.mapping), dict(linestyle._SOURCE), dict(linestyle._CUT_AS))
    while len(_KEPT) > KEPT_MOST:
        _KEPT.pop(next(iter(_KEPT)))


def _put_back(key: str) -> bool:
    from . import linestyle

    kept = _KEPT.get(key)
    if kept is None:
        return False
    s = _session()
    s.loaded, s.mapping = copy.deepcopy(kept[0]), dict(kept[1])
    linestyle._SOURCE.clear()
    linestyle._SOURCE.update(kept[2])
    linestyle._CUT_AS.clear()
    linestyle._CUT_AS.update(kept[3])
    return True


def before() -> None:
    """An action begins: what Ridge remembers now belongs to the step the scene is at. 0.58.0: taken anew each time,
    not once: the first was taken when the project opened, before its view was drawn and while Ridge knew of no
    object yet; an Undo back to that step put back that empty record, and every plant read as a new one to add
    (the test that presses Undo once, run first of its file)."""
    settle()  # (an Undo's view not yet brought up to date: first)
    s = _session()
    h = s.history if on() else None
    if h is not None:
        _keep(h.key)


def done(label: str = "", push: bool = True) -> str | None:
    """An action is done: a step, if the IFC changed; its key on the scene; a Blender step asked for (push) unless
    Blender records one itself. Returns the step's key, or None."""
    try:  # (0.105.39: what Ridge drew for its lists, noted after everything it does: deleted_view)
        from . import deleted_view

        deleted_view.note(_session())
    except Exception as e:  # never silently, never in the way of the action
        ridge_log.caught(e, "noting what Ridge drew after an action")
    if _STATE["playing"] or not on():
        return None
    s = _session()
    h = s.history
    scene = bpy.context.scene
    if h is None or scene is None:
        return None
    try:
        key = h.mark(label)
    except Exception as e:  # never silently; the action itself is done
        ridge_log.caught(e, "marking a step for Undo")
        return None
    if key is not None or h.key not in _KEPT:
        _keep(h.key)
    if scene.get(KEY, "") != h.key:
        scene[KEY] = h.key
        _STATE["pending"] = True
    if _STATE["pending"] and _STATE["depth"] == 0:
        if push:  # (only from outside any operator: see the module text)
            _push(h.steps[-1][1] if h.steps else "Open")
        _STATE["pending"] = False
    return key


def _push(said: str) -> None:
    """Ask Blender for a step of its own, from outside any operator (a timer's function, a script)."""

    def go():
        try:
            window = bpy.context.window_manager.windows[0] if bpy.context.window_manager.windows else None
            if window is not None and not bpy.app.background:
                with bpy.context.temp_override(window=window):
                    bpy.ops.ed.undo_push(message=f"Ridge: {said}")
            else:
                bpy.ops.ed.undo_push(message=f"Ridge: {said}")
        except Exception as e:  # never silently: the next of Blender's own steps will carry the key
            ridge_log.caught(e, "asking Blender for an Undo step")

    go()


def marks(fn):
    """A panel field's own function: when it has run, a step is marked. Blender records its own step for a field
    changed in the panel, right after this, with the key in it. Every `update=` in Ridge for Blender goes through
    this (test_every_panel_field_marks_its_step)."""
    if getattr(fn, "_ridge_marks", False):
        return fn

    @functools.wraps(fn)
    def marked(self, context):
        if _STATE["playing"] or _STATE["depth"]:
            # (Undo itself putting a field back: nothing new. A field set by an operator: the operator marks.)
            return fn(self, context)
        before()
        try:
            return fn(self, context)
        finally:
            done(push=False)

    marked._ridge_marks = True
    return marked


def _wrapped(fn, cls):
    label = getattr(cls, "bl_label", "") or cls.__name__

    def run(self, *a):
        if _STATE["playing"] or getattr(cls, "ridge_no_step", False):
            return fn(self, *a)
        before()
        _STATE["depth"] += 1
        try:
            result = fn(self, *a)
        except Exception as e:
            # 0.105.39 (Fen 261223: "our diagnostics dont seem to capture python errors"): an error an operator
            # did not handle went to Blender's console, which nobody sees, and never to Ridge's file. Written
            # whole, then left to Blender as before
            ridge_log.uncaught(type(e), e, e.__traceback__, "ridge")
            raise
        finally:
            _STATE["depth"] = max(0, _STATE["depth"] - 1)
        finished = isinstance(result, set) and bool(result & {"FINISHED", "CANCELLED"})
        if isinstance(result, set) and "FINISHED" in result and _STATE["depth"] == 0 and fn.__name__ != "modal":
            ridge_log.did(label)  # (the trail of what was done: one line an action the person started)
        if finished or _session().history is not None and _session().history.changed():
            done(label, push=False)  # (Blender records the step itself when the operator has finished)
        return result

    # (Blender counts a function's arguments when the class is registered: each with its own)
    if fn.__name__ == "execute":

        @functools.wraps(fn)
        def wrapped(self, context):
            return run(self, context)

    else:

        @functools.wraps(fn)
        def wrapped(self, context, event):
            return run(self, context, event)

    wrapped._ridge_step = True
    return wrapped


def watch(classes=None) -> int:
    """Every operator of Ridge's marks a step when it finishes. classes: None for every operator class defined in
    Ridge for Blender. Returns how many were wrapped."""
    if classes is None:
        classes, todo = [], list(bpy.types.Operator.__subclasses__())
        while todo:
            c = todo.pop()
            todo += c.__subclasses__()
            if c.__module__.startswith(__package__ or "ridge_blender") and ".extensions." not in c.__module__:
                classes.append(c)  # (RDG's own add-ons, kept as they are written, do not touch the IFC)
    n = 0
    for cls in classes:
        if not (isinstance(cls, type) and issubclass(cls, bpy.types.Operator)):
            continue
        if getattr(cls, "bl_idname", "") in NO_STEP:
            cls.ridge_no_step = True
        elif (
            not getattr(cls, "ridge_no_step", False)
            and not getattr(cls, "is_registered", False)
            and getattr(cls, "bl_idname", "") not in SAVES
        ):
            # Blender's own step when it has finished (kept as a set of its own: never the parent class's)
            cls.bl_options = set(getattr(cls, "bl_options", None) or ()) | {"UNDO"}
        for name in ("execute", "invoke", "modal"):
            fn = cls.__dict__.get(name)
            if fn is None or getattr(fn, "_ridge_step", False):
                continue
            wrapped = _wrapped(fn, cls)
            for flag in ("_ridge_watched",):  # (ui.watch's own mark stays readable)
                if getattr(fn, flag, False):
                    setattr(wrapped, flag, True)
            setattr(cls, name, wrapped)
            n += 1
    return n


@bpy.app.handlers.persistent
def fresh_lists() -> int:
    """Have Blender let go of the list each collection remembers of everything under it (`all_objects`).

    After its own Undo or Redo Blender (5.3) can keep that list on a collection that did not change itself while
    a collection under it did: the list then names objects that are gone, and reading it stops Blender. Seen on
    Site A (0.53): Redo of a Refresh, then `Context.all_objects`, with CAD context in a collection under
    Context. Setting a collection's own switch to the value it has changes nothing and makes Blender drop the
    lists (the collection's and those above it). Returns how many collections were told."""
    n = 0
    try:
        for col in bpy.data.collections:
            col.hide_render = col.hide_render
            n += 1
    except Exception as e:  # never silently
        ridge_log.caught(e, "letting go of the collections' remembered lists after Undo")
    return n


def after(*_):
    """After Blender's Undo or Redo: the IFC stepped to where the scene now is, what Ridge remembers put back for
    that step, the view brought up to date. Nothing in the file is touched when the step cannot be found."""
    fresh_lists()  # (first, and whether or not a project is open: anything after this may read them)
    try:  # (0.105.45: Undo brings back what is switched off in the view with no world matrix)
        from . import view

        view.settle_switched_off()
    except Exception as ridge_error:  # never silently, never in the way of the Undo
        from .ridge_core import log as ridge_log

        ridge_log.caught(ridge_error, "putting back the place of what is switched off in the view")
    s = _session()
    if s.project is None:
        return
    scene = bpy.context.scene
    moved = 0
    s.undo_said = ""
    if on() and scene is not None:
        key = str(scene.get(KEY, "") or "")
        h = s.history
        try:
            if getattr(s, "busy", ""):
                if key != h.key:
                    s.undo_said = ("Undo during a Refresh: Blender stepped back, Ridge's file did not. Press Redo "
                                   "(Ctrl+Shift+Z), wait for the Refresh, then Undo")  # fmt: skip
            elif key:
                _STATE["playing"] = True
                try:
                    moved = h.go_to(key)
                finally:
                    _STATE["playing"] = False
                if moved is None:
                    moved = 0
                    s.undo_said = ("Undo stepped back Blender only; Ridge's file is unchanged (that step is older "
                                   "than Ridge's history, or the file was merged at a Save since). Redo "
                                   "(Ctrl+Shift+Z) brings the view back")  # fmt: skip
                elif moved:
                    if not _put_back(key):
                        s._drawn_key = None  # (nothing kept for it: the next Refresh draws everything again)
                    s.after_history()
        except Exception as e:  # never silently
            _STATE["playing"] = False
            ridge_log.caught(e, "stepping the IFC to where Undo went")
            s.undo_said = f"Undo could not be followed in Ridge's file: {e}. Refresh, or open the last save"
        if s.undo_said:
            ridge_log.note(s.undo_said)
    elif scene is not None:
        s._drawn_key = None  # (off: the scene stepped, the file did not; the next Refresh draws from the file)
    _STATE["pending"] = False

    import time

    _STATE["settle"] = True
    _STATE["at"] = time.monotonic()
    if not bpy.app.background:  # (not from inside Blender's own undo step: a moment after it)
        bpy.app.timers.register(settle, first_interval=0.01)


def settle():
    """After an Undo or Redo: what the stage remembered of what it drew is let go, and the lists are read again.
    NOTHING IS DRAWN and nothing is taken out of Blender. Blender has put the scene back as it was at that step,
    Ridge's own drawings with it, and they go with the IFC at that step; and Blender's Redo counts on every
    object and mesh of the step still being there: the test that presses Undo and Redo at random brought Blender
    down when Ridge re-made the ground after an Undo and Redo was pressed next. The next thing Ridge does draws
    whatever needs it (the stage finds nothing remembered, so it leaves nothing stale alone), as part of a step
    of its own. Never run from inside Blender's undo step: with a window a moment later, by a timer; without
    one (a script, the tests) at the next thing Ridge does, or when called."""
    if not _STATE.get("settle"):
        return None
    _STATE["settle"] = False
    s = _session()
    from . import deleted_view, lists, stage

    deleted_view.note(s)  # (0.105.39: Blender put the scene back: nothing in it was deleted by hand)

    try:
        if s.project is None or stage.busy():
            return None
        _STATE["playing"] = True
        try:
            stage.reset(remove=False)
            lists.sync()
        finally:
            _STATE["playing"] = False
    except Exception as e:  # never silently
        ridge_log.caught(e, "bringing Ridge up to date after Undo")
    return None


def just_now(seconds: float = 0.5) -> bool:
    """Blender's Undo or Redo has just run: what Ridge does by itself when the scene changes (the cut following
    its line, the rail preview) waits, for the same reason as `settle` draws nothing."""
    import time

    return time.monotonic() - _STATE.get("at", 0.0) < seconds


def _later(context, which: str) -> None:
    """Blender's Undo (or Redo), a moment after the button's own operator has ended: Undo makes the scene anew,
    and must not do so under an operator that is still running."""
    window = getattr(context, "window", None)

    def go():
        try:
            if window is not None:
                with bpy.context.temp_override(window=window):
                    getattr(bpy.ops.ed, which)()
            else:
                getattr(bpy.ops.ed, which)()
        except Exception as e:  # never silently
            ridge_log.caught(e, f"Blender's {which} from Ridge's button")
        return None

    if bpy.app.background:
        go()
    else:
        bpy.app.timers.register(go, first_interval=0.01)


class RIDGE_OT_undo(bpy.types.Operator):
    """Undo the last step: Blender's own Undo (Ctrl+Z), which takes Ridge's file with it"""

    bl_idname = "ridge.undo"
    bl_label = "Undo"
    bl_options = {"INTERNAL"}
    ridge_no_step = True

    @classmethod
    def poll(cls, context):
        return bpy.ops.ed.undo.poll()

    def execute(self, context):
        _later(context, "undo")
        return {"FINISHED"}


class RIDGE_OT_redo(bpy.types.Operator):
    """Do the step again: Blender's own Redo (Ctrl+Shift+Z), which takes Ridge's file with it"""

    bl_idname = "ridge.redo"
    bl_label = "Redo"
    bl_options = {"INTERNAL"}
    ridge_no_step = True

    @classmethod
    def poll(cls, context):
        return bpy.ops.ed.redo.poll()

    def execute(self, context):
        _later(context, "redo")
        return {"FINISHED"}


CLASSES = [RIDGE_OT_undo, RIDGE_OT_redo]
