"""0.105.43 in Blender (Fen 261223): a solar clearing's Measure: Hours of sun (the default) or Solar access."""

import bpy
from test_blender import FIXTURE, _Layout, addon, opened  # noqa: F401 (the fixtures)


def test_a_solar_clearings_measure_is_set_in_the_panel_and_its_weather_fetched_by_its_button(opened, monkeypatch):  # noqa: F811
    """Fen 261223: "a pull down before the options with the way it's done now, and then also your alternative
    versions"; "real weather for the site ... giving clear sky model as the default". The Measure pulldown, the
    energy's settings, and the button that fetches the site's weather (a stand-in answers here)."""
    import shapely

    def _nasa(lon, year):
        """An answer as NASA POWER gives one: a year of hours, the beam 600 W/m2 from 6 to 18."""
        days = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
        values = {f"{year}{m:02d}{d:02d}{h:02d}": 600.0 if 6 <= h < 18 else 0.0
                  for m, n in enumerate(days, 1) for d in range(1, n + 1) for h in range(24)}  # fmt: skip
        return {"properties": {"parameter": {"ALLSKY_SFC_SW_DNI": values}}}

    from ridge_blender import lists
    from ridge_blender.ridge_core import clearing, solarclearing, sunenergy

    s = opened
    p = s.project
    if p.site_latlon() is None:
        p.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Panels")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    el = p.model.by_guid(guid)
    values = {f.key: v for f, v in lists.options("clearing", guid).fields}
    assert values["Measure"] == "hours" and clearing.measure_of(el) == "hours"
    lists.set_option("clearing", guid, "Measure", "access")
    lists.set_option("clearing", guid, "AccessTarget", 75.0)
    lists.set_option("clearing", guid, "AccessSurface", "flat")
    lists.set_option("clearing", guid, "Weather", "nasa")
    assert clearing.energy_settings(el) == {"Measure": "access", "AccessTarget": 75.0, "AccessSurface": "flat",
                                            "Weather": "nasa"}  # fmt: skip
    log = []
    lists._draw_options(_Layout(log), bpy.context, "clearing")  # (drawn without a word of complaint)
    v = lists.options("clearing", guid)
    assert ("solar_weather", "Get the site's weather") in v.buttons
    at = p.site_latlon()
    monkeypatch.setattr(sunenergy, "_get", lambda url, headers=None: _nasa(round(at[1], 2), 2024))
    said = s.kept_action("clearing", guid, "solar_weather")
    assert "NASA POWER" in said and sunenergy.kept(p, "nasa") is not None
    s.refresh("delete")  # (worked out with it)
    assert solarclearing.said_measure(p.model.by_guid(guid)) == "access"
    lines = lists.options("clearing", guid).lines
    assert lines[0].startswith("Solar access") and any(x.startswith("Weather: NASA POWER") for x in lines)
