# The interface in groups: Fen's brief (261209) and the two builds

Agreed with Fen 261208/261209 after mockups (canvas "Ridge panel: ideas for organizing it"). Two builds.

## Build 1 (0.40): tabs and the Ridge caret
**Tabs** (text only in Blender, no icons), in this order, each showing only its sections:
- **General** (not "Project"): General, Timeline, Context, Point Clouds, Section Views, Working Together,
  Interface, Tools, Advanced
- **Geo**: Terrain, Terrain Operations, Terrain Analysis, Cross-sections, Soils (its own caret, with SOCMA)
- **Bio**: Planting, Planting Areas, Clearing
- **Anthro**: Hardscape, Structures, Entourage and Objects

Point clouds come in under General with Context; Ridge Points sorts them and what it finds lands in Geo, Bio
and Anthro.

**One caret at the very top, above the tabs**, titled "Ridge" (closed: just "Ridge" and the caret; in QGIS it
does not close when another section is opened):
1. the icons already at the top (save etc.) and the small status text, as they are;
2. two pulldowns side by side: phase (left), design state (right);
3. "Year:" a pulldown of the timeline's years after existing, and a small checkbox "Section" beside it.

## Build 2 (0.41): the Ridge menu, right-click, the pie
- No icons or options in the top ribbon. A **"Ridge" menu** in the top menu bar (both apps), filled sensibly, for
  Fen to review; give him its contents as an indented bullet list in plain text to edit.
- **Right-click context menus**, sensible ones.
- **A pie around the mouse** of the tabs (General, Geo, Bio, Anthro); clicking one lists its sections; clicking
  a section opens it in the side panel. On a Ctrl+Shift key no further right than the R/F/V column. (Ctrl+Alt+H
  only said "HUD off" and showed nothing: to look at.)

## Asked alongside ("while you're building")
- Labels off: **hovering a vertex or a station** of a Terrain Operation, hardscape or any alignment shows its
  information.
- **Fillet by vertex and station for the base's outside rails too**; and a hardscape attached to the alignment
  must follow the alignment's fillets (vertex, station).
- **Overlapping rails at a sharp corner** (retaining walls and every other part of a cross-section crossing and
  making bad geometry): "an important issue to fix, please address in these builds".
- Are the tools' names still in line with Civil 3D (cross-sections etc.)?

## Not yet decided
- A fifth tab (Noo: views, analysis, time) was discussed; Fen put Section Views and Timeline under General.

## Amendments (Fen 261209, 09:15)
- **A fifth tab, "Lib"** (the library): Cross-sections and Assemblies now, plants later. No pop-up windows
  (Blender's are too limiting; QGIS-only would make the apps differ).
- Where one is chosen (a Linear's, vertex's or station's Cross-section; an Assembly on hardscape, a wall, a
  planting area ...) there is only the **pulldown and an edit pencil**. The pencil goes to the Lib tab with that
  item selected; **a Back button at the top** returns to the tab and section you came from.
- **The libraries in an office folder IFC**: cross-sections and assemblies kept in the office library, as an
  IFC, shared between projects. To check what exists (assemblies have the office library's table; cross-sections?)
  and set it up.
- "Proceed with the build and test all the way through (both builds) with these amendments."

## Order of work
1. 0.40: tabs, the Ridge caret, Lib tab with pencil and Back. 
2. 0.41: the Ridge menu (+ its plain-text bullet list for Fen), right-click menus, the pie on Ctrl+Shift+R
   (to confirm free in both apps), hover information with labels off.
3. Geometry: rails crossing at a sharp corner (all pieces), the base's edges filleted by vertex and station.
4. The office library as an IFC for cross-sections and assemblies.

## A separate thread, started 261209: ecology in the design tool (not part of these builds)
Fen: Forman's *Land Mosaics* (and Dramstad, Olson & Forman 1996): patches, edges (plan and section), corridors,
barriers (paths and drives), vertical structure from the point cloud; which groups of species a clearing
affects. A framework was given in chat (cover map with layers -> patches per habitat type -> plan and edge
measures -> barriers -> species-group table in the office library; every threshold shown, editable, sourced).
Waiting on: his scans of the book, other titles, region (New England?), a canopy layer beyond the property.
Ridge Points would need new outputs (cover by height band): a contract change for that thread.

## After 0.40 (Fen 261209, 11:40): "continue now to build the not-in-this-build"
0.40 delivered (PR #26). Fen is working in it today. Next, in this order:
1. **Rails and walls crossing at sharp corners** ("especially ... is important"): every piece of a
   cross-section, not only retaining walls. A test that reproduces it first.
2. **Linear is renamed Alignment everywhere it is shown** (Fen: "lets change linear to alignment everywhere";
   Civil 3D's word). What is stored (kind names in the IFC, `grading.LINEAR`) stays, so files open. Tags stay
   "L1" (A is the Areas').
3. The base's outside edges filleted by vertex and station.
4. The Ridge menu in the top bar (+ its bullet list in plain text for Fen), right-click menus, the pie of tabs
   on Ctrl+Shift+R, hover information with labels off.
5. The office library as an IFC for cross-sections and assemblies.

## DXF export (Fen 261209, 11:54-12:08): into 0.41
"A DXF ... export, which exports the finished linework for the given phase to a set file, and the file path
stays so we can refresh it which overwrites the file." Agreed:
- **DXF only** (DWG has no free writer; every CAD program opens DXF). Written by Ridge itself (no new
  dependency), in both apps. Real-world coordinates and units. **With Z** (Fen: "Lets include the Z data").
- **One file per phase**; the path is kept (relative to the project folder) and "Refresh export" overwrites it.
- **Layers by RDG's CAD standard** (his PDF: National CAD Standard + Land F/X: `LS-TOPO-INDX`,
  `LS-WALL-RTWL`, `LP-TREE` ...). The cross-reference "Ridge line -> CAD layer" is a table Fen edits:
  the sheet https://claude.ai/artifact/DpBGejNa7kr67Ro4RZ1k8M (columns: Ridge line, CAD layer, Add status,
  Export, Group, Lineweight, Linetype, Color, Notes). He is editing it; read it before fixing the defaults.
  "This is something we'll want to keep updating": the table lives in the office library (a CSV beside
  Assemblies.csv and SoilCarbon.csv; into the office IFC when that exists), a project may override a row; in
  the IFC the layers are `IfcPresentationLayerAssignment`.
- **Status suffix** per phase exported: -E there before, -N made in this phase, -D removed in this phase;
  only on rows whose "Add status" is Yes.
- **Plants**: circles at canopy size with a centre point for now (Land F/X blocks later).
- Labels (contour elevations, station labels, plant tags) as CAD text on their own layers.
- Where: a row in the General tab; later in the Ridge menu.
- Also from this exchange: **outside corners are sharp unless a fillet is set** (done in the lines, base,
  ground and walls; a hairpin over 150 degrees with no fillet is cut off flat). Fen asked to hold the full
  test run until the DXF export is in.

### The DXF export as built (0.41)

Built as `ridge_core/cadexport.py` (ARCHITECTURE §5.9i). Decided with Fen on 261209 while building:

- Pens: the colour number is the pen; the office's LFX.ctb gives the weight. The sheet's Color column became
  the pen number.
- Status in layer names: `-E`, `-N` (one design phase) or `-N1`, `-N2` (several), `-D`; a design state other than
  the base adds a dash and its number (`-N1-1`).
- The contour rows stay four (existing and proposed, major and minor), so existing can be on a screened pen.
- The table stays a CSV in the office library (`CadLayers.csv`); the layer names in Ridge are those of Fen's
  reviewed sheet.
- Not in 0.41: curbs, vines, the scan's trees on their own layer, soil lines, contour labels, dimensions,
  Land F/X plant symbols. Each export's notes list them.

### Coordinate systems: convert at the edges (planned for the next build; Fen 261209)

RDG's lidar DEMs come in NAD83(2011) (EPSG:6492 in Massachusetts); the office's CAD work is in
NAD83(NSRS2007) (EPSG:3586). Same projection and units, about an inch apart. Fen: "the system should be
resilient to these issues"; "Reprojecting DEMs is a pain and can cause issues". Agreed:

- The project lives in the DEM's system. The DEM is never reprojected (it is the terrain truth; reprojecting
  a raster resamples it).
- An **office coordinate system** (kept in the office library as the default, on the project when set):
  everything going out to CAD (the DXF first, then the emergency export) is written in it.
- Point clouds in another system: an offer to convert a copy on the way in (points convert exactly), instead
  of refusing.
- Linked CAD drawings take the office system by default.
- Until then (0.41): the DXF is in the project's system; in a 3586 drawing a 6492 project's DXF sits about an
  inch off.
- Fen 261209: "on Autocad import we'd also have to assign a CRS. As well as the autocad export, please add this
  to the next build. Even though its just an inch, I want this perfect not an inch off."
