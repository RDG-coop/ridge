"""Context rasters (0.105.28): the project's line about each picture, and the grid it is draped on."""

import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import ctxrasters


def test_a_rasters_picture_is_kept_shown_hidden_and_taken_off(flat, tmp_path):  # noqa: F811
    """Fen 261222: "raster context ... draped on the terrain? ... in Context theres another carrot menu after QGIS
    called QGIS Rasters". The project keeps a line a raster: its name, its picture's file (relative to the
    project's folder, in Ridge Files › Rasters) and the ground it covers; the same name again is the same raster;
    hidden and shown; taken off, its picture's file stays."""
    p = flat
    with pytest.raises(ValueError, match="Save the project first"):
        ctxrasters.file_for(p, "Aerial")
    p.save(tmp_path / "site.ifc")
    f = ctxrasters.file_for(p, "Aerial 2024: north/south")
    assert f.parent == tmp_path / "Ridge Files" / "Rasters" and f.name == "Aerial 2024_ north_south.png"
    f.write_bytes(b"png")
    ident = ctxrasters.add(p, "Aerial 2024: north/south", f, (0, 0, 400, 300))
    (r,) = ctxrasters.rasters(p)
    assert r == {
        "id": ident,
        "name": "Aerial 2024: north/south",
        "file": "Ridge Files/Rasters/" + f.name,
        "bounds": [0.0, 0.0, 400.0, 300.0],
        "hidden": False,
        "opacity": 1.0,
        "source": "qgis",
    }  # fmt: skip  (0.105.42: its opacity, and where it came from)
    assert ctxrasters.path_of(p, r) == f and ctxrasters.get(p, ident) == r
    assert ctxrasters.add(p, "Aerial 2024: north/south", f, (10, 10, 200, 100)) == ident  # (again: the same one)
    assert len(ctxrasters.rasters(p)) == 1 and ctxrasters.get(p, ident)["bounds"] == [10.0, 10.0, 200.0, 100.0]
    assert ctxrasters.set_hidden(p, ident, True) and not ctxrasters.set_hidden(p, ident, True)
    assert ctxrasters.get(p, ident)["hidden"]
    with pytest.raises(ValueError, match="empty"):
        ctxrasters.add(p, "Bad", f, (0, 0, 0, 10))
    assert "no longer draped" in ctxrasters.remove(p, ident) and ctxrasters.rasters(p) == [] and f.exists()
    f.unlink()
    assert ctxrasters.picture_size((0, 0, 400, 300)) == (4096, 3072)
    assert ctxrasters.picture_size((0, 0, 100, 400), 1000) == (250, 1000)


def test_the_grid_a_picture_is_draped_on_follows_the_ground_and_leaves_out_where_there_is_none():
    """The picture's rectangle as a grid on the ground: each corner's height from the terrain, its place in the
    picture (0 to 1 across, 0 to 1 up); cells with no ground under a corner are left out."""

    def sample(xy):
        z = 100.0 + 0.1 * xy[:, 0]
        z[xy[:, 0] > 300.0] = np.nan  # (no ground east of 300)
        return z

    verts, faces, uv = ctxrasters.drape((0, 0, 400, 200), sample, cells=40, over=False)
    assert verts[:, 0].max() <= 300.0 and verts[:, 0].min() == 0.0 and len(faces) == 30 * 20
    assert np.allclose(verts[:, 2], 100.0 + 0.1 * verts[:, 0])
    assert np.allclose(uv[:, 0], verts[:, 0] / 400.0) and np.allclose(uv[:, 1], verts[:, 1] / 200.0)
    assert faces.max() == len(verts) - 1 and faces.min() == 0
    # over the ground round each corner (the way it is draped): never under it, at most a cell's rise above it
    high, faces2, _uv = ctxrasters.drape((0, 0, 400, 200), sample, cells=40)
    own = 100.0 + 0.1 * high[:, 0]
    assert len(faces2) == len(faces) and (high[:, 2] >= own - 1e-9).all() and (high[:, 2] <= own + 1.0 + 1e-9).all()
    assert high[:, 2].max() > own.max() - 1e-9 and np.isfinite(high).all()
