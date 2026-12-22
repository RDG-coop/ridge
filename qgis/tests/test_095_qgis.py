"""0.95.0 (Fen 261218) in QGIS: Geo › Water's list of ponds, Work out the water from its options, and the water drawn
as two layers (its surfaces with their level, where it flows)."""

import numpy as np
import shapely
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_water_list_and_its_layers(session, monkeypatch):  # noqa: F811
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert d.sections["water"].title() == panel.section("water").title and "ponds" in d.lists
    poly = shapely.Point(0.0, 0.0).buffer(40.0)
    ident = s.kept_add("ponds", "pond_draw", poly, "Basin")
    prov = d.lists["ponds"].provider
    assert [it.name for it in prov.items()] == ["Basin"]  # (0.97.0: the whole site is Water from's other choice)
    prov.action(ident, "water_work_out")  # (the made-up site may have no low spot there: said, never an error)
    assert s.water.water_result() is not None
    from ridge_qgis.ridge_core import water

    low = shapely.Point(90, 10).buffer(5)
    bv, bt = water.surface_mesh(poly, 5.0)
    lv, lt = water.surface_mesh(low, 1.0)
    cv = np.array([[0.0, -1, 5], [0, 1, 5], [50, 1, 3], [0.0, -1, 5], [50, 1, 3], [50, -1, 3]])
    ct = np.arange(6, dtype=np.int32).reshape(2, 3)  # (0.97.0: the water in its channel)
    fake = {"surfaces": [("Basin", bv, bt, poly, 5.0), ("Low spot", lv, lt, low, 1.0)],
            "channels": [(cv, ct, water.mesh_outline(cv, ct), 2.0)],
            "flows": [np.array([[0.0, 0, 5], [50, 0, 3], [90, 10, 1]])]}  # fmt: skip
    monkeypatch.setattr(s.water, "water_drawing", lambda: fake)
    assert s.load_water() == {"water", "water_flow"}
    w, f = s.layer("water"), s.layer("water_flow")
    assert w.featureCount() == 3 and f.featureCount() == 1 and w.readOnly()
    levels = sorted(feat["level"] for feat in w.getFeatures())
    oz = s.project.origin[2]
    assert levels == [round(1.0 + oz, 3), round(5.0 + oz, 3), round(5.0 + oz, 3)]
    assert any(feat["name"].startswith("Channel") for feat in w.getFeatures())


def test_snow_in_qgis(session):  # noqa: F811
    """Bio › Seasons › Snow: Show snow on, a January day: the snow's depth as a map; summer: none."""
    from ridge_qgis.ridge_core import plantlife, snow

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert d.sections["seasons"].title() == "Seasons"
    assert [it.name for it in d.lists["seasons"].provider.items()] == ["Snow", "The ground through the year"]
    d.lists["seasons"].provider.set_option("snow", "On", True)
    s.timeline.set_season_date(1, 20)
    assert s.load_snow() == {"snow"} and s.layer("snow").isValid()
    st = s.layer("snow").dataProvider().bandStatistics(1)
    assert st.maximumValue > 0
    s.timeline.season_day = plantlife.day_of_year("0720")
    assert s.load_snow() == set() and s.layer("snow") is None
    assert snow.settings(s.project)["On"]


def test_textures_in_qgis(session, monkeypatch):  # noqa: F811
    """Lib › Textures: Ridge's catalogue; Download from a row (a stand-in here: nothing is fetched)."""
    from ridge_qgis.ridge_core import textures

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert d.sections["textures"].title() == "Textures"
    prov = d.lists["textures"].provider
    assert [it.id for it in prov.items()] == [e.key for e in textures.CATALOGUE]
    got = []
    monkeypatch.setattr(textures, "fetch", lambda key, *a, **k: got.append(key))
    prov.action("lawn", "texture_fetch")
    assert got == ["lawn"]
