"""The HUD (0.16, Fen 261124): a click's basic settings next to the cursor, in both apps."""

import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import grading, hostsession, hud, panel, phases, plantareas, plants, states, terrain
from ridge_core.project import RidgeProject


class S(hostsession.HostSession):
    def __init__(self, p):
        self.project, self.sid, self.ifc_dirty = p, states.BASE, False
        self._rail_pick = set()

    @property
    def rail_preview_pick(self):
        return self._rail_pick

    def phase_id(self):
        return phases.phase_of_state(self.project, self.sid)


def _site():
    rows, cols, cell = 100, 100, 2.0
    z = np.full((rows, cols), 300.0)
    gt = (ORIGIN[0] - cols * cell / 2, cell, 0.0, ORIGIN[1] + rows * cell / 2, 0.0, -cell)
    p = RidgeProject.create("HUD", EPSG, *ORIGIN, tile_size=50.0)
    for key, tin in terrain.dem_to_tiles(z, gt, p, 50.0, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", 50.0)
    return p


def test_basic_drops_everything_advanced():
    v = panel.OptionsView(fields=[(panel.Field("A", "A", "float", ""), 1.0),
                                  (panel.Field("B", "B", "float", "", group="Advanced"), 2.0)],
                          lines=["one", "two"], buttons=[("status_new", "New"), ("reseed", "x")])  # fmt: skip
    b = hud.basic(v)
    assert [f.key for f, _ in b.fields] == ["A"] and b.lines == ["one"] and b.buttons == [("status_new", "New")]


def test_a_click_picks_a_plant_a_linear_its_vertex_and_changes_them():
    p = _site()
    s = S(p)
    t = plants.add_species(p, "Acer", botanical_name="Acer rubrum")
    flat = type("Flat", (), {"sample": lambda self, xy: np.zeros(len(xy))})()
    pl = plants.place_plant(p, t, 0.0, 0.0, flat)
    tg = s.hud.hud_target(pl.GlobalId)
    assert tg.key == "plants" and tg.ident == t.GlobalId and tg.title == "Plant: Acer rubrum"
    v = s.hud.hud_options(tg)
    assert v.fields and not any(hud.is_advanced(f) for f, _ in v.fields)
    s.hud.hud_action(tg, "status_remove")
    assert plants.status_in(p, pl, s.phase_id()) == "Remove"
    lin = grading.add_linear(p, np.array([[0.0, 0.0, 1.0], [30.0, 0.0, 2.0], [60.0, 10.0, 3.0]]), "Swale",
                      ZMode="keep")  # fmt: skip
    assert s.hud.hud_target(lin.GlobalId, (15.0, 0.5), 2.0).key == "operations"
    vt = s.hud.hud_target(lin.GlobalId, (30.4, 0.3), 2.0)
    assert vt.key == hud.VERTEX and vt.part == "1"
    v = s.hud.hud_options(vt)
    [(f, z)] = v.fields
    assert f.key == "Z" and np.isclose(z, 2.0 + p.origin[2])
    vt = s.hud.hud_set(vt, "Z", 305.5)
    el = p.model.by_guid(vt.guid)
    assert np.isclose(grading.params(el)["points"][1][2], 305.5 - p.origin[2])
    op = s.hud.hud_target(lin.GlobalId)
    names = [f.key for f, _ in s.hud.hud_options(op).fields]
    # (0.105.30, Fen 261223: "For info mode, Id always like to see all the options": Advanced too)
    full = [f.key for f, _ in s.operation_options(op.ident).fields]
    assert "ZMode" in names and names == full and any(hud.is_advanced(f) for f, _ in s.hud.hud_options(op).fields)


def test_a_planting_area_and_profile_vertices_say_where_heights_come_from():
    p = _site()
    s = S(p)
    pa = plantareas.add(p, shapely.box(0, 0, 10, 10), "Lawn")
    tg = s.hud.hud_target(pa.GlobalId)
    assert tg.key == "planting_areas"
    tg2 = s.hud.hud_set(tg, "Density", 4.0)
    assert plantareas.params(p.model.by_guid(tg2.ident))["Density"] == 4.0
    lin = grading.add_linear(p, np.array([[0.0, 0.0, 0.0], [30.0, 0.0, 0.0]]), "Path", ZMode="project")
    v = s.hud.hud_options(s.hud.hud_target(lin.GlobalId, (0.1, 0.0), 1.0))
    assert not v.fields and "terrain under it" in v.lines[0]


def test_what_is_hidden_is_kept_in_the_ifc(tmp_path):
    """Fen 261125: "the visibility of all items should be saved with the IFC": both apps open with
    the same items shown and hidden."""
    p = _site()
    s = S(p)
    s.set_item_hidden("context", "abc", True)
    s.set_item_hidden("hardscape", "H", True)
    s.set_item_hidden("hardscape", "H", False)
    assert s.item_hidden("context", "abc") and not s.item_hidden("hardscape", "H")
    assert (
        s.view_dirty and not s.ifc_dirty
    )  # (0.23.2, Fen 261204: an eye is kept with the next save, never asked about)
    p.save(tmp_path / "v.ifc")
    q = S(RidgeProject.open(tmp_path / "v.ifc"))
    assert q.view_hidden() == {"context:abc"}


def test_a_station_gets_a_new_cross_section_from_its_plus(tmp_path):
    """Fen 261125: "When I make a new station, then can select the cross section for that station …
    there should be an add and edit icon next to the cross sections pulldown"."""
    from ridge_core import panel, profiles, stations

    p = _site()
    s = S(p)
    lin = grading.add_linear(p, np.array([[0.0, 0.0, 0.0], [60.0, 0.0, 0.0]]), "Path", ZMode="project")
    guid = s.alignments.add_station(lin.GlobalId, {"kind": "number", "station": 20.0})
    key = next(iter(stations.records(p.model.by_guid(guid))))
    guid = s.alignments.save_station_profile(guid, key, {"name": "Wide 12'", "base_width": 12.0, "cut_run": 3.0,
                                              "fill_run": 4.0}, True)  # fmt: skip
    assert stations.records(p.model.by_guid(guid))[key]["section"] == "Wide 12'"
    assert profiles.get(p, "Wide 12'").base_width == 12.0
    guid = s.alignments.save_station_profile(guid, key, {"name": "Wide 14'", "base_width": 14.0, "cut_run": 3.0,
                                              "fill_run": 4.0}, False)  # fmt: skip
    assert stations.records(p.model.by_guid(guid))[key]["section"] == "Wide 14'"
    sec = next(f for f in panel.STATION_SECTION_FIELDS if f.key == "section")
    # (0.34, Fen 261207: New… and Edit… are the Cross-sections list now; 0.42: the pencil goes to it in Lib)
    assert sec.buttons == (("profile_edit", "Edit…"),)


def test_the_plant_list_has_a_status_column_and_a_status_dropdown():
    """Fen 261125: the plants' table "should have a column for status (existing, new, killed,
    etc)", and the four "Selected plants: …" buttons "should be just a pulldown labelled status just
    below the list"; picking a plant in the list selects its plants (no "Select these plants")."""
    p = _site()
    s = S(p)
    t = plants.add_species(p, "Acer", botanical_name="Acer rubrum")
    u = plants.add_species(p, "Oak", botanical_name="Quercus alba")
    flat = type("Flat", (), {"sample": lambda self, xy: np.zeros(len(xy))})()
    a = [plants.place_plant(p, t, 5.0 * k, 0.0, flat) for k in range(3)]
    plants.place_plant(p, u, 0.0, 20.0, flat)
    assert panel.NOTE_HEADERS["plants"] == "Status"
    s.plants.toggle_plant_row("type:" + plants.plant_type(t))  # (0.29: the list starts with only the types)
    rows = {it.id: it for it in s.plants.plant_items()}
    first = plants.status_in(p, a[0], s.phase_id())
    assert rows[t.GlobalId].note == first and rows[t.GlobalId].note_tip.startswith(f"3 {first}")
    assert sorted(s.plants.plants_of_type(t.GlobalId)) == sorted(x.GlobalId for x in a)
    v = s.plants.plant_options(t.GlobalId)
    f, now = v.fields[1]  # (0.105.21: under its Species)
    assert f.key == "PlantStatus" and f.label == "Status" and now == first
    assert [lab for _k, lab in f.choices] == ["Mixed", *plants.STATUSES]
    assert not [b for b, _ in v.buttons if b.startswith("status_") or b == "select_plants"]
    s.plants.set_plant_option(t.GlobalId, "PlantStatus", "Kill", [a[0].GlobalId])  # the selected ones
    rows = {it.id: it for it in s.plants.plant_items()}
    assert rows[t.GlobalId].note == "Mixed" and "1 Kill" in rows[t.GlobalId].note_tip
    assert s.plants.plant_options(t.GlobalId).fields[1][1] == panel.MIXED  # (0.105.21: under its Species)
    s.plants.set_plant_option(t.GlobalId, "PlantStatus", panel.MIXED)  # changes nothing
    assert plants.status_in(p, a[1], s.phase_id()) == first
    s.plants.set_plant_option(t.GlobalId, "PlantStatus", "New")  # none selected: all of its plants
    assert {plants.status_in(p, x, s.phase_id()) for x in a} == {"New"}
    assert s.ifc_dirty
    # the HUD: the clicked plant's own status, and changing only it
    tg = s.hud.hud_target(a[2].GlobalId)
    s.hud.hud_set(tg, "PlantStatus", "Remove")
    assert plants.status_in(p, a[2], s.phase_id()) == "Remove"
    assert dict((f.key, val) for f, val in s.hud.hud_options(tg).fields)["PlantStatus"] == "Remove"
    assert plants.status_in(p, a[1], s.phase_id()) == "New"
    assert not s.plants.plant_labels_on  # off at first (Fen 261203)
    s.plants.set_plant_labels(True)
    assert s.plants.plant_labels_on
    s.plants.set_plant_labels(False)
    assert not s.plants.plant_labels_on
    assert "plant_view" in panel.section("planting").rows and panel.LABELS["plant_labels"]


def test_a_phase_has_a_name_and_a_date():
    """Fen 261130: "next to phase, can there be an edit button ... to edit the name and the date of
    the phase? Each phase should have a date associated for the time slider in the future". The date
    is its task's ScheduleStart (standard IFC)."""
    p = _site()
    s = S(p)
    pid = s.phase_id()
    assert s.phase_date(pid) == ""
    s.edit_phase(pid, "Phase 2 planting", "20270415")
    assert s.phase_name(pid) == "Phase 2 planting" and s.phase_date(pid) == "20270415"
    assert dict(s.phase_list())[pid].startswith("Phase 2 planting")
    t = phases._tasks(p)[pid]
    assert t.Name == "Phase 2 planting" and t.TaskTime.ScheduleStart.startswith("2027-04-15")
    with pytest.raises(ValueError):
        s.edit_phase(pid, "Phase 2", "April")
    assert s.phase_name(pid) == "Phase 2 planting"  # (nothing half done)
    s.edit_phase(pid, "Phase 2 planting", "")
    assert s.phase_date(pid) == ""
    with pytest.raises(ValueError):
        s.edit_phase(pid, "  ", "")


def test_a_refresh_that_changes_nothing_needs_no_redraw(tmp_path):
    """Review of 0.23.1 (261204): a Refresh with nothing changed still rebuilt every layer and
    object (14 to 22 s on Site B). A host draws again only when something the view shows
    changed since it was last drawn, and says in one sentence what the Refresh did."""
    p = _site()
    s = S(p)
    s.analyses.analyses_on = False
    unchanged = {
        "terrain": {"base": {"written": 0, "kept": 0, "removed": 0, "skipped": True}},
        "redraped": {"Base": 0},
    }
    none = {"moved": 0, "added": 0, "deleted": 0, "ignored": []}
    assert s.redraw_needed(none, unchanged)  # never drawn yet
    s.view_drawn()
    assert not s.redraw_needed(none, unchanged)
    assert s.refresh_sentence(none, unchanged, 0.42, False) == "Nothing changed (0.4 s)" == s.last_refresh_said
    qgis_none = {"plants": (0, 0, 0), "areas": ([], [], [])}  # QGIS counts as (added, changed, deleted)
    assert not s.redraw_needed(qgis_none, unchanged) and s.redraw_needed({"plants": (0, 1, 0)}, unchanged)
    assert s.redraw_needed({"areas": ([], ["A1"], [])}, unchanged)
    # an edit applied by the host
    assert s.redraw_needed({**none, "moved": 1}, unchanged)
    said = s.refresh_sentence({**none, "moved": 1}, unchanged, 3.0, True)
    assert said == "1 edit applied, terrain untouched, view redrawn (3.0 s)"
    # terrain rebuilt, plants put back on it
    rebuilt = {"terrain": {"base": {"written": 4, "kept": 2, "removed": 0}}, "redraped": {"Base": 3}}
    assert s.redraw_needed(none, rebuilt)
    assert s.refresh_sentence(none, rebuilt, 6.25, True) == (
        "Terrain rebuilt (4 tiles), 3 plants put back on the ground, view redrawn (6.2 s)"
    )
    # anything the session changed in the model since the view was drawn (a panel action)
    assert not s.redraw_needed(none, unchanged)
    s.ifc_dirty = True
    assert s.redraw_needed(none, unchanged)
    s.view_drawn()
    # a property written by anyone through IfcOpenShell's API (Bonsai too)
    p.set_pset(p.ifc_project, "Ridge_Test", {"A": 1})
    assert s.redraw_needed(none, unchanged)
    s.view_drawn()
    # another state shown; something that was waiting for this Refresh
    s.sid = "other"
    assert s.redraw_needed(none, unchanged)
    s.sid = states.BASE
    s.view_drawn()
    s._pending_before = True
    assert s.redraw_needed(none, unchanged)


def test_no_session_class_hides_the_edit_counter():
    """ifc_dirty is a property that counts edits (view_key); a plain `ifc_dirty = False` on a
    session class would quietly replace it, and panel actions would stop marking the view stale."""
    from ridge_core.hostsession import HostSession

    assert isinstance(HostSession.ifc_dirty, property)
    s = S(_site())
    n = s.edit_count
    s.ifc_dirty = True
    s.ifc_dirty = False
    s.ifc_dirty = True
    assert s.edit_count == n + 2 and s.ifc_dirty


def test_contour_labels_at_chosen_intervals_and_soils_off_at_once():
    """0.29 (Fen 261205): "Contour labels major could have a checkbox and then an input to select what
    frequency (ie. 5', 10' etc), and then minor can be on the next row with the same"; and Soils "should
    just have a check box next to the carrot to toggle it"."""
    from ridge_core.hostsession import HostSession

    s = HostSession()
    assert not s.contours.contour_label_wanted(105)  # 0.36 (Fen 261208): contour labels off until asked for
    s.contours.set_contour_labels(major=True)
    assert s.contours.contour_label_wanted(105) and not s.contours.contour_label_wanted(103)  # (every 5, no minor)
    s.contours.set_contour_labels(major_every=10)
    assert s.contours.contour_label_wanted(110) and not s.contours.contour_label_wanted(105)
    s.contours.set_contour_labels(minor=True, minor_every=2)
    assert (
        s.contours.contour_label_wanted(104)
        and not s.contours.contour_label_wanted(103)
        and s.contours.contour_label_wanted(110)
    )
    s.contours.set_contour_labels(major=False)
    # (110 is a minor one too)
    assert s.contours.contour_label_wanted(110) and not s.contours.contour_label_wanted(105)
    with pytest.raises(ValueError):
        s.contours.set_contour_labels(major_every=0)
    # Soils off: nothing of it is reckoned with, whatever the project has
    s.soils.project_has_soils = lambda: True
    assert s.soils.has_soils()
    s.soils.soils_on = False
    assert not s.soils.has_soils() and s.soils.soil_ground() is None
