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


def test_edges_go_to_the_triangulation_library_as_c_unsigned_int():
    """A colleague's Windows PC, opening a project (Blender 5.2): "RuntimeError: Incompatible format: expected a
    CDT::VertInd array!" (background.py). The edges were given as numpy's uint32, which on Windows is `unsigned
    long` by name (the same size); the library checks the name. They go as `np.uintc`, `unsigned int` everywhere,
    through one function, and no call hands the library edges any other way. (Not run on Windows: the type's name
    is what is held here.)"""
    import re
    from pathlib import Path

    import ridge_core
    from ridge_core import background, util

    e = util.cdt_edges([(0, 1), (1, 2), (2, 0)])
    assert e.dtype == np.uintc and e.dtype.char == "I" and e.shape == (3, 2) and e.flags["C_CONTIGUOUS"]
    assert util.cdt_edges(np.zeros((0, 2), np.int64)).shape == (0, 2)
    assert util.cdt_edges(np.array([[3, 4]], np.uint32)).dtype.char == "I"
    for f in sorted(Path(ridge_core.__file__).parent.rglob("*.py")):
        for call in re.findall(r"insert_edges\(([^\n]*)", f.read_text(encoding="utf-8")):
            assert call.startswith("cdt_edges("), (f.name, call)
    # and it still triangulates: a square with a square hole
    import shapely

    ring = shapely.box(0, 0, 10, 10).difference(shapely.box(4, 4, 6, 6))
    xy, tris = background._triangulate(ring)
    u, v = xy[tris[:, 1]] - xy[tris[:, 0]], xy[tris[:, 2]] - xy[tris[:, 0]]
    area = float(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / 2)
    assert len(tris) >= 8 and area == 96.0


def test_the_libredwg_notice_offers_the_windows_address_too(flat, monkeypatch):  # noqa: F811
    """ "Theres only a button to copy the mac install command. Can you add a second button to copy the windows
    URL?": General's notice, when LibreDWG is not found, has both."""
    from test_grading import _session

    from ridge_core import landfx_dwg, panel

    monkeypatch.setattr(landfx_dwg, "dwgread_path", lambda: None)
    s = _session(flat)
    n = panel.section_notice(s, "general")
    assert (f"copy:{landfx_dwg.INSTALL_MAC}", "Copy the Mac install command") in n.actions
    assert ("copy:https://github.com/LibreDWG/libredwg/releases", "Copy the Windows download address") in n.actions
