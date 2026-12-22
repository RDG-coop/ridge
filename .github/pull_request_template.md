## What this does

<!-- In plain words: what changes for the person using Ridge, and why. -->

## Brief

<!-- Required: docs/briefs/YYYY-MM-DD-<github-user>-<topic>.md (AGENTS.md, "The contract"). -->

## Tested

<!-- The tests added; the suites run (core, qgis, blender) and their results; what was NOT tested. -->

## Documents

<!-- docs/ARCHITECTURE.md parts changed; AGENTS.md map rows added or changed. Leave DECISIONS, CHANGELOG, STATUS
     and the version to the maintainers. -->

## Checklist

- [ ] A brief in `docs/briefs/`
- [ ] Every commit signed off (`git commit -s`): the change is under Ridge's licence, GPL-3.0-or-later
- [ ] A test for the change (a bug: a test that fails before the fix)
- [ ] `ruff check` and `ruff format --check` clean
- [ ] No private information, here or in what is attached: no email addresses, client data, client or site names
      or locations, or file paths from anyone's computer; no screenshot of a client's site
      (`python tools/check_private.py` passes). This repository is public.
- [ ] Nothing against a settled decision (`docs/DECISIONS.md`, "Settled"), or it is explained in the brief
