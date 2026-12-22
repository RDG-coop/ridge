import ifcopenshell.util.element
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import earthworks, pads, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh

TILE = 50.0
CELL = 2.0  # synthetic DEM spacing (ft)


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Earthworks", EPSG, *ORIGIN, tile_size=TILE)
    p.tiles = terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata)
    for key, tin in p.tiles.items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    return p


def expected(p, poly, pad_z, slope=3.0):
    """Independent answer: apply the pad formula to every unique grid point."""
    pts = np.vstack([t.points for t in p.tiles.values()])
    _, first = np.unique(np.round(pts[:, :2], 6), axis=0, return_index=True)
    pts = pts[first]
    reach = shapely.distance(poly, shapely.points(pts[:, :2])) / slope
    dz = pad_z + np.clip(pts[:, 2] - pad_z, -reach, reach) - pts[:, 2]
    return float(-dz[dz < 0].sum() * CELL * CELL), float(dz[dz > 0].sum() * CELL * CELL)


def test_volumes_match_an_independent_grid_calculation(proj):
    p = proj
    poly = shapely.box(-40, -20, 20, 20)
    pad = pads.add_pad(p, poly, 10.5, name="House pad")
    refresh(p)
    [row] = earthworks.summary(p)
    cut, fill = expected(p, poly, 10.5)
    assert row["name"] == "House pad"
    assert row["cut"] == pytest.approx(cut, rel=1e-4) and row["fill"] == pytest.approx(fill, rel=1e-4)
    assert row["cut"] > 0 and row["fill"] > 0  # the synthetic hill is cut on one side, filled on the other
    # standard IFC quantities in the file's own volume unit: cubic feet in a feet project
    # (format 1 declared cubic metres, so other software showed m³ in a feet project)
    els = earthworks.elements(p)
    assert {e.is_a() for e in els} == {"IfcEarthworksCut", "IfcEarthworksFill"}
    q = next(
        ifcopenshell.util.element.get_psets(e, qtos_only=True)["Qto_EarthworksCutBaseQuantities"]
        for e in els
        if e.is_a("IfcEarthworksCut")
    )
    assert q["UndisturbedVolume"] == pytest.approx(cut, rel=1e-4)
    volume_unit = next(u for u in p.ifc_project.UnitsInContext.Units if u.UnitType == "VOLUMEUNIT")
    assert volume_unit.is_a("IfcConversionBasedUnit") and volume_unit.Name.startswith("cubic ")
    assert p.volume_unit_m3 == pytest.approx(p.length_unit.metres**3)


def test_moving_the_pad_regrades_and_updates_volumes(proj):
    p = proj
    pad = pads.add_pad(p, shapely.box(-40, -20, 20, 20), 10.5, name="Pad")
    refresh(p)
    before = earthworks.summary(p)[0]
    moved = shapely.box(-10, -20, 50, 20)
    pads.edit_pad(p, pad, polygon_local=moved)
    refresh(p)
    after = earthworks.summary(p)[0]
    cut, fill = expected(p, moved, 10.5)
    assert after["cut"] == pytest.approx(cut, rel=1e-4) and after["fill"] == pytest.approx(fill, rel=1e-4)
    assert (after["cut"], after["fill"]) != (before["cut"], before["fill"])
    assert len(earthworks.elements(p)) == 2  # old earthworks replaced, not accumulated


def test_only_a_changed_operations_earthworks_are_written_again(proj):
    """0.60.0 (Fen 261213, the speed build: "Cut and fill (earthworks) written per operation"): at a regrade an
    operation whose cut and fill are as they were keeps its earthworks; only the changed one's are written again
    (until then every earthwork was removed and written again at every regrade)."""
    p = proj
    a = pads.add_pad(p, shapely.box(-40, -20, -10, 20), 10.5, name="A")
    pads.add_pad(p, shapely.box(20, -20, 50, 20), 9.0, name="B")
    refresh(p)

    def by_source():
        out = {}
        for el in earthworks.elements(p, states.BASE):
            src = ifcopenshell.util.element.get_pset(el, "Ridge_Earthworks")["Source"]
            out.setdefault(src, set()).add(el.id())
        return out

    first = by_source()
    assert len(first) == 2 and all(earthworks.key_of(e) for e in earthworks.elements(p))
    pads.edit_pad(p, a, elevation_local=11.0)
    refresh(p)
    then = by_source()
    b = next(e for e in p.model.by_type("IfcAnnotation") if e.Name == "B")
    assert then[b.GlobalId] == first[b.GlobalId]  # B's as they were: the same elements
    assert then[a.GlobalId] != first[a.GlobalId]  # A's written again
    assert len(earthworks.elements(p)) == 4 or len(earthworks.elements(p)) == len(first[a.GlobalId]) + len(
        first[b.GlobalId]
    )


def test_iterations_have_their_own_volumes(proj):
    p = proj
    pad = pads.add_pad(p, shapely.box(-40, -20, 20, 20), 4.0, name="Pad")
    same = states.create_state(p, "Same")
    lower = states.create_state(p, "Lower")
    refresh(p)
    pads.edit_pad(p, pad, elevation_local=0.0, sid=lower)
    refresh(p)
    base, inherited, low = (earthworks.summary(p, s)[0] for s in (states.BASE, same, lower))
    assert inherited == base  # an iteration with the same pads shows Base's volumes
    assert low["cut"] != base["cut"]
    cut, fill = expected(p, shapely.box(-40, -20, 20, 20), 0.0)
    assert low["cut"] == pytest.approx(cut, rel=1e-4) and low["fill"] == pytest.approx(fill, rel=1e-4)


def test_cubic_yards(proj):
    assert earthworks.cubic_yards(27.0, proj) == pytest.approx(1.0, rel=1e-5)  # 27 ft3 = 1 yd3 (survey ft ~2 ppm)


def test_cut_and_fill_solids_are_closed_and_match_the_volume(proj):
    """3D solids are stored as each earthworks element's Body geometry."""
    p = proj
    poly = shapely.box(-40, -20, 20, 20)
    pads.add_pad(p, poly, 10.5, name="Pad")
    refresh(p)
    cut, fill = expected(p, poly, 10.5)
    for el in earthworks.elements(p):
        body = [r for r in el.Representation.Representations if r.RepresentationIdentifier == "Body"]
        assert body, el
        fs = body[0].Items[0]
        v = np.array(fs.Coordinates.CoordList)
        t = np.array(fs.CoordIndex) - 1
        e = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
        _, counts = np.unique(e, axis=0, return_counts=True)
        assert (counts == 2).all()  # watertight
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        vol = abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
        want = cut if el.is_a("IfcEarthworksCut") else fill
        assert vol == pytest.approx(want, rel=0.05)


def test_contours_from_a_tin():
    from ridge_core.terrain import contour_segments

    xs, ys = np.meshgrid(np.arange(11.0), np.arange(11.0))
    pts = np.column_stack([xs.ravel(), ys.ravel(), xs.ravel() * 0.5])
    idx = np.arange(121).reshape(11, 11)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel()
    tris = np.vstack([np.column_stack([a, c, b]), np.column_stack([b, c, d])])
    seg, lev = contour_segments(pts, tris, 1.0)
    inner = (lev > 0.5) & (lev < 4.5)
    seg, lev = seg[inner], lev[inner]
    assert set(np.round(lev, 6)) == {1.0, 2.0, 3.0, 4.0}
    assert np.allclose(seg[:, :, 2], lev[:, None])
    assert np.allclose(seg[:, :, 0], lev[:, None] / 0.5)
    length = np.linalg.norm(seg[:, 1] - seg[:, 0], axis=1)
    for L in (1.0, 2.0, 3.0, 4.0):
        assert length[np.isclose(lev, L)].sum() == pytest.approx(10.0)
