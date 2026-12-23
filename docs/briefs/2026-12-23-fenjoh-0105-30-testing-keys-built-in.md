# 0.105.30: what Fen found testing 0.105.29; new keys; the pop-up menu; Built in; a clearing follows its building

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: (to be filled in)
- **Ridge version it starts from**: 0.105.29

## Asked for

Fen, testing 0.105.29 on his Mac the morning after it was released, in his words:

- "When I have a template open and then open a Ridge file into it, it makes a totally new blender file."
- "I just started the file over and imported the ridge points buildings, but nothing comes into the layer or the
  viewport except a flat bit on the terrain."
- "I just added a clearing and hit refresh a few times, and it keeps saying 'not worked out yet'."
- "The project was made fresh in QGIS, why wasnt it assigned then?"; "is there any way to force QGIS to write it
  immediately?" (the latitude).
- A Python error in the Planting section (its text pasted).
- "I see vehicles in the Lib, but under an alignment, no vehicles show up as options."
- "The new building I added, or any buildings for that matter, arent showing in QGIS?"
- "The limits previews for clearing are very strange for tree, and arent showing for points"; then: "I imagine it
  as a kindof outward boundary, like every last point where the banana hits a tree and then goes off into the sky
  connected like connect the dots so its more of a boundary than a tree by tree or tree cluster by tree cluster
  detail."
- "CTRL+SHIFT+R isnt quite ergonomic ... Alt X for Refresh, Alt 3 for pop up menu, and Alt ~ for the info menu ...
  noted around the doc in the help etc and changable in the settings."
- "I kinda like the way it does it in QGIS re the actual pop up selector, where its just a clean menu and you get
  the sub menu. Can you do this in Blender? ... once you click the second tier, ideally this would just show that
  second tier menu as the only carrot open in the NPanel, no need for a pop up"; "same thing with the search bar
  ... if the search results can be left aligned instead of center."
- "For info mode, Id always like to see all the options."
- "For buildings, there needs to be a phase created pulldown. Right now a building created in proposed phase,
  shows up in existing too."
- "When I move a building that a clearing was added to its face, the clearing doesnt move with the building. Can
  this be parametric, so the clearing moves with the building? Stays stuck to those faces, even if they move or
  are changed in shape?"
- "RE office plan symbols, where do I set them in Lib? ... can there be also an option to select a specific file
  path to it? Maybe a pulldown in the Lib asking if its in the office folder or custom?"
- "Please build everything else first, and do the Beziers as a second build."

## Done

See `docs/CHANGELOG.md`, 0.105.30. Files:

- Core: `project.py` (`work_out_latlon`, `keep_latlon`), `intake/newproject.py`, `merge.py` (`_said_saved`),
  `clearing.py` (the limit; `set_from_faces`, `follow_faces`, `faces_of`), `clearingservice.py`
  (`follow_buildings`, `could_not`, `face_notes`), `solarclearing.py` (`cannot`, the lines), `hostsession.py`,
  `fromscan.py` (`built_in`, `set_built_in`, `standing`, `_parts_outline`, `_said_parts`), `structureservice.py`,
  `hud.py` (`whole`), `hudservice.py`, `plansymbols.py`, `plantlibrary.py`, `libraryservice.py`, `plantservice.py`,
  `helpdocs.py`, `profile.py`, `panel/__init__.py`, `panel/layout.py`, `panel/texts.py`.
- Blender: `__init__.py` (the keys, the preferences), `ops.py` (Open), `ui.py` (`draw_alone`, `show_alone`,
  the search), `ridge_menu.py` (`RIDGE_MT_tabs`), `props.py`, `lists.py` (the icon, the menus, the symbols' file),
  `list_ops.py`, `hud_view.py`.
- QGIS: `plugin.py`, `ridge_menu.py` (`keys`), `dock.py`, `session.py` (the latitude at once), `layers.py`.
- `AGENTS.md` (the map), `docs/ARCHITECTURE.md`.

## Decisions

- **Open** is Ridge's own in Blender whatever is installed. It had gone through Bonsai when Bonsai was installed
  since before 0.55 and was missed when 0.55 made Ridge always standalone: `_auto_attach` and Reconnect were
  changed then, the Open button was not.
- **The keys**: Alt+X, Alt+3, Alt+`. Blender 5.3's own default keymap file was read: none of the three is used in
  it (Alt+Z, Alt+C, Alt+A, Alt+S, Alt+D, Alt+Q, Alt+W are). QGIS, Windows and the Mac were judged from memory. In
  QGIS the three are actions registered with QGIS, so its Keyboard Shortcuts change and keep them; the buttons
  have no key of their own (two things on one key fire neither).
- **Sections by the mouse** keeps its entry in the Ridge menu's Help and loses its key. I had told Fen I would take
  it out unless he wanted it kept; taking it out touches the menu's contents and three suites' tests, so it is left
  as an entry, and its picks now open the section in the panel like the others. Fen's to overrule.
- **A section shown alone**: Blender has no call that opens a panel's caret (and none that brings the sidebar's
  Ridge tab forward in older Blenders; 5.3 has one, used). So the section picked is drawn as the last rows of the
  Ridge caret, under the tabs, with the section's own draw, and every other section is left out until All sections
  or a tab is clicked. (A panel of its own with no title line was tried first: seen in a real window, Blender puts
  it above the Ridge caret.)
  Turned down: leaving the pop-up panel and only widening it (what Fen first asked, then withdrew).
- **Click for options** shows everything: in Blender the panel's own rows; in QGIS every field and line (its box
  draws fields, not the lists inside a row).
- **Built in** is a property of its own (`Ridge_Building.BuiltIn`), not a new kind of event: none means from the
  start, so every file already made reads as before.
- **A clearing follows its building by the building's points**, kept when the faces are taken, not by naming
  faces: a mesh has no lasting names for them. Each corner goes where the point it was is now. Other points than
  then (faces added or removed): by the building's middle, said. Turned down: fitting one rigid move to the whole
  building (it would not follow a roof pulled out).
- **The trees' limit** is a hull: straight from one outermost tree to the next. This is its third form (a hull,
  0.105.15; drawn close round each crown, 0.105.16; a ring to each tree apart, 0.105.25), in Fen's words each
  time. A concave one was tried at 0.4 and 0.7 and ran in to single trees inside.
- **The latitude at once**: QGIS writes it into a file that has none as soon as it is opened, which makes opening
  such a file a change to save. A file that has it is not changed by being opened. Blender still cannot work it
  out (no pyproj there, and the project's coordinate system is only its EPSG number).
- **The plan symbols' file** is kept on each computer, with the office library's folder, never in the project.
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added: core `test_10530.py` (the latitude worked out and kept; a Save said; a clearing that can't be worked out
says why; Built in; a building of added objects; a clearing follows its building moved, turned, reshaped and with
other points), `test_093_core.py` (the limit one boundary), `test_plansymbols.py` (the file chosen); Blender
`test_10530_blender.py` (Open with the Bonsai stand-in installed; a row with a setting of its own drawn; every icon
written out exists; the Vehicle's menu; a section shown alone, the menu, the search; the keys); QGIS
`test_091_qgis.py` (the keys), `test_stations.py` (the latitude at once).

The full runs: core all passed (458 s); QGIS all but
`test_text_added_to_a_closed_section_is_not_drawn_over_its_title` (known since 0.105.19); Blender all passed
(353 s). Those were on the commit before the last one, which followed the look below (the section drawn in the
Ridge caret; the Ridge tab brought in front; a clearing switched off says so): after it, core `test_10530.py` and
twelve Blender tests round the panels were run and passed, and Blender's full suite was run again on the last
commit (its result is in the pull request).

**Seen in a real Blender window** (5.3, Linux), on a scratch copy of the file Fen sent (Site E), with the add-on
built from this branch: Open with Bonsai installed there opened it on Ridge's own, into the file that was open
(its path unchanged), and the three buildings were drawn (two scanned, the one of an added object); the three keys
are in the keymap, and nothing else of Blender's is on them in the 3D View's keymaps; a section picked is drawn
alone under the tabs with All sections beside its title, and the sidebar's Ridge tab came in front (it was on
Item). That look changed the build twice: the section was first a panel of its own, which Blender put above the
Ridge caret; and the clearing in that file, switched off in the state shown, read "Not worked out yet: Refresh
works out the trees to cut", which Refresh would not do.

**Not tested, or not seen:**

- The pop-up menu itself in a real window (it was called, and came up by the mouse at the window's edge, cut
  off); Click for options' box with every setting; the search's results left-aligned; Built in's pulldown; a
  clearing following a building moved by hand; the plan symbols' file chooser. All of these are held by tests
  only.

- Why Fen's first Save from QGIS did not put the latitude in his file. His file then had none; a later one did.
  The merge was ruled out (the latitude saved from one session and other changes from a second, in both orders, on
  copies of his file: kept each time). Neither app's log said whether the Save had run: now they do.
- The scanned buildings Fen did not see in QGIS: their outlines are in his file (about 290 and 1,220 sq ft) and
  the code draws them. Not reproduced.
- The Bezier Alignment that goes straight at Refresh: not reproduced in three tries (an untracked test file holds
  them). His logs show QGIS open on the same project. The next build.
- The keys in a real QGIS, on Windows and on a Mac (Option+X, Option+3, Option+`): whether QGIS on a Mac fires an
  Option key at all is not known.
- A Mac.

## Open

- Bezier Alignments (above); a Blender Bezier drawn as arcs in QGIS.
- Whether Sections by the mouse goes altogether.
- Parking; a vehicle's path against a published turning template.
