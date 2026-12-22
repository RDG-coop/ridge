# Preparing a repository for shared development: docs, GitHub and a licence

- **Date**: 2026-12-16
- **Author**: fenjoh, with Claude Code (the maintainers' Claude)
- **Branch**: `docs/shared-development` (merged into `main` once Fen has looked at it)
- **Ridge version it starts from**: 0.81.0

Written so it can also be handed to another Claude instance doing the same for another of Fen's repositories
(Ridge Points first): it says what was asked, what was done and decided, in what order, and what to watch for.
Read it as a recipe; adapt each step to the repository in front of you.

## Asked for

Fen, 16 Dec 2026, as colleagues are about to join: "I have a colleague or two that are going to be coming on the
development team. You and I remain the primary developers, so we're responsible for the main branch, but the team
will be forking and submitting pull requests. I'd like to get our whole system organized better in anticipation of
this." In particular:

- a review of the docs folder, and **a clear landing point for another agent to get oriented**: a road map to the
  project, the docs to read, the open issues;
- **a rule that the docs are brought up to date at every build**;
- **a place where contributors (and their agents) leave brief notes** on what they did, why, the decisions made
  and their user's input: a "contract" for briefs and pull requests;
- **the decision log out of the architecture doc into its own file**;
- best practices for a shared GitHub space; a tidy-up of files and settings; and **a licence: "open source with
  attribution"**.

Along the way he added: **only he merges into `main` and releases**; the maintainers' Claude works on a branch
named for the version and **merges its own build into `main` once it is delivered and tested**; **at every build
the issues and pull requests are read and reported to him in plain language** for his instruction; **no one's
email or private information in the repository**, the same rule for everyone; the CI test runs (which never ran)
removed; the backlog turned into issues, with "nice to have" kept apart from real errors; and brevity in the docs
without losing content.

## Done, in the order it was done

**0. Discussed before changing anything.** An inventory of every document (lines, last change, what it is,
whether current) and of GitHub (branches, releases, labels, settings), then a proposal with pushback and
questions. Fen answered: agents other than Claude Code will contribute (so tool-neutral docs); a brief on every
pull request; newest first for the decision log and changelog; two changes (moves first, then new writing).

**1. Moves, no rewording** (one commit, easy to check):

- `docs/DECISIONS.md`: the architecture doc's decision log (an appendix of 237 dated rows) taken out whole and put
  newest first (sorted by date, the original order kept within a day).
- `docs/CHANGELOG.md`: every version's section taken out of `docs/STATUS.md`, newest first; `STATUS.md` rewritten
  as one page: now, next, open on GitHub, where the backlog is.
- `docs/briefs/`: every old review, build plan, design note, brief of earlier work and the account handoff moved
  in, renamed `YYYY-MM-DD-<author>-<topic>.md` (the date each was first committed: `git log --diff-filter=A`).
  The folders they came from (`reviews/`, `design/`, `related/`) were removed.
- `docs/history/` removed (old Word versions and build-by-build stories): git keeps them; the docs say the tag to
  find them at. Fen: "Architecture covers current and the decisions history gives us that."
- Living content found inside old files was moved to where it lives now, not into briefs: the ecology method into
  the architecture doc, the wall benchmark's account into `DEVELOPMENT.md`.
- **Every reference to a moved file followed it**: grep the whole repository (docs, code comments, test
  docstrings, tool scripts, workflow files) for the old paths and replace them. Long new paths in code comments
  broke the line-length lint: shortened there to `docs/briefs: <topic>`.

**2. New writing** (one commit):

- **`docs/README.md`, the landing page**: what the project is in one paragraph; who does what (maintainers own
  `main`; contributors fork); what to read in what order; a table "which document answers which question"; a
  glossary of the project's words.
- **`AGENTS.md` at the top, the briefing for every agent and person**: the rules for everyone (only Fen merges and
  releases; fork and branch; a brief on every pull request; no private information; keep to the principles; settled
  decisions are not reopened without Fen; say what was not tested); **the contract** (what a brief says, what a pull
  request says, what a contributor changes and what they leave to the maintainers); **the map of the code**, which
  now names every module (the old map named about half: the rest were added, grouped by subject, one line each);
  versions; commands. `AGENTS.md` is the file most coding agents look for.
- **`CLAUDE.md`** reduced to an import of `AGENTS.md` (`@AGENTS.md`) and a pointer for the maintainers' Claude to
  `docs/MAINTAINING.md`, so a contributor's Claude Code doesn't take itself for the maintainer.
- **`docs/MAINTAINING.md`, for Fen and his Claude**: how Fen works (from the handoff, without personal details);
  the build cycle step by step (branch `build/<version>`, not `v<version>`, which is the release's tag; read the
  issues and pull requests and report them in plain language, acting on none without his say; check in; build;
  bump the version; the docs checklist; the full test run; deliver with a numbered list of what to check; merge into
  `main` on delivery; Fen publishes the release from plain-language notes); reviewing a contributor's pull request;
  GitHub's limits.
- **The docs checklist at every build**, and **`tools/check_docs.py`**, run by the test suite
  (`core/tests/test_docs.py`): the version is the same in the code and every doc; the map names every module and
  nothing that is gone; briefs are named as the contract says; no email address anywhere in the docs. It checks
  only what can be checked by reading; whether a doc says the right thing stays a person's job.
- **`docs/briefs/README.md` and `_TEMPLATE.md`**: Asked for, Done, Decisions (proposed decisions go here; the
  maintainers record them in `DECISIONS.md` when they merge), Tested (and what was not), Open. One new file per
  piece of work, so briefs never conflict; write only your own.
- **A "Settled: ask Fen before reopening" list** at the top of `DECISIONS.md`: the decisions most likely to be
  second-guessed, taken from the handoff.
- **`CONTRIBUTING.md`**: forks, branches and pull requests; a tenth rule, no private information in the repository.
- **`.github/`**: a pull request template (summary, brief, tests, documents, a checklist); issue templates (a bug,
  an idea); `CODEOWNERS` with Fen on everything (it held placeholder names).
- **CI**: the test jobs removed (every run had been refused for weeks on the account's spending limit); the
  workflow kept only for its job that builds a bundled program, renamed for what it does.
- `README.md` (top): points to `docs/README.md` and `AGENTS.md`. Fen's work email taken out of the old handoff.

**3. GitHub** (done through the API, after Fen said "proceed with all"):

- **Labels**: `bug` (something wrong), `watch` (a known limit or risk), `future` (nice to have, deferred),
  `needs Fen` (a decision for him); GitHub's unused defaults deleted.
- **The backlog as 16 issues, grouped by subject** (not one per item: there were about 180, which would bury the
  real problems), each a checklist pointing to its detail in the architecture doc, with a note that some items may
  be partly done. The architecture doc's flags and deferred sections now say they are tracked as issues.
- **An old issue checked against the code**: it had been fixed and tested weeks before and never closed; reported
  to Fen to close.
- **The old working branch deleted** once confirmed fully in `main`.

**4. The licence** (Fen: "open source with attribution"):

- Decided by what Ridge plugs into: **QGIS and Blender are GPL, so their plugins must be GPL-3.0-or-later**. The core,
  which has no QGIS or Blender in it, could have been LGPL (as IfcOpenShell is: usable inside closed products);
  Fen chose **GPL-3.0-or-later for everything** ("people cant put in a commercial tool"): anything built on Ridge
  must be published under the GPL with its source, so it can't go inside a closed product, while firms can still
  use Ridge for paid design work. A "non-commercial" licence was ruled out: it would stop other firms' paid work,
  isn't open source, and the plugins must be GPL anyway.
- Files: `LICENSE` (GPL-3.0, at the top: GitHub shows it) and `NOTICE` (copyright, the attribution asked of whoever
  passes it on, every bundled or required library and its licence, and data under its own terms). The build copies
  `LICENSE` and `NOTICE` into each plugin's zip and `LICENSE` into the core's bundled copy.
- **Found while checking what the repository carries**: carbon figures from a dataset licensed **non-commercial**
  are built into the code. They can't be published under an open-source licence: cleared with their owner or moved
  out first (an issue, `needs Fen`). Also: licensed 3D models kept out; a bundled GPL program carries its licence
  and source link; the git history holds client project names and an old email, to be checked before the
  repository is made public.
- Suggested for contributors: a Developer Certificate of Origin (signed-off commits).

## Decisions

- Briefs are one file per piece of work, and the shared logs (`DECISIONS.md`, `CHANGELOG.md`, `STATUS.md`) are
  written only by the maintainers when they merge: contributors never edit the same file at once, so pull requests
  don't conflict, and Fen stays the one who decides what is settled.
- Only the maintainers bump the version and build.
- Old briefs keep their content as written; the architecture doc is how the project works now.
- The decision log and changelog newest first.
- Tool-neutral `AGENTS.md`, imported by `CLAUDE.md`.
- Turned down: one issue per backlog item (too many); keeping `docs/history/` (git has it); a CI that can't run.

## Tested

- `tools/check_docs.py` passes, and runs with the core suite; the lint is clean; the docs' links were checked by
  grep for every moved path.
- The licence files land in both plugin zips (a build in a copy of the repository).
- Not done: a full test run (only docs, comments and the build script changed); the architecture doc's brevity
  pass (next).

## Open

- **For Fen, on GitHub** (settings an agent can't change):
  - move the repository into an RDG organisation, so colleagues get Read access and fork (on a personal account
    every collaborator can push to `main`, and the free plan can't lock it);
  - Settings › General: a description and topics; "Automatically delete head branches"; merge buttons (squash for
    contributors, merge commits for builds; rebase off);
  - publishing: the non-commercial data first (issue #55), then the history check, then make it public, which also
    brings free branch protection and test runs.
- The rest of the licence work: the contributor sign-off (DCO) in `CONTRIBUTING.md`, the licence in `README.md`.
- The architecture doc's brevity pass.
- Pull request #47: ask its author for a brief (once this is merged).

## For another instance doing the same (Ridge Points first)

Do it in this order, and **discuss before changing anything**: Fen wants the plan first.

1. **Inventory**: every document (lines, last change, current or stale); GitHub's branches, releases, labels, open
   issues and pull requests, settings (`gh api repos/<owner>/<repo>`; branch protection needs a paid plan on a
   private repository); the licences of everything the project carries (read each dependency's metadata; grep for
   "non-commercial" and for datasets built into the code).
2. **Propose**: the structure below, your pushback, your questions. Wait for his answers.
3. **Moves first** (a commit of its own), **then new writing** (another), on a branch, not `main`. Fen merges.
4. **The structure that worked**: `docs/README.md` (road map), `AGENTS.md` (rules, contract, map of the code),
   `CLAUDE.md` (imports `AGENTS.md`), `docs/MAINTAINING.md`, `docs/ARCHITECTURE.md` (how it works now),
   `docs/DECISIONS.md` (Settled list, then every decision newest first), `docs/CHANGELOG.md`, `docs/STATUS.md` (one
   page), `docs/DEVELOPMENT.md`, `docs/briefs/` (README, template, one file per piece of work), `CONTRIBUTING.md`,
   `LICENSE`, `NOTICE`, `.github/` templates, `CODEOWNERS`, a docs check run by the tests.
5. **Pitfalls met here**: references to moved files hide in code comments and test docstrings; a long path in a
   comment breaks the lint; `str.replace` on a document replaces every match (check counts); sed patterns with `.`
   can wipe a line (check after); the GitHub API refuses releases from a cloud session (Fen publishes them);
   creating labels and issues works.
6. **Ridge Points specifically**: keep **the contract between Ridge Points and Ridge** (its GeoPackage's
   versions) as a document both repositories point to, since a change there breaks the other side; work out its
   licence from what it plugs into and carries (a QGIS plugin must be GPL; PDAL is BSD; check each model or dataset
   it bundles); and give it the same build cycle, labels and brief contract, so both projects work the same way.
7. **Privacy throughout**: no emails, client names or computer paths in what you write; Fen's files never
   committed.
