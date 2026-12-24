"""Emergency export: everything in the project as plain files that need no Ridge, with the IFC
left untouched (RDG, 261119: "if something happens to this plugin we have easy access to the data")."""

import csv
import json

import ifcopenshell
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import eject, objects, pads, plants, refresh, states, terrain, tin
from ridge_core.intake import context
from ridge_core.project import Chunk, RidgeProject
from ridge_core.sampling import GradeSampler

TILE = 50.0
TETRA = ([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)])


@pytest.fixture
def proj(synthetic_dem, tmp_path, monkeypatch):
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Escape", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    e, n = ORIGIN[0], ORIGIN[1]
    context.import_layer(
        p,
        [shapely.box(e + 10, n + 10, e + 20, n + 25)],
        [{"id": 7, "use": "barn"}],
        "Buildings",
        {"id": "int", "use": "str"},
    )
    plants.place_plant(p, plants.add_species(p, "Oak"), 5.0, 6.0, GradeSampler(p), fid=1)
    pads.add_pad(p, shapely.box(-40, -20, 20, 20), 10.5, name="House pad")
    m = np.eye(4)
    m[:3, 3] = (30.0, 40.0, 2.0)
    objects.add_mesh_element(p, Chunk.ENTOURAGE, "Bench", *TETRA, m)
    op = tin.add_operation(p, "Swale")
    tin.add_break(p, op, np.array([[60.0, 60.0, 1.0], [80.0, 62.0, 1.5], [90.0, 70.0, 2.0]]))
    it = states.create_state(p, "Option B")
    plants.place_plant(p, plants.species_types(p)["Oak"], -50.0, 30.0, GradeSampler(p), fid=2, sid=it)
    refresh.refresh(p)
    p.save(tmp_path / "project" / "site.ifc")
    return p


def test_everything_is_written_as_plain_files_and_the_ifc_is_untouched(proj, tmp_path):
    before = proj.path.read_bytes()
    in_memory = proj.model.to_string()
    out = tmp_path / "escape"
    result = eject.eject(proj, out)
    assert proj.path.read_bytes() == before and proj.model.to_string() == in_memory  # a copy, never a move
    assert result["states"] == ["Existing - Base", "Proposed - Base", "Proposed - Option B"]
    readme = (out / "README.txt").read_text(encoding="utf-8")
    assert f"EPSG:{EPSG}" in readme and "WITHOUT Ridge" in readme and "Proposed - Option B" in readme

    base = out / "Proposed - Base"
    # a clean IFC of the state: opens with nothing but IfcOpenShell, no Ridge states left in it
    flat = ifcopenshell.open(str(base / "Proposed - Base.ifc"))
    assert flat.by_type("IfcGeographicElement") and "RidgeDesignState" not in flat.to_string()

    def features(name, folder=base):
        doc = json.loads((folder / "qgis" / f"{name}.geojson").read_text(encoding="utf-8"))
        assert doc["crs"]["properties"]["name"].endswith(f":{EPSG}")
        return doc["features"]

    [building] = features("context - Buildings")
    assert building["properties"] == {"id": 7, "use": "barn"}  # attributes, the "id" field included
    assert shapely.geometry.shape(building["geometry"]).centroid.x == pytest.approx(ORIGIN[0] + 15)  # map coordinates
    [oak] = features("plants")
    assert oak["properties"]["species"] == "Oak" and oak["geometry"]["coordinates"][0] == pytest.approx(ORIGIN[0] + 5)
    [pad] = features("areas")  # 0.8.6: pads are Areas
    assert pad["properties"]["elevation"] == pytest.approx(ORIGIN[2] + 10.5) and pad["properties"]["id"] == "A1"
    assert pad["properties"]["cut_slope"] == "1:3"
    [bench] = features("objects")
    assert bench["properties"]["kind"] == "Seating" and bench["properties"]["ifc_class"] == "IfcFurniture"
    [brk] = features("tin breaks")
    assert brk["geometry"]["coordinates"][0][2] == pytest.approx(ORIGIN[2] + 1.0)  # true elevation
    levels = [f["properties"]["ELEV"] for f in features("contours")]
    assert len(levels) > 5 and all(float(v).is_integer() for v in levels)
    assert len(features("plants", out / "Proposed - Option B")) == 2  # the iteration's own plant too
    assert not (out / "Existing - Base" / "qgis" / "areas.geojson").exists()  # nothing of that sort there: no file

    # the terrain raster: on the DEM's grid, true elevations, the pad visible in it
    header, grid = _read_asc(base / "qgis" / "terrain.asc")
    # (2 ft survey cells; within the 0.001 ft the stored coordinates are rounded to, over the grid)
    assert header["dx"] == pytest.approx(2.0, abs=1e-5) and header["nodata_value"] == -9999
    col = int((ORIGIN[0] - 10 - header["xllcorner"]) / header["dx"])
    row = int(header["nrows"] - 1 - (ORIGIN[1] - header["yllcorner"]) / header["dy"])
    assert grid[row, col] == pytest.approx(ORIGIN[2] + 10.5, abs=0.01)  # inside the pad

    # Blender files: metres, X and Y from the project origin, Z true elevation
    k = proj.length_unit.metres
    names, verts = _read_obj(base / "blender" / "objects.obj")
    assert names == ["Bench"] and len(verts) == 4
    assert verts[0] == pytest.approx([30.0 * k, 40.0 * k, (2.0 + ORIGIN[2]) * k], abs=1e-3)
    t_names, t_verts = _read_obj(base / "blender" / "terrain.obj")
    assert t_names == ["Terrain"] and len(t_verts) > 1000
    rows = list(csv.reader(open(base / "blender" / "plants.csv")))
    assert (
        rows[0] == ["species", "x_m", "y_m", "z_m"]
        and rows[1][0] == "Oak"
        and float(rows[1][1]) == pytest.approx(5 * k, abs=1e-3)
    )


def _read_asc(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    header = {k.lower(): float(v) for k, v in (line.split() for line in lines[:7])}
    return header, np.array([[float(v) for v in line.split()] for line in lines[7:]])


def _read_obj(path):
    names, verts = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("o "):
            names.append(line[2:])
        elif line.startswith("v "):
            verts.append([float(v) for v in line.split()[1:]])
    return names, verts


def test_it_runs_on_its_own_from_the_command_line(proj, tmp_path):
    """The point of an emergency export is that it works when the plugins don't."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    import ridge_core

    out = tmp_path / "cli"
    # the same Ridge Core these tests import, whether or not it is pip-installed here
    src = str(Path(ridge_core.__file__).resolve().parents[1])
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [src, os.environ.get("PYTHONPATH")]))}
    run = subprocess.run(
        [sys.executable, "-m", "ridge_core.eject", str(proj.path), str(out)], capture_output=True, text=True, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "3 iterations" in run.stdout and (out / "Proposed - Base" / "qgis" / "areas.geojson").exists()
