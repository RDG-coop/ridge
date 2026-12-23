"""The DXF export (0.41, Fen 261209): the phase's finished linework on the office's CAD layers, with
heights, to a file that is remembered so Refresh writes it again."""

import json

import numpy as np
import pytest
import shapely
from test_grading import proj, z_at  # noqa: F401 (the fixture)
from test_sections_by_station import STRAIGHT  # noqa: F401
from test_xsections import _walled

from ridge_core import cadexport, grading, hardscape, pads, phases, plantlife, plants, states
from ridge_core.hostsession import HostSession
from ridge_core.pset_cache import cached_pset
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler


@pytest.fixture
def s(proj, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RIDGE_PLANT_LIBRARY", "")
    monkeypatch.setattr("ridge_core.assemblies.library_folder", lambda: None)
    proj.path = tmp_path / "site" / "Site.ifc"
    proj.path.parent.mkdir()
    s = HostSession()
    s.project, s.sid = proj, states.BASE
    s.rails.set_rail_preview("precise")  # (the tests were written with these on: 0.70.0 starts them off)
    s.rails.set_grading_limit(True)
    return s


def _site(s):
    p = s.project
    el = _walled(p, "cut", height=3.0, z=float(z_at(p, [[0.0, 10.0]])[0]) - 6.0)
    hardscape.add(p, "Linear", "Path", grading.tag_of(el), None, states.BASE)
    pads.add_pad(p, shapely.box(-40, -20, -20, 0), 10.5, name="House pad")
    oak = plants.add_species(p, "Oak")
    plants.set_plant_type(p, oak, "Tree")
    plants.place_plant(p, oak, 5.0, 6.0, GradeSampler(p), fid=1)
    refresh(p)
    return el, oak


def _by_layer(d):
    out = {}
    for e in d["entities"]:
        out.setdefault(e["layer"], []).append(e)
    return out


def test_the_layer_table_reads_the_offices_sheet(tmp_path):
    f = tmp_path / "CadLayers.csv"
    f.write_text(
        'Ridge line,CAD layer,Status in layer name (-E -N -D),Export,Group,"Plots at (mm), from the pen",Linetype,'
        "Pen (color number),Notes\n"
        "Trees,lp tree/big,No,Yes,Planting,0.5,Dashed,3,mine\n"
        "Shrubs,LP-SHRB,Yes,No,Planting,0.13,Wavy,999,\n"
        "Unicorns,X-UNI,Yes,Yes,,,,,\n",
        encoding="utf-8",
    )
    rows, notes = cadexport.rows_from_csv(f)
    by = {r.key: r for r in rows}
    assert len(rows) == len(cadexport.DEFAULTS)  # rows the sheet leaves out keep Ridge's own
    t = by["tree"]
    assert (t.layer, t.status, t.linetype, t.pen, t.mm) == ("LP-TREE-BIG", False, "Dashed", 3, 0.5)
    sh = by["shrub"]
    assert not sh.export and sh.linetype == "Continuous" and sh.pen == 150  # what was wrong: said, Ridge's kept
    assert len(notes) == 3 and any("Unicorns" in n for n in notes) and any("999" in n for n in notes)
    cadexport.write_csv(tmp_path / "again.csv", rows)  # Ridge's own file reads back the same
    assert cadexport.rows_from_csv(tmp_path / "again.csv") == (rows, [])
    assert all(r.pen in cadexport.PENS for r in cadexport.DEFAULTS)  # every default is one of RDG's pens


def test_the_dxf_is_written_with_layers_heights_and_is_refreshed(s):
    p = s.project
    _el, oak = _site(s)
    with pytest.raises(cadexport.CadExportError, match="choose a file"):
        s.dxf.cad_export()  # Refresh before any export says so
    assert s.dxf.cad_export_status() == "Not exported yet for this phase"
    out = s.dxf.cad_export_default()
    assert out.parent == p.path.parent and out.suffix == ".dxf"
    res = s.dxf.cad_export(out)
    d = cadexport.read_dxf(out)
    by = _by_layer(d)
    assert set(by) == set(res.layers) and res.count == len(d["entities"])
    oh = p.origin[2]
    # contours: existing ones, with -E, each line at one height; majors every 5
    majors = by["L-TOPO-MAJ-E"]
    assert majors and all(e["type"] == "POLYLINE" for e in majors)
    assert all(len({round(pt[2], 3) for pt in e["points"]}) == 1 for e in majors)
    assert all(round(e["points"][0][2], 3) % 5 == 0 for e in majors)
    assert any(round(e["points"][0][2], 3) % 5 for e in by["L-TOPO-MIN-E"])
    # one design phase: what is new is -N; pens and linetypes are the table's
    assert d["layers"]["L-WALL-N"] == (5, "CONTINUOUS") and d["layers"]["LS-TOPO-ALGN"][1] == "CENTER"
    assert d["layers"]["LS-TOPO-LIMI"] == (4, "DASHED")
    assert by["L-WALL-N"][0]["closed"] and len(by["L-WALL-N"][0]["points"]) >= 4
    assert "LS-MISC" in by and "LS-TOPO-LIMI" in by and "LS-TOPO-SPOT" in by
    assert any(e["type"] == "POLYLINE" and e["closed"] for e in by["LS-TOPO-LIMI-ALL"])  # 0.45: the overall limit
    # two rows on one layer (top of slope and the base's edge, on LS-TOPO-LIMI): the layer has the first's
    # pen and linetype, the other's lines carry their own
    limi = [e for e in by["LS-TOPO-LIMI"] if e["type"] == "POLYLINE"]
    assert {(e["pen"], e["linetype"]) for e in limi} == {(0, ""), (7, "CONTINUOUS")}
    # in the map's coordinates, with heights
    line = np.array([pt for e in by["LS-TOPO-ALGN"] if e["type"] == "POLYLINE" for pt in e["points"]])
    ends = np.column_stack(p.to_map_xy(STRAIGHT[:, 0], STRAIGHT[:, 1]))  # (the line's two ends, in the map's)
    for end in ends:
        assert np.hypot(line[:, 0] - end[0], line[:, 1] - end[1]).min() < 0.01
    assert line[:, 2].min() > oh - 100
    assert "LS-PATH-N" in by and np.ptp([pt[2] for pt in by["LS-PATH-N"][0]["points"]]) >= 0
    # the plant: a circle at its mature width with a centre point, and its tag
    tree = by["LP-TREE-N"]
    circle = next(e for e in tree if e["type"] == "CIRCLE")
    assert circle["radius"] == pytest.approx(plantlife.value(p, oak, "MatureSpread")[0] / 2, rel=1e-3)
    assert any(e["type"] == "POINT" and e["points"] == circle["points"] for e in tree)
    px, py = p.to_map_xy(np.array([5.0]), np.array([6.0]))
    assert circle["points"][0][:2] == pytest.approx([px[0], py[0]], abs=1e-3) and circle["points"][0][2] > oh - 100
    assert any(e["type"] == "TEXT" and e["text"] == "Oak" for e in by["L-ANNO-LABL"])
    # never silently: what this version does not draw, and what there was nothing of
    assert any("Not drawn by this version yet" in n and "Curb face" in n for n in res.notes)
    assert any("Switched off" in n and "Soil unit lines" in n for n in res.notes)
    # the path is kept from the project's folder, and Refresh writes there again
    kept = json.loads(cached_pset(p.ifc_project, "Ridge_CadExport")["Paths"])
    assert list(kept.values()) == [out.name] and s.dxf.cad_export_path() == out
    assert res.summary() in s.dxf.cad_export_status()
    stamp = out.read_text(encoding="utf-8")
    plants.place_plant(p, oak, 15.0, 6.0, GradeSampler(p), fid=2)
    again = s.dxf.cad_export()
    assert again.path == out and out.read_text(encoding="utf-8") != stamp
    assert sum(e["type"] == "CIRCLE" for e in _by_layer(cadexport.read_dxf(out))["LP-TREE-N"]) == 2


def test_status_and_state_in_the_layers_names(s):
    p = s.project
    _site(s)
    walls = next(r for r in cadexport.DEFAULTS if r.key == "wall")
    blin = next(r for r in cadexport.DEFAULTS if r.key == "centre_line")
    (only,) = cadexport.design_phases(p)
    assert cadexport.suffix(p, walls, "E") == "-E" and cadexport.suffix(p, walls, "D") == "-D"
    assert cadexport.suffix(p, walls, only) == "-N"  # one design phase: new
    assert cadexport.suffix(p, blin, "E") == ""  # a row without status
    later = phases.add_phase(p, "Later")
    assert cadexport.suffix(p, walls, only) == "-N1" and cadexport.suffix(p, walls, later) == "-N2"
    b = states.create_state(p, "Option B")
    assert cadexport.suffix(p, walls, only, b) == "-N1-1" and cadexport.suffix(p, blin, "", b) == "-1"
    s.sid = b
    refresh(p)
    res = s.dxf.cad_export(p.path.parent / "drawings" / "option b")
    assert res.path.name == "option b.dxf" and "L-WALL-N1-1" in res.layers
    kept = json.loads(cached_pset(p.ifc_project, "Ridge_CadExport")["Paths"])
    assert "drawings/option b.dxf" in kept.values()
    s.sid = states.BASE
    assert s.dxf.cad_export_path() is None  # each phase and state has its own file


def test_a_status_typed_into_the_tables_layer_name_is_not_written_twice(s, monkeypatch):
    """Fen 261209, editing the sheet: "because the existing and proposed contours are in the sheet, I added the
    -E and -N to the end": L-TOPO-MAJ-E with status Yes is L-TOPO-MAJ-E in the drawing, never L-TOPO-MAJ-E-E."""
    from dataclasses import replace

    _site(s)
    names = {"contour_existing_major": "L-TOPO-MAJ-E", "contour_new_major": "L-TOPO-MAJ-N"}
    rows = [replace(r, layer=names.get(r.key, r.layer)) for r in cadexport.DEFAULTS]
    monkeypatch.setattr(cadexport, "table", lambda project=None: (rows, "a test's table", []))
    res = s.dxf.cad_export(s.dxf.cad_export_default())
    assert "L-TOPO-MAJ-E" in res.layers and "L-TOPO-MAJ-N" in res.layers
    assert not [n for n in res.layers if n.endswith(("-E-E", "-N-N", "-E-N", "-N-E"))]


def test_a_linked_drawing_is_said_not_to_be_exported_and_blender_reads_a_clouds_crs_quietly(s, monkeypatch, caplog):
    """Fen 261209: "Re DXF export, i assume it doesnt export the CAD context right?": right, and the notes say
    so. His Blender diagnostics: "While pointclouds.epsg_from_wkt: ModuleNotFoundError: No module named
    'pyproj'": Blender has no pyproj; the code is read from the text instead, and nothing is reported."""
    import builtins

    from ridge_core import cad, pointclouds

    _site(s)
    monkeypatch.setattr(cad, "links", lambda project: [type("L", (), {"Name": "Site Plan_Model"})()])
    res = s.dxf.cad_export(s.dxf.cad_export_default())
    assert any("Linked CAD drawings are not exported" in n and "Site Plan_Model" in n for n in res.notes)
    real = builtins.__import__

    def no_pyproj(name, *a, **k):
        if name == "pyproj":
            raise ModuleNotFoundError("No module named 'pyproj'")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pyproj)
    wkt = 'PROJCS["NAD83(2011) / Massachusetts Mainland (ftUS)",AUTHORITY["EPSG","6492"]]'
    assert pointclouds.epsg_from_wkt(wkt) == 6492 and "epsg_from_wkt" not in caplog.text


def test_the_sites_latitude_and_longitude_are_kept_in_the_ifc(s):
    """Fen 261209: Sun Position's coordinates "automatically assigned to the center of the project ... display
    as one line that I can copy into Google Maps": IFC's own place for them (IfcSite), written by QGIS, read by both."""
    p = s.project
    assert p.site_latlon() is None and p.latlon_text() == ""
    assert p.set_site_latlon(42.3601, -72.5199) is True
    lat, lon = p.site_latlon()
    assert lat == pytest.approx(42.3601, abs=1e-6) and lon == pytest.approx(-72.5199, abs=1e-6)
    assert p.latlon_text() == "42.360100, -72.519900"
    assert p.site.RefLatitude[0] == 42 and p.site.RefLongitude[0] == -72 and len(p.site.RefLatitude) == 4
    assert p.set_site_latlon(42.3601, -72.5199) is False  # (nothing written when it is the same)


def test_the_dxf_is_written_in_the_offices_coordinate_system(s):
    """Fen 261209: the lidar DEM is in one system, the office's CAD in another an inch away: "I want this perfect
    not an inch off". With an office coordinate system on the project, the DXF's coordinates are in it."""
    from pyproj import Transformer

    from ridge_core import officecrs

    p = s.project
    _site(s)
    plain = s.dxf.cad_export(s.dxf.cad_export_default())
    a = _by_layer(cadexport.read_dxf(plain.path))["LP-TREE-N"]
    here = next(e for e in a if e["type"] == "CIRCLE")["points"][0]
    other = 26986  # (Massachusetts Mainland, metres)
    said = s.set_office_crs(other)
    assert s.office_crs() == str(other) and f"EPSG:{other}" in said
    res = s.dxf.cad_export()
    b = _by_layer(cadexport.read_dxf(res.path))["LP-TREE-N"]
    there = next(e for e in b if e["type"] == "CIRCLE")["points"][0]
    x, y = Transformer.from_crs(int(p.epsg), other, always_xy=True).transform(here[0], here[1])
    assert there[:2] == pytest.approx([x, y], abs=1e-3) and there[2] == pytest.approx(
        here[2]
    )  # (heights as they are)
    assert res.notes[0].startswith(f"Coordinates are in EPSG:{other}")
    s.set_office_crs("")
    assert officecrs.code(p) is None


def test_spot_elevations_go_to_the_dxf(s):
    """0.45 (Fen 261210): spot elevations "can look like they look when you export them to DWG, a small circle with
    a cross in it, and with the elevation next to it"."""
    from ridge_core import spots

    p = s.project
    _site(s)
    g = s.spots.add_spot(xy=(0.0, 10.0))
    [m] = [x for x in spots.place(p, s.sid) if x.guid == g]
    out = s.dxf.cad_export_default()
    s.dxf.cad_export(out)
    by = _by_layer(cadexport.read_dxf(out))
    spot = by["LS-TOPO-SPOT"]
    assert any(e["type"] == "CIRCLE" and e["radius"] == pytest.approx(spots.symbol_radius(p)) for e in spot)
    assert sum(e["type"] == "POLYLINE" and len(e["points"]) == 2 for e in spot) >= 2  # the cross
    assert any(e["type"] == "TEXT" and e["text"] == m.text for e in spot)


def test_dimensions_and_leaders_go_to_the_dxf(s):
    """0.105.36 (Fen 261223): CAD style dimensions and leaders, drawn in the DXF on the office's layers: their
    lines, their ends, their text at its own height."""
    _site(s)
    d = s.kept_add("dimensions", "dimension_click", {"points": [(0.0, 10.0), (30.0, 50.0), (-6.0, 20.0)], "tol": 0.0})
    s.kept_set_option("dimensions", d, "NoteSize", 2.5)
    lead = s.kept_add("leaders", "leader_click", {"points": [(5.0, 5.0), (15.0, 12.0)], "tol": 0.0})
    s.kept_set_option("leaders", lead, "LeaderText", "Stone terrace")
    out = s.dxf.cad_export_default()
    said = s.dxf.cad_export(out)
    assert "Dimensions" not in " ".join(getattr(said, "notes", []) or [])  # (no longer "not drawn yet")
    by = _by_layer(cadexport.read_dxf(out))
    dims, notes = by["L-ANNO-DIMS"], by["L-ANNO-NOTE"]
    assert any(e["type"] == "TEXT" and e["text"] == "50.00'" for e in dims)
    assert sum(e["type"] == "POLYLINE" and not e["closed"] for e in dims) == 3  # its line, two extension lines
    assert sum(e["type"] == "POLYLINE" and e["closed"] for e in dims) == 2  # two arrowheads
    assert any(e["type"] == "TEXT" and e["text"] == "Stone terrace" for e in notes)
    assert sum(e["type"] == "POLYLINE" for e in notes) == 2  # its line with the landing; its arrowhead
    text = out.read_text(encoding="ascii")
    assert "\n 40\n2.5" in text and "\n 72\n1\n" in text  # (its height; centred on its point)


def test_contours_in_the_dxf_are_joined_into_whole_lines(s):
    """0.60.2 (Fen 261214: "could all the contour lines be "joined" so they arent tons of separate lines", "its a
    little shakey"): each contour is one polyline, not a piece per terrain tile: no two of one level and layer meet
    end to end."""
    _site(s)
    path = s.dxf.cad_export_default()
    s.dxf.cad_export(path)
    by = _by_layer(cadexport.read_dxf(path))
    for layer, ents in by.items():
        if "TOPO-MAJ" not in layer and "TOPO-MIN" not in layer:
            continue
        lines = [e for e in ents if e["type"] == "POLYLINE" and not e["closed"]]
        by_level = {}
        for e in lines:
            by_level.setdefault(round(e["points"][0][2], 3), []).append(np.array(e["points"])[:, :2])
        for level, ls in by_level.items():
            ends = np.array([q for line in ls for q in (line[0], line[-1])])
            d = np.hypot(*(ends[:, None, :] - ends[None, :, :]).T)
            np.fill_diagonal(d, np.inf)
            pair = np.arange(len(ends)) ^ 1  # (a line's own other end)
            d[np.arange(len(ends)), pair] = np.inf
            assert d.min() > 0.01, (layer, level)


def test_the_limit_of_grading_takes_in_a_tin_and_has_its_switch(s):
    """0.60.2 (Fen 261214: "The limit of grading do not appear to include TIN operations", "would love to have the TIN
    in the limit of grading", "a toggle ... to show/hide the limit of grading"): the overall limit of grading is where
    the ground changed, a TIN's change too; shown with Rail Preview off; its switch hides it."""
    from ridge_core import rails, tin

    p = s.project
    g = float(z_at(p, [[0.0, 0.0]])[0])
    op = tin.add_operation(p, "Ninety", sid=s.sid)
    for x in (-15, 15):
        tin.add_break(p, op, [[x, -15, g + 3.0], [x, 15, g + 3.0]], sid=s.sid)
    tin.add_boundary(p, op, shapely.box(-20, -20, 20, 20), sid=s.sid)
    refresh(p)
    rings = s.rails.grading_limit()
    assert rings
    area = shapely.union_all([shapely.Polygon(r[:, :2]) for r in rings])
    assert area.buffer(0.01).contains(shapely.box(-20, -20, 20, 20)) and area.area < 60 * 60  # (its boundary whole)
    s.rails.set_rail_preview("off")
    assert rails.OVERALL in s.rails.rail_preview()
    key_on = s.rails.rail_preview_key()
    s.rails.set_grading_limit(False)
    assert s.rails.rail_preview() == {} and s.rails.rail_preview_key() != key_on


def test_contours_keep_their_sharp_corners_at_paving_and_lose_only_their_wobble():
    """0.62.0 (Fen 261214: "The DWG export is smoothing the contours too much, see where there is hardscape. That mesh
    is meant to be tight to the hardscape edges, but its swimmy"): a contour turning a pad's corner keeps the corner
    where it is; a wobble of the terrain's grid along a straight run is still taken out."""
    from ridge_core import newcontours

    # along a pad's edge, round its square corner, on along the next edge; a 0.05 ft wobble on the way
    xs = np.arange(0.0, 20.01, 0.5)
    run1 = np.column_stack([xs, 0.05 * (np.arange(len(xs)) % 2)])
    run2 = np.column_stack([np.full(len(xs) - 1, 20.0), xs[1:]])
    line = shapely.LineString(np.vstack([run1, run2]))
    got = newcontours.smoothed(line)
    assert np.hypot(*(got - (20.0, 0.0)).T).min() < 1e-6  # (the corner itself, kept)
    assert shapely.LineString(got).hausdorff_distance(shapely.LineString([(0, 0), (20, 0), (20, 20)])) < 0.06
    straight = got[got[:, 0] < 19.5]
    assert len(straight) <= 4 and np.abs(straight[:, 1]).max() < 0.06  # (the wobble gone: a straight run)
