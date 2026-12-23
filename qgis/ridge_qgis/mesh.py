"""Terrain to QGIS mesh layers.

QGIS reads meshes through MDAL. Ridge writes the terrain resolved for a state
(existing, or finished grade) to a 2DM file in the project's .ridge_cache,
in map coordinates, merging tiles and welding their shared edge vertices.
Files are keyed by the tiles they contain, so an unchanged view is reused.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from .ridge_core import terrain
from .ridge_core.merge import cache_dir, temp_path


def _view_key(view: dict) -> str:
    h = hashlib.sha1()
    for key in sorted(view):
        h.update(f"{key}:{view[key].GlobalId};".encode())
    return h.hexdigest()[:12]


def merged_tin(project, view: dict):
    """Welded view in map coordinates."""
    p, t = terrain.merged_view(view)
    return project.map_points(p), t  # (with the map scale: 0.11.1)


def write_2dm(path: Path, points, triangles):
    """Write a TIN as a 2DM mesh file (MDAL)."""
    n = len(points)
    with open(path, "w", encoding="utf-8") as f:
        f.write("MESH2D\n")
        nd = np.column_stack([np.arange(1, n + 1), points])
        np.savetxt(f, nd, fmt="ND %d %.4f %.4f %.4f")
        e = np.column_stack([np.arange(1, len(triangles) + 1), triangles + 1, np.ones(len(triangles), int)])
        np.savetxt(f, e, fmt="E3T %d %d %d %d %d")


def terrain_mesh_file(project, sid: str, kind: str) -> Path:
    """kind 'EXISTING' or 'FINISHED'. Returns the path of an up-to-date 2DM file."""
    view = terrain.terrain_view(project, sid, kind)
    path = cache_dir(project.path) / f"{Path(project.path).stem}.{kind.lower()}.{_view_key(view)}.2dm"
    if not path.exists():
        pts, tris = merged_tin(project, view)
        tmp = temp_path(path)
        write_2dm(tmp, pts, tris)
        tmp.replace(path)
    return path
