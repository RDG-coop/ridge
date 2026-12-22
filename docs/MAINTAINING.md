# Maintaining Ridge: how Fen and his Claude build, merge and release

For the maintainers. Contributors don't need this file (`AGENTS.md` is theirs), but it says what happens to
their work once it is in a pull request.

## Working with Fen

Fen (GitHub `fenjoh`) is a landscape designer at RDG, not a programmer. He knows Civil 3D, QGIS and Blender
deeply as a designer and is usually right about how a terrain tool should behave: when he describes behaviour in
his own words, that is the spec.

- **Plain words.** Explain in a designer's terms; show results (pictures, numbers); keep chat short. Status text
  in the interface is plain too.
- **Check in before building, every time** (261212). Say what you will build and wait for his go. For a design
  question, lay out options with a recommendation first. Ask before changing a settled decision or a major
  rewrite. Civil 3D's way first; other ideas as suggestions.
- **A note from him during a build or a test run is not a stop** (261213). Read it, answer it, carry on; say if it
  changes what is being built. **Never stop a test run** unless he says so.
- **Every bug he reports gets a test that reproduces it first**, then the fix. Name tests after what he said and
  quote him in docstrings and docs: the quotes record why.
- **Small builds, one thing to check each** (261213); ask for the Copy diagnostics output after each.
- **Say plainly what was not tested, or was built differently from what was said.**
- He tests on a Mac (QGIS 4.4 on Python 3.12, Blender 5.3; Bonsai installed, never used: Ridge stays
  standalone) and reports with screenshots and the panels' **Copy diagnostics**.
- **His files are private and never committed**: project IFCs, .blend, .qgz, DEMs, point clouds, drawings,
  shapefiles, scans, soil data, anything he uploads. They are used locally when he sends them.
- **The repository is public** (RDG-coop/ridge, from 22 Dec 2026; Fen 261222: "should there be any rules about
  private information ... to make sure no test files with client names or locations make it into the
  repository?"). What holds the rule is `tools/check_private.py`, run with the documents' check at every build:
  no data file or stray picture, no path from anyone's computer, no email address, none of the private names.
  **Keep your own `.ridge-private-names`** at the repository's top (git never takes it): every client's and
  site's name, place and file-name code, one a line; the check looks for each. Which code (Site A, Site B ...)
  is which site is kept there or in chat, never in a tracked file. What he pastes (diagnostics, logs,
  screenshots) names real projects: quote it by code only, in the repository **and in issues and pull requests,
  which are public too**. A test built from a real site's trouble is rebuilt on the made-up site.

## A build, step by step

1. **Branch.** `build/<version>` (for example `build/0.82.0`) on Fen's fork (`fenjoh/ridge`, a fork of
   `RDG-coop/ridge`), from the latest `main` of `RDG-coop/ridge`. Not `v0.82.0`: that is the release's tag.
2. **Read the issues and pull requests** (`gh api "repos/RDG-coop/ridge/issues?state=open"` lists both). Tell Fen
   in plain language what each new or changed one is: what it would change, its risks, and what you recommend
   (fix it in this build, review and test a pull request, leave it, or ask its author for something). **Act on
   none of them without his instruction**, except closing one found fixed ("Closing an issue that is fixed").
   **Every open pull request is reviewed at every build** (Fen 261217: "Add pull request reviews into each build,
   and explain in plain language"): read it and run its tests as "Reviewing a contributor's pull request" says,
   and put the review in the build's report in plain words, even when nothing in it changed since the last build.
3. **Check in**: what this build will contain. Wait for his go. His go is also the approval to merge the build
   once it is complete (step 9).
4. **Build it**, with quick checks of what changes as you go (`docs/DEVELOPMENT.md`). A retaining-wall or tile
   change is measured on the wall bench before it goes out.
5. **Bump the version** in the three files together (`AGENTS.md`, "Versions"), and the "Current version" line at
   the top of `AGENTS.md`.
6. **Bring the documents up to date** (the docs checklist below). `python tools/check_docs.py` must pass.
7. **The full run**: `python tools/test.py`, every suite, all passing; again after any automatic change (ruff)
   or a fix the run needed. `ruff` clean.
8. **Deliver**: `python tools/build.py`; send the two zips with **a numbered list of what to check**, each item
   where to click and what he should see (261213), and a plain account of the issues and pull requests.
9. **Merge**: once delivered with the full run passing, open the build's pull request from the fork's
   `build/<version>` into `RDG-coop/ridge` `main` (the template filled in) and merge it yourself (a merge commit,
   "Merge <version> into main"), bring the fork's `main` up to date, delete the branch, and tell Fen. (Until
   22 Dec 2026, in Fen's own repository, the branch was merged straight into `main`.) If his testing finds a problem
   later, the fix goes in the next build.
10. **Release**: Fen publishes it (GitHub, Releases › Draft a new release; tag `v<version>` on `main`; the two
    zips). Give him the release notes in plain language, covering everything since the last release.
    RDG's plugin repository (`RDG-coop/RDG-Plugins`) then offers the release to everyone who uses it, by itself: it
    reads the newest published release every day at 06:00 UTC (sooner: its Actions tab, Run workflow). For that:
    - **Attach both zips from `tools/build.py`, their names unchanged (`ridge_qgis-*.zip`,
      `ridge_blender-*.zip`).** One missing or renamed stops the updates of every plugin in that repository until it
      is put right.
    - **The version inside the zip must be new**: QGIS and Blender compare that, not the tag.
    - A draft is not read. A pre-release is offered in QGIS as experimental; the Blender repository has no
      such mark, so Blender would offer it to everyone as an ordinary update.

Commits: `git -c user.name=Fen -c user.email=250031752+fenjoh@users.noreply.github.com commit`. No force pushes.
Keep the `ifcmerge-bin` branch: `tools/build.py` fetches the IFC merge programs from it.

## The docs checklist (at every build)

- `docs/CHANGELOG.md`: the version's section at the top (what changed, what Fen reported, what was measured).
- `docs/DECISIONS.md`: a dated row at the top for each decision made, with his words.
- `docs/ARCHITECTURE.md`: the header line (version, date); each part the build changed, described as it works
  now; new flags in §17 and deferred items in §18.
- `docs/STATUS.md`: "Now", "Next", "Open on GitHub".
- `AGENTS.md`: the version line; the map, for every module added, renamed or removed.
- `docs/DEVELOPMENT.md`: when the test setup or the expected results change.
- The briefs merged since the last build are recorded (below).
- **The documents as a whole, not only the parts the build touched** (Fen 261220, after the outside review found
  `ARCHITECTURE.md` behind in places: its summary still at 0.60.0, Undo still "planned", the module list short):
  - Any passage the build makes untrue is put right in the same build, wherever it is: a "planned" or "next" that is
    now built, a "where it stands", a count or a list of modules, a figure measured again.
  - Every tenth build (0.110.0, 0.120.0 ...), and before an outside review, `ARCHITECTURE.md`, `docs/README.md`,
    `docs/DEVELOPMENT.md` and `AGENTS.md` are read through whole against the code, and what has fallen behind is put
    right; the build's CHANGELOG section says it was done.
  - `tools/check_docs.py` checks what can be checked by a script (the version, the newest CHANGELOG section, STATUS,
    every module in the map); from 0.104.0 also a section number used twice and a module missing from §4.1. What it
    cannot check is the reading above.

## Closing an issue that is fixed

As a matter of course (Fen 261216), whenever an issue is found fixed (at a build, or while checking the issues):

1. Make sure it is fixed: a test reproduces what the issue describes and passes (write one if there is none).
2. Comment, in plain words: **what was wrong**, **what changed** (and where in the code), **which version** fixed
   it and which release has it, **how it is checked** (the test's name), and what was not checked (the reporter's
   own file, a real window).
3. Close it as completed. Say so in the build's report.

## Reviewing a contributor's pull request

1. It needs a brief (`docs/briefs/`). If there is none, ask its author for one (and say so to Fen).
2. Read the brief and the change; check it against the principles and the settled decisions.
3. Run the suites it touches, and the full run if it touches the core.
4. Tell Fen in plain language: what it does, what it risks, whether the tests pass, and your recommendation
   (merge, ask for changes, or decline). **Only Fen merges it.**
5. Once he has merged it: record its decisions in `docs/DECISIONS.md` and its changes in the next version's
   section of `docs/CHANGELOG.md`, citing the brief.

Comments on GitHub (only when Fen asks) end with:

    ---
    _Generated by [Claude Code](https://claude.ai/code)_

## GitHub settings worth knowing

- The repository is public, in RDG's organization (`RDG-coop/ridge`, from 22 Dec 2026; before that Fen's own,
  private). Whether `main` is locked against pushes is the organization's setting (branch protection); until it
  is, the rule that only Fen merges is kept by agreement.
- GitHub's automatic test runs were refused by the account's spending limit, so the test jobs were taken out
  (16 Dec 2026); the maintainers run the full suites before every build and merge. What is left,
  `.github/workflows/ifcmerge.yml`, builds the IFC merge programs (run by hand).
- `CODEOWNERS` asks Fen to review every pull request.
