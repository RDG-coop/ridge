"""Linked CAD drawings and lines drawn with their layer's look in Blender (0.19, Fen 261201: "the
linework in Blender gets muddy because its all black")."""

import math

import os

import bpy
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _h(n):
    return [5, 3, n, n]


def drawing_json(oe, on):
    return {
        "HEADER": {"INSUNITS": 2},
        "OBJECTS": [
            {"object": "LTYPE", "handle": [0, 1, 30], "name": "HIDDEN", "dashes": [{"length": 4.0}, {"length": -2.0}]},
            {"object": "LAYER", "handle": [0, 1, 11], "name": "L-WALL", "flag0": 0, "linewt": 13,
             "color": {"index": 256, "rgb": "c3000001"}},
            {"object": "LAYER", "handle": [0, 1, 12], "name": "L-FENCE", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c2123456"}, "ltype": _h(30)},
            {"object": "LAYER", "handle": [0, 1, 13], "name": "L-HATCH", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c3000003"}},
            {"object": "BLOCK_HEADER", "handle": [0, 1, 1], "name": "*Model_Space",
             "entities": [_h(100), _h(101), _h(104), _h(105)]},
            {"entity": "LINE", "handle": [0, 3, 100], "layer": _h(11), "start": [oe, on, 0], "end": [oe + 40, on, 0]},
            {"entity": "LWPOLYLINE", "handle": [0, 3, 101], "layer": _h(12), "flag": 0,
             "points": [[oe, on + 20], [oe + 40, on + 20]], "bulges": []},
            {"entity": "HATCH", "handle": [0, 3, 104], "layer": _h(13), "paths": [{"polyline_paths": [
                {"point": [oe, on]}, {"point": [oe + 10, on]}, {"point": [oe + 10, on + 10]}]}]},
            {"entity": "TEXT", "handle": [0, 3, 105], "layer": _h(11), "ins_pt": [oe + 5, on + 5], "height": 3.0,
             "rotation": math.pi / 2, "text_value": "PATIO"},
        ],
    }  # fmt: skip


def _objects(guid):
    from ridge_blender import cad_view

    col = cad_view.collection_for(type("L", (), {"GlobalId": guid, "Name": ""})(), create=False)
    return {o.name: o for o in col.objects} if col is not None else {}


def test_a_linked_drawing_drawn_on_the_ground_in_its_layers_looks(opened, tmp_path, monkeypatch):  # noqa: F811
    from ridge_blender import cad_view, linestyle, lists
    from ridge_blender.ridge_core import cad

    s = opened
    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    assert bpy.ops.ridge.link_cad(filepath=str(f)) == {"FINISHED"}
    [guid] = [i.id for i in s.cad.cad_items()]
    col = cad_view.layer_collection(guid).collection
    assert col.name == "CAD: Site plan"
    objs = {o["ridge_cad_layer"]: o for o in col.objects}
    assert set(objs) == {"L-WALL", "L-FENCE"}  # hatches and annotations off at first
    wall = objs["L-WALL"]
    mod = wall.modifiers.get(linestyle.MOD)
    assert mod is not None and tuple(wall.color)[:3] == (1.0, 0.0, 0.0)
    width = linestyle.get_input(mod, linestyle._socket_id(mod.node_group, "Width"))
    assert width == pytest.approx(linestyle.width_of(0.6, bpy.context.scene, s.scale), rel=1e-6)  # its lineweight
    assert _pieces([objs["L-FENCE"]]) == 7  # 40 ft dashed 4 on, 2 off
    zs = [v.co.z for v in wall.data.vertices]
    assert min(zs) > 0.5 * s.project.origin[2] * s.scale  # draped on the ground, not at 0
    geo = wall.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    assert geo.grease_pencil is not None and len(geo.grease_pencil.layers)  # drawn as strokes with a width
    # the lists: its options, its layers
    lists.sync()
    lists.select("cad", guid)
    lists.set_option("cad", guid, "ShowHatches", True)
    assert "L-HATCH" in {o["ridge_cad_layer"] for o in cad_view.layer_collection(guid).collection.objects}
    assert {r.ident for r in bpy.context.window_manager.ridge_list_cad_layers} >= {"L-WALL", "L-FENCE", "L-HATCH"}
    lists.show_item("cad_layers", "L-WALL", False)
    assert "L-WALL" not in {o["ridge_cad_layer"] for o in cad_view.layer_collection(guid).collection.objects}
    lists.show_item("cad", guid, False)
    assert cad_view.layer_collection(guid).hide_viewport
    # Blender's own look for a drawing layer
    lists.select("cad_layers", "L-FENCE")
    lists.set_option("cad_layers", "L-FENCE", "LineLook", "own")
    lists.set_option("cad_layers", "L-FENCE", "LineColour", (0.0, 0.0, 1.0))
    fence = next(o for o in cad_view.layer_collection(guid).collection.objects if o["ridge_cad_layer"] == "L-FENCE")
    assert tuple(fence.color)[:3] == (0.0, 0.0, 1.0)
    # unlinked
    lists.select("cad", guid)
    assert bpy.ops.ridge.list_remove(key="cad") == {"FINISHED"}
    assert not s.cad.cad_items() and cad_view.layer_collection(guid) is None


def _pieces(objs) -> int:
    """How many separate pieces of line (0.33: the hub's lines are edge meshes; a dash is a piece)."""
    import numpy as np

    n = 0
    for o in objs:
        me = o.data
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        ev = np.empty(len(me.edges) * 2, np.int32)
        me.edges.foreach_get("vertices", ev)
        ev = ev.reshape(-1, 2)
        if not len(ev):
            continue
        joined = np.abs(co[ev[1:, 0]] - co[ev[:-1, 1]]).max(axis=1) < 1e-6
        n += 1 + int((~joined).sum())
    return n


def test_context_lines_in_their_qgis_colour_width_and_dashes(opened):  # noqa: F811
    """QGIS's style of a context layer reaches Blender: its color, width and dashes."""
    from ridge_blender import linestyle, lists
    from ridge_blender.ridge_core import layerstyles as ls

    s = opened
    lists.sync()
    name = lists.items("context")[0].id
    ls.LayerStyles(s.project).write([ls.LayerStyle(f"context:{name}", None, (0.2, 0.4, 0.6, 1.0), 1.0, (3.0, 1.5))])
    plain = _pieces(lists._context_objects(name))
    s.build_view()
    [obj] = lists._context_objects(name)
    mod = obj.modifiers.get(linestyle.MOD)
    assert mod is not None and tuple(round(c, 3) for c in obj.color)[:3] == (0.2, 0.4, 0.6)
    assert linestyle.get_input(mod, linestyle._socket_id(mod.node_group, "Width")) == pytest.approx(
        linestyle.weight_width(1.0, s.scale), rel=1e-6)  # fmt: skip
    assert _pieces([obj]) > plain  # dashed
    # Line widths (Advanced): wider
    bpy.context.scene.ridge_line_scale = 2.0
    [obj] = lists._context_objects(name)
    mod = obj.modifiers.get(linestyle.MOD)
    assert linestyle.get_input(mod, linestyle._socket_id(mod.node_group, "Width")) == pytest.approx(
        linestyle.weight_width(1.0, s.scale), rel=1e-6)  # fmt: skip
    bpy.context.scene.ridge_line_scale = 0.5
    # its options: Blender's own look
    lists.select("context", name)
    v = lists.options("context", name)
    assert [f.key for f, _v in v.fields] == ["KeepBelow", "AlwaysAbove", "LineLook", "LineColour", "LineWidth",
                                             "LineDash", "DrapeEvery"]  # fmt: skip
    # (0.105.23: Blender has a control for every one of them: Beneath the design had none)
    opts = bpy.context.window_manager.ridge_options_context
    assert all(hasattr(opts, lists.prop_name(f)) for f, _v in v.fields)
    lists.set_option("context", name, "LineLook", "own")
    lists.set_option("context", name, "LineDash", "solid")
    [obj] = lists._context_objects(name)
    assert _pieces([obj]) == plain


def test_a_layers_look_redraws_only_that_layer(opened, monkeypatch):  # noqa: F811
    """Fen 261201: clicking Own on a context layer hung for 20 s: the whole view was rebuilt. Now only
    that layer's lines are drawn again."""
    from ridge_blender import lists

    s = opened
    lists.sync()
    name = lists.items("context")[0].id
    lists.select("context", name)
    calls = []
    monkeypatch.setattr(type(s), "build_view", lambda self: calls.append(1))
    lists.set_option("context", name, "LineLook", "own")
    lists.set_option("context", name, "LineColour", (1.0, 0.0, 1.0))
    assert not calls
    [obj] = lists._context_objects(name)
    assert tuple(round(c, 3) for c in obj.color)[:3] == (1.0, 0.0, 1.0)
    # 0.105.23 (Fen 261222: "a toggle to 'always show above' ... it would show through all the trees"; "a resample
    # length"; and a 5 mm wide boundary that showed only in bits): shown in front when asked; its points as far
    # apart as asked; a wide line on the highest ground across its width, never under the ground it is laid on
    import numpy as np

    from ridge_blender.ridge_core import linework
    from ridge_blender.ridge_core.sampling import GradeSampler

    assert not obj.show_in_front
    lists.set_option("context", name, "AlwaysAbove", True)
    [obj] = lists._context_objects(name)
    assert obj.show_in_front and not calls
    few = len(obj.data.vertices)
    lists.set_option("context", name, "DrapeEvery", 0.5)
    [obj] = lists._context_objects(name)
    assert len(obj.data.vertices) > few
    lists.set_option("context", name, "LineWidth", 5.0)
    [obj] = lists._context_objects(name)
    co = np.array([v.co[:] for v in obj.data.vertices]) / s.scale
    ground = np.asarray(GradeSampler(s.project, s.sid).sample(co[:, :2]), float) + s.project.origin[2]
    ok = np.isfinite(ground)
    assert ok.sum() > 10 and (co[ok, 2] >= ground[ok] + linework.lift(s.project) - 1e-3).all()


def test_a_new_iteration_can_start_empty(opened):  # noqa: F811
    """Fen 261201: Based on … or [Empty] ("in brackets so its clear its not a state"): none of the
    phase's plants, objects and grading in it."""
    from ridge_blender import ops
    from ridge_blender.ridge_core import panel

    s = opened
    items = ops._state_base_items(None, bpy.context)
    assert items[-1][:2] == (panel.EMPTY_STATE, "[Empty]")
    before = len(s.plant_objects())
    assert bpy.ops.ridge.new_state(name="Clean slate", parent=panel.EMPTY_STATE) == {"FINISHED"}
    assert s.state_name() == "Clean slate" and len(s.plant_objects()) < max(before, 1)


def test_balance_within_box_from_the_analysis(opened):  # noqa: F811
    """Fen 261202: Balance within box from its own section; four tries added to Terrain
    Operations, only the first switched on and shown."""
    import numpy as np
    import shapely
    from test_blender import pad_obj, pad_world_points

    from ridge_blender import lists
    from ridge_blender.ridge_core import operations, panel

    s = opened
    bpy.ops.ridge.refresh()
    c = np.mean([(v.x, v.y) for v in pad_world_points(pad_obj())], axis=0) / s.scale
    box = shapely.box(c[0] - 60, c[1] - 60, c[0] + 60, c[1] + 60)
    guid = s.analyses.add_analysis("Flood", box)
    lists.sync()
    wm = bpy.context.window_manager
    wm.ridge_list_analyses_index = next(n for n, r in enumerate(wm.ridge_list_analyses) if r.ident == guid)
    view = lists.options("analyses", guid)
    assert {f.key for f, _v in view.fields if f.type == "button"} == {"balance_within", "balance_preview"}
    assert {"bal_box_from", "area_from", "baseline_from"} <= {f.key for f, _v in view.fields}  # (pulldowns: 0.22)
    assert not hasattr(wm.ridge_options_analyses, "balance_within")  # (a button keeps no value)
    assert hasattr(wm.ridge_options_analyses, "within_variety")
    s.analyses.set_balance_box(guid, box)
    before = len(operations.operations(s.project, s.sid))
    assert bpy.ops.ridge.list_action(key="analyses", action="balance_within") == {"FINISHED"}
    new = operations.operations(s.project, s.sid)[before:]
    assert len(new) == 4
    assert [operations.enabled(s.project, op, s.sid) for op in new] == [True, False, False, False]
    assert {operations.kind(op) for op in new} == {"balance"}  # (worked out at Refresh, Fen 261202)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert operations.info(s.project, new[0]).get("report") is not None
    assert bpy.ops.ridge.list_action(key="analyses", action="balance_preview") == {"FINISHED"}
    assert panel.LABELS["balance_within"] == "Balance within box"


def test_a_bad_line_does_not_stop_the_drawing(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261202: one line that couldn't be draped stopped the rest of the drawing (16 of its 65
    layers drawn) and the eye never hid it. Now that line is noted and the rest is drawn and hidden."""
    import numpy as np

    from ridge_blender import cad_view, lists
    from ridge_blender.ridge_core import cad

    s = opened
    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    real = cad.piece_lines
    bad = (np.array([[1.0, 1.0], [1.0, 1.0]]), False)  # (no length: shapely refused to segmentize it)
    monkeypatch.setattr(cad, "piece_lines", lambda project, el: [bad] + real(project, el))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    assert bpy.ops.ridge.link_cad(filepath=str(f)) == {"FINISHED"}
    [guid] = [i.id for i in s.cad.cad_items()]
    col = cad_view.layer_collection(guid).collection
    assert {o["ridge_cad_layer"] for o in col.objects} == {"L-WALL", "L-FENCE"}  # both, not stopped at the first
    lists.sync()
    lists.show_item("cad", guid, False)
    assert cad_view.layer_collection(guid).hide_viewport


def test_context_layers_under_their_own_qgis_caret(opened, monkeypatch):  # noqa: F811
    """Fen 261202: Context's own list under a "QGIS" caret, as the drawings under "CAD"."""
    from ridge_blender import lists, ui

    carets = []
    real = lists.draw
    monkeypatch.setattr(lists, "draw", lambda layout, ctx, key, **k: carets.append((key, k.get("caret", ""))))
    ui.RIDGE_PT_context.draw(type("P", (), {"layout": _Layout()})(), bpy.context)
    monkeypatch.setattr(lists, "draw", real)
    assert ("context", "QGIS") in carets and ("cad", "CAD") in carets


class _Layout:
    """Enough of a Blender layout for a section's draw to run headless."""

    def column(self, *a, **k):
        return self

    def panel(self, *a, **k):  # (a caret: its header and its body; 0.105.39: Context's Rasters has one)
        return self, self

    def __getattr__(self, name):
        return lambda *a, **k: self


def test_ridge_sections_by_the_mouse(opened):  # noqa: F811
    """Fen 261202: a hotkey pops up Ridge's sections, numbered; picking one (a click or its number)
    opens that section floating by the mouse: the sidebar's own panel, not a second copy."""
    from ridge_blender import ui
    from ridge_blender.ridge_core import panel

    secs = ui.section_panels()
    assert [t for t, _ in secs] == [s.title for s in panel.SECTIONS if "blender" in s.apps and t_in(s.title, secs)]
    assert secs[0][0] == "General" and len(secs) >= 10
    assert all(hasattr(bpy.types, pid) for _t, pid in secs)
    texts = []

    class Layout:
        def operator(self, idname, text=""):
            texts.append((idname, text))
            return type("Op", (), {})()

        def label(self, text=""):
            texts.append(("label", text))

    ui.RIDGE_MT_sections.draw(type("M", (), {"layout": Layout()})(), bpy.context)
    assert texts[0] == ("ridge.open_section", "1  General") and texts[1][1].startswith("2  ")
    kc = bpy.context.window_manager.keyconfigs.addon
    hits = [k for km in kc.keymaps for k in km.keymap_items
            if k.idname == "wm.call_menu" and k.properties.name == "RIDGE_MT_sections"]  # fmt: skip
    assert not hits  # (0.105.30: no key of its own: the pop-up menu, Alt+3, lists the sections under their tabs)
    pop = [k for km in kc.keymaps for k in km.keymap_items
           if k.idname == "wm.call_menu" and k.properties.name == "RIDGE_MT_tabs"]  # fmt: skip
    assert pop and pop[0].type == "THREE" and pop[0].alt and not pop[0].ctrl and not pop[0].shift


def t_in(title, secs):
    return title in {t for t, _ in secs}


def test_the_plants_bin_removes_a_plant(opened):  # noqa: F811
    """Fen 261202: the plants list's bin didn't delete (Blender skipped plants and said Removed)."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    guid = s.plants.add_plant_kind("Acer rubrum", "Tree")
    kind = s.project.model.by_guid(guid)
    grade = GradeSampler(s.project, s.sid)
    for k in range(2):
        plants.place_plant(s.project, kind, 10.0 * k, 0.0, grade, sid=s.sid)
    lists.sync()
    lists.select("plants", guid)
    assert bpy.ops.ridge.list_remove(key="plants") == {"FINISHED"}
    assert not [p for p in plants.plants(s.project) if (p.Name or "").startswith("Acer rubrum")]
    assert guid not in {it.id for it in lists.items("plants")}


def test_a_switch_keeps_the_drawing_layers_whose_ground_is_unchanged(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261202: switching phases hung for 10-20 s; every drawing layer was drawn again though most
    lie on ground the switch doesn't change. Now a layer is drawn again only when the ground under it
    (or its look) changed."""
    from ridge_blender import cad_view
    from ridge_blender.ridge_core import cad

    s = opened
    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    assert bpy.ops.ridge.link_cad(filepath=str(f)) == {"FINISHED"}
    [guid] = [i.id for i in s.cad.cad_items()]
    before = {n: o.as_pointer() for n, o in _objects(guid).items()}
    assert before
    cad_view.build(s, "another terrain")  # (the drawing's key changed: a switch)
    assert {n: o.as_pointer() for n, o in _objects(guid).items()} == before  # kept, not drawn again
    real = cad_view._ground_ids
    monkeypatch.setattr(cad_view, "_ground_ids", lambda session: (*real(session)[:2], (12345,)))
    cad_view.build(s, "a third terrain")  # (the ground under every layer changed)
    after = _objects(guid)
    assert set(after) and not set(o.as_pointer() for o in after.values()) & set(before.values())


def test_a_switch_resolves_each_terrain_once(opened, monkeypatch):  # noqa: F811
    """Fen 261202: switching phases or states hung 10-20 s; the same terrain was worked out again for
    every block of tiles, every list and every drawing. Now each state's terrain is resolved once per
    redraw."""
    from collections import Counter

    from ridge_blender.ridge_core import terrain

    s = opened
    seen = Counter()
    real = terrain._terrain_view
    monkeypatch.setattr(terrain, "_terrain_view", lambda p, sid="base", status="FINISHED": (
        seen.update([(sid, status)]), real(p, sid, status))[1])  # fmt: skip
    s.build_view()
    assert seen and max(seen.values()) == 1, seen


def test_a_plant_with_no_bloom_colour_shows_its_options(opened, capsys):  # noqa: F811
    """0.20.1: a plant kind with no bloom color yet ("") stopped its options showing ("“” isn't a
    color"); now the picker is left as it is and the rest are shown."""
    from ridge_blender import lists

    s = opened
    guid = s.plants.add_plant_kind("Amelanchier", "Shrub")
    lists.sync()
    lists.select("plants", guid)
    lists.sync_options("plants")
    assert "unavailable" not in capsys.readouterr().out
    assert lists.set_option("plants", guid, "BloomColour", (0.9, 0.5, 0.6)) is not False
    assert s.project.model.by_guid(guid) is not None


def test_working_together_in_blender(opened, monkeypatch):  # noqa: F811
    """Fen 261202: Working Together in Blender as in QGIS: someone else with it open, read-only and
    Edit anyway, their save and Get their changes, the conflicts list with Use mine; your name."""
    from ridge_blender.ridge_core import merge as _merge

    try:  # (needs ifcmerge, as the core's merge tests do; GitHub's runs had none and failed)
        _merge.find_ifcmerge()
    except Exception:
        pytest.skip("ifcmerge not available (set RIDGE_IFCMERGE)")
    from ridge_blender import lists
    from ridge_blender.ridge_core import merge, plants, team
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    path = s.project.path
    monkeypatch.setattr(team, "my_name", lambda: "Alex")
    alex = merge.open_project(path)
    merge.edit_anyway(alex)  # (Fen, in this Blender, had it open first)
    oak = plants.plants(alex)[0]
    plants.move_plant(alex, oak, 5.0, 5.0, GradeSampler(alex))
    merge.save(alex)
    assert s.together.team_tick()
    line = s.status_line()
    assert line.text.startswith("Alex saved at") and line.actions[0][0] == "get_changes"
    mine = s.project.model.by_guid(oak.GlobalId)
    plants.move_plant(s.project, mine, -5.0, -5.0, GradeSampler(s.project))
    assert bpy.ops.ridge.status_action(action="get_changes") == {"FINISHED"}
    lists.sync()
    found = lists.items("conflicts")
    print([i.name for i in found])
    [item] = [i for i in found if i.name.startswith(oak.Name)]
    assert "both changed its position" in item.name
    lists.select("conflicts", item.id)
    assert bpy.ops.ridge.list_action(key="conflicts", action="conflict_mine") == {"FINISHED"}
    back = s.project.model.by_guid(oak.GlobalId)
    assert plants.plant_xyz(back)[:2] == pytest.approx((-5.0, -5.0))
    assert len(lists.items("conflicts")) == len(found) - 1
    s.project.read_only = True  # (as when opened while Alex had it open)
    s._team_for = None
    assert s.status_line().text.startswith("Read-only")
    assert bpy.ops.ridge.status_action(action="edit_anyway") == {"FINISHED"} and not s.project.read_only
    bpy.context.window_manager.ridge_your_name = "Fen R"
    monkeypatch.undo()
    assert team.my_name() == "Fen R"
    merge.close(alex)


def test_a_failed_operation_is_an_error_after_refresh(opened):  # noqa: F811
    """Fen 261203: "the terrain operations are failing ... but Im not seeing an error"."""
    s = opened
    s.add_tin("First Grading")  # nothing in it
    with pytest.raises(RuntimeError, match="1 terrain operation failed; the others ran: T1 First Grading"):
        bpy.ops.ridge.refresh()  # (an error report, as a failed Refresh gives)


def test_read_the_drawing_again_draws_what_changed(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261207: "when I would refresh the file using the button the file wasnt refreshing"."""
    from ridge_blender import cad_view, lists
    from ridge_blender.ridge_core import cad

    s = opened
    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    assert bpy.ops.ridge.link_cad(filepath=str(f)) == {"FINISHED"}
    [guid] = [i.id for i in s.cad.cad_items()]

    def reach():
        col = cad_view.layer_collection(guid).collection
        wall = next(o for o in col.objects if o["ridge_cad_layer"] == "L-WALL")
        return max((wall.matrix_world @ v.co).x for v in wall.data.vertices)

    before = reach()
    moved = drawing_json(oe, on)
    moved["OBJECTS"][5]["end"] = [oe + 400, on, 0]
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(moved))
    f.write_bytes(b"AC1032 changed")
    lists.sync()
    lists.select("cad", guid)
    # (Fen 261209: "if the CAD is reloaded, it would keep the same visibility as already set in Ridge", and
    # its layers' line settings)
    link = s.project.model.by_guid(guid)
    cad.set_layer_shown(s.project, link, "L-FENCE", False)
    s.cad.set_cad_layer_option(guid, "L-WALL", "LineLook", "own")
    looks = s.cad.cad_layer_options(guid, "L-WALL")
    assert bpy.ops.ridge.list_action(key="cad", action="cad_reread") == {"FINISHED"}
    assert reach() > before + 100 * s.scale
    assert [i.id for i in s.cad.cad_items()] == [guid] and cad.hidden_layers(s.project.model.by_guid(guid)) == {
        "L-FENCE"
    }
    assert s.cad.cad_layer_options(guid, "L-WALL") == looks
    assert "L-FENCE" not in {o["ridge_cad_layer"] for o in cad_view.layer_collection(guid).collection.objects}


def test_a_drawing_that_changed_is_said_and_read_only_by_hand(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261207: the drawing changed and Refresh didn't show it. Fen 261209: it is said, and read by hand."""
    from ridge_blender import cad_view, lists
    from ridge_blender.ridge_core import cad

    s = opened
    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    assert bpy.ops.ridge.link_cad(filepath=str(f)) == {"FINISHED"}
    [guid] = [i.id for i in s.cad.cad_items()]

    def reach():
        col = cad_view.layer_collection(guid).collection
        wall = next(o for o in col.objects if o["ridge_cad_layer"] == "L-WALL")
        return max((wall.matrix_world @ v.co).x for v in wall.data.vertices)

    before = reach()
    moved = drawing_json(oe, on)
    moved["OBJECTS"][5]["end"] = [oe + 400, on, 0]
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(moved))
    f.write_bytes(b"AC1032 changed")
    # 0.43 (Fen 261209): a drawing that changed is said, in the Refresh's sentence and under the list, and read
    # only by hand ("Read the drawing again")
    s.refresh()
    assert reach() == before
    assert "drawing changed, not read (Site plan)" in s.last_refresh_said
    assert any("has changed since it was read" in t for t in s.cad.cad_messages)
    lists.sync()
    lists.select("cad", guid)
    assert bpy.ops.ridge.list_action(key="cad", action="cad_reread") == {"FINISHED"}
    assert reach() > before + 100 * s.scale


def test_a_drawing_in_one_color(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261207: every CAD line in one color (white at first), with a color picker."""
    from ridge_blender import cad_view, lists
    from ridge_blender.ridge_core import cad

    s = opened
    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    assert bpy.ops.ridge.link_cad(filepath=str(f)) == {"FINISHED"}
    [guid] = [i.id for i in s.cad.cad_items()]

    def colors():
        return {tuple(round(c, 3) for c in o.color[:3]) for o in cad_view.layer_collection(guid).collection.objects}

    assert colors() != {(1.0, 1.0, 1.0)}
    lists.sync()
    lists.select("cad", guid)
    lists.set_option("cad", guid, "OneColor", True)
    assert colors() == {(1.0, 1.0, 1.0)}
    lists.set_option("cad", guid, "OneColorValue", (0.0, 1.0, 0.0))
    assert colors() == {(0.0, 1.0, 0.0)}
    lists.set_option("cad", guid, "OneColor", False)
    assert (0.0, 1.0, 0.0) not in colors()


def test_layers_hidden_in_qgis_stay_hidden_in_blender(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261209 (Site A): "when I save a blender file, it turns on all the CAD Context layers"; "If I
    saved the IFC in QGIS, then blender should inherit the DWG visibility?". The drawing's own record of its
    hidden layers (what QGIS writes) is the only one: Blender kept a second one of its eye clicks, and after
    every rebuild switched on each layer that record didn't know, in the IFC too. And a drawing picked in a
    .blend that is not in this IFC (his diagnostics: "Instance with GlobalId ... not found") stops nothing."""
    from ridge_blender import cad_view, lists
    from ridge_blender.ridge_core import cad

    s = opened
    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    assert bpy.ops.ridge.link_cad(filepath=str(f)) == {"FINISHED"}
    [guid] = [i.id for i in s.cad.cad_items()]
    link = s.project.model.by_guid(guid)
    cad.set_layer_shown(s.project, link, "L-FENCE", False)  # as QGIS's eye writes it: on the drawing alone
    s.build_view()  # (a rebuild, as a Save or a Refresh makes)
    layers = lambda: {o["ridge_cad_layer"] for o in cad_view.layer_collection(guid).collection.objects}  # noqa: E731
    assert cad.hidden_layers(link) == {"L-FENCE"} and layers() == {"L-WALL"}
    # Blender's own eye writes the same record, and nothing else
    lists.sync()
    lists.select("cad", guid)
    lists.sync_list("cad_layers")
    lists.show_item("cad_layers", "L-WALL", False)
    assert cad.hidden_layers(link) == {"L-FENCE", "L-WALL"}
    assert not [k for k in s.view_hidden() if k.startswith("cad_layers:")]
    s.build_view()
    assert cad.hidden_layers(link) == {"L-FENCE", "L-WALL"}
    # a file from before has the second record: it changes nothing
    s.set_item_hidden("cad_layers", "L-HATCH", True)
    lists.show_item("cad_layers", "L-WALL", True)
    s.build_view()
    assert cad.hidden_layers(link) == {"L-FENCE"} and layers() == {"L-WALL"}
    # a drawing picked in the .blend that this IFC doesn't have: said nowhere as an error, nothing stops
    wm = bpy.context.window_manager
    wm.ridge_list_cad[wm.ridge_list_cad_index].ident = "2I2hJV2yb8LgGjqD4Masrd"
    assert lists._items_raw("cad_layers") == [] and lists.shown("cad_layers", "L-WALL") is True
    lists.apply_saved()


def test_a_plain_message_is_reported_as_it_is():
    """Fen 261209 (adding a viewing platform to Entourage + Objects): the message was right ("Select one or
    more objects with geometry ..."), and under it a traceback of Ridge's own: "'str' object has no attribute
    '__traceback__'". What an operator says in words is reported in those words, nothing else."""
    from ridge_blender import ops

    said = []
    op = type("Op", (), {"bl_idname": "ridge.test", "report": lambda self, kind, text: said.append((kind, text))})()
    assert ops._fail(op, "Select one or more objects with geometry") == {"CANCELLED"}
    assert said == [({"ERROR"}, "Select one or more objects with geometry")]
    said.clear()
    assert ops._fail(op, ValueError("no such thing")) == {"CANCELLED"}
    # (0.105.21, Fen 261222: "ValueError: Every species ..."): what Ridge says on purpose, its words alone; a fault
    # in the code keeps its kind
    assert said == [({"ERROR"}, "no such thing")]
    said.clear()
    assert ops._fail(op, RuntimeError("bad")) == {"CANCELLED"}
    assert said == [({"ERROR"}, "RuntimeError: bad")]


def test_terrain_analysis_is_off_in_a_files_first_project(opened):  # noqa: F811
    """Fen 261209: Terrain Analysis off when a new project is made; a file saved with it on keeps it on."""
    from ridge_blender import session as session_mod

    sc = bpy.context.scene
    path, mode = sc["ridge_path"], sc.get("ridge_mode", "standalone")
    sc.ridge_show_grading = True
    session_mod._remember(path, mode)  # (a file that already has its project: as it was saved)
    assert sc.ridge_show_grading is True
    del sc["ridge_path"]
    del sc["ridge_switches_set"]
    session_mod._remember(path, mode)  # the first project in this file
    assert sc.ridge_show_grading is False and sc.ridge_show_operations is True
    sc.ridge_show_grading = True


def test_the_projects_centre_under_its_name_and_for_sun_position(opened, monkeypatch):  # noqa: F811
    """Fen 261209: Sun Position's World > Location "automatically assigned to the center of the project", and the
    coordinates "under general under the filename ... one line that I can copy into Google Maps"."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import session as session_mod
    from ridge_blender import ui

    s = opened
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                          region=SimpleNamespace(width=320), active_object=None)  # fmt: skip
    log = []
    ui.RIDGE_PT_general.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    assert ("label", "Latitude and longitude: save once in QGIS") in [x[:2] for x in log]
    s.project.set_site_latlon(42.3601, -72.5199)  # (as QGIS writes it at a Refresh)
    log.clear()
    ui.RIDGE_PT_general.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    assert ("label", "42.360100, -72.519900") in [x[:2] for x in log]
    assert ("operator", "ridge.copy_latlon") in [x[:2] for x in log]
    assert bpy.ops.ridge.copy_latlon() == {"FINISHED"}
    # (Blender without a window has no clipboard to read back: the copy itself is not checked here)
    sun = SimpleNamespace(latitude=0.0, longitude=0.0)  # (Sun Position's own settings, when it is installed)
    monkeypatch.setattr(type(bpy.context.scene), "sun_pos_properties", sun, raising=False)
    try:
        said = session_mod.place_sun()
        assert (sun.latitude, sun.longitude) == pytest.approx((42.3601, -72.5199), abs=1e-6) and "42.360100" in said
    finally:
        monkeypatch.undo()


def test_a_new_cube_is_added_to_ridge_selected_or_not_and_a_refusal_says_why(opened):  # noqa: F811
    """Fen 261209: adding a viewing platform ("a simple cube that I added") to Entourage + Objects was refused with
    "Select one or more objects with geometry ... that aren't already in Ridge". The object worked on counts when
    nothing is highlighted as selected; what is refused is named, with why."""
    from ridge_blender import entourage
    from ridge_blender.ridge_core import objects as ro

    s = opened
    before = len(ro.mesh_elements(s.project))
    bpy.ops.mesh.primitive_cube_add(size=4.0, location=(10.0, 10.0, 0.0))
    cube = bpy.context.active_object
    cube.name = "Viewing platform"
    for o in bpy.context.selected_objects:
        o.select_set(False)  # (active, not highlighted as selected: clicked elsewhere, or just added)
    assert bpy.context.active_object is cube and not bpy.context.selected_objects
    assert bpy.ops.ridge.add_to_ridge(target="group:entourage") == {"FINISHED"}
    assert len(ro.mesh_elements(s.project)) == before + 1
    # already in Ridge: named, with why
    kept = next(o for o in bpy.data.objects if o.name.startswith("Viewing platform"))
    assert kept.get("ridge_guid")
    said = entourage.refused([kept])
    assert "Viewing platform" in said and "is already in Ridge" in said
    bpy.ops.object.empty_add(location=(0.0, 0.0, 0.0))
    empty = bpy.context.active_object
    assert "has no geometry Ridge can keep" in entourage.refused([empty])
    assert entourage.refused([]).startswith("Nothing is selected")
    bpy.data.objects.remove(empty)


@pytest.mark.skipif(not os.environ.get("RIDGE_SCAN"), reason="set RIDGE_SCAN")
def test_a_point_clouds_points_are_not_kept_in_the_blend(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261209: "Blender files seem to be taking forever to save"; "Why are they in the blend file ...? Are they
    in duplicate?". The cloud's points (in its own file, and thinned in Ridge's cache) were written into the .blend
    as well: 31 of the 65 MB of his file. Left out at each save and back at once; the saved object is marked as not
    drawn yet, so opening the file draws it from the cache."""
    import os
    import shutil
    from pathlib import Path

    from test_blender import SCAN, C

    from ridge_blender import cloud_save

    s = opened
    scan = Path(s.project.path).parent / "barn.copc.laz"
    shutil.copyfile(SCAN, scan)
    s.point_budget = 300_000
    s.add_point_cloud(str(scan), date="2026-10-10", note="Barn", phase="Existing")
    [obj] = [o for o in C("group:surveys").objects if o.get("ridge_kind") == "pointcloud"]
    points = lambda: len(obj.data.points)  # noqa: E731
    assert points() == 300_000 and obj["ridge_budget"] == 300_000
    own = obj.data.name
    # what is written: nothing of the points, and the mark that it is still to be drawn
    assert cloud_save.before_save() == 1
    assert points() == 0 and obj["ridge_budget"] == 0 and bpy.data.pointclouds[own].users == 0
    assert cloud_save.after_save() == 1
    assert points() == 300_000 and obj["ridge_budget"] == 300_000 and obj.data.name == own
    # a real save, with Blender's own handlers: the file is smaller by the points, the open file is as it was
    lean = tmp_path / "lean.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(lean), copy=True)
    assert points() == 300_000 and obj["ridge_budget"] == 300_000
    monkeypatch.setattr(cloud_save, "before_save", lambda: 0)
    full = tmp_path / "full.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(full), copy=True)
    saved = os.path.getsize(full) - os.path.getsize(lean)
    assert saved > 2_000_000, f"only {saved:,} bytes smaller without the points"


def test_the_office_coordinate_system_in_blender_by_the_kept_fit(opened, tmp_path, monkeypatch):  # noqa: F811
    """0.43 (Fen 261209: "Even though its just an inch, I want this perfect not an inch off"): Blender can't
    convert coordinate systems, so the DXF is written in the office's by the fit QGIS kept with the project;
    without one it says so (never a drawing in the wrong system). The box sits in General's DXF rows."""
    import builtins
    import json
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui
    from ridge_blender.ridge_core import cadexport, officecrs
    from ridge_blender.session import SESSION

    real = builtins.__import__

    def no_pyproj(name, *a, **k):
        if name == "pyproj" or name.startswith("pyproj."):
            raise ImportError("No module named 'pyproj'")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pyproj)
    p = SESSION.project
    plain = SESSION.dxf.cad_export(str(tmp_path / "plain.dxf"))
    here = [pt for e in cadexport.read_dxf(plain.path)["entities"] for pt in e["points"]]
    assert here
    other = 26986 if int(p.epsg) != 26986 else 2249
    wm = bpy.context.window_manager
    wm.ridge_office_crs = str(other)  # (typed in the box)
    assert SESSION.office_crs() == str(other) and wm.ridge_office_crs == str(other)
    assert "save the project once in QGIS" in SESSION.office_crs_said()  # (no fit yet: said)
    with pytest.raises(cadexport.CadExportError, match="needs QGIS"):
        SESSION.dxf.cad_export(str(tmp_path / "none.dxf"))
    # the fit QGIS keeps at save (here a plain shift, to check by eye)
    about = [float(p.origin[0]), float(p.origin[1])]
    fit = {"epsg": other, "about": about, "to": [[1.0, 0.0, about[0] + 1000.0], [0.0, 1.0, about[1] + 2000.0]],
           "error": 0.0}  # fmt: skip
    p.set_pset(p.ifc_project, officecrs.PSET, {"OfficeFit": json.dumps(fit)})
    res = SESSION.dxf.cad_export(str(tmp_path / "office.dxf"))
    there = [pt for e in cadexport.read_dxf(res.path)["entities"] for pt in e["points"]]
    assert len(there) == len(here)
    assert there[0][0] == pytest.approx(here[0][0] + 1000.0, abs=1e-6)
    assert there[0][1] == pytest.approx(here[0][1] + 2000.0, abs=1e-6)
    assert res.notes[0].startswith(f"Coordinates are in EPSG:{other}")
    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=wm, region=SimpleNamespace(width=320),
                          active_object=None, view_layer=bpy.context.view_layer)  # fmt: skip
    ui.RIDGE_PT_exports.draw(SimpleNamespace(layout=_Layout(log)), ctx)  # (0.56: with the DXF rows, under Exports)
    assert ("label", "CAD coordinate system (EPSG)") in [x[:2] for x in log]
    wm.ridge_office_crs = ""
    assert SESSION.office_crs() == ""


def test_an_object_whose_element_was_deleted_can_be_added_again(opened):  # noqa: F811
    """Fen 261210 (Blender 5.3): people added to Entourage in Iteration 2, deleted, then added again: "Lowpoly Male
    Walking.046 is already in Ridge" though Entourage + Objects was empty. The objects kept the id of an element the
    open state no longer shows (or the IFC no longer has). Only an object Ridge shows in the open state is in it."""
    from ridge_blender import entourage, view
    from ridge_blender.ridge_core import edits
    from ridge_blender.ridge_core import objects as ro

    s = opened
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(12.0, 12.0, 0.0))
    man = bpy.context.active_object
    man.name = "Lowpoly Male Walking.046"
    assert bpy.ops.ridge.add_to_ridge(target="group:entourage") == {"FINISHED"}
    man = next(o for o in bpy.data.objects if o.name.startswith("Lowpoly Male Walking"))
    guid = man[view.GUID]
    mesh = man.data
    edits.delete(s.project, s.project.model.by_guid(guid), s.sid)  # deleted from the list
    s.build_view()
    man = next((o for o in bpy.data.objects if o.get(view.GUID) == guid), None)
    if man is None:  # (the view let it go: a copy of it with its id, as Fen had)
        man = bpy.data.objects.new("Lowpoly Male Walking.046", mesh)
        man[view.GUID] = guid
    for c in list(man.users_collection):
        c.objects.unlink(man)
    bpy.context.scene.collection.objects.link(man)
    stale = bpy.data.objects.new("Lowpoly Female Walking.001", man.data)
    stale[view.GUID] = "0DSCZmhpX6cfmDxFM6Ozct"  # an id the IFC never had
    bpy.context.scene.collection.objects.link(stale)
    assert entourage.refused([man, stale]).count("is already in Ridge") == 0
    before = len(ro.mesh_elements(s.project))
    for o in bpy.context.selected_objects:
        o.select_set(False)
    man.select_set(True)
    stale.select_set(True)
    assert bpy.ops.ridge.add_to_ridge(target="group:entourage") == {"FINISHED"}
    assert len(ro.mesh_elements(s.project)) == before + 2


def test_a_shape_checked_while_drawing_the_panel_is_not_checked_again(opened, monkeypatch):  # noqa: F811
    """Fen 261210 (his log, 10:10 to 10:14): "While the top bar's status: AttributeError: Writing to ID classes in
    this context is not allowed: Lowpoly Male Walking.046 … error setting Object.ridge_mesh_hash", hundreds of
    times: from a panel's drawing Blender refuses the write that remembers an object's shape is unchanged, so the
    costly comparison ran at every redraw. Remembered elsewhere then: compared once, nothing logged."""
    from ridge_blender import edits, view
    from ridge_blender.ridge_core import objects as ro

    s = opened
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(14.0, 14.0, 0.0))
    man = bpy.context.active_object
    man.name = "Walking"
    assert bpy.ops.ridge.add_to_ridge(target="group:entourage") == {"FINISHED"}
    man = next(o for o in bpy.data.objects if o.name.startswith("Walking"))
    man.data.vertices[0].co.x += 3e-6  # noise: a different hash, the same shape
    man.pop(view.HASH, None)

    def refused(obj, h):  # what Blender does from a panel's draw
        raise AttributeError(f"Writing to ID classes in this context is not allowed: {obj.name}")

    monkeypatch.setattr(edits, "_write_hash", refused)
    n = [0]
    same = ro.same_mesh

    def counted(*a):
        n[0] += 1
        return same(*a)

    monkeypatch.setattr(ro, "same_mesh", counted)
    for _ in range(3):  # three redraws
        assert not s.pending_edits()
    assert n[0] == 1


def test_entourage_opened_from_the_ifc_stays_on_the_ground_as_it_is_moved(opened):  # noqa: F811
    """Fen 261210: "the Entourage objects arent reliably staying stuck to the ground as well as the plants were".
    An object drawn from the IFC (the project opened again, a state switched) didn't carry Follow ground, so moving
    it left it where it was until a Refresh. It does now: moved, it sits on the ground at its origin, its turns kept."""
    import math

    from ridge_blender import view
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(16.0, 16.0, 0.0))
    bpy.context.active_object.name = "Bench"
    assert bpy.ops.ridge.add_to_ridge(target="group:entourage") == {"FINISHED"}
    guid = next(o for o in bpy.data.objects if o.name.startswith("Bench") and o.get(view.GUID))[view.GUID]
    for o in [o for o in bpy.data.objects if o.get(view.GUID) == guid]:
        o.pop("ridge_follow_ground", None)  # as drawn from the IFC before 0.44
    s.build_view()
    bench = next(o for o in bpy.data.objects if o.get(view.GUID) == guid)
    assert bench.get("ridge_follow_ground")
    bench.rotation_euler = (0.1, 0.0, 0.7)  # tipped and turned by hand
    bench.location.x += 6.0 * s.scale
    bpy.context.view_layer.update()  # (the move handler runs)
    s.snap_to_ground([bench])
    g = GradeSampler(s.project).sample([(bench.location.x / s.scale, bench.location.y / s.scale)])[0]
    assert bench.location.z == pytest_approx((g + s.project.origin[2]) * s.scale)
    assert tuple(bench.rotation_euler) == pytest_approx((0.1, 0.0, 0.7)) and not math.isnan(g)


def pytest_approx(v):
    import pytest

    return pytest.approx(v, abs=1e-4)


def test_the_drawings_white_or_black_is_white_in_blender():
    """Fen 261210: "the CAD is set to white but it shows in black" (CAD's colour 7: white on a dark screen, black on
    paper, as QGIS draws it): "draw it literally white" in Blender. Other colours, and a look chosen in Blender,
    stay as they are."""
    from ridge_blender import cad_view

    assert cad_view._white_for_black((0.0, 0.0, 0.0, 1.0)) == (1.0, 1.0, 1.0, 1.0)
    assert cad_view._white_for_black((1.0, 0.0, 0.0, 1.0)) == (1.0, 0.0, 0.0, 1.0)
    assert cad_view._white_for_black((0.2, 0.2, 0.2, 1.0)) == (0.2, 0.2, 0.2, 1.0)
