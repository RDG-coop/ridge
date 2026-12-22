# Builds 0.42 to 0.44: what was agreed with Fen on 9 Dec 2026 (261209)

Fen tested 0.41 on the Site A project and sent 25 notes, screenshots and diagnostics. This is what was
agreed in the discussion that followed ("Ok please proceed to build, think we have it! With all the feedback
given to date"). Read with `2026-12-interface-groups.md` (the earlier list and the DXF/CRS plans).

Standing instructions from the same day: never stop a test run unless Fen says so explicitly; keep building
while he writes; check in before changing a settled design.

## 0.42

### 1. First: the slow open and the hang in Blender
"the Blender open of the IFC attached is super long"; "the file is just hanging very badly, and point clouds are
turned off"; "Blender files seem to be taking forever to save"; with lidar points on "everything seems to take
forever", Blender force quit. Reproduce with his files (private: never committed), find the cause, then fix.
His diagnostics show no error at the opens.

### 2. Bugs (a test that reproduces each, first)
- DWG layer visibility in Blender: saving a .blend turned every CAD layer on; visibility saved from QGIS was not
  inherited. Diagnostics: "While showing the cad_layers as the IFC keeps them: RuntimeError: Instance with
  GlobalId '…' not found (hostsession.py:1414)". The IFC holds visibility; reloading a drawing keeps the
  visibility and line settings already set in Ridge.
- The X (close project) in Blender: the project reopens in the same file; it must stay closed.
- Adding an object to Entourage + Objects: `_fail(self, "text")` reaches `log.caught` with a str
  ("'str' object has no attribute '__traceback__'"). (He was adding a viewing platform.)
- QGIS: Ridge never selects geometry (adding a station selected it; saving selected the hardscape): only the
  layer is made active.
- QGIS: Ridge switches advanced digitizing on (dock.py, `cadDockWidget`): stop.
- QGIS: Ctrl+S saves the IFC but the QGIS project still shows *: save both, and say so in the status line.
- Changing a station's slope (any field) redraws the whole panel, selects the hardscape and jumps to the top:
  an edit keeps its place.
- The Cross-section pulldown has no pencil (it should, since 0.40).
- The DXF's notes: say that a linked CAD drawing is not exported.
- Blender: `pointclouds.epsg_from_wkt` needs pyproj, which Blender has not (a warning at open).
- (Not a bug: Blender's Unit Scale is 1.0, as Ridge sets it. Blender's units are metres underneath.)

### 3. Stations redone (Fen: alignments first)
- **One list, Stations.** The Vertices list goes; "Station at every vertex" is the quick setup. Vertex Labels
  merges into Station Labels. Rail Preview and Station Labels sit above the Operations caret, always visible.
- **Heights keeps three choices**: Project to terrain, Keep Z, Profile (by station). Drawn lines: Project to
  terrain. Lines picked from a layer: Keep Z with the layer's heights, staying tied to the layer (a colleague's
  plugin edits Z there: check that this flows in at Refresh).
- **Profile**: switching to it leaves the line where it was until a station is given a height. An inherited
  station is at the line's height there; a station with a height pins it; the stretches beside a pinned station
  are straight grades. On a line not in Profile the grade rows show grey and locked ("Set Heights to Profile to
  use these"), their values kept.
- **A station's rows**, in order, no section titles:
  - Name: with no name the row shows its elevation and slope; with a name, those in parentheses after it.
  - Kind, with the vertex or the station number as a second pulldown/field to its right. "Offset along the
    line (ft)".
  - Cross-section pulldown with the pencil (to Lib). "(inherited)" when none.
  - Fillet: (inherited) / From here on / This station only (only at a vertex station); the radius to the right
    of the pulldown, with its unit.
  - Grade point: (inherited) / Custom elevation / On the ground (+ an offset). The inherited elevation shown
    grey in the box. Slope before and Slope after: each stretch has ONE slope (after on its first station,
    before on its second); typing one sets the far station's rule; grey when inherited or when both ends are
    fixed. One height rule per station, so a set elevation replaces a slope; what cannot be honoured is flagged
    ⚠ in plain words.
  - Vertical curve: None (sharp; default) / By length / By K value; only the chosen one's number shows.
    (Under an Advanced caret on the station.)
- A **slope limit** per Alignment (e.g. 5%, 8.33%): steeper stretches get ⚠ in the list and on the map.
  Nothing changes; it only flags.
- Units on every number.
- **Existing lines must grade exactly as before** (Keep Z's vertex elevations and slopes; Profile lines):
  proven by tests, with pictures for Fen.
- Storage designed to map onto IfcAlignment (plan line; profile of straight grades and parabolic curves), but
  Alignments stay Ridge's own for now (Fen: "lets keep our alignments as they are, dont want to introduce a
  break point right now. Flag this to come back to too").

### 4. The Alignment's line as an edge of the base
One setting per Alignment: Centre / Left edge / Right edge. The drawn line is that edge; the centre is worked
out from the base width. Whole line only (changing at a station: later, if wanted).

### 5. Point clouds
"leave out the ground" freezes at 0.5 and seems to do nothing in QGIS; points on make Blender shaky and they
"seem to refresh frequently". Investigate with his cloud. Options with no effect in QGIS (points/mesh, point
size) become Blender-only. Units on every number.

### 6. Small interface changes
- All the CAD settings under the CAD caret.
- Soils: a checkbox on the main caret for all soils; inside, "Soils (SSURGO)" and "SOCMA" carets.
- Terrain Analysis off in a new project; a saved project keeps what it had.
- QGIS: Phase and State back in General (as before), and still in the Ridge caret.
- Blender: the tabs the full width of the panel and tighter (send Fen a screenshot).
- Sun Position's location (World > Location) set from the project's centre; shown under the file name as one
  line that can be pasted into Google Maps.
- A search box over the long lists (CAD drawing layers, Context, Plants, Cross-sections, Assemblies).
- A vertex's Fillet not under a caret (superseded by the one Stations list).

## 0.43
- **Work area**: General, below Section Views, with a toggle. Display only (like sections): an outline (drawn,
  the property line, any shape); terrain, linework, points and context drawn only inside it. Through
  `stage.update` in Blender; QGIS's map clipping. "Please be very careful building, we had so many issues with
  the Sections."
- **Lib**: hardscape's assembly as a pulldown with a pencil, its layers only in Lib > Assemblies. **Lib >
  Plants**: what a species is (sizes, ages, dates, colours, ground treatment, its 3D model and look); Bio keeps
  the plants (place, status by phase, own planted height) with a species pulldown and pencil. A value from the
  level above shows grey, one set here normal with a reset arrow; a species with settings of its own is marked;
  a filter "only changed".
- **The office library standard** for every Lib item (cross-sections, assemblies, plants): from the office
  library / changed in this project / only in this project; Update from office; Save to office. (Fen asked for
  it "into this build"; told it goes with the Lib work in 0.43.)
- **Coordinate systems** (see the other brief): the office CRS for AutoCAD in and out, exact; point clouds
  converted on the way in.
- The Ridge menu (with its contents as an indented text list for Fen), right-click menus, the pie of tabs on
  Ctrl+Shift+R, hover information with labels off, the base's outside edges filleted.

## 0.44
- **Ecology, first round** (Fen: "please just build it per your best judgement and we can look at"): a caret
  under Clearing in Bio. Measures only: forest patches with area and interior area at an edge depth; what each
  Clearing changes, existing against proposed. From `2026-12-ecology-proposal.md`. Needs a cover map.
- **Flagged to come back to**: Alignments written as IfcAlignment (a derived copy first); a station's height
  matched to another element (an Area's edge, a crossing Alignment); the edge-of-base setting changing at a
  station; the DXF's curbs, vines, contour labels, dimensions and Land F/X symbols.

## Progress on 0.42 (kept up to date while building; branch `build-0.42`)

Done, each with its test (see `git log build-0.41..build-0.42`):
- **The slow open**: 44 of the 75 s of opening Site A (without Bonsai) were one line of
  `GradeSampler.sample` (a linked drawing far wider than the terrain: every point looked through once for each
  of thousands of tile squares). Now 32 s. (Bonsai's own loading of the IFC is on top of this and was not
  measured here: Bonsai is not installed in the test environment.)
- **DWG layers switching on in Blender**: Blender kept a second record of hidden layers (`Ridge_Hidden`
  "cad_layers:…") beside the drawing's own (`HiddenLayers`, what QGIS writes), and after each rebuild switched
  on, in the IFC, every layer its record did not know. `lists.OWN_RECORD`; a stale picked drawing stops nothing.
  Re-reading a drawing keeps hidden layers and line settings.
- A plain message from an operator reported as it is (`ops._fail`). (Why his viewing platform was refused is not
  known: ask what kind of object it was.)
- The X in Blender: stays closed while Bonsai has the same file (`SESSION.closed_by_hand`).
- QGIS: nothing selected on the map (`_select_features(select=False)`; only the edit icon selects; picking a
  plant type in the plants list still selects its plants: Fen's own request of 261125, left); the panel keeps
  its place through a refill (`panel_qt.keep_place`; could not be reproduced headless: the mechanism is
  tested); advanced digitizing no longer switched on; the QGIS project settled after a save and "IFC and QGIS
  project saved 3:14 pm" said (`project_events._settle_qgis_project`; not reproduced headless either).
- The Cross-section pulldowns' pencil (operation and station).
- DXF notes: linked drawings are not exported. A cloud's CRS read quietly without pyproj.
- **Point clouds**: "leave out the ground" was 30 s a change (whole view drawn again; the ground looked up
  under 2 million points each time): the ground under a cloud is kept with the terrain's sampler, and only the
  clouds are drawn again (`reload_point_clouds`). QGIS shows no drawing options for a cloud (they had no effect
  there). A number drawn beside another field shows its unit (`panel.field_unit`).

Measured and NOT yet fixed (tell Fen):
- With a cloud on, the first open reads and thins the cloud (about 20 s more, once; cached after).
- A Blender save on Site A: the view drawn again (14 s when any property was written: the ground solid's
  stamp includes every property write, `ground_view._stamp`), the IFC written (3 s), the .blend written (8 s,
  65 MB: the cloud's 2 million points are stored in it).

Still to do for 0.42: stations redone (section 3), the edge-of-base setting (4), the small interface changes
(6), then docs, version, full suites, zips, PR stacked on #27.

### Progress, later on 261209

- **Stations redone (section 3): built in the core and both apps, with tests.** `vertical.OverBase`/`build_over`
  (a profile over the line as it was; `ProfileBase` on the Alignment, set when Heights is switched to Profile;
  empty for lines from before, which are as they were), one height rule a station (`grade_by`: "", elevation,
  slope, ground + `ground_offset`), `vertical.steep` and `SlopeLimit`; the station's rows in
  `panel.STATION_*_FIELDS` (name first; vertex or number beside Kind; "(inherited)"; fillet "This station
  only" = its vertex's own; slope before/after; the curve None/length/K under Advanced; greyed and locked with
  "Set Heights to Profile to use these" on other lines); `HostSession.set_station_value` sets the rule from
  what was typed. The Vertices list and the Vertex Labels button are no longer shown; Rail Preview and Station
  Labels are above the Operations caret. Blender: a choice whose value is "" could never be picked (an enum
  item with no identifier is a separator): `lists.NO_CHOICE`.
- NOT yet: pictures for Fen of a line before and after; the legacy "Starts at" rows are hidden on new Profile
  lines only; the derived IfcAlignment's vertical part for a profile over the line (it writes the nodes as
  straight grades: check `stations._vertical_layout`).
- **Correction to tell Fen**: Ridge has written a derived IfcAlignment for every Alignment at each Refresh
  since 0.10 (`stations.write_alignments`; his IFC has them). I told him on 261209 that it did not. His
  decision ("keep our alignments as they are") stands: nothing changes.
- Still to do for 0.42: the edge-of-base setting (section 4), the small interface changes (section 6), docs,
  version 0.42.0, full suites, zips, PR stacked on #27.

### 0.42 closed (261209, evening)

Done beyond the notes above: the small interface changes of section 6 (CAD caret, Soils carets, Terrain Analysis
off at first, Phase and State in General, the tab row, the project's centre and Sun Position, search boxes).
**Moved to 0.43**: section 4 (the Alignment's line as an edge of the base). Everything that reads an Alignment's
line takes it as the centre (the design, the stations' layout, the rails, labels, hardscape along it, the DXF),
and the base's width can change by station: it is its own careful piece of work, not something to squeeze in.
To tell Fen with the build: the IfcAlignment correction; what kind of object the viewing platform was; the
Blender tab row's width; that picking a plant type still selects its plants on the map (his request of 261125).

### Fen, 261209 evening (while 0.42 was in its tests): for 0.43
- **A linked drawing that changed is NOT read again by itself**: "I wouldnt want it to read automatically if the
  file itself changed, just a note saying so and I would manually choose to refresh". (Since 0.36 a changed
  drawing is read at open and at Refresh: change it to a note in the panel and the status; "Read the drawing
  again" stays the one way.)
- **Point clouds not kept in the .blend** (left out at save, put back from Ridge's cache at open): agreed.
- **The viewing platform was "a simple cube that I added"** and was refused: reproduce (a new cube, Bonsai's IFC
  Object Mode) and fix.
- Picking a plant type still selects its plants on the map: keep ("yes absolutely"). The hardscape's and the
  soils' selection "constantly selecting without being asked" was the problem: fixed in 0.42.
- He asked for the ecology scope now (sent in chat; see the ecology proposal's Order).

## 0.43: order of work (started 261209, 21:40; Fen: "if you dont hear from me tonight, please still build it all the way. I would love to test 0.43 first thing in the am")

0.42 was delivered (PR #29, branch `build-0.42`, stacked on #27). 0.43 is on `build-0.43`, in this order, each
piece tested and committed before the next, so whatever is done by morning can be delivered:

1. The cube refused by Add to Ridge (a new cube, Bonsai's IFC Object Mode).
2. A linked drawing that changed: a note, never read by itself; "Read the drawing again" by hand.
3. Point clouds left out of the .blend at save, put back from the cache at open.
4. Coordinate systems: an office CRS (office library; on the project when set) for the DXF out and for linked
   drawings in; point clouds in another system converted on the way in (an offer, not a refusal).
5. The Alignment's line as the centre, the left or the right edge of the base (`BaseLine`, already declared).
6. Work area (General, below Section Views; display only).
7. Lib: hardscape's assembly as a pulldown with a pencil; Lib > Plants; the office library standard (from the
   office / changed here / only here; Update from office; Save to office).
8. The Ridge menu (and its contents as an indented text list for Fen), right-click menus, the pie of tabs on
   Ctrl+Shift+R, hover information with labels off, the base's outside edges filleted.

Then: docs (ARCHITECTURE §5.9k), version 0.43.0, full suites (about 90 minutes: start them by 05:00 at the latest
for a morning delivery), zips, PR stacked on #29.

### 0.43 progress (261209, 22:20)
Done, tested, committed on `build-0.43`: (1) Add to Ridge takes the active object and says why something is
refused (`entourage.refused`); (2) a changed drawing is said, never read by itself (`cad.refresh(only_check=)`,
`HostSession.CAD_CHANGED`, the Refresh sentence); (3) cloud points not in the .blend (`cloud_save.py`: 64.8 MB to
34.1 MB on Site A; the .blend write itself was under a second either way, so the slow part of a save is
Ridge's own work after it: still to look at). Next: (4) coordinate systems.

### 0.43 closed (261210, about midnight)
Built, tested and committed on `build-0.43`, in order: (1) Add to Ridge; (2) a changed drawing said, not read;
(3) cloud points not in the .blend; (4) the office's coordinate system (DXF out, linked drawings in; Blender by
QGIS's fit) and clouds converted on the way in; (5) the line as the base's centre or an edge; (6) the Work Area;
Fen's evening asks: a station's label on hover, a click picks it, the stations table (QGIS), the soils' colours,
Blender's tabs inside the Ridge caret; (7) hardscape layers in Lib only, Lib › Plants, cross-sections in the office
library; (8) the Ridge menu (its text: `2026-12-ridge-menu.txt`), right-click menus, the tabs by the mouse.
**Not built**: the base's outside edges filleted by vertex or station; changing a plant's species from Bio. Both
go to 0.44 with ecology.
