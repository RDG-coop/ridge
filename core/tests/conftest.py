import numpy as np
import pytest

EPSG = 2249  # NAD83 / Massachusetts Mainland (ftUS)
ORIGIN = (390000.0, 2950000.0, 300.0)  # local origin near the synthetic site


@pytest.fixture
def synthetic_dem():
    """A 200 x 150 cell DEM at 2 ft spacing: a gentle hill with a swale.
    Includes a nodata corner to exercise masking."""
    rows, cols, cell = 150, 200, 2.0
    x0, y0 = ORIGIN[0] - cols * cell / 2, ORIGIN[1] + rows * cell / 2
    jj, ii = np.meshgrid(np.arange(cols), np.arange(rows))
    x = (jj - cols / 2) * cell
    y = (rows / 2 - ii) * cell
    z = 300 + 12 * np.exp(-(x**2 + y**2) / 8000) - 3 * np.exp(-((y + 60) ** 2) / 300) + 0.02 * x
    z[:10, :10] = -9999.0
    return z, (x0, cell, 0.0, y0, 0.0, -cell), -9999.0


@pytest.fixture(autouse=True)
def every_ridge_property_is_declared(monkeypatch):
    """The Ridge Profile (ridge_core.profile) must list every Ridge_* property the code writes:
    writing one that isn't declared fails the test that did it, naming the property."""
    from ridge_core import profile
    from ridge_core.project import RidgeProject

    original = RidgeProject.set_pset

    def checked(self, product, name, props):
        declared = profile.BY_NAME.get(name)
        if name.startswith("Ridge_") and not name.startswith("Ridge_Test"):
            assert declared is not None, f"{name} is not declared in ridge_core.profile"
            if not declared.open:
                written = {k for k, v in props.items() if v is not None}  # None removes a property
                unknown = sorted(written - {p.name for p in declared.props})
                assert not unknown, f"{name}: {unknown} not declared in ridge_core.profile"
        return original(self, product, name, props)

    monkeypatch.setattr(RidgeProject, "set_pset", checked)
    monkeypatch.setattr(RidgeProject, "_set_pset", checked)
