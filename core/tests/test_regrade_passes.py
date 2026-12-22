"""The passes after a phase's operations as registered kinds (0.105.9, the outside review of 0.102.0's R7): paving
holds its ground, the hardscape's edges, the finish; each with its own key, run in order, its report kept."""

import pytest
from test_085_core import _graded
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import regrade, states
from ridge_core.refresh import refresh


def test_the_passes_are_registered_in_the_order_they_always_ran():
    assert [p.key for p in regrade.PASSES] == ["paving_holds", "hardscape_edges", "finish"]
    with pytest.raises(ValueError, match="registered already"):
        regrade.register_pass(regrade.Finish())


def test_a_new_pass_runs_after_the_others_and_its_report_is_kept(proj, monkeypatch):  # noqa: F811
    seen = []

    class Count(regrade.Pass):
        key = "count"

        def apply(self, run):
            seen.append(sorted(run.keys()))
            return len(seen[-1])

        def signature(self, project, sid):
            return ["count", 1]

    monkeypatch.setattr(regrade, "PASSES", list(regrade.PASSES))
    p = proj
    _graded(p)
    before = regrade._inputs_signature(p, states.BASE, "x")
    regrade.register_pass(Count())
    assert regrade._inputs_signature(p, states.BASE, "x") != before  # (what a pass reads is in the fingerprint)
    refresh(p)
    assert seen and regrade.last_pass(p, states.BASE, "count") == len(seen[-1])
    assert regrade.last_pass(p, states.BASE, "finish") is None  # (Graded ground "operations": the finish not run)


def test_a_file_graded_before_keeps_its_fingerprint(proj):  # noqa: F811
    """No paving holds its ground: the fingerprint is the operations' alone, as before 0.105.9 (no regrade on open)."""
    from ridge_core.util import fingerprint

    p = proj
    _graded(p)
    sig = regrade._inputs_signature(p, states.BASE, "x")
    parts = [regrade.GRADING_VERSION, "x", regrade._operations_signature(p, states.BASE), None,
             sorted(e.GlobalId for e in regrade._own_new_tiles(p, states.BASE).values())]  # fmt: skip
    assert sig == fingerprint(*parts)
