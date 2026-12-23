"""The IFC as other software checks it (buildingSMART's validation service, RDG 261120).

RDG's Site C file failed these rules; each test writes a small project the same way and
checks the rule as the validator states it."""

import os

import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.validate
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import __version__, housekeeping, pads, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from sitecoords import E, N  # (the test site, by distance from its corner)

TILE = 50.0


@pytest.fixture
def saved(synthetic_dem, tmp_path):
    """A project with a pad cut into the slope and filled (so there is a cut and a fill), refreshed
    twice (shapes and styles replaced) and saved."""
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Valid", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    pad = pads.add_pad(p, shapely.box(-20, -20, 20, 20), 2.0)
    refresh(p)
    pads.edit_pad(p, pad, elevation_local=3.0, sid=states.BASE)
    refresh(p)  # the pad's outline and its earthworks replaced: the old shapes must not linger
    path = p.save(tmp_path / "valid.ifc")
    return p, ifcopenshell.open(str(path)), path


def test_header_names_ridge_and_the_view(saved):
    _p, f, path = saved
    assert f.header.file_description.description == ("ViewDefinition [ReferenceView]",)
    company, app, version = f.header.file_name.originating_system.split(" - ")
    assert (company, app, version) == ("Regenerative Design Group", "Ridge", __version__)
    assert f.header.file_name.name == path.name  # (was /dev/null)


def test_every_context_is_georeferenced_alike(saved):
    """GRF001: the plan context had no coordinate operation."""
    _p, f, _ = saved
    contexts = [
        c
        for c in f.by_type("IfcGeometricRepresentationContext")
        if not c.is_a("IfcGeometricRepresentationSubContext")
    ]
    assert len(contexts) >= 2
    ops = [c.HasCoordinateOperation for c in contexts]
    assert all(len(o) == 1 for o in ops)
    keys = {
        tuple((k, v) for k, v in o[0].get_info(recursive=False).items() if k not in ("id", "SourceCRS")) for o in ops
    }
    assert len(keys) == 1


def test_cuts_void_the_terrain_and_are_not_in_the_site(saved):
    """IfcFeatureElement.NotContained and IfcEarthworksCut.VoidsElements (2 errors on Site C)."""
    _p, f, _ = saved
    cuts = f.by_type("IfcEarthworksCut")
    assert cuts
    for c in cuts:
        assert not c.ContainedInStructure
        assert len(c.VoidsElements) == 1
        host = c.VoidsElements[0].RelatingBuildingElement
        assert host.is_a("IfcGeographicElement") and host.PredefinedType == "TERRAIN"
    assert all(f_.ContainedInStructure for f_ in f.by_type("IfcEarthworksFill"))  # fills are things in the site


def test_no_shapes_or_colours_left_unused(saved):
    """IfcShapeModel WR11 (2 errors) and IFC106 (10 warnings): leftovers of replaced shapes and styles."""
    _p, f, _ = saved
    assert not [r for r in f.by_type("IfcShapeRepresentation") if f.get_total_inverses(r) == 0]
    for cls in ("IfcColourRgb", "IfcSurfaceStyleShading", "IfcSurfaceStyleRendering"):
        assert not [e for e in f.by_type(cls, include_subtypes=False) if f.get_total_inverses(e) == 0], cls


def test_closed_solids_are_closed(saved):
    """GEM001: a cut or fill solid marked closed had edges used 4 and 6 times."""
    _p, f, _ = saved
    for fs in f.by_type("IfcTriangulatedFaceSet"):
        if fs.Closed:
            assert housekeeping.is_closed(fs.Coordinates.CoordList, np.asarray(fs.CoordIndex) - 1)


def test_lines_never_repeat_a_point(saved, tmp_path):
    """GEM112 (11 errors): a point straight after itself, in contours and outlines."""
    p, _f, _ = saved
    m = p.model
    pl = m.createIfcCartesianPointList3D([[0.0, 0, 0], [1.0, 0, 0], [1.0, 0, 0], [1.0 + 1e-7, 1, 0], [2.0, 2, 0]])
    bad = m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex([1, 2, 3, 4, 5])], False)
    m.createIfcGeometricCurveSet([bad])
    f = ifcopenshell.open(str(p.save(tmp_path / "again.ifc")))
    tol = housekeeping._tolerance(f)
    for curve in f.by_type("IfcIndexedPolyCurve"):
        coords = np.asarray(curve.Points.CoordList, float)
        parts = [np.asarray(s.wrappedValue) - 1 for s in curve.Segments] if curve.Segments else [range(len(coords))]
        for idx in parts:
            c = coords[list(idx)]
            assert (np.linalg.norm(np.diff(c, axis=0), axis=1) > tol).all()


def test_the_file_passes_ifcopenshells_schema_and_rule_checks(saved):
    _p, _f, path = saved
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(str(path), log, express_rules=True)
    problems = [s for s in log.statements if s.get("level", "").lower() == "error"]
    assert not problems, problems[:5]


def test_tidy_is_safe_to_run_again(saved):
    p, _f, path = saved
    assert housekeeping.tidy(p, path) == {}  # nothing left to change


@pytest.fixture
def full(synthetic_dem, tmp_path):
    """A project with most of what Ridge writes: a pad, an Alignment with a station, an iteration with
    an Area of its own, refreshed and saved."""
    from ridge_core import grading, stations

    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Valid", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    pads.add_pad(p, shapely.box(-20, -20, 20, 20), 2.0)
    lin = grading.add_linear(p, [(-80.0, -60.0, 0.0), (0.0, -70.0, 0.0), (70.0, -40.0, 0.0)], name="Path")
    stations.add(p, lin, states.BASE, station=50.0, name="Gate")
    it = states.create_state(p, "Iteration 1")
    grading.add_area(p, shapely.box(-10, 60, 10, 80), 2.0, name="House pad", sid=it)
    from ridge_core import hardscape

    hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(lin))  # (0.12)
    hardscape.add(p, hardscape.AREA, "Patio", coords=[(-15, -15), (15, -15), (15, 15), (-15, 15)])
    refresh(p)
    path = p.save(tmp_path / "full.ifc")
    return p, path


def test_the_schema_holds_with_its_where_rules(full):
    """The file against the IFC 4.3 schema, WHERE rules included, as validate.buildingsmart.org's
    first check does (0.11: run on every full test run)."""

    class Log:
        def __init__(self):
            self.lines = []

        def error(self, msg, *a, **k):
            self.lines.append(str(msg))

        warning = info = debug = error

    _p, path = full
    log = Log()
    ifcopenshell.validate.validate(ifcopenshell.open(str(path)), log, express_rules=True)
    assert not log.lines, "\n".join(log.lines[:20])


# Allowed, each with its reason (none since 0.11.1: new projects are in international feet, so
# PJS001's unit names pass)
KNOWN: tuple = ()


@pytest.mark.skipif(not os.environ.get("RIDGE_GHERKIN_RULES"), reason="buildingSMART's rules not set up here")
def test_buildingsmarts_normative_rules_pass(full):
    """buildingSMART's own rules (ifc-gherkin-rules, as the Validation Service runs them), with
    their own Python (RIDGE_GHERKIN_PYTHON); see docs/DEVELOPMENT.md. No ERROR outcome but the
    known ones (KNOWN)."""
    import json
    import subprocess
    from pathlib import Path

    _p, path = full
    tool = Path(__file__).resolve().parents[2] / "tools" / "validate_ifc.py"
    py = os.environ.get("RIDGE_GHERKIN_PYTHON", "python3")
    out = path.with_suffix(".json")
    r = subprocess.run([py, str(tool), str(path), "--rules", os.environ["RIDGE_GHERKIN_RULES"], "--json", str(out)],
                       capture_output=True, text=True, timeout=1800)  # fmt: skip
    assert out.exists(), r.stdout[-2000:] + r.stderr[-2000:]
    found = json.loads(out.read_text(encoding="utf-8"))
    errors = [o for o in found if o["severity"] == "ERROR" and not (KNOWN and o["feature"].startswith(KNOWN))]
    assert not errors, "\n".join(f"{o['feature']}: #{o.get('instance_id')} {o.get('expected')}" for o in errors[:10])


def test_a_line_all_at_one_place_keeps_a_valid_list_of_segments(saved, tmp_path):
    """0.51 (second review; 13 in Site A' file): tidying a line whose points were all at one place left it
    with an empty list of segments, which the IFC schema forbids. It is left as it is; one already emptied by an
    older Ridge is given no list, which means straight through its points."""
    p, _f, _ = saved
    m = p.model
    pl = m.createIfcCartesianPointList3D([[5.0, 5, 0], [5.0, 5, 0], [5.0, 5, 0]])
    spot = m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex([1, 2, 3])], False)
    pl2 = m.createIfcCartesianPointList3D([[7.0, 7, 0], [7.0, 7, 0]])
    emptied = m.createIfcIndexedPolyCurve(pl2, [m.createIfcLineIndex([1, 2])], False)
    emptied.Segments = []
    m.createIfcGeometricCurveSet([spot, emptied])
    f = ifcopenshell.open(str(p.save(tmp_path / "again.ifc")))
    for curve in f.by_type("IfcIndexedPolyCurve"):
        assert curve.Segments is None or len(curve.Segments) >= 1
        for s in curve.Segments or ():
            assert len(s.wrappedValue) >= 2


def test_no_computers_folders_are_kept_with_context(tmp_path):
    """0.56.3 (the review of 0.56, F5). Every context feature brought in from a QGIS layer carried the layer's
    whole source: on Site A 124 times "/Users/<name>/Library/CloudStorage/GoogleDrive-<the account>/Shared
    drives/…". CONTRIBUTING rule 8: nothing about one computer goes in the IFC. Only the file's name is kept;
    a file written before is cleaned at its next save, and the second save changes nothing."""
    import shapely

    from ridge_core import context_read, housekeeping
    from ridge_core.intake import context
    from ridge_core.project import RidgeProject

    assert context_read.source_name("/Users/someone/Drive-a@b.org/Site/Fences 261104.shp|layername=Fences") == (
        "Fences 261104.shp")  # fmt: skip
    assert context_read.source_name(r"C:\Users\someone\Site\Fences.gpkg") == "Fences.gpkg"
    assert context_read.source_name("Fences.shp") == "Fences.shp" and context_read.source_name("") == ""
    assert context_read.source_name("dbname='x' host=10.0.0.4 user=someone") == ""
    p = RidgeProject.create("Paths", 6590, E(810), N(710), 950.0)
    flat = type("Flat", (), {"sample": lambda self, xy: np.zeros(len(np.atleast_2d(xy)))})()
    line = shapely.LineString([(E(810), N(710)), (E(860), N(740))])
    [el] = context.import_layer(p, [line], [{"name": "fence"}], "Fences", {"name": "str"},
                                source="/Users/someone/Drive-a@b.org/Site/Fences.shp", grade=flat)  # fmt: skip
    assert p.pset_values(el, "Ridge_Source")["SourceFile"] == "Fences.shp"
    p.set_pset(el, "Ridge_Source", {"SourceFile": "/Users/someone/Drive-a@b.org/Site/Fences.shp"})  # (an older file)
    assert housekeeping.no_computer_paths(p) == 1
    assert p.pset_values(el, "Ridge_Source")["SourceFile"] == "Fences.shp"
    assert housekeeping.no_computer_paths(p) == 0  # nothing the second time
    # a layer's own field that holds a computer's folder (Fen 261213: "sure blank them, we dont need that data
    # once its in ridge"): QGIS's merge tool writes a "path" field; Site A' survey contours had 98
    no = context_read.no_folders
    assert no("/Users/someone/Library/CloudStorage/Drive-a@b.org/Site/Survey Contours.shp") == ""
    assert no(r"C:\\Users\\someone\\Site\\a.shp") == "" and no(r"\\\\server\\share\\a.shp") == ""
    assert no("file:///home/someone/a.gpkg") == "" and no("/a/b/c.shp") == ""
    for kept in ("fence", "N/A", "1/2 inch", "and/or", "/", "A: yes", 12.5, None, "path", "https://example.org/a"):
        assert no(kept) == kept, kept
    [el2] = context.import_layer(p, [line], [{"name": "fence", "path": "/Users/someone/Site/Fences.shp"}], "More",
                                 {"name": "str", "path": "str"}, source="Fences.shp", grade=flat)  # fmt: skip
    assert p.pset_values(el2, "Ridge_Attributes")["path"] == "" and p.pset_values(el2, "Ridge_Attributes")["name"]
    p.set_pset(el2, "Ridge_Attributes", {"path": "/Users/someone/Site/Fences.shp"})  # (an older file)
    assert housekeeping.no_computer_paths(p) == 1 and housekeeping.no_computer_paths(p) == 0
    assert p.pset_values(el2, "Ridge_Attributes")["path"] == ""
    text = p.model.to_string() if hasattr(p.model, "to_string") else p.model.wrapped_data.to_string()
    assert "/Users/" not in text


def test_a_plugin_is_updated_from_its_zip_or_the_folder_it_was_opened_into(tmp_path):
    """0.56.4 (Fen 261213, a screenshot: "when I hit the button to update ridge from zip, it doesnt seem zip files
    ... That happens in both apps, QGIS and Blender"). Both buttons open on the newest zip in Downloads; a download
    already opened into a folder is taken too, put back into a zip laid out as the plugin's own."""
    import time
    import zipfile

    from ridge_core import pluginzip

    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    old, new = downloads / "ridge_blender-0.56.2.zip", downloads / "ridge_blender-0.56.3.zip"
    for f in (old, new, downloads / "ridge_qgis-0.56.3.zip"):
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("x", "x")
    os.utime(old, (time.time() - 100, time.time() - 100))
    assert pluginzip.newest("ridge_blender", str(downloads)) == str(new)
    assert pluginzip.newest("ridge_qgis", str(downloads)).endswith("ridge_qgis-0.56.3.zip")
    assert pluginzip.newest("ridge_blender", str(tmp_path / "nowhere")) == ""
    assert pluginzip.as_zip(str(new), "blender_manifest.toml") == str(new)  # a zip: as it is
    # Blender's, opened into a folder: its files at the zip's root, wherever in the folder one was picked
    b = downloads / "ridge_blender-0.56.4"
    (b / "ridge_core").mkdir(parents=True)
    (b / "blender_manifest.toml").write_text('version = "0.56.4"', encoding="utf-8")
    (b / "__init__.py").write_text("", encoding="utf-8")
    (b / "ridge_core" / "panel.py").write_text("", encoding="utf-8")
    for chosen in (b, b / "blender_manifest.toml"):
        names = set(zipfile.ZipFile(pluginzip.as_zip(str(chosen), "blender_manifest.toml")).namelist())
        assert names == {"blender_manifest.toml", "__init__.py", "ridge_core/panel.py"}, names
    # QGIS's, opened into a folder holding ridge_qgis/: its files under ridge_qgis/
    q = downloads / "ridge_qgis-0.56.4" / "ridge_qgis"
    q.mkdir(parents=True)
    (q / "metadata.txt").write_text("version=0.56.4", encoding="utf-8")
    (q / "dock.py").write_text("", encoding="utf-8")
    for chosen in (q.parent, q, q / "metadata.txt"):
        names = set(zipfile.ZipFile(pluginzip.as_zip(str(chosen), "metadata.txt", top="ridge_qgis")).namelist())
        assert names == {"ridge_qgis/metadata.txt", "ridge_qgis/dock.py"}, (chosen, names)
    with pytest.raises(ValueError, match="neither"):
        pluginzip.as_zip(str(tmp_path / "Site A.blend"), "blender_manifest.toml")
