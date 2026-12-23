"""0.105.30 (Fen 261223, testing 0.105.29): the site's latitude and longitude, and a Save said in the diagnostics."""

import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import log, merge


def test_a_project_without_a_latitude_is_given_one_where_it_can_be_worked_out(flat):  # noqa: F811
    """ "the project was made fresh in QGIS, why wasnt it assigned then?": worked out from the project's own
    coordinate system wherever pyproj is (where a project is made, and in QGIS), written once, never over one that
    is there."""
    p = flat
    p.site.RefLatitude = p.site.RefLongitude = None
    at = p.work_out_latlon()
    assert at is not None and -90 <= at[0] <= 90 and -180 <= at[1] <= 180
    assert p.keep_latlon() is True and p.site_latlon() == pytest.approx(at, abs=1e-6)
    assert p.keep_latlon() is False  # (it has one: left)
    p.set_site_latlon(10.0, 20.0)
    assert p.keep_latlon() is False and p.site_latlon() == pytest.approx((10.0, 20.0), abs=1e-6)


def test_a_save_is_said_in_the_diagnostics(flat, tmp_path):  # noqa: F811
    """A latitude that never reached the file, and neither app's log could say whether its Save had run: every Save
    leaves a line with the file, how it was written, and whether it has its latitude."""
    p = flat
    path = tmp_path / "said.ifc"
    p.site.RefLatitude = p.site.RefLongitude = None
    merge.save(p, path)
    said = [m for m in log.recent() if "Saved said.ifc" in m]
    assert said and "written" in said[-1] and "not in the file yet" in said[-1]
    p.set_site_latlon(42.5, -72.5)
    merge.save(p, path)
    said = [m for m in log.recent() if "Saved said.ifc" in m]
    assert "42.500000, -72.500000" in said[-1]


def test_a_solar_clearing_that_cant_be_worked_out_says_why(flat):  # noqa: F811
    """ "I just added a clearing and hit refresh a few times, and it keeps saying 'not worked out yet'. Refresh the
    first time should trigger the work out": it had, each time; why it could not (no latitude in the file) was only
    in the log. Said in the clearing's own lines and in what Refresh says, and gone once it is worked out."""
    import shapely
    from test_grading import _session

    from ridge_core import solarclearing

    p = flat
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Roof")
    s.kept_set_option("clearing", guid, "Kind", "solar")
    el = p.model.by_guid(guid)
    p.site.RefLatitude = p.site.RefLongitude = None
    assert solarclearing.lines(p, el) == ["Not worked out yet: Refresh works out the trees to cut"]
    assert s.clearings.work_out_stale() == 0
    [line] = solarclearing.lines(p, el)
    assert line.startswith("Couldn't be worked out at the last Refresh: The site's latitude isn't known yet")
    assert s.clearings.could_not and s.clearings.could_not[0].startswith("Roof: The site's latitude")
    said = s.refresh_sentence({}, {"clearings_not": s.clearings.could_not}, 1.0, False)
    assert "clearing not worked out (Roof: The site's latitude" in said and "Nothing changed" not in said
    p.set_site_latlon(42.4, -72.6)
    assert s.clearings.work_out_stale() == 1 and not s.clearings.could_not
    assert not any("Couldn't" in x for x in solarclearing.lines(p, el))
    # (the limit in the point clouds, ticked, with no cloud in the project: said, not left to be wondered at)
    assert "No limit in the point clouds: no point cloud is switched on in this project" in solarclearing.lines(p, el)
    s.drop_caches()
    assert not solarclearing._CANT
