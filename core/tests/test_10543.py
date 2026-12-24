"""0.105.43 (Fen 261223): a solar clearing measured by the sun's energy (solar access), under a clear sky or the
site's weather; hours of sun stays the default and is untouched."""

import json
import math

import numpy as np
import pytest
import shapely
from test_093_core import _site
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, panel, phases, solarclearing, states, sunenergy


def test_the_beam_is_strongest_at_noon_and_on_a_surface_that_faces_it():
    """Fen 261223: "do different hours have a higher rating? Say, for example, noon is the highest rating, 11 a.m.
    less, 10 a.m. less, and so forth." The clear sky's beam by the sun's height (through less air when high), and
    what falls on a surface by the angle it strikes at."""
    alts = np.radians([5.0, 15.0, 30.0, 60.0, 90.0])
    beam = sunenergy.clear_beam(np.sin(alts))
    assert np.all(np.diff(beam) > 0) and beam[-1] == pytest.approx(1361.0 * 0.7, rel=1e-3)  # (one atmosphere)
    assert 150 < beam[0] < 350 and 850 < beam[3] < 950 and sunenergy.clear_beam(np.array([-0.1]))[0] == 0.0
    assert sunenergy.air_mass(np.array([1.0]))[0] == pytest.approx(1.0, abs=2e-3)
    assert sunenergy.air_mass(np.array([0.5]))[0] == pytest.approx(2.0, abs=0.01)  # (30 degrees up: twice the air)
    # a June day at 42 N: each half hour's energy on level ground, on a roof facing south, and facing the sun
    d, hrs = solarclearing.sun(42.0, 6)
    months = np.full(len(hrs), 6)
    flat_w = sunenergy.energy(d, months, hrs, sunenergy.normal_of("flat"))
    faced = sunenergy.energy(d, months, hrs, None)
    south_roof = sunenergy.energy(
        d, months, hrs, sunenergy.normal_of("plane", (0.0, 0.5, 0.0))
    )  # (falls to the south)
    noon = int(np.argmin(np.abs(hrs - 12.0)))
    assert noon == int(np.argmax(flat_w)) and np.all(faced >= flat_w - 1e-9) and south_roof[noon] > flat_w[noon]
    nine = int(np.argmin(np.abs(hrs - 9.25)))
    seven = int(np.argmin(np.abs(hrs - 7.25)))
    assert flat_w[noon] > flat_w[nine] > flat_w[seven] > 0
    # the trade-off, in numbers: the six hours round noon hold most of a level surface's energy that day
    mid = (hrs >= 9.0) & (hrs <= 15.0)
    assert 0.60 < flat_w[mid].sum() / flat_w.sum() < 0.80
    assert panel.MEASURES == clearing.MEASURES and panel.ACCESS_SURFACES == sunenergy.SURFACES
    assert panel.WEATHERS == sunenergy.WEATHERS


def _nasa(lon, year, cloudy_after=None):
    """An answer as NASA POWER gives one: a year of hours, the beam 600 W/m2 from 6 to 18 of the swath's solar time
    (nothing from `cloudy_after` on, when given)."""
    days = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    values = {}
    for m, n in enumerate(days, 1):
        for day in range(1, n + 1):
            for h in range(24):
                up = 6 <= h < 18 and (cloudy_after is None or h < cloudy_after)
                values[f"{year}{m:02d}{day:02d}{h:02d}"] = 600.0 if up else 0.0
    values[f"{year}010112"] = -999.0  # (a missing hour: left out)
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, 0, 0]},
            "properties": {"parameter": {"ALLSKY_SFC_SW_DNI": values}}}  # fmt: skip


def test_the_sites_weather_is_fetched_once_and_kept_with_the_cache(flat, tmp_path):  # noqa: F811
    """Fen 261223: "ideally real weather for the site would be great. Can you hook it up to NREL's data? That can
    also be an option, giving clear sky model as the default". NASA POWER (no key) and NREL's typical year (the
    person's own key, sent in the request's header, kept on their computer): a table of the mean beam by month and
    hour of solar time, kept in the project's cache folder, never in the IFC. Only a rounded latitude and longitude
    are asked for."""
    p = flat
    p.path = tmp_path / "site.ifc"
    p.set_site_latlon(42.41234, -72.63456)
    asked = []

    def get(url, headers):
        asked.append((url, headers))
        if "nasa" in url:
            return _nasa(-72.63, int(url.split("start=")[1][:4]), cloudy_after=13)
        dn = []
        for _day in range(365):
            dn += [0.0] * 7 + [500.0] * 10 + [0.0] * 7  # (7 to 17, standard time)
        return {"errors": [], "station_info": {"tz": -5.0}, "outputs": {"dn": dn}}

    assert sunenergy.kept(p, sunenergy.NASA) is None
    w = sunenergy.fetch(p, sunenergy.NASA, get=get, year=2025)
    assert len(asked) == 3 and all("latitude=42.41" in u and "longitude=-72.63" in u for u, _h in asked)
    assert all("42.4123" not in u for u, _h in asked)  # (rounded: about a kilometre)
    assert [u.split("start=")[1][:4] for u, _h in asked] == ["2023", "2024", "2025"] and "2023 to 2025" in w.said
    t = np.array(w.table)
    # the place is 2.37 degrees east of its swath's middle (-75): its noon comes 0.16 h before the swath's
    assert t.shape == (12, 24) and t[5, 9] == pytest.approx(600.0, abs=1.0) and t[5, 14] == pytest.approx(0.0, abs=1)
    assert 0 < t[5, 13] < 600 * 0.25 and t[5, 3] == 0.0  # (the cloudy afternoon begins a little past 13)
    assert w.beam([6, 6], [9.5, 20.0]).tolist() == pytest.approx([600.0, 0.0], abs=1.0)
    again = sunenergy.kept(p, sunenergy.NASA)
    assert again is not None and again.table == w.table and sunenergy.cache_file(p, "nasa").exists()
    assert "sun-weather" not in p.path.read_text(encoding="utf-8") if p.path.exists() else True
    # NREL: no key, said; with one: in the header, never in the address
    with pytest.raises(ValueError, match="needs a key"):
        sunenergy.fetch(p, sunenergy.NREL, get=get)
    asked.clear()
    n = sunenergy.fetch(p, sunenergy.NREL, key="MY-OWN-KEY", get=get)
    ((url, headers),) = asked
    assert "MY-OWN-KEY" not in url and headers == {"X-Api-Key": "MY-OWN-KEY"} and "lat=42.41" in url
    # (its standard time's noon is 0.16 h after the sun's here: 7 to 17 by the clock is 7.16 to 17.16 by the sun)
    tn = np.array(n.table)
    assert tn[0, 12] == pytest.approx(500.0, abs=1) and tn[0, 5] == 0.0 and 0 < tn[0, 17] < 500 * 0.25
    # an error from the service, and no network: said in words
    with pytest.raises(ValueError, match="NREL: API_KEY_INVALID"):
        sunenergy.fetch(p, sunenergy.NREL, key="x", get=lambda u, h: {"errors": ["API_KEY_INVALID"]})

    def away(url, headers):
        raise OSError("no network")

    with pytest.raises(ValueError, match="could not be fetched"):
        sunenergy.fetch(p, sunenergy.NASA, get=away)
    # another place: its record is not this one's
    p.set_site_latlon(44.0, -70.0)
    assert sunenergy.kept(p, sunenergy.NASA) is None


def test_a_solar_clearing_measured_by_energy_cuts_until_it_has_the_access_wanted(flat, tmp_path):  # noqa: F811
    """Fen 261223: "I'm trying to quantify how much sun is actually needed and what the trade-offs are for less
    hours"; "a pull down before the options with the way it's done now, and then also your alternative versions";
    "make sure that the options as they exist now are available by default". Hours of sun is the default and asks
    what it always did; Solar access weighs each look at the sun by its energy, says the share that reaches the
    clearing, what each tree costs, and cuts, the costliest first, only until the share wanted is had."""
    from test_grading import _session

    p = flat
    p.path = tmp_path / "site.ifc"
    south, north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Panels")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    # the default: hours, and nothing of the new measure in what it asks
    assert clearing.measure_of(el) == "hours" and "Measure" not in clearing.solar_settings(el)
    asked_hours = clearing.asks(el)
    fields = {f.key: f for f, _v in panel.clearing_options(p, guid).fields}
    order = [f.key for f, _v in panel.clearing_options(p, guid).fields]
    assert order.index("Measure") < order.index("FromMonth")  # (the pulldown before the options)
    assert fields["SunBy"].depends == "Kind=solar&Measure=hours"
    assert fields["AccessTarget"].depends == "Kind=solar&Measure=access" == fields["Weather"].depends
    values = {f.key: v for f, v in panel.clearing_options(p, guid).fields}
    assert values["Measure"] == "hours" and values["AccessTarget"] == 80.0 and values["Weather"] == "clear"
    shown = [f.key for f, _v in panel.clearing_options(p, guid).fields if panel.depends_met(f, values)]
    assert "SunHours" in shown and "AccessTarget" not in shown
    # measured by energy
    s.kept_set_option("clearing", guid, "Measure", "access")
    assert clearing.asks(el) != asked_hours and s.clearings.clearings_pending  # (worked out again at Refresh)
    values = {f.key: v for f, v in panel.clearing_options(p, guid).fields}
    shown = [f.key for f, _v in panel.clearing_options(p, guid).fields if panel.depends_met(f, values)]
    assert "AccessTarget" in shown and "AccessSurface" in shown and "Weather" in shown
    assert not {"SunBy", "SunHours", "FromHour", "ToHour", "NrelKey"} & set(shown)
    s.kept_set_option("clearing", guid, "AccessSurface", "flat")
    asked = clearing.solar_asked(el)
    assert (asked["FromHour"], asked["ToHour"], asked["SunHours"]) == (0.0, 24.0, 24.0)  # (every hour the sun is up)
    res = solarclearing.work_out(p, el, states.BASE)
    assert res.measure == "access" and res.want == 0.8 and res.weather == "a clear sky"
    assert 0.0 < res.share_before < 0.8 <= res.share_after <= 1.0  # (the south oak takes more than a fifth)
    assert res.cut == [f"plant:{south.GlobalId}"] and all(0 <= v <= 1 for v in res.before.values())
    cost = dict(zip([t.key for t in res.trees], res.taken))[f"plant:{south.GlobalId}"]
    assert cost == pytest.approx(res.share_after - res.share_before, abs=0.02) and cost > 0.1
    solarclearing.keep(p, el, res)
    said = solarclearing.lines(p, el)
    assert said[0].startswith("Solar access") and "% wanted" in said[0] and "level ground" in said[1]
    assert "a clear sky" in said[1] and "the beam only" in said[1]
    assert "peak sun hours a day" in said[2] and 2.0 < res.peak_hours[0] <= res.peak_hours[1] < 9.0
    s.kept_set_option("clearing", guid, "ShowTrees", True)  # (listed when asked: what each costs)
    rows = [f.label for f, _v in panel.clearing_options(p, guid).fields if f.key.startswith("solar_cut:")]
    assert rows and "% of its energy" in rows[0] and "h a day" not in rows[0]
    # less wanted: the tree may stand (the trade-off Fen asked about)
    s.kept_set_option("clearing", guid, "AccessTarget", round(res.share_before * 100.0 - 5.0))
    low = solarclearing.work_out(p, el, states.BASE)
    assert low.cut == [] and low.share_after == pytest.approx(low.share_before)
    # more wanted than can be had: every tree that takes any is cut, and it says what was had
    s.kept_set_option("clearing", guid, "AccessTarget", 100.0)
    most = solarclearing.work_out(p, el, states.BASE)
    assert f"plant:{south.GlobalId}" in most.cut and f"plant:{north.GlobalId}" not in most.cut
    # facing the sun, the same shade costs a different share than on level ground (low sun counts for more)
    s.kept_set_option("clearing", guid, "AccessTarget", 80.0)
    s.kept_set_option("clearing", guid, "AccessSurface", "sun")
    faced = solarclearing.work_out(p, el, states.BASE)
    assert faced.share_before != pytest.approx(res.share_before, abs=1e-3)
    with pytest.raises(clearing.ClearingError):
        clearing.set_solar(p, el, "AccessTarget", 120)
    with pytest.raises(clearing.ClearingError):
        clearing.set_solar(p, el, "Weather", "cloudy")


def test_the_sites_weather_changes_what_a_tree_costs(flat, tmp_path, monkeypatch):  # noqa: F811
    """With the site's weather the energy of an hour is what the record gives: where the afternoons are cloudy an
    afternoon's shade costs little. Not fetched yet: worked out with a clear sky, and said; the button fetches."""
    from test_grading import _session

    p = flat
    p.path = tmp_path / "site.ifc"
    _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Panels")
    el = p.model.by_guid(guid)
    for key, value in (("Kind", "solar"), ("Measure", "access"), ("AccessSurface", "sun"), ("Weather", "nasa")):
        s.kept_set_option("clearing", guid, key, value)
    clear = solarclearing.work_out(p, el, states.BASE)
    assert any("has not been fetched" in n for n in clear.notes) and clear.weather == "a clear sky"
    v = panel.clearing_options(p, guid)
    assert ("solar_weather", "Get the site's weather") in v.buttons
    assert any("not on this computer yet" in x for x in v.lines)
    at = p.site_latlon()
    monkeypatch.setattr(sunenergy, "_get", lambda url, headers=None: _nasa(round(at[1], 2), 2024, cloudy_after=12))
    solarclearing.keep(p, el, clear)
    assert not clearing.stale(el)
    said = s.kept_action("clearing", guid, "solar_weather")
    assert "NASA POWER" in said and clearing.stale(el) and s.clearings.clearings_pending
    with_weather = solarclearing.work_out(p, el, states.BASE)
    assert "NASA POWER" in with_weather.weather and not any("has not been fetched" in n for n in with_weather.notes)
    assert with_weather.share_before != pytest.approx(clear.share_before, abs=1e-3)
    assert any(x.startswith("Weather: NASA POWER") for x in panel.clearing_options(p, guid).lines)
    # the key is the person's own: kept on the computer, never in the project
    monkeypatch.setattr("ridge_core.team._settings_file", lambda: tmp_path / "person.json")
    assert sunenergy.nrel_key() == ""
    s.kept_set_option("clearing", guid, "NrelKey", " abc123 ")
    assert sunenergy.nrel_key() == "abc123" and json.loads((tmp_path / "person.json").read_text())["nrel_key"]
    assert "abc123" not in json.dumps(dict(clearing.cached_pset(el, clearing.PSET) or {}), default=str)
    assert math.isfinite(with_weather.share_after)
