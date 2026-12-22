"""Carbon (0.28, Fen 261205): what the design's materials cost to make, from the volumes Ridge
already has and Carbon Conscience's factors; what has no factor is said, never counted as nothing."""

import ifcopenshell.util.element
import pytest
import shapely

from ridge_core import assemblies as asm
from ridge_core import carbon, hardscape, states
from ridge_core.hostsession import HostSession
from ridge_core.project import RidgeProject


class Flat:
    def sample(self, pts):
        return [0.0 for _ in pts]


@pytest.fixture
def proj():
    p = RidgeProject.create("Carbon", 2249, 700000.0, 2900000.0)
    asm.add_starter(p)
    return p


def test_a_materials_factor_and_a_layers_carbon(proj):
    p = proj
    f = carbon.factor(p, "Concrete")
    assert (f.low, f.typical, f.high, f.density) == (0.179, 0.236, 0.324, 2226.21)
    assert "Carbon Conscience Dataset by Sasaki" in f.source and f.per_m3() == pytest.approx(525.4, abs=0.1)
    assert carbon.factor(p, "Mulch").typical == 0.104 and carbon.factor(p, "Mulch").stored == -43.554
    assert carbon.factor(p, "Landscape fabric").density == 900.0 and carbon.factor(p, "Compost").density == 434.0
    assert carbon.factor(p, "Biochar") is None  # (a material Ridge has no row chosen for: no figure, and said so)
    assert set(carbon.SOURCE_ROW) >= set(asm.PLANTING_MATERIALS)
    assert set(carbon.SOURCE_ROW) >= set(
        hardscape.MATERIALS
    )  # every material Ridge has is decided, one way or the other
    # a 4 in concrete walk on 4 in of gravel base, 100 sq ft: by hand
    t = carbon.Takeoff("Walk")
    t.add_layers(p, [("Concrete", 4.0), ("Gravel base", 4.0)], 100.0)
    ft3 = 100.0 * 4.0 / 12.0
    assert t.volumes == {"Concrete": pytest.approx(ft3), "Gravel base": pytest.approx(ft3)}
    m3 = ft3 * 0.3048**3
    want = m3 * 2226.21 * 0.236 + m3 * 1530.89 * 0.014
    assert t.kg["typical"] == pytest.approx(want) and t.kg["low"] < t.kg["typical"] < t.kg["high"]
    lines = carbon.said(p, t)
    assert lines[0].startswith("2.5 yd³: Concrete 1.2, Gravel base 1.2") and lines[1].startswith(
        "Carbon to make it: 516 kg CO2e ("
    )
    # wood holds carbon; a material with no row has no figure yet, and is said
    t = carbon.Takeoff()
    t.add_layers(p, [("Wood decking", 1.5), ("Biochar", 3.0)], 200.0)
    assert t.stored < 0 and list(t.uncounted) == ["Biochar"]
    lines = carbon.said(p, t)
    assert (
        any(x.startswith("Carbon held in it: ") for x in lines) and lines[-1] == "No carbon figure yet for: Biochar"
    )
    # moving earth: 100 yd³ cut, 60 yd³ fill -> the larger, 76.46 m³, at 6.232 kg a m³
    kg = carbon.earthwork_kg(p, 2700.0, 1620.0)
    assert kg["typical"] == pytest.approx(76.455 * 6.232, rel=1e-3) and kg["low"] < kg["typical"] < kg["high"]
    # a project's own figure comes first, and is kept in the IFC
    carbon.set_factor(p, "Biochar", 0.57, 1.2225, 1.875, 1500.0, stored=-2607.75, source="RDG")
    assert carbon.factor(p, "Biochar").typical == 1.2225 and carbon.factor(p, "Biochar").source == "RDG"
    assert carbon.weight_text(1234.0) == "1.2 t CO2e" and carbon.weight_text(516.2) == "516 kg CO2e"


def test_the_readout_for_what_is_selected_and_the_whole_project(proj):
    p = proj

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    assert s.readout.readout_lines() == [["Nothing built of layers yet, and no grading"]]
    walk = hardscape.add(p, hardscape.AREA, "Terrace", coords=list(shapely.box(0, 0, 20, 10).exterior.coords))
    asm.assign(p, walk, asm.find(p, "Concrete walk"))
    one = carbon.of_element(p, s.sid, walk, Flat())
    assert one.area == pytest.approx(200.0) and one.kg["typical"] == pytest.approx(2 * 516.2, rel=0.01)
    # 0.29 (Fen 261205): "structured more like a small table": the assembly's name, the selected volume
    # and carbon, the project's, totals at the bottom; no text in between
    rows = s.readout.readout_lines(walk.GlobalId)
    assert rows[0] == ["Assembly", "Selected yd³", "Selected CO2e", "Project yd³", "Project CO2e"]
    assert rows[1] == ["Concrete walk", "4.9", "1.0 t", "4.9", "1.0 t"]
    assert rows[-1] == ["Total", "4.9", "1.0 t", "4.9", "1.0 t"]
    # nothing selected: a dash; another of the same assembly adds to its project column only
    hardscape.add(p, hardscape.AREA, "Path", coords=list(shapely.box(40, 0, 60, 10).exterior.coords))
    asm.assign(p, hardscape.elements(p, s.sid)[-1], asm.find(p, "Concrete walk"))
    assert s.readout.readout_lines("")[1] == ["Concrete walk", "-", "-", "9.9", "2.1 t"]
    assert s.readout.readout_lines(walk.GlobalId)[1] == ["Concrete walk", "4.9", "1.0 t", "9.9", "2.1 t"]
    s.readout.readout_selected = False
    assert s.readout.readout_lines(walk.GlobalId)[0] == ["Assembly", "Project yd³", "Project CO2e"]
    s.readout.readout_selected, s.readout.readout_project = True, False
    assert s.readout.readout_lines(walk.GlobalId)[1] == ["Concrete walk", "4.9", "1.0 t"]
    s.readout.readout_selected = False
    assert s.readout.readout_lines(walk.GlobalId) == []
    s.readout.readout_selected = s.readout.readout_project = True
    s.readout.readout_level = "high"
    assert s.readout.readout_lines()[-1][-1] == "2.9 t"  # (twice 1.36 t concrete + 0.11 t base, by hand)


def test_a_section_switched_off_is_left_out_of_the_hud(proj):
    """Fen 261208: "Kill switch, should totally turn it off, so it wouldnt appear in the hud numbers." A
    section switched off in the panel (each app tells its session which are) is not counted: its rows are
    gone, the total is without it, and what was left out is said under the HUD's settings."""
    p = proj

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    walk = hardscape.add(p, hardscape.AREA, "Terrace", coords=list(shapely.box(0, 0, 20, 10).exterior.coords))
    asm.assign(p, walk, asm.find(p, "Concrete walk"))
    assert s.readout.readout_lines()[1][0] == "Concrete walk" and not [
        n for n in s.readout.readout_notes if "switched off" in n
    ]
    s.readout.set_sections_off({"hardscape"})
    assert s.readout.readout_lines() == [["Nothing built of layers yet, and no grading"]]
    assert any("Hardscape" in n and "switched off" in n for n in s.readout.readout_notes)
    assert carbon.by_assembly(p, s.sid, Flat(), leave_out={"hardscape"}) == []
    s.readout.set_sections_off({"operations"})  # the grading's row goes with Terrain Operations; the paving is back
    rows = s.readout.readout_lines()
    assert rows[1][0] == "Concrete walk" and not any(r[0] == "Grading" for r in rows)
    s.readout.set_sections_off(())
    assert s.readout.readout_lines()[1][0] == "Concrete walk" and not [
        n for n in s.readout.readout_notes if "switched off" in n
    ]


def test_the_huds_table_has_grading_stored_carbon_and_what_it_leaves_out(proj):
    """0.29 (Fen 261205): grading its own row; stored carbon apart; "the footnote can be in the settings
    and the list can just show a dash"; and the review's hauling note."""
    p = proj
    parts = [("Mulch bed", "a", carbon.Takeoff()), ("Mystery", "b", carbon.Takeoff())]
    parts[0][2].add_layers(p, [("Mulch", 3.0)], 1000.0)
    parts[1][2].add_layers(p, [("Unobtainium", 3.0)], 1000.0)
    t = carbon.table(p, parts, "a", "typical", grading=(2700.0, 270.0))
    rows = {r[0]: r for r in t["rows"]}
    assert rows["Mystery"][-1] == "-" and rows["Mulch bed"][2] != "-"
    assert rows["Grading"][1:3] == ["-", "-"] and rows["Grading"][3] == "cut 100.0 / fill 10.0"
    assert [r[0] for r in t["rows"]][-2:] == ["Total", "Stored in materials"]
    assert any("No carbon figure yet for: Unobtainium" in n for n in t["notes"])
    assert any("90.0 yd³ leaves the site; hauling it is not counted" in n for n in t["notes"])


def test_the_readout_looks_again_cheaply_and_says_a_fault(proj, monkeypatch):
    """Review 261205. (1) Each look read every hardscape, Planting Area and plant's ground again (60 ms
    on Site B, twice a second): while the session's edit count and the model's property writes
    stand still, nothing is read. (2) An error in the grading's volumes was logged at every look and
    its lines just went missing: it is said in the readout, and noted once."""
    from ridge_core import compare, log

    p = proj

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    looks = []
    from ridge_core.readoutservice import ReadoutService

    stamp = ReadoutService._readout_stamp
    monkeypatch.setattr(ReadoutService, "_readout_stamp", lambda self: looks.append(1) or stamp(self))
    first = s.readout.readout_lines()
    for _ in range(5):
        assert s.readout.readout_lines() == first
    assert len(looks) == 1
    # a change is seen at the next look: a property write (Ridge's or Bonsai's), or a session's edit
    walk = hardscape.add(p, hardscape.AREA, "Terrace", coords=list(shapely.box(0, 0, 20, 10).exterior.coords))
    asm.assign(p, walk, asm.find(p, "Concrete walk"))
    assert s.readout.readout_lines()[1][0] == "Concrete walk" and len(looks) == 2
    s.ifc_dirty = True
    s.readout.readout_lines()
    assert len(looks) == 3
    # and with nothing counted, still within READOUT_LOOK_S
    s.readout.READOUT_LOOK_S = 0.0
    s.readout.readout_lines()
    assert len(looks) == 4
    s.readout.READOUT_LOOK_S = 3.0

    def broken(*a, **k):
        raise RuntimeError("a tile could not be read")

    monkeypatch.setattr(compare, "volumes", broken)
    before = len(log.recent(500))
    s.readout.readout_level = "high"  # (something it says changed: worked out again)
    assert (
        s.readout.readout_lines()[-2][:2] == ["Grading", "?"]
        and "could not be worked out" in s.readout.readout_notes[-1]
    )
    for level in ("low", "typical", "high"):
        s.readout.readout_level = level
        s.readout.readout_lines()
    assert len(log.recent(500)) == before + 1


def test_removing_an_elements_set_leaves_its_types(proj):
    """Review 261205: set_pset writes an element's own set (0.26); remove_pset still found its type's."""
    from ridge_core import plants

    p = proj
    t = plants.add_species(p, "Quercus alba", "Quercus alba")
    el = plants.place_plant(p, t, 0.0, 0.0, Flat(), sid=states.BASE)
    p.set_pset(t, "Ridge_GroundTreatment", {"Radius": 3.0})
    assert not p.remove_pset(el, "Ridge_GroundTreatment")
    assert ifcopenshell.util.element.get_pset(t, "Ridge_GroundTreatment")["Radius"] == 3.0
