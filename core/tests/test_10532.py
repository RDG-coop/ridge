"""0.105.32: an Area or Alignment worked on in an iteration keeps what it is (Fen 261223: "when I work on alignments
and areas in a new iterations, all their settings (like for example their 'heights' settings) seem to reset to
default")."""

import numpy as np
from test_hardscape import flat  # noqa: F401 (the fixture)


def _same(a, b) -> bool:
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return bool(np.allclose(np.asarray(a, float), np.asarray(b, float), equal_nan=True))
    return a == b


def test_an_iterations_copy_of_an_area_or_alignment_keeps_every_setting(flat):  # noqa: F811
    from test_grading import _session

    from ridge_core import grading, states
    from ridge_core.pset_cache import cached_pset

    p = flat
    s = _session(p)
    area = grading.add_area(p, np.array([[0, 0], [40, 0], [40, 30], [0, 30]], float), 0.0, name="Area", sid=s.sid)
    lin = grading.add_linear(p, np.array([[60, 0, 0], [120, 0, 0], [150, 30, 0]], float), name="Drive", sid=s.sid)
    for el, key in ((area, "areas"), (lin, "linears")):
        view = s.operation_options(el.GlobalId)
        print(key, [(f.key, v) for f, v in view.fields])
    s.set_operation_option(area.GlobalId, "ZMode", "project")
    s.set_operation_option(area.GlobalId, "Offset", 1.5)
    s.set_operation_option(lin.GlobalId, "ZMode", "project")
    s.set_operation_option(lin.GlobalId, "Offset", 0.75)
    s.core_refresh(recovery=False)
    it = states.create_state(p, "Iteration 1", parent=states.BASE)
    s.set_state(it)
    for el in (area, lin):
        was = grading.params(el)
        was_all = {n: dict(cached_pset(el, n) or {}) for n in ("Ridge_Operation", grading.PSETS[grading.kind_of(el)])}
        pts = was["points"].copy()
        pts[:, 0] += 12.0
        copy = grading.edit(p, el, it, coords=pts)
        now = grading.params(copy)
        diff = {k: (was[k], now.get(k)) for k in was if k != "points" and not _same(was[k], now.get(k))}
        print(el.Name, "settings that differ in the copy:", diff)
        for n, vals in was_all.items():
            got = cached_pset(copy, n) or {}
            lost = {k: v for k, v in vals.items() if k not in got and v not in (None, "")}
            print("   ", n, "not on the copy:", {k: str(v)[:40] for k, v in lost.items()})
        assert copy.GlobalId != el.GlobalId and not diff
        view = s.operation_options(copy.GlobalId)
        shown = {f.key: v for f, v in view.fields}
        assert shown.get("ZMode") == "project" and float(shown.get("Offset")) in (1.5, 0.75)
