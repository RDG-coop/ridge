*A brief from Fen's earlier work, before Ridge: the conversation "Blender terrain grading with stable curve offsets" (claude.ai, his previous account, last active Oct 2026). It records decisions and state, not the whole discussion.*

# Blender corridor grading (trails, paths, pads): design brief

Status: design largely settled; proof-of-concept Geometry Nodes build in progress when paused
(Oct 2026). This is the intended successor to Ridge's simple "pads" as the grading source
(Ridge calls this the armature / corridor engine). Decide with Fen whether it lives in
Geometry Nodes, in Python (Ridge Core), or a hybrid before continuing.

## The problem
Fen's old GN grading used Curve to Mesh with a swept profile: dimensionally unstable around
corners (width not holding, profiles mapping strangely, inside-corner crossing) and overlapping
geometry that broke Manifold booleans. Goal: clean, dimensionally stable, reliably manifold output
with the fewest, most efficient nodes.

## Settled model
- **Profiles are data, not geometry**: a profile is a list of (h, v) offsets from the centerline
  (h horizontal, v vertical). A point lands at `centerline + h·lateral + v·up`. Crown, cross-slope,
  swales are arithmetic on (h, v).
- **Lateral axis computed explicitly**: world-up × horizontal-projected tangent (robust on 3D curves).
- **Grid mesh**: N (along) × M (profile points) grid, constant profile point-count everywhere →
  guaranteed manifold topology.
- **Profile assignment**: curve **radius = float profile ID**; the engine blends between adjacent
  integer profiles by the fraction (2.4 → 60 % profile 2, 40 % profile 3). Captured once as a named
  `profile_id` attribute. (Weight channel doesn't survive Fen's resample group, so not used.)
- **Resampling**: Fen's corner-preserving subdivide group (Subdivide Curve; interpolates radius).
- **Inputs**: single curves or collections.
- **Profile sources** (Fen's decision): both **parametric** profiles (rise, run, width…) and
  **drawn curves** (literal XZ curves in a library, resampled to a common count) as the catch-all;
  a modifier-properties panel as fallback, possibly an N-panel plugin to manage the profile library.
  Open: whether one `profile_id` maps to a single curve or a set (surface + cut + fill); Claude leaned
  to a set (cut and fill slopes differ; cut/fill want closed loops, the surface an open strip).

## Architecture
- Three source types: **trails** (2D curves raycast to terrain), **paths** (3D curves),
  **pads** (perimeter → warped interior + edge-profile cut/fill). Trails and paths differ only in
  how the centerline is made, then share one **corridor engine**; pad edges can reuse it
  (perimeter = cyclic centerline).
- Two pipelines on the engine: **grading** (build cut/fill solids → union all → one boolean against
  terrain) and **surface** (thin manifold path/trail/pad slabs: flatten → extrude → manifold union →
  raycast onto graded terrain). "Unify early, boolean once"; the union *is* the blend between features.
- Corners: plan-view **mitered offsets** fix width/crossing; the grid sweep fixes twist and enables
  varying profiles. Combine them; Merge by Distance + Manifold self-union cleans residual overlap.
  Hairpins tighter than the half-width are physically over-constrained (degrade gracefully).
- Cut/fill solids: oversized wedges swept closed + capped, Manifold boolean against terrain finds
  the daylight line (preferred over a raycast daylight solve for node economy).

## State when paused
- Bug: in `SURFACE: Fetch Profile Column`, `h` jumps at segment boundaries instead of converging
  from both sides. Check Behind/Ahead branches are structurally identical, then that a profile
  fetched via Behind matches the same profile via Ahead. `Keep original` was still on in `BB_Offset`.
- Threads to prototype in isolation:
  - six primary filletable rails (ground edges, cut tops, fill bottoms), interior columns inherit their shape;
  - concave hull / boundary wrap as an alternative to grid bridging;
  - a Boolean `is_control_point` flag stored before Fillet/Subdivide to identify original corners
    exactly (strings/ints copy by proximity and flip at midpoints);
  - **stations every X ft** along the curve instead of control-point attributes (avoids fillet identity);
  - UVs: U across the profile (by h), V along the path (by distance); material per role (ground/cut/fill).
- **Python vs Geometry Nodes**: Python (Shapely mitered buffers with varying distances, manifold3d
  booleans, real data structures) removes most of the pain; costs: live updating, slower per-point
  work, Blender API churn. Suggested hybrid: GN for live geometry, Python for the profile library,
  UI and the offset/rail solver. Ridge has since chosen Python-in-Core for grading (pads), which
  makes a Python corridor engine in Ridge Core the natural next step: worth confirming with Fen.

## Useful tool
A Blender script that dumps a Geometry Nodes tree (interface, nodes, enum settings, links, unlinked
input values, nested groups) to `~/Desktop/node_dump.txt` was written for this and the TIN work;
ask Fen for a node dump rather than screenshots when debugging GN.
