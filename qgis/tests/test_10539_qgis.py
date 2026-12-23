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
