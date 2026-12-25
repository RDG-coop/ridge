# Changelog

What changed in each version of Ridge, **newest first**, with what Fen reported and what was measured. The maintainers
add a version's section when it is built; the GitHub release notes are written from it in plain language.
How Ridge works now is in `docs/ARCHITECTURE.md`; why, in `docs/DECISIONS.md`.

## 0.105.57: a building in a section hides what is behind it; the hidden areas' layer is out of sight unless edited
Fen 261224: "In the sections, the buildings cut are seethrough, the section should ideally see the back walls of
the building, not be transparent and see the trees behind." "The point cloud hidden areas polygons should default
to not visibile in QGIS layers, and should only be made visible if editing."

- **A section's drawing order** (`sectionviews.page`): every building was drawn first and every plant over them,
  so a tree behind a building, or behind the far walls of one the line cuts, showed through it. Buildings and
  plants are drawn in one order, by how far beyond the line each is nearest, the farthest first; at one
  distance the building after the plant. A building the line cuts is nearest of all: it is drawn last, its far
  walls over the trees behind it. Looked at on a copy of the project the report came from.
- **QGIS's "Hidden areas (point clouds)" layer** (`layers.load_cloud_hidden`, `show_layer`, `show_for_editing`,
  `SHOWN_ONLY_EDITING`): unticked whenever it is drawn and not in editing. The list's Edit (and Tab, which
  goes the same way) ticks it as editing starts; Refresh, taking its edits, unticks it again.

Not tested: real windows; a Mac.

## 0.105.56: a point cloud's hidden areas are a list, each one removed and reshaped by itself
Fen 261224: "For point clouds, can you expand the hide features. Can this be under a carrot menu 'Hide Areas', and
have this be a list with our standard list functions that you can add and subtract items from either by drawing,
or by selecting a polygon. And they should be editable."

- **Hide Areas** (`plantservice.cloud_hidden_items`; a point cloud's options' `sublist`, under a caret): each
  hidden area a row, "Area 1", "Area 2", with its size. Its + draws one or takes the polygon selected (the two
  ways there were); its bin shows that one again (`pointclouds.remove_hidden`); Hide and Show all are still
  the cloud's own buttons. Until now the areas could only be taken back last first, or all at once.
- **Editable in QGIS** (`layers.load_cloud_hidden`, `reconcile._apply_cloud_hidden_edits`): every cloud's hidden
  areas are outlines in one layer, "Hidden areas (point clouds)", which is edited as any other: reshaped, it is
  that area's outline; deleted, the area is shown again; a polygon drawn there hides one more area of the cloud
  picked in its list. The list's Edit puts the row's outline into editing.
- **Editable in Blender** (`cloud_hide_view.py`; the list's Edit): as a work area's is. Edit gives the area an
  outline in the view, in Edit Mode; reshaped, it is taken at Refresh with the other edits made by hand; that
  outline deleted by hand shows the area again.
- A row's size is in square feet or meters.

Not tested: real windows; a Mac; a real scan (PDAL is not on the build PC: QGIS's copy without the hidden points
is made by a stand-in in the tests).

## 0.105.55: Name, Created in and Demolished in on every list of built things; buildings in a section
Fen 261224: "Could additive objects (such as terrain operations, hardscapes, plantings, planting areas, clearings,
... structures, and entourage/objects), all have under the list their first input be name, second be 'Created
in', and third be 'Demolished In'"; "the 'created in' phase would always default to the one that you created it
in, the Demolished in would always default to 'Never'"; "Re plants, their status can stay".

- **The first options of a row** (`HostSession.life_fields`, `LIFE_LISTS`, `list_life`, `set_list_life`):
  hardscape and entourage objects have Name, Created in, Demolished in; plants and planting areas Name, Created
  in, then their Status as it was; terrain operations and clearings Name and Created in (an operation's ground
  is what the next phase starts from, a clearing is itself a taking away: neither is demolished); structures
  their Name before the Built in (now reading "Created in") and Demolished in they had. Added in one place,
  where each app reads and sets any list's options: no list's own code changed. A row that is not a built thing
  of its own (a species, a retaining wall worked out from an Alignment) is as it was. One that is an
  iteration's own shows its phase and cannot change it.
- **Demolished in** (`phases.set_demolished`, `demolished_in`, `can_demolish_in`; `Ridge_Life.DemolishedIn`;
  `states.visible`): a phase after the one it was created in. It stands in the phases before and is gone from
  that one on, in that phase's iterations too. Created later than it was demolished, it is no longer demolished.
- **Deleted by hand** (Fen: "if you manually delete ... an object in a phase after it was created ... it becomes
  demolished in that phase, and still exists in prior phases it was created in, but if you manually delete in
  the phase it was created in, it outright deleted"; `edits.delete`, `hardscape.remove`,
  `structureservice.remove_building`): so in both apps' views and with a list's bin. In an iteration of the
  later phase it is gone from that iteration only, as before. A plant's is its Status, as since 0.105.52.
- **A demolished hardscape's ground** (Fen: "Put it back"; `earthworks._hardscape_rows`): the terrain under a
  hardscape is the finished grade all along (only its dig-out was counted), so what goes back in is that volume,
  counted as fill in the phase it is demolished in.
- **A structure's Demolished in means the same** (Fen 261224: "Demolished in phase X means that it should be
  gone in phase X, it should not be drawn in Phase X"; `fromscan.demolished_in`, `set_demolished`, `standing`;
  `Ridge_Building.GoneIn`). Since 0.105.30 it named the phase that takes the building down, "drawn in that
  phase, gone after it". It is the phase it is gone from now, only a phase after the one it is built in, and
  reads "Never" when it stays. A project saved the old way is read as gone from the phase after the one it
  named, which is what it showed: no saved project's buildings change, and the value is rewritten only when it
  is set again. The soil carbon's reading of a demolished building follows.
- A demolished thing's row is not in the lists of the phases it is gone from: it is brought back from a phase
  it still stands in (Demolished in: Never).

Fen 261224, of a section drawing: "The trees arent using their profiles, many of them are those lollipop style.
And the building doesnt show up at all."

- **Buildings in a section** (`sectionviews._buildings`, `Cut.buildings`; the PDF and the DXF,
  `RIDGE-SECT-BUILDINGS`, `-CUT`): a section never collected them. Each building's parts as the iteration has
  them are laid onto the section's plane: what stands beyond the line within its depth is drawn as it is seen,
  the farthest palest, under the plants; where the line passes through one, its cut is drawn heavy; its name
  over it.
- **A Forest's trees** (`sectionviews.cut`): Fen, of the stand-ins: "thats odd because they are assigned a model
  and working properly in my 3d view". 690 of that project's trees are a Forest's. The view draws each as one of
  the Forest's species (`plants.forest_pick`), which have models; the section asked the Forest itself, which has
  none, and drew the stand-in. Each is drawn with the outline of the species the view draws it as.
- **A tree with no model at all** (`plantmodels._stock_profile`): the stand-in is an uneven crown on a trunk
  that widens to the ground, turned by where the tree stands, not a circle on a stick.

Not tested: real windows; a Mac.

## 0.105.54: a section's drawing saved where it is chosen, on a paper chosen, and as a DXF
Fen 261224: "under section, the Section Drawing export was never figured out. Can you make the PDF export actually
work, and also include a button that exports a DXF as well? Can there be a standard paper size selector for the PDF
too? Say all the Arch and Ansi paper sizes?"

- **What it did.** The drawing itself was made (tried on a copy of Site E). It was written into a temporary
  folder and handed to the system to open as a link, "Save as from your PDF viewer to keep it", always on a
  17 x 11 in page. Which step failed on Fen's Mac was not seen here.
- **Export PDF…** (`sectionservice.section_pdf(path=)`, `drawing_path`): saved where it is chosen, in QGIS's
  Save dialog and Blender's file browser (`ridge.section_export`), each starting at the project's Ridge Files ›
  Drawings, named "Section - <its name>.pdf"; then opened. What is said is the file's whole path.
- **Paper** (`svgpage.PAPERS`, a section's `paper`): ANSI A to E and Arch A to E (and E1), wide side across;
  ANSI B, 17 x 11 in, is what it was and what a section starts with. The page is that sheet (`SvgPage.size`,
  `pdf_of`): a scale asked for (1 in = so many feet) is true on it, and a drawing with no scale is fitted to it.
- **Export DXF…** (`cadexport.section_items`, `sectionservice.section_dxf`): the section's lines at their true
  size in the project's units, the distance along the line across and the elevation up (times the vertical
  exaggeration): the terrains, each hardscape's and treated ground's layers, the soil's horizons, the water
  table, the plants' outlines, a datum line with the stations, the names; on layers `RIDGE-SECT-…`. No fills.
- **The scale bar** stands just above the drawing's top right corner: it lay across the stations' numbers.

Fen 261224: "there is no good way for many things to change their phase. So for example I drew a hardscape in
Proposed that was supposed to be existing. Is there a way to change that now?"

- **A hardscape's Phase** (`HostSession.phase_field`, `set_phase_of`; in its options, last): the phase it is
  built or found in, to choose; it is there from that phase on. One that is an iteration's own goes with its
  iteration. There was no way but to delete it and draw it again in the other phase.
- As they were: a plant by its status (Existing: the first phase, 0.105.53), a clearing by its Phase, a
  building by Built in. Not yet: an entourage object, an Area or an Alignment (an operation is its phase's).

- **Bringing in a scan's trees was two thirds slower from 0.105.53** (1,500 made-up trees: 3.7 s on 0.105.52,
  6.1 s on 0.105.53; GitHub's own run of the speed test went over its limit). Sizing each tree at the first
  phase read the phases' dates and its species' values again for every tree, and wrote each tree four times.
  Read once for the whole scan and written once a tree (`plantbrowser.set_sizes_now`, `fromscan._sized`): 3.9 s.

Not tested: real windows (the Save dialog, the file browser, the PDF opening); a Mac; the DXF opened in CAD.

## 0.105.53: grading faster, Edit on more lists, Tab, an existing tree's size, models linked from Ridge Files
Fen 261224, of Site E: "I just ran a grading operation on this site that took what felt like minutes", and of
0.105.51: "IM still getting very long grading refresh times in that file".

- **Measured on a copy of Site E** (three operations, 25 tiles; one Alignment moved half a foot, then Refresh),
  on the build PC: the regrade 25.4 s before, 17.7 s after (the Driveway); 25.1 s and 17.8 s (the Road). The
  graded ground is the same to the last bit both times (every surface's points and triangles compared). In a
  QGIS session: 28.4 s and 20.0 s.
- **A point's place along a line, asked once** (`util.along`; `sections.locate`, `Armature.heights_along`).
  Grading asked where the same points lie along the same Alignment three and four times running (its height
  there, its cross-section's shape there, its sides' runs there), each a look along the whole line.
- **The ground's triangles ready for a query** (`sampling.TinSampler`): what the test of a point against a
  triangle needs of the triangle alone is worked out once; a query took each triangle's corners from the points
  again for every point tested.
- **QGIS: a grading edit is regraded by Refresh's own step** (`reconcile._GroundWhenAsked`). Applying the edit
  regraded the phase on the spot, on the main thread: the window did not answer, no progress showed, and
  Refresh, finding the ground graded, said "terrain untouched" and gave no times. Only what is placed in the
  same Refresh (a plant, an object, a context feature) asks for the new ground first. It was graded once
  before too: this does not shorten it, it shows it and its times.
- Not found here: the 16 s of "Checking what changed" in Fen's log (0.1 s on the copy).

Fen 261224: "howabout just an 'edit' icon next to the trash on the right side above each list, and when you
click that, it edits the feature you have selected?"; "Nothing should ever open the vertex editor by default";
"if the 'Tab' in QGIS could toggle edit mode more reliably".

- **Edit on hardscape, clearings, buildings and planting areas** (`panel.EDIT_LISTS`; it was on operations,
  sections, spots and work areas). What it edits is said once (`HostSession.edit_target`): a paving that
  follows an Area or an Alignment is drawn from it, so that Area or Alignment goes into editing, and it is said.
- **QGIS never switches the vertex tool on** (three places did).
- **Tab in QGIS** was the map's own key: it worked only while the map had the keyboard. It is the window's:
  with the mouse over the map and nothing being typed, Tab toggles editing; anywhere else it is passed on as
  Tab. With a layer Ridge works out current (or none of Ridge's), Tab edits the item picked in a Ridge list.

Fen 261224: "often I dont know the age of the trees. Id like to be able to place a tree and scale it to the size
shown in the Lidar Scan ... age the tree to the relative proportion of its mature size".

- **An existing plant's Height and Width at the first phase** (`plantbrowser.set_size_now`,
  `plantlife.age_for_height`): its age there is worked out along its species' growth and kept as its own, so it
  grows on with the years. As tall as its species' mature height or taller: full grown at that height. Its
  width is kept as its own proportion.
- **An existing tree scaled by hand in Blender keeps that size** (Fen: "for existing trees, I may be adding a lot
  of them quickly and custom, so it would be great if I could use blenders scale without a lot of data entry";
  "If I scaled it to a size, I would want the existing tree to retain that exact size"). Ridge remembers the size
  it drew each plant at (`plant_looks.DRAWN`); an existing plant whose size differs is read as an edit, as a
  move is (`edits._diff` "resized", `_take_sizes`): it is that tall and that wide on the date shown, and Ridge
  draws it so from then on. A drawing before the edit is applied leaves it as it was put. A planted (new) one
  is put back: its size is how it was planted.
- **Trees from Ridge Points grow** (Fen: "they can grow relative to the mature height and width of the species
  assigned to them"): the scan's height and width are the tree's at the first phase (`fromscan._sized`), not its
  own mature size. Trees already brought in change when they are brought in again.
- **A plant marked Existing is the first phase's** (Fen: "if the tree is marked existing, it goes into the
  Existing phase and follows these rules"; `plantservice.set_plant_status`).

Fen 261224: "I think linked from disk is the move, and by disk I mean the Ridge Files folder that comes with
each project"; "Under 'where graded over', the default should be 'hold its ground (a step)'".

- **Plant models start out kept in Ridge Files** (Advanced › Keep them in Ridge Files, on unless switched off):
  a .blend that never had it switched moves its models there at its next save.
- **A new paving holds its ground with a step.** Those in a file already are as they were.

Fen 261224: "can you unlock all the layers in QGIS that dont need to be locked?"; "Still not seeing the hardscape
edit options for items that arent attached to an alignment/area".

- **An Area hardscape with its own outline is edited in QGIS's Hardscape layer** (`layers.load_hardscape`,
  `reconcile._apply_hardscape_edits`, `hardscape.own_outline`): the layer can be edited when there is one; its
  reshaped outline is taken at Refresh; one deleted there is removed. A change there to one that follows an
  Area or an Alignment, or to a line with a width, is said and drawn again as it was.
- Every other locked layer is one Ridge works out, except soil units and test pits, whose edits nothing applies
  yet: not unlocked.

Looked at in a real window (a map and two fields, on the build PC): Tab with the mouse over the map and the
keyboard elsewhere toggles editing on and off; while a field is typed in, and with the mouse off the map, Tab
goes to the next field. The first try passed the key on to the widget that had the keyboard, which came back
to Ridge's shortcut without end: the keyboard is moved to the next field instead.

Not tested: the rest in real windows; a Mac; Tab's focus on a Mac.

## 0.105.52: a plant model's pictures go with the Blender file, and trees from Ridge Points are in the first phase
Fen 261224, of a colleague's project opened on a Mac: "my trees lost their texture again. Can you debug why this
is happening?" The log said: "11 files this Blender file reads not found on this computer: bq_Bark_...".

- **Why.** A plant's Complex model taken from another library (Botaniq's) reads its pictures from that library's
  own folder on the computer that took it. 0.105.39 found and kept the pictures under the project's folder; these
  are not under it, so on another computer they were not found and the trees were pink.
- **Now, at saving** (`shared_paths.kept_with_models`): the pictures of Ridge's plant models whose files are
  outside the project's folder are packed into the .blend, and said in the log. A .blend saved once with this
  Ridge on the computer that has the library shows its trees on every computer.
- **Now, at opening** (`shared_paths.found_again`, `find_by_name`, `library_folders`): what is still missing is
  looked for by its file's name in this computer's own asset libraries (Preferences › File Paths), and read
  from there. What is in none of them is said by name, as before.
- **"While showing the plants in another style: ValueError: invalid null reference in method 'file_by_guid'"**
  (the same log): an object among the plants with no id of Ridge's stopped all of them being shown in another
  style and over the years. It is passed over (`plant_looks._facts`).

Fen 261224: "whenever buildings and trees are brough in from Ridge Points, they should be placed in the Existing
phase, unless otherwise noted."

- **Trees** (`fromscan.bring_in_trees`): they had the status Existing but were in the Proposed phase, so the
  Existing phase did not show them. They are placed in the first phase's Base; trees an older Ridge brought in
  into a later phase are put in the first when they are brought in again (said in the notes), unless an
  iteration changed them.
- **Buildings** already stood from the first phase; nothing changed.
- With that, a tree of an earlier phase can be changed in a later one: an iteration's own showing or hiding of it
  is honoured (`states.visible`), and a plant of an earlier phase deleted in a later phase's Base is given the
  status Remove there, not taken out of the earlier phase (`edits.delete`).

Not tested: a real Blender window, a Mac, Botaniq's own library (a made-up library stands in for it).

## 0.105.51: an edit made by hand is never put back by a redraw, and belongs to the iteration it was made in
Fen 261224: "could you take a deep look at how the iterations works, and test all the different systems to make
sure its really resilient? I really need to be able to rely on it. It seems like sometimes theres an issue when I
move something, and if I dont refresh, itll revert the move. Or sometimes refreshing seems to reset the move."

- **Blender: a move reverted without a Refresh, and Refresh then did nothing.** Every drawing of the view (the
  season or the year, an eye, a switch, an option) puts each object where the project has it. A plant, an
  entourage object or an Area moved since the last Refresh went back, and Refresh had nothing left to apply:
  held by a test (all three back where they were). What was edited by hand is now applied before the view is
  drawn again (`session.keep_edits`, `edits.EditsMixin.keep_edits`: moves, reshapes, what was added or deleted,
  Areas and Alignments, a building's parts, section lines, plans, work areas, dimensions and leaders). Never
  from a view that was not drawn whole, and never inside a Refresh (an object just added was read as new once
  more, and added twice: found by the test). The terrain is graded again, and plants put on it, at Refresh as
  before. A row of a list whose drawing was deleted by hand is still removed at Refresh, its drawing held out of
  the view until then; what was dragged out of Ridge's tree still waits for Refresh, which asks.
- **Iterations: an edit not refreshed yet belongs to the iteration it was made in.** In Blender another
  iteration could not be shown ("Refresh before switching iteration"); in QGIS it was refused in the panel, and
  an iteration made with an edit waiting took the edit along into the new one, the one it was made in never
  having it. `HostSession.set_state`, `new_state` and `promote` now apply what waits first, to the iteration
  shown; QGIS's panel does so before switching iteration or phase, and says so.
- **Looked at, as they were**: in QGIS a move of every editable kind (plants, objects, Areas, Alignments,
  buildings, clearings, context) in an iteration, then Refresh, the other iteration shown and this one again, a
  second move; and with the layers loaded again, the panel refreshed, the layer's own edits saved, Save, and
  other lists' options changed between the move and the Refresh: the move stayed in the layer, was applied to
  that iteration alone, and a paving followed its Area there.
- **A solar clearing's 100% line missing** ("One of the solar studies isnt showing the maroon red line for the
  100%, the others are, just not this one. Am I missing a settings?"). No setting: a clearing lists only the
  trees that each take a thousandth or more of its sun, and the last few percent are had from very many that
  take less. The 100% line was drawn round the listed trees alone: the same as the 90% line's, exactly under it.
  Each step now keeps where every one of its trees stands (`solarclearing._steps`, "xy"), and its line is drawn
  from them (`clearing.step_limits`); a clearing whose steps were kept without is worked out again at Refresh
  (`clearing.stale`). On a copy of Site E the 100% line takes in about ten times the ground of the 90% line.
- **Not in this build**: the Edit button on every list (asked 261224): the next.

## 0.105.50: iterations: a roof's clearing and its building; buildings by iteration in QGIS; the latitude; Arial
Fen 261224, a project of three iterations (Site E), its building and its roof's clearing in another place in each.

- **A solar clearing "huge" in two of the iterations** ("the 'clearing area' is also acting very strangely, see
  screenshot, its huge"). There the clearing's copy had no building (OnBuilding empty: taken from faces whose
  object did not say whose it was, or copied before 0.105.31), so the building under it was counted as its
  shade: about half and two thirds of the year's sun. Measured by solar access, the share asked for could never
  be had, and every tree in reach was cut. At Refresh a clearing taken from faces with no building is now given
  the one whose own points its faces' corners are (`clearing.building_under`, `adopt_building`): never its own
  shade, followed from then on, worked out again. On a copy of Site E: no shade from buildings in any iteration,
  and a few trees cut where it was all of them.
- **QGIS: a building did not move with the iteration** ("in QGIS only the clearing moves"). Its outline was
  always Base's (`fromscan.footprint` asked without the iteration); a point cloud's Leave out the buildings
  alike.
- **QGIS saved one project with another's latitude and longitude.** The diagnostics of two projects each showed
  the other's. They were worked out once and kept until `open`; a project opened another way (a task,
  Reconnect) was saved with the one before's. They are let go wherever a file is loaded and worked out for the
  project being saved. They feed Blender's sun and every solar clearing: **a project saved from QGIS after
  another was open may hold the wrong ones; a Save from QGIS with 0.105.50 writes the right ones.**
- **Labels in Arial** ("can you use Open Sans font for all labels? Its more universal. Or even better Arial"):
  QGIS, every labelled layer of Ridge's (`styles.label_font`: the family only; a layer styled before is put
  right without being styled again); Blender, the labels drawn over the view (`labels.label_font`: Arial's file
  on a Mac or Windows, loaded once; elsewhere the metric-compatible font, or Blender's own).
- **Not found: the hardscape of the iterations** ("in Blender, only the structure and clearing move"). In the
  file sent the hardscapes and the Area and Alignments they follow are stored once, the same in every
  iteration: there is nothing by iteration to draw. Moving an Area in an iteration does make its own copy there
  and its paving follows (tried on a copy). Where the iterations' own were lost, or whether they were ever
  saved, is not known. The file also holds an Alignment that belongs to no iteration shown.
- **Not Ridge's: a crash of QGIS on a Mac** when a toolbar button's menu opened while a project was loading (in
  Qt's own code, `QCocoaWindow::setVisible`; no Python in it).

## 0.105.49: areas of a point cloud hidden by outlines
Fen 261224: "Could there also be an option under point clouds to add polygon(s) that hide areas of the point
cloud?"

- **Hide an area** in the picked point cloud's options, in both apps: **draw it** (corner by corner) or **the
  selected shape** (Blender: a closed curve or a mesh of the person's own; QGIS: the selected polygons of any
  layer). Its points inside the outline are not drawn, whatever they are (its trees' points too). As many as
  wanted; **Show the last hidden area again** and **Show all of it again** appear once one is hidden, and a line
  says how many are hidden and their area. The outlines are kept with the cloud
  (Ridge_PointCloudView.Hidden, a MultiPolygon's WKT; `pointclouds.hidden_areas`, `hide_area`, `show_last`,
  `show_all`), so they are the same in both apps and every iteration; the scan's file is never changed.
- Blender leaves them out where it leaves out the buildings and the plants (`pointclouds.near`), and draws the
  clouds alone again. QGIS draws a copy of the scan without them, made by PDAL once for each set of areas in the
  cache folder (`layers._cleared`, `clearing.pdal_pipeline(hidden=)`: the copy the clearings already use); when
  PDAL cannot run it says so and shows the whole scan.

## 0.105.48: point clouds in the draw order; the draw order a standard list; QGIS can follow its Layers panel; Clearing's Labels
Fen 261224.

- **Point clouds in the draw order** ("add the point clouds to the draw order, and put them between hardscape and
  terrain"). A new kind, Point clouds, just over Terrain in Ridge's own order (`draworder.KINDS`). In QGIS a point
  cloud's layer was of no kind and drawn over everything; it is now where its row is. A project that kept an
  order before has Point clouds put in just under Hardscape. Blender draws in three dimensions: nothing changes
  there.
- **The draw order is a standard list** ("Seems like this draw order panel should just be a standard list too"):
  `listkinds.DrawOrder`, the twenty-first: the same list as every other in both apps, with its arrows only (no +,
  no bin, no rename: its rows are Ridge's own), and a line under it saying what the picked row is drawn over and
  under. Each app's own rows of labels and arrows, and Blender's `ridge.draw_order_move`, are gone.
- **QGIS: Follow the Layers panel** ("in QGIS, could there be a toggle to just have the QGIS layer order drive the
  draw order"). A checkbox over the list, kept with the QGIS project: on, Ridge sets no layer order (QGIS draws
  as its Layers panel lists them, grading lines and the work area's mask included) and the list is greyed; off,
  Ridge's order is back.
- **Clearing: Labels** ("CAn you also add a toggle for clearing labels? That can be at the top of the clearing
  panel above the list"). A checkbox over the Clearing list in both apps, kept with the project
  (Ridge_Project.ClearingLabelsOff): off, a solar banana's months and hours are not drawn; its lines stay.
- **A long hang saving in QGIS, not found yet; the file now says where** ("I just had a long hang when saving a
  QGIS file"). The diagnostics file had "Started: Save" at 10:38:28 and "Saved" at 10:40:00, with the bar at
  "Putting plants and objects on the terrain" and nothing written between: 92 seconds, under the two minutes at
  which a hang was written. Everything Refresh does after the terrain (objects and plants put on the ground,
  the alignments, the hardscape's bodies, the retaining walls' bodies) was one step. Each is now said before it
  starts and timed when it takes over a second (`refresh._step`), a save's own steps are said in QGIS, and where
  the code is is written after 30 seconds, not 120 (`log.HANG_S`). The cause is not known: a hardscape's options
  had been changed just before the save, so its bodies are the first guess.

## 0.105.47: what is deleted by hand in Blender stays deleted when the view is drawn again
Fen 261224, of 0.105.46's open question: the entourage object's row "Stayed after Refresh".

- **Blender: a deletion by hand was forgotten when the view was drawn again before Refresh** ("When I have an item
  in entourage, and in Blender delete it from the Collections, it still shows in Ridge. Can you make sure all items
  that are deleted in Blender or QGIS interface are deleted from Ridge too"). A deletion by hand waits for Refresh,
  known only by the object being gone. Anything that drew the view again first (the season or the year, an eye, a
  section's switch) drew the object again from the project, and nothing was left to say it had been deleted:
  Refresh removed nothing. Held by a test that failed ("nothing was waiting"). Now, before the view is drawn again,
  what was deleted by hand since it was last drawn is read (`display._deleted_by_hand`: plants and objects, Areas
  and Alignments, and what stands for a list's item) and, once drawn, taken out of the view again with its cut's
  copies (`_keep_deleted`): it is still counted with the edits waiting and removed at Refresh. Blender's Undo
  brings the object back and the deletion is gone with it, as before. A deletion made in one iteration or phase
  is not carried to another shown before Refresh (the object is drawn again there, and nothing is removed).
  QGIS was not changed: a layer with edits waiting is never filled again there (0.105.38).

## 0.105.46: the inside of a building cut by a plan is white in QGIS
Fen 261224, testing 0.105.45 on a Mac.

- **QGIS: a white ground inside a building a plan cuts** ("is it possible that when buildings are cut with a plan,
  that anywhere inside the building has the area below it blocked out? For IFC buildings from Architects, I would
  think it would do this because of the floors below the plan cut, but in QGIS, I see the terrain below. My goal is
  to have anywhere thats cut by a plan have a white background to block out the terrain below"). QGIS draws a
  plan's cut as lines and fills over the terrain's layers: nothing of a building but what the level passes through
  was drawn, so the hillshade and the contours showed through its rooms. The plan's cut now says, first, the
  inside of each building (`plans._inside`): what its parts at the cut and below it, down to Seen below, cover
  seen from above (its floors and slabs; never the roof or the storeys above, whose eaves reach past the walls),
  joined with what the lines of its cut close round (the rooms of a building with no floor: one from a scan,
  brought in light). A courtyard stays open. Drawn white with no line of its own, under what is cut ("Inside the
  buildings" in the layer Plan cut). Blender cuts the meshes themselves and is as it was.
- **Looked into, nothing changed: an entourage object deleted in Blender** ("When I have an item in entourage, and
  in Blender delete it from the Collections, it still shows in Ridge"). Tried without a window: deleted plainly,
  with a section cutting, and in a second iteration, the object is counted as an edit waiting and the item is
  removed at Refresh, from the project and its list. Until Refresh its row stays (nothing is removed before
  Refresh, as for every deletion by hand). Asked of Fen: whether it stayed after a Refresh.

## 0.105.45: buildings scattered under a section's cut; Esc; QGIS draw order and plan; lines to move; solar access seen
Fen 261223, testing 0.105.44 on a Mac (Blender 5.3.1, QGIS 4.4).

- **Blender: buildings scattered with a section on** ("It just reproduced tons of copies of the building all over
  ... it seems to be doing something almost the same as when the trees were all stacked up"; the panel said "Edits
  not refreshed: 51 buildings moved" with nothing moved). Two causes, both closed for every kind of object:
  - Blender works out an object's world matrix only while the object is shown. One switched off in the viewport
    (what a section's cut slices is seen as a trimmed copy, its original switched off) comes back from a .blend
    opened again, and from Undo, with none, though its own place, turn and size are kept. Whatever read
    `matrix_world` of one read it as standing on the project's origin: 51 of 58 scanned buildings "moved" there,
    and were moved at the next Refresh. Held to Blender itself by a test. Now `view.world_of(obj)` works a world
    matrix out from the object's own settings (and its parent's), the readers of an edit use it (buildings, Areas
    and Alignments, the cut's copies), and `view.settle_switched_off()` gives every switched-off object the matrix
    its settings say when a .blend is opened, after Undo and Redo, before edits are read and before a cut is made.
    (The trees were read from their own settings in 0.105.35.)
  - A cut copy found away from where it was put carries its original with it (0.105.39). "Where it was put" was
    the world matrix the copy was given, compared with the one Blender holds; Blender works that out again from
    the copy's place, turn and size, and what comes back differs where those cannot say it (a skewed matrix: 0.2
    in a test) or only nearly (far from the origin). A copy nobody touched was read as moved by hand. Now its own
    place, turn and size are kept and compared (`matrix_basis`), to a millionth of their size.
  - The diagnostics filled with "Writing to ID classes in this context is not allowed" three times a redraw: the
    copies' moves were carried while Blender drew a panel. Nothing is written there now; it is carried as soon as
    Blender allows.
- **Esc for All sections, wherever the mouse is** ("very non-responsive and sometimes only works after hitting it
  a few times. In QGIS it seems to only work when the mouse is over the viewport ... It should work in both apps
  no matter where the mouse/cursor is, quickly and immediately"). Blender: the key did its work at once, but a
  panel is drawn again only when something says so, so nothing was seen until the mouse moved; every sidebar is
  now told to draw, and Esc is in Blender's Window keymap (asked over any editor), not the 3D View's. QGIS: one
  Esc for the whole window, whatever has the keyboard (it was the panel's alone); it also ends click for options.
- **QGIS: a layer under Ridge is drawn under Ridge** ("I added an ortho image below the full layer stack in QGIS,
  but for some reason all of ridge draws below it"). A layer that is not Ridge's, under all of Ridge's in the
  Layers panel, was taken with the terrain's layers and went wherever Terrain is in the draw order (over the plants
  and the contours when Terrain was moved up). It is drawn last, whatever that order.
- **QGIS: click for options is not on at start** ("it starts with the '?' instead of the cursor, and hitting
  escape doesnt get rid of it"). 0.79.0 switched it on whenever a project opened, as Fen asked then (261216); the
  map then started on a tool that is not QGIS's own. It is on when its button or its key says so.
- **QGIS: a plan shows the building's floor plan again** ("turning on the plan no longer shows the floor plan of
  the building"). What a plan cuts through is filled since 0.105.39, each closed line by itself: a part cut as a
  ring (a ring of walls built as one part, a foundation, a slab with an opening) was filled across its hole, the
  rooms under a dark slab. `plans.cut_lines` now gives each area a part is cut through with its holes
  (a MultiLineString: its outline, then the holes), and the style fills between them.
- **Dimensions and leaders are lines that can be moved (Blender)** ("an actual line that shows up in blender, and
  that can be TAB edited ... leaders ... move the arrow head and the text location independently ... the arrow head
  tip, the elbow ... and the text location"). Each has a line of its own in the view, its points ON the lines
  drawn (so nothing new is seen): a dimension's first point, the two ends of its dimension line, its second point;
  a leader's tip, its elbow, where its text begins. Moved in Edit Mode (or the whole line in Object Mode), it is
  taken at Refresh: a measured point snaps to the design as a click does; an end of the dimension line sets its
  offset; a leader's elbow and text stay where they are on the ground whichever point is moved. A leader's text
  now begins where it is put (`lx`, `ly`; a short landing beside the elbow until then). Deleted by hand, its item
  is removed. Shown and hidden with its section's checkbox.
- **Solar clearing: the Secondary sun is a line on the ground** ("the line that I was looking for was the one on
  the ground, not the solar banana ... Might as well keep the banana as a separate toggle"): the limit of what
  would be cleared were the sun wanted the Secondary's months and hours, worked out at Refresh and kept with the
  clearing, in purple; the banana's second lines have a switch of their own. Nothing is cleared by either.
- **Solar access: its steps as lines, and the banana drawn by energy** (Fen, at 80%: "the clearing shrinks
  considerably, and the solar banana gets bigger"; "preview the trees by every 10% ... that gradation in preview
  rail lines of different colors"). Measured by solar access the banana is the whole day's, while what is cut is
  the trees that take the most energy. **Limits: Steps of solar access** draws the limit of what would be cut for
  100, 90, 80 and 70% (red, orange, yellow, green), worked out with the clearing: the same trees in the same
  order, stopped at each share. And Blender draws the banana strong where the sun gives the clearing the most
  energy and faint where it gives little (four strengths).

Not seen in a real QGIS window or on a Mac. The buildings already scattered in a project are not put back.

## 0.105.44: deleted by hand, three more kinds; QGIS line styles in Blender; protected trees
Fen 261223: "Can you build all the items in the 'asked for by you but not built yet'? Except no need for opacity
control in QGIS, that's native and already available there."

- **Deleted by hand in Blender, removed at Refresh** (0.105.39 did sections, plans, ponds, work areas, clearings
  and a scanned building): now also a **hardscape** (when none of its layers' objects is left), a **point cloud**
  (the project lets go of it; its file stays where it is) and a **linked CAD drawing** (when none of its objects is
  left). One layer of a hardscape, or one piece of a drawing, deleted alone comes back at the next drawing.
  Dimensions, leaders and spot elevations have nothing in the Outliner to delete: they are drawn over the view.
  Also fixed: straight after a Refresh that changed nothing, a deletion by hand was not noticed.
- **QGIS line styles in Blender** ("When context is imported with QGIS line styles ... They dont seem to come in
  looking right in Blender"). Blender drew a context layer with its first symbol only. Now:
  - a layer styled by **categories or rules** is drawn class by class, each in its own color, width and dashes;
  - a symbol made of **several lines** (a road's casing under its fill) is drawn as all of them: the fill, with
    the casing as a band along each side;
  - **marks or hash strokes along a line** are drawn as dots of their size at their spacing;
  - polygon layers' outlines are read the same way.
  The looks are kept when QGIS saves, as before. A look set for the layer in Blender is still that layer's own.
  Not carried: fills, labels, markers at points.
- **Protected trees** ("a tree no clearing ever cuts, even worked out again; how many hours of sun keeping it
  costs; easy to spot in both apps ... We're using this to save oaks that are hundreds of years old"). A plant's
  Never cut is now **Protected (never cut)**, and holds for every clearing: an Area clearing leaves it standing
  (it used to remove it), and so does a solar clearing whatever its list of cuts says. A solar clearing says what
  keeping its protected trees costs, in hours of sun a day or, measured by energy, in percent. Each protected
  tree has a gold ring round it in Blender and a gold disc under it in QGIS (the layer Protected trees).

## 0.105.43: a solar clearing measured by the sun's energy (solar access), with the site's weather
Fen 261223: "Can you do some research on how solar panels measure optimum placement, Does it have to do with hours
per day, or do different hours have a higher rating? Say, for example, noon is the highest rating, 11 a.m. less, 10
a.m. less ... I'm trying to quantify how much sun is actually needed and what the trade-offs are for less hours";
then "a pull down before the options with the way it's done now, and then also your alternative versions ... real
weather for the site would be great. Can you hook it up to NREL's data? ... giving clear sky model as the default";
"make sure that the options as they exist now are available by default".

- **Measure**, a pulldown before a solar clearing's months. **Hours of sun** is the default and is exactly what it
  was: nothing about an existing clearing changes. **Solar access** puts its own settings in place of the hours:
  the share of the sun's direct energy that reaches the clearing (the solar trade's measure; installers ask for 75
  to 80 %). An hour near noon counts for much more than one near sunrise: the beam comes through less air and
  strikes the surface more squarely. On a level surface in June at 42 N, the six hours round noon hold about
  two thirds of the day's energy.
- **Solar access wanted** (percent). Trees are cut, the one that takes the most energy first, only until the
  clearing as a whole has that share: a tree that shades it early or late may stand. (Hours of sun cuts every
  tree in the sun's path, as before.) Each tree's row says what it costs in percent of the energy.
- **Falling on**: the clearing's own plane (a roof's faces, or the ground's slope: panels lying in it), level
  ground (a garden), or a surface that always faces the sun.
- **Sky**: a clear sky (the default; needs nothing), the site's weather from **NASA POWER** (its last three years,
  hour by hour; no key), or the site's typical year from **NREL** (a free key of your own, typed once and kept on
  your computer, never in the project). Get the site's weather fetches it once and keeps it beside the project's
  other cached files; what is asked of either is the site's latitude and longitude rounded to a hundredth of a
  degree, nothing else. On a computer that has not fetched it, a clear sky is used, and said.
- **What it says**: solar access now and with the trees cut, against what was wanted; month by month; what it
  was reckoned on and with; and the same as peak sun hours a day (the trade's unit).
- Only the sun's beam is counted (a tree takes the beam; the sky's diffuse light is much the same with it or
  without): said in the panel. The hours-of-sun map is still in hours.
- NREL's service was found at a newer address than its older documents give: Ridge tries the newer, then the
  older.

## 0.105.42: a scanned building as one shell; standard assemblies; a raster from a GeoTIFF, with opacity
Fen 261223.

- **Buildings as Light are one simple shell** ("when I imported I selected simple mesh, but ... it seems to be
  creating complex thick walls and roofs with different materials. In the 'simple' setting, it can just be one
  simple exterior mesh with no thickness, and the walls and roofs merged at a clean edge"). One object a building:
  each wall's outside face and each roof face, no thickness, one color, the walls meeting the roof in one edge.
  It was two objects of closed prisms and slabs in two colors. A building already in a project changes when its
  scan is brought in again (if it was not changed here). Make IFC still builds a building whole.
- **Standard assemblies come with Ridge** ("can ridge have it come preloaded with standard assemblies, even if its
  not connected to an office folder?"). At its next Refresh a project is given Ridge's set, once: paving (concrete,
  asphalt, pavers, bluestone, brick, permeable pavers, gravel and stone dust paths, a deck, steps), walls
  (concrete, block, segmental block, dry-laid and mortared stone, granite, timber) and planting (mulch, beds,
  topsoil). One the project already has by name is left as it is; one deleted afterwards stays deleted. A
  proposal, to refine: stone and brick have no carbon figure yet, and say so.
- **A raster from its own file, in Blender** ("could this also just be rasters, and allow you to open a raster from
  a tif file?"). Context › Rasters › Add a raster from a file: a GeoTIFF, or a picture with a world file beside
  it. It must be in the project's coordinate system and square to the map (Blender cannot reproject: one in
  another system is refused, with the advice to add it in QGIS). The file stays where it is. Draped on the
  terrain, as QGIS's rasters are.
- **Opacity** for every raster ("could this have transparency"): the small icon on its row asks for a percentage;
  the ground shows through.

## 0.105.41: an Area builds the retaining wall (and the other pieces) of its cross-section
Fen 261223: "I have an Area that has a cross section called 'Retaining wall patio' assigned to it. That cross
section has a two foot retaining wall. But that retaining wall doesnt show up in the actual grading after refresh?"
(0.105.39 said why; "please build, fine for that to be a separate build".)

- **Built round the Area's edge, on the outside**, as along an Alignment: a retaining wall, a curb, a shoulder, a
  swale, in the cross-section's order; the Area's cut and fill slopes start beyond them. The Area itself keeps its
  size: the pieces are added outside its outline.
- **A retaining wall** takes up its height at the edge: a patio 2 ft above the ground with a 2 ft wall is level to
  its edge, drops at the wall, and meets the ground at the wall's foot with no slope. A wall lower than the fill is
  followed by the fill slope from its foot. Where it is built is the piece's own setting, as on an Alignment: Cut
  and fill (only where it holds fill: in cut there is no wall and the cut slope starts at the edge), Cut only, Fill
  only.
- **The wall itself** is drawn as a solid in both apps and is a row of the Hardscape list ("A1 Retaining wall 1
  (edge)"), with its eye and its settings (height, thickness, cap, batter, footing, assembly), which are the
  cross-section's piece's.
- **A paving that follows the Area** stops at the Area's own outline, inside the wall.
- **An Area already using a cross-section with pieces changes at its next Refresh**: it gets them. Its options say
  what it builds ("Round its edge, from ..."), where 0.105.39 said it built none.
- Corners are sharp unless the Area's base edge has a fillet, as an Alignment's are.

## 0.105.40: Iterations; one section alone in both apps; a solar clearing's Sun by and Secondary
Fen 261223.

- **Design states are called Iterations** everywhere you read them: the panel, its hover texts and messages, Help's
  Manual, the emergency export's notes, and the documents ("Lets rename design states 'Iterations' everywhere").
  Nothing in a project file changes.
- **One section shown alone, in QGIS too** ("I love this thing you did in blender ... shows only that panel ... with
  the 'all sections' button ... would it be possible to use that same feature in QGIS?"). What the search and the
  pop-up menu go to is shown alone in the side panel, with an All sections button; a click on any tab does the
  same.
- **Click for options shows the section alone, in both apps** ("in QGIS the click for options mode does a pop up,
  would prefer it do what blender does"): the thing clicked is picked in its list and its section shown alone; no
  box by the cursor (a station and a vertex keep their small box).
- **Esc is All sections** ("Could hitting 'Esc' do the same as the All Section button?"), in both apps, only while
  one section is shown alone; at any other time Esc is the app's own.
- **Solar clearing: Sun by** ("there is the 'hours of the sun' and then there is the sun from and to. Are these two
  separate options that need a toggle between them?"). They were both read at once: so many hours round noon,
  inside the window. Now a pulldown chooses one, and only its fields are shown: Hours a day (round noon), or From
  an hour to an hour. A clearing made before is read as whichever was deciding its sun, so what it clears stays
  the same (but where both were, one cutting into the other: there the window is taken, whole).
- **Solar clearing: Secondary** ("a 'Secondary' Carrot, that has those same five features... they dont impact the
  clearing or the solar banana, but they draw a separate second preview line"): its own months, Sun by, hours or
  window, and Show its line. Drawn in purple in both apps (Interface › Lines: Clearing: Secondary sun's lines);
  nothing is cleared by it and nothing waits for Refresh.
- **Windows** (the core suite's first run there, in 0.105.39's check: 983 of 989 passed). Every text file Ridge
  reads or writes now says UTF-8: on Windows a report's "320–321" was read back as other letters, and a text with
  a letter the system's own encoding lacks could not be written. Four tests were written for a Mac's paths and
  are right on Windows now. GitHub had no Mac free to run the suite on: no result there yet.
- **QGIS 4**: something added to a closed section no longer shows over its title (the one test failing since
  0.105.19).
- **Blender**: a project opened after another in the same Blender no longer takes the last one's way of cutting a
  section (draft or exact).

## 0.105.39: a round of feedback from two computers
Fen 261223, over a day of work on two projects with a colleague, each note with its screenshot or diagnostics.

**A .blend and its project**
- **The wrong project opened** ("I had a 'template' blender file ... its opening the old project somehow ... coming
  back like a ghost"). Bonsai keeps its own link to an IFC inside a .blend; a .blend saved from a template kept the
  template's, and Ridge followed Bonsai. Now the project the .blend remembers is Ridge's whatever Bonsai loads;
  General says "Bonsai also loads ..." with a button, Let Bonsai's file go.
- **Pink trees on the other computer** ("the textures for the trees didnt come in properly"). Pictures and linked
  files were kept by their whole path on the first computer. They are now looked for under the project's folder
  when a project opens, and written by their path from the .blend at saving. (0.105.37's search gave up on a file
  several folders down: fixed.)
- **"Save 1 modified image(s)"** at closing: the assembly's section picture, made by Ridge, is now kept with the
  file so Blender has nothing to ask about.
- **Two Ridge groups in QGIS's Layers panel** on the other computer: the group was found by the project's whole
  path. Now by its file name, and two are merged into one.

**Buildings**
- **Outlines** ("includes the entire exterior, like a convex hull ... shouldnt merge separate objects within a
  structure"): the true union of a building's parts seen from above, apart where they are apart. The contours are
  hidden under each part, not between them.
- **A scanned building deleted in Blender stayed in the IFC** (and QGIS's plan cut it beside the architect's:
  "two full copies of the building"). What stands for a list's item, deleted by hand in the view, is now a pending
  edit and removes the item at Refresh: a section's line, a plan, a pond, a work area, a clearing, a building
  from a scan. In QGIS a deleted feature has always removed its element.
- **Under a section's cut**, Select its objects selects the whole building, and a move is kept.
- **A part copied by hand** (duplicate, or copy and paste) is a part of its own at Refresh; it "crossed wires"
  with its original.
- **What a plan cuts is filled** in QGIS.

**The panel**
- **+** beside the Phase and the Iteration pulldowns at the top, in both apps. A new iteration is based on the
  Base unless another is chosen.
- **Bring in all** in Import › Ridge Points.
- **The Assembly pulldown** of a hardscape showed only "—" in a real window: it lists the assemblies again.
- **A click tool** (a spot elevation, a dimension, a plant) stops on a click in a panel instead of placing one.
- **Context**: QGIS's settings are inside its caret; Rasters has a caret of its own. Views' Spot elevations no
  longer repeats its name.
- **An Area with a cross-section that has pieces** (a wall, a curb) says they are not built: an Area takes its
  slopes from the cross-section, not its pieces. Building them is 0.105.41.
- **Ridge Points' traced trunks** (the brown lines) are no longer brought in or drawn ("We dont need this trunk
  data").
- **A QGIS line's width** set in points or pixels was drawn near three times as heavy in Blender: now converted.

**Speed**
- **Site E's Road, 25 s of every Refresh**: measured on a copy. Nearly half was one step, finding where each point
  of ground lies along the road's edge, done against the whole edge thousands of times. Done on short pieces now:
  25.4 s to 17.8 s, and the ground comes out the same at every one of its 249,007 points.
- **Save in Blender** shows the same progress as Refresh ("Saving in blender just took forever and I force quit":
  it was refreshing, and said nothing).

**Diagnostics** ("our diagnostics dont seem to capture python errors ... Should they self delete too after say 3
days")
- Every Python error either app did not handle is written whole (Blender's went to its console alone).
- A line for each thing done ("Did: ..."), so what led up to a fault is there to read.
- When a Refresh or a Save runs past two minutes, where it is in the code is written by itself, every two
  minutes: a hang leaves its place in the file even when the app is force quit.
- What was waiting to be applied is written before each Refresh.
- Kept three days (it was one).

**Checks**: GitHub's check also runs the core suite on Windows and on a Mac (reported; not yet required).

**Looked into, not changed**: Blender's pop-up menu key on the colleague's Windows computer (bound the same way
on every system; nothing in her diagnostics); context lines in Blender are curves, not grease pencil, drawn with
the layer's first symbol only (the backlog has the rest); a hardscape's options slow to draw on Site E (not
reproduced on the copy).

## 0.105.38: QGIS: a Python error after a Forest species was shown
Fen 261223 (QGIS on a Mac, a click on a status badge): "Python error ... RuntimeError: wrapped C/C++ object of type
RidgeList has been deleted" (`panel_qt.keep_place`, from `dock._refresh_ui`).

- **Cause.** A Forest species (as Ridge Points brings a woodland in) has a list of its own in the plant
  library's settings: its mix of species. That list lives inside the settings' form, which is built again each
  time another species is picked. The list went with the old form, but the panel still had it on its roll of
  lists, and the next thing that brought the whole panel up to date (here a badge's button) asked a list that no
  longer existed to fill itself. From then on every such action raised the same error until QGIS was restarted.
- **Fixed.** The list is taken off the roll when its form goes; the panel only ever goes through lists that still
  exist; and a list asked to fill itself after it is gone does nothing. Reproduced first by a test (a Forest
  shown, another species picked, the panel refreshed).

## 0.105.37: a project shared between computers
Fen 261223, with a colleague's .blend, project file and both apps' diagnostics: "it appears many of the paths
stored in the blender are full paths vs relative, including the Ridge file. So when I open the Blend file, Im
seeing this" (This file used H:\Shared drives\...ifc); "do you see any other issues with sharing files between
different people that are on different computers? Paths? Missing data? Everything should be stored in the IFC,
Ridge Files, etc and relative paths should find them"; "I have a clearing thats in the proposed phase, but when Im
viewing existing, I still see it"; "she had a problem where Blender was hanging, I think when she hit refresh".

What an audit of every path Ridge keeps found:
- **The IFC keeps no whole path** from anyone's computer: only paths from its own folder. Checked in the
  colleague's file.
- **But those were written the Windows way** on Windows ("..\GIS\scan.copc.laz"), and a Mac or Linux reads
  that as one file name. The DEM was still found (Ridge searches under the project's folder), but **a point cloud
  or a linked architect's model kept outside the project's folder was not found on a Mac**. Fixed both ways:
  written with forward slashes from now on, and read with either, so files already saved work as they are.
- **A .blend remembered its Ridge project by its whole path only**, and so did a QGIS project. Opened on another
  computer: "This file used H:\Shared drives\…" and nothing opened (in QGIS: "Ridge project not found",
  Locate…). Now each also keeps the path from itself to the IFC, and when the whole path is not there the IFC is
  looked for from the .blend's or QGIS project's own folder: by that path, by its name beside it, then by its last
  folders under the folders above (a shared drive is under a different root on every computer). A .blend saved by
  an older Ridge is found the last two ways. Blender's panel also shows only the file's name, and has a "Find it
  from this Blender file's folder" button when the project is not where it was.
- **Ridge's textures in a .blend made on another computer** (Fen: "the ridge textures should still work
  right?"): the IFC keeps only which texture is used where, and each computer has its own copy of the pictures
  (the office library's Textures folder, or Ridge's own), downloaded on first use. But a .blend kept the ready
  material with its pictures' whole paths on the computer that made it, and Ridge reused that material: pink on
  another computer. Now a texture's material whose pictures are not files here is made again from this
  computer's copy.
- **Not changed, and worth knowing:** the Ridge Points file, the office library and the cache are each
  computer's own settings, not the project's: each person points Ridge at them once. Materials, pictures and
  models of the person's own that a .blend uses from outside Ridge Files are Blender's own paths (File › External
  Data › Make Paths Relative).
- **A clearing of a later phase is not drawn in an earlier one** (its outline, limits, banana, crowns, sun map),
  in both apps. It stays in the list, with a line saying why.
- **A hang leaves a trace:** the diagnostics file now gets "Started: …" before a Refresh, each operation and each
  pass after them begins, so the last such line with nothing after it is where it stopped. The colleague's hang
  was **not reproduced** (see the brief).

## 0.105.36: Dimensions and Leaders
Fen 261223: "Can we do a quick build with a few new features: Under Views, can change the name of "Labels" to spot
elevations, and add two more carrot menus under: Dimensions - can you make CAD style dimensions, so that you can
click a first point and second point (at any angle) and it gives you a dimensions line? Ideally if you click a
point on a ridge object, it would stay snapped to that. Leaders - CAD style text labels with leader lines. On both,
please allow the text size to be changed, and the units to be changed (dimensions). Refer to standard CAD features
and build it out, trust your judgement".

- **Views › Labels is now Spot elevations**, and Views has two more sections after it, each with its own checkbox.
- **Dimensions.** + then click the first point, the second (at any angle), then where the dimension line goes
  (Enter in place of the third click: the usual offset). Drawn as CAD draws one: the dimension line, two extension
  lines with a gap at the points, arrows, ticks or dots at its ends, the distance centred above the line and
  turned with it, always readable. Each dimension's own settings:
  - **Measures**: Aligned (along the line between the points), Horizontal or Vertical.
  - **Offset**: how far the line stands off the points, and on which side.
  - **Units**: Project units, Feet and inches (12'-6 1/2"), Decimal feet, Inches, Metres, Centimetres,
    Millimetres; **Precision**: decimal places, or for Feet and inches the inch, half, quarter, eighth, sixteenth.
  - **Text size**: the text's height on the ground, as CAD's model-space text: the same size on the ground at any
    zoom, in both apps.
  - **Ends**: Arrows, Ticks, Dots. **Text**: empty for the distance; typed text replaces it, and <> in it stands
    for the distance ("<> clear").
- **Snapping.** A point clicked on a vertex of an Area or Alignment, on a plant, or on a corner of a building's
  outline stays on it: the dimension follows the design, and its row says what it is snapped to. If that thing is
  deleted the dimension says so and is not drawn; **Make free** leaves its points where they are. **Place again**
  clicks its points again and keeps its settings.
- **Leaders.** + then click what it points at (it snaps the same way), then where the text goes: an arrow (or a
  dot, or nothing) at the point, a line to a short landing, the text beside it, on whichever side it was put. Its
  text and text size are its own; the whole label goes with its point when the design moves.
- **In QGIS** each is a layer (Dimensions, Leaders) drawn from the design; **in Blender** they are drawn over the
  view, as spot elevations are (nothing added to the .blend); **in the DXF** they go to the office's Dimensions
  layer, which was waiting, and a new Leaders row (L-ANNO-NOTE).
- **A plan switched on with certain buildings in the project** (a colleague's project, QGIS on Windows: "setting
  an array element with a sequence. The requested array has an inhomogeneous shape"): a building part whose faces
  do not all have the same number of corners (a volume made in Blender, a linked model) stopped the plan's cut
  being worked out, in either app. 92 parts of that project were such. Fixed (`plans.triangles_of`).
- Measured in plan. Not in this build: a dimension along the slope, a row of dimensions in a chain or from one
  baseline, angles and radii, text on several lines, dragging one in the view (Place again does that for now).

## 0.105.35: trees stay where they stand under a section's cut; one part of a building taken out
Fen 261223: "is the ability to delete specific structures elements in one of these upcoming builds?"; "for
structures, when you select them all, their origin is still at the 0,0,0 or maybe just for IFC imports"; "add both
of these building features (origin and delete only a part) to the next build. If an IFC is refreshed, that portion
of the IFC should stay deleted"; and, with a colleague's project and QGIS diagnostics: "in QGIS were getting this
strange object on the Plantings layer ... some kind of like weird layered plant, almost looks like all the plant
sizes are overlaid on this crazy concentric plant".

- **Trees written onto one spot (Blender, a fault that changed the project).** In the colleague's file 648 of 693
  scanned trees stood on the project's origin: that was the "concentric plant". Reproduced on a copy: with a
  section cutting the view, a tree the cut trims had the middle of what was left of it taken for where it stands
  (a check from 0.81.0, for a plant whose model had Apply Location), so it counted as moved and Refresh wrote that
  place; 35 of the copy's trees were read as moved the moment the cut went on, nobody having touched them. Where a
  plant stands is now read from its own settings and its own mesh, never from the shape Blender shows, and a plant
  switched off in the viewport (by a cut or the work area) is never read as moved. Not reproduced: the exact path
  that put the colleague's on the origin itself rather than beside where they stood (a tree switched off has no
  shape or place worked out at all; the same reading, closed by the same change).
  - **Putting them back:** bringing the trees in again from Ridge Points puts every scanned tree that stands on one
    spot with another back where the scan has it, and says how many. A tree a person moved alone stays.
- **One part of a building taken out.** In Blender select the part and use the building's **Remove selected from
  building**, or delete its object and Refresh. In a Base it is deleted (a wall with its openings); in an iteration
  it is taken out there and the other states keep it. A **linked model's** file is never changed: the part is left
  out here, by its id in their file, and stays out however often the file is read again (**Put back removed
  parts** draws them again). A light building (from a scan, one mesh) says to Make IFC first.
- **A scanned or linked building's origin is under the building** (Blender), at its foot, where it was the
  world's zero: with its parts selected the gizmo is on it and it turns about its own middle.
- **QGIS on Windows:** "IFC and QGIS project saved 9:05 am" was never said there ("Invalid format string" in the
  diagnostics after every Save): the hour's format was Linux's and the Mac's.

## 0.105.34: each Area and Alignment an object of its own in Blender
Fen 261223: "In a next build can you tackle these... A line that goes back to where it was in a new design state;
The Bezier Alignment that goes straight at Refresh; Settings resetting and pavings coming loose in a new state; Why
your first Save from QGIS didn't write the latitude; Each Area as its own object in Blender (gizmo on each one)."

- **Each Area and each Alignment is an object of its own in Blender**, with its id on it and its origin on its
  own middle: the gizmo sits on each one, each is named by its id and name in the Outliner ("A1 Terrace"), and
  picking one in the list selects its object. Until now all Areas were one object and all Alignments another, a
  curve each, and since a curve in Blender carries no id, Ridge worked out after every edit which curve was which
  Area by comparing them with what it had drawn. That comparing was the one place an Area could stop being
  itself. Now nothing is compared: an object is the Area whose id it carries, however far it is moved or
  reshaped, in any design state.
  - **+** makes a new object; so does drawing with dimensions. Refresh makes it an Area.
  - **Duplicate** (Shift+D) an Area's object: the copy is a new Area; the one Ridge drew is still itself.
  - **Delete** an Area's object: that Area is deleted.
  - A second curve added inside an Area's object in Edit Mode is a new Area, and gets its own object at Refresh.
  - A .blend saved before this version has the old shared objects: they are replaced when the project is drawn.
- **"Settings resetting and pavings coming loose in a new state"**: both came from that comparing (a curve moved
  far was read as a new Area: default settings, a new id, and whatever followed the old one lost it; 0.105.31
  stopped the commonest case). Held now by a test of the whole thing: in a new iteration an Area and an
  Alignment, each with Heights and an Offset of its own and a paving that follows it, are moved further than
  their own size, twice; each keeps its id and settings, each paving still follows, the Base is as it was.
- **"A line that goes back to where it was in a new design state"** and **"the Bezier Alignment that goes straight
  at Refresh"**: **still not reproduced**, on the old structure or the new (moved, curved, Refresh in Edit Mode,
  projected to the terrain, the Base and back, saved and reopened, QGIS saving the same project). If either was an
  edit taken for another line's by the comparing, it is gone with it; that is a guess. The tests of all of those
  are kept. If it happens again on this version, the diagnostics copied right after will show it.
- **"Why your first Save from QGIS didn't write the latitude"**: not reproduced. The way it could have gone: a
  Save that meets the other app's changes on disk combines the two, and where both changed the same thing keeps
  the other's; that morning Blender had the project in Bonsai mode, which writes the site its own way. Closed
  whichever way it went: after every Save, QGIS looks whether the latitude is in the file and writes it again if
  it is not, and says so in the diagnostics.

## 0.105.33: a project whose DEM is not found opens in QGIS
Found 261223, opening a copy of Site E on a computer that does not have its DEM, to look for something else.

- **The project did not open in QGIS at all**: "Unable to allocate 742. GiB for an array with shape (499002,
  399002)". With no DEM to draw the terrain from, QGIS draws it from the terrain's own points: as a picture when
  they lie on a grid, as a mesh when they do not. The points of a TIN are kept to a thousandth of a unit, so every
  one of them lies on a grid a thousandth wide, and that was taken for a grid: two hundred billion cells for half
  a million points. A grid is now one its points fill (no more than four times as many cells as points); anything
  else is drawn as a mesh, as it was meant to be. This is what a colleague meets who opens a project from a shared
  drive before its DEM has been collected into Ridge Files, on any project whose terrain is a TIN (Terrain
  Precision's Quality TIN, the default).
- **The scanned buildings Fen did not see in QGIS** (0.105.29): looked for on that copy. They are in the Buildings
  layer, shown, in every design state, with the building of added objects that 0.105.30 gave an outline. Nothing
  found wrong: they are small and stand some hundreds of feet from where his picture was looking.

## 0.105.32: a project opens in Blender on Windows; the Areas' and Alignments' origin on them; Project to terrain by default
Fen 261223.

- **A project would not open in Blender on Windows** (a colleague's PC, Blender 5.2: "RuntimeError: Incompatible
  format: expected a CDT::VertInd array!"): the edges Ridge hands the triangulation library were numpy's 32-bit
  unsigned integers, which Windows names differently from Mac and Linux (the same size); the library checks the
  name. They are handed over as the type that has one name everywhere, at all four places Ridge does it (the
  surroundings, hardscape, the ground as a solid, TINs). **Not run on Windows**: the diagnosis is from the error
  and the code.
- **"When theres a new install, LibreDWG is needed but theres only a button to copy the mac install command. Can
  you add a second button to copy the windows URL?"**: General's notice has **Copy the Windows download address**
  beside the Mac one.
- **"The center point / origin, ie. where the gadget centers, is way off of where the actual 'area' operation
  is"** (Blender): all Areas are one curve object and all Alignments another, and each object's origin was the
  world's zero, the project's origin. It is the middle of the object's lines, set again whenever they are drawn:
  with one Area the gizmo sits on it, with several in the middle of them. Nothing moves on screen and nothing
  changes in the file.
- **"Id like project to terrain to be the default height setting"**: an Area or Alignment drawn in either app has
  Heights "Project to terrain" (an Area was a level plane, an Alignment kept its drawn heights). One already in a
  file is as it was. An Area drawn in QGIS with an elevation typed is still a plane at it.
- **"Sometimes when I move alignments or area in a new state, they end up reverting back to their original
  locations"; "all their settings ... seem to reset to default"; "in new design states, the hardscapes decouple
  from their alignments/areas"**: the core was checked and keeps all three (an iteration's copy of an Area or
  Alignment has every setting and its id; a paving goes on following through two new iterations with both moved
  and its own setting changed). The settings and the pavings are what 0.105.31's fix answers: a curve moved far
  was a new operation, with default settings and a new id. **The reverting is not found**: a line moved three
  times in an iteration, curved there, the Base shown and the iteration again, saved and opened again, stayed
  where it was put each time. Those are kept as tests.

## 0.105.31: a Blender Bezier drawn as arcs in QGIS; a lower clearing no longer takes a solar clearing's trees
Fen 261223.

- **"When I have a hardscape clearing, and then turn it off, it appears that the trees cleared by the hardscape
  then become invisible to the sun clearing, and therefore arent cleared"** (two pictures: trees standing in the
  sun's path of a roof's clearing, inside the outline of an Over hardscape clearing switched off): a solar
  clearing is worked out against the clearings **above** it in the list only (0.105.17), but an Area clearing
  **below** it still took its trees away first, so they were never the solar clearing's to cut. A clearing lower in
  the list is now left out while a solar one is worked out: a tree in both is the solar clearing's own cut,
  whatever the lower one does. Every solar clearing worked out before is worked out again, once, at the next
  Refresh.

- **"In one iteration, when I moved a structure vertically, the proposed roof clearing area didnt follow, and I
  also cant move it up"**: a clearing changed in an iteration becomes a copy of itself there, and the copy left
  out where it lies (its faces, their plane, its building: missing since 0.105.22). In the iteration it lay on the
  ground again, had no building to follow, and stood in that building's own shade (its "0%"). The copy carries
  everything the clearing is, so it follows the building there too. A copy made by an older version is put right
  by Use selected faces, once.
- **"Somehow while doing design states with terrain operations and hardscapes, the hardscape for the area paving
  got disconnected from the terrain operation"** (Blender; "It follows A1, which isn't in this state"): his log
  shows the Area run after the Alignment where it had run before it: a new operation. A Blender spline carries no
  id, so Ridge tells which curve is which Area by comparing them with what it drew, and one moved or reshaped
  further than one and a half times its size was taken for a new Area and the old one for deleted: a new id, and
  the paving that followed A1 lost it. With as many curves as before (none added, none deleted) each is now the
  Area or Alignment it was, however far it was moved. A paving already cut loose is joined again by choosing the
  Area under its Follows.
- **"Under hardscape, where do I select an assembly for the hardscape?"** (Blender): the Assembly pulldown, the
  first row of a hardscape's settings with its pencil to Lib › Assemblies, was drawn in QGIS and left out in
  Blender without a word: its choices are the project's own assemblies, so it had neither a property made when
  Ridge loads nor a menu written for it. Any choice like that is now a pulldown of its choices as they are (the
  same gap hid an Alignment's Vehicle in 0.105.29).
- **"When terrain operations are toggled off, the alignment is still visible. Shouldnt be"** (Blender): its curve
  was hidden; the thick line Ridge draws over the view for an Alignment, its dotted graded line and its id were not
  (they looked at the eye, not at the section's switch). All three go with the switch.
- **"Can the phases and design states carrot menus also both be closed by default when you open the general
  panel?"**: closed at first in both apps (they were open). Each app still remembers how you leave them.
- **"Re the bezier in Blender, how would this be handled in QGIS, as I know QGIS doesnt have bezier? Can it be made
  into arcs which QGIS does handle?"**: a Bezier Area or Alignment from Blender was drawn in QGIS straight between
  its points, so the map showed a line that was not where the ground is graded. It is drawn as **a few arcs within
  an inch of the curve** (each stretch between two of its points as one to sixteen arcs, most often two to four;
  never hundreds of points). **Left alone in QGIS it stays Blender's own Bezier**, to the digit: through a Save,
  and through an edit of another part of the same line. **A stretch reshaped in QGIS becomes the arcs drawn**, and
  in Blender a Bezier that follows them: that stretch then has more points in Blender (the arcs' ends), since arcs
  are all QGIS can hand back.
- **"Bezier curves are not working for alignments in Blender. I can edit a curve alignment with Bezier, but when
  it refreshes, it fully resets the curve to straight again"**: **not found.** Tried seven ways, each of which
  kept the curve and its handles: a line made a Bezier and a handle pulled; Refresh pressed in Edit Mode; five
  vertices with corners; heights projected to the terrain; the Bezier saved while QGIS has the same project open
  and saves it too, in both orders; a line first drawn in QGIS, then made a Bezier, with QGIS refreshing, saving
  and reloading. All seven are kept as tests. The file Fen sent holds the Alignment with four points and no
  handles, so the curve never reached the file; how is not known.

## 0.105.30: what Fen found testing 0.105.29; new keys; the pop-up menu; Built in; a clearing follows its building
Fen 261223, testing 0.105.29 on his Mac.

**Found broken**

- **"When I have a template open and then open a Ridge file into it, it makes a totally new blender file"; "I
  imported the ridge points buildings, but nothing comes into the layer or the viewport"**: one cause. The panel's
  **Open** went through Bonsai whenever Bonsai was installed, against "Ridge always standalone" (0.55). In Bonsai
  mode Ridge draws no building (Bonsai's are the buildings), and Bonsai draws only what was in the file when it
  loaded it; and a second project opened there starts a new Blender file. Open is now Ridge's own, into the Blender
  file that is open. Bonsai mode is only what "Open in Bonsai" and "Use Bonsai project" ask for.
- **A Python error in Planting** whenever the picked row had a setting of its own: Blender 5.3 renamed an icon
  (`SEQUENCE_COLOR_04`, the green mark beside such a setting). The same test that now names every icon Ridge
  writes out found a second one 5.3 does not have (`MOD_BOUNDARY`, in Plans' and Work Areas' menus).
- **"I just added a clearing and hit refresh a few times, and it keeps saying 'not worked out yet'"**: Refresh had
  tried each time; why it could not (the file had no latitude) was only in the log. A solar clearing that can't be
  worked out says why in its own lines, and Refresh's sentence says so too.
- **"The project was made fresh in QGIS, why wasnt it assigned then?"; "is there any way to force QGIS to write it
  immediately?"**: the latitude and longitude were worked out by QGIS and written only at a later Save there. A new
  project is given them when it is made; QGIS writes them into a file that has none as soon as it is opened (it is
  then a change to save); and every Save leaves a line in the diagnostics (the file, written or merged, whether it
  has its latitude), which nothing did.
- **"I see vehicles in the Lib, but under an alignment, no vehicles show up as options"** (Blender): the dropdown
  was made once, when Ridge loaded, with "None" alone. It is a menu of Lib's vehicles.
- **"The new building I added ... arent showing in QGIS"**: a concept volume (a mesh added to a building made
  here) has no wall, and a building's outline was taken from its walls. Its outline is what its parts cover; and its
  line says "1 object added to it (a volume: no walls or roof of its own)", not "0 walls, 0 roof faces, 0 windows,
  0 doors".
- **"The limits previews for clearing are very strange for tree, and arent showing for points"**: the trees' limit
  was a ring round each tree standing apart (0.105.25's answer to the corridors of 0.105.16). Fen: "I imagine it as
  a kind of outward boundary, like every last point where the banana hits a tree ... connected like connect the
  dots": it is one line, straight from one outermost tree to the next and round the clearing, a crown's width
  outside them. His project had no point cloud, so there was no limit in one to draw: the clearing's lines now say
  so.

**Asked for**

- **"Alt X for Refresh, Alt 3 for pop up menu, and Alt ~ for the info menu ... noted around the doc in the help etc
  and changable in the settings"**: the three keys (they were Ctrl+Shift+E, Ctrl+Shift+R and Ctrl+Shift+T), in the
  hover texts and Help › Shortcuts. Changed in Blender in the add-on's preferences (all three are drawn there) or
  Preferences › Keymap; in QGIS in Settings › Keyboard Shortcuts (each is an action registered with QGIS). Sections
  by the mouse has no key of its own any more (it was Ctrl+Alt+R); it is still in the Ridge menu's Help.
- **"I kinda like the way it does it in QGIS ... just a clean menu and you get the sub menu. Can you do this in
  Blender?"**: the pop-up menu in Blender is a plain menu, each tab with its sections beside it, in the tabs'
  order. The pie is gone.
- **"Once you click the second tier, ideally this would just show that second tier menu as the only carrot open in
  the NPanel, no need for a pop up"; "same thing with the search bar"**: a section picked from the menu or the
  search is shown alone, open, under the tabs; All sections, or a tab, shows the rest again. No floating panel.
  (QGIS already opened the section in its panel and closed the others.) The search's results are left-aligned in
  Blender.
- **"For info mode, Id always like to see all the options"**: Click for options shows every setting of what was
  clicked (it showed a short form: a plant's Status alone), in a box wide enough for their labels.
- **"For buildings, there needs to be a phase created pulldown. Right now a building created in proposed phase,
  shows up in existing too"**: **Built in**, above Demolished in. A building made or linked here is built in the
  phase shown; one from a scan stands from the start. Before its phase it is not there: not drawn, no shade, no
  outline in QGIS, nothing of it in the wind or the snow. Demolished in can't be set before Built in, nor the other
  way round. Buildings already in a file stand from the start until set.
- **"When I move a building that a clearing was added to its face, the clearing doesnt move with the building. Can
  this be parametric ... Stays stuck to those faces, even if they move or are changed in shape?"**: a clearing taken
  from faces keeps the faces' corners and the building's points. At Refresh each corner goes where its point is
  now: moved, turned, resized or reshaped point by point, the clearing goes with it and is worked out again. With
  other points than when it was taken (faces added or removed) it moves as far as the building's middle and says
  "Use selected faces again". One taken before this version says the same once.
- **"Where do I set them in Lib? ... I dont see where"; "an option to select a specific file path to it? Maybe a
  pulldown in the Lib asking if its in the office folder or custom"**: Lib › Plants › Office plant library has
  **Plan symbols from** (the office library's folder, or a file I choose) and says what it found: the file and how
  many symbols, or where it looked. The file chosen is kept on each computer, not in the project.

Not in this build: Bezier Alignments (one that goes straight at Refresh, not reproduced; a Blender Bezier drawn as
arcs in QGIS): the next.

## 0.105.29: vehicles: Lib › Vehicles, a Vehicle on each Alignment shown with the rail preview, turnarounds
Fen 261222.

- **"A normal car or personal truck, and then a fire truck ... find the codes ... where do you propose to put
  this vehicle"**: **Lib › Vehicles**. Two come with Ridge, and their lengths can be changed and more added: a
  **passenger car** (AASHTO's design vehicle P: 19 ft long, 7 ft wide, 11 ft wheelbase, 14.4 ft inside radius) and
  a **fire apparatus** (as the International Fire Code's Appendix D and NFPA 1 ask of an access road: 28 ft inside
  and 48 ft outside radius, 8.5 ft wide, 40 ft long). The fire official's own numbers come first: type them in.
- **A Vehicle on each Alignment** (its options): with the rail preview on, the ground the vehicle's body covers,
  driven along the line, is drawn (teal), and where that is off the Alignment's travelled way is drawn too
  (magenta). Its options say what was found: how far it leaves the way and near which station, which turns are
  tighter than it can steer and the radius it needs, and for the fire apparatus that a dead end over 150 ft needs
  a turnaround. Nothing is graded from it, and setting it regrades nothing.
- **Add a turnaround** (an Alignment with a vehicle): a hammerhead (120 ft), a Y (60 ft arms) or a cul-de-sac
  (96 ft across), as Appendix D draws them, at the end of the line: a hardscape Area of its own, to move and
  reshape.
- Parking is not in this build.

## 0.105.28: QGIS Rasters draped on the ground; Over hardscape clearings (experimental)
Fen 261222.

- **"Raster context ... draped on the terrain? ... say in Context theres another carrot menu after QGIS called QGIS
  Rasters"**: **Context › QGIS Rasters**. In QGIS it lists the raster layers of the QGIS project (an aerial photo,
  a survey sheet, a web map); tick one and Ridge keeps a picture of it, as it is styled there, in Ridge Files ›
  Rasters (up to 4,096 pixels on its longer side, over the part of the site it covers). **Update pictures** makes
  them again after the layer's style changed. In Blender each is draped on the terrain, with an eye and a bin in
  Context. The raster itself is never copied and never read by Ridge. QGIS shows the layer as it always did.
- **Over hardscape clearings** (experimental; Fen: "one clearing following the hardscape with a buffer (5 ft
  default), a list with a checkbox and buffer per piece; for Solar each piece gets its own sun and banana"):
  Clearing's **+ › Over hardscape (experimental)** makes a clearing for each hardscape of the design state that
  has none yet, its outline the hardscape's and 5 ft more. Each is a row of the Clearings list: its checkbox
  switches it, its **Buffer** is in its options, and it follows its hardscape at every Refresh (moved, widened,
  reshaped). Made Solar, each has its own sun, banana and limit. Built as one clearing a piece, not one clearing
  with a list inside it: the limits are drawn piece by piece, not merged.
- Found on the way: what the clearings clear, held until Refresh, could be read by another project opened later
  in the same session (after a project was closed with a change still waiting): its clearings then cleared
  nothing until a Refresh. Fixed.

## 0.105.27: the rest of the design-state list; a scanned tree's own crown for its shade; a species' Office symbol
Fen 261222.

- **"Everything in the Lib panel is independent of design states, everything else is by design state"** (the
  audit begun in 0.105.24, finished): changed in an iteration, these are now that iteration's alone, where they
  changed every state: **one plant's own size and dates, its species and Never cut** (the plant becomes a copy of
  itself there, the original as it was everywhere else); **a Planting Area's land cover** (and a copy of an area
  made by any change in an iteration lost its land cover: it takes it along now); **an object's Follow ground**.
  Found on the way: a plant added in an iteration and then moved to another species showed in every state from
  then on. Two things stay the same in every state and the Manual's table says so: **an object's Kind** (it is
  what the object is in the file) and **a linked architect's building's place** (a linked file, as a linked
  drawing is).
- **"Im just seeing this 'see trees as the sun sees them' feature ... convex hull might be better to get a good
  wrap of the canopy"**: a tree brought in from Ridge Points now keeps **its own crown**, taken from its points in
  the point cloud, and a solar clearing shades by it when the cloud is off, where it used a rounded crown from its
  height and width. Kept at bring-in, and once for trees already in a project (the first time a solar clearing is
  worked out in a session; the cloud is read once, on or off). On Site E's copy: 2,661 of 2,697 trees, 2 s, 1.6 MB
  in the file. A tree with too few points in the cloud keeps its rounded crown.
- **A species' Office symbol** (Lib › Plants, when the office library holds the style database): its kind's
  default, one of the office's symbols, or none (Ridge's own plan symbol). QGIS draws with it from the next
  Refresh.

## 0.105.26: the draw order; the office's plan symbols and a canopy outline in QGIS; a new project's DEM kept
Fen 261222.

- **"Maybe under general there could be a draw order list for major elements where the order matters. Like for
  example, terrain would be at the bottom, then hardscape, then contours lines, then plants and objects over the
  contours and buildings would be at the top with nothing over them. Right now contours come through buildings and
  its very confusing"**: **General › Interface › Draw order**, in both apps: Terrain, Hardscape, Contours,
  Planting, Objects, Structures from the bottom up, each moved with its arrows; kept in the project. QGIS puts its
  layers in that order. In Blender, where what is nearer is in front anyway, it decides the lines that lie on the
  ground: a contour is not drawn inside a building that is over it (move Contours above Structures and it is
  again). Context layers ticked "Always show above" (0.105.23) stay over everything, as the exceptions.
- **"Our firm has a styles database, and in the attached there are a lot of great parametric tree styles. Ideally
  in QGIS, Id love for the way trees and plants are made visibile to use these ... these should be able to be
  scaled so their diameter is set by the correct diameter of the tree"**: with the office's style database (a .db,
  as QGIS's Style Manager saves it) in the office library's folder, or its Styles folder, QGIS draws each tree and
  shrub with the office's symbol for its kind (Deciduous-07, Evergreen-03, Shrub-02), as wide as its crown on the
  timeline's date, Ridge's status mark (a plus, a circle, an x) over it. Kinds with no default (forbs, grasses) and
  projects with no database are drawn as before. The database is the office's and is not in Ridge.
- **"In the 2D representation in QGIS could there be a canopy outline. That would basically 'dissolve' all the
  trees and just show an outline where there are clearings?"**: **Canopy outline**, a checkbox in Planting (QGIS):
  the trees' crowns as one shape in a layer of its own, the gaps and clearings open in it; the trees' own outlines
  are not drawn while it is on (their marks at the trunks are; shrubs and smaller plants keep theirs).
- **"You'll be saving the dem used in the Ridge Files folder from now on right?"**: a new project's DEM is copied
  into Ridge Files › Sources before its first save (0.105.24 did it at the next Save).

## 0.105.25: Replace DEM; a switched-off point cloud not read; panels in Ridge's order; picking both ways
Fen 261222, testing 0.105.23.

- **"Can we refresh with a new DEM, like what Im trying to do now? Seems like this is something we need to
  resolve"** (Ridge Points run again made the ground as a new file on another grid, which Locate DEM rightly
  refused): **Replace DEM…** in Advanced (Terrain), in both apps. Ridge compares the file with the project's ground
  as it is (what it covers; how far its heights are, on average and at the most) and says so; on a yes, the starting
  terrain is rebuilt from it and every phase regraded, plants and objects put on the new ground. One that does not
  cover the site is refused and nothing changes. The design is not changed.
- **"With these refreshes the point cloud has been off, Ive been using the plants. So is it for some reason
  refreshing the point cloud when its off?"**: it was. A solar clearing read every cloud for its shade and worked
  its limit in the clouds out again at every change (the ground under 1.5 million points, twice). A cloud that is
  switched off (its eye, or Point Clouds itself) is not read; its limit is worked out at the first Refresh with a
  cloud on. On Site E's copy with its cloud, the clearings' part of a Refresh after a clearing change: 15 s
  before; about 10 s with the cloud on (the ground under its points looked up once); 1.4 s with Point Clouds off.
- **"Context used to be at the top of the Views tab right? Now its showing randomly down"**: Blender keeps each
  panel's place in the .blend as it was when the file was saved, whatever Ridge's order. Every panel is now
  registered under a name that carries Ridge's order, so a file from any earlier version shows this one's. (Which
  carets were open starts again when the order changes, and only then.)
- **"Thats how Id like all lists to work. IN blender select the geometry ... Right now plants dont seem to be working
  that way"**: a single plant's row selects that plant. **"It should go the other way too. Selecting a plant in the
  viewport in blender should open up the plants tab and go to the item in the list"**: a plant, a building, a
  hardscape, a clearing, an object, a point cloud or a context layer picked in the view picks its row and shows its
  tab. (QGIS already makes the layer current without selecting on the map; plants there are selected on purpose:
  their Status is set for the ones selected.)
- **"The preview outline seems to be tunneling tree to tree"**: the trees' limit of clearing has no corridors: the
  clearing and each cut tree's crown, joined only where they are near; a tree standing apart has a ring of its own.
- **The Planting panel with a Forest picked** ("Slow: working out the panel's options ... took 1.7 s", at every
  redraw, 2,697 trees): plants that are alike are worked out once. 3.1 s to 0.17 s on Site E's copy.
- **Two of the three QGIS tests that failed since 0.105.19** pass: a layer's "will be deleted" hookup was called
  without its argument in QGIS 4 (it is not hooked any more); a test compared the elevation colours with the whole
  raster's range, not the site's own. The third (text added to a closed section drawn over its title) still fails
  in QGIS 4: a first fix hid a form that should stay live, and was taken back.
- **"It follows L1, which isn't in this state"**, in the log at every redraw: said once, on the paving's own row and
  at the top of its settings, with what to do.

## 0.105.24: Design states kept to; the DEM kept with the project; updates said in Ridge
Fen 261222.

- **"Can you do an audit of the system ... that checks if any systems are not respond to the design states, and make
  sure to fix?"**, then **"Everything in the Lib panel is independent of design states, everything else is by design
  state"** (what describes the site, and the tools for looking at it, stay the project's: "keep the state
  independent"). Made to follow the state in this build:
  - a building made in an iteration is of it only; one removed in an iteration is removed there only;
  - a whole building moved or turned in an iteration moves there only;
  - plans, snow, wind, the DXF export, the solar shade, habitat and soil carbon read the buildings and their parts
    as the state shown has them (they read Base's);
  - solar clearings and snow read the trees as the state has them (a tree added, moved or removed in an iteration
    was read as Base has it);
  - ponds: level, outlet, outline, made and removed, by state.
  Still the same in every state, to be done next: one plant's species and own size, an object's Kind and Follow
  ground, a Planting Area's land cover, a hardscape's texture, a linked building's place, a building's eye, snow
  pile areas, wind results.
- **"Some kind of list of these ... a table in the Manual"**: Help › Manual has "Design states: what follows them",
  a line a section.
- **"My file keeps saying refresh is needed, but when I refresh is says nothing needs refreshed"**: with the DEM
  away, a phase with no terrain operation was rightly left alone but never noted as dealt with. It is.
- **"Since the DEM is so central, should a copy be stored in the Ridge Files folder?" ... "Agree to make that
  default"**: at a Save the DEM is copied once into Ridge Files › Sources beside the IFC and the project pointed
  at the copy (the original stays; one over 2 GB is left and said; point clouds are not copied). The DEM's line
  says the folder it is expected in; the file picker names the file.
- **"When I try to add the new dem, I get these errors and it still wont refresh"** (0.105.23 on a Mac: the
  choice to use a file whose content differs was a popup that went when the mouse moved, under a red error): no
  error and no popup. The file chosen is kept, the DEM's line says so, and Advanced (Terrain) has a button, **Use
  *its name* anyway**, until it is pressed or another file is chosen.
- **"Under terrain advanced, what is the 'contour interval' setting? Arent those set up top at the major and minor
  inputs"**: it was Minor contours' own number a second time. Not drawn under Advanced any more.
- **"Is there a way that the plugin itself in both apps can check if there's an update"**, **"roll that release
  updates right in Ridge into the next build"**: once a day, in the background, Ridge reads RDG's plugin
  repository's public listing; a newer version is said under the top bar with **Update…** (Blender: its extensions
  updater; QGIS: its plugin manager on Upgradeable). Advanced › Check for updates switches it off. Nothing about
  the person, the computer or the project is sent.

## 0.105.23: The banana a clean skin; clearing switched as a whole; planting and context fixes; a DEM said plainly
Fen 261222, testing 0.105.22 on Site E.

**Clearing**
- **"It should have the boundary on the ground, and the arc of the banana at the outside, and loft between the two
  boundaries ... Right now the geometry is oddly formed and crossing itself. And still has those weird fins"**: the
  banana is a tight skin round its dome (the sun's path, the reach out from the clearing's middle; the arcs and hour
  lines lie on it) and the clearing's own outline on the ground. It cannot cross itself or stand fins. It is a picture:
  an outline with a notch is wrapped as though it had none; what is cut is still worked out ray by ray from the
  outline itself.
- **"Get rid of those two info items at the bottom"**: the "Wanted: ..." and "Add: + draws ..." lines are gone.
- **Label size** is a percentage (100: the size of other labels; 25 to 1000), never refused (100 typed was refused and
  the field went back at Refresh). The banana's labels are the size of the operations' names at least, and no
  smaller for zooming out (they were a few pixels).
- **"The 'trees limit' toggles have no actual information"**: one row, **Limits: ☑ Trees ☑ Point cloud**.
- **The hours-of-sun map** lies on the ground (each square was level at its middle's height: on a slope half of each
  was under the ground, in stripes). Its settings are under their own caret, **Hours of sun map**, with what each
  color means and, once a map is made, the least, average and most hours and the share with the hours wanted.
- **"Refreshing when the tree clearing is on seems to take a very long time"**: on Site E's copy (no point cloud here)
  a Refresh after a clearing change went from 12.3 s to about 7 s: the ground under the sun's path is worked out from
  the outline's corners (it was 432 joins of outlines), and the sun's bands are made once. The Refresh's timings have
  a line of their own, "Working out the clearings". The rest of the 35 s seen is not measured here (see the brief).
- **"The main check box next to its panel carrot should shut off or start up the entire process below it"**: the
  Clearing section's checkbox switches all clearing off or on in this design state, at the next Refresh (the trees
  back, the point clouds whole); each clearing keeps its own switch and settings.
- **+ › From selected faces** (Blender): a solar clearing on a roof's selected faces in one step.

**Planting**
- **"When I select an individual tree in the forest, it doesnt go to the same tree in the Planting list"**: it does.
- **Type** (Forest, or Its own species) above Species and Status on one tree; out of a Forest it keeps the species the
  Forest drew it as. A tree's **Species** pulldown is drawn in Blender (it had no control there).
- **"Im still getting that same error when I try to add a species to the forest list"**: with no species left to add,
  the mix's + makes one. A mix row's **Share (%)** is drawn in Blender (it had no control either).
- **"The name and type should be at the top of the options, outside the visualize carrot menu"**: they are, in both
  apps.
- **"That name is fixed, when I change it in the settings below it doesnt change ... there should just be a default
  that can be changed"**: a species whose botanical name was only one Ridge gave it ("Unknown tree") shows its own
  Name, in files renamed before too; **Trees come in as** (Ridge Points) is any species of the project, by default a
  Forest made for them, renamed freely.
- **Plants show › By distance**: its caret is in the inputs' column.

**Context**
- **"When I try to make the property boundary a specific style in Blender it comes out really odd"**: a line drawn
  wide is a flat ribbon, and along a slope its uphill half was under the ground. It is set on the highest ground
  across its width.
- **Always show above** (off at first): the layer drawn over everything, the trees too. **Resample length**, under
  Dashes: how often its lines get a point on the ground (2 ft, as every line has had; see the brief on the 5 ft asked).
- **Beneath the design** is drawn in Blender (it had no control there since 0.45).

**The DEM**
- **"The source DEM was not found (or has changed) ... nothing should have happened to the DEM. And its not clear
  where I reconnect it"**: said in words, and which of the two it is: not on this computer, or there with content
  other than what the project was built from. **Locate DEM…** is always in Geo › Terrain › Advanced (Terrain), and
  offered with the message itself in Blender; **Use this DEM anyway** takes a file whose content differs, its grid
  compared with the project's where it can be read.
- **"Deleted the old ridge points file, and reran it. So there is a new ground DEM in there that should be the
  same. But when I try it I get this error"**: Locate DEM… pointed at a file whose content differs (another name
  too) asks whether to use it anyway, instead of only refusing.

**Buildings**
- **"I made a cube, and then added it to a 'structure' ... When I select it theres no outline or gadgets ... when I
  hit refresh, it totally reset the buildings location and scale, undid all the work I did"**: a part of a building
  made here has its origin under its own middle, at its foot (it was the world's zero, far from it), so its gizmo is
  on it; moved, turned, scaled or reshaped point by point, it is written to the IFC as it was left at the next
  Refresh. Ridge had only ever read a whole building's move, never a part's shape.
- **"In that new iteration, move that cube. When I then switch back to base, the cube stays where it was in the
  iteration"**: a part made or reshaped in an iteration changes there only; Base keeps it as it was.
- **"There appear to be two sets of the same building in Blender"**: the lower set was Bonsai's own drawing of the
  same file. Where Ridge opens on its own a file Bonsai has loaded, Bonsai's IfcProject collection is switched off in
  the Outliner (nothing removed).
- A building picked in Structures that can't be selected says why.

**The panel**
- **"See where Ridge is titled at the absolute top? Could you add the version number after that"**: "Ridge 0.105.23",
  in both apps.
- **General: Advanced last.** Blender keeps each panel's place in the .blend as it was when saved; Exports, Import
  and Advanced are under new names, so they are placed afresh in Ridge's order.

Not in this build: Over hardscape (a clearing that follows the hardscape with a buffer), moved to 0.105.24.

## 0.105.22: A clearing on a roof's faces or floating; Planting's Opacity
Fen 261222, asked for while 0.105.20 and 0.105.21 were being tested and built.

- **"Could we have an option to offset the clearing above the ground? For like say roof solar panels ... an optional
  pulldown to either shrinkwrap the mesh to the ground, or have it be free floating ... Shrinkwrap by default"**, and
  **"if it were possible to actually select the individual Blender face of a building and use that as the clearing,
  or one or more faces"**: a solar clearing's **Placed**: Draped on the ground (as before, the default), Free floating
  (level, at its Elevation), From selected faces (Blender: select one or more faces of a roof, in Edit Mode or marked
  selected, then **Use selected faces**). Its outline is what the faces cover seen from above, its plane fitted to
  their corners (a roof's slope; faces of several slopes, their average). The sun's path starts on that plane; the
  points that want the sun sit on it; the building the faces belong to is not counted as their shade; a tree standing
  under a roof is not cut for standing there. Its outline and banana are drawn on the plane; QGIS draws it flat and
  says the faces are Blender's. A change asks for Refresh, as any solar setting.
- **"A universal opacity setting ... at the top of the plantings panel ... changing it to say 50% would make all the
  plants show 50% transparent"**: Opacity, 0 to 100 %, at the top of Planting, for every plant, the Planting Areas'
  too. QGIS: the plant layers' own opacity, kept with the QGIS project. Blender: one shared node in each plant
  material (Material Preview and renders) and the materials' and plants' viewport color (Solid view); plants drawn
  again keep it. Display only: nothing is written to the IFC.

**Not tested**: a building's real roof from Ridge Points in a window (a made-up roof of two faces in the tests); the
opacity with Botaniq's models (a plain material in the tests); a Mac.

## 0.105.21: The banana without fins and instant; forests' mixes shown; species added and moved; limits switched
Fen 261222, testing 0.105.20 on Site E in Blender and QGIS, with pictures, the diagnostics and the file.

- **"Can you just triple check ... make sure those sun paths are accurate, and theyre only cutting what they
  absolutely need to?"**: checked on Site E, every ray followed one by one from points all over the clearing on the
  real ground (not the plane fitted to it): of the 147 trees cut, 139 have a ray of the hours wanted passing more than
  4 ft through the crown and 8 stand in the clearing; none is cut for a touch, none in the way is missed. What decides
  how many is what is asked: May to November, 8 h a day: 147 cut; to October 80; to September 47; 6 h to November 72.
  November's low sun at 8 h is what reaches far to the south. Nothing changed in how trees are chosen.
- **"These fins that come up the side, I assume because of the shape of the clearing"**: where the clearing's corner
  farthest out changed to one that is not its neighbour, a side or a rim of the banana was one panel straight across
  the clearing, standing inside the shape (8 of 104 on Site E). They go round the clearing's edge corner by corner now;
  a test holds that no edge of the shape goes straight across. At a corner of the sun's path the far end keeps a flat
  face, the outline moved out along that ray.
- **"The solar banana and its mesh should be very simple computationally and should be very responsive in real time
  ... and isn't automatically doing the cutting prior to refresh"** (asked which: "1"): a change to a solar clearing
  draws its outline and banana at once (on Site E, 0.15 to 0.18 s in Blender, from 4 to 5 s); its trees, their list
  and its limits are worked out at Refresh, its lines saying so until then (0.105.16 worked them out at every change).
- **"Checkboxes to toggle each one of these on and off individually ... just above the solar banana checkbox"**:
  Trees' limit and Point cloud's limit, side by side, both apps; on to start.
- **"I get this error that says all species are already in the mix, but the mix list is empty"**: the mix was not
  empty (Site E's forest: Maple, 100%); its list was filled only when the mix changed, not when a forest was picked,
  and a Forests heading stood for no species. The mix follows the forest picked in Lib › Plants and in Bio › Planting
  (a heading with one forest stands for it); a row of it gives its share ("no setting below to select its percentage").
- **"Under the plants list, there is no plus sign to add a species"**: + in Lib › Plants adds a species with no plants,
  of the picked row's type ("New tree"), opened for its look; it can then go into a Forest's mix.
- **"Under the forest pulldown, there's no need for the model inputs"**: a Forest has none in Plant Visualization; its
  plants are drawn as its mix's species, each with its own look.
- **"There should be a pulldown for 'type' above the status, so they can be switched there"**: Species, above Status,
  on a species' row and a plant's, every species offered with its type ("Maple (Tree)"); on a species' row it moves
  the plants picked on the map or in the view, else all of them shown. "Mixed" status means its plants differ.
- **"ValueError: ..."** shown for something Ridge says on purpose: its words alone now, in both apps (`log.said`);
  QGIS showed them as errors with a traceback (Crop's "Crop into a new file" too). A fault in the code keeps its kind.

**Seen**: (the build's report). **Not tested**: Site E itself in a real window (its file, without its DEM, in Blender
without a window); a Mac.

## 0.105.20: The solar banana worked out clean, colored by month, cut by sections; Advanced (Clearing)
Fen 261222, testing 0.105.19 on Site E in Blender, with pictures.

- **"It looks like the mesh for the banana could be cleaned up, right now it looks blocky, ideally it should be
  cleanly fit between the wireframe of the actual data. Dont want any residue"**: the shape was sampled on a grid
  over the ground (each square from the lowest to the highest ray over it), so its top stepped. It is now worked out
  (`SunPath.surface`): the path is every ray from the clearing within the reach, so its outside is a far face (over
  each of the sun's directions, the outline's corner farthest along it plus the reach), its sides (the rays from the
  corner farthest out to each side) and the rims between. Every point of it is an outline corner on the ground or
  the reach from one along a ray; nothing is on a grid. On a made-up clearing (May to November, 8 h, 750 ft): 1,400
  triangles in 0.01 s, where 0.105.19 made 6,364 in 0.17 s.
- **"The mesh shows the full clearings areas worth, but the linework for the banana only shows from the middle. Could
  we have the linework and the mesh be the same, but in terms of the lines that go up, keep them simplified"**: the
  arcs and the hour lines are points of the shape's far face; six lines go up (the far face's four corners and each
  end month's noon), each from an outline corner on the ground, up the shape's side and along its rim to the arc's
  own point, so every line meets another; and the far face's morning and evening edges. 8 lines where there were
  21 from the middle. QGIS's flat banana is drawn from the same far face.
- **"Could you make the color of the mesh gradiate from Yellow for the summer solstice to blue for the winter
  solstice ... maybe just month by month"**: each month's part of the shape, and its line in QGIS, in its month's
  color: June the summer color, December the winter's, the others between by how high their sun is (south of the
  equator the other way round).
- **"Lets put an 'advanced tab' under clearing where these colors and the label sizes can be changed. Also put the
  banana reach there too"**, and **"Can you have an input that makes the labels bigger?"**: Advanced (Clearing), in
  both apps: Banana reach, Summer color, Winter color, Label size (0.5 to 4 times the other labels). The colors and
  the size are display only: changing them works nothing out again.
- **"Let make the solar banana reach 750 feet by default"**: Banana reach not set is 750 ft (it was worked out, 150 to
  600 ft). A clearing worked out before chooses its trees again at its next Refresh (`RULE` 3).
- **"In sections, work areas, etc coudl the banana mesh be cut too? Right now the lines do"**: sections, plans and
  work areas cut the shape (Blender), as an open surface, its months' colors kept, no outline drawn round the cut.
- **QGIS's flat banana never showed its months and hours** (since 0.105.15): its labels were placed round a point,
  which on a line layer draws none. Seen by drawing it with QGIS 4.2's own renderer on the made-up site; they are
  along the lines now, at the clearing's Label size.
- **The outline is drawn by its hull.** A clearing's outline with a notch is drawn as though it had none: what is
  cut is still every ray from the outline itself, so in a notch the shape drawn is a little larger than what cuts.
- With no hours of sun asked (0), nothing is cut and no banana is drawn (it drew every hour the sun was up).
- **Ridge in RDG's plugin repository** (Fen's pull request #19, `docs/briefs/2026-12-22-fenjoh-plugin-repository.md`):
  Ridge for QGIS is no longer marked experimental and shows its own logo in QGIS's plugin list; the README says how
  to install a release from `RDG-coop/RDG-Plugins`; `docs/MAINTAINING.md` step 10 says what a release must be for it
  (both zips, names unchanged; a new version inside; no draft, and no pre-release without Fen).
- **GitHub's first check on the new home** found an old fault in 0.105.19, mended there before it was merged: a
  project's remembered property sets outlived its file (`pset_cache`; 0.105.19's section).

**Seen**: the made-up site with a solar clearing (May to November, 8 h) in a real Blender 5.3 window on Linux, in
Solid view and Material Preview (the far face, sides and rims, the lines on it, the months' colors, a section through
it), and drawn by QGIS 4.2's own renderer (the month lines in their colors, the labels at size 2). **Not tested**: a
real QGIS window (a new QGIS profile here stops at its first-start screen); Site E itself; a Mac; Windows' own
QGIS and Blender. Three QGIS tests fail on QGIS 4.2 here and on 0.105.19 alike (`docs/STATUS.md`).

## 0.105.19: A solar clearing cuts what its banana shows, from every edge, as far as you set
Fen 261222, testing 0.105.18 on Site E, with pictures.

- **"The space between the second and third rails is still not being cleared ... please check to make sure the
  clearing is working properly, it still seems off"; "trees that land in [the banana] should be cut"**. It was off,
  four ways, each measured on his file (October to November, 8 h):
  - a clearing worked out by an older Ridge kept its old trees after the update: nothing it asked had changed, so
    Refresh left it (15 trees). The rule the trees are chosen by is now part of what it asks (`RULE`);
  - the trees were looked for in the cubes the hours of sun are worked out with, where each cube is one tree's only:
    in a wood, crowns overlap, and 38 of the 71 trees in the way within 300 ft were missed;
  - trees off the property were never cut (261217), and nothing but the list said so. Now they are cut like any
    other; **Keep trees off the property** leaves them, and the clearing's lines say how many there are;
  - it looked no farther than 300 ft, where the low sun of November passes an 85 ft tree at 500.
  One path of the sun (`solarclearing.SunPath`) is now what is drawn, what cuts and what clears a point cloud: 137
  trees on his file, 86 of them off the property, in 3 s. Checked ray by ray another way: all 130 crowns a ray passes
  through are cut, and 6 more that are only touched (and one that stands in the clearing).
- **"The yellow volume should include all the edges of the clearing area ... right now its only from the middle or a
  few"**: the banana's shape comes down on every side of the outline, on the clearing's own slope, closed; its lines
  (an arc a month, a line an hour) are its middle's, so they all meet.
- **"Expose the setting for how far the banana goes right in its settings"**: Banana reach, under Show solar banana:
  what it draws, cuts and clears. Not set, it is worked out: far enough to pass over a 200 ft tree at the lowest sun
  wanted (150 to 600 ft; 600 on Site E).
- **"Make the rails grease pencils and put their settings under the interface line settings ... by default about 5x
  as big line weight"**: the clearing's outline and its two limits were Grease Pencil strokes already, dotted and too
  thin to tell; now solid, five times the weight, seen through the trees, each a row of Interface › Lines ("Clearing:
  ..."), with the banana's lines. In QGIS the same colors and weights, and Lines sets them there too (it did not).
- **Ridge's tests read Ridge Points' own results file** (its note of 261222; `core/tests/data/golden_contract6.gpkg`,
  from its release 0.8.9.3, at a made-up place): every tree and building in it brought in where the file has it, so a
  change on either side that breaks what the two agreed shows in the tests. Ridge had no copy before.
- **GitHub's check, the first on the new home, found an old fault** (`pset_cache`): a project dropped without being
  released left the property sets it had read in memory, filed under its file's place in memory, and IfcOpenShell puts
  the next file it opens in that place. A file opened there later was answered from that memory: the same project
  saved and opened again by hand was given the old project's unsaved values. Now a file's memory goes the moment its
  file is let go (`test_a_project_dropped_without_release_leaves_nothing_for_the_next_file_at_its_place`, which fails
  without the fix). And a loop's name in `tin.py` no longer hides the `kinds` module (the newest ruff's F402).

## 0.105.18: A section's cut made sturdy, the snow's band on the gable wall, Ridge Points under Import
Fen 261222, after 0.105.17, with Site D's file.

- **"One glitch on the facade"** (Site D, a sloping band of snow on a gable wall under the roof's overhang).
  Reproduced on a made-up gable house: a wall's top under a roof thinner than a foot counted as open to the sky
  (`roofsnow.SKY_FT` was a foot), and held a band of snow of its own along the wall (616 of the snow's points lay
  under a 6 in roof, 492 under a 3 in one). Now an inch: none, whatever the roof's thickness, and the roof's own
  snow as it was. A sheet of snow is never hung between two levels of one roof either.
- **"Some of the section cuts still dont mesh properly ... I thought we figured out an engine to do that reliably,
  are you using the same engine? ... Seems like this is a good opportunity for object oriented approach? ... We may
  have other items like this, like ground covers and other things getting cut in section, so having that operation
  rock solid would be ideal."** It was not the same engine. The soils' cut face is built from the ground's own
  profile; a solid's (hardscape, walls, buildings, snow, water) is sliced, and the outline the slice leaves was
  filled by Blender's triangle_fill, which gave up on an outline of many loops or loops that touch: on the made-up
  house the roof's snow cut across left 85 to 103 of the cut's edges open, the house itself 3. Now
  `blender/ridge_blender/cutface.py` says once how each kind of thing shows in a cut (built, filled, open: `HOW`),
  and holds the one routine that fills (`fill`): the outline triangulated with its own edges as constraints, each
  triangle kept that is inside, by winding where the mesh's faces all face one way (so two solids passing through
  each other are both filled, and a hollow stays a hollow), even-odd otherwise. The house: its cut's area exactly
  that of its parts, filled once where two cross; the snow: its cut's area that of its outline, cut three ways. A
  new kind of solid is one line in `HOW`.
- **"Ideally tree trunks would be filled, or any thick woody trunk or stem ... ideally would be there
  optionally"**: Sections › Fill cut trunks (Blender; off to start): where the cut passes through a plant, every
  closed ring it makes (a trunk, a thick branch) is filled, wood-coloured; a leaf's card closes on nothing and is
  left (`cutface.fill_segments`).
- **"Switch as checkbox in the row"**: a clearing's switch is its row's checkbox in both apps, the same switch as
  On in its options. The standard list's rows can have one (`checks`, `check`; `HostSession.kept_check`).
- **"Break out the Ridge Points out of the Point Clouds and put it under General > Imports and call it 'Ridge
  Points' as a separate carrot from IFC. Can you also place point clouds under Views at the top of the list?"**:
  done in both apps.
- **"When I turned on leave out the ground on the point cloud, the trees turned on despite the fact that plantings
  are turned off"** (Site E, 0.105.17): a point cloud's setting put each row's eye back as the file keeps it, which
  showed the plants again; the sections' own switches now have the last word there, as after a whole redraw.
- **"I've hit refresh a few times, but the clearing is not clearing the trees as outlined in the extended preview
  line ... if the wider one is so wide and the trees out there have tops within that, why isn't it clearing those
  trees too? Any tree where the top interferes with the sun should be cut"** (Site E, 0.105.17). Two things. The
  trees: the fewest that brought the clearing to the hours wanted were cut, and none where the hours could not be
  had; now every tree a ray of the hours wanted (round noon, the path cleared out of a point cloud) passes through
  is cut, but one kept by hand, marked never to be cut, or off the property. On his file, October to November at
  8 h: 15 trees before, 43 now, in 2.4 s. The point cloud: only the points in the sun's way went, so a tree far
  out lost its top and kept the rest, and the limit was drawn round those tops; now the whole of each tree whose
  top is in the way goes (`solarclearing.whole_trees`: the canopy's height in 3 ft squares, the crown followed
  outwards and down from each point hit until the canopy rises into the next tree), kept as `CloudTrees`, in both
  apps (Blender's points, QGIS's cleared copy), and the limit is drawn round them.
- **"Could it be meshed with a transparent yellow so it looks a little more solid but translucent"; "the banana
  seemed to have some weird lines that didn't meet. Please test and refine"**: the solar banana (Blender) is a
  closed see-through yellow shape under its lines: the sky between each two months' arcs, a sheet from the
  clearing's middle to the first month's arc and to the last, its two ends closed. Each corner's ray ended as far
  from its own corner as the arcs are from the middle, so beside the arc: it ends on the arc. And the banana is
  now the hours wanted round noon, as the clearing is (it was every hour the sun is up): what it shows is what is
  cleared.
- **"Please tackle redraw only what changed"**: measured on Site E in Blender without a window (2,682 plants).
  Nothing is made again in a redraw that changes nothing (the quiet Refresh's test), and Refresh already leaves
  the view alone when nothing it was drawn from changed; what is left is Ridge reading everything to see that it
  is the same, with no one slow step. Three of its larger parts taken out: each plant's species asked of the IFC
  plant by plant (read once for them all), the terrain zones' samplers made 28 times a redraw (made once while a
  view is drawn), and the ground's solid checked for gaps after every update (once a solid). After a clearing was
  added: the view 3.4 s to 2.3 s, Refresh 5.7 s to 3.6 s, the view after it 4.1 s to 2.6 s; a redraw with nothing
  changed 2.7 s to 2.4 s. Not yet a redraw of only the plants a change touched: STATUS.

**Not done**: the see-through roof in a section on Site D (the house is an architect's linked model, not in the
file sent: a roof that is not a closed solid can't be filled by any method); the ground's snow and the water moved
to the built way (they measured clean when filled). **Not tested**: a real window of either app, a Mac; Site D's
own house; Fill cut trunks on a site with many plants in the cut (its time).

## 0.105.17: Clearings by design state, the sun's hours mapped three ways, Crop quick
Fen 261222, asked for while 0.105.15 and 0.105.16 were being built and tested.

- **"For multiple clearings is there the ability to turn their process on and off and their eye on and off
  independently, like terrain operations"; "the clearing list order should matter, so they should have the up and
  down arrows"; "The list order, toggle, deletion and addition of clearings all should be design state specific.
  Any changes to clearing can be design state by state."** Each clearing has a switch (On, first among its options;
  off, it clears nothing from the next Refresh and its row says Off), an eye (what is drawn for it: its limits,
  banana, crowns and map; in Blender its outline too) and a place in the list (the arrows, in both apps). A solar
  clearing is worked out after those above it, and again at Refresh when one above it cut something else. A design
  state starts with the clearings of the state it grew from; one added, removed, switched or moved there is so
  there only; a setting or an outline changed there makes that state's own copy first (its row stays picked, its
  eye goes with it). The standard list gained `moves` and `move` for this (`HostSession.kept_move`).
- **"Hours-of-sun heat map on the ground for a solar clearing ... by day, or cumulative over the period, or option
  for both? If you could write one that's quick and almost realtime"**: Hours-of-sun map (off, over its months, in
  the season's month), with the trees cut or as it is now; four colours (under 2, 2 to 4, 4 to 6, 6 hours and
  more). Read from the last work-out's rays, none followed again: it follows the season's slider at once.
- **"Would be great to have an option for the whole site too"**: Map over › The whole site: the property's
  outline (else the project area), for the clearing's months and hours. Measured on Site E (812 x 533 ft, 762
  trees within reach): 7.7 s the first time, a point every 10 ft, cubes of 3.5 ft; kept until something it was
  made from changes.
- **"Re the sun shade, can you build both in this next build and I can compare?"**: Map made › Exact (Blender):
  every ray of the sun followed through the view as it is drawn (`Scene.ray_cast`: each tree's and building's own
  mesh, the ground, nothing let through, what is hidden not there), with no VI-Suite and no copy of the scene.
  It shows the view as it is, so it has no "with the trees cut" of its own until Refresh has cleared them. QGIS
  shows the quick map.
- **"I'd be curious to have a toggle to preview the way the trees are simplified for the calc"**: Show trees as
  the sun sees them: each crown as the work-out took it, red where cut and green where kept, in both apps.
- **Buildings as shade** (offered, "would be amazing"): buildings stop the sun in a work-out as the ground does,
  are never cut, and the clearing's lines say the share of the sun they hide.
- **Never cut** (offered): a tick on one plant; a solar clearing lists it, says so, and never chooses it.
- **The walls that hold pavings up** (0.105.16) are rows of the Hardscape list: what each is, how long and high,
  and that it is changed by its paving's Where graded over; the bin and its fields say the same.
- **A clearing's outline** is drawn as a styled line too (Blender), as the limits were in 0.105.16; the wire that
  is reshaped with Tab stays under it.
- **"Crop speed with thousands of trees"**: measured on Site E, nearly all of a crop was taking the plants out one
  at a time, each removal writing again the lists it was in (the site's elements, its species' plants: thousands
  of lists thousands long). Each list is now written once without them: **122 s to 8 s** (the same file, the same
  rectangle; 2,637 plants out). A test checks nothing of them is left (no empty relationship, no property set or
  placement of no one's) and that it was not the slow way.
- **"Nothing should redraw unless it's specifically been affected"**: measured on Site E in Blender without a
  window, after 0.105.16's fix: a clearing added, the view 3.4 s; Refresh 5.7 s and the view 4.1 s; a redraw with
  nothing changed 2.7 s. Nothing is made again in that last one (the quiet Refresh's test); the time is Ridge
  reading 2,682 plants to see that nothing changed, spread evenly with no one slow step. Not made quicker here.

**Not built**: the carbon lost to a clearing (Ridge has carbon for materials and for soil, none for a standing
tree: a method is needed first, STATUS); the graded ground written only at Save (0.12 s of 15.2 s on Site A: not
worth it). **Not done**: the two snow glitches on Site D (not reproduced: its current file is needed); a row's
own checkbox for the switch (it is in the options: the standard list has none on its rows); dragging rows to
reorder in QGIS (the arrows only). **Not tested**: a real window of either app, a Mac; the exact map against Sun
Shade itself (VI-Suite can't be run here); the whole-site map's look; the paving walls' rows on Site A.

## 0.105.16: The first test of 0.105.15: thousands of scanned trees quick again, paving held by a wall, clearings' previews
Fen 261222, testing 0.105.15 on Site E (2,697 trees from Ridge Points), Site D and Site A.

- **"Switching between design states, and running the clearings take a long time, seemingly like 60+ seconds"**; a
  Refresh that changed nothing but the view, 46.2 s in his log. Measured in Blender without a window on his file,
  sampling where it was every half second: nearly all of open, Refresh and a redraw was one routine, the scanned
  trees whose points are hidden from the point clouds, where each tree asked for every tree of its file again
  (2,697 x 2,697 readings). Read through once: **open 69 s to 18 s, Refresh 48 s to 6 s, a whole redraw 46 s to
  2 s** (the same file, the same machine). Not the plants being drawn again, as first thought.
- **"The 'hardscape' still aren't holding their own, they are able to be undermined"** (Site A, paving crumpled where
  two paths meet); **"the idea was to just have a retaining wall hold it up at its base rails ... not be stepped,
  follow contours ... you can keep your system and have it selectable by pull down"**. Reproduced on the made-up
  site: with Holds its ground on both, the earlier path put its design back over the later one's paving, which
  bent 0.44 ft and said nothing. **Where graded over** is now a choice: held by a retaining wall (the default: a
  wall along its edge wherever a step of 3 in or more is left, 6 in thick, its top with the higher side all along,
  its bottom 1 ft below the lower, none shorter than 2 ft, none across a paving that crosses it); holds its ground
  (a step, as 0.89.0); bends to the ground (as before either). Where two pavings cross, the later in the list has
  the ground. A paving never set before is now held by a wall at its next Refresh.
- **"Why does it still have the 'work out again' button? ... can just these previews be more in real time like the
  rail previews and not require a refresh?"**: a solar clearing's trees are worked out as soon as what it asks
  changes (about 2.5 s on Site E), its list, limits and lines with them; what it clears still waits for Refresh.
  The button is gone.
- **"The rails are just showing as wireframe, can you make them grease pencil colors like the rail preview"**: the
  two limits are lines of their own kinds, dotted orange (trees) and dotted blue (point cloud).
- **"The wider line doesn't seem to correspond to what trees are cut"; "I don't see why the points one would be so far
  away and different from the tree removal line"; "it should be on all the clearing for both, not 80%"**: the trees'
  limit was a hull round the farthest cut trees, taking in every tree between: now close round each. The sun's path
  cleared from a point cloud was every hour the sun is up, to 2 degrees above the horizon; the trees are cut for the
  hours wanted: both are now the hours wanted, round solar noon, over all of the clearing (more trees cut than at
  80%, and "can't be had" said more often).
- **"Getting this error when I try to move a clearing in a second design state"** (the DEM not on that computer): a
  state with no terrain operation switched on has no ground to rebuild; Refresh leaves it.
- **Graded ground written only at Save: measured, not done.** Fen's Copy diagnostics of a Refresh on Site A that
  rebuilt 20 tiles: writing them took 0.12 s of 15.2 s.
- Crop takes its plants out in one batch (measured on Site E: no quicker, 142 s against 122 s; the slow step is
  still each removal, and is not yet found).

**Not tested**: a real window of either app, a Mac; the wall on Site A (the made-up site only); the limits' colours
seen. **Not done here, for 0.105.17**: the walls as rows of the Hardscape list; the clearing's own outline coloured
and its preview while it is reshaped; Crop's speed; the two snow glitches on Site D.

## 0.105.15: Fen's testing of 0.105.14: snow, Crop, Ridge Points, Bonsai mode, and clearings made whole
Fen 261222, testing 0.105.14 on Site D and Site E in both apps, sending notes as he went.

**Snow**
- **"The texture is merged up the whole side"; "running across the whole terrain under the house"; "clumps of snow
  are now too big again"**: a building taken whole joined a low roof to the high one beside it (a sheet up the
  wall): each roof (triangles that share a corner) is laid on its own (`roofsnow.layer`). A house on piers stood on
  its piers only, so the snow lay under it: it now stands on everything of it lower than 7 ft above the ground,
  holes filled (`linked.standing`). Clumps less than half as wide, on half the boughs.

**Crop, Ridge Points, Bonsai**
- **"Tried to crop it, but cropping doesn't seem to do anything"**: the DEM's window stayed whole, and the ground is
  made from it: the window is now the rectangle and the tiles kept (`crop.dem_window`). Site E, core only: 9 tiles
  and 6,398 plants taken out in 2 min 25 s.
- **"The building came up far below the terrain"**: heights from a Ridge Points file in metres were not converted in
  a project in feet (`fromscan`: `z * k`). Not confirmed on Fen's own file, which was not here.
- **"When I hit TAB to edit the boundary, I get this error"** (a project opened through Bonsai): Ridge's Undo kept a
  recording open on Bonsai's model, which Bonsai's own Tab refuses. Ridge's Undo is off in that mode
  (`History(on=False)`). Checked with a stand-in for Bonsai, not Bonsai itself.
- **"Your model may be outdated"**: Bonsai's warning on every saved .blend that had an IFC in it; put away once a
  Ridge project is open (Ridge draws from the IFC each time).
- **Trees as Points with no point cloud "shows nothing"**: said, and the plants stay drawn.

**Clearings** (Fen: "all programs should have the exact same features")
- **Drawn corner by corner or over a selected shape, in both apps, and reshaped after** (QGIS's + did nothing; its
  layer was read-only; Blender drew a rectangle).
- **"Could it automatically work out which trees to cut"**, then **"lets make clearing require a refresh to go ...
  it shouldn't do any actual clearing operations until I hit refresh"**: a solar clearing is worked out by Refresh
  when what it asks changed, and what any clearing clears is held as it was until Refresh, whatever else redraws
  the view.
- **"Trees cleared under a caret ... a toggle ... select which to keep"**: List the trees, each a button (Cut or
  Kept), for both kinds.
- **"Clearings also clear all points in a normal point cloud that are in the clearing or in the sun path"**;
  **"clearing should understand topography"**: any cloud, classified or not; the sun's path rises from the
  clearing's own ground.
- **"Show solar banana ... label the times and months"; "rays ... from each corner"; a time-of-day window; "in QGIS
  some kind of flat approximation"; tree height "a setting with say 400' the default"**.
- **"Outlines similar to the rail previews ... where the solar banana 'daylights' the last bit of canopy"; "one for
  when it clears point clouds too"**: the limits of clearing, the trees' and the point cloud's.
- **"Running the clearing by solar path on a large set of trees takes a very long time ... clearing should only
  touch a few of them"**: 8 h of sun asked for October and November can't be had, and the choice went on to its
  limit of 60 trees. Measured on Site E's 6,521 trees, core only: 54 trees cut in 3.0 s before, 16 in 2.6 s now. The
  work-out itself was not the wait; in 0.105.14 Blender drew every plant again after each change (not measured
  there), which now happens at Refresh only. Its time is in Copy diagnostics from now on.

**Smaller**: the season's slider sets Sun Position's date; General ends with Advanced, Views starts with Context,
Geo ends with Point clouds, in both apps (`TAB_SECTIONS`); a building picked in the Structures list is selected in
the view.

**Not tested**: a real window of either app, a Mac, Bonsai itself, a real point cloud through the sun's path (a
made-up one), PDAL's run of the sun's slabs (the pipeline's shape only).

## 0.105.14: Snow: its cut face whole, none indoors, clumps on trees, up to the house under its eaves
Fen 261222, testing 0.105.13 in Blender on a house in winter:
- **"Only half of the section cut area is showing the proper texture when cutting the snow"**: where the snow thins
  to nothing (a cleared path's edge) its top meets its bottom, so the cut's outline is two loops touching at a
  point, which were taken for open runs and left unfilled. Loops that touch are filled (the same for every solid a
  section fills: hardscape, walls, buildings, water).
- **"The interior of the buildings has snow in it in section"**: the snow on roofs was laid part by part, so a
  floor, a counter and a table each had their own "roof"; and the materials whitened every face that looks up. A
  building is now taken whole: only what is open to the sky, seen from above, holds snow (`roofsnow.sky`), in the
  lumps on the roofs and in the materials (each face marked, the attribute `ridge_indoors`).
- **"The accumulation of snow on trees is now too thin ... clumping on evergreens ... on deciduous without leaves
  ... a little thicker clumping especially on the thick branches"**: clumps again (`plantsnow.clumps`), as
  Botaniq's winter trees have them: on the boughs open to the sky, pillows about a thirtieth of the tree's height
  in radius over two fifths of them (the leaves still whitened under and between); on the wood, clumps as wide as
  the branch they lie on, so thick limbs carry thick ones and twigs none; the coat along the branches more than
  twice as thick. Every plant's snowy model is made again once (as after any change to how the snow is made).
- **"Up against the house, under the roof overhangs, there is zero snow on the ground ... it would slump and pack
  against the house"**: a linked building's outline was everything of it seen from above, its eaves too. The snow
  now stops at where the house stands (its walls and posts at the ground: `linked.standing`); under the eaves it
  lies up to the wall, a little over half as deep there, rising to all of it 3 ft out.
- Not seen in a window here: each is tested on made-up shapes (a pinched solid, a house of boxes, boughs and
  limbs), not on Fen's project.

## 0.105.13: Cross-sections on the standard list; every standard list held to one test (the outside review's R4)
Nothing changes for the designer, but for two small things said better:
- **Lib › Cross-sections is on the standard list** (seventeen now), in both apps. A cross-section renamed to a name
  already taken is said in Blender's status line (as in QGIS).
- **Section Views' + choices have hover texts** (they had none).
- **One test for every standard list** (`core/tests/test_listkinds.py`): its + choices have their words and hover
  texts; a + choice or a button a list doesn't have is refused, never taken for another (six of the older lists
  took any: closed in `HostSession.kept_add`); its rows are the panel's Items.
- **The lists that stay their own are written down** (`ARCHITECTURE` §4.3.1), each with what it does beyond the
  standard: Terrain Operations, Hardscape, Plants, Planting Areas, Assemblies, Phases and Design states, and the
  lists of files and layers. They were to be moved in this build; read closely, moving them would change how they
  behave (edit mode, the tick that switches the view, changes that wait for Refresh), with nothing gained for the
  designer. Left for Fen and the next review to decide, one at a time.
- R4 as the review asked it ("the lists, a few at a time") ends here: 8 lists at 0.105.8, 17 now.

## 0.105.12: The retaining wall's code split; three more lists on the standard list (the outside review's R7, R4)
Fen 261222: "If you can roll in splitting the retaining wall code, please do." Nothing changes for the designer:
- **The retaining wall's shape is in `wallshape.py`** (out of `wallop.py`, 1,871 lines to 421 and 1,520): its
  settings, top and foot, what it holds back and the ground beside it; `Shape` in three parts (its frame, what it
  holds back, its sides). `wallop.py` keeps the cutting of tiles; everything is still reached as `wallop.X`.
  **Measured**: 13 made-up walls (plain, thick, freestanding two ways, stepped, ends that meet, batter and footing,
  benches, relative grades, a fillet, a station, a bend, two pads) graded before and after: every height on a
  quarter-foot grid and every array of every wall body the same to the last digit. Not measured on a real wall
  (Site A is not in this session): `tools/wall_bench.py` on it is the check still owed.
- **Terrain Analysis, Slope Analysis's classes and linked CAD drawings are on the standard list** (sixteen lists
  now), in both apps. A standard list's change can now say the row's new place (a slope class moved by its break),
  and an app can do something before a row goes (an analysis's collection).

## 0.105.11: The two largest files split; three more lists on the standard list (the outside review's R5, R4)
Nothing changes for the designer, but for two small things said better:
- **Removing a material that is Ridge's own as it is, or one still used by layers, is said as a warning** in both
  apps (nothing was removed); the bin of every standard list can now say why it couldn't.
- **QGIS's list providers are in `list_providers.py`** (out of `dock.py`: 10,299 lines to 6,725) and **Blender's
  list operators in `list_ops.py`** (out of `lists.py`: 7,193 lines to about 3,700); both still reached as
  `dock._X` and `lists.X`.
- **Materials, Soils and Structures are on the standard list** (thirteen lists now), in both apps: each app keeps
  only what it draws again after a change, its own + and the buttons that are its own (Blender: `own_actions`).
- The panel's sections were put in tab order twice (an older copy of the routine ran first): once now; a section in
  no tab is still said when the panel is read, and tested. Found by running pyright (basic) over the services and
  the new modules: 64 findings, this the one real one; the rest are loose type notes, left.

## 0.105.10: The panel a package; two more lists on the standard list (the outside review's R4)
Fen 261222: "Please build through the planning builds without prompting, and Ill test at the end". Nothing changes
for the designer, but for one thing put right:
- **Blender: removing a clearing draws its plants again at once** (0.105.9 had lost that: they came back at the next
  redraw).
- **`panel` is a package**: the layout (sections, tabs, menu, keys) in `panel/layout.py`, every label and hover text
  in `panel/texts.py`, the lists' items and each feature's fields in the package's own file; all still `panel.X`.
- **Spot elevations and Habitat Pattern are on the standard list** (ten lists now), in both apps; each app keeps
  only what it draws again after a change, and its own +.
- `ARCHITECTURE` §4.3, Where to add what: an operation, a pass, a list, a cut, a service, a property, a text, a
  module, each with the one place it is registered and a test to copy.

## 0.105.9: The outside review's R5 finished, R7's passes, R8's one cut, a list for R4
Nothing changes for the designer:
- **Terrain zones and Terrain Precision, Color by elevation and the DXF export are services of the session**
  (`session.precision`, `session.elevation`, `session.dxf`). That ends R5: `HostSession` 7,476 lines (0.105.0)
  to 1,811, its parts 31 services; what stays is what every part shares (the project, state and phase, the
  operations, the standard lists' machinery, Undo, Refresh), its last mixins named for what they hold.
- **The passes after a phase's operations are registered kinds** (R7, `regrade.PASSES`): Paving holds its ground,
  the hardscape's edges and the finish, each with its key, what it reads (its part of the state's fingerprint, the
  same as before, so nothing is graded again on opening) and its report. A new pass is a class registered there.
- **One cut** (R8, `viewcut.py`): a Work Area, a Plan and a Section are said once in the core as blocks of planes,
  together the work area first; Blender applies them as before. The strata registry waits for a second user.
- **Clearings are on the standard list** (R4; eight lists now), in both apps; its + stays each app's own.
- `check_docs` checks that ARCHITECTURE's table of the code's layers names what `tools/layers.py` has.
- **The scan repeated after R5**: upward imports 43 to 37 (`contours`, `pdaltools` and `context_read` filed in the
  terrain layer, where what they read is; a station name's length kept in `naming`; the page writer out of
  `report.py` into `svgpage.py`, so Section Views no longer reach into the report). The largest tangle is still 74
  modules: the services reach each other through the session; untangling that is the next structural step.
- **The stand of trees measured** (R6, `tools/plants_bench.py 10000`): 10,000 trees placed in 21.7 s, every status
  0.24 s, every position 0.65 s, redraped 9 s when all their ground moved, 17 MB of IFC. Not built: by these
  numbers it isn't needed yet, and it changes the file; for Fen after Site E in both apps.

## 0.105.8: The session composed, contours, slope, wetness, the rail preview (the outside review's R5)
Fen 261222: "please build all the way through the changes without asking me". Nothing changes for the designer:
- **Contours, Slope Analysis and the Wetness Index are services of the session** (`session.contours`,
  `session.slope`, `session.wetness`); `HostSession` 2,696 lines to 2,452. QGIS's session still draws the contours
  overlay from the contour files it shows (its own `contours_overlay_segments`), asking the service for the
  settings.
- **The rail preview and the Limit of Grading are a service of the session** (`session.rails`): their switches
  outlive a project; what was worked out for one is let go with it. `HostSession` down to 2,225 lines.

## 0.105.7: The session composed, Spots, Cross-sections, the Alignments' stations (the outside review's R5)
Nothing changes for the designer:
- **Spot elevations, Cross-sections and the Alignments' stations, vertices and profiles are services of the
  session** (`session.spots`, `session.xsections`, `session.alignments`), out of the operations' part;
  `HostSession` 3,538 lines to 2,696 (7,476 when 0.105 began). What a click on the list picks for the rail preview
  stays the session's.

## 0.105.6: The session composed, plants, the office library, CAD drawings, Work Areas (the outside review's R5)
Nothing changes for the designer:
- **Plants, the office plant library, linked CAD drawings and Work Areas are services of the session**
  (`session.plants`, `session.library`, `session.cad`, `session.workareas`); `HostSession` 4,538 lines to 3,538.
  What is left on it: the operations and phases (the largest part), the standard lists' `kept_*`, an Area's inside
  list, and a few things every part shares.
- QGIS's own setting that it does not draw a point cloud's options stays the session's (the plants' service asks
  it).

## 0.105.5: The session composed, clearings, Habitat Pattern, soil carbon, Structures (the outside review's R5)
Nothing changes for the designer:
- **Clearings, Habitat Pattern, soil carbon and Structures are services of the session** (`session.clearings`,
  `session.habitat`, `session.soilcarbon`, `session.structures`), the last of what had gathered in the session's
  "Soil" part; `HostSession` 4,844 lines to 4,538. What Habitat Pattern and soil carbon worked out for a project is
  let go with it.
- The services' modules import only what they use.

## 0.105.4: The session composed, hardscape and Lib's assemblies (the outside review's R5)
Nothing changes for the designer:
- **Hardscape and Lib's assemblies and materials are services of the session** (`session.hardscape`,
  `session.assemblies`; `hardscapeservice.py`, `assemblyservice.py`); an Area's spots and break lines inside it,
  which had sat with hardscape, have a part of their own on the session until the operations' part moves.
  `HostSession` 5,513 lines to 4,844.
- The tests that stood in for a session's hardscape part give their stand-in the service.

## 0.105.3: The session composed, water and snow, Ridge Points, the soils (the outside review's R5)
Nothing changes for the designer:
- **Water and snow, Ridge Points and the soils are services of the session** (`session.water`, `session.scan`,
  `session.soils`; `waterservice.py`, `scanservice.py`, `soilservice.py`): taken out of the session's "Soil" part,
  which had gathered them over time; `HostSession` 5,982 lines to 5,513. What water, snow and the soils worked out
  for a project is let go with it; the soils' view settings and the Ridge Points file chosen on this computer stay.
- The tests that stood in for a session's water or Ridge Points methods do it on the service now.

## 0.105.2: The session composed, the analyses and Planting Areas (the outside review's R5)
Nothing changes for the designer:
- **The terrain analyses and Planting Areas are services of the session** (`session.analyses`,
  `session.planting`; `analysisservice.py`, `plantingservice.py`), moved by the same script; `HostSession` 6,555
  lines to 5,982. The services' properties sit together in one place on `HostSession`, so the session's parts can
  be read at a glance.

## 0.105.1: The session composed, four more services (the outside review's R5)
Nothing changes for the designer:
- **Working Together, the HUD readout, the timeline and seasons, and Section Views** are services of the session
  (`session.together`, `session.readout`, `session.timeline`, `session.sections`), each with its own settings, moved
  by the same script; `HostSession` 7,184 lines to 6,555. A service's setting is read through it
  (`session.timeline.season_day`), never by name on the session. Only Wind's service (the site's stations and
  record) is let go with a project; the others hold view settings, which outlive it as they did.
- What the move found and put right in the same build: settings looked up by name, a cache written in one place and
  read in another, two helper functions that sat beside a mixin.
- **The tests keep to their own settings folder** (`RIDGE_CONFIG_DIR`, set by `tools/test.py` for each process): a
  Blender test that set the office library wrote it into the computer's own settings, and a test running beside it
  then looked for its textures there and failed.

## 0.105.0: The session composed, first steps (the outside review's R5)
Fen 261221: "Yes please continue with .105". Nothing changes for the designer:
- **Wind's and the HUD's parts of the session are services of their own** (`session.wind`, `session.hud`;
  `windservice.py`, `hudservice.py`): seventeen methods out of `HostSession` (7,476 lines to 7,184), the apps and
  tests call them there. The HUD's was moved by a script that does the next ones the same way.
- **Who reviews what** on GitHub (`.github/CODEOWNERS`, R9).
- The documents brought up to date where they had fallen behind: the layers' table, the standard lists' count.

## 0.104.2: The panel: Firm, Help, Check project, General tidied (the foundation series, 3 of 3)
From the outside review of 0.102.0 and Fen's answers (261220: "I agree, except I dont think we need a new
'Project' section, this can just be under General"; "please make the address and other info a setting in General"):
- **Firm** (General): the firm's name, address, phone, email and website, and the author's name. Written into
  every IFC Ridge saves (the file's organization and author; the firm with its addresses, acting for the project).
  The firm's details are kept in the office library's folder when one is set (typed once for the office), else on
  this computer; the author is each person's own. Empty: nothing written, and nothing taken out of a file that has
  them. Regenerative Design Group stays only as the maker of Ridge in the file's "originating system".
- **Help** (the Ridge menu): **Manual** (every tab, section and setting with what it does, made from the panel
  itself, so always this version's), **What's new** (this changelog's last five versions, now inside each plugin),
  **Shortcuts**, **Report a problem** (GitHub's issue form with Ridge's version, the app and the system filled in,
  nothing of the project). Each opens in the browser and works offline.
- **Check project** (the Ridge menu's Project): is the file healthy? The IFC schema as buildingSMART checks it,
  Ridge's own properties, the source files found, Ridge properties naming something deleted, ground waiting for a
  Refresh, what Save tidies: a report in the browser. **Fix what Check project found** does only what every Save
  does, as its own step of Undo; the rest is said with what to do.
- **General tidied**: Point Clouds moved to Geo (after Soils; Terrain Operations stays just under Terrain); Import and Exports together at the bottom; the
  coordinate system and unit shown under the file name in both apps. A tab's sections now come in one written order
  in both apps.
- Measured on the test project: Check project 7 s (most of it the schema check).

## 0.104.1: Speed, and Ridge Points' contract 6 (the foundation series, 2 of 3)
From the outside review of 0.102.0 (its R6 and R7, the plants and the operations' results) and Ridge Points'
contract 6.0 (Fen 261220: "some changes over at Ridge Points are reflected here"):
- **Plants, measured with `tools/plants_bench.py`** (2,000 plants): every plant's status at once, the phase chain
  and the clearings worked out once (0.39 s to 0.08 s; with four clearings 0.48 s to 0.21 s); the plants listed
  once until one is added or removed (19 lookups 0.65 s to 0.05 s); set on the ground again in one pass (the ground
  sampled once). Both apps' drawing, the plants list and the status rows use them.
- **QGIS draws the plants' outlines and lines as shapes** (two new read-only layers under Plants: Plant outlines,
  Plant lines), not text read again at every draw: a map draw of 2,000 plants 0.67 s to 0.07 s, of 6,500 plants
  2.2 s to 0.23 s. The Plants layer keeps the marks and labels.
- **The operations' results kept on this computer** (Ridge's cache folder, never the IFC; under 400 MB): the first
  Refresh after opening a project replays every unchanged operation as later Refreshes do, instead of running them
  all again. A result is never read for another version of Ridge or another DEM; one that can't be read is said in
  the log and the operation runs.
- **Ridge Points' contract 6** (its 0.8.8): any minor version of it read; its files found by their role in the run's
  own list (the airborne and ground scans' clouds), never by name; `Ridge Points to Ridge_<code>_<date>.gpkg` in the
  project folder found first, the older names still found.
- **The graded ground written at Save**: measured first (on the test project a Refresh's tile writing is about
  7 ms a changed tile, of 2.2 s); asked of Fen whether to build it now (below).
- A test's description no longer names Site D by its architect's file.

## 0.104.0: Safety nets (the foundation series, 1 of 3)
From the outside review of 0.102.0 and Fen's answers (261220: "ship 0.103.0 then make 104 the revewers foundation";
the plan: `docs/briefs/2026-12-20-claude-review-0.102-plan.md`). Nothing changes in what Ridge does for the designer,
except one fix:
- **Ridge Points' clouds by their current names** (the fix): the scanned clouds of a Ridge Points run are found by
  the names it gives them now (`*_classified`, `*_scan_final`, `*_points`, `*_pcc`); the old names still work.
  (Ridge Points' contract 6, which lists the files a run made, is read from 0.104.1.)
- **A check on GitHub** (`.github/workflows/checks.yml`): every pull request, or by hand (Actions › Checks › Run
  workflow), runs ruff, the documents' check and the core suite on Linux, about 10 to 15 minutes. The QGIS and
  Blender suites stay here (too many minutes for the account).
- **Strict mode in the tests**: an error Ridge catches so the work goes on (`log.caught`) fails its test when it is
  a mistake in the code (a TypeError, AttributeError, KeyError or NameError), unless the test says it means it
  (`log.expecting`). It found test stand-ins that lacked what Ridge uses (a model, QGIS's Layers panel, Bonsai's
  objects' ids: Ridge's clean-up of deleted elements in Bonsai mode had never run in the tests), and two app tests
  still reading the last pass's report the old way.
- **The code's layers** (`tools/layers.py`, ARCHITECTURE §4.1): kernel, terrain, features, presentation; today's
  43 upward imports listed, and a test fails a new one (the list only shrinks). 136 modules, 72 in one tangle.
- **The plants bench** (`tools/plants_bench.py`): 2,000 plants placed, drawn, moved to the ground, timed, so 0.104.1's
  speed work is measured (place 3.8 s; 29 IFC entities a plant; their status and position 0.5 s; set on the ground
  again 1.5 s).
- The last finished pass's report held by its project (it was by the project's id, which a new project can reuse).
- ARCHITECTURE swept: its summary, §4.1 a pointer to AGENTS' map and the layers, §14 Undo marked built, three
  section numbers used twice renumbered; `check_docs` now catches a number used twice. Every test dependency declared
  in `core/pyproject.toml`.

## 0.103.0: Wind
From Fen's question (261220: "bringing wind into this system, say a Wind carrot menu under water ... OpenFoam ... a
heat map of sorts") and his answers (the site study first, NOAA's hourly records, run overnight, Ridge building the
model itself, the height 4 ft and adjustable, directions from the wind rose, separate summer and winter studies, "Can
we try all of these in the system and I can explore which are helpful?"; the plan:
`docs/briefs/2026-12-20-claude-wind-plan.md`):
- **Geo › Wind**: studies as the standard list (+ Summer, Winter, the whole year). A study's options: Show (wind
  speed, comfort, safety, wind chill, plants' exposure), Season, Detail (Draft about an hour a site; Fine overnight),
  Height (4 ft), Directions (empty: from the wind rose), and the record every study uses: Station, years, the site's
  roughness. **Find stations nearby** (NOAA's list; the nearest well-recorded one picked, another can be chosen),
  **Read the station's record** (each year once, kept), **Run the study**.
- **The study**: Ridge builds the OpenFOAM case itself from the state shown (the ground, the buildings standing in its
  phase, the trees as porous crowns, in leaf or bare by the season), one a direction, runs them in the background
  (Ridge stays usable; run it again to stop it), reads them back and combines them with the season's hours. A
  direction run before on the same design isn't run again. The cases and results are kept in Ridge's cache folder on
  this computer, never in the IFC (a study can take a few GB at Fine).
- **The heat map** (each study's eye): in Blender as colored squares at the height (the Wind collection), in QGIS as
  the Wind layer; the same colors in both.
- **Plants**: a species' **Wind tolerance** (Lib › Plants; Medium by default: Fen, "set to medium by default"); each
  plant's options say its exposure in each study run, and "at risk" when that is more than its tolerance (windthrow
  for a tall tree, winter burn for an evergreen in winter).
- **OpenFOAM** (Fen: "Can the installs (links) for OpenFoam be included in the plugin?"): when it isn't installed,
  Wind's info says so, with the steps and buttons that open the download pages (the Mac app; OpenFOAM's own page for
  the others).
- Measured: the made-up slope with a house, wind from the west, Draft: 25 s a direction (the house's lee calm, half
  the station's speed at 4 ft elsewhere). NOAA's real record for a test spot: Bradley International Airport 17 km
  away, 2023's 8,760 hours (100% complete) in 0.8 s; 12 directions picked for summer (95% of the wind), 10 for winter.
- Not yet: streamlines, the wind's pressure on building faces, how far a hedge shelters, the snow drifted by the wind.
  Tested on Linux with OpenFOAM v1912 (Ubuntu's); never on a Mac, never a Fine study of a real site.

## 0.102.0: Ridge Points managed, Forests as lists, every list the same, snow from above, water unbroken
From Fen's feedback on 0.100.0 and 0.101.0 (261220, with Site D's IFC and diagnostics, Site E's clearing, screenshots
of the water and the snow):
- **From Ridge Points** (Fen: "how do I remove that ridge points import? I dont see a 'disconnect' or 'delete'
  option?"; "should there be a 're-import' button to refresh the file?"): **Bring in again** reads the file and brings
  in its trees and buildings in one go: those unchanged updated, new ones added, those now left out taken out, those
  changed here kept, one report saying which is which. **Remove what was brought in** asks first with how many (those
  changed here can be kept); one Undo brings them back. **Let go of the file** forgets the file; what came in stays.
  **Bring in within** defaults to all the ground Ridge uses (Fen). Buildings follow **Buildings as** when brought in
  again, unless made IFC by hand (Make IFC). Taking many out at once: 6,521 trees in 8 s (100 s one at a time); Site
  D's 745 full buildings 24.5 s.
- **One object a building in Blender** (Fen, Site D: "buildings come in with each mesh separate for each individual
  face, these should probably be joined"): a Ridge Points building is drawn as one object (its walls, roofs, windows
  and doors, each face in its part's color) and one hidden cutter for its openings; the IFC keeps every part. Add
  selected to building takes all of its parts. The panel's check for changes stayed at 0.15 s with 6,500 trees; Site
  D's lag came from its many thousands of part objects.
- **Forest** (Fen: "'forest' is a plant type above tree, and thats where the ridge points go into by default ...
  individual trees can be pulled to Tree type or deleted ... a list which allows you to select a species and a % of
  the total mix"): Forests are a row of their own above Trees in Lib › Plants; Ridge Points' trees go into "Forest
  (Ridge Points)"; its mix is a list (a species and its share, the % of the whole and how many are drawn as it,
  **Even out**). A plant's **Species** in its options now offers every species: a tree moved out of a Forest is drawn
  as its own species from then on (and kept when Ridge Points is brought in again).
- **Removed means gone in that phase** (Fen: "trees killed or removed in a given phase dont show in that phase"; "Kill
  leaves the tree standing"): a plant removed in a phase (by hand or by a clearing) is no longer drawn in that phase;
  its row and its Remove stay in the lists, so it can be put back. A killed tree stays standing, dead.
- **Every list the same, in both apps** (Fen: "Shift and CTRL click should work in all lists throughout ridge in both
  software"; "structures also doesnt have an eye at the top ... default that should be there in all lists ... is there
  somewhere in the docs that defines default interface behavior?"): written down as ARCHITECTURE §9.4 and declared in
  `panel.LIST_STANDARD`, with a test in each app. Shift+click picks a range, Ctrl+click (Cmd on a Mac) one more or one
  out, in every list of both apps (QGIS had it; Blender's lists now note the keys held at the click); the bin takes
  every row picked; the eye at the top of every list whose rows have eyes (Structures now too).
- **Snow falls from above** (Fen: "it should drop from above, and sit on any exposed branches"; "the snow transferring
  to all model types including simple textured, billboard"): each surface of a model is judged by how much of the sky
  sees it, from straight above and slanting a little each way. The leaves are whitened there in winter copies of their
  own materials (the snow only where a leaf really is, not on its card's empty corners); no more lumps; a coat on the
  exposed tops of the branches. Worked out once a model (1.6 s for a crown of 300,000 leaves) and kept in the .blend.
  **Simple textured** and **Billboard** show a picture of the snowy model, rendered once a species. **Measure plant
  display speed** measures Complex, Simple textured and Billboard again with snow (rows "…, with snow"; the seconds
  to change to it say what making the snowy models and pictures took).
- **The water unbroken, its edges smooth** (Fen: "edges are blocky where it flows ... gaps"): a flow's level is read
  along its way, not from its nearest station (steps); past its width it comes down to meet the ground; the cells its
  way runs through always hold water (a steep drop had left them dry); a dry cell next to the water carries its level,
  so the edge is cut along the ground's contour. On Site E's 228 flows: broken blocks before, unbroken streams now
  (the same 10 s).
- **The slow first Refresh after Crop project** (24 s): looked into, not changed. Each operation's result is remembered
  in memory for the project open; a cropped project is a new file, so its first Refresh grades every operation, as the
  first Refresh after opening any project does. Keeping the results on disk would spare it (proposed, not built).
- **Wind**: planned with Fen for the next build (`docs/briefs/2026-12-20-claude-wind-plan.md`).
- Tested: the suites in full, the new tests listed in the build's check list. Not tried: a real window (Blender's
  Shift/Ctrl-click is read by the window's watcher, here imitated), a Mac, Fen's own trees with snow.

## 0.101.0: The water as one surface that follows the ground
From Fen's feedback on 0.99.0 (261220, with screenshots of a pond spilling down a slope):
- **One water** (Fen: "Its like there are two types, one that fills and one that flows and they dont match. And the one
  that flows doesnt seem responsive to whats around it, its just like a tub. Any way to keep pushing this so its
  responsive and all one cohesive mesh? ... the shape expands and contracts dynamically to meet the terrain like water
  would"): the water now has one level a cell over the ground's grid: a pond's and a low spot's flat; a flow's sloping
  down its way, at each step the depth that carries its peak (Manning, as before). A flow's water reaches out from its
  way only over ground lower than its level there and joined to it, so it widens in a hollow and narrows between banks.
  The surface is meshed once from those levels and cut where each meets the ground, so a pond runs on into its flow
  with no seam; in Blender it is one object ("Water"), one closed body for a section to cut. QGIS's Water layer keeps
  a polygon each for the ponds and the channels, cut from the same surface.
- **A plant's looks** (found by the full run): each plant's turn, size and kind were remembered by its object's name;
  an object given to another plant under the same name kept the first one's. Now checked against the plant's id.
- Tested on the made-up slope with two bowls (the upper pond and its flow one surface, the water nowhere below the
  ground, its width changing along its way). Not tried: Fen's sites, a real window. On a plain made-up slope with no
  banks the flow spreads as an even sheet up to its width cap; real ground has hollows and banks to follow.

## 0.100.0: Ridge Points light and limited, Crop project, Forest, clearings that work on 6,500 trees
From Fen's feedback on 0.99.0 (261220, with Site D's IFC and diagnostics, Site E's IFC, screenshots, and Ridge
Points' reply):
- **Buildings from Ridge Points come in light** (Fen: "I was thinking we dont need to make them all IFC if thats
  heavy, really they could just come in as a mesh"; "light elements"): each building its walls and its roof, one
  closed mesh each, made from what Ridge Points sends (contract 5 is enough). Site D's 747 buildings had come in as
  11,635 walls, 3,716 slabs and 7,534 connections; Refresh then took 28 s and the section's cut 43 s. Made-up houses
  here: 2.5 s for 200 light against 13.1 s full. **Buildings as** (From Ridge Points) brings them in as full IFC
  instead, and **Make IFC** on a building's row builds the ones picked whole, later (Fen: "would there be a way to
  convert specific buildings to IFC after at my discretion"). A building brought in again stays as it is.
- **What comes in is limited** (Fen: "the scan was much larger than the DEM that Ridge was using"; "limit it to just
  the main project DEM area as one of the options"): **Bring in within**: the project area (the default), all the
  ground Ridge uses, all of the scan, or a layer's outline, for trees and buildings alike; what was left out is said.
- **Ridge Points' file**: its new **Categories** file (`Ridge Points Categories_<code>_<YYMMDD>.gpkg`, the latest) is
  found first, then the older names; picking another of its files (the scan paths, Site D) leads to it, said. **Export
  project area for Ridge Points** writes its Boundary (`<project>_area.gpkg`). Bringing in is timed in the
  diagnostics, and buildings count up as trees do (the status bar in Blender, as the Mac shows no counting cursor).
  `docs/ridge-points/` is where Ridge leaves word for Ridge Points.
- **Crop project** (Gen › Advanced; Fen: "draw a rectangle from a center point and crop everything in the project
  down"; "crop into a new file"): the rectangle from its centre, then a new file; written there and opened. The ground's
  tiles outside are taken out (one across the edge kept whole), the coarse surfaces trimmed, point clouds cropped into
  copies beside them (PDAL), plants, buildings and context outside taken out; design work is kept and listed. This
  project and its files stay as they are.
- **Forest** (Fen: "a plant type 'forest' ... multiple different species under it, which are randomized"): a plant
  type whose **Mix** (Lib › Plants: "Red maple 40, White pine 30, Red oak 30") its plants are drawn from, each the same
  one every time; it is trees to everything else. Ridge Points' "Unknown tree" can be one.
- **Clearings with 6,521 trees** (Site E: "its been pinwheeling for a few minutes"; "I dont see any shape to control
  clearing in Blender"): with a plant selected, + had made a clearing of its crown. Ridge's own objects are never an
  outline: + draws a rectangle instead; the outline is picked from its list, reshaped with Tab and taken at Refresh.
  A clearing's options took 3 s each redraw (each plant's position through IfcOpenShell's matrices): 0.35 s now; the
  point clouds' cleared points are tested near the clearing only.
- **Snow on plants** (Fen: "the snow spots are too large and oval shaped"): the lumps had been put on leaves the winter
  hides, so on bare trees they floated. Now by part: small round lumps on leaves and needles, a coat along the top of
  each branch. **Ridge's snow on plants** (Bio › Seasons › Snow) turns Ridge's own on or off; a plant's own model for
  snow (Lib › Plants › With snow) is used whatever it says.
- **Lib › Plants**: Without leaves, Dead and With snow say **Made by Ridge** or the model set, with × to go back.
  Setting a model no longer switches Plants show to Complex (Simple textured stays the default). **Measure plant
  display speed** is in Planting › Advanced too, and writes a spreadsheet (frames a second, triangles, seconds to change
  to each style).
- Tested on made-up ground, houses, trees and clouds, and on Site E's IFC (the clearing's timings, in the core). Not
  tried: Fen's projects in the apps, Ridge Points' real files, PDAL cropping a real cloud, QGIS 4, a real window.

## 0.99.0: Snow on any tree, roofs and paving done right, ponds that overflow, 6,500 scanned trees
From Fen's feedback on 0.98.0 (261220, with eight screenshots, Botaniq's trees for summer and winter, and Cell Fluids
to look at):
- **Snow on any tree** (Fen: "If it was possible to see how botaniq adds snow to a normal tree ... and just have ridge
  do something on any of the trees, that would be amazing"): a Botaniq winter tree is the same tree as for summer,
  vertex for vertex, with closed lumps of snow added on its crown's outer shelves. Ridge now does the same to any
  model: drifts on what faces up on the crown's outer shell or is highest from above. Botaniq's own winter model is
  used instead when it is in the file: Lib › Plants has a **With snow** model beside Without leaves and Dead, and
  setting a Botaniq summer model finds its winter one by itself (the same species, even another letter). Plants show
  theirs from **Plants snowy from** (Bio › Seasons › Snow; 1 in by default) of snow on open ground. Made once a
  model; every plant of the species shares it (a render of Ridge's drifts beside Botaniq's is with this build).
- **Snow's texture on its sides and cuts** (Fen: "the texture is stretched vertically"): Ridge's textures are laid
  on from all three sides (box-mapped), so a side or a cut face takes the same flat texture as the top.
- **Snow meets the paving at its edge** (Fen: "It should meet the hardscape like a break line"): the snow takes in
  the cells under the paving and is then cut back by the paving's own outline, so its edge is the paving's, with no
  cell steps. **No snow inside a house** (Fen: "snow also wouldnt fall inside the house"): the buildings' footprints
  are cleared and cut out the same way.
- **Roofs** (Fen: "it should taper at the edges, like a lump rather than like a straight line"; "snow is also piling
  on top of window sills in an odd way"): a roof's snow rounds down to nothing at its edges, and a ledge narrower
  than a foot (a sill, trim) holds none, judged one flat surface at a time.
- **A pond filled over its bank spills** (Fen: "it just stops rather than flowing over. Ideally the water would flow
  over at the lowest point and flow downhil until if found the next lowest point"): with A level I give above its
  lowest bank, what it can't hold spills over there and runs down, filling the low spots below in turn, drawn as
  water in its channel. **The Outlet** is now in a closed "Outlet (optional)" group, explained: only for a pipe or
  overflow you design (for SWMM), at the lowest bank; with None, it spills by itself.
- **A drawn pond's outline** (Fen: "it comes up in the layers as 'plan outline drawn'"): "Pond outline <name>", in
  the Water folder, draped on the ground, reshaped in Edit Mode and taken at Refresh. It used to make a plan's
  outline. **Picking a row selects its object** in the view and the Outliner, for ponds, plans, work areas and
  sections (Fen: "whenever something is selected in a list, it should be selected in the viewport and the layers").
- **6,500 trees from Ridge Points** (Fen: "its been on a pinwheel for a few minutes now. Do you think it can handle
  6000 trees?"): each new tree was added to the site's, its species' and the planting group's lists one at a time,
  and the whole list was written again each time, so the time grew with the square of the number (3,000 trees took
  31 s here). They are now added all at once: 6,500 take 22 s here, with a progress bar in QGIS and a counting
  cursor in Blender.
- **Point clouds** (Fen: "it hung for a while and never really imported properly"; "hit the bucket to delete, it
  doesnt delete"): a cloud in a map projection with a height system (NAD83 / Massachusetts Mainland + NAVD88) was
  read as being in its height system, so Ridge "converted" it to the project's and wrote an empty copy beside it
  (the 3 KB `..._EPSG3586.laz`, safe to delete). Its map projection is now read, so such a cloud is added as it is;
  and a conversion that makes a copy short of points is said and not added. The bin removes a cloud whose layer
  QGIS couldn't open (it did nothing then, and said nothing). Thousands of scanned trees left out of a cloud are
  written as ranges ("QGIS refused the filter" with 6,521 named one by one).
- Tested on made-up ground, a made-up house and trees, and (outside the repository) Fen's Botaniq trees for the
  comparison render. Not tried: Fen's projects, his real 6,500-tree run and cloud (QGIS here has no point cloud
  reader, so the ranges filter was not tried in QGIS), QGIS 4, a real window.

## 0.98.0: Snow and water cut as solids, snow on roofs, Refresh works out the water
From Fen's feedback on 0.97.0 (261220, with five screenshots):
- **The cut shows the snow and the water** (Fen: "at the cut edge it should have its texture not be empty"; "if
  water is cut in section it should have the translucent texture at the section cut so it looks like water"): the
  snow is drawn as a solid, from its top down to the ground, and each pond's and channel's water as a body down to
  the ground under it. A section, work area or plan cuts them like hardscape, and the cut face shows the snow's
  texture or the water's translucent look. A cut through a solid that crosses both the section line and its end
  (the snow over the whole site) is now closed at the corner where they meet; before, no face was made.
- **Snow beside the paving slopes down to its edge** (Fen: "snow piled around hardscape has jagged edges, it should
  slope down to the edge of hardscape"): the snow's edge is the hardscape's own outline, not the 3 ft cells' steps,
  and the pile falls to nothing at the paving at the piles' 1.5:1 side slope.
- **Show the rest, beyond the line only** (Fen: "it should only show it on the other side of the section line to a
  certain depth on the other side, that has an input. Not everywhere else"): a section's Show the rest has **Its
  depth** (50 ft by default). What the cut takes away is drawn faintly only on the far side of the line, that far,
  between the line's two ends.
- **Refresh works out the water** (Fen: "Rather than having to click 'work out the water' once its made can Refresh
  just 'work out the water'?"): the drawn ponds at every Refresh when there are any; the whole site at every Refresh
  once it has been worked out (it takes longer). Not while Water is switched off. The buttons stay, for working it
  out without a Refresh.
- **Snow on roofs and trees** (Fen: "I dont see any snow piling on roofs or tree"): every building's roofs now carry
  a layer of snow as deep as on open ground that day, less on steeper roofs and none past 50° (where it slides
  off), cut by sections like the rest. Plants and buildings whiten on their upward faces through any of their
  materials: a Principled, Diffuse or Translucent shader, its own or inside a node group, or one with no nodes.
  0.97.0 only reached a Principled shader at a material's top level, which plant libraries often don't have. The
  whitening now starts on gentler slopes, so branch tops and sloping needles hold some. Trees get no layer of their
  own: one on every branch would be heavy for thousands of plants. Snow-laden models (as Botaniq has) in the
  plant library's model slots would be the next step.
- Tested on made-up ground, a made-up house and made-up materials. Not tried: Fen's projects, his plant library's
  materials, a real window or a render.

## 0.97.0: Water drawn as water, snow on roofs and trees, the season's slider, compound coordinate systems
From Fen's feedback on 0.96.0 (261219, with four screenshots and a New Project error):
- **New Project with a compound coordinate system** (Fen's error: "CRS NAD83(NSRS2007) / Massachusetts Mainland
  (ftUS) + NAVD88 height (ftUS) has no EPSG code"): a map projection with a height system has no single EPSG code.
  Ridge now uses the map projection's (here EPSG:3586) and notes in the log that the height system was set aside;
  heights are read as the DEM gives them.
- **Snow in summer** (Fen: "Snow doesn't melt when I slide to the summer"; "its also still not being cut by sections
  ... when the slider makes it isnt"): with a work area or section on, the view showed the cut copy of the snow,
  and when the season moved, the snow under it was drawn again but the copy wasn't. Now anything drawn again on its
  own (the snow, the water, a planting area's ground) is cut again at once.
- **Everything is cut by plans, work areas and sections** (Fen: "the water isnt cut by the section / work area. Just a
  reminder of the rule. Everything should be cut by the plans, work areas, sections. Please add this to your
  tests"): the cut remembered what it had cut by each object's name and size. Water or snow drawn again had the same
  names and sizes (even the freed mesh's place in memory), so it was taken as already cut and left whole. Anything
  drawn again on its own now has the cut made afresh. A new test draws the water (ponds and channels) and the snow
  again under a work area, a plan and a section, and checks nothing shows outside.
- **Snow on roofs and trees** (Fen: "snow piling on trees and homes and things, not just the terrain. Is that
  possible simply?"): yes, in Blender. Every plant's and building's material is whitened where it faces the sky
  (roofs, an evergreen's crown, the tops of branches), as much as the snow on open ground that day (fully at 3 in
  or more), none in summer. It is drawn by the materials: there is no depth on a roof.
- **The Ridge caret** (Fen: "could season be a slider like the years slide? Each taking half the alloted space?"):
  Year and the Season slider (its day on its face) share the row half and half, in both apps.
- **The seasons' materials back in Bio › Seasons** (Fen: "They should stay in the bio > seasons, and the material
  selections should be updated to material selections vs the ridge only"): The ground through the year has a
  material for each season, chosen from Ridge's textures or the .blend's own materials. Terrain › Texture keeps None,
  Material (its one material) and By the season (pointing to Bio › Seasons).
- **Geo › Water** (Fen: "each 'type' of water needs to have an eye ... The mesh that makes up the water is blocky
  towards the edges. The drainage channels are just little pipes ... it would overflow and fill the space of the
  actual channel. When I try to use the can to delete one ... it doesnt delete ... more like a pulldown for the whole
  site or drawn, and only drawn has a list"):
  - **Water from**: The whole site or Drawn ponds. The whole site has its lines and Work out the whole site; the
    drawn ponds have the list, each with an **eye**. Only the one chosen is drawn, so the drawn ponds no longer hide
    under the whole site's water.
  - **The bin** removes a pond and its water from the view (its water, worked out before, stayed drawn).
  - **Shores**: a pond's water ends where its level meets the ground, following the ground's contour instead of the
    2 ft cells' steps.
  - **Channels**: what flows on is drawn as water filling its channel bank to bank. At each step down its way, the
    ground's cross-section is filled to the depth that carries the flow's peak (Manning's equation, a grassed
    channel; the peak from the flow's volume by NRCS's triangular hydrograph, Tc by Kirpich, at least 10 minutes).
    Where the ground has no banks, the water spreads only as wide as a stream carrying that flow (about 2.5 × √(flow)
    ft wide), its edges coming down to the ground. QGIS draws the channels in the water layer, each with its peak
    flow, and keeps the flow lines.
- **QGIS's panel narrows freely** (Fen: "the Ridge menu cannot be resized smaller than this, it needs to be fully
  resizable"): the panel no longer asks for its contents' width. What doesn't fit scrolls sideways. Fen's screenshot
  did not reach the build. QGIS 3.34 (Qt 5) shrank before this too, so the change is aimed at Qt 6; it was not tried
  in QGIS 4.
- Tested on made-up ground (a slope with two bowls: round shores, a channel wider and deeper for a bigger flow) and
  made-up materials. Not tried: Fen's projects, QGIS 4, a real window, how the snow on roofs and trees looks in a
  render.

## 0.96.0: The whole site's water, cuts through snow and water, Blender materials, the Ridge caret's rows
From Fen's feedback on 0.95.0 (261219, with his diagnostics and three screenshots):
- **A pond that said "worked out" but showed no water** (Fen: "Is it working?"): its outline, drawn past the bank,
  took the lowest cell inside it, which was outside the basin. A pond now finds the deepest low spot inside its
  outline, wherever it is drawn.
- **Geo › Water › The whole site** (Fen: "just have a water source, and it naturally fills up and spills out"): the
  list's first row. **Work out the whole site** lets the design storm fall on every cell; every low spot fills from
  its own catchment and, once full, spills downhill into the next one or off the site, with nothing drawn by hand.
  Low spots smaller than 50 sq ft or shallower than 0.1 ft are left out. Drawn like the ponds (surfaces at their
  levels, flow lines). On made-up ground: two bowls on a slope hold a 3 in storm each; a 60 in storm fills the upper
  one, which spills into the lower one. (A 1 in storm makes no runoff on the made-up soil: TR-55 soaks the first
  inch and a quarter into it.)
- **Water's switch** (Fen: "Water needs a check box"): Geo › Water's caret has one, as the other sections do, for
  the water and its flow lines.
- **Snow, water and textured ground are cut by the section** (Fen: "snow should be cut with section like soils").
  A section's options have **Show the rest** with its **opacity**: what is beyond the cut stays, faint (20% by
  default).
- **Blender's list adds land in their lists** (Fen: "the 'draw a curve first' option ... never connects to the
  hardscape list ... check that in all lists the add in blender options are working"): Hardscape's + now has
  **Draw a linear hardscape (a path), with dimensions**, which goes straight into the list and is picked; every +
  that draws or takes a shape was checked the same way (hardscape, planting areas, analyses, Areas, Alignments,
  plans, ponds, snow pile areas, work areas).
- **Terrain › Texture: None, Material, By the season** (Fen: "lean on Blender materials ... each season a
  material"; "are materials easy to make sure they are scaled"):
  - **Material** chooses one material: Ridge's textures are offered ready-made, at their real size; any material
    of the .blend can be chosen too, used as it is. The terrain gets a UV map in metres ("Ridge metres"), so a
    material of your own mapped by UV keeps its real size.
  - **By the season** has a material for each season (green-up, leaf fall, dormant, the thaw), from its day in
    Bio › Seasons. Ridge's textures blend into the next over two weeks; a material of your own switches on its
    day.
  - The terrain material chosen before (Advanced's Material) is still used until a look is chosen here.
- **The repeats broken up** (Fen: "the material tiling repeats and looks artificial"): the ground is cut into two
  overlapping layers of patches, each about one and a half repeats across. In each patch the texture is shifted and
  turned at random. Each map is read once per layer, and the two layers are weighed by how far a point is from each
  layer's patch edges, so neither a seam nor a grid of repeats shows (a test image's repeats, rendered before and
  after, sent with this build). Where the layers blend, a feature can show twice, faintly. **Break up the repeats**
  (Terrain, and Lib › Textures) turns it off.
- **The Ridge caret** (Fen: "move section and work area to the next line, and add plan. And where they were, on
  the other half of the years row, add a seasons row"): in both apps, **Year** and the **Season**'s day share a
  row, and **Section**, **Work Area** and **Plan** have the next row. A season typed there moves the plants, the
  snow and the terrain's look.
- **The Seasons panel no longer works the snow out when it is drawn**: Fen's log showed 0.3 s each redraw. It shows
  what the view worked out.
- Tested on made-up ground and made-up texture images. Not tried: Fen's projects, a real window, how the broken-up
  repeats look in a render.

## 0.95.0: Water, SWMM, snow and photo-real textures
- **Geo › Water** (Fen 261218: "if we have a pond with an outlet, being able to model water filling the pond, then
  seeing at what point and how it would flow down out of the drainage"; "Water can be under Geo as a new carrot"):
  a list of ponds (drawn round, or from what is selected). **Work out the water** finds each pond's low spot on the
  ground of the state shown (2 ft cells over the project area), **where it spills** (its lowest bank, at what
  elevation, holding how much), its **storage table** (area and volume at each level), the **design storm's** level
  (the Wetness Index's storm running off its catchment, by the soils' and hardscape's curve numbers), its **outlet**
  (an orifice or a weir at an invert: the water above it leaves by it), and **where the water goes**: down the
  steepest way into the pond below, or into any low spot, which fills and spills in its turn. Both apps draw each
  pond's water as a flat surface at its level and the flow lines (QGIS: two layers, the water labelled with its
  level). Not animated. On made-up ground: two bowls on a slope, the upper one filling, spilling on its downhill
  side and running into the lower one.
- **Run SWMM** (Fen: "Also SWMM now"): Ridge writes the ponds as an EPA SWMM model (each pond's catchment, its
  storage table, its outlet and its bank as a weir; the storm spread over 24 hours by NRCS Type III or II), runs it
  with pyswmm and shows each pond's highest water and when, its outlet's peak flow and whether it overflows its
  bank. The model is kept in the project's cache folder for EPA SWMM itself. pyswmm comes with Ridge for Blender
  (Apple Silicon Macs, Windows, Linux) and is installed into QGIS's Ridge dependencies; with no build for this
  computer (an Intel Mac), Run SWMM keeps the model and says so. SWMM's runoff is a little more than Ridge's own
  (its curve number method soaks the rain in over time): on the made-up ground both end at the same place.
- **Bio › Seasons › Snow** (Fen: "Re snow, also amazing, can you build?"): Show snow draws the snow on the season's
  day (Timeline): Blender as a white surface over the ground, QGIS as a depth map. **Get winter weather (Daymet)**
  fetches the site's last ten winters from Oak Ridge National Laboratory (it sends only the site's latitude and
  longitude, only when pressed) and keeps each day's median; or type the first snow, the melt and the deepest.
  On the site it is deeper or shallower by the **sun** (a slope facing it holds less; steep slopes shed it), the
  **canopy** (less under evergreens) and the **wind** (scoured in the open, drifted in the lee of banks, walls,
  buildings and evergreens, from the winter wind's direction). **Hardscape is cleared** (Fen: "we can assume that
  any hardscape would be shoveled or plowed") **and its snow piled beside it** on the soft ground, a bank up to 3 to
  5 ft high (4 by default) that spreads wider when there's more, or, optionally, **on pile areas you draw** (the
  list's +).
- **Lib › Textures** (Fen: "Re textures, great can you build?"): 18 photo-real textures from Poly Haven (CC0: free
  to use and share, no credit needed): lawn, meadow, dormant grass, leaf litter, forest floor, soil, mud, mulch,
  snow, concrete, pavers, brick, asphalt, gravel, stone dust, slate, cobblestone and decking. Each is downloaded the
  first time it is used (about 4 MB at 1K) into the office library's Textures folder, so the office shares one copy.
  Used (drawn in Blender's Material and Rendered views, at their real size):
  - **Terrain › Texture**: one look, or **By the season**: lawn from green-up, leaf litter from leaf fall, dormant
    grass from dormancy and mud at the thaw (their dates and looks in Bio › Seasons › The ground through the year),
    each blending into the next over two weeks, following the season slider;
  - each **planting area's** ground and each **hardscape's** top (a Texture field in their options);
  - **the snow**.
- Tested on made-up ground and made-up texture images; the downloads (Poly Haven, Daymet) were tried for real once
  each. Not tried: Fen's projects, a real window, a real SWMM study against another program's results.

## 0.94.0: Import an IFC
- **General › Import › IFC › Import an IFC…** (Fen 261218: "under General under export at the bottom we can have
  Import, and for now just import IFCs? Id be curious how their categories land into ridge"), after a colleague's
  files from buildingSMART's Certification-datasets would not open in Ridge. The IFC is brought into the open
  project, and a report under the button lists each category of element in it, how many, and where it went:
  - **trees and shrubs** become Ridge plants (one species per name, its height and spread from the file, each on
    the ground where its trunk is), editable as any other; imported again, none are added twice;
  - **everything else** (walls, slabs, roofs' parts, a bridge, pipes, signs, lawns, soil and the other ground
    shapes) is the file linked as one model in Structures, as an architect's building is, its layers shown or hidden
    there, never copied or changed;
  - grass, lawns and verges, which IFC calls vegetation, stay ground (linked), and things smaller than a foot
    (the apples on buildingSMART's apple trees) are not plants of their own.
  - A file with no map position, or one whose map position is in another coordinate system (buildingSMART's are in
    New Zealand's UTM zone), is put at the property's centre and said; move it in Structures.
- **An IFC no Ridge made is never opened as a Ridge project**: opening one says so in words and points to Import
  (until now: "Entity with name 'IfcCartesianPointList3D' not found", "need at least one array to concatenate"
  or "tuple index out of range", and Ridge would have written its own phases into the file).
- **Linked models in millimetres drawn at their true size**: a map position whose Scale turns millimetres into
  metres (0.001) was applied on top of the unit Ridge had already turned to metres, so the model came in a thousand
  times too small. Linked files with no Scale, or in the map's own unit, are as before.
- buildingSMART's 35 files (IFC2X3, IFC4, IFC4.3): all brought in. The Infra-Landscaping file, for one: 7 trees as
  plants (2 species), its grass, soil, river and underground shapes, signs and posts linked; 3.5 s.

## 0.93.0: Solar Clearing
- **Bio › Clearing, a clearing of the Solar kind** (Fen 261217: "place a polygon onto the terrain, and then assign a how
  much sun I want there from what month to month. And then the sun position and ridge would calculate what trees need
  to be cut down to get that sun to that spot. The trees could either be actual plants, or a point cloud that has tree
  ids assigned"). Its options: From and To (months), Hours of sun (direct sun a day; Fen: "Hours of direct sun in a
  day"), **Work out the trees to cut**, what it found (each month's hours now and with the trees cut, how much of it
  has the hours) and a button for each tree in the way, the most sun first: **Cut** or **Kept**, one click turns it.
- **Leaves** (Fen: "Leaves can be taken into account, surprise me"): a crown in leaf lets a tenth of the sun through,
  a deciduous one out of leaf (by its species' Leaf out and Leaf fall) six tenths, so a winter-only clearing may need
  fewer trees cut than a summer one. Trees grow: each is taken at its size at the clearing's phase.
- **Whole trees** (Fen: "Cut whole trees for now"), **of any earlier phase** (Fen: "if its in proposed, should be able
  to clear existing trees"): an Existing tree cut by a Proposed clearing is removed in Proposed and still stands in
  Existing. **Trees off the property** (Fen: "Yes") are listed, never ticked by Ridge; tick one to cut it.
- **Point clouds with Ridge Points' TreeID** (contract 5): a cut tree's points are left out from the clearing's phase
  on, in both apps (QGIS by a filter on the layer, no copy of the scan). A tree that was brought in as a plant is that
  plant.
- The site's latitude is the project's (IfcSite); grid north is taken as true north, and the sun's hours are solar
  time. Ground that hides the sun is said, never cut.

## 0.92.0: a finer band of natural ground beside the design; baseline contours from the DEM or a line layer
- **Terrain Precision › Band beside the design** (Fen 261217: "lets build in a finer band of natural ground beside the
  design"): with Meshed once, the natural ground within this width of what a phase's operations shape is held as near
  the survey as the Graded ground tolerance: the DEM's own cells (every other one at most) are added where the ground
  misses them by more, and the band meshed at that tolerance. Only where the phase starts from the survey itself,
  never over ground an earlier phase graded, and never where an operation moved the ground. 15 ft for a new project,
  off (0) for one made before; a change grades again at Refresh. On the test site (a shallow pad, Graded ground
  tolerance 0.05 ft): the natural ground beside the pad nearer the survey, with more triangles there. **On Site A it
  does nothing** (15 ft: no points added, 7,460 triangles against 7,452, Refresh 8.5 s against 8.1 s): its Proposed
  phase starts from the Existing phase's ground, which is the engineer's survey TIN, and the DEM's points are never put
  over ground an earlier phase made (they would undo the survey there). Holding that ground finer needs the earlier
  phase's own source (the survey's lines), not built. The wall bench's file has it off.
- **New Contours › Baseline contours, two more sources** (Fen 261217: "the baseline contours taken from linework (or a
  TIN, or starting DEM contours, selectable)"): **The DEM's own contours** (cut from the survey's cells in the project
  area at the contours' interval, never from a mesh), and **a line layer brought in as context** whose lines are each
  at one height, by their Z or a number field named for an elevation (ELEV, Elevation, Contour, Z, Height, Level).
  Used by New Contours and the DXF export as 0.88's survey lines are. A linked CAD drawing keeps no heights in Ridge, so
  it can't be a baseline: bring the engineer's contours in as context, with their Z, for that.

## 0.91.0: the Views tab, search, the pop-up menu and Click for options in both apps; buildings moved in QGIS
- **A Views tab beside General** (Fen 261217: "split out the following panels under General to a panel next to
  general"; "Views is good"): Sections, Plans, Work Area, Labels and Context. Point Clouds stays in General.
- **The tab that needs attention** (Fen 261217: "If the 'needs attention' warning is up at the top, can the text of the
  tab that the attention is needed under be bold?"): QGIS draws its name bold; Blender, which draws no bold words, in
  its alert color. So far what needs attention is always in General (a recovery, or Working Together's warnings).
- **Search, under Year / Section / Work Area**, both apps (Fen 261217: "a search bar ... that could search for features
  and bring up a list below if found, and then clicking the items brings you to it"): sections and settings by
  their names, then by what their hover text says (Terrain Precision's settings too: "smoothing" finds Smoothing).
  QGIS opens its tab and caret, scrolls to it and marks it a moment; Blender shows its tab and opens the section by
  the mouse (Blender's side panel can't be scrolled to).
- **The pop-up menu, Ctrl+Shift+R, works in QGIS** (Fen 261217: "nothing in QGIS"): its shortcut was registered but
  never put on a window, so it never fired. Both apps: the tabs, then a tab's sections; one opens it.
- **Click for options, Ctrl+Shift+T, both apps** (until now Ctrl+Alt+H, a switch; Fen 261217: "Doesnt need a toggle";
  "Right clicking or any other key or esc stops it"): the key starts it, the cursor a question mark (Blender: its
  eyedropper, having no question mark); a click on anything Ridge drew shows its settings by the cursor; a right
  click, Esc or any other key ends it. Blender's was a switch on all the time (0.79.0's "HUD on by default"): now its
  key starts it, as in QGIS. Not tried in a real window: whether Ctrl+Shift+T is taken in Blender's 3D View by
  anything else (its default keys can't be read without one).
- **Interface**: the Pop-up menu and Click for options each a caret of its own, with its key and a sentence on what it
  does; the HUD and Lines a sentence each too.
- **Structures › Show IFC outline**, under Label structures, on to start (Fen 261217: "When I cut a plan with a
  building in it ... I also see the IFC outline around it"): QGIS's Buildings layer drawn or not, its labels kept.
  Blender draws no outline: it has no such switch.
- **Buildings moved in QGIS** (Fen 261217: "I also cant move a building in QGIS, the layer is locked"): the Buildings
  layer can be edited; an outline moved or turned there moves and turns the whole building at Refresh
  (`structures.move`: a linked architect's building by its Shift and Turn; any other by its parts' placements, its
  windows and doors with their walls). A reshaped, new or deleted outline is said and left. **Blender's G and R move
  any building** now, not only a linked one (its vertical move is a linked building's only).

## 0.90.0: Holds its ground beside a wall; new projects' Terrain Precision; Cumulative meshing; errors kept
- **Holds its ground beside a retaining wall** (Fen 261217, 0.89.1: the Pickleball Path's paving still crumpled with
  it on). Of the 26 sq ft off its design on Site A, 0.89 put back the 9 the court had graded over and left the 17
  whose last mover was the retaining wall, graded last: it never held "a retaining wall's own ground", and that was
  all the ground a wall regrades (77,406 sq ft on Site A), though the paving is 4.2 ft from the wall's line. Now only
  ground within half the wall's thickness, its toe or heel and a foot of its line is the wall's own; the rest is
  held, and the wall is named in the warning like any other operation. Site A: all 26 sq ft back on the path's
  design, none left off it.
- **New projects' Terrain Precision** (Fen 261217, his screenshot, smoothing corrected after): Quality TIN in every
  zone; the project area Draft 0.20 ft and Exact 0.10 ft, smoothing 0; the property 0.50 ft, smoothing 1 ft, buffer
  0; the surroundings 1.00 ft, smoothing 2 ft (the New project dialog starts at these); Graded ground Meshed once.
  Existing files keep what they have; this computer's own defaults (Use these as my defaults) still win.
- **Graded ground: Meshed once first, the old way named Cumulative meshing** (Fen 261217: "change the name of 'as the
  operation leave it' to 'Cumulative meshing', and reorder the pulldown so that Meshed Once is at the top"). A file
  with no Graded ground stored stays Cumulative meshing, so nothing is regraded for the rename.
- **The click tool left on the map after Update from zip** (Fen's traceback, QGIS 4.4, 0.89.1: Esc on the map gave
  "wrapped C/C++ object of type QToolButton has been deleted"). The old panel's click tool stayed the map's tool after
  the plugin was reloaded. It leaves the map with the panel now, and a tool whose panel is gone steps aside.
- **Ridge keeps the Python errors QGIS shows** (Fen 261217: "lets have ridge catch python errors too just in
  case"): an error in Ridge's code is written with its whole traceback to the rolling diagnostics file, and Copy
  diagnostics ends with the last few ("Python errors"). QGIS still shows it as before.
- **A layer added to Ridge that nothing can be read from is kept, and said** (Fen 261217: "When I add a Scratch
  layer in QGIS and then add it to ridge, it never comes through, it disappears"). Not reproduced: scratch layers of
  points, lines and polygons, filled or drawn in after, all came through in the tests. Until now a layer nothing was
  read from was still removed, without a word; now it stays, a message says what it was (its kind, shapes, how many,
  its coordinate system, whether being edited), and Copy diagnostics has the same line for every layer added.
- **Context › + › New context layer…** in QGIS (Fen 261217: "an option to just make a new context layer directly in
  ridge"): its name and kind (points, lines, polygons); it is made in the Ridge group, being edited; once its edits
  are saved it is a context layer of the project, with no question asked. (+ also keeps Add the layer selected.)
- **Blender: "KeyError: ... key "position" not found" at opening and Refresh, and the buildings missing from
  Structures** (Fen 261217, 0.89.0, Blender 5.3, Site D). A point cloud with every point left out of the view (its
  trees drawn apart, the rest culled) is a point cloud of no points, and Blender gives such a cloud no positions at
  all; Ridge stopped there, and the rest of the view (the buildings among it) was never drawn. A cloud of no points
  is drawn empty now, and one cloud that can't be drawn never stops the rest.
- **A view not drawn whole reads nothing as added** (the same report: "Edits not refreshed: 80 added"). What Ridge
  had drawn and not yet taken back was read as the user's new objects, which Refresh or Save would have written into
  the IFC. Until the view is drawn whole, nothing in it is read as added (said in the log).
- Not tested in a real window or on a Mac: the + menu, the message, the click tool after a real Update from zip.

## 0.89.1: a hover text on every input
- **Every input says what it does when hovered** (Fen 261217: "check all existing hover info tool tips to every
  single input, and add tool tips for anything that doesnt have. The idea is a quick sentence what it does and a
  concise description of what each option does"). Looked at: the 314 option fields both apps draw from `panel.py`,
  the buttons under a row's settings, every widget of the QGIS panel as it is really built, QGIS's dialogs, and
  every Ridge property and operator in Blender. Most had one. Written: the fields with none (a layer's thickness,
  Balance within box's two buttons, a phase's Starts from); about 25 dropdowns and short texts rewritten to say
  what each choice does (Show, Type, Dashes, Units, Pattern, Regrade, a Planting Area's Status, Side, Falls to the
  …); 22 buttons that only repeated their own label (the office library's, LandFX's, Run analysis, Export report,
  New seed, Stop the performance test …); 18 inputs of QGIS's New project, Add survey, phase and layer dialogs; the
  season's date and the assemblies' filter in QGIS; Blender's HUD switch and height, a line's weight, a soil key's
  color, the assemblies' For, and the add-on's own preference.
- **Tests that keep it so**: `core/tests/test_0891_core.py` (every field, every button's action),
  `qgis/tests/test_0891_qgis.py` (every button, box, pulldown and slider of the built panel),
  `blender/tests/test_0891_blender.py` (every `ridge_` property drawn and every `RIDGE_OT_` operator).
- Texts only: nothing about how Ridge works changed. Not run in full: the three new tests, the core suite's panel
  tests, `check_docs` and the lint.

## 0.89.0: paving and the operations that grade over it; the analyses read every DEM cell; no Grid Area on TIN ground
- **Paving graded over by a later operation is said** (Fen 261217, the crumpled paving on Site A: "is there
  anything that can be done such that one hardscape option doesnt interfere with another, or ... the hardscape cuts
  a retaining wall up or down rather than being distored like that?"). Measured there first: the Pickleball Path's
  paving ends up to 0.8 ft above the court it runs into, and the court is graded after the path; 18 sq ft more of
  it is the ground of the retaining wall graded after both. Paving that follows an Alignment or an Area takes its
  top from that design where the ground still holds it, and from the ground elsewhere, so it bent down to the
  court. Now, under the paving's settings and as its row's warning in the Hardscape list: how much of it is off its
  design, by how far, above or below, and which operations later in the list graded there (only one that really
  moved the ground there is named, read from the terrain step by step). Kept with the file, so it is said when the
  project is opened. A retaining wall's own ground is said apart, without a warning.
- **Hardscape › Holds its ground** (a checkbox on a paving that follows an Alignment or an Area, off by default):
  the ground under the paving is put back to the design it follows after the operations later in the list, the
  ground beside it left as they made it, with a step half a foot wide between; the note says how high the step is
  and suggests matching the heights or a retaining wall. Never across a retaining wall's own ground. On Site A:
  the path's paving whole again, 336 triangles more, Refresh 2 s.
- **Not in this build: a retaining wall offered along that step** (to be worked out with Fen).
- **The analyses read every DEM cell whatever the mesh** (issue #68, found at 0.87.0). The comparison of two
  terrains behind Cut and Fill by Elevation, Floodplain storage and the soils' "what the grading cuts, by horizon"
  took a tile at the DEM's cells only for a Grid; on a TIN mesh, at the stored tile's own points, each counted as
  one cell (on the test site 1,711 points where a Grid read 50,773). Both terrains are read at every DEM cell now,
  as cut and fill per operation has been since 0.77; of a tile meshed afresh only the cells where the ground
  really changed (by more than the mesh's tolerance, and two cells round them) are counted, as there.
- **An Area whose Mesh is Grid graded little or nothing on TIN ground, and said nothing** (found behind #68; Fen
  261217: "I want to make sure grid is not being defaulted to anywhere ... Please keep an eye for wherever the grid
  is being used and fix that"). Mesh: Grid gives the ground's own points new heights; a Quality TIN has few. A pad
  30 ft square cut 4 ft into the test site left its base up to 8 ft off. Where the ground is not a grid of points
  such an Area is built Sharp now, and says so beside it. (New Areas have been Sharp since 0.9; this is the Mesh
  option under an Area's Advanced, and files from before.)

## 0.88.0: Baseline contours
- **New Contours › Baseline contours** (Fen 261217: "if we export to DXF we'll be trying to match new contours
  directly back to the survey contours that came from the engineer"; "establish like base or existing contours as a
  baseline ... or point to a specific input layer like a survey"): the existing contours new ones are measured from
  and tied into. **The From terrain's own contours** (as until now), or **a survey's own lines**: any TIN operation
  whose break lines are contours (each at one height) is offered by name. Kept with the project.
- **With a survey's own lines chosen**, inside the ground they cover: the existing contours ARE those lines, in the
  DXF too, written as they were drawn and never cut again from the mesh; a new contour is the design's contour where
  the ground changed, and each end of it is brought onto the survey's line of its height (within 15 ft). Draft and
  Exact tie in alike.
- **Why, measured on Site A.** Contours cut from the existing ground's mesh, against the engineer's own lines inside
  the survey: half their points within 0.26 ft in Exact (tolerance 0.25 ft), 0.77 ft in Draft, 0.18 ft at a
  tolerance of 0.10 ft; nine in ten within 1.3, 3.5 and 0.9 ft; the furthest 11 to 14 ft off whatever the tolerance.
  New contours' ends lying on the engineer's line of their height:

  | | As until now | Baseline: the survey's own lines |
  |---|---|---|
  | Exact | 6 % (half within 0.44 ft, the furthest 12 ft off) | **98 %** |
  | Draft | 0 % (half within 1.26 ft, the furthest 10 ft off) | **97 %** |

  The one or two left are further than 15 ft from any survey line of their height, and are left where they are.
- **A triangle missing where graded tiles meet the ground beside them** (Fen 261217, 0.86 with Meshed once: "a
  triangle out to the side that missing from the terrain ... you can tell its missing because of the shadow"). The
  stored ground was whole (checked on Site A: every tile covers what it did). The coarser ground's edge along that
  line was given a point every typical triangle of the graded side; meshed once the graded tiles' triangles are
  large while their outline keeps all its points, so the coarse edge stepped over some and a slit opened. It takes
  every point the graded edge has now (`background.clip_mesh`).
- **The ground's underside showing through steep ground** (Fen 261217: "the bottom cap terrain comes through the
  terrain in places ... where the terrain is steep"). The underside is a wide grid of points, each under the ground;
  between them it was held under the ground at four places a triangle, and a steep bank or a gully between those
  came up through it. It is held 1.5 ft under the ground at points 1.5 ft apart all over each triangle now
  (`ground_solid._underside`); only triangles a moved point belongs to are looked at again.
- Not in this build: a layer of contour lines that is no TIN operation's input as the baseline (the engineer's
  drawing linked as CAD): the survey has to be a TIN operation's lines for now.

## 0.87.0: Graded ground tolerance; no grid for a new project; a species' row sets its plants
- **Terrain Precision › Graded ground tolerance** (Fen 261217: "Can we have another setting for that as I think that
  will want to be much higher resolution"): how near the design the ground your operations shape is held, in every
  phase after Existing. TIN operations are meshed to it, and Meshed once keeps designed ground within it. Not set
  ("as the project area"): as until now. In the Existing phase the operations build the ground as surveyed, so a
  survey's TIN keeps the project area's tolerance.
- **What it does on Site A, and what it does not** (Exact, Meshed once): at 0.10 ft and 0.05 ft the graded ground
  gains about 40 and 550 triangles of 15,286: its TIN operations in Proposed are small. The blocky ground Fen saw
  beside the grading is the natural ground there, which comes from the phase before (the survey's TIN, at the
  project area's 0.25 ft). The setting for that today is the project area's own Exact tolerance: at 0.10 ft, 41,289
  graded triangles for 15,286, Refresh 13.9 s for 10.8 s. A finer band only beside the design needs the phase
  before refined there with the tile seams kept: proposed, not built.
- **Where a grid is still used** (Fen 261217: "I want to make sure grid is not being defaulted to anywhere"):
  - *A new project's zones*: were Grid; **now Quality TIN**, in every zone, Draft and Exact, written when the
    project is made (unless "my defaults" on this computer name a mesh).
  - *A file made before 0.87 with no mesh chosen*: still read as Grid, as it was built; Terrain Precision shows it,
    and changing it rebuilds at Refresh. (Reading it as anything else would rebuild its ground unasked.)
  - *An operation's own Mesh option*, "Grid (DEM cells)": a choice in its options, never the default (Sharp).
  - *A tile an operation cannot build Sharp*: graded as a Grid there, and said on the operation.
  - *TIN operations in Exact*: not a grid, but read at the DEM's cells (0.82), so their points sit on the cells'
    lattice: the "grid" patch Fen saw. Their own triangles, cleaned by Meshed once, were measured as the other
    way: 35,972 graded triangles and a 28 s Refresh on Site A for 15,286 and 11 s: not made the way.
- **Bio › Planting: a species' row sets how all its plants were planted** (Fen 261217: "species might be planted in
  runs where all those settings would be the same"): Planted as, planted height, width and age, planted on, ground
  treatment and radius, as on one plant. Each shows its species' value in grey where none of the plants has its own,
  "(its plants')" where all have the same, "(mixed)" where they differ; setting it sets it for every plant of the
  species in the list; × takes them all back.
- In the Existing phase Meshed once holds all the ground to the project area's tolerance (until now 0.03 ft where
  an operation had shaped it, which kept a survey's TIN almost whole).

## 0.86.0: Graded ground, "Meshed once, quality" (a trial)
- **A third choice of Graded ground: Meshed once, quality**, with **Longest edge** (15 ft) beside it (Fen 261217:
  "the Civil 3D solution sounds interesting, can we integrate that?"; "Very curious about 3"). After meshing once,
  points are added: along a design's long straight edges, none left longer than Longest edge (Civil 3D's
  supplementing distance), and where a triangle is still thin (an angle under 15°), as Ruppert's refinement does;
  never on an area's outline, never closer than half a foot, at most a quarter more points.
- **What it gives, measured on Site A** (Quality TIN; "ordinary slivers": an angle under 10°, and no narrow strip):

  | | As the operations leave it | Meshed once | Meshed once, quality |
  |---|---|---|---|
  | Exact: graded triangles | 19,292 | 15,286 | 19,544 |
  | Exact: ordinary slivers | 613 | 493 | 341 |
  | Draft: graded triangles | 8,989 | 5,981 | 9,549 |
  | Draft: ordinary slivers | 427 | 337 | 563 |

  A few fewer slivers in Exact for a quarter more triangles; none fewer in Draft. **Meshed once is the one to use;
  quality is there to look at**, and its hover text says so. Wall bench with it: the ground at the wall's faces as
  before, 11 slivers by the wall (61 as the operations leave it), every tile edge meeting.
- **Why so little more can be had** (looked into for this build): of the thin triangles Meshed once leaves on
  Site A, half lie in strips under a foot wide between two lines side by side (a paving's edge by a rail, a wall's
  two faces), a third in strips 1 to 3 ft wide, one in seven on an area's outline, which keeps its points. A long
  narrow strip split by one diagonal is as good as it gets: points would only make it thousands of small triangles.
  Where two design lines meet at a sharp angle no method cures the triangles between them.
- **Paving and the ground under it**: with Meshed once the hardscape's second cut leaves nothing behind where it
  does not matter (the points on hardscape edges on Site A: 1,214 to about 150 to 250; an edge across a flat face is
  dropped again, an edge that is a crease is kept), so no separate switch was made for it.
- **Blender: Save, then Ctrl+Z, could bring Blender down** on a project with no soils (found by the full runs of
  0.85 and 0.86; there since before 0.84). Each Refresh made an empty "Soils" folder and took it away again, a new
  one each time; Save refreshes without a step of Blender's own, and the next Undo put back a scene that still
  pointed at the folder taken away. No folder is made now when there are no soils, and a test holds a Refresh with
  nothing to draw to making nothing again (`blender/tests/test_086_blender.py`).
- Tried and left out: letting the natural ground's own edges go, to be joined again by Delaunay (486 slivers
  against 493: nothing gained).
- Draft's own ways (coarser rails, TINs read at the tile's points) are as they were: for Fen's comparison first.

## 0.85.0: Graded ground, a choice; the notches along paving
- **Terrain Precision › Graded ground** (Fen 261217: "if we can add the options as pulldowns ... so that I can trial
  them side by side"): **As the operations leave it** (as until now, the default) or **Meshed once**. Meshed once
  is a last pass at Refresh: each graded area is taken whole, across the tile lines; its flat faces are found; every
  edge is thinned to where it bends; it is triangulated once. The operations grade exactly as before. Heights stay
  within the project area's tolerance (Fen: "a say 2" or 0.2' tolerance in the terrain [is] totally fine"), within
  0.03 ft on ground an operation shaped; edges within 0.02 ft in plan. Draft and Exact do it the same way, each at
  its own tolerance. A note under the pulldown says what it did; an area it could not mesh within the tolerance is
  left as it was, and said. Measured on Site A (Quality TIN):

  | | Exact | Draft |
  |---|---|---|
  | Thin triangles (an angle under 10°) | 3,118 to 1,060 | 2,255 to 663 |
  | Thin ones within 10 ft of hardscape | 2,181 to 372 | 1,784 to 327 |
  | Graded triangles | 19,292 to 15,286 | 8,989 to 5,981 |
  | Refresh | 10.0 to 10.5 s | 6.0 to 7.5 s |

  Every tile edge still meets its neighbour in Exact (Draft's 26 that do not are there with or without it); cut and
  fill unchanged; by the retaining wall 61 slivers to 14, the ground at its faces as before.
- **The dark notches along a paving's edge** (Blender; Fen 261217: "a spot where some of the vertexs were deleted and
  its notching down"): the ground's edge along a paving took the height of the ground's nearest point outside it,
  far away in a mesh of few points. On Site A one edge point in twelve stood more than 0.1 ft off the ground, up to
  1 ft. Now the edge is on the ground.
- What Draft does differently from Exact, beside its settings (asked 261217): its ground is made from the DEM at each
  Refresh; rails are worked out at twice the spacing; a TIN operation is read at the tile's points; cut and fill are
  volumes only. These are as they were; Meshed once treats both modes alike.
- Not in this build: points added where triangles are still thin (where a design's edge meets natural ground), and
  paving that takes its operation's own edges without a second cut: 0.86.

## 0.84.0: arcs stay arcs
- **An arc drawn in QGIS stays an arc** (#48, Bas; Fen 261217: "its arc becomes a series of hundreds of vertexes. I
  would like to preserve the arc editability ... arc in QGIS and then Bezier in Blender"). The Areas and Alignments
  layers are curve layers now (QGIS makes them again once, at the first load): draw with Add Circular String (or
  Digitize with Curve), and the arc is kept as its two ends and the handles of the circle (an arc over 90° split
  in the middle), the way a Bezier drawn in Blender is kept. It is drawn back in QGIS as an arc, editable as one; in
  Blender as a Bezier; it is graded along the circle (within 0.03 % of its radius). An Area can have rounded ends.
- **A Bezier from Blender** that is no arc shows in QGIS as before, straight between its points, and keeps its
  handles when other points are moved there.
- Found while testing: QGIS writes "CompoundCurveZ" (no space) and Blender reads its points in single precision; an
  arc from QGIS would have been taken for an edit at every Refresh in Blender. Both handled, each with a test.

## 0.83.0: the plants' panels
- **Bio › Planting shows a plant's status and how it was planted** (Fen 261217: "only the status, and as planted
  settings should ever be in the Bio > Planting panel"): Status, its species (the pencil to Lib › Plants), Planted
  as, planted height, width and age, planted on, its ground. Each is its species' value in grey until set for this
  plant; then it is the plant's own, **green** (QGIS: green text; Blender: a green mark, its text can't be
  coloured), with × to take it back. A value of its species set for it before 0.83 is still shown, green.
- **Show: Edited plants**: only plants with a value of their own, their rows green (Blender: a green mark).
- **Lib › Plants lists Type ▸ Species**, as Planting does (one type open at a time; a search opens all); a type's
  row is its defaults (what its species take when they don't say). In Planting a type's row is its plants' status.
  The pencil beside a plant's species opens its type in Lib with it selected.
- **The office plant library at the top of Lib › Plants** (out of Bio › Planting).
- **Planting › Advanced** holds No two alike, Complex models and LandFX's import and export (Blender: No two alike
  and Complex models; QGIS has neither). **Place by clicking on the terrain just under the list** (Blender).
  **Show plant labels**: its label where the labels above are, its box beside it (Blender).
- Why the planted height, width and age seemed missing (screenshot 3): a species' row in Planting shows only its
  plants' status; they are a plant's own, in its row.

## 0.82.0: Quality TIN made right, no Apply button, performance test
- **TIN operations meshed as the zone says** (#67, option A; Fen 261216: "Those long triangles are killer"): in Exact
  a TIN's tiles are the project area's mesh of it (Quality TIN, Grid, …) within its tolerance, no longer its own
  triangles with every ground point inside them. Measured on Site A (Exact, Quality TIN), its graded tiles:
  **109,282 triangles to 19,292; thin ones (an angle under 10°) 48,396 to 3,118; thin on untouched ground beside the
  designs 4,339 to 425; Refresh 33 s to 11 s.** Contours on a TIN are now within the zone's tolerance of the survey's.
- **Hardscape edges cut into the ground only where it bends** (Fen 261217: "only making a bunch of points where the
  line isnt straight"): corners, and crossings where the ground under the edge bends more than 0.02 ft.
- **A design reaching into a tile between its few points is graded there** (found measuring: the slope stopped at a
  tile's edge and the tiles' edges disagreed). **Every tile edge meets its neighbour** (checked on Site A, every mesh).
- **No "Apply and rebuild terrain"**: Terrain Precision's settings (and the property and project area pickers) are
  kept when changed; **Refresh rebuilds a zone whose settings changed**, and a note under the zone says so until
  then.
- **Run performance test** at the bottom of Terrain Precision: every mesh, Draft and Exact, on a copy of the
  project as saved; Rebuild, Refresh, Refresh again, Triangles, 95% of DEM within, Zig-zags, Cut + fill; a table,
  Save as spreadsheet (CSV), each row in the diagnostics; Stop (QGIS) or Esc (Blender); lidar when ticked.
- **Isotropic adaptive without slivers at the tile seams** (Fen 261216: "does bad stuff at the seams"): the edge's
  points spaced as the inside is, the inside grown from them.
- **Blender crash toggling Sections and the Work Area** with a cloud shown as Mesh (Fen 261216, Blender 5.3, in
  Sample Nearest): its colours are sampled from its points made a mesh in the same evaluation.
- **Show boundaries** as grease-pencil strokes, orange and blue, thicker (QGIS thicker too).
- **Sections and Plans: Cut plants' edge on** to start (Fen 261217: no cut edge on trees).
- **New Contours: Show extent of grading** (the Limit of Grading switch, there too), both apps.
- **QGIS: paving drawn under contours, plants, entourage and objects** (Fen 261217: contours faint under paving).
- **Negative degrees and arithmetic in QGIS's number boxes** (Bas, #47: "-30", "90+45").
- Sun Shade's unload warning ("no attribute 'ssa'") gone. The made-up test site at an invented place; client sites
  named by code. A graded tile no longer fails where two lines all but cross (the shorter piece left out).
- **Wall bench** (Site A' wall, 9 Dec copy): slivers 117 to 61, steeper than 1:1 31 to 9, 99.9% within 0.208 ft
  (0.198); changes 10 ft or more from the wall at 243 points (at most 0.21 ft; 0.81: 102 at most 0.25), 15 ft or
  more at 26 (at most 0.09; 0.81: none), one at 36 ft (0.03): the TIN's tiles meshed again within the tolerance.
- **Measured, not built: the Work Area limiting Refresh** (#66): on Site A a Refresh is 0.9 s with nothing changed,
  2.0 s with the last operation changed, 6.3 s with the first; the rest of the 9 to 31 s seen on the Mac is drawing.

## 0.81.0: meshes, boundaries, cuts and plants
- **Three more meshes** for every zone (Fen 261217): **Grid (fitted diagonals)**, every cell, each square split along
  its more level diagonal (the diagonals follow the contours: `survey.fitted_grid`); **Triangular lattice**, points two
  cells apart, every other row shifted, then what the tolerance needs; **Isotropic adaptive**, points spaced by how
  the ground bends, near-equilateral triangles (`survey._isotropic_cells`). Each meets the tile beside it exactly.
- **Show boundaries** (top of Terrain Precision, off to start): the project area as tiled and the property with its
  buffer, outlined (Blender `zone_view`, QGIS `zone_bounds`).
- **Color by elevation** spans the site (property and project area), not the surroundings (on Site A 300 to
  405 m against the site's 315 to 333: the site was one color). Both apps (QGIS reads the site's cells: its own
  statistics for an extent gave the whole raster's at the first call).
- **Sections and plans cut point clouds** (points and Mesh; the exact and the draft cut) and Alignments' station marks;
  a test checks everything shown lies inside the cut. **Plants the cut passes through are trimmed** to it (their
  points outside taken away by a modifier, nothing capped); **Sections › Cut plants** (Blender, off) adds a black line
  where the cut's face passes through them (`section_view.plant_cut`).
- **Plants in Blender**: a plant stands where its model stands (Apply Location no longer sends it to the origin or
  the sky; Leave out plants follows it); **Place by clicking on the terrain** (under the Plants list, and straight
  after Add a plant): each click a plant on the ground under the cursor, written at Refresh.
- **Switching phase or state refreshes first** (Blender refused while edits waited).
- **Planted height, width and age are each plant's own** (no longer the species' in Lib). An **existing plant given
  an age** is drawn at that age's size along its species' growth and grows on with the rest (empty: full grown).
- **Leaves: Deciduous or Evergreen** above the leaf dates (species, plant and type defaults); Evergreen hides Leaf out,
  Leaf fall and Fall color (an evergreen is one with no leaf dates, as before: nothing new stored).
- **Plant Visualization moved to Lib › Plants**, under the species; its models (with leaves, without, dead) straight
  under its fields. Lib › Plants › **Advanced**: the plant model library (folder and thumbnails), the pictures'
  resolution, the level timings and each type's defaults. Planting's Advanced keeps Update as you change them.

0.79.0 and 0.80.0 were built one after the other, to be reviewed together (Fen 261216: "Please proceed with all the
builds and Ill review together later").

## 0.80.0: grading tools
- **Design surfaces taken out**: Tiles the only way (Geo › Terrain › Ground built from is gone). Two ways of keeping
  their lighter ground in the tiles were tried and left out: their lean rails (the court only its corners) moved the
  ground round Site A' retaining wall 34 ft from it (11.6 without; `tools/wall_bench.py`), and dropping a
  tile's seam points inside a design failed the wall's tests (`tests/test_wallop.py`). Tiles build as in 0.79; the
  court's ground 136 triangles as in 0.79. To look at again with the new meshes (0.81).
- **Apply and rebuild terrain builds what Terrain Precision shows**, no dialog, and then refreshes (Fen 261217);
  Property boundary and Project area are in the caret under Lidar points.
- **Every hardscape's outline is a break line of the ground** (`regrade._hardscape_breaks`): cut in at the ground's
  own heights, so nothing moves; no triangle runs under a hardscape's edge. Not across a retaining wall's own ground
  (upright faces: on Site A it made 250 more slivers there). The wall bench with all of 0.80: as 0.79 (99.9%
  within 0.198 ft, moved to 11.6 ft, 31 steep triangles, 117 slivers).
- **A TIN's boundary snaps to the limit of grading** of the Areas and Alignments above it in the list: Snap boundary to
  neighbours (on) and Within (5 ft), in the TIN's settings.
- **TIN Inside Area** (the Inside list renamed), **TIN Outside Area** (Areas) and **TIN On Sides** (Alignments): spots
  and break lines on a design's sides, between its base edge and its daylight line, shaping its slopes; the limit of
  grading stays put. Their own layers (QGIS) and collection (Blender), as the inside's.

## 0.79.0: Terrain Precision, second pass
- Fen 261216: "Id like to keep Draft and Exact settings separately"; "if Draft mode only applies to the project area,
  maybe it just needs that one settings ... it doesnt give a title for each section"; "there use to be a simple
  "triangulated" option that wasnt a TIN"; "Can you run a test of performance test on the different options too?"
- **Draft and Exact are the project area's**; the property and the surroundings one setting each. Each zone its own
  caret and title, its "Built:" line under it (both apps).
- **Meshes for every zone**: Grid, Coarse grid, TIN, Quality TIN, TIN from lidar points. **Smoothing** an amount
  for any mesh (0 off).
- **Draft grades from Draft's mesh** (built at Refresh, never stored); **a precision change regrades every phase**
  (Fen's Existing phase was still graded on the grid); **Terrain Mode waits for Refresh**.
- **Cut and fill at every DEM cell, always** (`earthworks.at_cells`, each operation on its own footprint,
  `RegradeRun.where`). On Site A the grid and TIN starts gave 3,158 and 5,810 cu ft. The TIN's was nearer the
  truth: Proposed starts from the Existing phase's graded ground (its survey TIN), and on the grid its cut and fill
  were counted only at that ground's points, each as one DEM cell (the Pickleball Area 0 and 25 cu ft for about
  1,200 and 650). Now both give 5,880 / 5,850 (cut 4,630, fill 1,250).
- **Design surfaces work in Blender** (no scipy there: "No module named 'scipy'" in Fen's diagnostics).
- **The HUD is on by default** in both apps (QGIS: once for each project opened; turned off, it stays off).
- **Point clouds leave out buildings and plants**, each with its switch and distance (Blender, under the cloud's
  settings, beside Leave out the ground); the point-cloud mesh defaults are voxel 1 ft, radius 1.5 ft, threshold 0.25.
- **Work Areas › Draw new makes the work area at once** (Fen 261216: "when I make a new work area in Blender, thats
  still not working": it made only a rectangle); its rectangle reshaped is taken at Refresh, as Plans'. A reshaped
  plan or work area, once taken, is no longer counted as an edit (kept to 4 decimals).
- Sections and the soil-horizon cut colors: checked on Fen's file (exact cut, after a Refresh, a threshold change,
  the draft cut): the colors are cut with the terrain; a test now checks nothing of them shows outside the section.

0.77.0 (Terrain Precision) and 0.78.0 (hardscape as flat faces) were built together and delivered as one build,
0.78.0 (Fen 261216: "These can be one or two builds your call").

## 0.78.0: design surfaces only where designs change; hardscape as flat faces
- Fen 261216: "why a totally flat area plane like the pickleball court has so many triangles ... n-gons, where the
  latter are much more simple planes where they are flat"; "Id guess that would be controlled separately".
- **Design surfaces keep only the points a design needs** (`designsurface.lean`): its base edge where its shape or
  grade changes by more than the panel tolerance (a flat court: its corners), links down its sides only where the
  daylight line needs them (within the project area's tolerance) or at a base point kept: Civil 3D's corridor
  sections at geometry points and grade breaks. Pasting into a tile now drops the tile's own points on its edge inside
  the design too (the tile beside it is pasted the same way): a seam through a court no longer fans into it.
  On the sample site the court's ground: 105 triangles to 35. Site A (design surfaces, TIN of the DEM):
  31,453 triangles round the court and paths to 11,476; Refresh 26 s.
- **Hardscape is made of flat faces** (Anthro › Hardscape › **Faces**: Flat faces (n-gons), the default, or
  Triangles): each solid's triangles that lie in one plane within the **Panel tolerance** (¼", a setting there too)
  are one face (`facets.py`), every edge met by its neighbour (checked: faces that don't meet go back to their
  triangles). The IFC body an IfcPolygonalFaceSet; Blender n-gons. Site A' court: 2,952 triangles to 446 faces,
  its top and bottom one face each; its sides still in short strips (to look at next).
- A flat sliver taken out of a paving's mesh no longer leaves two walls inside it (`hardscape._triangulated`: walls
  only along the outline).

## 0.77.0: Terrain Precision that works everywhere
- Fen 261216: "the DEM stays the truth ... flesh out the terrain precision section ... so I can compare and contrast";
  "It seems like what was supposed to control the project areas been overridden". It was: grading always started
  from every DEM cell, so round the design the ground was the DEM's grid whatever the project area's mesh.
- **Terrain Precision** is its own caret, just above Advanced (Terrain), in both apps. Each zone, in Draft and
  Exact: **Mesh** (Grid; TIN of the DEM; Smoothed TIN; TIN from lidar points), **Tolerance**, **Smoothing** (the
  smoothed TIN's width, ft). **Lidar points**: the project's point cloud the lidar mesh is built from (its class 2
  ground points; read by laspy in Blender, by PDAL in QGIS). Under each Exact zone a line: what its stored ground
  was built as, its triangles, and how far it is from the DEM (95% within, at most).
- **The project area's Exact mesh is the ground grading starts from** (`regrade.StartingTerrain.full`): Grid,
  every DEM cell (as until 0.77, and the default for a project that never chose); any TIN mesh, the stored tile.
  A change of where heights come from (DEM, smoothed DEM, lidar) needs Apply and rebuild terrain; Grid to TIN of
  the DEM only a Refresh (the start mesh is in the regrade's signature).
- **Cut and fill are measured at every DEM cell** whatever the mesh (`earthworks.at_cells`): on the sample site,
  grading from a TIN of the DEM gives the grid's volumes within 5%.
- QGIS draws the project area's stored ground (and contours it) when its mesh isn't Grid (`raster._from_dem`);
  Blender draws a smoothed or lidar zone from that source.
- **Contour offset below level** (Advanced (Terrain), Fen 261216, both apps): how far below each level contours are
  traced, so a flat at a level is wrapped (`contours.snap`, `Ridge_Project.ContourSnap`; 0.01 ft unless set; at most
  a twentieth of the interval). Every contour (QGIS's GDAL ones included) takes it.
- Where a zone's ground meets a neighbour built from elsewhere, the seam's cells follow the neighbour
  (`zones.coarse_surface`; found on Site A with the 2015 lidar: the property zone could not converge).
- On Site A (headless, the 2024 DEM and 2015 lidar): TIN of the DEM, rebuild 21 s, Refresh 40 s, project
  area 36,934 triangles, 95% within 0.15 ft of the DEM; Smoothed (2 ft), 19 s / 38 s, 25,556 triangles, 0.23 ft;
  lidar, 45 s / 34 s, 49,980 triangles, 0.65 ft (2015 against 2024, outside the points the DEM).

## 0.76.0: paving laid on the design surface (one top)
- With Ground built from *Design surfaces*, paving that follows an Area or Alignment is laid on the ground's own
  triangles (`designsurface.ground_lines`, `GroundTop`): the paving's top and the ground are one surface, with
  nothing between them to disagree. Its panel lines lie on the ground's own edges: an Alignment's surface now has rows
  straight across its base where its grade changes (Civil 3D's sample lines; `_rows_of`, the same rows as
  `hardscape.seam_rows`); an Area's are its inside's creases, as 0.72.0.
- Fixed in the 0.75 prototype: a design pasted into a tile kept the tile's points outside it but not its edges, so
  an earlier design's lines in that tile were lost (the court's creases, when the pad's slope reached its tile). The
  tile's own edges outside are kept now. Operations graded by 0.75 in this mode regrade (`designsurface.VERSION` 2).
- Sample site now: 3199 triangles to 2325, contour zig-zags per 100 ft 5.59 to 2.92, volumes within 0.2%; 95% of
  heights within 0.034 ft. The "badly shaped" count (576) is mostly fans lying flat in one plane of the court, which
  bend no contour.
- 0.75.0 was not delivered on its own: 0.76.0 has it, with this fix.

## 0.75.0: the ground built from design surfaces (a prototype, a setting)
- Geo › Terrain › **Ground built from**: *Tiles (until 0.75)*, as before, or *Design surfaces (Civil 3D's way)*
  (`designsurface.py`; the review `docs/briefs/2026-12-16-claude-hardscape-contours-stepback.md`). In the second, each
  Area and Alignment is first a surface of its own: its base edge, its slope's links (`Rails.spokes`, each base point
  down to where it meets the ground) and their tips' ring as daylight, its creases, armature and inside spots and
  breaks, triangulated with those lines held (constrained Delaunay). That surface is then pasted into the tiles:
  outside its outline the tile's own points, inside the design's own triangles. A setting of the project, in the
  IFC (`Ridge_Project.GroundFrom`); a change regrades at the next Refresh. Anything its surface can't be made for is
  built on the tiles as before, and said.
- On the sample site (`core/tests/test_designsurface.py`, RIDGE_COMPARE writes a report and pictures): the same
  ground (95% of heights within 0.011 ft) and volumes (within 0.2%), 3199 triangles to 2313, contours' zig-zags per
  100 ft 5.59 to 3.23. Still to mend: fans of thin triangles inside an Area with spots, and round a corner.
- The old way stays the default until Fen has compared both on his own sites (0.76 lays paving on the design surface).

## 0.74.0: Sections on the standard list
- Sections' rows, options, rename, bin and the one cutting go through the standard list (`listkinds.Sections`,
  `HostSession.kept_*`); which one cuts is a view setting, nothing written. Each app's own is its exceptions only:
  Blender `lists._SectionsApp` (its cut, line object, camera; `_KeptApp` the default for the others), QGIS
  `dock._Sections(_Kept)` (its + drawn on the map, its line layer, its bin asking first, PDF and Elevation Profile).
  Every Sections test passes unchanged. Lists on the standard list: Plans, Work Areas, Sections.
- The contour fix waits for Fen's screenshots after a Refresh in 0.72 or later (0.75).

## 0.73.0: an architect's materials; the soils in a new project; Plans' Show the rest
- A linked architect's IFC keeps its own materials (`linked._styles`: each face's IfcSurfaceStyle, by its own name,
  its colour and transparency, as IfcOpenShell gives them with the shape); Blender draws them, glass see-through
  (scan_view `_apply_styles`). Fen's Revit export: 32 materials (Glass 25% opaque, Oak Flooring, Asphalt Shingle ...).
- The soils show in a project with nothing graded (Site D): Blender draws such ground once, as Starting, and the
  ground's solid hung only from the ending terrain (`ground_view.terrain_kind`).
- Plans: **Show the rest** and **Its opacity (%)** (20% at first): what the plan's level takes away, drawn faintly
  over it (Blender: its part above the level, a see-through material of its own at the object).
- Check the view: knows a plan cuts (it said "cut copies left with nothing cutting" with one on); a building's cut
  parts aren't flagged for having no materials; the faint rest goes with its plan.
- Moved to a build of its own: Sections onto the standard list.

## 0.72.0: paving's panel lines and facets
- Panel lines (both apps) only where the grade changes, at sharp corners in plan, the paving's own width/offset
  stations and Longest paving panel (`hardscape.seam_rows`: Douglas-Peucker on the height alone). The mesh keeps its
  rows round curves (0.64.0's "on a curve there would be more"), so the surface stays true: those rows aren't drawn.
  Site A' Pickleball Path 2: 27 lines to 16, each at a grade change.
- An Area's inside (spots, break lines) triangulated on its own points only, as Civil 3D does (until now its outline
  and breaks were cut every 2 ft, every piece fanned to each spot); grading version 4, every state rebuilt once.
  Paving on it is laid on those facets, its seams their creases (`areatin.Offsets.creases`): the court, with its
  spot and break, about 10 triangles and 13 seams (1,240 and none sensible before); its terrain's slivers about a
  quarter of what they were.
- Blender: Plans' Draw new makes the plan at once; its rectangle stays as its outline, reshaped in Edit Mode and taken
  at Refresh (`plan_view`). Select its objects with Bonsai installed but not used no longer fails on a linked building.
- Not done: graded ground's triangulation beyond the Area's inside (item 3 of the plan): measured again on Fen's file
  after his Refresh with 0.72.

## 0.71.0: Structures, Plans, the standard list
- A linked building: **Scale** (under Shift up); moved (G) and turned (R) in Blender, kept as its Shift and Turn at
  Refresh; **Select its objects**; its own sub-collection under Structures; **Layers** (was "Its layers") last, under
  its buttons. **Label structures** above the list (QGIS: the buildings' labels; Blender: each name over it).
- Add selected to building (now one of the building's buttons): a mesh drawn in Blender, not in the IFC, asks what
  it is (Slab, Wall, Roof, Column, Beam, Door, Window, Generic) and is made that IFC element in the building.
- Section Views is **Sections**. **Plans** beneath it: an outline (drawn, the work area's, or what is selected), an
  elevation it cuts at and a depth below; the dot is the one cutting. Blender cuts the model there (buildings too,
  their openings kept) and looks down on it (Look down on it); QGIS draws what the level passes through (Plan cut).
  Kept as Ridge's own record (Fen: option B).
- **The standard list** (`listkinds`): Plans and Work Areas are its first two; the other lists move to it a few at a
  time.
- The architect's file at 3x: in a feet project its walls read 9.25 ft a storey and its floors 32 x 75 ft (Ridge
  converts its metres right here); asked of Fen what he compared it with. Scale is there either way.

## 0.70.0: contours, and four of Fen's notes on 0.67–0.68
- Flat ground at a contour's level is wrapped by its contour (`terrain._flat_at_level`): where a flat's edge meets
  its neighbours a few thousandths off (the landing at 1044.00 beside the court and the paths), its 1044 line no
  longer zig-zags across it. Slopes keep their exact contours.
- Natural ground's contours smoothed in QGIS and Blender as the DXF's are; the design's never
  (`newcontours.smoothed_segments`, `designed_ground`). The rough contours in the field at Site A come from
  "Balance within 4 (wild card: parallel)", which is on and reshapes the ground cell by cell: asked of Fen.
- Cut and Fill by Elevation: a setting like the other analyses (Blender's checkbox the same as the others; Terrain
  Analysis's switch turns it off and back on through the same list); its area and baseline hidden while it is off,
  after every load of the layers too (QGIS).
- Rail Preview, Station Labels and Limit of Grading off until turned on, then kept with the .blend or the QGIS
  project.
- An Area's Inside list takes several rows at once in Blender (its dots), the bin removing them all.
- Paving's panel lines: in QGIS over the paving's fill (the layer went in under it); in Blender drawn on its top.
- Linking an architect's IFC2X3 file (Revit's export) no longer fails ("Entity with name 'IfcMapConversion' not found
  in schema 'IFC2X3'"): its map position read from ePSet_MapConversion where it has one, else placed at the project's
  centre. A linked building's options have **Put at the property's centre** (its middle at the property boundary's,
  its level 0 on the ground there when it has no map position).

## 0.69.0: cleanup 3 (the soil underside; the overlays in a section)
- The ground's underside (`ground_solid._underside`): its edge the walls' feet; rings in from them, then a plain
  grid (15 ft apart at least, wider over a large ground); each point at the bottom of what is known, smoothed; where
  the ground itself came within 1 ft of it (grading cut through the soil) 10 ft under that ground; lowered only where
  a triangle would come up near the ground between its points. No refinement, no steps. Site A: 21,900
  underside faces (37,300 before), the file opened in 24 s here (29).
- Where the soil survey has a gap at the ground's edge, the walls carry the nearest unit's soil (within 150 ft),
  not plain earth (`soils.Ground.extrapolate`, for the solid only: the cut's colors still say "no soil" there).
- Blender: the Rail preview and the limit of grading cut by the section like the rest of the linework, drawn again
  when the section changes.

## 0.68.0: cleanup 2 (the Wetness Index; an Area's inside; QGIS after an update; GitHub)
- Wetness Index › Show: Wetness Index (with weights), Wetness Index (without weights), Soil-topographic Index (from
  the one without), Weights. In QGIS each its own layer in a Wetness Index group, with the soils' hydrologic groups
  (A–D) too; the one chosen visible. SAGA run twice (with and without the weights), in the background with the
  progress bar. A cell's weight is at least 0.02 (ground soaking up a whole storm gave a TWI of −88).
- An Area's spots and break lines: an **Inside** list under its options (its + adds a spot or draws a break line;
  each row its height; its name, height and Moves with the Area editable; the bin removes it). Adding or changing
  one says Refresh needed at once. The height asked for is "Height (ft, + above the Area, − below)" in both apps.
- QGIS: Update from zip opens the IFC again by itself afterwards.
- GitHub's CI runs by hand only (Actions › CI › Run workflow): every run was refused before it started, the account's
  Actions spending limit or payment; the full suites run here before each delivery.

## 0.67.0: cleanup 1 (Fen 261215, on 0.64–0.66)
- A TIN's own triangles in Exact: its lines noded on the stored 0.001 grid before the triangulation (Site A: 12
  tiles of 90 Percent Grading and one of TIN Side failed, "intersection of constraint edges can not be resolved", and
  fell back to the cells); a piece still unresolvable is the only thing left out (`tin._cdt_dropping`), also in the
  retaining wall's tiles (its faces weren't cut into one tile: residue by the court).
- An Area's inside (spots, break lines): its own triangles' edges are breaklines of the graded mesh too
  (`areatin.Offsets.edges`): the court was up to 0.8 ft off its design beside its break line. Grading version 3:
  every state is rebuilt once.
- Paving: the triangles kept are those inside its outline (rows crossing round a tight curve made strips of it holes:
  Pickleball Path 2 82% covered), no slivers along straight edges, rows noded first; where the terrain no longer
  holds the design, a grid that follows it (no fan of thin triangles).
- **Show panel lines** (each paving, on): its panel lines in plan in QGIS, a layer of their own; the full load of the
  layers no longer removes them (nor the seams where pavings meet).
- Terrain Analysis's switch turns the Wetness Index off and back as it was; Cut and Fill starts closed.

## 0.66.0: the Wetness Index (Geo › Terrain Analysis; Fen 261214–261215, Option A)
- QGIS: **Work it out** runs SAGA's Wetness Index (SAGA Next Gen) on the ending terrain's raster with Ridge's
  Weights grid: the share of the design storm that runs off each cell (TR-55's curve numbers): hardscape 98
  (about 0.92 of a 3 in storm), permeable paving 80 (its top layer or name: gravel, stone dust, decking ...), open
  ground by its soil's hydrologic group from the survey's Ksat and depths (A–D: 39, 61, 74, 80; group B where
  there is no soil data, said beside the result). `ridge_core.wetness`, `qgis/ridge_qgis/wetness_qgis.py`.
- **Design storm** (kept in the IFC, `Ridge_Wetness`): a 1 in storm, the 2-year or the 10-year 24-hour storm (3 in
  and 4.5 in; the default the 2-year), or a depth of its own. **Show**: the Topographic Wetness Index or the
  soil-topographic index (TWI − ln T, T = Ksat × the horizons' depth, m²/day).
- The result is kept in the project's cache folder, never in the IFC; **Export GeoTIFF…** writes the index shown.
  Styled as Fen's map: see-through below 6, purple (#6a3dff) at 9, dark blue (#1800c8) at 10, black from 11.
- Blender: the saved result on the terrain (its points colored, `wetness_view`), its storm and index the project's.
- Without SAGA Next Gen, Work it out says what to install. Ground cover in the weights: later (ARCHITECTURE §18).

## 0.65.0: a TIN's own triangles in the terrain (Exact)
- In Exact a TIN operation puts its own triangles into the tiles (`tin.exact_tile`): every edge of the TIN is a
  breakline of the tile, every DEM cell's point kept at the TIN's height, so a contour traced on the terrain at a
  survey contour's level lies on that survey contour (within the hair contours are traced below their level).
  Draft as before (sampled at the cells). Every TIN is regraded once (its signature says Exact).
- Cut and fill stay per DEM cell: only a tile's cells count (`earthworks.on_cells`: a breakline's points in an
  Exact tile, a TIN's edges or an Area's rails, count for nothing), and two tiles whose points differ are compared
  at the survey's cells (`compare._on_cells`).
- Moved to a later build (with numbers from Site A first): the underside where soils blend, and the ground's
  solid rebuilt only where tiles changed.

## 0.64.0: grading, contours and paving built from the design (Fen 261214–261215)
- Paving that follows an Alignment or an Area is built from that operation's design (`grading.Design.base_z`), not
  from the terrain's triangles under it: panels straight across it at its stations, its corners, where its grade
  changes, and along curves and vertical curves as often as keeps each within 1/4" of the true shape
  (`hardscape.panel_rows`, Douglas-Peucker on the line in 3D); the cross-section's own lines (a crown, a swale)
  along it; points added only where a triangle would leave the design by more than 1/4" (`panel_mesh`). An Area's
  paving is its outline's own triangles. Where the terrain no longer holds the design (an operation switched off, or
  graded over later in the list), the paving follows the terrain as before (`DesignTop.agrees`).
- Alignments: **Longest paving panel** (Advanced; 0: as long as the shape allows; Fen: "Defaulting to 2ft is fine,
  but I like this responsive idea"). Not part of the grading's signature: the ground isn't graded again for it.
- Spot elevations on such paving read the design it follows (`hardscape.base_at`).
- QGIS: the Ending contours where the state changed the ground are traced on its tiles' own triangles
  (`contours.contour_file_tin`), as Blender and the DXF trace them (the raster's cells, sampled from the triangles at
  their centers, made the scallops along paving).
- New Contours (all three: QGIS, Blender, DXF, the core's one rule): at each level the To contour less a thin band
  (0.03 ft) round the From contour of that level; each new piece ends where it leaves the old line and where it
  rejoins it (its tie-ins); pieces under 3 ft apart along a contour drawn as one; scraps (under 3 ft) and pieces
  where the ground didn't change left out. **Moved at least** is now an option, off (0) by default.
- The design is never smoothed: the DXF smooths contours only on natural ground, outside where the ground was
  designed (`newcontours.smoothed_outside`); new contours come as traced.
- **Reverse direction** (Alignments, not retaining walls yet; Fen 261215): station 0 at the other end, every
  station where it was on the ground, left and right swapped to stay on their side, a station's fillet its corners'
  own, a station's slope moved to the station now before it (or kept as its height); checked against the design as
  it was, and taken back if anything would move (`ridge_core.reverse`).
- Contours at buildings: unchanged (Fen 261215: they run round the foundation at their grade).
- In Draft mode the terrain itself carries its grid's steps (Site A' file is in Draft): the contours trace
  them; Exact traces the designed lines.

## 0.63.0: speed (measured on Site A in the sandbox, about 3 times slower than Fen's Mac)
- Refresh after one Area changed: 32–33 s → 28 s; switching Existing/Proposed: 10–17 s → 8–14 s.
- The Areas and Alignments listed once per change of the model (`grading._graded`: thousands of the drawing's and
  the context's annotations were gone through each time an outline asked for its Alignment, 15 s of a few Refreshes).
- Paving outlines remembered until their settings, their Alignment's (its stations, its cross-sections) change
  (`hardscape.own_footprint`: 32 s → 9 s of a few Refreshes).
- A mesh's own edges counted as one number each (`background.edges_once`, `unique_rows`).
- The limit of grading kept for each phase (switching back finds its own).
- Not yet: the CAD drawing's pieces kept per phase (2.7 s a switch here), the ground's solid rebuilt only where it
  changed (0.65.0).

## 0.62.0
- Paving along an Alignment creases where the Alignment's grade changes by more than half a percent: a line of the
  mesh's points straight across it there (`hardscape.grade_breaks`, `_mesh(creases=)`), so landings show.
- Contours (view and DXF) keep their sharp corners, where the ground's own edges are (paving, pads), and lose only
  the grid's wobble (`newcontours.smoothed`, KEEP_DEG 25°, SMOOTH_FT 0.12).
- Promoting a state: the session shows the Base as soon as the state is promoted, before it is regraded (QGIS's
  panel read the removed state's id while it promoted in the background).
- Blender: the terrain's edge along paving takes the ground outside but never stands above the paving's top
  (`hardscape_view.TOPS`, `_Outside`).
- Speed and the underside where soils blend: measured, not yet changed (see the review's numbers).

## Planned (agreed 261215): 0.63.0 speed, 0.64.0 Fen's grading and mesh feedback, 0.65.0 TIN operations' own triangles in Exact, the underside where soils blend, the ground's solid rebuilt only where it changed; 0.66.0 the Wetness Index
- Wetness Index (Geo › Terrain Analysis): SAGA's Wetness Index run by QGIS with Ridge's Weights grid (the share of a
  design storm, a setting, that runs off each cell: hardscape and soils by TR-55's curve numbers); its TWI and the
  soil-topographic index (with the soils' transmissivity) beside it; shown in Blender from the saved result. Ground
  cover in the weights: deferred (ARCHITECTURE §18).

## 0.61.0
- A TIN made in a design state has its automatic boundary there (`tin.store_automatic_boundary`: Base only until
  then, so Site A' "TIN Side" in Lower Pickleball never had one to see or edit).
- Round the outside of a retaining wall's corner the ground reaches the first base along each point's own way from
  the corner (`wallop.Shape._fan`); the wall's signature changed (every wall graded once more). Measured on Site
  A' wall: 99.9th percentile off its rule 0.091 → 0.066 ft (docs/DEVELOPMENT.md, "The wall bench").
- Batter: the whole wall leans back into the ground it holds, its thickness kept and its foot as drawn
  (`footing.batter_tops`, `lean_at`); the ground behind meets its top (`Shape._lean`); the batter is in the wall's
  signature.
- Cut/Fill by Elevation report: the proposed (ending) contours dark and 2.5 times heavier (`report.PROPOSED`).
- Contours above hardscape in QGIS (the layer order: under the grading lines, over the hardscape); Blender's New
  Contours lifted over hardscape too, as whole lines.
- Left for 0.62.0: the ground solid built again only where it changed and each phase's view kept (speed), with the
  underside following the soil blend (the jagged underside: rows along soil boundaries alone made long slivers and
  twice the faces, so it waits for that rework).

## 0.60.2: contours and the limit of grading for the DXF, and what of 0.61.0 was finished
- New Contours (view and DXF): the region where the ground changed by more than the variance is worked out from
  the two terrains (`newcontours.changed_region`); the To terrain's contours are joined into whole lines, cut to it,
  each piece kept or left out whole (moved over most of its length, longer than 3 ft), and smoothed
  (`newcontours.finish`, `joined`, `smoothed`). On Site A: 142 pieces → 40, no scraps, half the wobble.
- Every contour in the DXF one polyline (its tiles' pieces snapped together), smoothed.
- The overall limit of grading is that region's outline: TINs, walls, Areas, Alignments (`HostSession.grading_limit`;
  the merged daylight lines until then). A Limit of Grading switch beside Station Labels, both apps; shown with
  Rail Preview off too.
- From 0.61.0: an Area's Add a spot / Draw a break line straight into drawing (both apps); a wall's vertex labels
  Top of Wall / Bottom of Wall, its pulldown "Top of Wall"; vertex labels in QGIS; Blender's bar when the file was
  saved elsewhere (Reload, Keep working); the rail preview's loop inside a wall's corner cut out; the section
  outline steps down at a paving's edge (and the terrain's edge there meets the ground outside).
- Next (0.61.0): batter regrading, the ground's underside at soil boundaries, speed, contours drawn above hardscape.

## 0.60.1: a fix to keep working with
- A TIN's drawn boundary in more than one piece (Site A' "90 Percent Grading") stopped Blender opening the
  file and Reload (`'MultiPolygon' object has no attribute 'exterior'`, since 0.59/0.60's `tin_view._shown`); every
  piece is now drawn and fingerprinted. QGIS was right already; both apps have a test.
- An Area's anchor that can't be used (Through two vertices with one vertex twice, a vertex it hasn't) is said in
  its options and graded from its center meanwhile (`grading.anchor_problem`): no longer a failure in everything
  that reads the Area. Choosing the first vertex where the second is moves the second on; the second where the
  first is, is refused in words.
- The wall's panel: "Where no base: slopes to ground at 1:" under Fillet radius; "Below ground" last, after End
  (`wallop.OPTION_KEYS`; `OWN_KEYS`, read by the signature, unchanged).
- Left for 0.61.0: the rest of Fen's 261214 feedback (the taper ticks across the wall in the Rail Preview are
  0.55's, kept until he decides).

## 0.60.0: speed (measured on Site A, before = 0.59.0)

- **QGIS follows edits through the layers' own signals** (an edit in a Ridge layer seen a quarter second after the
  edits pause); a slow 10 s tick only for what no layer says (until then every 1.5 s).
- **QGIS leaves a layer alone when its features come out the same** after a Refresh (not emptied and filled
  again: its features' ids, the selection kept, nothing repainted): 107 layers of Site A' after one Area
  changed.
- **Cut and fill written per operation**: an operation whose changes are as they were keeps its earthworks (a key
  on each); only the changed ones are written again.
- **Blender**: the view's check after every update 5.5 s → 0.5 s (the ground's open edges counted all at once); a
  TIN's or an Area's inside objects kept when unchanged; the ground's underside joins its edges at once.
- **Measured**: Blender, Refresh after one Area changed 32.4 → 26.5 s, a whole redraw with nothing changed 4.6 →
  2.2 s; QGIS, Refresh after one Area changed 13.3 → 12.5 s. What is left: the ground's solid is built again whole
  (about 6 s; only the changed part is a larger change, to be agreed), and a wall is regraded when a neighbor
  changes (two walls 6.5 s: as its rule asks).

## 0.59.0: grading and walls (Fen's notes of 261213)

- **An Area's Elevation at** its center (as before), a vertex, along an edge (the edge level, the slope square to it,
  rising or falling into the Area: the pickleball court's downhill edge at 1044.5, 2 % up from it), or through two
  vertices each at its own elevation (the slope it makes said under the options). `grading.area_plane`;
  test `test_an_areas_elevation_at_a_vertex_an_edge_or_two_vertices`.
- **Spots and break lines inside an Area** (`areatin.py`): a TIN of offsets above the Area's base, 0 at its outline,
  each input relative to the base by default (Relative off: at its own height); exact in the graded mesh. The
  button "Spots and break lines inside" starts it: QGIS, the Area's Inside group (Spot elevations, Breaks; "above"
  and "relative" columns); Blender, its Inside collection. Removed with the Area; a state's copy keeps them.
- **Walls** (both kinds, `footing.py`): **Embedment depth** (was Foundation depth; 0.57.0's read as it) from the
  lowest ground in front to the bottom of the footing; the bottom **level**, Stepped (default) or Flat; a
  **footing** (depth, toe, heel; none by default); **batter** on the wall operation. The solid only: the ground and
  the grading signature unchanged. Labels **Top of Wall** and **Bottom of Wall**.
- **A wall's slopes never cut into another operation's base**: each base's edge near the wall a break line, a base
  keeping its own grade (Fen's file, Relative 1:3: the path's edge pulled down 0.15 ft; now 0.02). The **rail
  preview** broken where its square lines pass a neighbor's corner.
- **A Freestanding wall's benches as cross-sections**, in general and by station (the basic bench by default).
- **A wall's profile view** in QGIS: Top of Wall (red), Bottom of Wall (blue), its footing (gray, dashed).
- **QGIS: section lines and spot elevations edited in their layers** (moved, reshaped, drawn new, renamed, deleted).
- **An Edit button** on the Terrain Operations, Sections, Spot elevations and Work Areas lists, after the other
  icons: QGIS selects the feature and turns its layer's editing on; Blender goes into Edit Mode (where the item is
  an object of its own).

## 0.58.0: the view and the panel (Fen's notes of 261213)

- **Panel order**: Timeline is the top of the Bio tab; Work Area is just under Section Views in General.
- **Sections and Work Areas, one at a time** (Blender): the dot before each row is the one in use; clicking it uses
  that one only (and switches Section or Work Area on). **Cut in viewport is gone**: Section on cuts. The section's
  **scale bar** is drawn with the cut, so it shows whenever Section is on.
- **The Work Area's edge** at height 0 no longer shows through the terrain (Blender).
- **Contours**: every contour one dark brown, the major thicker (both apps); in Blender drawn just above hardscape
  where they run under it.
- **Cut and Fill** in Blender stronger: full color at 2 ft (was 3), the shallowest change already 40 % of the way.
- **Hardscape at a cut**: its cut face stands a hair in front of the soil's, so the soil no longer flickers through.
- **QGIS**: no ghost box when switching tabs (a section closed while its tab was hidden came back half open); a
  wall's headings go with their fields (no "Freestanding" headings on a wall between operations).
- **Entourage**: Show labels above its list (off until asked for); entourage put back on the ground when a move
  ends (Blender's move tool had put its height back).
- **Vertex labels**: with Station Labels on, the picked Area or Alignment without stations shows each vertex's
  number and elevation (Blender).
- **Walls**: a Freestanding wall at the heights drawn (or even) takes a top offset. Station labels half the size
  in Blender.
- **The jagged underside** (Fen's new section near the edge of the project area, Soils and Section on): found on
  his file. Where the project's terrain meets the background, the terrain's seam skirt hung 6 ft under the ground
  in the cut: the ground, drawn after the cut, raised the skirt to its new underside, and the cut kept its copy as
  it was. A mesh whose skirts moved is cut again; a skirt's points just past the cut's ground take the height at
  its edge. Tests: `test_a_new_sections_cut_shows_the_seam_skirts_as_raised`, `test_heights_nearby_past_the_meshs_edge`.
  A section wholly off the terrain is no longer called a fault by Check the view.
- **Undo**: Ridge's record of the objects is kept at every step (after an Undo every plant had counted as added);
  nothing is drawn in the half second after an Undo (Fen's crash report: Blender died drawing then).
- **QGIS**: choosing feet or inches beside a length now redraws the forms (the redraw failed every time).
- Not reproduced: a wall station's Wall heights stuck at inherited, and its bin (tested through the panel on both
  kinds of wall and on Site A: both work); adding entourage taking 30 s (0.9 s here with 60,000 triangles).

## 0.57.0: Freestanding retaining walls; foundation depth

- **Type** on a retaining wall, just below Top: **To neighboring operations** (as before) or **Freestanding**: it
  needs no operation beside it. Its top comes first: following the ground behind it plus a height, at the line's
  heights as drawn, or even from a top at its start to a top at its end; a station's own top still sets it. It
  retains its left, its right, or the higher side; its foot is on the ground in front (moved by the foot offset).
  Behind and in front, a bench (width, and a slope up or down away from the wall), then the ground runs to the
  ground as it is at 1 in a run, up or down. Tests: `test_a_freestanding_wall_on_its_own_ground_fills_behind_to_its_top`,
  `test_a_freestanding_wall_retains_either_side_with_benches_up_or_down`,
  `test_a_freestanding_walls_top_even_from_its_start_to_its_end_or_as_drawn`,
  `test_freestanding_is_a_type_just_below_top_and_its_options_shift`; Blender: the wall test made Freestanding.
- **Measured on Site A' wall made Freestanding** (`tools/wall_bench.py --free`, nine variations): off its
  own rule worst 0.11 to 0.21 ft, 99.9 % within 0.11 ft; with benches 0.41 ft right at the face inside its corner;
  no tiles disagree. Found and mended on the way: a bench that flipped sides at the wall's ends (half a foot), and
  the ground stepping inside a corner and square off a tapering end (the slopes of every stretch now combined).
  The existing wall's numbers are unchanged.
- **Foundation depth** on every retaining wall (the operation's, just below the cap, and a cross-section's wall
  piece): its body carries on that far below the ground in front. Tests:
  `test_a_retaining_wall_operations_foundation_carries_it_below_the_ground`,
  `test_a_retaining_walls_foundation_carries_it_below_the_ground`.
- **Next**: Fen's notes of 261213 (sections and Work Area, the view's look, entourage, walls round 2, an Area's
  anchor and a TIN inside an Area), bundled.

## 0.56.5: feet or inches; Fen's notes on 0.56.3

- **Feet or inches beside each length** (both apps): a pulldown after every length field; the choice is kept with
  the project, per field. Tests: `test_feet_or_inches_beside_each_length` (QGIS),
  `test_feet_or_inches_beside_each_length_in_blender`. Not yet in the stations table or the profile dialog.
- **"Unsaved work found" after saving.** The note was looked up once when the project opened and nothing cleared it
  at Save; and a copy left by a session that closed without saving was never removed once the project had been
  saved since, so every opening said it again. Now Save clears the note and puts that work among the backups
  (Restore a backup finds it). Tests: `test_saving_lays_the_unsaved_work_note_to_rest_and_keeps_the_work_as_a_backup`,
  `test_the_unsaved_work_note_goes_at_save` (Blender).
- **Cut in viewport on by default.** A new section already cut at once (0.44); now Section Views switched on in a
  project with no cut chosen yet cuts at the picked section (else the first). Switched off by hand, it stays off.
  Test: `test_section_views_switched_on_cuts_by_default`.
- **Hardscape solid at a section's cut** (Blender): the cut faces of hardscape and walls are filled in their own
  material, not left open onto the soil behind. Test: `test_hardscape_cut_by_a_section_is_solid_in_its_own_material`.
- **Horizon crossing lines dotted green** (both apps), not the contours' brown. A project's own Soils key colors
  still win. Test: `test_horizon_crossing_lines_are_dotted_green_not_contour_brown`.
- **Next**: Freestanding walls.

## 0.56.4: the wall's grades, its row under Hardscape, drawing it in the view; entourage on the ground

Fen's notes on the wall of 261213 ("the retaining wall feature seems to be working quite well as we'd defined it"),
and on entourage.

- **Grades above and below** (a heading of its own on the wall, just above Start): **Fixed** is Top offset and
  Foot offset, as before; **Relative** is "Grade down from upper, 1:" and "Grade up from lower, 1:": from each
  side's base the ground runs to the wall at that slope, and where it meets the wall is the wall's top and foot
  (0: level). Test: `test_grades_above_and_below_relative_sets_the_top_and_foot_by_a_slope_from_each_base`.
- **The wall in the Hardscape list.** A Retaining Wall operation's wall had no row there (the cross-sections'
  walls had, since 0.39). Now it has, with its thickness, cap, top, step height and assembly, which are the
  operation's own settings (changed in either place, changed in both), its length, height, volume and carbon,
  and its eye. Test: `test_a_retaining_wall_operations_wall_is_a_row_of_the_hardscape_list`.
- **Drawn in Blender's view, not at the 3D cursor.** The + menu's Retaining wall (and Area, and Alignment) start
  the drawing tool: click each point where the mouse meets the terrain (through plants and anything else on it),
  Enter or a right click to finish; it is in Operations at once. From a script, at the 3D cursor as before.
  Test: `test_a_retaining_wall_is_drawn_in_the_view_where_the_mouse_meets_the_terrain`.
- **Entourage hugs the ground.** Only an object drawn from the IFC, or applied by Refresh, said it followed the
  ground; one just put in Entourage + Objects said nothing and stayed where it was dropped (on Site A a car
  and two people, one 0.7 ft under the ground). Now it follows unless its Follow ground is off; only its height
  changes, its scale and turns stay. Test: `test_entourage_put_in_by_hand_follows_the_ground_when_it_is_moved`.
  Not changed: where an object's origin is (the Viewing Platform's mesh reaches 3.5 ft below its origin: as
  modelled).
- **Update from zip** (both apps) opens on the newest Ridge zip in Downloads, and takes a download already opened
  into a folder (choose its manifest or metadata.txt).
- **Next**: feet or inches beside each length (kept with the project), then Freestanding walls.
- Not seen (no window): the drawing tool started from the + menu in a real 3D View; entourage following a drag.
- Issues read: #28 and #5: nothing changed in them.

## 0.56.3: nothing lost, nothing leaked; the diagnostics say more; a Work Area tick

From the review of 0.56 (F3 to F7) and Fen's two requests of 261213.

- **QGIS: an edit waiting for Refresh is not thrown away** (F3). A plant moved on the map, then any panel action
  that drew the layers again before Refresh (adding a TIN, linking a drawing, some forty of them): the layer was
  rolled back and filled from the IFC, the move gone, nothing said. A layer with edits waiting is left as it is
  until Refresh applies them, and which layers were left is said. Test:
  `test_a_reload_of_the_layers_keeps_an_edit_refresh_has_not_applied`.
- **QGIS: a pasted copy is a new element** (F4). Paste and "copy and move feature" copy Ridge's id; the copy was
  read as the original moved (nothing added, the original moved to where the copy lay). Test:
  `test_a_copy_of_a_plant_pasted_on_the_map_is_a_new_plant`.
- **No computer's folders in the IFC** (F5; CONTRIBUTING rule 8). Every context feature brought in from a QGIS
  layer carried the layer's whole path, with the user's folder and cloud account in it: 124 times in Site
  A. Only the file's name is written; a file from before is cleaned at its next save
  (`housekeeping.no_computer_paths`). **And a layer's own field that holds a folder path is emptied** (Fen
  261213: "sure blank them, we dont need that data once its in ridge"): Site A' survey contours came with
  a field "path" (QGIS's merge tool writes one), 98 values of the same kind (`context_read.no_folders`: a text
  that starts as a path; anything else is kept). Test: `test_no_computers_folders_are_kept_with_context`.
- **A .blend finds its IFC beside it** (F6) when the path it remembers is not there (another computer, a moved
  folder), and says where it was last. Test:
  `test_a_blend_file_finds_its_project_beside_it_on_another_computer`.
- **Blender: "Refresh in the background" is gone** (F7). It could not be made safe as it was: Blender's own save
  and six timers read and wrote the model while the Refresh thread wrote it.
- **The rolling diagnostics say more** (Fen 261213; ARCHITECTURE §14.1, `diagnostics.py`): a line at each
  opening (versions, the project's size), at each Refresh (every operation's time, the view's steps), for a
  retaining wall as graded; and Blender checks the view after every update (a tenth of a second), writing a
  fault once with the switches as they were. Tests: `test_the_diagnostics_say_what_was_opened_refreshed_and_walled`,
  `test_the_view_is_checked_after_every_update_and_a_fault_goes_in_the_diagnostics`.
- **A Work Area tick in the Ridge caret**, just right of Section (Fen 261213), in both apps: the Work Area's own
  switch, each following the other.
- **Not seen (no window)**: the new tick's place and width in each panel; the diagnostics file on a Mac.
- **Left**: a linked building or a DXF export on another drive still stores its whole path (said at the time);
  QGIS still reads every layer's features every 1.5 s to find edits (0.60).
- Issues read: #28 and #5: nothing changed in them.

## 0.56.2: the retaining wall, measured on Site A and mended where the measurements pointed

The wall about to be built is Site A' own (24.6 ft, a bend in it, the pickleball pad below, its path above;
Fen 261213: "getting that stable would be a priority"; "It may be either stepped or follow the terrain"). It was
measured as graded against its own rule (`docs/DEVELOPMENT.md, "The wall bench"`), then nine variations of it.

- **The pad is flat to the wall.** The path's slope lies on the pad's edge (the path is later in the list); with
  the wall there, 0.2 to 0.3 ft of it was still left along the pad's edge for the first foot and a half. Now
  the pad is at its own grade from the wall's foot inward (measured: 14.41 … 14.42 below the origin all along).
- **No more bumps from "nearly equal".** The wall took a held-back slope out by grading each point again alone
  and comparing that with the terrain. The two never agree to the hundredth, so differences under 0.15 ft were
  left and those up to 0.45 ft taken in part: the hump "left by design", points a hair apart at heights 0.17 ft
  apart on the pad's edge (thin triangles standing nearly upright), and a strip inside the path, 8 ft from the
  wall, where the rule asked for ground 0.45 ft higher than the path as built (no point of the mesh happened to
  lie in it). The slope is now taken out from the terrain's own tiles as each operation left them: exact, and
  nothing changes where nothing is held back.
- **A short wall holds its whole length.** An operation was held back less and less over 10 ft from each end,
  whatever the wall: on a 25 ft wall, nowhere wholly. Now over each end's own taper (about a foot here).
- **Past the first base the wall touches nothing outside a base** (Fen 261212: "and then stops"): before, up to
  9 ft from the wall; now 4.2 ft, all of it between the wall and the bases beside it or inside the pad.
- **No cliff along a base's edge at the wall's ends**: the ground between the wall and the first base runs to the
  ground as it is left at the base's edge (very likely the "spiky ground past the wall's end" of 0.54 and 0.55).
- **Stepped or following the grade: the same ground**; only the wall's body differs (a test).
- **Measured on Site A** (0.56.1 → 0.56.2): terrain off the wall's own rule, worst 0.45 → 0.16 ft, 999 points
  in 1,000 within 0.10 → 0.04; kinks the wall made beside it 2 → 0; thin triangles standing steeper than 1:1 off
  the wall 12 → 4 (the 4 are the path's own, there without the wall); farthest point moved 9.0 → 4.2 ft; the
  wall's own time 3.2 → 2.5 s. The nine variations (taller, longer, filleted, moved, thicker, each top, ends
  past the end): no kink, tiles meeting, faces within 0.07 ft, worst off the rule 0.28 ft.
- **Tests** (`core/tests/test_wallop.py`, four new, the first two failing before): the pad flat where the path's
  slope had come down onto it; a wall like Site A' graded as its own rule says; the same ground under
  either top; nothing touched outside a base past the first one. The 41 wall tests from before pass unchanged.
- **Not seen (no window)**: how it looks. To try: Site A, Refresh (the wall is graded again by itself),
  look along the pad's edge beside the wall and past each end; then Check the view.
- **Left for a talk with Fen**: how the ground should run past the end of a tall wall (a pit can form where the
  meeting height is well below the ground there); thin triangles beside the wall (31 of them, none steep, none
  changing a height); and whether the wall is built again the "four rails" way.
- Issues read: #28 and #5: nothing changed in them.

## 0.56.1: the terrain stays on screen under a cut; Check the view looks at what is drawn

The first build after the handoff, and the first of the small ones agreed with Fen on 261213 ("lets try this way
of working"): one thing a build, each with a check to run in his window. From the review of 0.56
(`docs/briefs/2026-12-13-claude-review-0.56.md`, F1).

- **The terrain gone after a whole redraw** (very likely what Fen saw on Site A in 0.52: "the terrain's
  surface gone after a contour switch", back after Draft/Exact). With a work area or an exact section cutting
  through the terrain, and any hardscape in the project, a redraw with nothing changed (a contour switch, a
  Refresh after moving a plant or hiding a row) took the terrain's cut copies away and did not make them again;
  the terrain itself stays switched off by the cut, so none of it was shown. Measured on Site A and on the
  test site. Two places, both mended: the redraw no longer clears the cut's copies out of the terrain's
  collection (`display.py`), and the cut is made again when a mesh it made copies of has none
  (`section_solid.missing`). Test: `test_a_whole_redraw_keeps_the_terrain_under_a_cut` (failed first).
- **Check the view said "nothing wrong" with no terrain on screen.** It now looks at what is shown:
  the terrain's own copies (a hardscape's no longer stand in for them); every mesh the cut switched off has its
  copy; and, new, **the terrain's cut edge lies on the ground's solid** (`selfcheck.cut_edge_gap`: said when more
  than 0.25 ft off, with how many points, the worst and where). On Site A (headless): the
  worst 0.03 ft under the work area and 0.06 ft with Section 1 cutting as well; the check adds about a tenth of a
  second; 40 random changes of the switches found nothing wrong.
  Tests: `test_the_view_check_sees_a_terrain_that_is_not_shown`,
  `test_the_view_check_measures_the_terrains_cut_edge_against_the_ground`.
- **Documents** (no change to Ridge itself): ARCHITECTURE says how each thing works now, by subject; each
  build's story from 0.35 to 0.56 is kept whole in `docs/history/architecture-by-version.md`; CLAUDE.md is a map;
  DEVELOPMENT.md is current; the third review is `docs/briefs/2026-12-13-claude-review-0.56.md`.
- **Not seen (no window)**: whether this was all of what Fen saw. To try: Site A, work area on, switch
  the minor contours off and on; then Advanced › Testing › Check the view.
- Issues read: #28 (QGIS crash at start, baswein) and #5 (daylight edge): nothing changed in them; both still
  need Fen or the reporter. #28 is planned for 0.60 (nothing of Ridge loaded at the project chooser).

## 0.56.0: the wall's corner, ends and mesh; Exports; spots by a click

Fen on 0.55.0 (261212 19:39 to 19:54): "The retaining walls are working really well, just a few minorr issues."

- **The hole and spike at the wall's corner** (Site A): at a corner the line square out from the wall missed
  the pad beside it and met a base 20 and 49 ft away, so the foot there was set 0.4 and 1.1 ft too low. Where the
  nearest base on that side is much nearer than the one the line met, the nearest is taken. Test:
  `test_round_a_pads_corner_the_wall_keeps_to_the_pad_beside_it`.
- **A fan of triangles hanging over the next tile** (found while testing the ends; since 0.54): the wall's outline
  was cut to a square 5 % wider than the tile, so a wall near a tile's edge left triangles past the edge, the
  ground up to 1.4 ft off 10 to 15 ft past the wall's end in the test. A tile is cut to its own square now.
- **Where there is no base, and past the ends, the ground slopes to the ground as it was at 1 in 3**
  ("Where no base: slopes to ground at 1:", in place of the distance). `WallBlend` is no longer read.
- **A better-formed mesh beside the wall**: a point at least every 2 ft wherever the wall moves the ground, the
  unmoved points round them, rings of points round each end; a tile's old edges no longer kept where the wall
  reshapes the ground (they cut the new points into slivers).
- **A stepped top never steps on a corner**: level round it, risers always square across the wall.
- **Blender, Refresh**: in the foreground unless Preferences › Refresh in the background is switched on, so the
  panel stays as it is. (Not "greyed out", as first said to Fen: a greyed panel still reads the IFC while the
  background Refresh writes it. Said to him with the build.)
- **Blender, spot elevations by clicking**: Labels › + › Click on the terrain; keeps placing until Esc or a
  right click.
- **General**: Exports (closed at first) above Advanced, holding Linework (DXF) and AR under carets of their
  own; Phases and Design states each under a caret (open at first); Labels has a checkbox like the rest.
- **The project was opened twice at each start in Blender** (his diagnostics): once as the file Bonsai had
  loaded, once by the .blend's reconnect. Open already: left alone.
- Not tested here (no window): the click tool's crosshair and the real ray onto the terrain, the carets'
  remembered state, the foreground Refresh's feel on Site A. The 0.15 ft hump where a held-back slope
  would have met the ground (0.55's threshold in `own_side`) is still there by design.
- The brief for whoever takes Ridge on: `docs/briefs/2026-12-12-claude-reviewer-brief-0.50-to-0.56.md`.
- Issues read: #28 (QGIS crash at start on 0.33.4, baswein) and #5 (daylight edge and proposed grading): both
  still need Fen or the reporter; nothing changed in them.

## 0.55.0: Ridge always on its own; the retaining wall's ends, top and reach

Fen on 0.54.0 (261212 16:42 to 17:21): "Working a lot better re the retaining wall"; then his list, agreed point by
point before building.

- **Ridge never attaches itself to Bonsai** ("I would prefer to keep it totally out of Bonsai on the front end -
  Ridge always standalone"). His diagnostics said `mode: bonsai`, which he had never chosen: a .blend saved while
  Bonsai held the IFC has Bonsai load it again when the .blend is opened, and every 2 s Ridge attached itself to
  whatever Ridge project Bonsai had. His save then went through Bonsai's (and failed that afternoon), and
  Bonsai's own Undo ran on the same file (the best lead yet on his Ctrl+Z crash). Now Ridge opens that file on
  its own and says so once; a .blend that remembers Bonsai mode is reconnected on its own. Bonsai mode is only
  what "Open in Bonsai" and "Use Bonsai project" ask for by hand.
- **The ground beside the wall runs square out to the first base it meets, and stops** (his rule: "then we don't
  have to set a distance"). 0.54.0 took the base nearest each point of the ground up to 50 ft off, a path's far
  leg, over the slopes between: on Site A 64 points 20 to 40 ft from the wall moved, up to 1.9 ft ("that
  strange extra grading near the path"). On his file now nothing further than 12 ft from the wall moves by more
  than 0.04 ft. "Meets grade within" is "Where no base: meets ground within", and only that. (A distance limit
  was built first as 0.54.1 and never delivered; this replaces it.)
- **Each end has its own group** (Start, End): the wall tapers inside its length or past its end; the two sides
  meet at a height between them (halfway unless set), the ground behind coming down to it and the ground in
  front coming up to it, each at its own slope (1 in 3 unless set). An end that tapers past the wall's drawn
  end carries on by exactly what its slopes need. ("The ground always has to meet at the end of the retaining
  wall, right now it seems like the mesh is doing it in a kind of uncontrolled way.")
- **Top: Follows the grade (default) or Stepped**, a pulldown of its own above Wall thickness. Stepped: level
  runs, each a whole number of step heights below the highest, stepping straight down once the ground behind has
  dropped a whole step; the ground itself never steps. Step height shows only when Stepped.
- **Fillet** for the whole wall and at a station, as an Alignment has them.
- **The wall's body turns its corner** (it was set out square to each stretch: cut short outside a bend, folded
  inside it).
- **Rail Preview** shows a wall's two faces at their heights and, each side, the edge of what it will grade.
- **No "Free standing" type**: an Alignment with a retaining wall in its cross-section is that already (Fen:
  "couldnt I just do this exact thing with an alignment and a retaining wall cross section just on one side?").
- A wall from before 0.55 whose end "Steps down" has a Stepped top; its typed taper lengths are no longer read.
- **Still not seen without a window**: the spiky ground past the wall's end in his screenshot (0.54.0, "Tapers
  past its end"). With his settings on his file, 0.55 changes nothing beyond the wall's own band; whether that
  was all of it is for his eye.

## 0.54.0: the retaining wall, built again where it meets the terrain

Fen tested the wall on Site A in 0.52 (261212 13:39): "still significant issues ... Id really like this
retaining wall feature solid, it will be used a lot." Agreed 13:46 and 14:00: level top with the uphill grade, the
other side existing ground where there is no operation, no wall where nothing is retained, the ground never
steps, top and foot "should act like TIN break lines between the upper and lower operations".

- **Found on his file**: the wall only re-heighted the terrain's own points, so a 2 ft drop was spread over 4 ft
  of triangles (the slope into the back of the wall, the odd slope at its foot); the lower side dipped a foot 5
  ft out; everything within 150 ft was graded again by "the operations on that side", and Pickleball Path, on
  the right, lost its grading where its hairpin comes round to the left (the jagged bump); choosing a Start or
  End failed outright (a word taken for a number) and nothing said so.
- **Now** (ARCHITECTURE §5.9, `wallop.Shape`): the two faces are break lines in the terrain; the ground is flat
  from each face to its neighbor's base (measured on Site A: 1047.55 behind the wall to 0.02 ft of its back
  face, 1045.59 from its foot outward, the whole drop under the wall); the wall starts from the terrain as graded
  so far and decides point by point which operation it holds back.
- **Top offset, Foot offset** (new, both apps): the whole wall's top and foot, and the ground with them.
- **No "Use" pulldown** on walls or Alignments. New walls taper inside their length; "Steps down" steps only the
  wall's top. The wall stops where nothing is retained. The + menu's icon in QGIS is the Alignment's.
- **Speed**: the wall's own work on Site A is about 3 s in the test sandbox with other work running.
  **Most of the wait after any terrain change is not the wall**: the whole view is drawn again (10 of 11 s here),
  half of that the ground as a solid for the whole site (Fen's log: 8 to 10 s each time). Open: draw only what
  the changed tiles touch (§18).
- **Not reproduced without a window**: the terrain's surface gone after a contour switch; the ground open with a
  wall; the minute-long wait switching the wall off (11 s here). Flagged in §17.
- **Tests**: `core/tests/test_wallop.py` (flat to both faces; an operation that wraps round the wall; offsets;
  every option through Refresh, save and reopening; 15 walls of every shape by every end, each tile a sound mesh
  and tiles meeting point for point).

## 0.53.0: Undo and Redo

Fen 261212: joined to Blender's Undo "if it can be made safe and stable"; arrows left of Refresh in both apps.

- **Blender**: Ctrl+Z and Ctrl+Shift+Z step Ridge's file together with the scene, one step a press. Every
  operator and every panel field marks a step when it is done; a Refresh is one step, in the background too.
  Ridge's steps are in Edit, Undo History under the button's own name ("Refresh"). Blender records each itself
  when the operator has finished (Ridge never asks for a step from inside one: on Site A that step stopped
  Blender at the next Redo). Buttons that change nothing, and Save, make no step. An edit not yet applied survives the Undo of
  a Ridge step made after it. After a Save, Undo still works; the panel says Not saved again.
- **QGIS**: Undo and Redo arrows left of Refresh, in the Ridge menu, Ctrl+Alt+Z and Ctrl+Alt+Shift+Z. The tip
  names the step ("Undo: Add hardscape"). With edits drawn and not yet applied it does nothing and says so
  (QGIS's own Ctrl+Z undoes the drawing).
- **When it cannot follow** (a step older than the 30 kept, a file merged at Save since, an Undo during a
  background Refresh): the file is not touched and the panel says so. **Off switch**: Advanced, Testing, "Ridge
  joins Blender's Undo".
- **Tested with Blender's real Undo and Redo**: the file compared entity by entity after every press; 30 presses
  at random among Ridge actions, Blender's own, Undo and Redo, with the view check after each.
- **Found on the way**: IfcOpenShell's alignment functions begin and discard a recording of their own, which
  threw away Ridge's (guarded); re-making the ground after an Undo brought Blender down at the next Redo
  (nothing is drawn after an Undo now; 0.52 has the same correction); a new model's count of writes could start
  from another file's.
- **A fault of Blender's own, found on Site A**: after Undo or Redo a collection can keep an out-of-date
  list of everything under it, and reading it stops Blender (plain Blender 5.3 does it with no add-on loaded,
  without a window; whether with a window too is not known). Ridge has Blender drop those lists first thing
  after every Undo and Redo (0.52 too). Site A after that: Undo and Redo of a terrain-rebuilding Refresh
  four times over, 0.7 to 1.0 s each, the file exact both ways, the view check clean.
- **Off by default in Blender** (Advanced, Testing, "Ridge joins Blender's Undo"). On 0.52 Fen's Blender stopped
  at a Ctrl+Z (261212 13:38, Site A, a retaining wall selected): inside Blender's own rebuild of the scene
  after the Undo (`DepsgraphNodeBuilder::build_materials`, a mesh whose material list was missing). Not
  reproduced without a window, in 0.52's code or 0.53's, with the same file and wall, the rebuild forced after
  every step (the tests now force it too). Until it is understood the join stays off; with it off, Ridge's
  operators still make Blender steps (scene only), and after an Undo the next Refresh draws from the file.
- **Not undone, by design**: a saved file, a DXF export, the office library; one app's steps from the other.
- **GitHub issues** (principle 16, new: read at every build): #28 (QGIS crashes at start with Ridge installed,
  a colleague's Mac, Ridge 0.33.4) and #5 (daylight edge and grading differ) are open; see the brief.

## 0.52.0: the ground closed whatever cuts it; hairpins; the QGIS panel

Fen 261212: "would be good to make sure that whole soils, soil thickness, work area, section feature is bullet
proof." Stress on Site A: ten odd work areas (a sliver, an L, one with a hole, two pieces, half off the
site …) by Soils on and off, four earth depths and each kind of section cut, the ground checked each time with
the core's own closed-solid checks.

- **Blender's Undo and Redo, a safeguard**: after its own Undo or Redo Blender (5.3) can keep the list a
  collection remembers of everything under it when a collection under it changed. On Site A, reading
  `Context.all_objects` after Redo of a Refresh stopped Blender (found building 0.53, without a window; not
  confirmed in one). Ridge's handler now has Blender drop those lists first (`_on_undo`); nothing is changed.
- **Found**: with Soils on, the ground cut by a work area or an exact section was open in 12 of 15 cases (3 to 71
  open edges, slits between wall steps, points up to 0.15 ft above the terrain). With Soils off, and with nothing
  cutting, it was always closed.
- **Cause** (as old as the Fill band): where one step of the edge had a cut at one end and fill at the other, the
  Fill band was drawn from the surveyed ground at the cut end. **Fixed** in `soils.skirt`; 26 of 26 cases closed.
- The made-up site's ground is now graded in waves under five odd work areas, with the soil and without.
- **Check the view** now checks the ground itself is closed; its false alarm for a work area bigger than the
  site is gone; a work area wholly off the terrain is said in the panel (everything vanished without a word).
- **Hairpin corners**: IFC has nothing against them. IfcOpenShell rounds some the long way round; Ridge turns
  those the short way after writing, and in files already written (`stations.mend_arcs`).
- **QGIS**: a list keeps its options form while what it shows is the same. Every tab pictured before and after:
  identical. Refresh 10 to 25 % quicker by tab (less than hoped: the forms were not most of it).
- **After Blender's Undo, Ridge draws nothing and removes nothing** (corrected from 0.50, which re-made the
  ground stage there): Blender's Redo counts on what the step held still being there, and pressing Redo after
  that brought Blender down (found by 0.53's tests, which press Undo and Redo at random). What Ridge remembered
  is let go; the next thing it does draws what needs it.
- A model a project takes starts its count of property writes from nothing (it could start from another
  file's, by its place in memory, and draw once more than needed).
- Looked at and left: the "10 s ground" seen in the stress was several things changing at once; the whole-site
  ground with Soils on is 3.2 s on its own.

## 0.51.0: after a second review of the whole project (docs/briefs/2026-12-11-claude-review-0.50.md); no new features

Fen 261211: "Nothing should refresh that hasn't been changed, unless necessary. It seems like a lot of the errors
and performance issues have to do with needless refreshing." That is principle 15, and 0.51 guards it for
everything at once: **the quiet Refresh test** in each app.

Measured on Site A in the same sandbox as 0.50's table:

| | 0.50 | 0.51 |
|---|---|---|
| Refresh, nothing changed (Blender) | 2 s | 0.5 s |
| Refresh, nothing changed (QGIS) | 1.7 s | 0.6 s |
| Open (Blender), from the second time | about 40 s (34 s when measured again) | 20 s |
| A whole redraw with nothing changed (Blender) | 9 objects renamed, 7 more given new data | nothing touched |

- **QGIS drew every layer again at every Refresh** of a project with any hardscape in it (the report counted
  the hardscapes there are, read as "changed"). Blender's Refresh did the same: it is why 0.50's was still 2 s.
- **An automatic project area whose operations reach past the survey's edge** "grew" to the same area at every
  Refresh: the existing terrain's zones made again, their properties written again, the view drawn again.
- **Blender**: stations and rail previews no longer change name at a redraw; the Alignments' and Areas' curves,
  each context layer and the cut and fill solids are kept when unchanged (they were removed and made again).
- **Opening in Blender**: the ground under the point cloud's 3 million points is kept on disk (10.7 of 34 s).
- **The file**: a line all at one place no longer loses its list of segments when tidied (invalid IFC; 13 in
  Site A, repaired at the next save).
- **One place** lets go of what Ridge for Blender remembers about a project, with a test that finds a new one.
- Fen's decision: a state's copy of an operation stays whole (no station-by-station overlay).
- Not done, and why: the QGIS panel's forms (cannot be seen headless, eight places in the dock); the seam skirts
  (works; in the quiet test); large files split (needs Fen); the Alignment's IFC curve at a hairpin (the
  library's output; flagged §17); Ridge's actions in Blender's Undo (a design question: the review's R1).

## 0.50.0: a stabilising build, no new features (Fen 261211, after the review of 0.48: docs/briefs/2026-12-11-claude-review-0.48.md)

Measured on Site A in a two-core sandbox (Fen's Mac is faster; the proportions hold):

| | 0.48 | 0.50 |
|---|---|---|
| Open | 60 to 78 s | 42 s |
| Refresh, nothing changed (Blender) | 15 to 40 s | 2 s |
| Any switch with nothing to do | 1.5 s | 0.1 s |
| The ground's solid | 384,000 faces, 15 to 17 s | 51,000 faces, 3 s |
| Soils on or off | 6 to 7 s | 1 to 2.4 s |
| Stop a section cut | 3.9 s | 2.6 s |
| Work area off | 4 to 15 s | 2.5 s |
| Save (Blender) | 21 s | 8 s |

**The file**
- Ridge for Blender wrote the retaining wall it had drawn into the IFC as a new object at every Refresh and Save.
  Only an element's own kinds can be read as the user's now (`view.ELEMENT_KINDS`); the copies already written
  are removed when a file is opened (`retaining.remove_strays`).
- A retaining wall is written only when it changed (its shape's key kept on it), and its old shape really goes
  (it was left in the file). A Refresh with nothing changed changes nothing in the file.
- The same for hardscape bodies (`Ridge_Hardscape.BodyKey`) and for layers' looks: both were written again at
  every Refresh in QGIS (a fill's opacity was stored to three places and compared at four; 11 entities a Refresh
  on Site A). Checked on Site A in both apps: three Refreshes with nothing changed leave every
  entity in the file as it was.
- A context layer that came with a column named `ridge_guid` (it was once a Ridge layer: Site A' contours)
  got that column twice, never matched the layer QGIS held, and was made again, in a new color, at every
  redraw; the new color was then written to the IFC. One column now.

- Advanced › Plant models: a model in use could be offered for removal as an "older copy" once the .blend was
  saved (its path compared as written, not as the real path). Found through the test that failed only in a run.

**Stability**
- The cuts colored by soil horizon are a mesh of their own over the terrain, cut along the lines between
  horizons, in plain materials: the same in Solid, Material Preview and Rendered. Before, the terrain's material
  read 2 values a band from every point (18 on Site A) and Blender's viewport takes 14.
- Ridge follows Blender's Undo and Redo: it forgets what it drew and draws from the scene as it now is.
- The terrain's material is applied only when it differs (it was taken off and put back at every update).
- In a design state, an operation's id always means the state's own element. A second change sent with the id
  from before the first (a panel row, a hovered station) read Base's values and wrote them over the state's: a
  station's own elevation went back to inherited.

**Speed**
- The ground's solid is made only when what it is made from changed (the region, the terrain meshes, the soils,
  their colors, the earth's depth), not when anything at all was written. Its underside is a cap: the walls'
  feet, rings stepping in from them, a wide grid made finer only where it would hang far under the soil. Its walls
  have only the points they need (one panel where the ground and the soil run straight, up to 12 ft).
- A line's mesh is made only when its pieces or the cut changed (72 were made again at every update).
- The terrain sampler finds each point's first triangle, and each point's tile, without sorting pairs.
- The ground is not made before the terrain is drawn (it was made twice while opening).

**Checking**
- Advanced › Testing › **Check the view** (Blender): random changes of the display switches in the real window,
  the scene checked after each, the switches put back; what it finds is copied to the clipboard.
- Copy diagnostics has each drawing step's seconds for the last update; a slow update is noted in the log.
- `tools/test.py`: the Blender suite in 20 processes (each stayed under 2 GB; with 5 they were killed for memory
  on a 7 GB machine), and a killed process is said to be killed.

**Found and not changed** (for Fen to decide)
- A design state holds a whole copy of an operation it changed, so what Base gains afterwards (a station added,
  the line moved) does not reach the state. Fen's intent is that a state holds only what it changed. A plan for
  stations is in ARCHITECTURE §18; it changes how states are stored, so it waits for his go.
- GitHub's automatic checks do not run: the account's billing or spending limit.
- Still to do from the review: the ground moving the terrain's seam skirts (§17), objects renamed `.001` at each
  Refresh, the QGIS panel's half-second refresh, the four very large files.

## 0.48.0 (Fen 261211 06:41: "build those retaining wall features now"; ARCHITECTURE §5.9q)
- Retaining wall in the + menu (its own kind in the list).
- Each neighbor's base carried flat to the wall (the pad flat to its foot, the path's edge straight across to its
  top); the wall along its whole drawn length.
- A station sets the wall's top, foot or face; each end steps down, tapers inside, or tapers past its end.
- Bezier Areas, Alignments and walls in Blender: handles kept, graded along the curve; heights straight between
  points, except a wall's top, which follows its curve.

## 0.47.0 (Fen 261210 20:40: "rolling in the ecological system"; ARCHITECTURE §5.9p)
- Bio › Habitat Pattern: woodland patches (area, interior beyond the edge depth, shape) for the state shown some
  years on; vernal pools from a context layer with Calhoun & Klemens's checks; drawn in both apps.
- Edges by what they face (hard, soft, open) and corridors between patches by what they cross (stepping stones,
  open gap, broken); in Blender all as translucent volumes over the canopy, fading upward.
- Clearing: Habitat: before and after (woodland and interior, and Forman's change it is).
- Corridor quality: each link rated by its narrowest continuous cover, its gaps and its length (strip, line,
  stepping stones, open gap, broken; Good/Fair/Poor); vernal pools within 1,550 ft linked. Method and which figures
  are Ridge's start: docs/briefs/2026-12-09-claude-ecology-proposal.md, "Methodology as built".
- AR: Size, Tabletop 1:200 (default), 1:100, 1:500 or Full size (Fen 261210: the full-size file showed glimmers);
  a full-size model's float on sloping ground is said.
- Fixed: Lib › Materials' preview redraw after the project closed raised in Qt's event loop (it aborted a test run).
- Next: the species-group table, edges in section, barriers and crossings (the proposal's steps 2 to 4).

## 0.46.0 (Fen 261210, evening list, second half; ARCHITECTURE §5.9o)
- Stairs: a hardscape of their own (an IfcStair), from a line or in an Alignment between two stations; Highest
  riser, Shortest run, Width, Structure depth; risers all equal; "too steep" said.
- Hardscape: Merge where they meet, within 0.5 ft (above the list): gaps filled, overlaps shared, seams drawn
  (both apps, DXF), each its own material.
- Structures: Link an architect's IFC…: read from their file, placed by its map position, moved and turned as one,
  its layers' eyes (their file's own visibility first).
- Blender: a phase's, a spot's and stairs' option pulldowns (0.45's phase and spot options had none in Blender).

## 0.45.0 (Fen 261210, evening list; ARCHITECTURE §5.9n)
- Save IFC as… works from the button and the Ridge menu (QGIS: a click's "checked" taken for the file name).
- Deleting an iteration deletes only it: those made from it stay, with its changes.
- General › General: Phases and Design states as lists (one ticked, ▲ ▼, options below); the pulldowns stay on top.
- Every list: a type pulldown (its own types) and a search.
- Labels › Spot elevations: free or on a vertex or station; circle, cross, number; QGIS, Blender, DXF.
- Context layers and linked drawings beneath the design (a box each); the overall limit of grading (preview, DXF).
- Retaining walls: Cut and fill holds the fill (cut from its top, fill from its foot); the Retaining Wall operation
  (an Alignment's Use): each side keeps its own grade, the wall from the lower to the higher. Station overrides and
  end tapers: next.
- No "Set where PDAL is…" in Advanced.
- **Next, 0.46**: stairs (in an Alignment between two stations, and free-standing), hardscape merging with seams,
  linked architects' IFC buildings.

## 0.44.0 (Fen 261210, nineteen notes on 0.43.1; ARCHITECTURE §5.9m)
- **GitHub issue #28 (QGIS 4.4 crashed at its start screen with Ridge's libraries installed).** The crash
  report: a Python listener on the map's drawing signal running on a broken Python, with a numpy from
  outside QGIS loaded ahead of QGIS's own. Fixed both ways: Ridge's dependency folder now comes AFTER
  QGIS's own folders (what QGIS has is always QGIS's), Install pins numpy and shapely to QGIS's versions,
  and the map-timing listeners are the panel's own methods, taken off at close-down. Not reproduced on a
  Mac with QGIS 4.4 here; to be confirmed by the reporter. Tests in `qgis/tests/test_setup.py`.
- Stations stay with their vertex (one dragged far while one is added); S1, S2 … in order along the line; Stations at
  every vertex (asks first) and Add stations to new vertices; stations follow a line being edited before Refresh.
- Deleting every station in an iteration no longer makes a copy of the Alignment for each (Fen's file keeps 8 hidden
  leftover copies, visible nowhere).
- The Alignment solid black, as graded dotted black; rail preview only base (red) and daylight (solid orange); the
  grading lines over the hardscape in QGIS. Labels apart with leaders, the top line bold.
- Work Areas: a list (one used); + from selected, drawn, the property boundary. Blender: the work area cuts as a
  solid with its soils; a section cuts within it.
- Sections: scale bar upright, 0 25 50 100; a new one cuts at once; its camera hidden.
- Entourage: added again after being deleted; on the ground as it is moved; Human; the log flood (ridge_mesh_hash).
- Lib › Materials: color, pattern or picture, scale; office library; preview to scale; assemblies' layers choose them.
- Bonsai row gone; QGIS's CRS picker for CAD; American spelling; CAD black drawn white in Blender.
- Blender: a state switched back to is quick (Site A 27 s → 23 s first, 9 s back); opening unchanged.
- **Next build** (Fen 261210 14:18, retaining walls, with screenshots of the profile preview): "Cut and fill" draws
  the same as "Cut only". Wanted: the wall at the fill side, its top at the base, the cut slope from the wall's top
  (the base's edge), the fill slope from the wall's foot (the wall drops the fill). Proposed: "Cut and fill" does
  exactly that (no new setting); reproduce in xsections/sections first.
- **To design with Fen** (261210 14:42): a Retaining wall terrain operation between two operations whose limits of
  grade overlap (Pickleball A1 and Path L1): a line with stations setting its top (bottom flat or per station);
  perpendiculars to the neighbors' base edges, the wall meeting their grades; each side slope stops at the wall's
  face; written as IfcWall, listed under Hardscape. Options and questions sent to Fen; nothing built yet.
  Agreed (261210 14:51): top and bottom inherited (gray) from the higher and lower neighbors' grades, any station
  overriding; each point follows whichever operation it hits first at right angles (several along a wall), live;
  the face on the lower side, automatic per point (flips mid-wall), a station's override; each end: inside taper,
  outside taper, or the wall stepping down (proposed default), with a length. Open: a wall drawn over an
  operation's flat base (proposed: warn, change nothing).

## 0.43.1 (Fen 261210, morning notes)
- Stations keep their vertex when vertices are moved and one added; one that loses it is named.
- Station lines rail to rail across the base; hover and the "?" pop-up anywhere along a station's line; Esc (and a
  right-click in QGIS) leaves the pop-up menu; picking a row keeps the panel's place.
- QGIS 4.4: General's Phase and Design state rows and the DXF rows shown (widgets of their own); the Work Area's
  mask works. Work Area: Draw new… in both apps.
- Rail preview: base rails solid red and heavier, daylight dotted orange, fillet preview dotted black; the
  Alignment's line black.
- Fillets: a whole leg beside a sharp corner; a radius cut down is said. ARCHITECTURE §5.9l.
- **Next build** (Fen 261210 09:52, QGIS 4.4): in a new iteration ("Iteration 2", Proposed), deleting all of a
  Linear's stations left many copies of it in the Operations list (L1 "Pickleball Path 2" five times or more).
  Reproduce first; held for the next build.
- **Next build** (Fen 261210 10:20, Blender 5.3): entourage added, deleted, then added again: "Add to Ridge" says
  "… is already in Ridge" though Entourage + Objects is empty. `entourage.refused` trusts the object's Ridge id
  (`view.GUID`) alone; an object copied from one Ridge kept (".046") or left after its element went carries it.
  Check the id against the IFC; reproduce first. Ecology held.

## 0.43.0 (Fen 261209, built overnight; plan in docs/briefs/2026-12-09-claude-build-plan-0.42.md)
- **Coordinate systems**: the office's EPSG code (General): the DXF in it, linked drawings read in it, exact (Blender
  by the fit QGIS keeps at save); a point cloud in another system converted on the way in (QGIS, PDAL).
- **Alignment**: the line as the base's centre, left or right edge. **Stations**: a label on hover with labels off,
  a click picks it, and All stations as a table (QGIS).
- **Work Area** (General, below Section Views): display only, from a selected closed shape.
- **Lib**: hardscape's layers in Lib › Assemblies only; Lib › Plants (what a species is; Bio keeps the plants);
  cross-sections in the office library (Save to office, Bring into project, Update from office).
- **The Ridge menu** in both menu bars, on the right-click menus, the tabs by the mouse (Ctrl+Shift+R).
- **Also**: Add to Ridge takes the active object and says why not; a changed linked drawing is said, never read by
  itself; point clouds not kept in the .blend (64.8 to 34.1 MB on Site A); Blender's tabs inside the Ridge
  caret; soils' C horizon and no-survey ground coloured apart.
- **Not in this build**: the base's outside edges filleted by vertex or station; changing a plant's species in Bio.
  Next, 0.44: ecology first round. ARCHITECTURE §5.9k.

## 0.42.0 (Fen 261209: his first day on 0.41, 25 notes; plan in docs/briefs/2026-12-09-claude-build-plan-0.42.md)
- **Stations redone**: one list (the Vertices list gone); Heights: Profile leaves the line where it was; a station
  is (inherited) or pins the line (custom elevation, slope before, on the ground + offset); one slope a stretch
  (before/after); vertical curve None / length / K; fillet "This station only"; a slope limit that flags.
  Lines from before grade as before. ARCHITECTURE §5.9j.
- **Fixed**: the slow open (a wide linked drawing: 75 s to 32 s without Bonsai); DWG layers switching on in
  Blender; "leave out the ground" freezing; the X not staying closed; the add-to-Ridge error box; QGIS selecting
  geometry, jumping to the top, switching on advanced digitizing, the asterisk after Ctrl+S; the missing
  cross-section pencil; a choice with an empty value not pickable in Blender.
- **Changed**: CAD settings inside the CAD caret; Soils with "Soils (SSURGO)" and "SOCMA"; Terrain Analysis off in
  a new project; Phase and State in General again (QGIS); the project's centre as latitude and longitude (IfcSite;
  Sun Position); a search box over the long lists (QGIS); units on numbers beside another field; QGIS shows no
  drawing options for a point cloud.
- **Not in this build** (next, 0.43): the Alignment's line as an edge of the base (it touches every reader of the
  line: deferred rather than rushed); Work area; hardscape and plants in Lib with the office library standard;
  coordinate systems for AutoCAD in and out; the Ridge menu and the rest. Then 0.44: ecology first round.
- **Measured, not fixed**: Blender saves on Site A (view drawn again 14 s, IFC 3 s, .blend 8 s at 65 MB).

## 0.41.0 (Fen 261209: sharp corners, Alignments, the DXF export)
- **Corners**: every line of a cross-section is its true offset at a corner; nothing crosses. Outside corners
  are sharp unless the corner has a fillet (Fen: "totally sharp"); walls and the graded ground follow.
  Alignments with a bend regrade once.
- **Alignment** is the word shown for a Linear (Civil 3D's). Nothing stored changes.
- **DXF export** (General: Export linework (DXF)…, Refresh export): the open state's finished linework, map
  coordinates with heights, on the office's CAD layers (`CadLayers.csv` in the office library), pens by
  colour, status (-E, -N or -N1 -N2 by phase, -D) and design state (a number after it) in the layer names; the file is remembered
  per phase and state. Its notes say what was left out. `ridge_core/cadexport.py`; ARCHITECTURE §5.9i.
- **Fixed**: a walled (or crowned) Alignment failed the exact grading of every tile and was graded the rougher
  way, said only in the log (0.38 on).
- **Still to come from Fen's list** (next build): the base's outside edges filleted by vertex and station; the
  Ridge menu in the top bar (with its contents as an indented text list for Fen to edit); right-click menus;
  a pie of the tabs on Ctrl+Shift+R; hover information when labels are off; the office library as an IFC for
  cross-sections and assemblies (and the CAD layer table as IfcPresentationLayerAssignment); in the DXF:
  curbs, vines, contour labels, dimensions, Land F/X plant symbols.

## 0.40.0 (Fen 261209: the interface in groups, build 1 of 2; brief in docs/briefs/2026-12-09-claude-interface-groups.md)
- **Five tabs**: General, Geo, Bio, Anthro, Lib (words only in Blender). Each shows only its sections, in the
  order Fen gave. A sub-section goes with its parent.
- **Lib** (the library): Cross-sections and Assemblies. Where one is chosen there is a pulldown and a pencil;
  the pencil goes to Lib with that one selected, and Back returns to the tab it came from.
- **Carets of their own**: Soils (with the soil carbon study, out of Terrain), Working Together and Interface
  (out of General). Assemblies left Hardscape's and Planting Areas' carets for Lib.
- **The Ridge caret above the tabs**: the icons and the status words; Phase and State side by side; the
  Timeline's Year and Section Views' switch. In QGIS it is not part of the accordion. The + / edit / bin of
  Phase and State stay in General.
- The sections menu by the mouse (Ctrl+Alt+R) picks a section's tab with it.
- **Next (0.41, 0.42)**: see the brief: the Ridge menu, right-click menus and the pie; hover information; the
  base's edges filleted by vertex and station; rails that cross at a sharp corner.

## 0.39.0 (Fen 261208: "please build everything described")
- **Fillet by vertex and by station**: a vertex can have a radius of its own (Vertices, under a Linear: Fillet,
  "Its own"); a station can set the radius from there on (Stations: Fillet, "From here on"), until a later
  station sets another. A vertex's own comes first, then the station's, then the Linear's Fillet. 0 is a sharp
  corner. The same line is drawn, graded and written as the IFC alignment.
- **A piece tapers over a distance**: a piece that tapers at the next station (a retaining wall, a swale, a
  curb, a shoulder) has Taper over (0: all the way, as before) and Tapering: ending at the next station (full
  size until then) or starting at its own station. A retaining wall tapers in height and keeps its thickness.
- **Retaining walls under Hardscape**: each wall a row ("L1 Retaining wall 1 (left)") with its eye; its height,
  thickness, cap, batter, where it is built and its assembly are edited there and stored on its cross-section's
  piece (the options say how many Linears follow); its length, volume and carbon below; selected, it is the
  HUD's Selected column. The bin says where a wall is taken out (Cross-sections, Pieces).
- **Several rows selected in Blender's lists**: a dot at the start of each row adds it to the selection (Shift:
  every row from the picked one to it); the eye, Run and the bin act on all of them, as in QGIS. (Blender does
  not tell an add-on that Ctrl or Shift was held on a click on a row itself, so the click is on the dot.)
- **Still open**: the comb pieces to confirm on Fen's Mac (0.38); a taper on the far side of a station (see §17).

## 0.38.0 (Fen 261208: his test of 0.37)
- **The two shapefiles that disappeared**: a fault of 0.36 (a layer with some lines without heights was never
  drawn). Fixed.
- **The tower and the plane over the side**: heights of exactly 0 in a survey or CAD file are missing heights
  now, at import and in TINs already stored (regraded at the next Refresh).
- **Comb pieces**: side slopes carry on until they meet the ground, across tile edges and between the legs of a
  Linear that doubles back; smaller triangles there. Projects are regraded once.
- **Retaining walls**: clean at corners; Batter (%); drawn as walls in the profile preview (its words in short
  lines, none cut off).
- **Nothing smooth shaded**; nothing of Bonsai's lying on the XY plane under the model.
- **Start off**: Section Views, Cut and Fill by Elevation; a new project starts in Draft.
- **Proposed, not built**: retaining walls listed under Hardscape. **Still open**: Blender list multi-select.

## 0.37.0 (Fen 261208: "try to figure out why the color cuts are undependable")
- **Color cuts**: with a section cutting, what is on screen is the cut's copies, which never got colors
  switched on after the cut was made. The terrain is colored before it is cut, and the cut is made again when
  the terrain's look changes (cut and fill and the other colorings too).
- **Crossing lines** quicker (22 s to about 6 on his project) and not worked out again for nothing.
- **A switch is off altogether**: a section switched off is left out of the HUD's numbers (said under its
  settings); Terrain Operations off shows the starting terrain; Hardscape off leaves the terrain whole (0.36).
- **Profile preview**: the selected cross-section drawn in 2D on a grid, under Pieces, in both apps; Small or
  Large.
- **Still open**: the upright comb pieces (to judge on a file with the TINs rebuilt); finer triangles inside a
  Linear's loop; Blender list multi-select.

## 0.36.0 (Fen 261208: a new Site B project from scratch, his list of nine)
- **The odd survey TIN**: his survey and grading lines, brought in as context, had lost their heights, and the
  TIN inputs form took the first number field (`fid`) as the elevation without saying. Context now keeps the
  heights it came with; the form only ever picks a field named as an elevation; heights far from the ground are
  said. (Context brought in before 0.36 has no heights: bring the file in again.)
- **Property line from an engineer's polyline**: loose lines in any order are chained and closed into the outline;
  an open line is closed straight across, and said.
- **Hardscape off is off altogether**: the terrain is drawn whole under it (no dark band where the paving was);
  only the terrain under the paving is drawn again.
- **Off until asked for**: Show soil lines, Show soil labels, contour labels (both apps).
- **QGIS "modified externally"**: Ridge's second write of the project after saving the IFC is now QGIS's own Save.
- **Section line** (Blender): a curve, so Blender's drawing tools work in Edit Mode; the line drawn last is the
  section. New section: through the middle of the model, drawn, or at the cursor (QGIS: middle, drawn, along the
  selected line). The reader that failed on every redraw in Edit Mode is gone.
- **Faster views**: every line object's pieces welded into whole lines (his contours: 888,000 strokes to a few
  thousand).
- **Cross-section lines** no longer fold over themselves at a tight bend (they are the mesh's breaklines too).
- **Still open**: the upright comb pieces and color cuts by horizon on his Mac (his new file's terrain was wrong,
  so they couldn't be judged on it); the profile preview; finer triangles inside a Linear's loop; Blender list
  multi-select.

## 0.35.0 (Fen 261207: "the section cut and soils are still very shakey ... robust and reliable")
- **Why the cut failed with Soils on**: the reader of the surveyed ground was kept from the first opening of a
  project in a session; opened again, it read through a project already let go, every soil step failed, and the
  cut gave up. Fixed, with a test that opens a project twice.
- **One routine** draws the cut, the ground, the soils and the lines cut to the section, in one order, from
  settings read in one place; a step that fails is said in the panel. Nothing it remembers outlives its project.
- **Ground**: smooth underneath with Soils off; hidden with Show terrain; the terrain's seam skirts never moved
  for good and never above the terrain.
- **Visibility kept**: Blender's section cutting, Exact cut and each list's picked row in the .blend; every QGIS
  checkbox and section switch in the .qgz (the switches were read only when the panel was made). The lists' eyes
  stay in the IFC, shared.
- **Rolling diagnostics** in Ridge Files / Diagnostics, a file for each person and app, a day kept.
- **Panels**: Show terrain is Terrain's own checkbox; an operation's settings, buttons and Advanced are inside
  the Operations caret; the Soils key lists the horizon groups only; QGIS's info icons clear of the checkboxes;
  Hardscape's switch takes the retaining walls and a section's cut copies with it.
- **Not in this build** (asked 261207): the cross-section's profile preview, rails trimmed at tight bends, finer
  triangles inside a Linear's loop.

## 0.34.0 (Fen 261207: his list of fifteen, and cross-sections)
- **Cross-sections** (a caret at the bottom of Terrain Operations, both apps): every cross-section in a list with
  how many use it; + copies the selected one under a new name; the bin asks first when one is used. Each is a base
  (width, crown in inches, cross slope left or right down), pieces outward in any order (swale with depth, retaining
  wall, curb, shoulder; left, right or both; at the next station Stop or Taper to nothing), and cut and fill slopes
  as rise:run or %. Old cross-sections and the presets come in as recipes. New… and Edit… beside the dropdowns are
  gone (the list does both).
- **Retaining walls** are real walls (IfcWall) with an assembly: worked out at each Refresh, solid in Blender,
  outlined in QGIS (Retaining walls), their volume and carbon in the HUD.
- **CAD**: Refresh reads again any drawing that changed (it was only read at open); "All lines one color" under
  Show annotations, with a color picker, white at first.
- **Switches** on every section's caret; Cut and fill by elevation stays off when turned off (Refresh no longer
  turns it on); Section Views off hides the section line.
- **Section line** moves up and down; a scale bar beside the cut (0-50-100-500 ft, set in Advanced (Section)).
- **Rail preview** of the selected operation or of all shown (a pulldown).
- **Blender line weights**: Line widths 0.1; section line, section cut outlines and water table 0.5.
- **The ground's underside** follows below the lowest soil data, never stepped or seen from the side; the far soil
  wall no longer shows through the terrain; no gaps in the section cut lines; section-side linework lifted off
  the surface by its width; color cuts by horizon work on files from before.
- **Grade points at every vertex** include the start (by its elevation).
- **"Color"** is spelled the American way everywhere in the interface.

## 0.33.4 (Fen 261207: vertices, stations list, quicker station edits)
- **Vertices** under a Linear's Stations (both apps): each vertex's station, elevation and slope; type a Slope and
  that vertex and every one after it move (later slopes kept); type an Elevation and it alone moves; Straight
  grade between two vertices. Heights: Keep Z (with Profile, use the grade points).
- **Vertex Labels** (beside Station Labels): number, station, elevation and slopes, in purple.
- **Stations list**: each station's elevation and how its grade is set (and its slope) between ID and Name.
- **Station edits**: the station stays picked; only the lines and stations are drawn again (not every layer).
- **Rail preview**: an operation switched off isn't previewed.
- **Drawing a Linear (QGIS)**: heights QGIS leaves as "no number" take the ground's; one wholly off the terrain is
  said once and not added (it raised again and again until QGIS was force-quit).

## 0.33.3 (Fen 261207: a cap under the soil, grades between vertices)
- **The ground's bottom is a cap on the data**: as deep as each soil goes (0.33.2's flat base gone), never up
  through the terrain; the terrain's seam skirts end inside it.
- **The ground is cut only when the terrain is**, and Bonsai's copies stay hidden after Alt+H (thought to be the
  whole terrain over the cut). Copy diagnostics now says what the views show.
- **Grade points at every vertex** (a Linear's options, both apps): every vertex a grade point by its slope as it
  is now; the stations list shows each stretch's slope; change one and every vertex after it moves with it.
- **Station lines**: with Rail Preview on, a station's blue line stops at its own stretch's rails (on a Linear
  that bent back it ran out to another stretch's, across the map).

## 0.33.2 (Fen 261207: the solid ground, colour cuts and section cuts)
- **A flat bottom**: the ground's underside is one flat base under the deepest soil and under everything of the
  terrain drawn, like a site model's; the walls show the soil's horizons, then plain earth down to the base. No
  more lumps coming up through the terrain, and the terrain's seam skirts ("ghost planes") are inside the solid.
- **Walls on the terrain's own edge**: the outline is where the terrain meshes really are, not their surfaces'
  boxes (walls stood off the ground where the coarser ring ends: "peeling").
- **Colour cuts in Solid view**: each cut face takes a material in its horizon's colour (Material Preview and
  Rendered still choose per pixel).
- **Section cuts**: which section cuts the view is forgotten when a file opens (the switch showed on with nothing
  cut); a touch that moves nothing (Bonsai's) no longer takes the exact cut away; the switch says plainly when a
  cut makes nothing.

## 0.33.1 (Fen 261206: a smaller .blend and Ridge folder)
- **Plant models shared, not copied**: species that show one model share it (each plant at its own height and
  in its own colours); the looks made from a model (fall, foliage, flowers, fruit) once a model. An older file's
  copies are shared when it opens (said). Fen's file had 14 trees, each 3–4 copies of one Botaniq tree.
- **Advanced › Plant models**: kept in this .blend (as asked); **Keep them in Ridge Files** moves each model
  there once and links it. No copy a species in Plant models any more, one picture a model; **Remove the older
  files** deletes what nothing uses (asked first).
- **"Ridge Files"**: the project's folder ("Site Ridge" before), renamed when a project opens, with the IFC's
  paths into it.

## 0.33.0 (Fen 261206: lines, solid ground, Structures, Ridge Points, soil carbon)
- **Lines**: one standard for every line (the linework hub). Contours show in Blender again (they sat on the
  terrain); soil crossings are lines, not tubes, and stop at the section; context lines follow the ground and are
  cut by the section. **General › Interface › Lines**: each kind's weight, in both apps; Blender's Line style
  (Styled or Plain) and widths that grow as you zoom out.
- **The ground is a solid**: walls on every edge and a closed bottom, soil or plain earth (Terrain › Advanced ›
  Earth depth, 3 ft, when Soils are off). "Soil under the terrain" is gone. Colour cuts colour the terrain between
  the crossing lines. The soil Key is grouped by horizon, each horizon under Detailed.
- **Smaller**: minor contours carry on with Major off; Section Views has a main switch; the section's arrow is
  drawn over the view.
- **Assemblies**: Name (layers) in one column; read-only until Edit; Close without saving / Save / Save to office
  (warned); Refresh from office; Used by; marked when it differs from the office's.
- **Structures** (new section): every building, whatever made it; + makes one in the IFC; Add selected to
  building; Demolished in; the eye; delete.
- **From Ridge Points** (was From the Point Cloud Plugin; contract 5): `_points.gpkg`; trees within an outline, a
  least height and confidence; Show scanned trees as Plants / Points / Both; each tree's points an object in
  Blender; trunks; walls up to the roof's underside, gable ends to the ridge; steps between roof levels.
- **Soil carbon** (Soils › Soil carbon): RDG's SOCMA study; the long-term change of each phase in CO2e with its
  95% range, grading's disturbance apart, the flags and caveats said; a row in the HUD. Planting Areas have a
  Land cover option.
- Fixed: a building's outline depended on the order its walls were listed.
- Docs: ARCHITECTURE.md brought up to date, carbon (both kinds) and every assumption in §5.10e.
- To come back to: the .blend's size (measure first); the land cover mapping, with RDG's colleagues.

## 0.32.1 (Fen 261206)
- Fixed: Ridge would not load in QGIS 4 ("type object 'Qt' has no attribute 'TextSelectableByMouse'"): two of
  0.32's new labels used a Qt 5-only name. A test now reads the plugin for such names (the tests run on Qt 5,
  which takes both).

## 0.32.0 (Fen 261206: trees and buildings from the point cloud plugin)
- **Point Clouds › From the Point Cloud Plugin**, both apps: choose the plugin's `<site>_pcc.gpkg`, then Bring in
  trees (existing plants of "Unknown tree", their height and canopy from the scan) and Bring in buildings (real
  IFC walls, roof, windows and doors: 6 in wood frame walls drawn from the outside in, an 8 in roof). Brought in
  again after a new run, what you changed is left as it is and said.
- **Buildings list**: each building's "Demolished in" phase; drawn in that phase, gone after it. QGIS draws the
  outlines (Hardscape + Structures › Buildings); Blender the building in 3D, the walls cut by the windows and
  doors (in Bonsai mode, Bonsai's own).
- **Check these**: what the scan was unsure of.
- Built against made-up files of the plugin's contract (v4, a proposal); to check against a real one.

## 0.31.0 (Fen 261205: sections, soils, contours, assemblies, Clearing)
- **Sections**: a line can bend (Subdivide in Edit Mode, or a polyline in QGIS); moving its points works; its
  origin is its middle; the quick cut follows a move and the exact cut comes 0.4 s after it stops (one ground
  reader a cut: much faster on big sites); the soil stays under hardscape (and the corner gaps are gone);
  context and contours are cut too; the water table is blue; "Soil under the terrain" is for sections only.
- **Soils**: Show soil lines and labels; a Key of every colour, adjustable, kept in the project; Info at the
  bottom; horizon colours on the cuts in any view, the terrain's own material elsewhere.
- **Terrain**: Major and Minor contour rows (shown, interval, labels, beyond the property).
- **General › Interface**: the Pop-up menu and the HUD; the HUD's figures left-aligned.
- **Hardscape**: Advanced last; assemblies with row icons (Edit, Duplicate, Save local, Save office, Delete),
  no Show column, and their layers a real list while edited.
- **Clearing**: a new section under Planting Areas.
- Fixed: text over caret titles and the space under Planting (closed boxes watched); the plant list's
  flicker (it followed part of its own selection); GitHub's test runs (scipy; Working Together skips
  without ifcmerge).

## After 0.30.0 (built in 0.31.0)
- **The Scripts and Models Organizer left Ridge entirely** (Fen 261205, "totally separate"): its code,
  tests and a brief are in github.com/fenjoh/models-scripts-organizer. Ridge no longer builds it (two zips,
  not three) or carries its code (`processing_library.py`, the panel's Scripts & Models lists); a test
  keeps it out.
- A brief for a separate point cloud plugin that finds trees and buildings, and what Ridge will take from
  it: `docs/briefs/2026-12-05-fen-earlier-point-cloud-object-finder.md`.

## 0.30.0 (Fen 261205: the solid section, profiles, assemblies)
- **The section cut is a solid** in Blender: the terrain, hardscape and soil really sliced on the section's
  line, its far side and its two ends; soil on every side, meeting the terrain exactly; an underside that
  follows the bottom of the soils; a black outline. "Exact cut" off: the old draft cut.
- **Section drawings**: scale, scale bar, trees as profiles or filled; a species' profile is kept in the IFC.
- **Assemblies list**: depth first, layers in grey after the name, description on hover, Type, Duplicate.
- Sections say where soil between two units is interpolated.

## 0.29.0 (Fen 261205: panels, the HUD, the plants list)
- **Plants list**: a click only selects; carets open, one at each level; it starts with the types; every level
  has every option (grey when it is the level above's); a plant's own values; planting dates; the planting bed
  in Blender.
- **HUD**: a table (assembly, selected, project, Grading, Total), with text size and background settings; the
  click tool is now the Pop-up menu, under the HUD's caret.
- **Terrain** rows aligned, label intervals, Show: Ending or Starting; **Soils** has a checkbox.
- **Section Views**: Depth, three switches, then Section drawing; Cut/Fill is Not shown unless chosen.
- QGIS's trunk marks sized from the canopy.
- Not built yet: see docs/ARCHITECTURE.md §18 ("From Fen 261205, agreed, not built in 0.30").

## 0.28.1 (the review of 0.26 to 0.28)
- An object the section cut hides is no longer read as reshaped; the HUD's readout checks two counters
  before reading everything (60 ms a look on Site B, now none) and says a grading fault instead of
  dropping its lines; `remove_pset` matches `set_pset`. See `docs/briefs/2026-12-05-claude-review-0.26-to-0.28.md`.

## 0.28.0 (Fen 261205: a proof of concept, to try before showing Sasaki)
- **Carbon from the materials Ridge already knows** (`ridge_core/carbon.py`). Every material in
  Ridge's hardscape and planting assemblies has a factor from the **Carbon Conscience Dataset by
  Sasaki** (Version 3, 2024, Table 1c; CC BY-NC 4.0; copied from the workbook Fen sent): kg CO2e a
  kg at its low, median and high, a density, and the carbon held in wood, mulch and compost.
  Carbon of a layer = area × thickness × density × factor. `carbon.SOURCE_ROW` says which of
  Sasaki's rows each Ridge material is counted as (Pavers as precast concrete, Stone dust and Gravel
  base as crushed aggregate base, Wood chips as wood mulch, Landscape fabric as polypropylene
  geotextile: judgement calls, to review). A material with no row is written as "No carbon figure
  yet", never counted as nothing. A project's own figures come first (`Ridge_Project.CarbonFactors`;
  no panel for it yet).
- **Moving earth**: Sasaki's earthwork row (44.02) a cubic metre moved, on the larger of the
  grading's cut and fill.
- **HUD** (General › HUD, the last thing in General: a checkbox with a caret, both apps): on, the
  bottom left of the view says, for the selected hardscape or Planting Area, its area, volume by
  material and carbon; and for the whole project the same over all hardscape and treated ground
  (ground round plants included), then the grading's cut and fill and the carbon of moving it. Under
  the caret: The selected object, The whole project, Carbon figures (Low, Typical, High; the range
  is always written), and where the figures are from. It is looked at again twice a second (once a
  second in QGIS, and when the map's selection changes) and worked out again only when something
  it is made from changed (`HostSession.readout_lines`).
- The toolbar's HUD (click an object to edit it) keeps its name too: two things are called HUD
  until Fen says which is renamed.
- Not counted yet: hauling, installation, replacement over the years, what plants and soil take up
  (Sasaki's Tables 1d, 1e and 5 have these by planting type), plants' own nursery carbon, objects
  and entourage, RDG's own soil carbon map (Fen: to come, for grading and cuts).

## 0.27.3 (Fen 261205, on seeing 0.27.2's render)
- **One soil turns into the next over a distance** (Terrain › Soils › Blend between soils over; 25 ft
  unless set, kept in the IFC as `Ridge_Project.SoilBlend`; 0: a sharp line): half the width each
  side of the line between two soil units, horizons matched from the top go from one soil's depths
  to the other's, a horizon the other has no match for thins to nothing at the line, the water table
  and bedrock blend where both have them, and bedrock only one has gives way toward the line
  (`soils.Ground.here`). Everything drawn and counted reads the blended depths.
- **No block down to a floor** (0.27.2 had one): the soil's walls and the ground's cut face end
  where what is known ends (the deepest horizon; a foot of bedrock where there is bedrock; a foot of
  plain earth where no soil is known), and an underside that follows that depth closes it
  (`soils.skirt`, `soils.bottom_depth`, `soil_view.underside`). The switch reads "Soil under the
  terrain".
- Where bedrock lies deeper than the horizons the survey describes, the ground between is drawn and
  counted as "Not described by the survey".
- The water table: a dotted blue line in section drawings, on the cut face and the soil's walls in
  Blender, and, with "Lines where grading crosses a horizon" on, on the graded ground and the rail
  preview where a cut reaches it.

## 0.27.2 (Fen 261205, his first look at 0.27 on screen)
- **"Cut the view here" didn't cut.** 0.26 set the 3D view's clipping planes, which Blender draws
  only after its own Alt+B tool has made a clipping box (a script cannot). The model itself is cut
  now, by a Geometry Nodes modifier on the terrain, hardscape and soil meshes that reads the section
  object (`section_view.cut_group`, `apply_cut`): faces wholly outside go, faces the plane passes
  through end on it; it follows the line as it is moved, in every shading mode and in renders.
  Plants and objects wholly on the viewer's side are switched off in the viewport and on again
  afterwards (`hide_outside`). Measured in the tests on the terrain as drawn, and seen in a render.
- **The ground's cut face**: along a cutting section, a wall from the ground down to a flat floor,
  the soil's layer cake on it (plain earth where no soil is known): `soil_view.show_section_wall`.
- **The terrain as a solid block** (was "Layer cake round the site's edge": a thin band with no
  bottom, round the project area only): walls round all the terrain, down to one flat floor that is
  closed underneath (`soils.skirt(floor_z=)`, `soil_view._wall`).
- **The soil survey is brought in over all the terrain**, out to the DEM's edge, not the project
  area's tiles alone (`soils.site_extent`). Bring it in again to get the rest.
- **Open**: at true scale 5 ft of horizons is a thin band on a block tens of feet tall; a
  display-only exaggeration of the soil's depth is offered to Fen, not built.

## 0.27.1 (Fen 261204)
- **"Bring in the soil survey" failed with "False: No such file or directory"**, and so did Advanced ›
  Augmented Reality's trimmed IFC (since 0.26): a button's click hands its handler False, which was
  taken for the path, so nothing was asked. Both ask where now; the test clicks the buttons themselves.

## 0.27.0 (Fen 261204): soils
- **The soil survey** is read in QGIS from a state's gSSURGO `.gdb` (Terrain › Soils › Bring in the
  soil survey; also an optional line in New Project): each map unit that reaches the site becomes a
  **soil unit** with its outline, its main component (the others listed by name and share), that
  component's horizons, and the depths to the seasonal high water table and to bedrock or a
  restrictive layer (`ridge_core.intake.ssurgo`). Checked against RDG's Rhode Island geodatabase.
- **Kept as standard IFC** (`ridge_core.soils`): a soil unit is an `IfcGeomodel`, a test pit an
  `IfcBorehole`, each horizon an `IfcGeotechnicalStratum` under it. No solids are stored: depths
  hang from the ground as surveyed, and everything drawn is worked out from the terrain.
- **Test pits**: added at a point (QGIS) or the 3D cursor (Blender), starting as the survey's
  horizons there to type over. A pit replaces the survey for the soil unit it stands in; with
  several in one unit, each place takes the nearest.
- **In sections**: the layer cake under the ground, dark brown at the top fading to dark grey, as
  deep as the survey goes; bedrock ends it; another restrictive layer (dense till) is a line
  through it; the water table a dotted blue line of its own; horizons the grading took away are
  dotted through the cut.
- **What the grading cuts, by horizon** (the Soils caret): cubic yards per horizon and unit, what
  lies below the survey, the hardscape's own excavation by horizon, and flags when the cut reaches
  the water table, bedrock or a restrictive layer.
- **Lines where grading crosses a horizon** (a switch): dotted on the graded ground in both apps
  (brown a horizon's bottom, blue the water table, grey rock), and on a previewed operation's side
  slopes in the rail preview before any Refresh.
- **Cuts coloured by horizon** (a switch): QGIS areas; Blender a colour on the terrain's points.
- **The skirt** (Blender, a switch): the layer cake as a wall round the site's edge, the water
  table dotted on it.
- **Open**: not seen on a screen. Site B is in another state than the survey tried: it needs that state's
  geodatabase. The soil's depths hang from the terrain a design is measured against, so a site
  already regraded in an earlier phase shows that phase's ground as the soil's top. The skirt
  follows the terrain's tiles, not a project area that is not a rectangle. The survey has no
  colour: the browns are Ridge's. QGIS tested on 3.34.

## 0.26.0 (Fen 261204): assemblies, ground round plants, section views, augmented reality
- **A list's main eye** hides or shows everything in one step (`HostSession.set_items_hidden`;
  Blender walks its collections once): Site B hide 4.7 s → 1.0 s, show 13–17 s → 1.4 s.
- **A plant type's defaults** draw again only what they change: a mature size the plants, a date or
  colour their look, a ground treatment its rings (`set_type_default` says which).
- **A plant picked in the view is picked in the list**, both apps (`plantbrowser.reveal`; its rows
  open down to it). Its own row has had **Planted on** since 0.23 (it defaults to its phase's date).
- **Bloom**: flowers show on bare branches (they needed leaves), and the outlined styles turn the
  bloom or fruit colour. A plant's options say its season in words (`plantlife.season_said`).
- **Terrain coloured by its elevation**: a switch under Contours Overlay, stretched from the site's
  lowest to its highest ground; five colours under a caret (`ridge_core.elevation`). Both apps.
- **Assemblies** (`ridge_core.assemblies`): a named build-up of layers is an IFC type
  (`IfcPavementType`, `IfcGeographicElementType`) with a material layer set; hardscape and Planting
  Areas choose one or keep layers of their own. A list with a filter under Hardscape and under
  Planting Areas shows each one's thickness, where it stands (Local, Office, Changed here, Office is
  newer, Office only) and, picked, its cross-section. Edits stay in the project; **Push to office
  library** asks twice; **Refresh from office library** when the office's is newer. The office's
  table is `Assemblies.csv` in the plant library's folder. A starter set of 13 comes with Ridge.
- **The ground round plants**: a planting assembly and a radius, set for a plant type, a species or
  one plant (each over the one before; off until asked for). Rings of one assembly are merged, so an
  overlap counts once, and a Planting Area's own ground wins. Drawn in both apps; area and volumes
  under Planting Areas › Assemblies.
- **Section Views** (`ridge_core.sectionviews`): a line across the site with the side it faces and a
  depth, kept in the IFC; the section is worked out from the design each time. Both apps: a PDF
  (both terrains, cut and fill, hardscape and treated ground at true thickness, the plants within
  its depth). QGIS: drawn by two clicks, shown in the elevation profile panel. Blender: the line is
  an object to move, turn and stretch; **Cut the view here** puts the 3D views' clipping planes on
  it and follows it; **the section camera** is orthographic, square to the cut, as deep as the depth.
- **Augmented reality** (Advanced › Augmented Reality; `ridge_core.arexport`, `ridge_blender/ar.py`):
  a USDZ from Blender for Apple's viewer, its origin at the 3D cursor's spot on the ground with an
  arrow to the north; a trimmed, georeferenced IFC of what is built from both apps, for GAMMA AR
  first, Trimble SiteVision second.
- **Found on the way**: a property set written on an element was written on its type when the type
  had one of that name, so one plant's own ground changed its species (`RidgeProject.set_pset` now
  writes the element's own). Display-only objects in Blender's Planting folder were read as plants
  to add.
- **Open**: nothing here was seen on a screen or a phone. The cut view relies on Blender's viewport
  clipping, which its Solid and Wireframe shading draw; in Material Preview use the section camera.
  The Local/Office tags are a first pass for Fen to review. QGIS tested on 3.34, not 4.4.

## 0.25.0 (Fen 261204): plants in large numbers, the plant model library, report plans in frames
Measured first on Site B (2,160 plants) and a five-times copy (10,800), with Botaniq's models:
- **A change of plant style** swaps each plant's mesh and draws nothing else (`plant_looks.restyle`):
  6–10 s → 0.1 s; with 10,800 plants 44–59 s → 0.1–0.3 s.
- **A timeline or season slider step** reads nothing from the IFC (`plant_looks._facts`,
  `HostSession.prepared_life`): 0.13–1.2 s → 0.05 s; with 10,800 plants 0.7–1.5 s → 0.12–0.2 s. The
  outlined styles no longer read every picture's pixels at each step (`plant_looks.mean_colour`).
- **Billboards** are turned by Ridge itself (`plant_looks.turn_billboards`): only those more than 2°
  off, at most 750 a look. No constraints, so no relationship lines; a view move with 10,800 plants
  197 ms → 58 ms; By distance's 5–12 s freeze → 0.15 s. A plant's turn and size never count as an edit.
- **No two alike**: each plant its own turn and size (default 15%), from its GlobalId
  (`plantlife.variation`), for looks only. Blender's Planting › No two alike.
- **Lighter Complex models** (a switch, with Keep %): a Decimated copy made once per model for the 3D
  view; renders use the full model (`plant_models.light_mesh`, `plant_looks.for_render`).
- **Seasons by material** (experimental switch): one mesh a kind all year; its leaf, flower and
  fruit materials hide and turn patch by patch (`plant_models.season_material`, `plantlife.amounts`).
- **Measure plant display speed** (Planting › Advanced; was "Time each way of drawing the plants"):
  the view turned once round in each style and the sliders stepped, in frames a second (`speed.py`).
- **A Botaniq leaf was black on a Ridge plant**: its material reads `bq_brightness` from the object;
  the model now keeps those numbers and every plant showing it wears them (`plant_models.wear`).
- **The plant model library** (`model_library.py`): a model is worked on once and kept in one shared
  folder under its own name; giving it to a species takes a copy (no working out, no rendering); a
  thumbnail picker under Plant Visualization; its folder and upkeep under Advanced. A type's model is
  worked on once for all its species. A model made by an older Ridge is made again when next used.
- **Cut and fill by elevation's +**: Select a layer…, or Draw on map (a rectangle from three points,
  at any angle: `dimensions.RECT3`; QGIS `rect_tool.py`, Blender's drawing tool). Both apps.
- **Report plans in frames**: both PDFs' plans show the context that is visible now and the terrain's
  contours out to the frame's edge (`report.Surroundings`).
- **A linked drawing's layers** are on and off as the drawing has them (`cad.follow_drawing_layers`).
- **Evergreens**: a Leaf out or Leaf fall left empty (`plantlife.NO_DATE`). **Randomize each species
  around these defaults** in Planting › Advanced. Plant options and By distance under carets.
- **The cache is kept tidy** (`merge.tidy_cache`): once a day at most, when a project is opened.
- **Open**: nothing here was seen on a screen (Ridge's tests have no graphics card): the thumbnail
  picker, the three-point tools and the frames a second are first seen on Fen's Mac. Each species
  still holds its own copy of a model's meshes. QGIS tested on 3.34, not 4.4.

An independent review of 0.23.1 on Fen's Site B project is in
`docs/briefs/2026-12-04-claude-review-0.23.1.md` (measurements, findings, order of work). Three builds follow
from it: 0.23.2 (below), 0.24.0 (each element's properties remembered; Refresh redraws only what
changed) and 0.24.1 (Plantings list, Plant Visualization, terrain rebuilt after a merge).

## 0.24.1 (review of 0.23.1; Fen 261204): Plantings list, Plant Visualization, two rebuilt terrains
- **Plantings list**: a row's caret opens or closes it and nothing else does (a real button in
  Blender; in QGIS the indent and the caret are the target); clicking a name only selects, so a click
  no longer refills the list; an open species can be closed; each level has its own look (QGIS:
  colour, types bold; Blender: an icon per level, single plants dimmer, since a Blender list row
  can't take a text colour).
- **Plant Visualization** (was "Plant library"): with a type's row picked (Trees), "Use selected"
  gives the model to every species of the type without a model of its own (Blender). One given its
  own keeps it.
- **Working Together**: when two people both rebuilt the terrain, it is no longer merged: what
  they authored is merged and the terrain is built again from both (`merge._both_rebuilt_terrain`).
  On Site B the second person could not save; now both TIN changes are kept, 0 conflicts.
- **Open**: the whole view is still drawn again when something changed; the QGIS suite's
  `test_new_contours_only_where_the_ground_moved` sometimes ends the test process on this server's
  QGIS 3.34 (it passes alone, on 0.23.1 too); not seen on screen (Blender 5.3, QGIS 3.34, headless).

## 0.24.0 (review of 0.23.1): only what changed is done again
- **Each element's properties are read from the IFC once and remembered** (`ridge_core.pset_cache`,
  `cached_pset`): kept right by IfcOpenShell's API telling Ridge of every property write (Ridge's and
  Bonsai's). Every read in the core and both plugins goes through it.
- **A Refresh that changes nothing redraws nothing** in either app, and says so ("Nothing changed
  (1.0 s)"); otherwise one sentence says what it did. `HostSession.redraw_needed`: no edits, no
  terrain rebuilt, no plant re-draped, nothing waiting, and the model as it was when last drawn
  (`edit_count`, the API's write count, the state shown).
- Site B, Blender 5.3, headless, against 0.23.1: open 21 to 15 s; Refresh with nothing changed
  22 to 1 s; Refresh after moving one plant 22 to 6 s; Save 41 to 6.5 s; a click in Plantings 2.0
  to 0.6 s.
- **Still whole**: when something did change, the whole view is drawn again (faster, but whole).
  Drawing only the changed elements is the next step; ARCHITECTURE §18.

## 0.23.2 (review of 0.23.1; Fen 261204): quick wins
- **Billboards**: turning them no longer looks up the ground under every plant on each view move
  (Site B: 500 ms to 45 ms per move, headless) and the blue relationship lines are off while
  Billboards show.
- **Refresh and Save**: an unchanged Refresh no longer works out each TIN's reach (3 s on Site
  B); Blender's Save draws the view once, not twice, and each list's rows once per redraw.
- **Cmd+S** in QGIS and Blender leaves both files saved (the host file is written once more after
  the IFC, so no asterisk stays).
- **Eyes**: one property per hidden item (`Ridge_Hidden`), so two people hiding different things
  no longer conflict; an eye click no longer makes the project "unsaved" (kept with the next save).
- **QGIS**: nothing from inside a closed caret section is drawn over its title (guarded after every
  panel redraw, not only where `add_to_box` was used).
- **IFC**: a context line a few thousandths long is no longer written as a one-point curve (two on
  Site B failed the schema check); `tools/validate_ifc.py` prints what is wrong, not "%s".
- Not seen on screen: all headless (Blender 5.3, QGIS 3.34).

Built with 0.23.2: `ridge_qgis-0.23.2.zip`, `ridge_blender-0.23.2.zip`, `scripts_models_organizer-0.23.2.zip`, on
`main` (`ifcmerge-bin` stays: CI writes the ifcmerge programs there and the build fetches them). File format
3. Next items in docs/ARCHITECTURE.md §18.

## 0.23.1 (Fen 261203)
- **TIN inputs** lists Ridge's context and linked CAD layers (with their elevation fields): the form was
  empty once 0.22 took pulled-in layers out of the Layers panel.
- **Cut and Fill by Elevation** is its own sub-section of Terrain Analysis, beside Cut and Fill Analysis (not
  inside it).

## 0.23.0 (Fen 261203, the plant browser)
- **Plant kinds are species**: one per botanical name (a LandFX symbol can draw several); older files are
  regrouped when they open (Site B: 61 symbols, 65 species).
- **The plants list** is Type ▸ Species ▸ Plant: pick a type to open or close it, a species to see its plants.
  Above it Find, Type and Show (all, set by hand, needs information, selected, new in this phase).
- **Where each value comes from**: set here (× takes it back), office library, LandFX, or type default.
- **A plant's own** planted size and planting date, used for its growth.
- **Office plant library** (Planting, under Plant library): a shared-drive folder of four CSV tables; Import
  Plant Schedule appends new species; LandFX's tables as its rules; save this project's species; newer values
  offered; any table exported and imported again (the Excel round trip).
- Tests: the QGIS suite leaves its process without Qt's clean-up once pytest has reported (the panels' pending
  deletes crashed it after every test passed); the long suites run in smaller chunks.

## 0.22.0 (Fen 261203, Site B)
- **TIN inputs**: point features (and points pasted into Breaks) become spot elevations; a layer that failed
  to load is never read as deletions; lines on top of a higher one moved 0.05 ft downhill and noted; the same
  line twice left out; an open property line that nearly closes is closed; the elevation column shows a
  line's height or "varies".
- **Errors**: a TIN with nothing in it, or any failed operation, ends the Refresh with an error box.
- **Grading** stops at its first daylight (GitHub #5).
- **Blender pinwheel**: the panels looked for edits once per section, every 2 seconds, through all of
  Bonsai's collections; now once per change. Slow drawing goes in Copy diagnostics.
- **Cut and fill** blue and brown everywhere (GitHub #4: colour-blind safe).
- **Panels**: Working Together inside General; contour checkboxes under Show terrain; sub-section checkboxes
  beside their carets; By Elevation inside Cut and Fill; Balance Cut and Fill Volumes its own; Area, Baseline
  and Box pulldowns; Rail Preview and Station Labels only for Areas and Linears; plant labels off at first;
  month and day pickers; Advanced › Testing (believable plant values); the sections menu in QGIS too
  (Ctrl+Alt+R; Control+Option+R on a Mac); the LandFX menu reworded, the plan first; Select all / none for
  context layers.
- **QGIS**: layers pulled into Ridge leave the Layers panel (their files untouched); a switched-off layer's
  copies go too; plant middle marks stay their size when zooming; Existing plants a plus.
- **Balance preview** a PDF, all four tries on one page, against the reference terrain.
- **Blender**: plants by distance; the timeline and season typed in (QGIS too).
- **LandFX**: a broken dwgread listing read through dwg2dxf.

## 0.21.0 (Fen 261202 evening)
- **Working Together**: a "<name> Ridge" folder beside the IFC (People, Conflicts, Plant images, Plant
  models, Emergency export, Sources); a small file per person; who has it open; read-only when someone else
  has (Edit anyway); "Alex saved at 3:02" with Get their changes; Drive's copies merged in; conflicts flagged
  and listed (Use mine / Keep theirs); your name.
- **Project area** follows the terrain operations (plus 25 ft) when none is picked.
- **Plants**: Trees, Shrubs, Forbs, Grasses; fall colour (brown) and fruit colour; an S-shaped growth curve;
  conifers keep their leaves.
- **Plant models** from Botaniq split into wood, leaves, flowers, fruit: flowers and fruit in their colours and
  dates, fall colour, bare, and dead stages made by dropping the smallest branches; kept in Plant models.
- **Levels**: Complex, Simple textured, Simple outlined, Billboard textured, Billboard outlined, Billboard 360
  (Deep Tree's trick); "Time each way of drawing the plants" (Planting › Advanced) for Fen's Mac.
- **Pictures**: no white edges, lines show through, no sheen, lit from above, brighter.
- **Plan symbols** per kind: Outline, Cloud, Branches, Spokes, Circle.
- **Fixed**: a model whose leaves hang below its wood; QGIS's status details opening as a loose window.

## 0.20.1 (Fen 261202 afternoon)
- **Balance tries are live operations** (B1–B4 in Terrain Operations): worked out at each Refresh from
  the terrain the operations before them left (an Area included: the +27 at 1043–1044 came from the
  tries being worked out before the Area). No spot heights or breaks stored; the TIN is built in memory.
- **Preview report**: the four tries side by side, each band's net cut and fill before and after.
  Balance within box now sits at the bottom of Cut and Fill by Elevation's options.
- **Google Drive**: saving writes over the same file, so Drive keeps one file with revisions.
- **Plants**: the bin removes a plant kind (and its plants); bloom colour (a picker), bloom and
  fruiting dates.
- **Speed**: a phase switch on Fen's file (headless) 37 s → 4–7 s in Blender, 6.6 s → 2–2.7 s in QGIS
  (each TIN read once, each terrain resolved once per redraw, kinds and looks remembered, drawing layers
  on unchanged ground kept, hidden drawings left alone).
- **Fixed**: Blender's Dashes dropdown was empty, which also hid a plant's options; Blender's colour
  picker for a bloom colour.

## 0.20.0 (Fen 261202)
- **Balance within box, four tries**: Smoothed (switched on and shown), Straight, Least earth moved,
  Wild card (parallel contours); Variety; up, down or both ways; the slopes win and any foot left off
  is named; the analysis's area outside the box made up for; about 10 s on Fen's file. Its box, status
  and buttons inside its own section. Supply from box removed.
- **Lists (QGIS)**: Shift/Ctrl-select several; the eye, Run and the bin act on all of them; the eye
  no longer rebuilds the options; slow actions timed into Copy diagnostics. Context's list under "QGIS".
- **Fixed**: a linked drawing stopped drawing in Blender at a line with no length (and its eye didn't
  hide it); a never-run analysis's eye; a button inside the options could abort QGIS.
- **Blender**: Ctrl+Alt+R pops up Ridge's sections, numbered, each opening by the mouse; the selected
  cut and fill solids' volume in yd³ in Terrain Analysis.
- **Report**: cut and fill just after each band's and section's heading.

## 0.19.3 (Fen 261201 late night)
- **Balance within box** (the analysis's options, its own section, both apps): the ground in the box
  regraded, its contours smoothed, so each foot's cut and fill net out by themselves; what the design
  already changes in the box stays (Keep the design's changes) and the ground around makes up for it.
  Three tries in Terrain Operations, switched off. 0.19.2's tool is now **Supply from box**, in a
  separate section.
- Fixed: the comparison terrain read where a phase has no tile of its own (a stand-in surface that
  changed with each Refresh).

## 0.19.2 (Fen 261201 night)
- **Balance by elevation** (Cut and Fill by Elevation's options, both apps): Set balance box from
  selection, then Balance by elevation: three tries at new contours that even out each foot's cut and
  fill inside the box, added to Terrain Operations switched off.
- **Blender: cut and fill solids by section interval** as well as by elevation band.
- **Linked drawings**: each line's own lineweight, linetype and colour and polylines' widths; QGIS
  keeps what you set on a drawing's layers.

## 0.19.1 (Fen 261201 evening)
- **New iteration: Based on … or [Empty]** (both apps): none of the phase's own plants, objects,
  hardscape or grading in it; what it adds shows in it.
- **Fixed (Blender): Own (a layer's line look) hung for 20 s**: only that layer is drawn again now.

## 0.19.0 (Fen 261201 evening)
- **CAD drawings linked as context** (Context → CAD, both apps): a DWG read only, its XREFs left out;
  hatches and annotations off at first; its own layers listed with their colours, each on or off; a
  copy kept in the IFC and read again at each open when the drawing changed; placement by units,
  coordinate system (EPSG), turn and shift. QGIS draws each drawing's layers with the drawing's
  colours, lineweights and linetypes.
- **Lines in Blender in their QGIS style**: colour, width and dashes (Fen: "all lines are black and the
  same width"), or Blender's own look per layer (under its options), never sent back to QGIS. Line
  widths in Advanced.
- **Fixed: Contours Overlay and New Contours didn't match the contours shown** (QGIS): they're traced
  from the same contour files now; and tiles were never recognised as the same (so the overlay of the
  very terrain shown drew everywhere).

## 0.18.13 (Fen 261201, quick build)
- **Fixed (Blender): a point cloud shown as Mesh came out as a few huge blocks.** Blender's Points to
  Volume node took its mode from an input since 4.1, left at "Amount": 64 voxels across the whole
  cloud (13 m blocks on Fen's lidar) whatever the Voxel Size said. It's set to Size now. A cloud too
  big for a mesh at the size asked (Fen's 2 million points at 1 ft ran out of memory here) gets larger
  voxels, about 1.3 million filled at most, and the panel says so.

## 0.18.12 (Fen 261201 afternoon)
- **QGIS layer order**: in Terrain + Grading, top to bottom: the design's lines (stations, profiles,
  rails, targets, Linears, Areas), the TINs, the contours (Overlay, New, Ending, Starting), the terrain
  analyses, Slope Analysis, cut and fill, the terrain. Inside an analysis: the net labels and band
  contours over the bands. New layers are placed so; a project from before is put in order once.
- A test for Fen's TIN report (an edit in a state based on another changed that one): it holds.
- The full run on 0.18.11's quick build.

## 0.18.11 (Fen 261201 afternoon, quick build)
- **Fixed (Blender): the project didn't open into his file**, Bonsai stopping with "select_all.poll()
  failed, context is incorrect" while framing the view at the end of its load. Into an open file that
  framing is left out (the file's own view kept), and Object mode is set first.
- **Analyses belong to their design state**: a state shows only the results run in it (QGIS layers,
  Blender solids), none until run there.
- **Show terrain** at the top of Terrain (both apps): off hides both terrains and their contours.
- **Blender's carets open smoothly**: Terrain's panel took 0.2 s a redraw on Fen's file (its info icon,
  DEM line, zone summary) and an operation's options 60 ms; now remembered between redraws (< 1 ms).

## 0.18.10 (Fen 261201)
- **Fixed: "Edits not refreshed: 4321 overlay"** right after a Refresh (QGIS): Contours Overlay's lines
  (and New Contours') were watched for edits like the design's own layers; they're display only now.
- The full run on 0.18.9's quick fix.

## 0.18.9 (Fen 261201, quick fix)
- **Fixed: no terrain, and GEOS's "point array must contain 0 or >1 elements"** on opening a file with a
  context line of one point already stored (0.18.7 wrote three in Fen's "90 Perc Schematic"): such a
  line reads back as its point (left off a line layer), and a context layer that can't be drawn is said
  but never stops the other layers or the terrain. (Quick build: context and layer tests, not the full run.)

## 0.18.8 (Fen 261201 midday)
- **Contours Overlay** under Terrain, before Advanced (both apps): None or any terrain of Measured
  against; its contours plain black, as thick as the normal 1' contours, drawn where it differs from
  the terrain shown (elsewhere they would lie on the normal contours).
- **Contour labels** at the bottom of Terrain (both apps): Major (5', on) and Minor (1', off). Blender
  labels its contours now (about every 150 ft along each, in the view's label overlay).
- **Slope Analysis's list**: the colour column shows the colour (QGIS: double-click for the colour
  picker; Blender: a swatch, a click opens its picker); each class has an eye (hidden: see-through in
  QGIS, the plain terrain in Blender), kept in the IFC with the other eyes. (Blender: a swatch refilled
  the list from its own update without end: fixed, list rows are always filled quietly.)
- **Fixed: adding a layer as context** stopped with GEOS's "point array must contain 0 or >1 elements"
  when the layer had a line of one point (Fen 261201, on saving a drawn layer): a line or polygon with
  no length is kept as its point.
- **Cut and fill by band** on the map (QGIS) shaded by depth as in the report: pale for a sliver of the
  band's height, full colour for all of it.

## 0.18.7 (Fen 261201 notes, with his current files)
- **New Contours fixed** (both apps): a contour counts as new where it has *moved* from where the same
  contour was (Moved at least, 2 ft, a new field) and the ground under it changed more than the
  variance. 0.18.6 tested only the ground's change: on steep banks a few inches drew contours lying on
  the old ones as new; on the flat field a few inches moved contours 25–50 ft and they were left out.
  The From terrain's contours are read from the changed tiles and their neighbours. Test with his file:
  `RIDGE_FEN_261201`.
- **Slope Analysis** (Terrain Analysis, both apps): classes kept in the IFC (Ridge_SlopeAnalysis), Fen's
  nine breaks by default (< 2, 2–5, 5–8.333, 8.333–10, 10–15, 15–25, 25–33, 33–50, > 50%) near his
  shader's colours; a list to add, remove and set each break and colour; hard breaks (QGIS: GDAL's
  slope in percent with a discrete ramp; Blender: the terrain's material from its normals through a
  constant colour ramp).
- **Cut and Fill Analysis By Elevation on the map** (QGIS): the ending terrain's contours at the band
  edges, thick black and labelled, and each band's net written between them. A checkbox at the top
  (both apps): on, the shown analyses run again at every Refresh (Ctrl+Shift+E); off, hidden.
- **Delete a phase or a state** (both apps): a trash can after the phase's edit icon and after the
  state's icons. It asks first, saying what goes: a phase with everything made in it and its states
  (phases that started from it start from what it started from); an iteration with those based on it
  and what was added only there. A phase's Base goes only with its phase.
- **Timeline** is its own section, just above Planting. **Show plant labels** is a checkbox above the
  plants list (Blender had only an icon).
- **Blender**: opening a Ridge project goes into the open Blender file (a template's sun, world and
  shading stay); Bonsai starts afresh only when this file already holds an IFC. The top bar is drawn on
  its panel's title line (the same background as every panel; no faint outline with a box inside).
  Picture resolution for the plants' pictures (128 to 1024 px) in Planting's Advanced, with a button
  to render every plant's pictures again.

## 0.18.6 (Fen 261130 afternoon notes)
- **Plants over the years and the seasons** (`ridge_core.plantlife`): a Timeline in Planting (0 to 50
  years, adjustable; the phases marked, names written upright under the ticks in QGIS; not to scale:
  each phase the same room, the years after squeezed; starts at the current phase's date) and a Season
  slider (Jan 1 to Dec 31, equinoxes and solstices marked). Plants are drawn at their size by age
  (planted at their Planted size in the phase they're New in; Existing ones mature), dead past their
  Death age, leaves by Leaf out / Leaf fall. Real time in Blender (scale and mesh swaps only); QGIS
  redraws the plant outlines when the slider rests.
- **Defaults by type** (Fen's: Trees 50'×50', mature 100, death 200, planted 5'×5' at 5; Shrubs 8'×8',
  30, 100, 2'×2' at 3; leaves May 15 to Oct 15), editable per type in Planting's Advanced, kept in the
  IFC (Ridge_PlantDefaults on the IfcProject). A value taken from them says "(default)"; empty a value
  to take the default again. Complex models are now scaled to these (50 ft trees, was 30).
- **Plant library** (bottom of Planting): name and type; in Blender its models with leaves, without
  leaves and dead, a 45° picture of its Billboard and Simple models, Render its pictures again, and a
  model from a library folder (Botaniq's, or one set in Advanced).
- **Billboard level** (Blender): one plane per plant turned about Z to face the view's eye or the
  scene's camera; also a Planting Area level. **Textured Simple and Billboard models**: one small
  image per kind rendered once with Cycles (three sides and the top), cut out by its alpha; kept
  beside the IFC ("<file> plants/") and named in the IFC (IfcImageTexture on the Simple Body).
- **Add as plant**: right-click a model in the scene, Add to Ridge → Plant (Botaniq's names give the
  species and type).
- **Point clouds**: their settings in the IFC (Ridge_PointCloudView): leave out the ground (± a
  distance) or what's above a height over the terrain, Points (size) or Mesh (voxel size, radius,
  threshold, material; Geometry Nodes, coloured by the nearest point) in Blender.
- **New Contours** (Terrain Analysis, both apps): From and To terrains and a variance (1"); the To
  terrain's contours where the ground moved more than it, thick and red.
- Planting Areas: Status a dropdown, edge feather Inward/Outward on its line, the mix a list of any
  length with weights, selecting an area selects its boundary (Tab to edit), folders in the Planting
  collection, Complex level shows complex models, Draft blade base. Update as you change them (or wait
  for Refresh) in Planting's Advanced. Phase dates typed YYYYMMDD (QGIS: a calendar). Blender's top bar
  boxed; Terrain material the last item of Terrain.
- Not yet: a QGIS style saved per plant type; drawing an analysis box in Blender; Planting Areas'
  plants don't grow with the timeline yet.

## 0.18.5 (Fen 261130 midday, with his project folder)
- **Fins on graded tiles** (Sandbox): a tile's edge points sat a hair outside its square while rails
  crossed it exactly on it; the triangulation joined them with slivers, upright once stored to 0.001
  (806 in his Sandbox, up to 25 ft). Edge points go exactly onto the edge, at the stored precision.
- **Steps between graded tiles** (11 ft): points on a tile's very edge fell outside its own triangles
  and took the tile's average height. Read a hair inside, else the nearest point.
- **A missing tile** in Blender: a tile left as it was with graded tiles all round was taken into their
  outline and cut out of the terrain round them. Only the faces the tiles cover count.
- **Teeth below the terrain**: 0.18.4's skirt sizing read the finest zone's skirts in the wrong order
  (up to 77 ft). Edge points a hair off the finer surface are read a hair to either side.
- GRADING_VERSION in each state's fingerprint: every state is regraded once at its next Refresh.
- **Blender**: a drawn Pad or Linear is in the IFC and the Operations list at once (Refresh grades it).
- **QGIS**: + on Point Clouds opens a file when none is open; a new empty layer made in the Ridge group
  is offered once its first edits are saved (it came in empty, and what was drawn after never did).
- **Phases**: an edit button beside +, the phase's name and date (its task's ScheduleStart, standard
  IFC), both apps. (Renaming a phase also showed the old name until reopening: fixed.)
- **Analyses**: Measured against, each analysis's own (default: as Show cut and fill).
- Test with Fen's own file: `RIDGE_FEN_261130` (skipped without it).

## 0.18.4 (Fen 261130)
- **Fixed: Cut and Fill by Elevation** failed in both apps ("Unable to allocate 265. TiB"): its grid
  took the smallest gap between points' x's as the cell (0.0001 ft, where two tiles' copies of one
  column differ in the last digit). It is the DEM's cell now; points a hair apart share a cell.
- **Preview report** (both apps): the report in a temporary folder, opened (QGIS: the PDF; Blender:
  every page in the browser); nothing saved until Export report….
- New analysis (QGIS): the second dropdowns are labelled "Its feature" (the layer's features); **Draw a
  box on the map…** makes the area without a layer first.
- **A bar above General** (both apps), always there: the icons at the left (HUD first), the saved
  status in a few words after them, Refresh at the right. Off General's title line (cut off).
- **The version** first in Advanced (both apps).
- **Seam skirts** (Blender's walls hanging 20 ft below the terrain along every zone boundary): each
  edge's skirt only as deep as the two surfaces part along it, usually a few inches (the finest zone's
  too, sized once the coarser ones are built). Background mesh cache version 7.
- Open: drawing an analysis box in Blender (Set area from selection works); a QGIS style per plant type.

## 0.18.3 (Fen 261125)
- **Fixed** (Blender, found with 0.18.2's diagnostics): after Reconnect (or closing and opening the
  same file) the DEM grid kept from before still held the closed project: "'NoneType' object has no
  attribute 'by_type'", no terrain, and every rebuild (removing a plant too) failed. The grid is kept
  per project now and dropped on close. Test: `test_opening_the_same_file_again_takes_a_fresh_dem_grid`.

## 0.18.2 (Fen 261125, a quick release)
- QGIS: the plants' middle marks half as big.
- A failed action is logged in Copy diagnostics with where it happened (Ridge's own line and the
  library's): Blender showed "'NoneType' object has no attribute 'by_type'" with nothing to trace.
  Bonsai reloading its file now drops everything Ridge kept from the old model.
- Open: a saved QGIS style for each plant type (Fen's request).

## 0.18.1 (Fen's notes on 0.18.0, 261125 PM)
- **Blender labels** back to their old size (operation ids 13 px, stations 12 px), with **Label size**
  and **Grow when zoomed in** in Advanced (they were in Ridge's preferences, where Fen didn't find them).
- **General's icons** smaller on the title line; the ones that don't fit go behind a **…** menu (both
  apps; Refresh always shows); a long warning beside them is shortened with "…" (QGIS).
- **The vertical planes with contours** (Fen's sample file): contours were traced on the skirts hung
  along the zone seams (142,510 of the project zone's 176,230 segments). Upright triangles have no
  contours now.
- **Station lines** reach the rail preview's edges when the Linear is previewed.
- **Plants**: a **Status** column, an **eye** and show all; picking a plant **selects its plants** (map
  or view); **Status** is a dropdown under the list for the selected plants (the four buttons and
  "Select these plants" are gone; in the HUD, the clicked plant's own); **Plant Labels** at the top
  (and Blender's **Plants show**, moved above the list).
- **Plant models**: the Simple model is traced from the Complex one (each plane its silhouette, the
  plan a third of the way up, not at the ground); its plan outline is the type's FootPrint, drawn in
  QGIS with an empty circle (Existing), a plus (New) or an x (Kill, Remove) at the middle. A model
  can be chosen by name (Blender's search) as well as from the selection.

## 0.18.0 (Fen's testing notes 261125)
- **Fixed: saving failed** ("'GradeSampler' object is not callable") when a hardscape followed a
  Linear set to Project to terrain; this also stopped the QGIS project's save from saving the IFC.
- **LandFX**: concept plants (LandFX's DGPLANT: "DECIDUOUS SM") come in, flagged Concept (Fen's
  drawing: 63 concept trees); a **.dxf** (AutoCAD's Save As DXF) imports with nothing to install;
  without LibreDWG, General's info icon warns, with the Mac command to copy and the Windows steps;
  **+** in the plant list adds a plant (name and type: QGIS then places them by clicking; Blender at
  the 3D cursor).
- **Panels**: an **info icon** after every section's title (hover: its status and hints; a warning
  sign and a few words when something needs doing, such as Refresh needed); the hints and notices
  left the bodies. General's icons on its own title line at the right (Refresh first, Close last).
  **Planting Areas** its own section. **Show all / none** on every list with eyes. "Scripts + Models".
- **Visibility kept in the IFC** (Ridge_Project.Hidden): both apps open with the same items shown
  and hidden, and Blender no longer switches context layers back on. Hardscape and Planting Areas
  have eyes in QGIS; a hidden hardscape leaves the terrain whole under it.
- **Refresh**: Terrain Precision and hardscape changes wait for Refresh (Blender previews hardscape
  in red meanwhile); raised hardscape's base reaches the ground (no gap).
- **Hardscape stations**: a Linear hardscape's own stations, its width and offset blending along.
- **Stations**: + and the pencil beside a station's Cross-section; every vertex labelled (number and
  station) in both apps; Blender's labels bigger, with a Label size setting (Advanced).
- **Blender**: drawn Planting Areas and area hardscape go straight into their lists (rectangle or a
  polygon that closes); the terrain material can be chosen (Advanced (Terrain)); dropdown lists kept
  alive (a crash after Cmd+Z with a station's vertex dropdown open).

## 0.17.1 (Fen 261125, QGIS)
- With no project open, **General was greyed out**, so no new project could be made: since 0.11,
  General is a section, and every section that needs a project was switched off with it. General,
  Scripts & Models and Advanced now stay on. Test: `test_with_no_project_open_general_works...`.
- "Scripts & Models" showed as "Scripts_Models" (Qt reads a single & as a shortcut marker); section
  titles are written as they are.

## 0.17.0 (drawing with dimensions, Fen 261124)
- **Blender: Draw with dimensions** (Terrain Operations' +: a Pad as a rectangle or point by point, a
  Linear; Hardscape's and Planting Areas' +: a curve to make them from). Each side's length and the
  angle by the cursor; Tab / Shift+Tab between them, type to hold a value, click or Enter to place,
  right click or Enter to finish, Ctrl+Z takes a point off, Esc cancels. Pads and Linears go into
  Ridge's Areas / Linears objects (Refresh grades them).
- **QGIS**: its own Advanced Digitizing floater (distance and angle by the cursor, Tab between them)
  is switched on whenever Ridge starts a drawing.

## 0.16.0 (Scripts & Models, the HUD, Fen 261123–24)
- **Scripts & Models** section (QGIS only, works with no project open): QGIS's Processing scripts
  and models from the folders in QGIS's Processing settings, two lists (name, group, subfolder;
  🔒 read-only, ⚠ something missing). Double-click to rename (the shown name; a model's callers
  follow); each item's options: file name, group (or New group…), subfolder (or New subfolder…), what
  it needs found or missing with a count, Open in its editor, Show its folder, Delete the group /
  subfolder (warns when not empty). + makes a new group or subfolder; the bin moves the file to the
  system's bin after asking.
- **The HUD** (both apps; Ctrl+Alt+H or the button left of Refresh): click a plant, Pad, Linear, a
  station or vertex of a Linear, hardscape or a Planting Area, and its basic settings (nothing
  Advanced) come up in a compact box by the cursor; Enter applies, Esc closes. A plant's status
  buttons change the plant clicked. A vertex of a Keep Z line: its height.

## 0.15.0 (planting, part 3: complex models and LandFX export, Fen 261123)
- **Complex plant models** (Blender): pick a plant in the list, select its model in the scene
  (Botanique, or any mesh), **+ Use selected**. Ridge works on a copy: instances made real, single
  user, modifiers applied, wood and leaves kept apart by material (leaf, foliage, needle, flower …),
  origin at the trunk's base, scaled to the plant's height (LandFX's mature height, else Tree 30 ft,
  Shrub 6 ft, Perennial 2 ft). Kept in the hidden Ridge plant library. **Plants show: Simple /
  Complex** in Planting; at Complex every plant (and every Planting Area plant) is the model, a Kill
  plant its wood alone. The IFC gets the **Simple model**: three crossed planes and a plan disc, the
  model's size (the type's Body changed in place, so every plant keeps mapping it).
- **Export plants for LandFX (.dxf)** (a plant's options, both apps): every plant as LandFX's block on
  its layer at its place now, with LandFX's PLANT data as the drawing had it (the import now keeps
  it); a plant added in Ridge takes its kind's; Removed ones left out. Insert or XREF it into the
  LandFX drawing in AutoCAD (the drawing's own block definitions are kept). Ridge never writes the
  .dwg itself (LibreDWG's writer is experimental). Checked on Fen's drawing: 258 plants out, through
  LibreDWG back to DWG, read again the same.

## 0.14.0 (planting, part 2: Planting Areas, Fen 261123)
- **Planting Areas**, a list under its own caret in Planting (both apps): from the selected polygon
  (QGIS) or closed curve (Blender), Outline or Painted. Options: Level (Draft blades, or a Simple /
  Complex mix of up to four of the project's plants with a share each), density per sq ft, size
  variation, edge feather, keep clear (hardscape and tree canopies), blade height and tilt; minimum
  spacing and seed in Advanced; New seed; status buttons (events, as single plants).
- Ridge Core chooses the plants' places from the seed: the same in both apps, never stored. QGIS
  shows the outline and a mix's plants as points; Blender instances them with Geometry Nodes from a
  hidden "Ridge plant library". Painted: Paint (Weight Paint on the area's grid), Keep the paint.
- A mix's plants count in the plants list. See docs/briefs/2026-11-23-claude-design-planting-areas.md.

## 0.13.0 (planting, part 1: Fen 261123)
- **LandFX DWG import**: Planting's file button takes a LandFX planting plan (.dwg). Only the plants
  are read (LandFX's PLANT data on each plant block: code, category, botanical and common names,
  size, status, symbol, canopy) and placed at the drawing's coordinates (taken as the project's
  CRS; plants more than 2,000 ft off the site are left out and counted). A plant kind per symbol,
  made the first time with the drawing's values. Needs LibreDWG (`brew install libredwg`).
- **Type** (Tree, Shrub, Perennial) as the plants list's own column and a dropdown in each kind's
  options; from LandFX's category unless set here.
- **Status as events**: Existing, New, Kill, Remove, set from the current phase on for the plants
  selected on the map (buttons in a kind's options). Remove: gone in the later phases. Blender draws
  Kill grey and Remove red (object colour); QGIS's Plants layer has type and status fields.

## 0.12.0 (hardscape, Fen 261123)
- **Hardscape** section in both apps (under Point Clouds): Linear and Area hardscape, named freely,
  each following a Linear or Area by its id (L1, A1) or a selected line / polygon (QGIS) or curve
  (Blender). IFC material layers (3 shown, top down: material and thickness in inches); width from
  the Linear's cross-section at each station by default, or its own (ft), centred or to one side;
  offset above the finished grade (in); Cut the terrain (on).
- Real solids, one per layer, on the finished grade; area and volumes in its options; the dig-out
  is a row in Cut and Fill. Refresh writes each Base hardscape's Body and FootPrint (valid against
  the schema and buildingSMART's rules).
- Blender: the solids in Hardscape, procedural textures at true scale; the terrain cut out exactly
  under them (no flicker, flush or not). QGIS: a "Hardscape" outline layer coloured by the top layer.
- Tests: `core/tests/test_hardscape.py`, `qgis/tests/test_hardscape.py`,
  `blender/tests/test_hardscape_blender.py`.

## 0.11.1 (international feet, Fen 261123)
- New projects on a US-survey-foot CRS (EPSG 6492, 6590, 2249 …) are drawn in **international
  feet**; the CRS stays as it is, and IfcMapConversion's Scale records the 2 ppm between them (0.006
  ft at 3,000 ft). Every crossing between map and local coordinates applies it: the DEM, terrain and
  zones, GIS context, plants, point clouds, QGIS's layers and edits, Blender's coordinates and
  point-cloud detail, exports, Sun Shade's raster. Heights are not scaled (as IFC 4.3 does).
- buildingSMART's PJS001 (unit names) now passes; the rules test allows no exceptions.
- Older files (survey feet, Scale 1) open and work as before; they are not converted.
- Tests: `core/tests/test_feet.py` (round trips, DEM to terrain, context and plants, older files).

## 0.11.0 (Fen's interface notes, 261123)
- **General** (was "Ridge"): a caret in both apps; in QGIS part of the accordion.
- Removed: the line under Show ending (QGIS: the Draft note is the Terrain Mode's hover text), the
  summary under Rail Preview / Station Labels, Blender's coordinates under the file name.
- Terrain Operations: the list under its own **Operations** caret; Cross-section's New and Edit are a
  + and a pencil; Stations and a TIN's buttons above Advanced; Advanced always last.
- Blender: **the split layout** everywhere (labels left, controls right in one column; sub-sections
  with a caret and a darker box: Terrain Precision, Draft, Exact; the cut and fill threshold's unit a
  narrow dropdown); lists one solid block; the Rail Preview red over the view.
- Tools and RDG's QGIS scripts and models removed from the repository (Lidar, Initial Map Set,
  LandFX Schedule Processor, the Ridge Processing provider). Planting's file button takes a LandFX
  Processed Template or a folder with the four LandFX exports. PDAL's place is in Advanced. Tools
  stays in Blender for Sun Shade.
- **The dark wedge where terrain pieces meet** (Fen's screenshot 1): a coarser piece now follows the
  finer one along their seam. On Fen's file the worst step went from 8.2 to 1.9 ft (Draft) and 4.3 to
  0.45 ft (Exact). Test: `test_a_coarse_mesh_meets_the_finer_one_along_their_seam`.
- **Validation**: buildingSMART's own rules run here (`tools/validate_ifc.py`, docs/DEVELOPMENT.md).
  They found an iteration's tiles and Area outline outside the site (SPS005, SPS007): every element
  now stays in the site (older files put right at the next save). PJS001 (survey-foot unit names)
  goes with 0.11.1.
- QGIS 4.4: Ridge already allows up to 4.99 and uses only scoped Qt names; nothing found that 4.4
  changes for it (Fen to confirm on 4.4).

## 0.10.3 (261123, GitHub issue #2)
- QGIS: on a QGIS without IfcOpenShell the plugin failed to load ("No module named
  'ifcopenshell'") instead of offering to install it. The panel now opens with only Setup (what is
  missing, Install Ridge dependencies, the log) and builds the full panel once the install works
  (test: `qgis/tests/test_setup.py`). Nothing else changed.

## 0.10.2 (261123)
- Making a new file showed "Instance with GlobalId … not found": a list still had an item of the
  file open before picked. An item no longer in the file now shows nothing (both apps; tests).

## 0.10.1 (Fen's first 0.10.0 test, 261123)
- QGIS: deleting a Linear's line and drawing a new one showed "ParseException: Unexpected EOF
  parsing WKB" again and again (a feature with an empty geometry was read as a line). A feature with
  no geometry now waits (not drawn yet) or is deleted (its only part deleted), in every edited layer.
- Blender: zones drawn over each other at their seams in Draft (5/10/30 ft): 0.9.2's overlapping
  triangles stood above the finer terrain. Zones and the cut round graded tiles are now exact
  (`background.clip_mesh`), with skirts hanging along the seams; checked on Fen's file: no holes,
  no overlap. (Two smaller cases found doing it: triangles along the DEM's outer edge, and a triangle
  with every corner on a tile's outline.)
- Blender: each Linear drawn over the view in red, thick; its ticks and distance labels red; the
  stations stay blue (Fen).

## 0.10.0 (stations, profiles and cross-sections by station; Fen 261122)
- **Part A, heights by station**: Heights: Profile; a station as a grade point (elevation or slope,
  the other greyed); vertical curves by length or K; start at an elevation or the ground + offset;
  QGIS Profile view… (its own elevation profile along the Linear) and a 3D Profiles layer.
- **Part B, cross-sections by station**: named points per side; blends straight by station; crown,
  cross slope and swale presets in every Cross-section dropdown.
- From Fen's 0.9.2 notes: Terrain Operations its own section; stations a standard list (+ menu, bin,
  resizable, options below); New…/Edit… beside Cross-section; one Advanced (Rails a heading); the
  overlap when a Sides option appeared in a closed section; Station Labels toggle; Blender's gaps
  round graded tiles in coarse Draft grids (regression tests).
- Found on Site C: a Sharp tile falling back to a Grid where breaklines crossed at a hair's
  angle (L3 switched on): all breaklines now noded together.

## 0.9.2 (test build of the stations, Fen 261122)
- **Stations along Linears** (`stations.py`; design `docs/briefs/2026-11-21-claude-design-stations.md`): at a vertex (follows the
  vertex through edits; middle of the arc at a filleted corner; flagged if the vertex is deleted) or at
  a station number (flagged past the end); ids S1, S2 …; names up to 12 characters; a start station.
- Drawn in both apps: ticks every 25 ft, labelled every 100 ft (black, along the tick, past its end);
  stations in blue with id, station, name and summary on separate lines just above.
- Panel: Stations table (ID, Station, Name, Summary) in its own collapsible section; click a station to
  change it in place; Add station… and Add by clicking (QGIS map tool, Blender viewport).
- Terrain Operations collapsible; an operation shows Cross-section, Heights and Sides (and what they
  need), the rest under Advanced (operation); options that don't apply are hidden (`panel.depends_met`).
- Standard IFC: each Base Linear written as an IfcAlignment (PI method, the fillet radius) with an
  IfcReferent per station at Refresh, rewritten only when it changed.

## 0.9.1 (Fen's review of 0.9.0)
- **Fixed**: Blender "index out of bounds" and no terrain (saved coordinates put a Sharp tile's edge
  points a hair outside the old ground; the comparison left them out); Save in QGIS while QGIS's
  project was cleared (Ridge now lets go only after the save; error dialogs carry the details; Copy
  diagnostics works with no project).
- **Corners: Round / Mitred** per operation; "Top of slope" is now **Daylight line** (Civil 3D).
- One **Rail Preview** toggle (always precise).
- **Draft in QGIS**: the terrain and contours drawn from the DEM coarsened to each zone's Draft
  tolerance; Draft records volumes but not the 3D cut and fill bodies.
- The recovery copy is written when you pause, not on every Refresh; Copy diagnostics shows where the
  last Refresh's time went.
- Starting terrain: **DEM (survey)**, then each earlier phase's starting and ending terrain.
- Panel: Terrain Mode lined up with Starting terrain, not bold; no text under Starting terrain; the
  Draft line below Show ending; several info lines shown as one (the rest on hover); Blender's main
  panel a standard one with a caret.
- New project: the zone accuracy check twice as fast.

## 0.9.0 (Fen's review of 0.8.8, all at once)
- **Fixed**: lines across Areas in QGIS (Sharp tiles on the raster); star-shaped tops of slope and
  "constraint edges can't be resolved" round tight curves; the eye not hiding Areas; the rail preview
  ignoring Sides and blocking for seconds; Blender pinwheeling in Bonsai; rail settings of −1.
- **Rail Preview Rough / Precise** under the operations list for the selected operation(s), fast
  (0.1–0.3 s per operation on Site C, only the changed one worked out again).
- **Terrain Mode** Draft / Exact at the top of Terrain; **Terrain Precision** under Advanced terrain
  (each zone's tolerance and mesh type for each mode, the property buffer); **Surroundings**; presets.
- **Refresh in the background** in Blender (Bonsai mode: a preference, off by default).
- Clicking an operation in QGIS goes to its layer; **Tab** on the QGIS map toggles editing; **units on
  every input**; Mesh: **Sharp** / Grid.

## 0.8.8 (rail preview, rail control, exact meshes)
- **Rail preview**, on by default with a toggle: base edge and top of slope drawn without a
  Refresh, following a line as you reshape it.
- **Sides** run to Daylight, a Fixed width, a Target elevation or a **Target line** (+ → Target
  line; drawn in the Targets layer / object; picked in the options by id G1, G2 …). Areas have Sides
  too. The top of slope rail has its own fillet and resample (Advanced (rails)).
- **Mesh: Exact** (default): graded surfaces built on the rails, flat bases and clean sides; Grid as
  before. Cut and fill are counted the same way for both.

## 0.8.7 (Fen's review of 0.8.6)
- **Save after another app saved**: ifcmerge is bundled (four platforms); without it, Keep mine /
  Take theirs / Cancel instead of an error.
- **Top bar**: New, Open, Reload, Save, Save as, Export, Close; Refresh at the right. The status
  line's caret comes first; its details start closed.
- **Panel order**: Terrain Analysis right under Terrain. The DEM is "Existing, starting".
- **Terrain Operations**: a drawn Area or Linear is listed at once; the eye shows or hides its line;
  the kind icon edits it (QGIS: double-click); TIN Boundary has "Draw a boundary…"; Blender's list
  columns are narrow with the name taking the rest.
- **Info lines are one line**, the rest on hover (principle 14).
- **Grading**: default profiles (Linear 6' base 1:3, Area 1:3); Project to terrain drapes only the
  control points, plus an offset; projected lines are drawn on the terrain, in front of it.
- **Terrain zones in Blender** (settings, and each zone drawn as a DEM Grid or Triangles with its
  own spacing, shaded with the DEM's normals); **Use these as my defaults**; settings in Copy
  diagnostics.
- **Faster Refresh** (7.5 s → 4 s in a test with an Area and a long Linear).

## 0.8.6 (the grading engine's first step; design: `docs/briefs/2026-11-21-claude-design-grading-engine.md`)
- **Profiles** on IFC 4.3's own system: a base width and sides at 1:run, **cut and fill separate**;
  named and shared; New profile… / Edit profile… in both apps.
- **Pads are Areas** everywhere (upgraded when a file is opened, same results): a plane at an
  elevation with a slope % toward a direction (° from north), or the outline's own heights.
- **Linears** are new: the profile along a line, sides to daylight or a fixed width.
- Armatures and the base edge rail: fillet and resample (every original point kept), Keep Z or
  Project to terrain.
- **+ in Terrain Operations**: TIN (from one or more layers or objects, or empty), Area, Linear.
- **Ids** (A1, L1, T1) between Time and Name, on the map / in the view; a kind icon in the list.
- **Choosing an item in a list selects it** on the map and in the Layers panel (QGIS), in the
  viewport and the Outliner (Blender).
- **Blender**: all Areas in one curve object, all Linears in another (a spline each).
- "Surveys" is **"Point Clouds"** everywhere. Emergency export writes areas.geojson and
  linears.geojson.
- Later (agreed): TopOfSlope's own fillet and resample; profiles varying along a Linear; Area
  options expanded.

## 0.8.5 (Fen's interface notes and the validation report, 261120)
- **The panel reworked in both apps** (`docs/DECISIONS.md`, 261120): an icon bar at the top
  (New, Open, Save, Save as, Close; Refresh at the right), the file name, one status line that
  opens its details, Phase and State with icons; Terrain in the order Starting terrain, Show
  ending ▾ + contours + property only, Advanced (Terrain), Terrain Operations; one toolbar on every
  list (+, Open, ▲ ▼, a bin at the right); TIN summary on top and a Boundary dropdown; Terrain
  Analysis in two sub-sections, comparison with any phase's starting or ending terrain, units for
  the smallest change, a Total row; the log in Advanced. **Save IFC as…** is new.
- **New rule: every control has hover text**, with its shortcut (ARCHITECTURE §2.1, 12–13).
- **Blender only**: a point size per point cloud; New says projects are made in QGIS.
- **QGIS**: contours in the property only (was Blender only).
- **The IFC passes what buildingSMART's validator flagged** on Site C (header, georeferencing on
  every context, cuts attached to the terrain, no repeated points, honest closed solids, nothing
  unused), at every save. The US survey foot unit names stay, by RDG's choice.
- Not checked on a Mac or in real Bonsai; Blender's panels were checked by drawing them into a
  stand-in layout (every property, operator, menu and icon they name exists).

## 0.8.4 (GitHub's checks running for real; one terrain fix they found)
- **Fix: choosing a project area could fail with "Could not locate vertex"** and leave the terrain
  unrebuilt (GEOS's triangulation of a coarse zone). PythonCDT takes over when GEOS fails; where
  GEOS works, surfaces are exactly as before. Found on the made-up site, not seen on RDG's.
- **CI passes all three suites** (core, QGIS in the official QGIS image, Blender), on the made-up
  site: the QGIS image tag, matplotlib for core, test panels closed after each test, no test ever
  waits on a message box (an unexpected error box fails the test with its text), 5-minute limit per
  QGIS test.
- **Made-up site** a little closer to RDG's: the parcel crosses the work area (so zoned projects
  have a coarse zone) and has an address field.
- **Tests that needed RDG's barn scan** (not run in 0.8.0 to 0.8.3): the point-cloud locate test now
  allows for the 10-second "not found" memory from 0.8.1; the emergency-export command-line test
  finds Ridge Core without it being pip-installed. Verified: real data core 136 passed (3 skipped),
  QGIS 65, Blender 54; made-up site core passes, QGIS 60 (5 skipped), Blender 54.

## 0.8.3 (Fen's review of the 0.8.2 report, same day)
- Report plans are **shaded by thickness** (key plan by total depth, band plans by the share of the
  band's height), show **both terrains' contours** (ending solid, the reference dotted), carry a
  legend, and the band page explains why a spot appears on several bands. Report only: nothing
  else changed from 0.8.2.

## 0.8.2 (Fen's test of 0.8.1)
- **Blender: cut and fill shows on the terrain in Solid view**, not only on the pads (it was only
  visible in Material Preview; ARCHITECTURE §17). Needs Fen's eyes: tested headless only.
- **Tools** and **Advanced** are two sections, Tools first. Sun Shade Analysis is under Tools in
  Blender with its steps as sub-carets; Tools says when an extension is off or failed to load.
- **QGIS**: New project defaults to Whole DEM; vertical datum is a dropdown you can also type in;
  **Add TIN boundary…** (polygons or closed lines; the old button is "Add breaks and spots from
  layers…"); cut and fill and its outline in one layer group.
- **Report**: sections numbered 1 to n with the station beside (same numbers on the key plan and on
  QGIS's section lines); contours on the key plan and band plans; key plan left aligned under its
  title and larger; band plans as large as their number allows.
- **Open**: section 1 often has no line (it sits on the area's edge) so numbering on the plan
  starts at 2; layer visibility shared between the apps; in Blender the TIN boundary is drawn, not
  imported.

## 0.8.1 (Fen's test of 0.8.0: speed, an emergency export, fixes)
- **Speed** (ARCHITECTURE §16 has the table). An operation whose inputs didn't change isn't run
  again (switching a pad off no longer rebuilds the TIN above it); the terrain sampler is several
  times faster with identical results; QGIS updates the contour layer in one transaction (this
  alone was 11 s of a 19 s Refresh); the recovery copy is written at most every five minutes and
  never just before a save. Measured headless on Site C: QGIS Refresh with pads off 19.3 s →
  2.4 s (+2 s redraw); Blender 11.3 s → 4.3 s; survey TIN 8 s → 2 s.
- **Emergency export** (Advanced, both apps; `python -m ridge_core.eject`): everything as
  plain files that need no Ridge, per phase and state; the IFC untouched. Option to write it at
  every Save (off by default; about 19 s on Site C).
- **A rebuild is refused when the DEM can't be found** (it used to carry on from the simplified
  IFC copy and give different volumes).
- **Fixes**: Sun Shade's steps sit inside its panel under Terrain Analysis; a large mesh (the
  26,768-vertex rock) no longer shows as "edits not refreshed" after reopening; a list's eye in
  Blender follows the collection's eye too, both ways.
- Left open then, done in 0.8.2: cut and fill colours in Blender's Solid view; closed lines as a
  TIN boundary.

Delivered to Fen: `ridge_qgis-0.8.0.zip`, `ridge_blender-0.8.0.zip`. Install both together: files
are upgraded to file format 2 when opened, and 0.7.0 can't open them afterwards.

## 0.8.0 (foundation pass after an outside review; no new features, a stronger base)
What changed and why, and the patterns to follow: `docs/briefs/2026-11-19-claude-foundation-pass-0.8.md`.
- **Phases and states are standard IFC**: each phase an IfcTask, each design state an IfcGroup;
  overrides one property per state. Two people adding iterations or refreshing now merge (0.7.0
  refused the second save).
- **Element kinds** (`ridge_core.kinds`): a new terrain operation is one class; the regrade
  (`ridge_core.regrade`) runs whatever is registered.
- **One session class** for both apps (`HostSession`); new-project creation in Ridge Core.
- **Objects have a Kind** (Seating, Sign, Stone, Fence …) from a searchable dropdown, guessed from
  the name; the kind sets an existing IFC class. Identical objects share one IFC type's geometry.
- **Saving is safe** (never a half-written file) and keeps backups. **Recovery**: after each
  Refresh a recovery copy is kept; if the app closes without saving, opening the project offers
  the work back. A preference in both apps.
- **The DEM can move**: found by name and fingerprint in the project folder; **Locate DEM…** and
  **Collect files** in Advanced (Terrain). No computer-specific paths in the IFC.
- **Units**: areas and volumes in feet in a feet project (were metres); vertical datum in the New
  project dialog; files stamped with the Ridge version and file format.
- **Never silent**: handled errors appear in Copy diagnostics.
- **Tests without RDG's data**: `tools/make_sample_site.py`; CI runs all three suites.
- **Fixes**: a GIS field called "id" lost its values; an empty terrain block could crash the app;
  Clear cache would have removed backups.

To test first on the Mac (not verified there; see the review document §4): open the Site C
project in both apps (it upgrades); Refresh and Save in each; add an object in Blender and in QGIS
and change its Kind; Bonsai mode open, Refresh, Save, Reload; quit without saving after a Refresh,
then reopen (the recovery offer); move the DEM's folder inside the project folder and reopen.

## 0.7.0 (Fen's review of 0.6.7, and RDG's own tools brought in)
Delivered 18 Nov 2026. Checked headless on his Site C DEM and contours, his 2015 state lidar
sample (with PDAL 2.10), his LandFX sheets (against his own script) and the scan.
Flow A, Ridge:
- **Fix (QGIS)**: opening a QGIS project that uses Ridge no longer reconnects twice when Reconnect
  is also pressed; the panel stops listening to the project when the plugin is unloaded or updated.
- **TINs**: Civil 3D's *Minimize flat areas* (add points to flat triangles / flat edges) replaces
  the flat-top fix; a tight wrap ("Wrap gaps up to", 100 ft) plus a 5 ft **Buffer** replaces the
  reach outline; all but Simplify lines under **Advanced (TIN)**; the old Advanced is **Advanced
  (Terrain)**. Site C survey: 90 % of contour points within 0.58 ft (was 1.78 ft); outline a
  median 5.9 ft from the inputs (was ~52 ft in places).
- **Naming**: Terrain, Starting / Terrain, Ending; Contours, Starting / Contours, Ending; "Ending"
  everywhere (toggles, the Starting terrain choices "Existing, ending", cut/fill choices).
- **Progress**: real percentages and steps (Refresh, Save) in both apps.
- **Lists**: + − ▲ ▼ on every list; QGIS column headers with faint lines, movable columns, drag;
  order kept in the IFC.
- **Terrain Analysis +** opens a dialog (area and optional baseline) in both apps.
- **Blender**: Save also saves the IFC (worked only outside Bonsai before, and failed silently);
  starting contours show; the list eye is the outliner eye; right-click Add to Ridge (meshes, curves,
  text, asset collection instances); surrounding terrain and contours from the DEM, once, cached;
  Property only contours toggle.
- **Entourage in QGIS**: outlines move and turn the 3D object; + makes placeholder blocks; drawn
  outlines become placeholders; every group exists from the start.
- **Styles**: QGIS colours and line styles carried to Blender through IFC presentation styles.
- **New project from a point cloud**: its ground becomes the DEM; the cloud is added as a survey.
- **Plants**: LandFX values on plant types; the Planting list (both apps) by type and botanical name,
  editable, edits locked against re-imports.
Flow B, extensions (`extensions/`, switched on in Ridge's settings; Ridge toolbox + Tools section):
- Process Lidar Scan and Process State Lidar (RDG's models in one run each, the TIN step built in),
  the four point cloud building blocks, PDAL found automatically; Initial Map Set Process; LandFX
  Schedule Processor; Sun Shade Analysis in Blender (VI-Suite needed) with results loading in QGIS.

## 0.6.7 (Fen's review of 0.6.6, and a new feature)
- **Working principles** (ARCHITECTURE §2.1), Fen's running list: existing components first, verify
  headless, object-oriented, consistent names, matched panels, never fail silently, one-way derived
  data, a test per bug. CLAUDE.md points every session to it.
- **One naming table** (`ridge_core.naming`) for the panel, QGIS groups/layers and Blender
  collections; Blender's "Ridge/" prefix gone (collections found by role tags); top group
  "Ridge: <project> [<phase>: <state>]" in both apps. Grading Analysis is now **Terrain Analysis**.
- **Contours**: RDG's rule set on an ELEV field (1', 2', 5', 10', 50'; 1' and 5' on) in QGIS, and the
  same classes as collections in Blender; traced a hair below each level. Measured on Site C:
  break vertices lie a median 0.16 ft from their contour (90% within 1.3 ft); the rest are valley or
  ridge lines where the ground rises on both sides, which a grid terrain can't contour (flagged:
  shaping the TIN there is the fix, inside the firewall).
- **Cut and fill**: smallest change shown (default 1 inch; display only), clear colours from the
  threshold up (no white), a solid red/green outline (GDAL polygonize), styles versioned so a new
  Ridge style replaces an old one once (the 0.6.6 style never reached existing layers).
- **TINs**: each in its own group/collection "TIN: <name>"; rename by double-click; an eye (shown)
  next to the check (runs) in every list; breaks bright red; the automatic boundary kept on record
  as a polygon (edit it and it becomes yours).
- **Fixes**: the Context list was empty (read the wrong property set); Blender showed a context
  layer of 20 features as 20 objects (now one per layer); "out of date" now says it's a later phase,
  and Update has "Refresh this and all later phases"; closing a Blender project left nested
  collections behind.
- **Terrain analysis** (new, §5.8a): cut and fill per elevation band in an area, by sections across a
  baseline (average end area) and an exact grid check; QGIS layers, a PDF/SVG/CSV report (summary
  chart and table, tiled sections, a plan per band); Blender solids per band with their volumes.
  On Site C (a test pad and basin): sections and grid agree within 1%; Blender's solids hold
  exactly the volumes they report; Blender opens the project in 4.5 s, the analysis runs in 0.7 s.

## 0.6.6 (Fen: "basically working")
- **Cut and fill against …**: a dropdown next to Show cut and fill (both apps): Starting terrain,
  DEM, or any other phase (earlier or later). Default: the Existing phase (current conditions) for
  later phases; the starting terrain for Existing itself. Volumes for the comparison shown under
  it. A display choice, not stored in the IFC; the IFC's earthworks stay per phase vs its start
  (`ridge_core.compare`).
- Cut/fill raster fades to transparent near zero (no white background); QGIS opacity 0.85.
- **Automatic TIN boundary**: the convex outline trimmed to within "Reach from inputs" (default
  50 ft) of any input: empty corners go, gaps between lines stay (a concave hull would cut into
  them). 0 = the whole convex outline.
- Wording: the starting terrain is "DEM" (not "Survey (DEM)"); TINs added from layers are named
  after the source layer ("TIN: Survey Contours …"), empty ones "Drawn".
- Update (next to Starting terrain) says what it does: "Rebuild the previous phase, then refresh
  this one"; the result names the phases rebuilt. (It always refreshed the current phase too.)
- Fixed: "Could not add feature with geometry type Polygon to layer of type LineString" (closed
  lines in a context layer came back as polygons). New imports record line vs polygon; older
  files show such polygons as their outlines.

## 0.6.5

## 0.6.5 (Fen's Site C contours; tested headless with his files)
- TIN preprocessing never fails: points snapped and merged (0.001), crossings split using every
  existing point, the library's own complaints handled (a duplicate point is merged, an
  unplaceable segment left out, last resort: points only). The 0.6.4 "Duplicate vertex" came
  from the flat-top fix re-creating points; his survey contours have no real problems.
- Every fix is noted with its place: red circles ("<TIN>: problems" layer in QGIS, "Problems"
  object in Blender), the input lines involved copied to "<TIN>: problem lines" (QGIS), and a
  count per kind in the TIN's options. The TIN keeps its inputs (nothing cut automatically).
- Import: heights that are missing or "no data" (CAD exports write -1.8e308) are filled in along
  the line, or the line is left out and marked; never "Only finite values are allowed".
- Real-data test `test_site_c_survey_and_sixty_percent_contours` (RIDGE_CONTOURS_DATA, kept
  outside the repo). Survey TIN: ~7 s for the operation, ~12 s for Refresh; matches the 2024
  lidar to a median 0.28 ft where there are contours.
- To watch: the flat-top fix adds many points on dense contours (12,302 here); the automatic
  boundary (convex outline + buffer) spans areas without contours: draw a boundary to avoid that.

## 0.6.4 (earlier the same evening)

## 0.6.4 (Fen's first test of 0.6.3 in QGIS)
- **TIN failed on survey contours** ("Intersection of constraint edges … can not be resolved"):
  breaks that cross, touch or nearly overlap (a contour digitised twice) are now split at shared
  points before triangulating; any segment the library still can't place is left out and reported
  in the TIN's options ("check the inputs for duplicated lines").
- **Save failed** ("'NoneType' object has no attribute 'getFeatures'") when one of Ridge's layers
  was no longer in the QGIS project: such layers are skipped (never read as "everything deleted")
  and come back on the next load.
- QGIS panel: no duplicate "Ridge" title; results and errors go to the message log at the bottom
  (errors in red), no box at the top; lists use QGIS's own add/remove/up/down icons, rows can be
  dragged to reorder (operations), no empty area under the options; hidden option rows leave no gap.
- Ridge layers no longer show QGIS's "temporary scratch layer" icon (QGIS draws it on every
  in-memory layer; Ridge removes it from its own).
- New project dialog: compact (no gap at "Save as"; fits itself when Advanced opens or closes).

## 0.6.3
Delivered earlier the same day; all suites passed (core 72, qgis 35, blender 40).

Fen's 0.6.2 test: everything worked; Blender regrade inside the property ~10 s, past it 20-25 s.

## 0.6.3 (agreed in conversation 17 Nov; Fen: "do it all now")
- **Phases** with their own design states (Existing, Proposed; add more before or after); Phase
  dropdown above State; standard IfcWorkSchedule/IfcTask; old files converted on open.
- **Terrain panel**: Starting terrain (survey or an earlier phase) + Update (previous / all
  earlier); the **operation list** (TIN, Pad) with on/off, order, timings, options; Refresh
  rebuilds only the current phase, later phases show "out of date".
- **TIN operations** (breaks incl. contours, spot elevations, boundary with holes; simplify,
  resample, flat-top fix, survey/datum check, offset). QGIS: from layers or drawn in per-TIN
  layers; Blender: curves (poly or Bezier) and a Spots mesh. Bezier breaks read-only in QGIS, with
  "Convert curves to polylines…".
- **One panel description** (`ridge_core.panel`) drawn by both apps; shared list-and-options
  widget for Terrain, Point Clouds, Entourage and Objects, Context. Renamed: Terrain, Point Clouds,
  Grading Analysis. Design basis removed. "IFC saved … ago" in both.
- QGIS: panel scrolls (opening sections no longer pushes QGIS off screen); no scratch-layer
  warning for Ridge layers; file name removed from the panel.
- Blender: Reload stays in the same .blend (Bonsai reloads without a fresh session); Reload is a
  text button; Refresh large on its own line with its shortcut.
- Both: cut/fill no longer washes whole graded tiles (rounding differences below 0.01 ignored;
  unchanged ground keeps the terrain colour); cut/fill measured against the phase's start.

### Asked of Fen then
1. A real survey shapefile as a TIN in Existing (datum check message; contours; holes).
2. Phases: switching, a third phase, Update from previous / all.
3. The new panel layout in both apps (sizes, labels), and Blender Reload in Bonsai mode
   (it now unloads Bonsai's objects and reloads into the same file: watch for anything left over).
4. Whether TIN breaks should eventually be honoured exactly (not only at DEM resolution).

### Known limits (0.6.3)
- A phase can start from the project DEM or an earlier phase; a **second DEM** (e.g. a historic
  survey file) as a start is not supported yet.
- Terrain detail, property boundary and project area are changed in QGIS (Blender shows them).
- TIN results are sampled at DEM resolution.

## 0.1 to 0.6.2 (short)
- **0.2.x**: large-DEM pipeline (Delatin to a verified tolerance; streamed build); pydelatin install
  fixes; panel follows the QGIS project; update-from-zip buttons.
- **0.3.0**: point clouds as dated surveys; Blender `Ridge/<project>` tree; mesh elements; QGIS
  auto-open, drop-to-add, Ridge logo.
- **0.4.x**: single repository; Update→Refresh; earthworks (cut/fill volumes, IFC quantities);
  editable pads in Blender; contours; QGIS sub-groups; one-task-at-a-time; Bonsai stale-object cleanup;
  cut/fill solids; incremental QGIS display (VRT patches).
- **0.5.x**: Blender Z = true elevation; contours from DEM; seamless block shading; sectioned UI
  in both apps (native Blender panels); Follow ground; background save; coordinates to 0.001;
  faster Blender pad edits and opens.
- **0.6.0**: accuracy zones. **0.6.1**: zones fixes (local coordinates, property picker, no silent
  fallback), Terrain detail dropdown, free-moving Ridge layers, right-click Add/Remove, "Proposed"
  naming, terrain last in layer list, contours follow the terrain toggle, Blender reload keeps views,
  Bonsai hides earthworks, ground-following objects always draped.
- **0.6.2**: safe and incremental terrain rebuilds, pydelatin in Blender, zones in the New project
  dialog, project area picker and Advanced zone settings, property buffer, icons on moved layers,
  Reload keeps all viewport and tool settings, persistent last result in Blender.
- **0.6.7**: principles, shared names, contour classes, cut/fill threshold + outline, TIN groups/rename/eye, terrain analysis per elevation band.
- **0.6.6**: cut/fill against a chosen terrain; transparent near zero; trimmed TIN outline; closed context lines.
- **0.6.5**: TIN preprocessing never fails; problems marked (circles, problem lines); no-data heights.
- **0.6.4**: TIN robust to crossing/overlapping breaks; save with a removed layer; QGIS panel tidy-up.
- **0.6.3**: phases; terrain operation list; TIN operations; one shared panel description and list
  widget; QGIS panel scrolls, no scratch-layer warning; Blender reload in the same file; cut/fill
  wash fixed.

## A note on the early history
0.6.0 plugin packages and the 0.4.0 repository snapshot, and the lost tests were rewritten. On
19 Nov 2026 the history before that was rebuilt from RDG's saved release packages (every QGIS and
Blender zip from 0.1.0), the ridge-core 0.1.0 / 0.2.0 and ridge 0.4.0 snapshots, and the Word
Architecture Framework v0.3 to v0.7 (originals were in `docs/history/` until 16 Dec 2026; in git at tag `v0.81.0`). Each release is a commit with a
tag (`v0.1.0` to `v0.7.0`); commits between releases before 0.6.0 were not kept. Where only one
plugin was released (0.2.2 Blender; 0.2.3, 0.4.1, 0.4.3 QGIS) the other carries over.
