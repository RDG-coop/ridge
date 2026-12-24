# 0.105.43: a solar clearing measured by the sun's energy (solar access), with the site's weather

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #44
- **Ridge version it starts from**: 0.105.42

## Asked for

Fen 261223: "Can you do some research on how solar panels measure optimum placement, Does it have to do with hours
per day, or do different hours have a higher rating? Say, for example, noon is the highest rating, 11 a.m. less,
10 a.m. less, and so forth. I'm trying to quantify how much sun is actually needed and what the trade-offs are for
less hours ... we may want to switch the way the system works slightly or add another feature, taking into account
a sliding scale of what hours are available when and at what season."

After hearing what was found (solar access; the beam's strength by hour): "this is for both solar panels and for
gardens. So I'd want to have maybe a pull down before the options with the way it's done now, and then also your
alternative versions. You can err on the side of adding more options, and I can test them out ... ideally real
weather for the site would be great. Can you hook it up to NREL's data? That can also be an option, giving clear
sky model as the default so that we know that it works." And: "Please just make sure that the options as they exist
now are available by default. And the pilldown can replace the options as we have had them with the alternate
options. If I need to toggle between them, I can make two or more clearing with different settings."

## Done

- `core/src/ridge_core/sunenergy.py` (new): `air_mass`, `clear_beam`, `energy`, `normal_of`, `Weather`, `kept`,
  `keep`, `fetch`, `nasa_urls`, `nasa_table`, `nrel_url`, `nrel_table`, `nrel_key`, `set_nrel_key`,
  `weather_said`.
- `core/src/ridge_core/clearing.py`: `MEASURES`, `ACCESS_DEFAULTS`, `measure_of`, `energy_settings`;
  `solar_settings` (the energy's settings only when it measures energy), `solar_asked` (every hour the sun is
  up), `set_solar`, `COPIED`.
- `core/src/ridge_core/solarclearing.py`: `_work_out` (the weights, a point's share, the trees cut until the
  share wanted), `Result` (measure, want, weather, surface, peak_hours), `keep`, `lines`, `said_measure`.
- `core/src/ridge_core/panel/__init__.py`: the fields Measure, Solar access wanted, Falling on, Sky, NREL key;
  the weather's line and button; a tree's row in percent. `clearingservice.py`: `fetch_weather`, the settings.
  `listkinds.py`: the action. `profile.py`: the four properties.
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- **Hours of sun stays the default and is untouched**: a clearing that counts hours has none of the new settings
  in what it asks, so nothing existing is worked out again or changes.
- **Solar access, the trade's own measure**, rather than a scale of Ridge's making: it is what installers and
  incentive programs ask for, so a figure from Ridge can be held against theirs.
- **Only the beam.** A tree's shade takes the beam; the diffuse light of the sky is much the same with it or
  without. Counting it would make every percentage look better than what cutting can change. Said in the panel.
- **By energy the trees are cut until the share is had**, the costliest first; by hours every tree in the sun's
  path is cut (Fen's rule of 0.105.19). The two measures answer different questions.
- **The weather is fetched by a button, once, and kept in the cache folder**: as Wind's and Snow's records. No
  network at Refresh. A computer without the record uses a clear sky and says so, so a colleague's Refresh never
  fails for want of it.
- **What is sent**: a latitude and a longitude rounded to a hundredth of a degree (about a kilometre; both
  records' cells are larger). The NREL key in the request's header, never the address; kept in the person's own
  settings file, never the IFC.
- **Turned down for now**: a panel tilted otherwise than the clearing's plane (its own tilt and azimuth); the
  map in percent; a garden's own unit (daily light integral). Each is a setting more; Fen asked to try these
  first.
- **Proposed for `docs/DECISIONS.md`**: the row of 261223 for 0.105.43.

## Tested

- Added: `core/tests/test_10543.py` (4: the beam by the sun's height and the surface; the two weather records
  from stand-in answers shaped as the real ones, the key in the header, the rounding, errors in words; a clearing
  measured by access against hours; weather changing what a tree costs, and the button),
  `blender/tests/test_10543_blender.py` (1), `qgis/tests/test_10543_qgis.py` (1).
- **Against the real services, once each, with a made-up place (40 N, 100 W)**: NASA POWER gave three years
  (26,304 hours) and a sensible table (June's mean noon beam about 600 W/m2, a clear sky's 940; its peak at solar
  noon); NREL's PVWatts, with its public demo key, gave the 8,760 hours and time zone the reader expects, at
  developer.nlr.gov (developer.nrel.gov did not answer from here).
- Full runs on this build's code: QGIS all passed (219 s); Blender all passed (260 s); core all passed, after the
  weather button was given its hover text (a rule the suite holds) and an 0.105.40 test of a field's "shown
  when" was brought up to date, and the whole suite run again.
- **In a real Blender 5.3 window**: a solar clearing with Measure on Solar access: the pulldown before the months,
  Solar access wanted, Falling on, Sky, the NREL key's field and Get the site's weather; its whole-day sun path
  drawn; its lines in percent and peak sun hours; and back on Hours of sun, the fields as they were.
- **Not tested**: a real QGIS window (none here); a Mac. No real site: the clearings tested are on the made-up
  site with two oaks. The clear sky model against a measured day. NREL with a person's own key (the demo key
  only).

## Open

- For Fen to try: whether Solar access gives figures that match what an installer's report says for a known
  roof; which surface suits a garden; whether the hours-of-sun map should have a percent form.
- The clear sky model is a simple one (one formula for every place and season): the site's weather is the
  better figure where it has been fetched.
