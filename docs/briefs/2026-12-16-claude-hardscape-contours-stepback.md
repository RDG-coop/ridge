# A step back: how Ridge forms graded ground and paving, and why contours keep needing patches

16 Dec 2026, after 0.74.0. Fen 261216: "Is it worth doing one more round of research on the way hardscape is formed
and the way contours are interacting with them and the surface. I wonder if bonsai or civil has figured anything out
here that we're still not doing? Anything structural or more deep that were patching over rather than getting right?"

## How Ridge does it now

1. **The design is a function, not a surface.** An Area or Alignment is worked out as `grading.Design`: give it a
   point, it gives a height (its base plane or profile, its cross-section, its slopes out to daylight by distance from
   the base edge, an inside TIN of offsets on an Area).
2. **The graded terrain is re-sampled from that function, tile by tile** (`rails.exact_tile`). Each tile is
   triangulated afresh from a mix of:
   - the DEM's own cell points outside the operation's footprint, and every point on the tile's edge;
   - the rails and breaklines (base edge, top of slope, creases, the Alignment's own line, the inside TIN's edges);
   - then DEM cell points *inside* the footprint, put back wherever the triangles miss the design by more than
     `REFINE_TOL`.
   Every vertex then gets its height from the function. Operations run in list order; each one's result
   overwrites the tiles it touches.
3. **Paving is a second, separate surface** (`hardscape.design_mesh`, `panel_mesh`), laid on the same function, with
   its own rows, its own refinement and a check (`DesignTop.held` / `agrees`, within 0.25 ft) of whether the terrain
   still holds the design; where not, a grid that follows the terrain instead.
4. **Contours are traced on the terrain tiles**, joined across tiles, lifted over paving in Blender
   (`contour_lift`), and since 0.70 snapped onto a level where flat ground sits within 0.01 of it, and smoothed on
   natural ground.

## What Civil 3D does (the practice Ridge follows by principle 12)

- **A corridor surface is built from the design's own points and feature lines only.** Civil 3D builds it from
  corridor points, with feature lines and links as its breakline input; an exported corridor surface "is comprised of
  breaklines based on how the corridor surface was defined (links or feature lines)"
  ([Autodesk: To Create Corridor Surfaces](https://help.autodesk.com/cloudhelp/2015/ENU/Civil3D-UserGuide/files/GUID-4B8A4B06-1442-48FB-AAC4-DBB0B6CCD99E.htm),
  [To Export Corridor Surfaces](https://help.autodesk.com/cloudhelp/2015/ENU/Civil3D-UserGuide/files/GUID-EB223201-7B31-4DDB-AB58-F92F7A6FDA27.htm)).
  Grading uses feature lines as breaklines ([Autodesk: Create a surface from feature lines](https://autodesk.com/learn/ondemand/tutorial/create-a-surface-from-feature-lines-in-civil-3d)).
  No survey grid points live inside a design surface.
- **The finished ground is the existing ground with the design pasted in.** Paste Surface replaces the existing
  ground's triangles inside the design's boundary, "so that in the road areas, the contours ... are replaced with
  contours that accurately represent the road elevations"
  ([Oregon State Civil 3D textbook, ch. 17](https://classes.engr.oregonstate.edu/cce/fall2019/cce201-001/C3D/Textbook/C3D_Textbook/Ch_17.pdf)).
  The seam is the daylight line, a breakline of both.
- **Fix the design, not the surface.** WisDOT's standard: "avoid use of surface editing tools. It is better to make
  changes through corridor tools, adding breaklines from feature lines and 3D linework, and the Civil 3D grading
  tools" ([WisDOT: Best practices for breakline development](https://c3dkb.dot.wi.gov/Content/c3d/rdwy-dsn/rdwy-dsn-bst-prctc-brkln-dev.htm)).
- **Flat areas** are an artefact of contour *data* (three points of one contour making a flat triangle); Civil 3D's
  Minimize Flat Areas swaps edges and adds points to remove them
  ([Autodesk: Minimizing Flat Areas](https://help.autodesk.com/cloudhelp/2022/ENU/Civil3D-BestPractices/files/GUID-5268C849-DC6E-4FE6-81FE-21DB9407A771.htm)).
  Ridge has this since 0.7.0 for survey contours.
- **Contour smoothing is display only**: "This does not modify the TIN, only the contour lines. So it won't correct a
  flat area in the surface itself" ([IMAGINiT: Smooth Surface versus Smooth Contours](https://resources.imaginit.com/civil-3d/smooth-surface-versus-smooth-contours-in-civil-3d)).
  Ridge smooths natural ground only, as the DXF already did: in line with this.

**Bonsai / IfcOpenShell** have no terrain or contour engine. The OSArch wiki's way is to intersect a mesh with level
planes and keep the lines as the site's plan representation
([OSArch: Bonsai importing geospatial data](https://wiki.osarch.org/bonsai-importing-geospatial-data/)); IfcOpenShell
has a patch recipe to mark Revit TIN meshes as terrain. Nothing there Ridge lacks. The IFC side Ridge could use is
IFC 4.3's `IfcTriangulatedIrregularNetwork`, which flags breakline edges in the stored TIN.

## What we have been patching over

Each of these was a real fix, and each treats a symptom of points 2 and 3 above:

| Patch | The symptom it treats | Its root |
|---|---|---|
| `REFINE_TOL` points put back inside the footprint (0.38) | triangles from rail to rail cutting across a valley | the design re-sampled on a mixed DEM grid + rail triangulation |
| noding on a grid, `_cdt_dropping` (0.67) | breaklines crossing at a hair's angle stop the triangulation | ditto: two independent sets of lines in one tile |
| upright "fins" at tile edges (0.9.0), edge points snapped | slivers where rails cross a tile edge | triangulating per tile |
| `Offsets.edges` kept as breaklines (0.67), inside TIN on its own points (0.72) | the court 0.8 ft off its design; 1,240 triangles | the tile mesh not being the design's own TIN |
| `LEVEL_SNAP` for flats at a level (0.70) | the 1044 contour zig-zagging along the landing's edge | neighbours meeting the landing a few thousandths off, because each operation's heights are re-sampled at different points |
| `DesignTop.held/agrees`, a grid where not held (0.64–0.67) | paving and terrain disagreeing | two surfaces for one top |
| panel rows vs seams (0.72), `panel_mesh` refinement | busy panel lines and triangles | paving built apart from the ground's own TIN |
| contours lifted over paving (`contour_lift`, 0.58) | contours hidden in paving | the paving's top not part of the surface the contours are traced on |

## The structural fix (Civil 3D's way)

1. **Each operation's design becomes a TIN of its own**: its rails, its cross-section points at each station, its
   breaklines, its inside TIN, triangulated once (constrained Delaunay), cached by the operation's signature. Its
   heights are the design's at those points only: exact, nothing re-sampled.
2. **The finished ground = the existing ground with each design TIN pasted in, in list order**: inside an
   operation's daylight outline its own triangles replace what was there; along the outline, the outline is a
   breakline of both and takes its heights from the surface it lands on (the earlier ones', where they meet), so
   neighbours share heights exactly at their seam. No DEM cell points inside a design.
3. **Tiles become storage**: the pasted surface is cut along the tile lines when it is written; triangulation is no
   longer done per tile.
4. **Paving is that same TIN within its outline**, raised by its offset (its layers below it): one surface for the
   top, so its panels are the design's own triangles and seams, and contours traced on the ground *are* the paving's.
   `DesignTop`, `panel_mesh`'s refinement, and the grid fallback go.
5. **Contours**: traced on the one surface. With neighbours sharing exact heights, the flats-at-a-level snap is no
   longer needed for design (kept for survey data, as Civil 3D's Minimize Flat Areas is). Natural ground keeps its
   display smoothing.

What it changes for Fen: cleaner triangles everywhere a design is (no grid inside graded areas), contours that follow
the design's own facets, paving panels that are the design's, and neighbours that meet exactly. Cut and fill would
still be counted per DEM cell (sampled from the new surface, as `on_cells` does now). Retaining walls (`wallop`)
already build their faces as breaklines; they would paste like any other operation, measured with `tools/wall_bench.py`
first.

## Cost and how to get there

This is a rewrite of how graded tiles are built (`rails.exact_tile`, `regrade`'s tile writing, `hardscape`'s mesh),
the heart of grading. To keep it safe:

1. **A prototype beside the current path**: build Site A' and the sample site's design TINs and the pasted
   surface; compare heights at every DEM cell, volumes, triangle counts and slivers, contour length and turning,
   against the current result. No change to what Fen sees.
2. **Behind a setting** ("Ground built from: tiles / design TINs"), the new path for Fen to try on his projects.
3. **Paving on the same TIN**, then the old path and its patches taken out once he is happy.

Three to four builds, each with one thing to check.

## What the prototype showed (0.75.0 and 0.76.0, 16 Dec 2026)

Steps 1 to 3 are built (`designsurface.py`; Geo › Terrain › Ground built from). Steps 1 and 2 went into one build,
as 0.75.0. 0.76.0 lays paving on the design surface and mends the paste: a design pasted later into the same tile
had dropped an earlier design's lines there. Site A could not be regraded here (no DEM in the copy), so the
comparison is on the made-up sample site (`core/tests/test_designsurface.py`). It has a path down to a landing at a
whole foot, a court with a spot and a break line inside, and a pad on the slope:

| | Tiles (as Ridge has built it) | Design surfaces |
|---|---|---|
| Triangles of the graded ground | 3199 | 2325 |
| Contour zig-zags per 100 ft (0.25 ft contours) | 5.59 | 2.92 |
| Contour pieces | 126 | 120 |
| Volumes | | within 0.2% of the tiles' |
| Heights at every 2 ft cell | | median 0.000 ft apart, 95% within 0.034 ft |

Still open:
- **Fans inside Areas.** Thin triangles fan from the base edge's points to a spot or a corner. The test counts 576
  "badly shaped" triangles against the tiles' 86. They lie flat within one plane of the court, so they bend no
  contour.
- **Fen's own sites.** The method needs his review there before the old path and its patches come out (step 4).
