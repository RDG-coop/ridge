"""0.105.52 (Fen 261224): trees from Ridge Points are the first phase's; what is carried into a later phase can be
taken out there without leaving its own."""

from test_fromscan import E0, H0, N0, site  # noqa: F401 (the fixture)

from ridge_core import edits, fromscan, phases, plants, states


def test_trees_from_ridge_points_are_in_the_existing_phase(site, tmp_path):  # noqa: F811
    """Fen 261224: "whenever buildings and trees are brought in from Ridge Points, they should be placed in the
    Existing phase, unless otherwise noted." Its trees had the status Existing but were put in the phase of the
    state "base" (Proposed, in a project of two phases): they were not there when the Existing phase was shown.
    They are the first phase's, and carry into the later ones; its buildings stand from the first phase already.
    One deleted in an iteration of a later phase is gone there only; in that phase's Base it is Removed from that
    phase on; either way it stands in the Existing phase."""
    from ridge_core.fromscan_sample import sample

    p = site
    if len(phases.phases(p)) < 2:
        phases.add_phase(p, "Proposed")
    first, last = (phases.phases(p)[0]["id"], phases.phases(p)[-1]["id"])
    existing, proposed = phases.base_of(p, first), phases.base_of(p, last)
    it = states.create_state(p, "Iteration 1", parent=proposed)
    run = fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5))
    assert fromscan.bring_in_trees(p, run).added == 3
    fromscan.bring_in_buildings(p, run)
    trees = fromscan.scanned(p, "tree")
    assert all(phases.phase_of(p, e) == first for e in trees)
    for sid in (existing, proposed, it):  # (it failed here: none in the Existing phase's Base)
        assert all(states.visible(p, e, sid) for e in trees), sid
    assert set(plants.statuses(p, trees, first).values()) == {"Existing"}
    assert set(plants.statuses(p, trees, last).values()) == {"Existing"}
    (b,) = fromscan.scanned(p, "building")
    assert fromscan.built_in(p, b) == "" and fromscan.standing(p, b, first) and fromscan.standing(p, b, last)
    # deleted in an iteration of Proposed: gone there, and nowhere else (it stayed: an iteration's "not here" was
    # not read for what is carried from an earlier phase)
    a, c, _d = trees
    edits.delete(p, a, it)
    assert not states.visible(p, a, it) and states.visible(p, a, proposed) and states.visible(p, a, existing)
    # deleted in Proposed's Base: Removed from Proposed on; in the Existing phase it stands as it did
    edits.delete(p, c, proposed)
    assert c.GlobalId in [e.GlobalId for e in plants.plants(p)]  # (not taken out of the project)
    assert plants.status_in(p, c, last) == "Remove" and plants.status_in(p, c, first) == "Existing"
    assert not plants.drawn(plants.status_in(p, c, last)) and states.visible(p, c, existing)
    # a file brought in before 0.105.52 (its trees in the Proposed phase), brought in again: put in the first
    q_trees = [e for e in fromscan.scanned(p, "tree") if e.GlobalId not in (a.GlobalId, c.GlobalId)]
    for e in q_trees:
        phases.assign(p, e, last)
    assert not states.visible(p, q_trees[0], existing)
    got = fromscan.bring_in_trees(p, run)
    assert all(phases.phase_of(p, e) == first for e in q_trees) and states.visible(p, q_trees[0], existing)
    assert any("first phase" in n or "Existing" in n for n in got.said()), got.said()
