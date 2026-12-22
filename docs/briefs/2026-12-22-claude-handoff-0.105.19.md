# Handoff at 0.105.19: from the cloud session to Fen's own computer

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code (the cloud session that built up to 0.105.19)
- **Ridge version it starts from**: 0.105.19
- **For**: the maintainers' Claude working in a local folder on Fen's Windows PC, as Ridge Points' does

## Asked for

Fen, 261222: "write it a handoff brief thoroughly going over where we're at and make sure all the docs on the
repository are up to speed". And: "I'd love to have both [GitHub accounts] logged in so that it can accept the pull
requests too on my behalf."

## Read first, in this order

1. `AGENTS.md`, then `docs/MAINTAINING.md` (how Fen works, the build cycle): the rules are there, not repeated here.
2. `docs/STATUS.md`: what is next. Then this note.
3. `docs/CHANGELOG.md`, 0.105.14 to 0.105.19: the last week, in Fen's words with what was measured.
4. `docs/DEVELOPMENT.md`, "On Windows": what to expect setting up the tests there. Nobody has done it yet.

## Where the code is

- **Home**: `RDG-coop/ridge`, public; `main` is the trunk and is protected. **Work**: Fen's fork, `fenjoh/ridge`, one
  branch a build (`build/<version>`), a pull request back into the home's `main`.
- A local clone wants both: `origin` the fork, `upstream` the home. Start each build from `upstream/main`.
- **Keep the branch `ifcmerge-bin`** on the fork: `tools/build.py` takes the IFC merge programs from it.
- The history before 22 Dec 2026 is only in `fenjoh/ridge-archive` (private). Keep it private: its history holds real
  sites' details that were taken out of today's files.
- **0.105.19** is on `build/0.105.19`. When this was written its pull request was not open yet. Look on GitHub: if it is
  merged, start from `upstream/main`; if not, ask Fen before starting the next build on top of it.
- **Pull request #19** (`feature/plugin-repository`, from another of Fen's sessions): Ridge in RDG's plugin repository.
  Once merged, it says how a release must be published (both zips, names unchanged). It changes `metadata.txt`'s
  icon and experimental lines, not the version.

## Who may do what on GitHub

- Fen wants the session on his PC to accept pull requests for him. The rule in `AGENTS.md` and
  `docs/MAINTAINING.md` stands with that: **its own build's pull request, once delivered and fully tested; anyone
  else's only when Fen says so for that one**, after a plain-language review. Releases: only when he says so, each time.
- Check which GitHub account is acting (`gh auth status`) before a merge or a release.
- The cloud session could push to the fork only: it never opened, merged or released anything on `RDG-coop/ridge`, so
  how `main`'s protection treats a merge is not known.

## Where the work stands

**Just built, not yet seen by Fen in his own windows (0.105.19)**

- One path of the sun (`solarclearing.SunPath`) is drawn as the banana, cuts the trees and clears a point cloud. On Site
  E: 137 trees cut, 86 of them off the property; the file he had held 15.
- **Trees off the property are cut by default.** Fen, 261222: "trees outside of the property line should be cut, this is
  important information design wise ... keep it by default to cut all trees, and have it optionally to limit". The
  option is Keep trees off the property.
- Banana reach; the shape from every edge; the rails solid, five times heavier, under Interface › Lines.
- Raise `solarclearing.RULE` whenever the way trees are chosen changes, or files keep their old trees.

**Waiting on Fen**

- His testing of 0.105.16 to 0.105.19 (what to look at is in the changelog's sections).
- Site D's linked house (the architect's IFC): the snow band and the see-through roof were fixed on a made-up house only.
- How a standing tree's carbon is to be estimated (height and spread, or trunk size): the carbon lost to a clearing
  waits for it.
- Whether Copy diagnostics should leave out the project's path (offered, not answered; until then what he pastes
  names real projects).

**Next, when he says go** (`docs/STATUS.md`, "Next", has all of it)

- Skip the plants' part of a redraw whole when nothing it reads was written. Fen: "Nothing should redraw unless it's
  specifically been affected."
- The ground's solid rebuilt only where tiles changed (6.2 s of a 15.2 s Refresh on Site A).

## What Fen has said that is easy to get wrong

- Both apps have the same features and options "unless otherwise noted".
- A clearing's preview updates at once; the clearing itself waits for Refresh.
- All of a clearing gets the hours of sun wanted, not a share of it.
- A paving that something grades over is held by a retaining wall along the step; it does not override the grading.
- The big lists (Terrain Operations, Hardscape, Plants, Planting Areas, Assemblies, Phases, States) stay as they are.
- He sends notes in many messages while a build runs: answer, carry on, and say if it changes the build.

## What the PC can do that the cloud could not

- **Real windows.** Every display fault of the last rounds was seen by Fen, not by a test: the suites run without a
  window. Open the change in QGIS and Blender and look before delivering. He himself tests on a Mac (QGIS 4.4, Blender
  5.3), so a PC does not stand in for his check.
- **His real files**, if he gives a folder. Work on copies. Keep them outside the repository's folder: it is public.
- Which site is which code (Site A to Site E) is written nowhere in the repository: ask Fen in chat.

## Lessons from the cloud session

- Never run the full suites in the folder being edited: use a separate `git worktree` for each suite
  (`docs/DEVELOPMENT.md`). There, 4 processors, the three suites side by side took 50 to 55 minutes.
- Check a geometric result another way before calling it right. The first two versions of the clearing passed their
  tests and missed half the trees; tracing the rays one by one showed it.
- `ruff format` on `core qgis blender` only: on `tools` it rewrites a file that is laid out by hand.
- `test_081_blender.py` run just before `test_098_blender.py` in one process made four section tests fail; each
  passes alone and in the full run. Not looked into.

## Done

This note, and the documents brought up to date: `docs/STATUS.md` (what is now, items since built taken out, issue numbers
after the move), `docs/DEVELOPMENT.md` (Windows, results, what GitHub runs), `docs/MAINTAINING.md` (GitHub's checks,
`main` protected), `docs/ARCHITECTURE.md` (the DXF export no longer "planned"), `docs/ridge-points/README.md` (contract 6,
the shared results file).

## Tested

The full run of 0.105.19 (Linux, the made-up site): core 901 passed, QGIS 293, Blender 395;
none failed (38 skipped, for data or tools that are not there). It was started before the test that reads Ridge Points'
results file was added; that test, with the rest of its file, passed on its own. Only documents changed after that.
**Not tested**: anything on Windows; 0.105.19 in a real window or on a Mac; the point cloud's side of the clearing on
a real scan. `docs/ARCHITECTURE.md` was searched for what had fallen behind, not read through whole: that is due at
0.110.0.

## Open

- Close issue #17 on `RDG-coop/ridge` (setting up RDG's account: done) and mark `ridge-archive` archived: Fen's.
