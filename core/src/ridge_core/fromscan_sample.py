"""A made-up Ridge Points (Ridge-PCC) GeoPackage, shaped as its contract says (v1's trees; v4's walls, roofs
and openings; v5's wall faces, roof steps, trunks and how each tree was found), for the tests and the sample
site: RDG's real scans are private.

Written with sqlite3 alone (a GeoPackage is SQLite; each geometry the GP header, then its WKB)."""

from __future__ import annotations

import sqlite3
import struct

import shapely


def _blob(g, srs=6590):
    """A GeoPackage geometry: its header (no envelope), then the WKB."""
    return b"GP" + bytes([0, 1]) + struct.pack("<i", srs) + shapely.to_wkb(g, output_dimension=3)


def write_gpkg(
    path,
    trees=(),
    buildings=(),
    walls=(),
    roofs=(),
    openings=(),
    version=4,
    units="US survey foot",
    faces=(),
    steps=(),
    trunks=(),
):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT)")
    con.execute(
        "CREATE TABLE run_info (contract_version INTEGER, plugin_version TEXT, run_at TEXT, crs TEXT, "
        "units TEXT, notes TEXT)"
    )
    con.execute(
        "INSERT INTO run_info VALUES (?, '0.4.0', '2026-12-06T13:00:00', 'EPSG:6590 NAD83(2011) / "
        "Massachusetts Mainland (ftUS)', ?, '')",
        (version, units),
    )

    def table(name, cols, rows):
        con.execute(f"CREATE TABLE {name} (fid INTEGER PRIMARY KEY, geom BLOB, {', '.join(cols)})")
        con.execute("INSERT INTO gpkg_geometry_columns VALUES (?, 'geom')", (name,))
        for g, *vals in rows:
            con.execute(
                f"INSERT INTO {name} (geom, {', '.join(c.split()[0] for c in cols)}) VALUES "
                f"(?, {', '.join('?' * len(vals))})",
                (_blob(g), *vals),
            )

    table(
        "trees",
        [
            "tree_id INTEGER",
            "ground_z REAL",
            "height REAL",
            "canopy_width REAL",
            "crown_base REAL",
            "dbh REAL",
            "confidence REAL",
            "trunk_found TEXT",
            *(["method TEXT"] if version >= 5 else []),
        ],
        [t if version >= 5 else t[:9] for t in trees],
    )
    if version >= 5:
        table("trunks", ["tree_id INTEGER", "kind TEXT", "dbh REAL"], trunks)
        table("building_wall_faces", ["building_id INTEGER", "wall_id INTEGER", "seen REAL"], faces)
        table("building_roof_steps", ["building_id INTEGER", "step_id INTEGER"], steps)
    table(
        "buildings",
        [
            "building_id INTEGER",
            "footprint_from TEXT",
            "ground_z REAL",
            "eave_z REAL",
            "roof_z REAL",
            "confidence REAL",
        ],
        buildings,
    )
    table(
        "building_walls",
        [
            "building_id INTEGER",
            "wall_id INTEGER",
            "base_z REAL",
            "top_z REAL",
            "thickness REAL",
            "thickness_measured INTEGER",
            "seen REAL",
            "confidence REAL",
        ],
        walls,
    )
    table(
        "building_roofs",
        ["building_id INTEGER", "face_id INTEGER", "kind TEXT", "slope REAL", "aspect REAL", "confidence REAL"],
        roofs,
    )
    table(
        "building_openings",
        [
            "building_id INTEGER",
            "wall_id INTEGER",
            "opening_id INTEGER",
            "kind TEXT",
            "sill_z REAL",
            "head_z REAL",
            "confidence REAL",
        ],
        openings,
    )
    con.commit()
    con.close()


def house(x0, y0, z0):
    """A 30 x 20 ft house with its corner at (x0, y0) (map), the ground at z0: walls counter-clockwise on their
    outside face (wall 4 found with low confidence), a gable roof with 1 ft eaves, a window and a door (unsure)."""
    H0 = z0
    c = [(x0, y0), (x0 + 30, y0), (x0 + 30, y0 + 20), (x0, y0 + 20)]
    walls = [
        (shapely.LineString([c[k], c[(k + 1) % 4]]), 1, k + 1, H0 + 2, H0 + 12, 0.5, 1, 0.9, 0.4 if k == 3 else 0.9)
        for k in range(4)
    ]
    roofs = [
        (
            shapely.Polygon(
                [
                    (x0 - 1, y0 - 1, H0 + 11.5),
                    (x0 + 31, y0 - 1, H0 + 11.5),
                    (x0 + 31, y0 + 10, H0 + 18),
                    (x0 - 1, y0 + 10, H0 + 18),
                ]
            ),
            1,
            1,
            "pitched",
            30.0,
            180.0,
            0.8,
        ),
        (
            shapely.Polygon(
                [
                    (x0 - 1, y0 + 10, H0 + 18),
                    (x0 + 31, y0 + 10, H0 + 18),
                    (x0 + 31, y0 + 21, H0 + 11.5),
                    (x0 - 1, y0 + 21, H0 + 11.5),
                ]
            ),
            1,
            2,
            "pitched",
            30.0,
            0.0,
            0.8,
        ),
    ]
    openings = [
        (shapely.LineString([(x0 + 5, y0), (x0 + 8, y0)]), 1, 1, 1, "window", H0 + 5, H0 + 9, 0.9),
        (shapely.LineString([(x0 + 30, y0 + 8), (x0 + 30, y0 + 11)]), 1, 2, 2, "door", H0 + 2, H0 + 9, 0.3),
    ]
    building = [(shapely.Polygon(c), 1, "walls", H0 + 2, H0 + 12, H0 + 18, 0.85)]
    return building, walls, roofs, openings


def house_faces(x0, y0, z0):
    """Contract 5's wall faces for house(): each wall from its foot to the roof's underside, the two gable
    ends (walls 2 and 4) rising to the ridge in their middle; and one step between roof levels."""
    H0 = z0
    c = [(x0, y0), (x0 + 30, y0), (x0 + 30, y0 + 20), (x0, y0 + 20)]
    faces = []
    for k in range(4):
        (ax, ay), (bx, by) = c[k], c[(k + 1) % 4]
        ring = [(ax, ay, H0 + 2), (bx, by, H0 + 2), (bx, by, H0 + 12)]
        if k in (1, 3):  # (a gable end: up to the ridge halfway along)
            ring.append(((ax + bx) / 2, (ay + by) / 2, H0 + 17))
        ring.append((ax, ay, H0 + 12))
        faces.append((shapely.Polygon(ring), 1, k + 1, 0.9))
    step = shapely.Polygon(
        [
            (x0 + 10, y0 + 5, H0 + 14),
            (x0 + 20, y0 + 5, H0 + 14),
            (x0 + 20, y0 + 5, H0 + 15),
            (x0 + 10, y0 + 5, H0 + 15),
        ]
    )
    return faces, [(step, 1, 1)]


def sample(path, e0, n0, z0, units="US survey foot", version=4):
    """Two trees and the house near (e0, n0): a whole run, as the point cloud plugin writes one (version 5:
    with a third, small tree, the house's wall faces and a roof step, and the first tree's trunk)."""
    trees = [
        (shapely.Point(e0 + 20, n0 + 30), 1, z0 + 1, 60.0, 40.0, 12.0, 1.5, 0.9, "traced", "traced"),
        (shapely.Point(e0 + 60, n0 + 30), 2, z0 + 1, 45.0, 30.0, None, None, 0.3, "under_top", "canopy"),
    ]
    if version < 5:
        trees[0] = (*trees[0][:8], "stem", None)
    extra = {}
    if version >= 5:
        trees.append((shapely.Point(e0 + 40, n0 + 60), 3, z0 + 1, 8.0, 6.0, None, None, 0.7, "", "canopy"))
        faces, steps = house_faces(e0 + 100, n0 + 100, z0)
        trunk = shapely.LineString([(e0 + 20, n0 + 30, z0 + 1), (e0 + 20.5, n0 + 30, z0 + 30)])
        extra = {"faces": faces, "steps": steps, "trunks": [(trunk, 1, "ground", 1.5)]}
    write_gpkg(path, trees, *house(e0 + 100, n0 + 100, z0), units=units, version=version, **extra)
    return path
