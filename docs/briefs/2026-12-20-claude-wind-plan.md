# Wind: a plan (Geo › Wind, OpenFOAM site studies from NOAA's hourly wind)

- **Date**: 2026-12-20
- **Author**: fenjoh, with Claude Code
- **Pull request**: none yet (the build after 0.102.0)
- **Ridge version it starts from**: 0.102.0

## Asked for

Fen 261220: "bringing wind into this system, say a Wind carrot menu under water ... OpenFoam ... bring in wind data
from some weather repository and do things like visualize wind over trees and buildings, possibly run studys to see
over certain time periods which part of the terrain gets the most wind pressure (kinda like the solar analysis,
resulting in a heat map of sorts)". Then: the site study with buildings and trees first ("Step 2 first"), NOAA's hourly
records, run overnight, the case built by Ridge itself and kept beside the project; "Can we try all of these in the
system and I can explore which are helpful?"

## The plan

**Data.** NOAA's hourly station records (NCEI Global Hourly / ISD): wind speed and direction, gusts, temperature.
Ridge lists the stations nearest the site with their distance, years of record and completeness; it picks the nearest
well-recorded one, the person can choose another. The station's 10 m open-field wind is carried to the site by a log
profile with the site's roughness (open, houses, woods). The record is kept in the cache folder; the station and the
period are settings in the IFC. Snow keeps Daymet (gridded, at the site, no gaps); NOAA's daily snow depth may be
offered beside it later.

**The study.** OpenFOAM (GPL-3.0, fits Ridge's licence), steady incompressible RANS (simpleFoam, k-epsilon or
k-omega SST), one run per wind direction:
- The case written by Ridge: the domain round the study area, the ground from Ridge's own terrain, the buildings as
  solids, the trees' crowns as porous zones (drag by leaf area; leaf-on in summer, bare in winter), blockMesh and
  snappyHexMesh, checkMesh read back and said.
- Directions chosen from the wind rose (Fen: "automatically generated from the wind rose data"): calms left out, the
  sectors ranked by the wind they bring (frequency x speed cubed), as many as cover 95% of it, 6 to 16, neighbours with
  little wind merged; which ones and their share said in the study's settings; the person may override.
- Draft (about an hour) and Fine (overnight). Run in the background; directions whose inputs did not change are not run
  again. The cases and results in the cache folder beside the project (their size said; old ones can be deleted), only
  the settings in the IFC. Separate summer and winter studies.

**Results, all on so Fen can see which help** (reports, never scores):
- Wind speed at a height (default 4 ft, adjustable), weighted by the wind rose: the heat map.
- Lawson comfort (sitting, standing, walking, uncomfortable) and Lawson safety (gusts that unbalance people).
- Wind chill in the winter study (from the same hourly temperatures).
- Wind pressure on building faces.
- Streamlines in Blender for a chosen direction.
- Plants: each plant's exposure class (sheltered, moderate, exposed) in its options and the planting list; windthrow
  risk for tall trees (exposure, wet or shallow soils); winter burn for evergreens (winter wind, sun, frozen ground);
  a species' Wind tolerance (Low, Medium, High; new, Medium by default) against its exposure.
- Shelter behind hedges and windbreaks (how far downwind a planting protects).
- The winter wind field offered to the snow's drifting.

**Where.** Geo › Wind, under Water, in both apps: the data (station, period, wind rose), the studies (a list), their
results as layers (QGIS) and objects (Blender).

## Running it

On a Mac: the native macOS build of OpenFOAM (an app, Apple Silicon supported); Docker as the fallback. Ridge finds it
and says plainly when it is not there. This environment needs NOAA's data host and an OpenFOAM download allowed to
test; asked for through the environment's approval when the build starts.

## Open

- Tested on Linux only; never on a Mac (said in the build's brief).
- A case's size and time measured on the sample site and Site A before the defaults are set.
