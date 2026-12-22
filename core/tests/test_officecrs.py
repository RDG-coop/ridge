"""The office coordinate system (0.43, Fen 261209): the project in its DEM's system, CAD in and out in the office's,
exact ("Even though its just an inch, I want this perfect not an inch off"), in Blender too (which can't convert)."""

import builtins

import numpy as np
import pytest
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import officecrs


def test_the_office_system_and_its_fit_kept_with_the_project(proj, monkeypatch):  # noqa: F811
    from pyproj import Transformer

    p = proj
    assert officecrs.code(p) is None and "project's own" in officecrs.said(p)
    xy = np.array([[p.origin[0] + 50.0, p.origin[1] - 30.0], [p.origin[0] - 120.0, p.origin[1] + 80.0]])
    assert officecrs.to_office(p, xy)[1] == "same"
    other = 26986 if int(p.epsg) != 26986 else 2249  # (Massachusetts Mainland in metres: another system altogether)
    officecrs.set_code(p, f"EPSG:{other}")
    assert officecrs.code(p) == other
    fit = officecrs.fit(p)
    assert fit["epsg"] == other and fit["error"] < 0.003  # (within a hundredth of a foot across the site)
    want = np.column_stack(Transformer.from_crs(int(p.epsg), other, always_xy=True).transform(xy[:, 0], xy[:, 1]))
    got, how = officecrs.to_office(p, xy)
    assert how == "converted" and got == pytest.approx(want, abs=1e-6)
    back, _how = officecrs.from_office(p, got)
    assert back == pytest.approx(xy, abs=1e-4)
    assert f"EPSG:{other}" in officecrs.said(p) and "within" in officecrs.said(p)
    # where there is no pyproj (Blender): the fit kept with the project is used, and is as good
    real = builtins.__import__

    def no_pyproj(name, *a, **k):
        if name == "pyproj" or name.startswith("pyproj."):
            raise ImportError("No module named 'pyproj'")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pyproj)
    got, how = officecrs.to_office(p, xy)
    assert how == "fit" and got == pytest.approx(want, abs=0.003)
    back, how = officecrs.from_office(p, want)
    assert how == "fit" and back == pytest.approx(xy, abs=0.01)
    # another system chosen where it can't be worked out: said, not guessed with the old fit
    officecrs.set_code(p, "6492" if int(p.epsg) != 6492 else "3586")
    assert officecrs.fit(p) is None and "save the project once in QGIS" in officecrs.said(p)
    with pytest.raises(officecrs.OfficeCrsError, match="needs QGIS"):
        officecrs.to_office(p, xy)
    monkeypatch.setattr(builtins, "__import__", real)
    officecrs.set_code(p, "")
    assert officecrs.code(p) is None and officecrs.fit(p) is None
    with pytest.raises(ValueError):
        officecrs.set_code(p, "Mass State Plane")
