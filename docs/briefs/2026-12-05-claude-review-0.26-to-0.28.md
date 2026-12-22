# Review of 0.26 to 0.28 (5 Dec 2026)

By the core developer instance, answering `2026-12-brief-0.26-to-0.28.md`. Branch `review-0.28`.
Checked: the brief's item 3 (the cut modifier and display objects), item 4 (`set_pset`), and its
weak points on the readout. Not checked here: soils on the real geodatabase, AR on a device, QGIS 4.

## Found and fixed (each with a test that failed first)

| What | Where | Test |
|---|---|---|
| **An object the cut hides read as "reshaped".** The cut switches off what stands on the viewer's side with `hide_viewport`; Blender then gives such an object's mesh without its modifiers. An Object with a modifier (a rock with Subdivision) showed as a pending edit the moment a cut hid it, and Refresh would have written its bare mesh to the IFC. `_diff` no longer compares the shape of an object switched off in the viewport. | `blender/ridge_blender/edits.py` | `test_an_object_the_cut_hides_is_not_read_as_reshaped` |
| **The readout's look was 60 ms, twice a second**, on Site B (2,160 plants, no hardscape, no Planting Areas): mostly the plants' ground walked again. A quick check first: the session's `edit_count` (0.24) and `pset_cache.writes(model)` (Bonsai's writes too). While both stand still, everything is read again only every `READOUT_LOOK_S` (3 s), for a change that went round both. Now 0 ms a look. (The brief says there is no change counter: these two are it.) | `hostsession.ReadoutMixin.readout_lines` | `test_the_readout_looks_again_cheaply_and_says_a_fault` |
| **An error in the grading's volumes made its lines go missing**, and was logged at every look (twice a second: it would have pushed everything else out of Copy diagnostics). A project without terrain gives zero volumes and no error, so the catch only ever hid real faults. Now the readout says "Grading: could not be worked out", and the fault is noted once. | `ReadoutMixin._readout_work`, `_readout_fault` | the same |
| **`remove_pset` still found a type's set** from its occurrence (`set_pset` writes the element's own since 0.26). No caller does that today (the project, and state overrides): made to match before one does. | `project.py` | `test_removing_an_elements_set_leaves_its_types` |

## Checked and found right

- **`set_pset` writing the element's own set** (brief, decision 4): right, and the only reading that
  keeps a plant's own value its own. One declared set sits on both a type and its occurrences
  (`Ridge_GroundTreatment`); every other `Ridge_*` set is on one or the other, so no caller relied on
  the old reading. Reads still merge the type's under the occurrence's, so clearing an element's own
  value (None) gives its type's again.
- **The cut modifier never reaches the IFC**: it goes only on display meshes (`CUT_KINDS`: terrain,
  background, hardscape, ground rings, soil), all in `_diff`'s skip list; Objects and plants are
  switched off, not cut. `build()` runs `apply_cut` at every draw, so a stale modifier (a .blend
  saved while cutting) is taken off at the next draw.
- **Display kinds**: the kinds 0.26 to 0.28 added (ground rings, sections and their cameras, the soil
  kinds) are in `_diff`'s skip list. Some older ones are not named there (`contours_overlay`,
  `new_contours`, `view_eye`, `tin_problems`); they are passed over only because they sit outside the
  plants' and Objects' collections. Not followed further here.

## Left as they are, worth knowing

- `_diff`'s skip list is a tuple of names in one `if`. Each new display kind must be added by hand,
  and a missed one is read as something the user drew. Suggested: display kinds declared once
  (`view.DISPLAY_KINDS`, or a "display:" prefix), with a test that every kind a view sets is either
  declared display or handled.
- `RidgeProject.pset_values` reads only an occurrence's sets (types keep theirs elsewhere in IFC): on
  a type it answers {} without saying so. Its three callers pass occurrences.
- The cut shows in renders (a modifier) but what it switched off still renders (`hide_viewport` is
  the viewport's only).
- Ridge closed while cutting: Bonsai's own objects it switched off may stay off (not tested).
- An Object added to the Ridge tree while switched off in the viewport is stored without its
  modifiers (before 0.26 too).
