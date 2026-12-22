# Brief for review: 0.26 to 0.28 (4 and 5 Dec 2026)

For the core developer instance, from the instance that built these with Fen. Fen asked for it
"to keep the checks and balances going": please read it as work to check, not as settled. Branch
`build-0.27` (PR #10; it contains 0.26, which is also PR #9: merge #9 first). `docs/STATUS.md` has
what each build did; this says where to look hardest.

## What was built

| Version | What | Where |
|---|---|---|
| 0.26.0 | Assemblies (build-ups as IFC types with a material layer set, an office library), section views (a stored line, cut and drawn), AR export (IFC and USDZ), the terrain coloured by elevation | `assemblies.py`, `sectionviews.py`, `arexport.py`, `elevation.py` |
| 0.27.0 to 0.27.3 | Soils: the survey (SSURGO geodatabase) brought in as soil units, test pits, horizons; drawn in sections, under the terrain, where grading crosses a horizon; blending between units; the water table | `soils.py`, `intake/ssurgo.py`, `SoilMixin`, `soil_view.py`, `section_view.py` |
| 0.28.0 | Carbon from materials, and the HUD's readout in both apps | `carbon.py`, `ReadoutMixin`, `readout_view.py`, `readout_qt.py` |

All three suites passed on each delivered build (run one after another: the sandbox has 7 GB).

## Decisions made on judgement, not asked of Fen (please challenge)

1. **Only bedrock ends the soil.** Other restrictive layers (fragipan, dense till) are a dashed
   line, and the horizons carry on below (`soils.Column.floor`).
2. **Blending between soil units** (`soils.Ground.here`): horizons are matched by their order from
   the top, not by name or kind; an unmatched horizon thins to nothing at the line. A soil scientist
   might match Ap to Ap and B to B instead.
3. **"Cut the view here" is a Geometry Nodes modifier** put on terrain, hardscape and soil meshes
   (`section_view.cut_group`), because a script cannot set Blender's clipping box. It adds a
   modifier to objects Ridge draws; check it never reaches the IFC or an edit (`edits._diff` skips
   the display kinds) and that it is taken off cleanly.
4. **`RidgeProject.set_pset` writes an occurrence's own set** (`should_inherit=False`). Before, a
   write on one plant could change its type. A core behaviour change: worth a second look at every
   caller that relied on the old reading.
5. **Soil extent** is the DEM tiles and zone surfaces (`soils.site_extent`), not the project area.
6. **Carbon** (`carbon.py`): which Sasaki row each Ridge material counts as (`SOURCE_ROW`; Pavers as
   precast concrete, Stone dust as crushed aggregate base, Wood chips as wood mulch); earth moved
   as the larger of cut and fill at their row 44.02; stored carbon reported apart, never netted
   off; factors in code, with a project's own in a JSON property (`Ridge_Project.CarbonFactors`).

## Known weak points

- **Untested on Fen's screen as of writing**: the modifier cut in a live viewport (and that it hides
  the right side), soils on the real project (needs the Massachusetts geodatabase), AR files on a
  device, everything in 0.28. QGIS is tested on 3.34 here; Fen runs 4.4.
- **The soil's underside** may not meet its walls exactly along an irregular edge.
- **The readout's change check** (`ReadoutMixin._readout_stamp`) reads every hardscape's settings,
  every Planting Area's outline and the ground-ring quantities on each look (twice a second in
  Blender). Unmeasured on a large project; a change counter on the project would be the better
  answer, and there is none.
- **`readout_lines` catches any error** from the grading volumes and logs it, so the materials are
  still said; check that is not hiding a real fault.
- **Two things are called HUD** (the toolbar's click-to-edit tool since 0.16, and the readout Fen
  named HUD in 0.28). `HudMixin` is the old one; `ReadoutMixin` the new.
- **Licence**: the Carbon Conscience Dataset is CC BY-NC 4.0. Its figures are copied into
  `carbon.py` with attribution, shown in the panel. Fen: RDG knows Sasaki, the use is
  non-commercial now, and he will take it to them. If that changes, the table has to come out or
  be licensed; it is in one place.
- **Display objects**: several new kinds are drawn in Blender (ground rings, section cameras, soil
  walls, outlines, crossings). Each must stay in `edits._diff`'s skip list or it is read as
  something the user drew.

## Asked for but not built

Carbon in schedules and takeoffs; plants' and soil's uptake (Sasaki's Tables 1d, 1e, 5); RDG's own
soil carbon map in grading and cuts; exaggerated soil depth; a panel for a project's own carbon
factors. See `docs/ARCHITECTURE.md` §18.
