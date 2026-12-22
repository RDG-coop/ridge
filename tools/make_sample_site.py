"""Make a small synthetic site that stands in for RDG's private sample site in the tests.

    python tools/make_sample_site.py OUT_DIR

The real-data tests read a folder (RIDGE_SITE_DATA) holding one DEM and a few Shapefiles of
RDG's own site, which can't be published. This writes a made-up site with the same file
names, coordinate system (EPSG:6590, US survey feet), cell size and layout, at an invented place (nobody's site), so
the same tests run for anyone. The tests place everything by its distance from the site's south-west corner, which
it writes in SITE_ANCHOR.txt beside the data (tests/sitecoords.py reads it); RDG's own sample has its own anchor
file, kept private, so no real site's coordinates are in the repository. The ground is invented (a slope with a few
gentle hills and fine roughness); the tests check behaviour, not numbers measured on the real site, so every one of
them runs on it. The marker file written beside the data says what it is.

Needs numpy, rasterio, shapely and pyogrio (the core suite's own requirements). The result
is the same every time (no randomness that isn't seeded).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

EPSG = 6590
CELL = 1.1483  # feet: the real DEM's cell size
WEST, SOUTH = 1700000.0, 500000.0  # an invented place (the same as tests/sitecoords.py's MADE_UP)
EAST, NORTH = WEST + 1800.0, SOUTH + 1800.0  # covers every extent the tests use
PAD_CENTRE = (WEST + 575.0, SOUTH + 750.0)  # the tests' house pad: the ground here is 958.9 ft
ANCHOR = "SITE_ANCHOR.txt"  # the site's south-west corner, read by the tests


def xy(dx, dy):
    """A point dx feet east and dy feet north of the site's south-west corner."""
    return (WEST + dx, SOUTH + dy)


MARKER = "SYNTHETIC_SITE.txt"


def ground(e, n):
    """Invented elevations (feet): a tilted plane through 958.9 ft at the house pad, three
    broad hills and hollows, and a little roughness like lidar ground."""
    x, y = e - PAD_CENTRE[0], n - PAD_CENTRE[1]
    z = 958.9 + 0.035 * x - 0.02 * y
    hills = np.sin((e - WEST) / 260.0) * np.cos((n - SOUTH) / 310.0)
    z += 8.0 * (hills - np.sin(575.0 / 260.0) * np.cos(750.0 / 310.0))  # zero at the house pad
    z += 2.5 * np.sin(x / 90.0) * np.sin(y / 70.0)
    z += 0.04 * np.sin(e / 3.1) * np.cos(n / 2.7)  # roughness well inside the 0.25 ft tolerance
    return z


def write_dem(folder: Path) -> Path:
    import rasterio
    from rasterio.transform import from_origin

    cols, rows = int((EAST - WEST) / CELL), int((NORTH - SOUTH) / CELL)
    e = WEST + (np.arange(cols) + 0.5) * CELL
    n = NORTH - (np.arange(rows) + 0.5) * CELL
    z = ground(e[None, :], n[:, None]).astype("float32")
    path = folder / "2023_Lidar_DEM_Ground_Processed_260924.tif"
    profile = {
        "driver": "GTiff",
        "width": cols,
        "height": rows,
        "count": 1,
        "dtype": "float32",
        "crs": f"EPSG:{EPSG}",
        "transform": from_origin(WEST, NORTH, CELL, CELL),
        "nodata": 3.4028234663852886e38,
        "compress": "deflate",
        "tiled": True,
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(z, 1)
    return path


def write_layers(folder: Path) -> list[Path]:
    import pyogrio.raw
    import shapely

    def save(name, geoms, **fields):
        path = folder / f"{name}.shp"
        data = {
            "id": np.arange(len(geoms), dtype="int32"),
            **{k: np.array(v, dtype=object) for k, v in fields.items()},
        }
        pyogrio.raw.write(
            path,
            geometry=shapely.to_wkb(np.array(list(geoms), dtype=object)),
            field_data=list(data.values()),
            fields=list(data),
            crs=f"EPSG:{EPSG}",
            geometry_type=geoms[0].geom_type,
        )
        return path

    box = shapely.box
    buildings = [box(*xy(730 + 20 * k, 580 + 25 * k), *xy(760 + 20 * k, 600 + 25 * k)) for k in range(11)]
    driveway = [
        shapely.LineString([xy(550, 500), xy(660, 660), xy(740, 700)]).buffer(6),
        shapely.LineString([xy(740, 700), xy(860, 800)]).buffer(5),
    ]
    road = [shapely.LineString([xy(543, 50), xy(1000, 400), xy(1700, 988)]).buffer(12)]
    # the parcel's east line crosses the tests' work area (as RDG's does), so a zoned project has
    # ground outside the property: a parcel covering the whole area left no coarse zone at all
    parcel = [shapely.Polygon([xy(250, 458), xy(1000, 480), xy(980, 1450), xy(300, 1400)])]
    spots = (xy(668, 563), xy(740, 620), xy(800, 700), xy(860, 760), xy(928, 808))
    plants = [shapely.Point(x, y) for x, y in spots]
    species = ["Pear", "Oak", "Pine", "Mulberry", "Dogwood"]
    return [
        save("Buildings_261010", buildings),
        save("Driveway_261010", driveway),
        save("Road_261010", road),
        save("Estimated Property Boundary_260924", parcel, SITE_ADDR=["1 Sample Lane"]),
        save("Plants", plants, Species=species),
    ]


def make(folder) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    write_dem(folder)
    write_layers(folder)
    (folder / MARKER).write_text(
        "A made-up site written by tools/make_sample_site.py: the same file names, CRS and layout as RDG's\n"
        "sample site, at an invented place, with invented ground.\n"
    )
    (folder / ANCHOR).write_text(f"{WEST:.1f} {SOUTH:.1f}\n")  # (the tests place everything from this corner)
    return folder


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(make(sys.argv[1]))
