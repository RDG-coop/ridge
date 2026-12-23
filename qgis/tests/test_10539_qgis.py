"""0.105.39 in QGIS: what a plan cuts through is filled; a building of parts apart has an outline for each."""

import os

import numpy as np
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _box(x, y, w, h, z0, z1):
    v = np.array([[x, y, z0], [x + w, y, z0], [x + w, y + h, z0], [x, y + h, z0],
                  [x, y, z1], [x + w, y, z1], [x + w, y + h, z1], [x, y + h, z1]], float)  # fmt: skip
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    return v, f


def test_walls_a_plan_cuts_are_filled_and_two_decks_have_two_outlines(session):  # noqa: F811
    """Fen 261223: "the floor plan of the architects provided building is doubling when I turn on Plan mode" (a
    wall cut through is its two faces and its ends: heavy lines alone read as every wall twice; filled, it is a
    wall); and "if there are two separate decks, the outline should show two separate decks"."""
    from test_session import CX, CY

    from ridge_qgis.ridge_core import structures
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    d = _panel(s)
    d.refresh_ui()
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z0 = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    house = structures.new_building(p, "House")
    # four walls, each a solid half a foot thick, round a room 20 by 14
    for k, (x, y, w, h) in enumerate(((0, 0, 20, 0.5), (0, 13.5, 20, 0.5), (0, 0.5, 0.5, 13), (19.5, 0.5, 0.5, 13))):
        structures.make_part(p, house, "WALL", f"Wall {k + 1}", *_box(cx - 10 + x, cy - 7 + y, w, h, z0 - 1, z0 + 9))
    decks = structures.new_building(p, "Decks")
    structures.make_part(p, decks, "SLAB", "Deck 1", *_box(cx + 14, cy - 7, 8, 6, z0 + 1.0, z0 + 1.5))
    structures.make_part(p, decks, "SLAB", "Deck 2", *_box(cx + 14, cy + 4, 8, 6, z0 + 1.0, z0 + 1.5))
    s.load_layers()
    # the Decks' outline: two shapes, not one round both
    lyr = s.layer("buildings")
    (deck,) = [f for f in lyr.getFeatures() if f["ridge_guid"] == decks.GlobalId]
    g = deck.geometry()
    assert g.isMultipart() and len(g.asMultiPolygon()) == 2 and abs(g.area() - 96.0) < 0.5
    # the plan through the walls: each wall's cut a closed line, filled by the style
    corners = [p.to_map_xy(cx - 30, cy - 20), p.to_map_xy(cx + 30, cy - 20), p.to_map_xy(cx + 30, cy + 20),
               p.to_map_xy(cx - 30, cy + 20)]  # fmt: skip
    ident = d._kept_drawn("plans", "plan_draw", corners)
    d.lists["plans"].provider.set_option(ident, "Elevation", float(p.origin[2] + z0 + 4.0))
    cut = s.layer("plan_cut")
    walls = [f for f in cut.getFeatures() if f["kind"] == "building"]
    assert len(walls) == 4
    for f in walls:
        line = f.geometry().asPolyline() if not f.geometry().isMultipart() else f.geometry().asMultiPolyline()[0]
        assert line[0] == line[-1]  # (closed: a wall's cut, round)
    kept = cut.renderer().categories()  # (kept: each symbol belongs to its category)
    by = {c.value(): c.symbol() for c in kept}
    assert by["building"].symbolLayerCount() == 2 and by["hardscape"].symbolLayerCount() == 2
    assert by["ground"].symbolLayerCount() == 1  # (a line: nothing to fill)
    assert by["building"].symbolLayer(0).layerType() == "GeometryGenerator"
    if os.environ.get("RIDGE_LOOK_DIR"):
        from test_10536_qgis import _render

        _render(s, [cut, lyr]).save(os.path.join(os.environ["RIDGE_LOOK_DIR"], "qgis-plan.png"))


def test_bring_in_all_brings_the_buildings_and_the_trees(session, tmp_path):  # noqa: F811
    """Fen 261223: "Import > Ridge points, before the bring in trees and buildings, can you add a bring in all
    button": the first of the three, and it does both."""
    from qgis.PyQt.QtCore import QSettings

    from ridge_qgis.ridge_core import fromscan, panel
    from ridge_qgis.ridge_core.fromscan_sample import sample

    s = session
    QSettings().remove("ridge/scan_file")
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_pcc.gpkg", oe - 150, on - 150, oz)
    d = _panel(s)
    d.refresh_ui()
    assert list(d.scan_btns)[:3] == ["all", "trees", "buildings"]
    assert d.scan_btns["all"].text() == panel.LABELS["scan_all"] == "Bring in all"
    assert not d.scan_btns["all"].isEnabled()  # (no file chosen yet, as the other two)
    assert d.use_scan_file(gp) and d.scan_btns["all"].isEnabled()
    buildings, trees = d.bring_in_scan("all")
    assert buildings.added == 1 and trees.added == 2
    assert len(fromscan.scanned(s.project, "tree")) == 2 and len(fromscan.scanned(s.project, "building")) == 1
    assert s.layer("buildings") is not None and s.layer("buildings").featureCount() == 1


def test_a_plus_beside_each_pulldown_at_the_top_and_a_new_iteration_is_based_on_the_base(session, monkeypatch):  # noqa: F811
    """Fen 261223: "At the top most menu, on the right of design states / iterations, can you add little plus mark
    to add a new iteration right from there? Same for phases"; "By default when you make a new iteration, base
    should always be default that its based on, not the selected iteration"."""
    from ridge_qgis import dialogs
    from ridge_qgis.ridge_core import phases, states

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert d.top_new_phase.text() == "+" and d.top_new_state.text() == "+" and d.top_new_state.toolTip()
    base = phases.base_of(s.project, s.phase_id())
    it = states.create_state(s.project, "Iteration 1", parent=base)
    s.set_state(it)
    d.refresh_ui()
    seen = {}

    class Dialog:
        def __init__(self, title, label, text, choices, parent):
            from qgis.PyQt.QtWidgets import QComboBox, QLineEdit

            self.text, self.choice = QLineEdit(text), QComboBox()
            for value, label_ in choices:
                self.choice.addItem(label_, value)

        def exec(self):
            seen["based_on"] = self.choice.currentData()
            return False  # (cancelled: only what it offers first is looked at)

    monkeypatch.setattr(dialogs, "NameDialog", Dialog)
    d.top_new_state.click()
    assert seen["based_on"] == base and s.sid == it  # (the Base, though an iteration is shown)


def test_a_project_made_on_another_computer_keeps_one_group_in_the_layers_panel(session):  # noqa: F811
    """Fen 261223 (a QGIS project a colleague made on Windows, opened on a Mac): "somehow two Ridge projects got
    opened at the same time in QGIS?": two "Ridge: ..." groups in the Layers panel for the one project. Its group
    was found by the project's whole path, another path on every computer."""
    from qgis.core import QgsLayerTreeGroup, QgsProject, QgsVectorLayer

    from ridge_qgis.ridge_core import util

    s = session
    s.load_layers()
    root = QgsProject.instance().layerTreeRoot()

    def groups():
        return [g for g in root.findGroups(True) if g.customProperty(s.GROUP_MARK)]

    (mine,) = groups()
    n_layers = len(mine.findLayers())
    name = util.file_name(str(s.project.path))
    # as her computer left it
    mine.setCustomProperty(s.GROUP_MARK, "H:\\Shared drives\\Team\\Site A\\3D\\" + name)
    assert s._find_group() is mine and s._root_group() is mine
    assert mine.customProperty(s.GROUP_MARK) == str(s.project.path) and len(groups()) == 1
    s.load_layers()
    assert len(groups()) == 1 and len(mine.findLayers()) == n_layers  # (nothing drawn into a second group)
    # a QGIS project that already has the two groups (made by Ridge 0.105.38 and before): put back into one
    second = root.insertGroup(0, "Ridge: again")
    second.setCustomProperty(s.GROUP_MARK, str(s.project.path))
    mine.setCustomProperty(s.GROUP_MARK, "H:\\Shared drives\\Team\\Site A\\3D\\" + name)
    sub = second.addGroup("Terrain + Grading")
    sub.setCustomProperty(s.SUBGROUP_MARK, "group:terrain")
    extra = QgsVectorLayer("LineString?crs=EPSG:4326", "Plan cut", "memory")
    QgsProject.instance().addMapLayer(extra, False)
    sub.addLayer(extra)
    loose = QgsVectorLayer("Point?crs=EPSG:4326", "Cube", "memory")
    QgsProject.instance().addMapLayer(loose, False)
    second.addLayer(loose)
    kept = s._root_group()
    assert kept is mine and len(groups()) == 1
    ids = {n.layerId() for n in mine.findLayers()}
    assert {extra.id(), loose.id()} <= ids and len(ids) == n_layers + 2
    terrain = next(c for c in mine.children() if isinstance(c, QgsLayerTreeGroup)
                   and c.customProperty(s.SUBGROUP_MARK) == "group:terrain")  # fmt: skip
    assert extra.id() in {n.layerId() for n in terrain.findLayers()}  # (in the sub-group of the same kind)
    assert sum(1 for c in mine.children() if isinstance(c, QgsLayerTreeGroup)
               and c.customProperty(s.SUBGROUP_MARK) == "group:terrain") == 1  # fmt: skip
    QgsProject.instance().removeMapLayer(extra.id())
    QgsProject.instance().removeMapLayer(loose.id())


def test_a_line_width_in_points_or_pixels_is_kept_in_millimetres(session):  # noqa: F811
    """Fen 261223: "When context is imported with QGIS line styles ... They dont seem to come in looking right in
    Blender". A width QGIS has in points or pixels was kept as so many millimetres."""
    import pytest
    from qgis.core import Qgis, QgsLineSymbol, QgsSingleSymbolRenderer, QgsVectorLayer

    from ridge_qgis.styles import layer_style

    lyr = QgsVectorLayer("LineString?crs=EPSG:6590", "roads", "memory")
    for unit, mm in ((Qgis.RenderUnit.Millimeters, 2.0), (Qgis.RenderUnit.Points, 2.0 * 25.4 / 72.0),
                     (Qgis.RenderUnit.Pixels, 2.0 * 25.4 / 96.0), (Qgis.RenderUnit.Inches, 50.8)):  # fmt: skip
        sym = QgsLineSymbol.createSimple({"color": "200,30,30", "width": "2"})
        sym.setWidthUnit(unit)
        lyr.setRenderer(QgsSingleSymbolRenderer(sym))
        st = layer_style("context:roads", lyr)
        assert st.width_mm == pytest.approx(mm, abs=1e-3), (unit, st.width_mm)
        assert st.line[:3] == pytest.approx((200 / 255, 30 / 255, 30 / 255), abs=1e-3)
