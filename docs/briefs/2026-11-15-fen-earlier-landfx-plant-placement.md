*A brief from Fen's earlier work, before Ridge: the conversation "Automating plant data mapping from LandFX to Blender" (claude.ai, his previous account, last active Aug 2026). It records decisions and state, not the whole discussion.*

# LandFX plant data → Blender: brief

Aug 2026, QGIS 4 / Blender 5.2. Replaces an earlier SketchUp-import approach: plant centerpoints and
data come from LandFX.

## Data pipeline
A **Processed Template (PT)** spreadsheet is built from LandFX/office sheets:
- **PS** Plant Schedule: SYMBOL, TYPE, CODE, BOTANICAL NAME, COMMON NAME, SIZE, CONTAINER, CANOPY,
  height-range flag columns (I–R), width-range flag columns (S–AA), growth flags SLOW/MODERATE/FAST (AB–AD).
  Types: TREES, SHRUBS, EVERGREEN SHRUBS, FERNS/GRASSES, PERENNIALS.
- **AP** As Planted Sizes: Type, Size, Width, Height (joined on Type + Size, e.g. "5 gal.").
- **GR** Growth Rates: Type × Slow/Moderate/Fast → years (Mature Age).
- Height and width reference table: range midpoints for the flag columns.
- PT columns: Symbol, Type, Code, Botanical/Common Name, Mature Height/Width (from range midpoints),
  Planted Width (trees: CANOPY; shrubs: AP), Planted Height (trees: same % of mature as width;
  shrubs: AP), Mature Age (GR).
- Data issue found: some LandFX symbols are assigned to two species in the schedule.

## Blender add-on: "LandFX Points Processor" (`landfx_points_processor_260822.py`)
- N-panel tab; hierarchy Type → Botanical → individual plants, each level with a **default
  representative model** (prop_search over a "LandFX Models" collection) with lock icons so a
  higher-level cascade doesn't override a manual choice; safe deferred reload.
- Writes per-point attributes (model_index, Mature/Planted Width/Height, …) onto the raycast points.
- A companion script builds a GN modifier "LandFX Plant Placement": Collection Info (as instances) →
  Instance on Points (Pick Instance by `model_index`) → scale by width/height (planted scale 0.75 of
  mature by default; future: animate growth between planted and mature age).
- Final state: **simple and complex model collections** with a `Use Simple` switch; the switch must
  also swap `mesh_width`/`mesh_height`/`model_index` with their `_simple` variants so scaling stays
  correct. Working (276 ms complex) as of late Aug 2026.

Relevance to Ridge: Ridge's plants are IFC species types with instanced display; the PT data
(mature/planted sizes, growth) maps onto Ridge's species property sets and a future plant library
(Phase 4), and the simple/complex model swap is the pattern Ridge should use for plant display.
