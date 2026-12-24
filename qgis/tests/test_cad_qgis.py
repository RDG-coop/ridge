"""Linked CAD drawings in QGIS (0.19, Fen 261201): a second list under Context, headed CAD; each
drawing a group of layers under Context, styled by its own layers' looks; hatches and annotations
off at first; its layers switched on and off in the list under its options."""

import math

import pytest

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _h(n):
    return [5, 3, n, n]


def drawing_json(oe, on):
    """A small drawing as LibreDWG gives it, in the map's own coordinates around (oe, on)."""
    return {
        "HEADER": {"INSUNITS": 2},
        "OBJECTS": [
            {"object": "LTYPE", "handle": [0, 1, 30], "name": "HIDDEN",
             "dashes": [{"length": 2.0}, {"length": -1.0}]},
            {"object": "LAYER", "handle": [0, 1, 11], "name": "L-WALL", "flag0": 0, "linewt": 13,
             "color": {"index": 256, "rgb": "c3000001"}},
            {"object": "LAYER", "handle": [0, 1, 12], "name": "L-FENCE", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c2123456"}, "ltype": _h(30)},
            {"object": "LAYER", "handle": [0, 1, 13], "name": "L-HATCH", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c3000003"}},
            {"object": "LAYER", "handle": [0, 1, 14], "name": "L-TEXT", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c3000005"}},
            {"object": "BLOCK_HEADER", "handle": [0, 1, 1], "name": "*Model_Space",
             "entities": [_h(100), _h(101), _h(104), _h(105), _h(106)]},
            {"entity": "LINE", "handle": [0, 3, 100], "layer": _h(11), "start": [oe, on, 0], "end": [oe + 40, on, 0]},
            {"entity": "LWPOLYLINE", "handle": [0, 3, 101], "layer": _h(12), "flag": 0,
             "points": [[oe, on + 20], [oe + 40, on + 20], [oe + 40, on + 40]], "bulges": []},
            {"entity": "HATCH", "handle": [0, 3, 104], "layer": _h(13), "paths": [{"polyline_paths": [
                {"point": [oe, on]}, {"point": [oe + 10, on]}, {"point": [oe + 10, on + 10]}]}]},
            {"entity": "TEXT", "handle": [0, 3, 105], "layer": _h(14), "ins_pt": [oe + 5, on + 5], "height": 3.0,
             "rotation": math.pi / 2, "text_value": "PATIO"},
            {"entity": "CIRCLE", "handle": [0, 3, 106], "layer": _h(11), "center": [oe + 60, on, 0], "radius": 5.0},
        ],
    }  # fmt: skip


def _link(s, tmp_path, monkeypatch):
    from ridge_qgis.ridge_core import cad

    oe, on, _ = s.project.origin
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(drawing_json(oe, on)))
    f = tmp_path / "Site plan.dwg"
    f.write_bytes(b"AC1032")
    guid = s.cad.link_cad(f)
    s.load_layers()
    return guid


def test_a_linked_drawing_shows_as_context_with_its_layers(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis import cad_layers
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    assert panel.section("context").rows == ("context", "slot:rasters", "cad")  # (0.105.28: QGIS Rasters)
    guid = _link(s, tmp_path, monkeypatch)
    d.refresh_ui()
    lst = d.lists["cad"]
    assert [i.name for i in lst.provider.items()] == ["Site plan"]
    assert "read (" in d.cad_note.text()  # what reading it found, under the list
    g = cad_layers.find_group(guid)
    assert g is not None and g.name() == "CAD: Site plan" and g.parent().name() == "Context"
    lines = s.layer(f"cad:{guid}:lines")
    assert lines is not None and lines.featureCount() == 2  # L-WALL and L-FENCE
    assert s.layer(f"cad:{guid}:hatch") is None and s.layer(f"cad:{guid}:annotations") is None  # off at first
    kept = lines.renderer().categories()  # (kept: each symbol belongs to its category)
    cats = {c.label(): c.symbol() for c in kept}  # (one per look of a drawing layer, named after it)
    assert cats["L-WALL"].color().name() == "#ff0000" and cats["L-WALL"].width() == 0.6  # its lineweight
    fence = cats["L-FENCE"].symbolLayer(0)
    assert fence.useCustomDashPattern() and list(fence.customDashVector()) == [2.0, 1.0]  # its linetype
    assert s.pending_edits() == {}  # (display only: never edits waiting for a Refresh)
    # its options: hatches and annotations on
    v = lst.provider.options(guid)
    assert [f.key for f, _v in v.fields][:3] == [
        "KeepBelow",
        "ShowHatches",
        "ShowAnnotations",
    ] and v.sublist == "cad_layers"
    lst.provider.set_option(guid, "ShowHatches", True)
    lst.provider.set_option(guid, "ShowAnnotations", True)
    assert s.layer(f"cad:{guid}:hatch").featureCount() == 1
    notes = s.layer(f"cad:{guid}:annotations")
    assert [f["text"] for f in notes.getFeatures()] == ["PATIO"] and notes.labelsEnabled()
    # its own layers: one switched off
    sub = lst.provider.sublist(guid, "cad_layers")
    items = {i.id: i for i in sub.items()}
    assert set(items) == {"L-FENCE", "L-HATCH", "L-TEXT", "L-WALL"} and items["L-WALL"].note == "#ff0000"
    sub.set_shown("L-WALL", False)
    assert [f["layer"] for f in s.layer(f"cad:{guid}:lines").getFeatures()] == ["L-FENCE"]
    assert not {i.id: i for i in sub.items()}["L-WALL"].shown
    # the drawing's eye: its group
    lst.provider.set_shown(guid, False)
    assert not cad_layers.find_group(guid).itemVisibilityChecked() and s.item_hidden("cad", guid)
    # saved and opened again: still linked, as it was
    s.save()
    s.open(s.project.path)
    assert [i.id for i in s.cad.cad_items()] == [guid] and s.layer(f"cad:{guid}:hatch") is not None
    # unlinked
    lst.provider.remove(guid)
    assert cad_layers.find_group(guid) is None and not s.cad.cad_items()
    assert not [r for r in s.layers if r.startswith("cad:")]
    assert (tmp_path / "Site plan.dwg").read_bytes() == b"AC1032"  # never written


def test_blender_line_look_of_a_context_layer(session):  # noqa: F811
    """Fen 261201: how Blender draws a layer, set under the layer's options: QGIS's style, or its own."""
    from ridge_qgis.ridge_core import layerstyles as ls

    s = session
    d = _panel(s)
    d.refresh_ui()
    prov = d.lists["context"].provider
    name = prov.items()[0].id
    s.store_layer_styles()
    v = prov.options(name)
    keys = [f.key for f, _v in v.fields]
    assert (
        keys == ["KeepBelow", "AlwaysAbove", "LineLook", "LineColour", "LineWidth", "LineDash", "DrapeEvery"]
        and dict((f.key, val) for f, val in v.fields)["LineLook"] == "qgis"
    )
    prov.set_option(name, "LineLook", "own")
    prov.set_option(name, "LineColour", "#00ff00")
    prov.set_option(name, "LineDash", "dash")
    look, own = ls.line_look(s.project, f"context:{name}")
    assert own and look.line[:3] == (0.0, 1.0, 0.0) and look.dash == (3.0, 1.5)
    s.store_layer_styles()  # QGIS saves its style again: Blender's own kept
    assert ls.line_look(s.project, f"context:{name}")[1]
    prov.set_option(name, "LineLook", "qgis")
    assert not ls.line_look(s.project, f"context:{name}")[1]


def test_a_new_iteration_can_start_empty(session):  # noqa: F811
    """Fen 261201: [Empty] last in Based on: the new iteration has none of the phase's plants."""
    from ridge_qgis.ridge_core import panel

    s = session
    n = s.layer("plants").featureCount()
    assert n > 0
    s.new_state("Clean slate", panel.EMPTY_STATE)
    assert s.state_name() == "Clean slate" and s.layer("plants").featureCount() == 0


def test_a_drawings_layers_keep_what_you_set_in_qgis(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261201: "can we save the updated view settings in QGIS so it doesnt reset them each time":
    a color changed by hand and the drawing's group switched off stay so through a reload, a
    re-read and reopening the project."""
    from ridge_qgis import cad_layers

    s = session
    guid = _link(s, tmp_path, monkeypatch)
    lines = s.layer(f"cad:{guid}:lines")
    from qgis.PyQt.QtGui import QColor

    r = lines.renderer().clone()
    cats = r.categories()  # (kept: each symbol belongs to its category)
    wall = next(i for i, c in enumerate(cats) if c.label() == "L-WALL")
    sym = cats[wall].symbol().clone()
    sym.setColor(QColor("#00aa00"))
    r.updateCategorySymbol(wall, sym)
    lines.setRenderer(r)
    cad_layers.find_group(guid).setItemVisibilityChecked(False)

    def wall_colour():
        lyr = s.layer(f"cad:{guid}:lines")
        cats = lyr.renderer().categories()
        return next(c.symbol().color().name() for c in cats if c.label() == "L-WALL")

    s.load_layers()
    assert wall_colour() == "#00aa00" and not cad_layers.find_group(guid).itemVisibilityChecked()
    s.cad.reread_cad(guid)  # the drawing read again (unchanged looks)
    s.load_layers()
    assert wall_colour() == "#00aa00"
    s.save()
    s.open(s.project.path)
    assert wall_colour() == "#00aa00" and not cad_layers.find_group(guid).itemVisibilityChecked()


def test_lines_with_their_own_lineweight_and_width_in_qgis(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261201: a line's own lineweight and a polyline's width shown in QGIS."""
    from ridge_qgis.ridge_core import cad

    s = session
    oe, on, _ = s.project.origin
    d = drawing_json(oe, on)
    d["OBJECTS"][5]["entities"].append(_h(107))
    d["OBJECTS"].append({"entity": "LWPOLYLINE", "handle": [0, 3, 107], "layer": _h(11), "flag": 0,
                         "const_width": 0.5, "points": [[oe, on + 60], [oe + 40, on + 60]], "bulges": [],
                         "linewt": 11, "color": {"index": 3}})  # fmt: skip
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(d))
    f = tmp_path / "W.dwg"
    f.write_bytes(b"AC1032")
    guid = s.cad.link_cad(f)
    s.load_layers()
    lyr = s.layer(f"cad:{guid}:lines")
    cats = lyr.renderer().categories()
    walls = [c for c in cats if c.label() == "L-WALL"]
    assert len(walls) == 2  # the layer's look, and the green polyline's own
    wide = next(c.symbol() for c in walls if c.symbol().color().name() == "#00ff00")
    from qgis.core import Qgis

    assert wide.width() == 0.5 and wide.symbolLayer(0).widthUnit() == Qgis.RenderUnit.MapUnits


def test_balance_within_box_from_the_analysis(session):  # noqa: F811
    """Fen 261202: Balance within box with everything it needs inside its own section (the box's
    status, Set balance box, Balance within box); four tries in Terrain Operations, only the first
    switched on and shown. Also: a button inside a section is drawn there, not with the list's."""
    import shapely
    from qgis.PyQt.QtWidgets import QLabel, QPushButton
    from test_session import PAD, _draw_pad

    from ridge_qgis.ridge_core import operations, panel

    s = session
    _draw_pad(s, 958.0)
    oe, on, _ = s.project.origin
    x0, y0, x1, y1 = PAD
    local = shapely.transform(shapely.box(x0 - 30, y0 - 30, x1 + 30, y1 + 30), lambda c: c - [oe, on])
    guid = s.analyses.add_analysis("Flood", local)
    d = _panel(s)
    lst = d.lists["analyses"]
    prov = lst.provider
    full = s.analyses.analysis_options(guid)
    groups = {f.key: f.group for f, _v in full.fields}
    assert {groups[k] for k in ("within_smooth", "within_variety", "bal_box_note", "bal_box_from",
                                "balance_within", "balance_preview")} == {panel.BALANCE_GROUP}  # fmt: skip
    # 0.22 (Fen 261203): Balance Cut and Fill Volumes is its own sub-section, not under the list
    view = prov.options(guid)
    assert not {f.group for f, _v in view.fields} & {panel.BALANCE_GROUP}
    assert not {b for b, _ in view.buttons} & {"set_balance_box", "balance_within", "supply_from_box", "set_area"}
    assert {"area_from", "baseline_from"} <= {f.key for f, _v in view.fields}  # (pulldowns, not buttons)
    assert dict(next(f for f, _v in full.fields if f.key == "within_direction").choices)["both"]
    lst.select_id(guid)
    from qgis.PyQt.QtWidgets import QApplication

    QApplication.processEvents()

    def shown(kind, name):  # (the form on screen: earlier ones wait for the event loop to delete them)
        def live(w):
            while w is not None and w is not d.balance_box:
                if w.isHidden():
                    return False
                w = w.parentWidget()
            return True

        return next(w for w in d.balance_box.findChildren(kind, name) if live(w))

    assert shown(QPushButton, "ridge_button_balance_within")  # inside Balance Cut and Fill Volumes
    assert "Flood" in shown(QLabel, "ridge_balance_uses").text()
    assert "No box yet" in shown(QLabel, "ridge_note_bal_box_note").text()
    prov._selected_geometry = lambda kinds: local
    prov.set_option(guid, "bal_box_from", panel.FROM_SELECTION)  # Box: From selection
    QApplication.processEvents()
    assert "Box set" in shown(QLabel, "ridge_note_bal_box_note").text()
    before = len(operations.operations(s.project, s.sid))
    prov.action(guid, "balance_within")
    new = operations.operations(s.project, s.sid)[before:]
    text = d.logview.toPlainText()
    assert len(new) == 4, text
    assert [operations.enabled(s.project, op, s.sid) for op in new] == [True, False, False, False]
    assert {operations.kind(op) for op in new} == {"balance"}  # (worked out at Refresh, Fen 261202)
    assert "Four tries added" in text and "smoothed" in text
    items = {it.id: it for it in d.lists["operations"].provider.items()}
    assert all(items[op.GlobalId].shown is None for op in new)  # (no layers of their own: no eye)
    prov.action(guid, "balance_within")  # again: replaces them
    assert len(operations.operations(s.project, s.sid)) == before + 4
    prov.action(guid, "balance_preview")
    assert "The four tries: a PDF" in d.logview.toPlainText()
    assert panel.LABELS["balance_within"] == "Balance within box"


def test_several_selected_items_eye_and_bin_together(session, monkeypatch):  # noqa: F811
    """Fen 261202: "in a list if multiple items are selected and I hit the trash Icon, it should
    delete all three"; "if I select a number of the list items and click the eyeball, all should turn
    on or off". One question for the lot. The eye doesn't rebuild the options (snappier)."""
    import shapely
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QAbstractItemView, QMessageBox

    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import analysis

    s = session
    guids = [s.analyses.add_analysis(f"A{n}", shapely.box(n * 10, 0, n * 10 + 5, 5)) for n in range(3)]
    d = _panel(s)
    lst = d.lists["analyses"]
    lst.refresh()
    assert lst.tree.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection
    rows = {lst.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole): lst.tree.topLevelItem(k)
            for k in range(lst.tree.topLevelItemCount())}  # fmt: skip
    lst.tree.clearSelection()
    for g in guids[:2]:
        rows[g].setSelected(True)
    rebuilt = []
    monkeypatch.setattr(lst, "_selected", lambda sync=True: rebuilt.append(1))
    lst._clicked(rows[guids[0]], 2)
    shown = {it.id: it.shown for it in lst.provider.items()}
    assert not shown[guids[0]] and not shown[guids[1]] and shown[guids[2]]
    assert not rebuilt  # (only the list's rows redrawn)
    monkeypatch.undo()
    rows = {lst.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole): lst.tree.topLevelItem(k)
            for k in range(lst.tree.topLevelItemCount())}  # fmt: skip
    lst.tree.clearSelection()
    for g in guids[:2]:
        rows[g].setSelected(True)
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)  # fmt: skip
    lst._remove()
    assert asked == ["Remove these 2 items?"]
    left = [x.guid for x in analysis.AnalysisDefinition.all(s.project)]
    assert left == [guids[2]]
    assert panel_qt._CONFIRMED == [False]


def test_context_layers_under_their_own_qgis_caret(session):  # noqa: F811
    """Fen 261202: "could the top main list have a carrot too, under the heading QGIS" (as CAD)."""
    from qgis.gui import QgsCollapsibleGroupBox

    d = _panel(session)
    box = d.findChild(QgsCollapsibleGroupBox, "ridge_section_context")
    assert box is not None and box.title() == "QGIS"
    assert d.lists["context"].parent() is box
    assert d.findChild(QgsCollapsibleGroupBox, "ridge_section_cad").title() == "CAD"


def test_the_plants_bin_removes_a_plant(session, monkeypatch):  # noqa: F811
    """Fen 261202: "In the plants list, the delete plants doesnt work when pressing that trash icon".
    The bin removes the plant's plants in this state (one question), and the plant itself when
    nothing else uses it; a plant still in another state stays in the list."""
    from qgis.PyQt.QtWidgets import QMessageBox

    from ridge_qgis.ridge_core import plants, states
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    guid = s.plants.add_plant_kind("Acer rubrum", "Tree")
    kind = s.project.model.by_guid(guid)
    oe, on, _ = s.project.origin
    grade = GradeSampler(s.project, s.sid)
    for k in range(3):
        plants.place_plant(s.project, kind, 10.0 * k, 0.0, grade, sid=s.sid)
    s.plants.plant_browser.open_all = True  # (0.29: the list starts with only the types)
    d = _panel(s)
    lst = d.lists["plants"]
    lst.refresh()
    lst.select_id(guid)
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)  # fmt: skip
    lst._remove()
    assert asked == ["Remove Acer rubrum and its 3 plants in this iteration?"]
    assert guid not in {it.id for it in lst.provider.items()}
    assert not [p for p in plants.plants(s.project) if (p.Name or "").startswith("Acer rubrum")]
    assert "3 plants removed, and the plant from the list" in d.logview.toPlainText()
    # a plant whose plants are in another state too: its plants here go, it stays
    guid2 = s.plants.add_plant_kind("Quercus alba", "Tree")
    kind2 = s.project.model.by_guid(guid2)
    plants.place_plant(s.project, kind2, 0.0, 10.0, grade, sid=s.sid)
    other = s.new_state("Option B")
    plants.place_plant(s.project, kind2, 5.0, 10.0, GradeSampler(s.project, other), sid=other)
    s.set_state(states.base_of_state(s.project, other))
    said = s.plants.remove_plant_kind(guid2)
    assert said.startswith("1 plant removed; the plant stays in the list")


def test_a_redraw_resolves_each_terrain_once(session, monkeypatch):  # noqa: F811
    """Fen 261202: switching phases or states was slow; the same terrain was worked out again and again
    (each layer, each list). Now each state's terrain is resolved once per redraw."""
    from collections import Counter

    from ridge_qgis.ridge_core import terrain

    seen = Counter()
    real = terrain._terrain_view
    monkeypatch.setattr(terrain, "_terrain_view", lambda p, sid="base", status="FINISHED": (
        seen.update([(sid, status)]), real(p, sid, status))[1])  # fmt: skip
    session.load_layers()
    assert seen and max(seen.values()) == 1, seen


def test_working_together_read_only_their_save_and_conflicts(session, monkeypatch):  # noqa: F811
    """Fen 261202: who else has the IFC open (one small file per person beside it), opened read-only
    when someone else has it open (Edit anyway), their save announced with Get their changes, and
    conflicts flagged and listed with Use mine / Keep theirs."""
    from ridge_qgis.ridge_core import merge as _merge

    try:  # (needs ifcmerge, as the core's merge tests do; GitHub's runs had none and failed)
        _merge.find_ifcmerge()
    except Exception:
        pytest.skip("ifcmerge not available (set RIDGE_IFCMERGE)")
    from qgis.PyQt.QtWidgets import QMessageBox

    from ridge_qgis.ridge_core import merge, plants, team
    from ridge_qgis.ridge_core.sampling import GradeSampler
    from ridge_qgis.session import RidgeSession

    s = session
    path = s.project.path
    s.close()  # (the fixture's own session: only Alex and Fen here)
    monkeypatch.setattr(team, "my_name", lambda: "Alex")
    alex = merge.open_project(path)  # (Alex, in another app)
    monkeypatch.setattr(team, "my_name", lambda: "Fen")
    fen = RidgeSession(log=lambda *a: None)
    fen.open(path)
    d = _panel(fen)
    line = fen.status_line()
    assert line.text.startswith("Read-only: Alex in") and [a for a, *_ in line.actions] == ["edit_anyway"]
    assert "Alex" in d.team_label.text() and d.name_edit.text() == "Fen"
    d._status_action("edit_anyway")
    assert not fen.project.read_only
    # both move the same plant; Alex saves first
    oak = plants.plants(alex)[0]
    plants.move_plant(alex, oak, 5.0, 5.0, GradeSampler(alex))
    merge.save(alex)
    fen.together.team_tick()
    line = fen.status_line()
    assert line.text.startswith("Alex saved at") and ("get_changes", "Get their changes") == line.actions[0][:2]
    mine = fen.project.model.by_guid(oak.GlobalId)
    plants.move_plant(fen.project, mine, -5.0, -5.0, GradeSampler(fen.project))
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[2]))
    d._status_action("get_changes")
    assert told and "Theirs was kept" in told[0]  # flagged in the moment
    lst = d.lists["conflicts"]
    lst.refresh()
    [item] = lst.provider.items()
    assert "you and they both changed its position" in item.name and item.info == "Alex"
    lst.provider.action(item.id, "conflict_mine")
    back = fen.project.model.by_guid(oak.GlobalId)
    assert plants.plant_xyz(back)[:2] == pytest.approx((-5.0, -5.0))  # yours put back
    assert lst.provider.items() == []
    fen.close()
    merge.close(alex)


def test_a_choice_in_the_status_line_opens_no_loose_window(session, monkeypatch):  # noqa: F811
    """0.21: a status line with a choice (Recover, Edit anyway) opened its details, which since 0.18
    sit in no layout: a loose window of their own, and QGIS crashed on quitting."""
    from ridge_qgis.ridge_core.panel import StatusLine

    monkeypatch.setattr(type(session), "status_line",
                        lambda self, *a, **k: StatusLine("warning", "Read-only", ["d"], [("edit_anyway", "Edit", "")]))  # fmt: skip
    d = _panel(session)
    assert not d.status_details.isVisible() and d.badges["general"].notice.actions


def test_read_the_drawing_again_shows_what_changed(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261207: "Under context, CAD... the files were loading well, but when I would refresh the file using the
    button the file wasnt refreshing." The drawing changed on disk; Read the drawing again: the map shows it."""
    from ridge_qgis import cad_layers
    from ridge_qgis.ridge_core import cad

    s = session
    guid = _link(s, tmp_path, monkeypatch)
    oe, on, _ = s.project.origin
    d = _panel(s)

    def extents():
        lyr = s.layer(cad_layers.role(guid, cad.LINES))
        return [f.geometry().boundingBox().xMaximum() for f in lyr.getFeatures()]

    before = max(extents())
    moved = drawing_json(oe, on)
    moved["OBJECTS"][6]["end"] = [oe + 400, on, 0]  # (a wall drawn much longer in the drawing)
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(moved))
    (tmp_path / "Site plan.dwg").write_bytes(b"AC1032 changed")
    d.lists["cad"].provider.action(guid, "cad_reread")
    assert max(extents()) > before + 100


def test_a_drawing_that_changed_is_said_and_read_only_by_hand(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261207: the drawing changed and Refresh didn't show it. Fen 261209: it is said, and read by hand."""
    from ridge_qgis import cad_layers
    from ridge_qgis.ridge_core import cad

    s = session
    guid = _link(s, tmp_path, monkeypatch)
    oe, on, _ = s.project.origin

    def reach():
        lyr = s.layer(cad_layers.role(guid, cad.LINES))
        return max(f.geometry().boundingBox().xMaximum() for f in lyr.getFeatures())

    before = reach()
    s.refresh()
    assert "drawing" not in s.last_refresh_said  # (unchanged: not read again)
    moved = drawing_json(oe, on)
    moved["OBJECTS"][6]["end"] = [oe + 400, on, 0]
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(moved))
    (tmp_path / "Site plan.dwg").write_bytes(b"AC1032 changed")
    # 0.43 (Fen 261209: "I wouldnt want it to read automatically if the file itself changed, just a note saying so
    # and I would manually choose to refresh"): said, in the Refresh's sentence and under the list; not read
    s.refresh()
    assert reach() == before
    assert "drawing changed, not read (Site plan)" in s.last_refresh_said
    assert any("has changed since it was read" in t for t in s.cad.cad_messages)
    s.cad.reread_cad(guid)  # Read the drawing again, by hand
    s.load_layers()
    assert reach() > before + 100
    s.refresh()
    assert "drawing" not in s.last_refresh_said


def test_a_drawing_in_one_color(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261207: "an optional override ... makes all the CAD lines the same color, and have a color picker
    ... with white being the default"."""
    from ridge_qgis import cad_layers
    from ridge_qgis.ridge_core import cad, panel

    s = session
    guid = _link(s, tmp_path, monkeypatch)
    d = _panel(s)
    keys = [f.key for f, _v in s.cad.cad_options(guid).fields]
    assert keys.index("OneColor") == keys.index("ShowAnnotations") + 1  # (under Show annotations)
    assert dict((f.key, v) for f, v in s.cad.cad_options(guid).fields)["OneColorValue"] == "#ffffff"
    assert panel.LABELS.get("cad_reread")

    def colors():
        lyr = s.layer(cad_layers.role(guid, cad.LINES))
        return {c.symbol().color().name() for c in lyr.renderer().categories()}

    assert colors() != {"#ffffff"}
    d.lists["cad"].provider.set_option(guid, "OneColor", True)
    assert colors() == {"#ffffff"}
    d.lists["cad"].provider.set_option(guid, "OneColorValue", "#00ff00")
    assert colors() == {"#00ff00"}
    d.lists["cad"].provider.set_option(guid, "OneColor", False)
    assert "#00ff00" not in colors()


def test_context_is_drawn_beneath_the_design_unless_unticked(session):  # noqa: F811
    """Fen 261210: "context layers (QGIS and CAD) should always show beneath IFC elements, so that the IFC elements
    are never invisible below Context. This could also be a toggle check box for each context type"."""
    from qgis.core import QgsProject

    from test_session import _panel

    s = session
    d = _panel(s)
    s.load_layers()
    root = QgsProject.instance().layerTreeRoot()
    order = [lyr.customProperty("ridge/role") or "" for lyr in root.customLayerOrder()]
    ctx = [k for k, r in enumerate(order) if r.startswith("context:")]
    own = [k for k, r in enumerate(order) if r in ("plants", "hardscape", "areas", "linears")]
    assert ctx and own and max(own) < min(ctx)  # every context layer under Ridge's own
    terrain = [k for k, r in enumerate(order) if r.startswith("terrain:")]
    assert not terrain or max(ctx) < min(terrain)  # and over the terrain
    name = order[ctx[0]].split(":", 1)[1]
    keys = [f.key for f, _v in d.lists["context"].provider.options(name).fields]
    assert keys[0] == "KeepBelow"
    d.lists["context"].provider.set_option(name, "KeepBelow", False)  # unticked: its own place again
    order2 = [lyr.customProperty("ridge/role") or "" for lyr in root.customLayerOrder()]
    assert order2 != order
    d.lists["context"].provider.set_option(name, "KeepBelow", True)
    # 0.105.23 (Fen 261222: "a toggle to 'always show above' ... it would always draw at the top of the order"):
    # over Ridge's own layers, whatever Beneath the design says; unticked, under them again
    d.lists["context"].provider.set_option(name, "AlwaysAbove", True)
    top = [lyr.customProperty("ridge/role") or "" for lyr in root.customLayerOrder()]
    mine = [k for k, r in enumerate(top) if r in ("plants", "hardscape", "areas", "linears")]
    assert top.index(f"context:{name}") < min(mine)
    d.lists["context"].provider.set_option(name, "AlwaysAbove", False)
    assert [lyr.customProperty("ridge/role") or "" for lyr in root.customLayerOrder()] == order
    # 0.105.26 (Fen 261222: "a draw order list for major elements ... terrain would be at the bottom, then hardscape,
    # then contours lines, then plants and objects over the contours and buildings would be at the top"): the layers
    # are in the project's draw order; Contours moved up in Interface › Draw order go over the plants
    from ridge_qgis.ridge_core import draworder

    def place(role_start):
        now = [lyr.customProperty("ridge/role") or "" for lyr in root.customLayerOrder()]
        return [k for k, r in enumerate(now) if r.startswith(role_start)]

    cont, plants_at, paving = place("contours:"), place("plants"), place("hardscape")
    assert cont and plants_at and max(plants_at) < min(cont)  # (plants drawn over the contours: listed before them)
    assert not paving or max(cont) < min(paving)  # (and the contours over the hardscape)
    # (0.105.48: the standard list, its arrows)
    assert "contours" in [it.id for it in d.lists["draw_order"].provider.items()]
    d.lists["draw_order"].provider.move("contours", -1)
    assert draworder.over(s.project, "contours", "planting") and max(place("contours:")) < min(place("plants"))
    d.lists["draw_order"].provider.move("contours", 1)
    assert draworder.order(s.project) == list(draworder.DEFAULT)


def test_a_qgis_raster_layer_is_draped_on_ridges_ground(session, site_layers):  # noqa: F811
    """0.105.28 (Fen 261222: "raster context ... draped on the terrain? ... say in Context theres another carrot menu
    after QGIS called QGIS Rasters"). Context › QGIS Rasters lists the QGIS project's raster layers that are not
    Ridge's own; ticking one writes a picture of it, as QGIS draws it, into Ridge Files › Rasters and keeps a line
    about it in the project (the ground it covers, within the site); Update pictures makes it again; unticking
    takes it off and leaves the picture's file."""
    from pathlib import Path

    from qgis.core import QgsProject, QgsRasterLayer
    from qgis.PyQt.QtGui import QImage
    from qgis.PyQt.QtWidgets import QCheckBox

    from ridge_qgis.ridge_core import ctxrasters

    s = session
    dem, _vecs = site_layers
    aerial = QgsRasterLayer(dem.source(), "Aerial")
    assert aerial.isValid()
    QgsProject.instance().addMapLayer(aerial)
    d = _panel(s)
    d.show_rasters()
    names = [c.text() for c in d.rasters_box.findChildren(QCheckBox)]
    assert "Aerial" in names and not any(n.startswith(("Existing", "Finished")) for n in names)  # (not Ridge's own)
    box = d.findChild(QCheckBox, "ridge_raster_Aerial")
    assert not box.isChecked() and s.raster_rows() == []
    d.drape_raster("Aerial", True)
    (r,) = s.raster_rows()
    assert r["name"] == "Aerial" and r["found"] and not r["hidden"]
    path = ctxrasters.path_of(s.project, r)
    assert path.parent.name == "Rasters" and path.parent.parent.name == "Ridge Files" and path.suffix == ".png"
    img = QImage(str(path))
    assert (
        max(img.width(), img.height()) == ctxrasters.MAX_PIXELS
        and img.pixelColor(img.width() // 2, img.height() // 2).alpha() == 255
    )
    x0, y0, x1, y1 = r["bounds"]
    assert x1 - x0 > 100 and y1 - y0 > 100 and abs((x1 - x0) / (y1 - y0) - img.width() / img.height()) < 0.01
    assert d.findChild(QCheckBox, "ridge_raster_Aerial").isChecked()
    stamp = Path(path).stat().st_mtime_ns
    assert d.update_rasters() == 1 and Path(path).stat().st_mtime_ns >= stamp and len(s.raster_rows()) == 1
    QgsProject.instance().removeMapLayer(aerial.id())
    d.show_rasters()  # (its layer gone from QGIS: still listed, and said)
    assert any("not in this QGIS project" in c.text() for c in d.rasters_box.findChildren(QCheckBox))
    d.drape_raster("Aerial", False)
    assert s.raster_rows() == [] and Path(path).exists()
