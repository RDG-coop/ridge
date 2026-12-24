"""LandFX DWG import, plant types and status events (0.13, Fen 261123)."""

import os
from pathlib import Path
import shutil

import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import landfx_dwg, phases, plants, states
from ridge_core.project import RidgeProject


def _insert(x, y, code, category, botanical, common, size, symbol, canopy, layer=10, block=20, entmode=2):
    """One LandFX plant as LibreDWG's JSON gives it (read from a real LandFX plan, 261123)."""
    texts = ["PLANT", "", code, category, "", botanical, common, "", size, "329343", "",
             "TREES" if "Tree" in category else "SHRUBS", symbol, "", ""]  # fmt: skip
    eed = [{"code": 0, "value": t} for t in texts] + [{"code": 40, "value": canopy}, {"code": 71, "value": 1}]
    return {"entity": "INSERT", "handle": [0, 3, 1000 + int(x) % 997], "eed": eed, "entmode": entmode,
            "ins_pt": [x, y, 0.0], "rotation": 0.0, "scale": [1, 1, 1], "layer": [5, 3, layer, layer],
            "block_header": [5, 3, block, block]}  # fmt: skip


def _drawing(oe, on):
    objs = [
        {"object": "LAYER", "handle": [0, 1, 10], "name": "LP-TREE"},
        {"object": "BLOCK_HEADER", "handle": [0, 1, 20], "name": "LAFX-TREE-SIMP-026"},
        _insert(oe + 10, on + 5, "FAG SYL", "Trees", "Fagus sylvatica", "European Beech", "5 gal.|",
                "LAFX-TREE-SIMP-026", 25.0),
        _insert(oe + 40, on - 15, "FAG SYL", "Trees", "Fagus sylvatica", "European Beech", "5 gal.|",
                "LAFX-TREE-SIMP-026", 25.0),
        _insert(oe - 20, on + 30, "ACE XMO", "Ex Trees", "Acer x 'Morton UW'", "Morning Starburst Maple",
                "Existing|Existing", "LAFX-TREE-EXST-016", 25.0),
        _insert(oe - 5, on - 5, "ATH FI2", "Ferns/Grasses", "Athyrium filix-femina", "Lady Fern", "1 gal.|",
                "LAFX-SHRB-COLR-A108-00", 2.0),
        _insert(0.0, 0.0, "ACE XMO", "Ex Trees", "Acer", "Maple", "Existing|Existing", "X", 25.0),  # a legend's
        _insert(oe, on, "BLOCK", "Trees", "Inside a block", "", "", "Y", 5.0, entmode=0),
        {"entity": "LINE", "handle": [0, 3, 5]},  # everything else in the drawing: left alone
    ]  # fmt: skip
    return {"HEADER": {"INSUNITS": 2}, "OBJECTS": objs}


def test_the_plants_of_a_landfx_drawing_are_read_with_their_ids():
    found, notes = landfx_dwg.plants_in(_drawing(*ORIGIN[:2]))
    assert len(found) == 4 and notes == {"origin": 1, "unit": 1.0}
    beech = found[0]
    assert (beech.code, beech.botanical, beech.common, beech.size, beech.symbol, beech.canopy, beech.layer) == (
        "FAG SYL", "Fagus sylvatica", "European Beech", "5 gal.", "LAFX-TREE-SIMP-026", 25.0, "LP-TREE")  # fmt: skip
    maple = found[2]
    assert maple.status == "Existing" and maple.size == ""
    assert [landfx_dwg.category_type(p.category, p.kind, p.botanical) for p in found] == [
        "Tree",
        "Tree",
        "Tree",
        "Forb",
    ]


def test_placed_with_their_kinds_types_and_status(tmp_path):
    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    found, _n = landfx_dwg.plants_in(_drawing(*ORIGIN[:2]))
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    r = landfx_dwg.place(p, found, states.BASE, grade=flat)
    assert r == {"placed": 4, "types_new": 3, "off_site": 0, "types": 3, "concept": 0}
    types = plants.species_types(p)
    beech = types["Fagus sylvatica"]
    assert plants.plant_type(beech) == "Tree" and plants.plant_type(types["Athyrium filix-femina"]) == "Forb"
    import ifcopenshell.util.element as ue

    v = ue.get_pset(beech, "Ridge_PlantType")
    assert (v["Code"], v["Common"], v["PlantedSize"], v["MatureSpread"]) == ("FAG SYL", "European Beech", "5 gal.",
                                                                              pytest.approx(25.0, rel=1e-4))  # fmt: skip
    els = plants.plants(p)
    xy = sorted(tuple(round(c, 3) for c in p.to_map_xy(*states.position(p, e, states.BASE)[:2])) for e in els)
    assert (round(ORIGIN[0] + 10, 3), round(ORIGIN[1] + 5, 3)) in xy
    pid = phases.phase_of_state(p, states.BASE)
    maple = next(e for e in els if ue.get_type(e).Name == "Acer x 'Morton UW'")
    assert plants.status_in(p, maple, pid) == "Existing"
    plants.set_plant_type(p, beech, "Shrub")
    assert plants.plant_type(beech) == "Shrub"
    with pytest.raises(ValueError):
        plants.set_plant_type(p, beech, "Cactus")


def test_status_is_an_event_from_its_phase_on():
    """Fen 261123: Existing, New, Kill, Remove as events: from the phase set on; a Remove takes the
    plant out of the phases after it."""
    p = RidgeProject.create("Phases", EPSG, *ORIGIN)
    ph = phases.phases(p)
    first, second = ph[0]["id"], ph[1]["id"]
    t = plants.add_species(p, "Oak")
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    oak = plants.place_plant(p, t, 0, 0, flat, sid=phases.base_of(p, first))
    assert plants.status_in(p, oak, first) == "Existing" and plants.status_in(p, oak, second) == "Existing"
    plants.set_status(p, [oak], second, "Kill")
    assert plants.status_in(p, oak, first) == "Existing" and plants.status_in(p, oak, second) == "Kill"
    plants.set_status(p, [oak], first, "Remove")
    assert plants.status_in(p, oak, first) == "Remove"  # shown as to be removed in its phase
    plants.set_status(p, [oak], second, "Remove")
    assert plants.status_in(p, oak, second) == "Remove"
    with pytest.raises(ValueError):
        plants.set_status(p, [oak], first, "Dead")
    young = plants.place_plant(p, t, 5, 5, flat, sid=phases.base_of(p, second))
    assert plants.status_in(p, young, second) == "New"


def test_off_site_drawings_are_said_not_placed_silently():
    from ridge_core import zones

    p = RidgeProject.create("Far", EPSG, *ORIGIN)
    zones.set_zones(p, project_area=shapely.box(-100, -100, 100, 100))
    found, _n = landfx_dwg.plants_in(_drawing(ORIGIN[0] + 50_000, ORIGIN[1]))
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    r = landfx_dwg.place(p, found, states.BASE, grade=flat)
    assert r["off_site"] == 4 and r["placed"] == 0


def test_no_libredwg_is_said_how_to_get_it(monkeypatch, tmp_path):
    monkeypatch.setattr(landfx_dwg, "dwgread_path", lambda: None)
    with pytest.raises(landfx_dwg.DwgError, match="brew install libredwg"):
        landfx_dwg.to_json(tmp_path / "x.dwg")


@pytest.mark.skipif(not (os.environ.get("RIDGE_LANDFX_DWG") and landfx_dwg.dwgread_path()),
                    reason="a LandFX DWG and LibreDWG's dwgread are needed")  # fmt: skip
def test_a_real_landfx_plan(tmp_path):
    """Fen's LandFX plan (261123, another project's): 258 plants of 39 species, each code in the
    schedule."""
    path = tmp_path / "plan.dwg"
    shutil.copyfile(os.environ["RIDGE_LANDFX_DWG"], path)
    found, notes = landfx_dwg.read(path)
    assert len(found) >= 200 and len({p.code for p in found}) >= 30 and notes["origin"] <= 2
    assert all(p.symbol.startswith("LAFX-") and p.code for p in found if not p.concept)


def _exported(tmp_path, p, **kw):
    import ezdxf

    out = tmp_path / "plants for LandFX.dxf"
    r = landfx_dwg.export_dxf(p, out, states.BASE, **kw)
    doc = ezdxf.readfile(out)
    return r, doc, [e for e in doc.modelspace() if e.dxftype() == "INSERT"]


def test_the_plants_go_back_to_landfx_as_they_came_moved_and_removed(tmp_path):
    """0.15 (Fen 261123: "export the plants back into the linked DWG"): a DXF to Insert into the
    LandFX drawing: each plant as its block, on its layer, at its place now, with LandFX's PLANT data
    as the drawing had it; a moved plant at its new place, a Removed one left out, a plant added here
    with its kind's data, a kind LandFX never had left out and counted."""
    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    found, _n = landfx_dwg.plants_in(_drawing(*ORIGIN[:2]))
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    landfx_dwg.place(p, found, states.BASE, grade=flat)
    r, doc, ins = _exported(tmp_path, p)
    assert r["written"] == 4 and r["no_landfx"] == 0 and len(ins) == 4
    beech = [e for e in ins if e.dxf.name == "LAFX-TREE-SIMP-026"]
    assert len(beech) == 2 and all(e.dxf.layer == "LP-TREE" for e in ins)
    pts = sorted((round(e.dxf.insert.x, 3), round(e.dxf.insert.y, 3)) for e in beech)
    assert (round(ORIGIN[0] + 10, 3), round(ORIGIN[1] + 5, 3)) in pts
    xd = [v for _c, v in beech[0].get_xdata("LandFX")]
    assert xd[0] == "PLANT" and xd[2] == "FAG SYL" and xd[5] == "Fagus sylvatica" and xd[12] == "LAFX-TREE-SIMP-026"
    # read back as a LandFX drawing would be: the same plants
    again = landfx_dwg.plants_in({"OBJECTS": [
        {"entity": "INSERT", "entmode": 2, "ins_pt": [e.dxf.insert.x, e.dxf.insert.y, 0.0],
         "eed": [{"code": c - 1000, "value": v} for c, v in e.get_xdata("LandFX")]} for e in ins]})[0]  # fmt: skip
    assert sorted(q.code for q in again) == sorted(q.code for q in found)
    # moved, removed, added here, and a kind LandFX never had
    els = plants.plants(p)
    moved = next(e for e in els if plants.ifcopenshell.util.element.get_type(e).Name == "Acer x 'Morton UW'")
    plants.move_plant(p, moved, *states.position(p, moved, states.BASE)[:2] + __import__("numpy").array([5.0, 0.0]),
                      flat)  # fmt: skip
    gone = next(e for e in els if plants.ifcopenshell.util.element.get_type(e).Name == "Athyrium filix-femina")
    pid = phases.phase_of_state(p, states.BASE)
    plants.set_status(p, [gone], pid, "Remove")
    t = plants.species_types(p)["Fagus sylvatica"]
    plants.place_plant(p, t, 3.0, 3.0, flat)
    plants.place_plant(p, plants.add_species(p, "Oak"), 6.0, 6.0, flat)
    r, _doc, ins = _exported(tmp_path, p, pid=pid)
    assert (r["written"], r["removed"], r["no_landfx"]) == (4, 1, 1)
    mx = next(e for e in ins if e.dxf.name == "LAFX-TREE-EXST-016")
    assert round(mx.dxf.insert.x, 3) == round(ORIGIN[0] - 20 + 5, 3)
    assert len([e for e in ins if e.dxf.name == "LAFX-TREE-SIMP-026"]) == 3


@pytest.mark.skipif(not (os.environ.get("RIDGE_LANDFX_DWG") and landfx_dwg.dwgread_path()),
                    reason="Fen's LandFX drawing and LibreDWG")  # fmt: skip
def test_a_real_landfx_plan_goes_back_through_dwg(tmp_path):
    """Fen's drawing (another project's, so placed with an offset onto the test site), exported,
    made a DWG by LibreDWG's dxf2dwg and read again: the same 258 plants, codes and places."""
    import subprocess

    found, _n = landfx_dwg.read(os.environ["RIDGE_LANDFX_DWG"])
    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    cx = sum(q.x for q in found) / len(found)
    cy = sum(q.y for q in found) / len(found)
    off = (ORIGIN[0] - cx, ORIGIN[1] - cy)
    landfx_dwg.place(p, found, states.BASE, grade=flat, offset=off)
    out = tmp_path / "back.dxf"
    r = landfx_dwg.export_dxf(p, out, states.BASE, offset=off)
    assert r["written"] == len(found)
    dxf2dwg = os.path.join(os.path.dirname(landfx_dwg.dwgread_path()), "dxf2dwg")
    if not os.path.exists(dxf2dwg):
        pytest.skip("no dxf2dwg")
    dwg = tmp_path / "back.dwg"
    subprocess.run([dxf2dwg, "-y", "-o", str(dwg), str(out)], check=True, capture_output=True, timeout=120)
    again, _n = landfx_dwg.read(dwg)
    assert sorted(q.code for q in again) == sorted(q.code for q in found)
    a = sorted((round(q.x, 2), round(q.y, 2)) for q in again)
    b = sorted((round(q.x, 2), round(q.y, 2)) for q in found)
    assert a == b


def _concept(x, y, desc, symbol, canopy):
    """A LandFX concept plant as Fen's planting drawing has them (Fen 261125)."""
    text = ["DGPLANT", "DG90819", "02", "Trees", "", desc, "", "", "", "", "", "TREES", symbol, "", ""]
    eed = [{"code": 0, "value": v} for v in text] + [{"code": 40, "value": canopy}, {"code": 70, "value": 0}]
    return {"entity": "INSERT", "entmode": 2, "eed": eed, "ins_pt": [x, y, 0.0], "rotation": 0.0,
            "scale": [canopy, canopy, canopy], "layer": [5, 3, 10, 10], "block_header": [5, 3, 20, 20]}  # fmt: skip


def test_concept_plants_come_in_flagged_concept(tmp_path):
    """Fen 261125: his drawing's plants were all LandFX concept trees (DGPLANT, "DECIDUOUS SM" and
    "DECIDUOUS LRG"); Ridge looked only for LandFX's PLANT and found none."""
    import ifcopenshell.util.element

    o = ORIGIN
    data = {"HEADER": {"INSUNITS": 2}, "OBJECTS": [
        {"object": "LAYER", "handle": [0, 1, 10], "name": "LP-CONCEPT"},
        _concept(o[0] + 5, o[1] + 5, "DECIDUOUS SM", "05-simple~LAFX-TREE-SIMP-121", 20.0),
        _concept(o[0] + 25, o[1] + 5, "DECIDUOUS SM", "05-simple~LAFX-TREE-SIMP-121", 20.0),
        _concept(o[0] + 45, o[1] + 5, "DECIDUOUS LRG", "05-simple~LAFX-TREE-SIMP-125", 40.0)]}  # fmt: skip
    found, _n = landfx_dwg.plants_in(data)
    assert len(found) == 3 and all(q.concept for q in found) and found[0].kind_name == "DECIDUOUS SM (concept)"
    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    r = landfx_dwg.place(p, found, states.BASE, grade=flat)
    assert (r["placed"], r["types"], r["concept"]) == (3, 2, 3)
    t = plants.species_types(p)["DECIDUOUS SM (concept)"]
    v = ifcopenshell.util.element.get_pset(t, "Ridge_PlantType")
    assert v["Concept"] is True and plants.plant_type(t) == "Tree" and v["Code"] == "DG90819"


@pytest.mark.skipif(not (os.environ.get("RIDGE_LANDFX_CONCEPT_DWG") and landfx_dwg.dwgread_path()),
                    reason="Fen's concept planting drawing and LibreDWG")  # fmt: skip
def test_fens_concept_drawing_has_63_concept_trees():
    found, _n = landfx_dwg.read(os.environ["RIDGE_LANDFX_CONCEPT_DWG"])
    assert len(found) == 63 and all(q.concept for q in found)
    assert sorted({q.kind_name for q in found}) == ["DECIDUOUS LRG (concept)", "DECIDUOUS SM (concept)"]


def test_a_dxf_needs_no_libredwg_and_reads_the_same_plants(tmp_path):
    """Fen 261125: "is there another simpler way to do this without Libre?": AutoCAD's Save As DXF,
    read by Ridge itself. The export's own DXF read back gives the same plants."""
    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    found, _n = landfx_dwg.plants_in(_drawing(*ORIGIN[:2]))
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    landfx_dwg.place(p, found, states.BASE, grade=flat)
    out = tmp_path / "plants.dxf"
    landfx_dwg.export_dxf(p, out, states.BASE)
    again, notes = landfx_dwg.read(out)
    assert sorted((q.code, round(q.x, 3), round(q.y, 3)) for q in again) == sorted(
        (q.code, round(q.x, 3), round(q.y, 3)) for q in found)  # fmt: skip
    assert again[0].layer == "LP-TREE" and again[0].symbol.startswith("LAFX-")


def _sample_dxf(tmp_path) -> str:
    """An ASCII DXF of the four sample plants, as Ridge exports them for LandFX."""
    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    found, _n = landfx_dwg.plants_in(_drawing(*ORIGIN[:2]))
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    landfx_dwg.place(p, found, states.BASE, grade=flat)
    out = tmp_path / "sample.dxf"
    landfx_dwg.export_dxf(p, out, states.BASE)
    return out.read_text(encoding="utf-8")


def test_a_broken_listing_is_read_through_dwg2dxf(tmp_path, monkeypatch):
    """Fen 261203: importing his LandFX plan failed with "Expecting ',' delimiter" (the JSON his
    LibreDWG's dwgread wrote). Ridge reads it through dwg2dxf instead, and says so."""
    import subprocess

    sample = _sample_dxf(tmp_path)
    dwg = tmp_path / "plan.dwg"
    dwg.write_bytes(b"AC1032")
    fake = tmp_path / "bin"
    fake.mkdir()
    for name in ("dwgread", "dwg2dxf"):
        (fake / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (fake / name).chmod(0o755)

    def run(cmd, **kw):
        out = Path(cmd[cmd.index("-o") + 1])
        if cmd[0].endswith("dwgread"):
            out.write_text('{"OBJECTS": [ {"a": 1} {"b": 2} ]}', encoding="utf-8")  # broken, as his was
        else:
            out.write_text(sample, encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    plants_found, info = landfx_dwg.read(dwg, dwgread=str(fake / "dwgread"))
    assert info.get("via") == "dwg2dxf" and len(plants_found) == 4


def test_a_text_broken_over_two_lines_does_not_lose_the_rest_of_the_dxf(tmp_path):
    """dwg2dxf writes some texts with their line breaks: every pair after one was out of step, and
    Fen's plan read as no plants."""
    lines = _sample_dxf(tmp_path).splitlines()
    i = next(k for k, line in enumerate(lines) if line.strip() == "ENTITIES")
    broken = lines[: i + 1] + ["  0", "MTEXT", "  1", "first line", "second line"] + lines[i + 1 :]
    f = tmp_path / "broken.dxf"
    f.write_text("\n".join(broken), encoding="utf-8")
    assert len(landfx_dwg.plants_in(landfx_dwg.dxf_data(f))[0]) == 4


def test_kinds_by_symbol_are_regrouped_by_species(monkeypatch):
    """0.23 (Fen 261203, "Type ▸ Species ▸ Plant"): a LandFX symbol can stand for several species
    (Site B: LAFX-SHRB-ALPH-010-001 drew seven), so plant kinds are species. A file from before,
    its kinds named by symbol, is regrouped when it opens; again, nothing changes."""
    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    oe, on = ORIGIN[:2]
    d = {"HEADER": {"INSUNITS": 2}, "OBJECTS": [
        {"object": "LAYER", "handle": [0, 1, 10], "name": "LP-SHRB"},
        {"object": "BLOCK_HEADER", "handle": [0, 1, 20], "name": "LAFX-SHRB-ALPH-010-001"},
        _insert(oe + 1, on, "LIN BEN", "Shrubs", "Lindera benzoin", "Spicebush", "5 gal.|", "LAFX-SHRB-ALPH-010-001", 8),
        _insert(oe + 9, on, "LIN BEN", "Shrubs", "Lindera benzoin", "Spicebush", "5 gal.|", "LAFX-SHRB-ALPH-010-001", 8),
        _insert(oe + 5, on + 9, "VAC COR", "Shrubs", "Vaccinium corymbosum", "Blueberry", "3 gal.|",
                "LAFX-SHRB-ALPH-010-001", 6)]}  # fmt: skip
    found, _n = landfx_dwg.plants_in(d)
    flat = type("Flat", (), {"sample": lambda self, xy: [0.0] * len(xy)})()
    monkeypatch.setattr(landfx_dwg.DwgPlant, "kind_name", property(lambda self: self.symbol))  # (as 0.22 did)
    landfx_dwg.place(p, found, states.BASE, grade=flat)
    assert list(plants.species_types(p)) == ["LAFX-SHRB-ALPH-010-001"]
    monkeypatch.undo()
    r = plants.regroup_by_species(p)
    assert sorted(plants.species_types(p)) == ["Lindera benzoin", "Vaccinium corymbosum"]
    assert r == {"kinds": 2, "moved": 3, "renamed": 0}  # (the symbol held two species: one kind each)
    import ifcopenshell.util.element as ue

    assert sorted(ue.get_type(e).Name for e in plants.plants(p)) == ["Lindera benzoin"] * 2 + ["Vaccinium corymbosum"]
    assert ue.get_pset(plants.species_types(p)["Vaccinium corymbosum"], "Ridge_PlantType")["Symbol"] == \
        "LAFX-SHRB-ALPH-010-001"  # fmt: skip
    assert not any(plants.regroup_by_species(p).values())  # again: nothing
    # each goes back to LandFX as its own symbol
    out = __import__("pathlib").Path(__import__("tempfile").mkdtemp()) / "back.dxf"
    landfx_dwg.export_dxf(p, out, states.BASE)
    assert out.read_text(encoding="utf-8").count("LAFX-SHRB-ALPH-010-001") >= 3
