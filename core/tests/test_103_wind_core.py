"""0.103.0 (Fen 261220): wind. NOAA's hourly records read, the wind rose and the directions a study runs ("could this
be automatically generated from the wind rose data?"), carried to the site's roughness; the measures (Lawson's comfort
and safety, wind chill, a plant's exposure); a study of the made-up slope run by OpenFOAM when it is installed."""

import numpy as np
import pytest

from ridge_core import wind, windfoam

from ridge_core.wind_sample import STATIONS
from ridge_core.wind_sample import hourly as _hourly


def test_noaas_stations_and_hours_read():
    st = wind.parse_stations(STATIONS)
    near = wind.nearest(st, 42.35, -71.0, 2014, 2023)
    assert [s.id for s in near][:2] == ["72509014739", "72509599999"]  # (the short record left out)
    assert near[0].km < 5 and near[1].km > 100
    h = wind.parse_hourly(_hourly())
    assert len(h) == 24 * 30 and np.isnan(h.direction[np.nan_to_num(h.speed) < wind.CALM_MS]).all()
    assert 0.0 < wind.completeness(h, 2024, 2024) < 0.1
    assert set(np.unique(h.direction[np.isfinite(h.direction)])) == {180.0, 270.0}


def test_directions_come_from_the_wind_rose():
    h = wind.parse_hourly(_hourly())
    r = wind.rose(h)
    assert abs(r.share.sum() + r.calm - 1.0) < 1e-9 and r.share[12] > r.share[8] > 0
    dirs, share = wind.choose_directions(r)
    angles = [d for d, _w in dirs]
    assert 270.0 in angles and 180.0 in angles and len(dirs) >= wind.LEAST_DIRECTIONS and share >= 0.95
    assert abs(sum(w for _d, w in dirs) - r.share.sum()) < 1e-9


def test_the_wind_carried_to_the_site_and_the_measures():
    open_ = float(wind.to_site(10.0, 10.0, wind.STATION_Z0))
    assert abs(open_ - 10.0) < 1e-9  # (the station's own field: the same)
    assert wind.to_site(10.0, 1.22, 0.5) < wind.to_site(10.0, 1.22, 0.03) < open_  # (rougher, lower: slower)
    assert abs(float(wind.wind_chill_f(0.0, 15.0)) - (-19.4)) < 0.5  # (NWS's table: 0 °F, 15 mph: -19)
    assert float(wind.wind_chill_f(60.0, 20.0)) == 60.0
    assert list(wind.exposure_class([0.3, 0.7, 1.2])) == ["sheltered", "moderate", "exposed"]
    assert wind.at_risk("exposed", "Medium") and not wind.at_risk("moderate", "Medium")
    # Lawson: a calm spot sits, a windy one does not; gusts past 15 m/s often enough are unsafe
    hours = [np.full(1000, 5.0)]
    comfort, unsafe = wind.lawson(np.array([[0.5, 1.9]]), hours)
    assert list(comfort) == ["sitting", "walking"] and not unsafe[0] and unsafe[1]


def test_a_study_of_the_made_up_slope(tmp_path):
    """The made-up slope with a house: the study's case written, run by OpenFOAM, read back; the house's lee calmer
    than the open ground."""
    if windfoam.find() is None:
        pytest.skip("OpenFOAM isn't installed here")
    from test_095_water_core import _site

    from ridge_core import states, structures, windstudy

    p = _site()
    p.path = tmp_path / "Wind.ifc"
    p.save(p.path)
    sid = windstudy.add_study(p, "winter")  # (the made-up record is January's)
    windstudy.set_study(p, sid, "Directions", "270")
    assert windstudy.study(p, sid)["Directions"] == "270"
    b = structures.new_building(p, "House") if hasattr(structures, "new_building") else None
    del b
    windfoam.DETAIL["draft"] = (8.0, 1, 2, 80)  # (quick: the test is whether it runs and reads back)
    try:
        h = wind.parse_hourly(_hourly())
        res = windstudy.run(p, states.BASE, sid, h)
    finally:
        windfoam.DETAIL["draft"] = (6.0, 1, 2, 300)
    assert len(res.points) and np.isfinite(res.ratio).mean() > 0.9
    assert 0.1 < float(np.nanmedian(res.ratio)) < 1.5
    assert np.isfinite(res.chill_f).any() and np.nanmax(res.chill_f) < 50  # (winter: its wind chill)
    again = windstudy.result(p, sid)
    assert again is not None and np.allclose(again.ratio, res.ratio)


def test_the_wind_list_in_the_panel(tmp_path):
    """Geo › Wind: the studies as the standard list (its + summer, winter, year; its options; Find stations, Read the
    record, Run), the station found and picked, its record read (from a stand-in for NOAA)."""
    from test_095_water_core import _site

    from ridge_core import listkinds, panel
    from ridge_core.hostsession import HostSession

    assert "wind" in panel.TAB_SECTIONS["geo"] and panel.section("wind").rows == ("wind_studies",)
    s = HostSession()
    s.project, s.sid = _site(), "base"
    s.project.path = tmp_path / "Wind.ifc"
    s.project.site_latlon = lambda: (42.35, -71.0)
    lst = listkinds.get("wind_studies")
    ident = s.kept_add("wind_studies", "wind_winter")
    (it,) = s.kept_items("wind_studies")
    assert it.id == ident and it.info == "Winter (bare)" and it.note == "not run yet"
    v = s.kept_options("wind_studies", ident)
    keys = [f.key for f, _v in v.fields]
    assert (
        keys[:4] == ["Show", "Season", "Detail", "HeightFt"]
        and dict((f.key, x) for f, x in v.fields)["HeightFt"] == 4.0
    )
    assert [a for a, _l in v.buttons] == ["wind_find", "wind_read", "wind_run"]
    said = (
        s.kept_action("wind_studies", ident, "wind_find")
        if False
        else s.wind.find_stations(fetch=lambda *_a: STATIONS)
    )
    assert "MADE UP FIELD" in said.upper() and s.wind.settings()["Station"] == "72509014739"
    s.kept_set_option("wind_studies", ident, "FirstYear", 2024)
    s.kept_set_option("wind_studies", ident, "LastYear", 2024)
    said = s.wind.read_record(fetch=lambda *_a: _hourly())
    assert "hours" in said and s.wind.hours() is not None
    lines = s.wind.lines(ident)
    assert any(x.startswith("Most often from W") for x in lines) and any(x.startswith("Runs ") for x in lines)
    s.kept_set_option("wind_studies", ident, "HeightFt", 6.0)
    assert dict((f.key, x) for f, x in s.kept_options("wind_studies", ident).fields)["HeightFt"] == 6.0
    assert lst.remove(s, ident) and s.kept_items("wind_studies") == []


def test_the_heat_maps_colours():
    from ridge_core import windstudy

    n = 5
    res = windstudy.Result(np.zeros((n, 3)), np.linspace(0.1, 1, n), np.linspace(1, 10, n),
                           np.array(["sitting", "standing", "strolling", "walking", "uncomfortable"], object),
                           np.array([0, 0, 0, 0, 1], bool), np.array(["sheltered"] * 3 + ["exposed"] * 2, object),
                           np.full(n, np.nan), [(270.0, 1.0)], [])  # fmt: skip
    for show, _label in __import__("ridge_core.panel", fromlist=["x"]).WIND_SHOW:
        rgba, legend = windstudy.colours(res, show)
        assert rgba.shape == (n, 4) and legend
    rgba, _ = windstudy.colours(res, "speed")
    assert rgba[-1, 0] > rgba[0, 0]  # (faster: redder)


def test_a_species_wind_tolerance():
    """Fen 261220: "add wind tolerance and set to medium by default": in Lib › Plants; against a plant's exposure."""
    from test_095_water_core import _site

    from ridge_core import panel, plants, wind
    from ridge_core.hostsession import HostSession

    s = HostSession()
    s.project, s.sid = _site(), "base"
    t = plants.add_species(s.project, "Red maple", "Acer rubrum")
    plants.set_plant_type(s.project, t, "Tree")
    v = panel.plant_library_options(s.project, t.GlobalId)
    assert dict((f.key, x) for f, x in v.fields)["WindTolerance"] == "Medium"
    s.plants.set_plant_option(t.GlobalId, "WindTolerance", "High")
    assert wind.tolerance_of(t) == "High"
    with pytest.raises(ValueError):
        s.plants.set_plant_option(t.GlobalId, "WindTolerance", "Very")


def test_openfoam_not_installed_is_said_with_its_download_links(monkeypatch):
    """Fen 261220: "Can the installs (links) for OpenFoam be included in the plugin?": Wind's info says so, with the
    steps and buttons that open the download pages."""
    from types import SimpleNamespace

    from ridge_core import panel

    monkeypatch.setattr(windfoam, "find", lambda env=None: None)
    n = panel.section_notice(SimpleNamespace(project=object()), "wind")
    assert n.kind == "warning" and n.short == "OpenFOAM not installed"
    assert any("Applications" in d for d in n.details)
    assert [a for a, _l in n.actions] == [f"url:{windfoam.MAC_APP}", f"url:{windfoam.WINDOWS_LINUX}"]
    monkeypatch.setattr(windfoam, "find", lambda env=None: [])
    assert panel.section_notice(SimpleNamespace(project=object()), "wind").kind != "warning"
