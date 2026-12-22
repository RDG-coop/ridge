"""0.103.0 (Fen 261220) in Blender: Geo › Wind, its studies as the standard list; a study run by OpenFOAM in the
background (when it is installed) and its heat map drawn."""

import time

import bpy
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_wind_studies_list_and_a_study_run(opened, tmp_path):  # noqa: F811
    from ridge_blender import lists, ui, wind_run, wind_view
    from ridge_blender.ridge_core import panel, windfoam, windstudy
    from ridge_blender.ridge_core.wind_sample import STATIONS, hourly

    s = opened
    s.project.path = tmp_path / "Wind.ifc"
    s.project.save(s.project.path)
    s.project.site_latlon = lambda: (42.35, -71.0)
    assert ui.RIDGE_PT_wind.bl_label == panel.section("wind").title
    assert bpy.ops.ridge.kept_add(key="wind_studies", how="wind_winter") == {"FINISHED"}
    ident = lists.current("wind_studies")
    assert ident and windstudy.study(s.project, ident)["Season"] == "winter"
    assert s.wind.find_stations(fetch=lambda *_a: STATIONS).startswith("3 stations") or s.wind.settings()["Station"]
    lists.set_option("wind_studies", ident, "FirstYear", 2024)
    lists.set_option("wind_studies", ident, "LastYear", 2024)
    lists.set_option("wind_studies", ident, "Directions", "270")
    s.wind.read_record(fetch=lambda *_a: hourly())
    if windfoam.find() is None:
        pytest.skip("OpenFOAM isn't installed here")
    windfoam.DETAIL["draft"] = (8.0, 1, 2, 60)
    try:
        assert bpy.ops.ridge.list_action(key="wind_studies", action="wind_run") == {"FINISHED"}
        t0 = time.time()
        while wind_run.running() and time.time() - t0 < 600:
            time.sleep(0.5)
        wind_run._tick()  # (the timer's last call: finished on the main thread)
    finally:
        windfoam.DETAIL["draft"] = (6.0, 1, 2, 300)
    assert s.wind.result(ident) is not None
    maps = [o for o in bpy.data.objects if o.get("ridge_kind") == wind_view.MAP]
    assert len(maps) == 1 and len(maps[0].data.polygons) == len(s.wind.result(ident).points)
    lists.set_shown("wind_studies", ident, False)  # (its eye)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == wind_view.MAP]
    lists.set_shown("wind_studies", ident, True)
    lists.set_option("wind_studies", ident, "Show", "comfort")
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == wind_view.MAP]
