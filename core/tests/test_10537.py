"""0.105.37: a project shared between computers (Fen 261223: "many of the paths stored in the blender are full paths
vs relative, including the Ridge file"; "Everything should be stored in the IFC, Ridge Files, etc and relative paths
should find them"), and a clearing of a later phase than the one shown."""

import os
from pathlib import Path

import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import util


def test_a_relative_path_is_kept_with_forward_slashes_and_read_with_either(tmp_path, monkeypatch):
    """A project made on Windows kept "..\\GIS\\scan.copc.laz": on a Mac that is one file name, never found."""
    (tmp_path / "GIS" / "Scan").mkdir(parents=True)
    (tmp_path / "3D").mkdir()
    cloud = tmp_path / "GIS" / "Scan" / "site.copc.laz"
    cloud.write_bytes(b"x")
    assert util.portable_rel(cloud, tmp_path / "3D") == "../GIS/Scan/site.copc.laz"
    monkeypatch.setattr(
        os.path, "relpath", lambda p, start=None: "..\\GIS\\Scan\\site.copc.laz"
    )  # (as Windows gives it)
    assert util.portable_rel(cloud, tmp_path / "3D") == "../GIS/Scan/site.copc.laz"
    for kept in ("../GIS/Scan/site.copc.laz", "..\\GIS\\Scan\\site.copc.laz"):
        assert util.from_rel(tmp_path / "3D", kept) == cloud
    assert util.file_name("H:\\Shared drives\\Team\\Site A\\3D\\Site.ifc") == "Site.ifc"
    assert util.file_name("/Volumes/Team/Site A/3D/Site.ifc") == "Site.ifc"


def test_a_file_remembered_by_another_computers_path_is_found_from_this_ones_folder(tmp_path):
    """A .blend or a QGIS project made on a colleague's computer keeps the IFC's whole path there
    ("H:\\Shared drives\\..."). On this computer the shared drive is under another root: the IFC is found by
    its path from the file that remembers it, by its name beside it, or by its last folders under a folder above."""
    root = tmp_path / "Volumes" / "Shared drives" / "Team" / "Site A"
    (root / "3D").mkdir(parents=True)
    (root / "Blender").mkdir()
    ifc = root / "3D" / "Site.ifc"
    ifc.write_text("ISO", encoding="utf-8")
    theirs = "H:\\Shared drives\\Team\\Site A\\3D\\Site.ifc"
    assert util.find_moved(str(ifc), "") == str(ifc)  # (there as kept: nothing looked for)
    assert util.find_moved(theirs, root / "3D") == str(ifc)  # (its name, beside)
    assert util.find_moved(theirs, root / "Blender") == str(ifc)  # (its last folders, under a folder above)
    assert util.find_moved(theirs, root / "Blender", rel="../3D/Site.ifc") == str(ifc)  # (its kept path from there)
    assert util.find_moved(theirs, root / "Blender", rel="..\\3D\\Site.ifc") == str(ifc)
    assert util.find_moved("H:\\Elsewhere\\Other.ifc", root / "Blender") == ""  # (not here: said, never guessed)
    assert util.find_moved("", root / "Blender") == "" and util.find_moved(theirs, "") == ""
    # 0.105.39: a file some folders down from the folder looked from (a picture in Ridge Files, from the project's)
    (root / "3D" / "Ridge Files" / "Plant pictures").mkdir(parents=True)
    pic = root / "3D" / "Ridge Files" / "Plant pictures" / "oak.png"
    pic.write_bytes(b"x")
    assert util.find_moved(
        "H:\\Shared drives\\Team\\Site A\\3D\\Ridge Files\\Plant pictures\\oak.png", root / "3D"
    ) == str(pic)


def test_a_linked_model_and_a_cloud_kept_with_backslashes_are_found(flat, tmp_path):  # noqa: F811
    from ridge_core import linked, sources, structures

    p = flat
    p.path = tmp_path / "3D" / "site.ifc"
    (tmp_path / "3D").mkdir()
    (tmp_path / "Imports" / "Arch").mkdir(parents=True)
    house = tmp_path / "Imports" / "Arch" / "House.ifc"
    house.write_text("ISO", encoding="utf-8")
    b = structures.new_building(p, "House")
    p.set_pset(b, linked.PSET, {"RelativePath": "..\\Imports\\Arch\\House.ifc", "FileName": "House.ifc"})
    assert linked.locate(p, b) == house
    p.set_pset(b, linked.PSET, {"RelativePath": "../Imports/Arch/House.ifc"})
    assert linked.locate(p, b) == house
    assert linked._relative(p, house) == "../Imports/Arch/House.ifc"
    assert sources._relative(p, house) == "../Imports/Arch/House.ifc"


def test_a_clearing_of_a_later_phase_is_not_drawn_in_an_earlier_one(flat):  # noqa: F811
    """Fen 261223: "I have a clearing thats in the proposed phase, but when Im viewing existing, I still see it"."""
    import shapely
    from test_grading import _session

    from ridge_core import clearing, phases

    p = flat
    s = _session(p)
    ids = [q["id"] for q in phases.phases(p)]
    first = ids[0]
    later = ids[1] if len(ids) > 1 else phases.add_phase(p, "Proposed")
    s.set_phase(later)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Proposed roof")
    el = p.model.by_guid(guid)
    assert clearing.phase_of(el) == later and s.clearings.in_phase(el) and s.clearings.shown(el)
    assert not any("later phase" in x for x in s.clearings.clearing_options(guid).lines)
    s.set_phase(first)
    el = p.model.by_guid(guid)
    assert not s.clearings.in_phase(el) and not s.clearings.shown(el)
    assert guid in [r.id for r in s.clearings.clearing_items()]  # (in the list still: its phase is set there)
    assert any("later phase" in x for x in s.clearings.clearing_options(guid).lines)
    early = s.clearings.add_clearing(shapely.box(30, 0, 50, 20), "Existing gap")
    s.set_phase(later)
    assert s.clearings.shown(p.model.by_guid(early)) and s.clearings.shown(p.model.by_guid(guid))


def test_what_is_being_started_is_in_the_diagnostics_file_before_it_starts(flat, tmp_path):  # noqa: F811
    """Fen 261223: a colleague's Blender "was hanging, I think when she hit refresh": a hang wrote nothing, and
    the file said nothing of what it was in. Each step of a Refresh is written before it starts."""
    from test_grading import _session

    from ridge_core import grading, log

    p = flat
    s = _session(p)
    grading.add_area(p, np.array([[20, 20], [40, 20], [40, 35], [20, 35]], float), 0.0, name="Terrace", sid=s.sid)
    was = dict(log._file)
    path = tmp_path / "diagnostics.txt"
    log._file["path"] = path
    try:
        s.core_refresh(recovery=False)
    finally:
        log._file.update(was)
    lines = [ln.split(" ", 1)[1] for ln in path.read_text(encoding="utf-8").splitlines() if "Started: " in ln]
    assert lines[0] == "Started: Refresh"
    assert any(ln.startswith("Started: grading Terrace (") for ln in lines)
    assert not any("Started" in m for _t, _lvl, m in log._recent)  # (not among the handled problems)
