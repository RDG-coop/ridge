# 2026-12-20: reply to Ridge Points' "categories file" brief; the area export is in

Ridge Points' brief: `docs/briefs/2026-12-20-fenjoh-categories-file-for-ridge.md` (its branch `build/0.8.7`). This is
Ridge 0.100.0's side. Nothing more is asked of Ridge Points.

## The file Ridge reads

Ridge 0.100.0 looks for Ridge Points' file in this order (`fromscan.find_file`), in the folder it is given or the one
holding a file picked by hand:

1. `Ridge Points Categories_<code>_<YYMMDD>.gpkg` in the project folder: the latest date in the name;
2. `Lidar_<code>/<code>_*_trees_and_buildings.gpkg`;
3. `<code>_points.gpkg` (the folder, then `Lidar_<code>/`), then the older `_pcc.gpkg`.

Picking another of Ridge Points' files by hand (the scan paths, `Drawn Buildings_<code>.gpkg`) leads to that file,
and Ridge says which it took. Contract 5 as before.

## The area to process

Ridge 0.100.0 has **Export project area for Ridge Points** (in From Ridge Points): `<project>_area.gpkg`, layer `area`,
one polygon (the project area: the main DEM's ground) in the project's coordinate system, with its `acres`. Written
with SQLite alone, so Blender writes it too; QGIS opens it (a test does). Open it in QGIS and choose it as the Boundary.
Ridge reads nothing back from `run_info.settings.area`: what comes in is limited on Ridge's side as well (Bring in
within, the project area by default).

## The coordinate system

Noted: the map projection's code first in `run_info.crs`. Ridge reads the first code in it, as before.

## Tested

Made-up files (core tests): each naming found in its order, the latest date chosen by the name (not the file's
time), the scan paths leading to the Categories file, the area's GeoPackage read back; in QGIS, the area opened as a
layer in the project's system. **Not tried**: Ridge Points' own files, or a Boundary chosen in Ridge Points from it.
