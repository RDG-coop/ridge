# 2026-12-20: buildings brought in light, a limit to what comes in, the CRS in run_info

From Ridge 0.100.0 (Fen 261220). Ridge Points' contract 5 is enough for all of it; two small additions are
proposed, for Fen to decide. Nothing here is needed for Ridge 0.100.0 to work.

## What Ridge is changing on its side (no change asked of Ridge Points)

On Site D, a scan much larger than the project's ground came in as 747 buildings and about 6,500 trees. Each
building was written as a full IFC building (walls, roof slabs, openings, wall connections, a material and a
property set each): 11,635 walls, 3,716 slabs and 7,534 connections. Bringing them in took minutes, and Ridge
was slow afterwards (Refresh 28 s, a section's cut 43 s). Ridge 0.100.0:

1. **Brings buildings in light by default**: one IfcBuilding with two elements, its walls and its roof, each one
   closed mesh, made from `building_walls` (with `building_wall_faces` where there are some), `building_roofs` and
   `building_roof_steps`. Contract 5 already gives everything a closed shell needs ("With these and the roofs a
   building is closed"), so **Ridge Points need not send a mesh**. A setting brings them in as full IFC instead,
   and **Make IFC** turns chosen light buildings into full IFC later. Windows and doors (`building_openings`) are
   used only by full IFC buildings.
2. **Brings in only what is inside the project's ground by default**, trees and buildings alike: a choice of the
   project area (the main DEM's), all the ground Ridge uses (the surroundings too), a layer's outline, or the whole
   scan. It says how many it left out.
3. **Reads a compound coordinate system** (a map projection with a height system, such as a state plane in US
   survey feet plus NAVD88) as its map projection (Ridge 0.99.0). A cloud in one was taken for being in its height
   system, and Ridge made an empty converted copy beside it.
4. **Writes a many-tree filter as ranges** (Ridge 0.99.0): leaving out 6,521 trees' points one TreeID at a time
   was refused by QGIS. Ridge Points' numbering (kept from run to run) can stay as it is: ranges work with gaps.

## Proposed: an area to process (optional, Fen to decide)

A scan can be far larger than the design. Ridge now leaves out what is beyond the project, but Ridge Points still
spends its time finding every tree and building in it. Proposal:

- Ridge Points takes an optional **area to process**: a polygon file (GeoPackage or GeoJSON, in the scan's CRS),
  and finds trees and buildings only inside it (a margin of its own choosing for crowns and buildings that cross
  the edge; a building or tree is kept whole when its point is inside).
- Ridge can write that file for it: **Export project area for Ridge Points** (Gen › Advanced), the project area
  as one polygon in the project's CRS, `<project>_area.gpkg`, layer `area`. (Ridge would add this once Ridge Points
  takes it; say so in the reply.)
- `run_info.settings` records the area used, and `run_info.notes` says that what is outside it was not looked at.
  Ridge then needs no change: what comes in is already inside.

## Proposed: the map projection's EPSG in `run_info.crs` (small)

Ridge compares `run_info.crs` with the project's EPSG code (it reads the first number of four to six digits in
it). Ridge Points writes `EPSG:<code> <name>`, the code being the whole system's when GDAL gives one. For a
compound system that has a code of its own, that is the compound code, not the map projection's, and Ridge would
refuse the file ("is in EPSG:<compound> and the project in EPSG:<horizontal>"). Proposal: write the map
projection's code first, for example `EPSG:3586 NAD83(NSRS2007) / Massachusetts Mainland (ftUS) + NAVD88 height
(ftUS)`, and the compound's code, if any, after the name (or in a field of its own, `crs_compound`). Ridge reads
either.

## Not asked for

- **A ready mesh per building**: not needed (above). If Ridge's shells ever look wrong beside the points, a later
  brief may ask for Ridge Points' own closed shell per building (a new layer, so the old ones stay as they are).
- **Which GeoPackage to read**: on Site D the scan paths file (`<code>_scan_paths.gpkg`) was picked by hand in
  Ridge's file chooser and refused. Ridge 0.100.0 finds `<code>_points.gpkg` in the folder by itself and says which
  file it took. Ridge Points' names stay as they are.
