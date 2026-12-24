"""0.105.42 (Fen 261223): Ridge's standard assemblies given to a project; a light building's shell is in
test_100_core.py."""

from test_hardscape import flat  # noqa: F401 (the fixture)


def test_a_project_is_given_ridges_standard_assemblies_once(flat):  # noqa: F811
    """Fen 261223: "Re assemblies library, can ridge have it come preloaded with standard assemblies, even if its
    not connected to an office folder?"; "just propose a starter set and starter materials for now, and we can
    refine". At its first Refresh a project gets the standard set (paving, walls, planting), with no office folder;
    once: one deleted since stays deleted, one the project already has by name is left as it is."""
    from test_grading import _session

    from ridge_core import assemblies, carbon, hardscape, panel

    p = flat
    s = _session(p)
    mine = assemblies.create(p, assemblies.HARDSCAPE, "Concrete walk", [("Concrete", 5.0)])  # (its own, by that name)
    assert len(assemblies.all_assemblies(p)) == 1
    s.core_refresh()
    names = {t.Name for t in assemblies.all_assemblies(p)}
    assert names == set(assemblies.STARTER) and len(names) > 25
    assert assemblies.layers(p, mine) == [("Concrete", 5.0)]  # (the project's own kept)
    for use in (assemblies.HARDSCAPE, assemblies.WALL, assemblies.PLANTING):
        assert len(assemblies.all_assemblies(p, use)) >= 4, use
    # every material of the set is one Ridge knows: its look, and whether its carbon is counted
    for _use, layers in assemblies.STARTER.values():
        for material, inches in layers:
            assert material in hardscape.MATERIALS and material in carbon.SOURCE_ROW and inches > 0, material
    # offered where an assembly is chosen
    walls = dict(panel.assembly_field(p, assemblies.WALL).choices)
    assert "Dry-laid stone wall" in walls.values() and "Concrete walk" not in walls.values()
    # once: one deleted stays deleted
    assemblies.remove(p, assemblies.find(p, "Timber wall"))
    s.core_refresh()
    assert assemblies.find(p, "Timber wall") is None and assemblies.ensure_standard(p) == 0


def test_a_geotiff_is_draped_from_its_own_file_and_has_an_opacity(flat, tmp_path):  # noqa: F811
    """Fen 261223: "QGIS Rasters should be its own carrot, could this also just be rasters, and allow you to open a
    raster from a tif file? And could this have transparency, and by default be wrapped to the terrain?" Where a
    GeoTIFF lies is read from its own tags with Python alone (Blender has no GDAL): checked here against what
    rasterio wrote; one in another coordinate system, or rotated, is refused in words; the file is named by its
    path from the project, never copied."""
    import numpy as np
    import pytest
    import rasterio
    from rasterio.transform import Affine, from_origin
    from test_grading import _session

    from ridge_core import ctxrasters

    p = flat
    p.path = tmp_path / "Project" / "site.ifc"
    p.path.parent.mkdir()
    s = _session(p)
    e0, n0 = p.to_map_xy(np.array([-40.0]), np.array([60.0]))  # (its upper left corner, in the map's coordinates)
    e0, n0 = float(e0[0]), float(n0[0])
    px = 0.5 * p.map_scale
    pic = np.full((3, 80, 120), 200, np.uint8)

    def write(name, transform, crs=None, **more):
        f = tmp_path / "Aerials" / name
        f.parent.mkdir(exist_ok=True)
        with rasterio.open(f, "w", driver="GTiff", width=120, height=80, count=3, dtype="uint8",
                           crs=crs or f"EPSG:{p.epsg}", transform=transform, **more) as dst:  # fmt: skip
            dst.write(pic)
        return f

    f = write("aerial.tif", from_origin(e0, n0, px, px))
    frame = ctxrasters.picture_frame(f)
    with rasterio.open(f) as src:
        assert frame["bounds"] == pytest.approx(tuple(src.bounds)) and (frame["width"], frame["height"]) == (120, 80)
        assert frame["epsg"] == p.epsg
    ident = s.add_raster_file(f)
    (row,) = ctxrasters.rasters(p)
    assert row["id"] == ident and row["name"] == "aerial" and row["source"] == "file" and row["opacity"] == 1.0
    assert row["bounds"] == pytest.approx([-40.0, 20.0, 20.0, 60.0], abs=0.01)  # (120 x 80 pixels of half a foot)
    assert row["file"] == "../Aerials/aerial.tif" and ctxrasters.path_of(p, row) == f  # (named from the project)
    assert s.add_raster_file(f) == ident and len(ctxrasters.rasters(p)) == 1  # (the same file: the same raster)
    # draped on the ground, as QGIS's pictures are
    verts, faces, uv = ctxrasters.drape(row["bounds"], lambda xy: np.zeros(len(xy)))
    assert len(faces) and uv.min() >= 0.0 and uv.max() <= 1.0
    # its opacity
    assert s.set_raster_opacity(ident, 0.4) and ctxrasters.get(p, ident)["opacity"] == 0.4
    assert not s.set_raster_opacity(ident, 0.4) and s.set_raster_opacity(ident, 7) is True
    assert ctxrasters.get(p, ident)["opacity"] == 1.0  # (kept between none and all)
    # a BigTIFF, and one whose pixels are points
    big = write("big.tif", from_origin(e0, n0, px, px), BIGTIFF="YES")
    assert ctxrasters.picture_frame(big)["bounds"] == pytest.approx(frame["bounds"])
    # refused, in words
    other = write("other.tif", from_origin(-72.6, 42.4, 1e-5, 1e-5), crs="EPSG:4326")
    with pytest.raises(ValueError, match="EPSG:4326"):
        s.add_raster_file(other)
    turned = write("turned.tif", Affine(px * 0.8, px * 0.6, e0, px * 0.6, -px * 0.8, n0))
    with pytest.raises(ValueError, match="rotated"):
        ctxrasters.picture_frame(turned)
    with pytest.raises(ValueError, match="not there"):
        s.add_raster_file(tmp_path / "missing.tif")
    # a picture with a world file beside it
    from PIL import Image

    png = tmp_path / "Aerials" / "scan.png"
    Image.new("RGB", (120, 80), (10, 120, 30)).save(png)
    png.with_suffix(".pgw").write_text(f"{px}\n0\n0\n{-px}\n{e0 + px / 2}\n{n0 - px / 2}\n", encoding="utf-8")
    assert ctxrasters.picture_frame(png)["bounds"] == pytest.approx(frame["bounds"])
    plain = tmp_path / "Aerials" / "plain.png"
    Image.new("RGB", (4, 4)).save(plain)
    with pytest.raises(ValueError, match="does not say where it lies"):
        ctxrasters.picture_frame(plain)
