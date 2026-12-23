"""Cross-sections in the office library (0.43, Fen 261209: the office library standard for every Lib item)."""

import json

import pytest
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import panel, plantlibrary, profiles, states, xsectionlib, xsections


def _session(proj):  # noqa: F811
    from ridge_core.hostsession import HostSession

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = proj, states.BASE
    return s


def test_a_cross_section_saved_to_and_brought_from_the_office(proj, tmp_path, monkeypatch):  # noqa: F811
    s = _session(proj)
    p = proj
    with pytest.raises(xsectionlib.XsectionLibError, match="No office library"):
        monkeypatch.delenv(plantlibrary.ENV, raising=False)
        monkeypatch.setattr(plantlibrary, "folder_setting", lambda: "")
        s.xsections.xsection_action("Walled", "xsection_push")
    monkeypatch.undo()
    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    r = xsections.default(p)
    r.base_width = 8.0
    profiles.save(p, xsections.profile_of(p, "Path 8", r))
    lib = s.xsections.xsection_library()
    assert lib is not None and xsectionlib.status(p, "Path 8", lib) == xsectionlib.LOCAL
    v = s.xsections.xsection_options("Path 8")
    assert "Only in this project" in v.lines and [a for a, _l in v.buttons] == ["xsection_push"]
    assert "added in the office library" in s.xsections.xsection_action("Path 8", "xsection_push")
    data = json.loads((tmp_path / "Office" / xsectionlib.FILE).read_text(encoding="utf-8"))
    assert data["Path 8"]["unit"] == p.length_unit.name and json.loads(data["Path 8"]["recipe"])["base_width"] == 8.0
    lib = s.xsections.xsection_library()
    assert xsectionlib.status(p, "Path 8", lib) == xsectionlib.OFFICE
    # changed here: marked, and both buttons
    r.base_width = 9.0
    profiles.save(p, xsections.profile_of(p, "Path 8", r))
    assert xsectionlib.status(p, "Path 8", lib) == xsectionlib.CHANGED
    it = next(x for x in s.xsections.xsection_items() if x.id == "Path 8")
    assert it.suffix == " •" and xsectionlib.CHANGED in it.note_tip
    assert [a for a, _l in s.xsections.xsection_options("Path 8").buttons] == ["xsection_push", "xsection_pull"]
    # the office's brought back over it
    assert "brought in" in s.xsections.xsection_action("Path 8", "xsection_pull")
    assert xsections.recipe(p, profiles.get(p, "Path 8")).base_width == 8.0
    assert xsectionlib.status(p, "Path 8", s.xsections.xsection_library()) == xsectionlib.OFFICE
    # a colleague saved a newer one: Office has newer
    lib = s.xsections.xsection_library()
    lib.rows["Path 8"]["recipe"] = json.dumps(dict(json.loads(lib.rows["Path 8"]["recipe"]), base_width=10.0))
    lib.rows["Path 8"]["updated"] = "99990101000000"
    lib.write()
    assert xsectionlib.status(p, "Path 8", s.xsections.xsection_library()) == xsectionlib.NEWER
    assert xsectionlib.newer(p, s.xsections.xsection_library()) == ["Path 8"]
    # one only the office has: a row to bring in
    lib.rows["Trail 4"] = dict(lib.rows["Path 8"], updated="20261209000000")
    lib.write()
    row = next(x for x in s.xsections.xsection_items() if x.name == "Trail 4")
    assert row.id == panel.OFFICE_ROW + "Trail 4" and row.actions[0][0] == "xsection_pull"
    assert [a for a, _l in s.xsections.xsection_options(row.id).buttons] == ["xsection_pull"]
    s.xsections.xsection_action(row.id, "xsection_pull")
    assert profiles.get(p, "Trail 4") is not None
    # in another unit: refused, with why
    lib.rows["Metric"] = dict(lib.rows["Path 8"], unit="metre")
    lib.write()
    if p.length_unit.name != "metre":
        with pytest.raises(xsectionlib.XsectionLibError, match="metres"):
            s.xsections.xsection_action(panel.OFFICE_ROW + "Metric", "xsection_pull")
