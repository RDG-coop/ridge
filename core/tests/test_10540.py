"""0.105.40 in the core: rules found by the suite's first run on Windows."""

import ast
from pathlib import Path

from test_hardscape import flat  # noqa: F401 (the fixture)

ROOT = Path(__file__).resolve().parents[2]
# RDG's own scripts, kept as they were written (AGENTS.md: `extensions/`)
VERBATIM = ("extensions",)


def _unsaid(path: Path) -> list:
    """The text reads and writes in a file that do not say their encoding: [(line, what)]."""
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(n, ast.Call) or "encoding" in {k.arg for k in n.keywords}:
            continue
        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if name in ("read_text", "write_text"):
            out.append((n.lineno, name))
        elif name == "open":
            mode = n.args[1].value if len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) else None
            for k in n.keywords:
                if k.arg == "mode" and isinstance(k.value, ast.Constant):
                    mode = k.value.value
            plain = isinstance(n.func, ast.Name)  # (open(path): text unless its mode says bytes)
            if (mode is not None and "b" not in str(mode)) or (plain and len(n.args) == 1 and not n.keywords):
                out.append((n.lineno, "open"))
    return out


def test_every_text_file_is_read_and_written_as_utf8():
    """The core suite's first run on Windows (0.105.39's check): a file read without its encoding said is read
    there as cp1252, and one written is written so: the report's "320–321" came back as two other letters, and a
    text with a letter cp1252 has not got cannot be written at all. Every text read and write in the three
    packages says UTF-8."""
    bad = []
    for folder in ("core/src/ridge_core", "qgis/ridge_qgis", "blender/ridge_blender"):
        for f in sorted((ROOT / folder).rglob("*.py")):
            rel = f.relative_to(ROOT).as_posix()
            if "/ridge_core/" in rel and not rel.startswith("core/src/"):
                continue  # (the copies of the core the build puts inside each plugin)
            if any(part in VERBATIM for part in f.relative_to(ROOT / folder).parts):
                continue
            bad += [f"{rel}:{line} {what}" for line, what in _unsaid(f)]
    assert not bad, 'text read or written without encoding="utf-8":\n' + "\n".join(bad)


def test_a_solar_clearings_sun_is_by_hours_or_by_a_window(flat):  # noqa: F811
    """Fen 261223: "Under solar clearing, there is the 'hours of the sun' and then there is the sun from and to. Are
    these two separate options that need a toggle between them? If so, can you add that?" They were read both at
    once. Now Sun by chooses: so many hours a day round noon (the window not read), or from an hour to an hour
    (the hours wanted are the window's length); only the chosen one's fields are shown."""
    import shapely
    from test_grading import _session

    from ridge_core import clearing, panel, phases, solarclearing

    p = flat
    p.set_site_latlon(42.4, -72.6)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    assert panel.SUN_BY == clearing.SUN_BY and phases.phases(p)
    assert clearing.solar_settings(el)["SunBy"] == "hours"  # (to start: 6 h a day, all day open)
    lat = p.site_latlon()[0]

    def span():
        return solarclearing.asked_hours(lat, 6, clearing.window_of(clearing.solar_asked(el)),
                                         clearing.solar_asked(el)["SunHours"])  # fmt: skip

    assert span() == (9.0, 15.0) and clearing.hours_wanted(el) == 6.0  # (6 h round noon)
    # a window typed while it is by hours changes nothing: the window is not read
    clearing.set_solar(p, el, "SunBy", "hours")
    clearing.set_solar(p, el, "FromHour", 13.0)
    clearing.set_solar(p, el, "ToHour", 17.0)
    assert span() == (9.0, 15.0) and clearing.window_of(clearing.solar_asked(el)) is None
    # by the window: from 1 to 5, whatever the hours say; the hours wanted are its length
    s.kept_set_option("clearing", guid, "SunBy", "window")
    assert span() == (13.0, 17.0) and clearing.hours_wanted(el) == 4.0
    assert s.clearings.clearings_pending  # (what it clears changes: Refresh)
    # the panel shows the chosen one's fields only
    fields = {f.key: f for f, _v in panel.clearing_options(p, guid).fields}
    # (0.105.43: and only while it is measured in hours of sun)
    assert fields["SunHours"].depends == "Kind=solar&Measure=hours&SunBy=hours"
    assert fields["FromHour"].depends == fields["ToHour"].depends == "Kind=solar&Measure=hours&SunBy=window"
    values = {f.key: v for f, v in panel.clearing_options(p, guid).fields}
    assert values["SunBy"] == "window"
    import pytest

    with pytest.raises(clearing.ClearingError):
        clearing.set_solar(p, el, "SunBy", "noon")
    # a file from before had no choice and read both: the one that was deciding it is the choice
    for hours, a, b, want in ((6.0, 8.0, 18.0, "hours"), (12.0, 8.0, 16.0, "window"), (6.0, 0.0, 24.0, "hours"),
                              (4.0, 13.0, 18.0, "window")):  # fmt: skip
        p._set_pset(el, clearing.PSET, {"SunBy": None, "SunHours": hours, "FromHour": a, "ToHour": b})
        clearing._CACHE.clear()
        assert clearing.solar_settings(el)["SunBy"] == want, (hours, a, b)


def test_a_secondary_sun_draws_its_own_line_and_clears_nothing(flat):  # noqa: F811
    """Fen 261223: "the five inputs in the screenshot can stay as is, but under can there be a 'Secondary' Carrot,
    that has those same five features... and they dont impact the clearing or the solar banana, but they draw a
    separate second preview line. So for example ... I could see the January through december, but then also I can
    just see another line transposed for say May Thru Sept." """
    import shapely
    from test_grading import _session

    from ridge_core import clearing, panel, solarclearing

    p = flat
    p.set_site_latlon(42.4, -72.6)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "FromMonth", "1")
    s.kept_set_option("clearing", guid, "ToMonth", "12")
    s.clearings.clearings_pending = False
    asked = dict(clearing.solar_settings(el))
    banana = solarclearing.banana(p, el)
    plan = solarclearing.banana_plan(p, el)
    assert clearing.secondary_settings(el) == {"FromMonth": 5, "ToMonth": 9, "SunHours": 6.0, "FromHour": 0.0,
                                               "ToHour": 24.0, "SunBy": "hours"}  # fmt: skip
    assert not clearing.secondary_shown(el)
    # its fields: a caret of their own, the same five and the choice, and whether its line is drawn
    fields = [f for f, _v in panel.clearing_options(p, guid).fields if f.group == panel.SECONDARY_GROUP]
    assert [f.key for f in fields] == ["ShowSecondary", "ShowSecondaryBanana", "SecFromMonth", "SecToMonth",
                                       "SecSunBy", "SecSunHours", "SecFromHour", "SecToHour"]  # fmt: skip
    assert [f.label for f in fields[2:]] == ["From", "To", "Sun by", "Hours of sun", "Sun from", "Sun to"]
    # set: nothing of the clearing changes, nothing waits for Refresh
    s.kept_set_option("clearing", guid, "ShowSecondaryBanana", True)  # (0.105.45: the banana's lines' own switch)
    s.kept_set_option("clearing", guid, "SecFromMonth", "6")
    s.kept_set_option("clearing", guid, "SecToMonth", "8")
    s.kept_set_option("clearing", guid, "SecSunHours", 4.0)
    assert clearing.secondary_banana_shown(el) and not s.clearings.clearings_pending
    assert clearing.solar_settings(el) == asked
    assert solarclearing.banana(p, el)["arcs"] == banana["arcs"] and solarclearing.banana_plan(p, el) == plan
    # its own line: the months and hours it asks for, in both apps' forms
    second = solarclearing.banana(p, el, secondary=True)
    assert [a["month"] for a in second["arcs"]] == [6, 7, 8] and len(banana["arcs"]) == 12
    flat_lines = solarclearing.banana_plan(p, el, secondary=True)
    assert {r["kind"] for r in flat_lines} == {"second_month", "second_hour", "second_sweep"}
    assert {r["colour"] for r in flat_lines} == {solarclearing.SECOND_COLOUR}
    assert [r["label"] for r in flat_lines if r["kind"] == "second_month"] == ["Jun", "Jul", "Aug"]
    assert next(r["label"] for r in flat_lines if r["kind"] == "second_sweep").startswith("Secondary: the sun's path")
    # by a window of its own
    s.kept_set_option("clearing", guid, "SecSunBy", "window")
    s.kept_set_option("clearing", guid, "SecFromHour", 14.0)
    s.kept_set_option("clearing", guid, "SecToHour", 17.0)
    hours = [float(h["hour"]) for h in solarclearing.banana(p, el, secondary=True)["hours"]]
    assert hours and min(hours) >= 14.0 and max(hours) <= 17.0
    # an iteration's copy of the clearing keeps it
    assert {"SunBy", "ShowSecondary", "SecFromMonth", "SecSunBy"} <= set(clearing.COPIED)
