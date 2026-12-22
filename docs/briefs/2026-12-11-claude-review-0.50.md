# Second review of Ridge, on 0.50 (11 Dec 2026)

Asked for by Fen after the stabilising build: the whole project this time, not the areas he had flagged, and an
outside opinion. What was safe to fix before the internal roll-out is built in 0.51; the rest is laid out here with
a recommendation and waits for his go.

"Measured" means run here, on Site A or the test site, in a two-core sandbox. "Read" means from the code.
Nothing here was seen on a screen: Blender's viewport, Undo by keyboard and the QGIS panel as drawn are outside
what a headless run can check.

## The short version

1. **The shape is right, and it held.** One IFC file, the logic in the core, two thin editors, the panel
   described once. The proof is in this round's two worst faults: each was fixed once, in the core, and both apps
   were fixed by it.
2. **The recurring fault is one fault.** Things are worked out, written or drawn again when nothing they depend
   on changed. Fen named it (principle 15, and again on 261211). Both reviews found it one feature at a time,
   because skipping is something each feature has to remember to do. 0.51 turns it round for the first time: one
   test in each app that fails for *any* kind of thing that is done again. It found a case within a minute of
   being written that 230 feature tests had not (the cut and fill solids).
3. **Before rolling out, the two things I would settle are not code:** nothing checks a change automatically
   (GitHub's checks have not run for 100 runs: a billing limit), and Ridge's actions are not in Blender's Undo.
   Both are below (R1, R7).

## What was found, and what 0.51 did

| | Finding | How known | 0.51 |
|---|---|---|---|
| F1 | QGIS drew every layer again at every Refresh of any project with a hardscape in it. The Refresh's report counted the hardscapes there *are*; that was read as "hardscape changed". Blender's Refresh did the same, which is why 0.50's was still 2 s. | Measured | Fixed, with a test |
| F2 | An automatic project area whose operations reach past the survey's edge "grew" to the same area at every Refresh: the existing terrain's zones made again, 14 properties written, the view drawn again. Never settles. | Measured (test site) | Fixed, with a test |
| F3 | A whole redraw in Blender renamed the stations and rail previews (".001" and back) and gave the Alignments, Areas, targets and every context layer new data, with nothing changed. | Measured | Fixed; in the quiet test |
| F4 | The cut and fill solids were removed and made again at every redraw. | Found by the quiet test | Fixed |
| F5 | Opening in Blender looked up the ground under the point cloud's 3 million points every time: 10.7 of 34 s. | Measured | Kept on disk: 20 s from the second opening |
| F6 | 13 lines in Site A' file had an empty list of segments, which the IFC schema forbids. The tidy-up at Save emptied a line whose points were all at one place. | Measured (validator) | Fixed; repaired at the next save |
| F7 | 11 curves of two Alignments break IFC's rule on continuity. At a hairpin corner IfcOpenShell's alignment builder writes an arc of more than 180° and marks it discontinuous. Ridge's own drawing and grading do not use this curve; other software might. | Measured (validator) | Flagged in 0.51; **fixed in 0.52** (`stations.mend_arcs`: the arc turned the short way, which ends exactly on the next segment) |
| F8 | About 40 things are remembered at the top of 20 Blender modules. Closing a project emptied the costly ones; five others were left (each is checked when used, and none was caught going wrong). | Read | One place empties them; a test fails for a new one that is in neither list |

Site A after 0.51: Refresh with nothing changed 0.5 s in Blender (0.48: 15 to 40 s; 0.50: 2 s) and 0.6 s in
QGIS (1.7 s); a whole redraw with nothing changed touches no object.

## What I think, stepping back

### R1. Ridge's actions and Blender's Undo (the one I would decide first)

Of Ridge's 135 operators in Blender, 5 register with Blender's Undo. (Corrected 261212: this said "some 320",
a count of every place an operator is named.) So after a Ridge action (a changed option,
an added station, a Refresh) Ctrl+Z undoes *the last Blender step before it*, and can take objects Ridge drew
since then with it, while the IFC keeps the change. 0.50 made Ridge redraw the ground stage after an Undo so the
view is not left broken; it does not make Ridge's own actions undoable, and it does not redraw the whole view
(that would throw away edits not yet applied, which is worse).

People new to Ridge will press Ctrl+Z. Three ways to go:

- **A. Say it plainly (small).** After an Undo, one line in the panel: "Undo stepped back Blender's last change.
  Ridge's own changes are undone with Discard changes or by opening the last save." No behaviour changes.
- **B. Ridge's own Undo (medium; my recommendation).** IfcOpenShell can record changes to the model and step
  back through them. One "Undo last Ridge change" in the panel (and the Ridge menu) for both apps, kept in the
  core, so QGIS gets it too. It does not fight Blender's Undo; it sits beside it.
- **C. Join Blender's Undo (large).** Every operator registered, and the IFC stepped back in the Undo handler.
  The most natural to use and the hardest to get right, since Blender restores the scene and Ridge would have to
  restore the model to match, every time.

A is worth doing for the roll-out whatever is chosen later.

### R2. The same list is written twice, in two styles

A list (Hardscape, Plants, Sections …) is described once in `panel.py`, which is right. What happens when a row
changes is not: Blender has one 327-line function with 182 `if key == …` branches (`lists.set_option`), QGIS has
33 small provider classes in the dock. Both end in the same session call and then decide, each in its own way,
what to draw again. That second half is where the two apps drift, and it is where "what must be drawn again"
gets decided by hand, list by list.

Recommendation: a list kind as one class in the core (its rows, its options, what a change calls, and *which
roles a change makes stale*). Each app keeps only "draw these roles". This is the largest gain in reuse I can
see, and it puts the redraw decision in one place, which is the same fault as above seen from the other side.
Not a pre-roll-out change.

### R3. Four files hold a quarter of the code

`dock.py` 8,157 lines (one class of 202 methods), `hostsession.py` 5,789, Blender's `lists.py` 5,788, `panel.py`
5,278. 40 functions are over 100 lines; the longest is 718. Nothing is wrong inside them that I found, but every
change to them is a change to a file nobody can hold in their head, and two people cannot work in one at once
without merging. Splitting by feature is mechanical (the session is already 12 mixins in one file; one file each
is a morning's work with the tests as the guard). I would do it right after the roll-out, in one build that does
nothing else.

### R4. "Skip when nothing changed" should be the default path, not a habit

Today each derived thing (a wall's body, a layer's look, the ground, a line's mesh) carries its own key and its
own "same as before?" test, each written by hand, each a little different. 0.50 and 0.51 added ten more. The
quiet test now catches the ones that are missing; the next step is one small helper every derived thing goes
through (a name, what it is made from, how to make it) so that skipping is what happens unless the feature opts
out, and so Copy diagnostics can list every derived thing with how many times it was made this session. That list
would have shown all eight findings above without a review.

One case of it worth knowing: the view's own key (`HostSession.view_key`) includes the count of *every* property
written anywhere. It is safe (it never misses a change) but it means one stray write anywhere redraws
everything, which is how F1 and F2 became whole redraws. Per-layer keys would be the fix; the helper above is
the way there.

### R5. Tests: many per feature, few for the whole

About 1,000 tests, and they are good at what they cover. What both reviews found sat between features. Three
whole-project checks would have caught nearly all of it, and two now exist: the quiet Refresh (0.51), "every
entity the same after a Refresh that changed nothing" (0.50). The third I would add: save the every-kind project
and run the IFC validator on it in the suite (F6 and F7 were found by running it by hand).

### R6. Where the time still goes

- **QGIS, first draw after opening: 12 s** on Site A. About 3 s is the recovery copy (the whole 35 MB
  file written), 3 s sampling the terrain under lines, 1.5 s grading the previews.
- **Blender, opening: 20 s.** The ground's solid is 5.7 s of it and could be kept on disk as the cloud's ground
  now is; dashing the soil lines is 1.2 s.
- **Save: 8 s** in Blender, most of it writing the file. A 35 MB file is the cost; the answer is the large-files
  work (surveys in their own file), which changes how projects are stored and is Fen's call.

### R7. Ready to roll out?

What is in place and held up: a file from a newer Ridge is refused, not half read; who else has the file open is
shown; saves merge; a recovery copy is kept; Copy diagnostics now times each step; Check the view runs in the real
window.

What I would do before colleagues depend on it:

1. **Get the automatic checks running again** (the GitHub billing limit), or agree that the three suites are run
   by hand before each zip. Today nothing checks a change unless I run it. The Blender suite takes 45 minutes
   here; a five-minute subset (the quiet test, the stability tests, open and save) would do for most changes.
2. **Have one colleague install from the zips on a clean machine** before the rest. Install and first open are
   the part no test here sees.
3. **R1's option A**, so Ctrl+Z does not surprise.

### R8. Using what Blender and QGIS already have

Read, not seen, so lightly held. QGIS: Ridge uses map tools, background tasks and the message bar as QGIS means
them. None of Ridge's actions is a Processing algorithm, so they cannot be used in the model builder or batch
runs that RDG already works with; Refresh, the DXF export and bringing in a survey would be natural first ones.
Blender: selection of several rows uses Ridge's own dots because Blender's lists hold one row, which is the right
call; the main gap is Undo (R1).

## Not done in 0.51, and why

- **The QGIS panel's forms** rebuilt only where changed (0.6 s a refresh): eight places in the 8,000-line dock,
  and I cannot see the panel. After R3.
- **The seam skirts** the ground lifts: works, costs 0.14 s, and is inside the quiet test now.
- **Large files split**: changes how projects are stored. Fen's call.
- **F7**: the library's output; flagged.
