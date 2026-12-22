# Grading engine: profiles, armatures, Areas and Linears (design, 261120)

Agreed with Fen on 20 Nov 2026 ("build it all on IFC's existing system; Civil 3D's practice
first"). Replaces pads; first step of ARCHITECTURE §5.9. Background: the earlier Geometry Nodes
corridor work (`docs/briefs/2026-11-15-fen-earlier-blender-corridor-grading.md`).

## The parts

| Ridge | IFC 4.3 | Civil 3D |
|---|---|---|
| **Profile**: a base and sides, cut and fill slopes separate | `IfcOpenCrossProfileDef` (widths, slopes, a **tag** on each point), one for cut and one for fill, named | Assembly / subassembly |
| **Rail**: a line through the same profile point all along | Points with the same tag joined between cross-sections (`IfcSectionedSurface`) | Feature line from a point code |
| **Armature**: the line a profile runs along (open: Linear, closed: Area) | The directrix: an `IfcAnnotation` with a 3D curve (Axis) | Baseline / alignment + profile |
| **Linear**: a profile swept along an open armature | Profile placed along the directrix (`IfcSectionedSurface`) | Corridor |
| **Area**: a base inside a closed armature, the profile's sides outward | The same, the base surface inside | Grading group (feature line + grading criteria) |

### Profile
- `base_width` (Linear: centred on the armature; Area: an optional bench outside the edge, 0 by
  default), `cut` 1:run and `fill` 1:run (separate; Civil 3D's grading criteria), each run an input.
- Stored once per name as two `IfcOpenCrossProfileDef` ("<name> (cut)", "<name> (fill)"): Widths
  `[base/2, side]`, Slopes `[0, 1/run]`, Tags `["Armature", "BaseEdge", "TopOfSlope"]`, with
  `Ridge_Profile` (the inputs) on an `IfcProfileProperties`. Reused by every operation that names it.
- It draws as a connected profile curve (base, then sides) in both apps, so later features can use
  the curve itself.

### Armature and rails
- The armature is the authored line. Options: **Z**: *Project to terrain* (drape on the starting
  terrain) or *Keep Z* (the line's own heights); **fillet radius** and **resample spacing**,
  corners always kept (an original vertex is never moved by resampling).
- Rails: `BaseEdge` (the armature offset by half the base, mitred) and `TopOfSlope` (where the
  side meets the ground: daylight, or the end of a fixed-width side). **Each rail has its own fillet
  and resample**, defaulting to the armature's. Kept per rail as its own properties, so two people
  editing different rails merge.

### Area (was: pad)
- Inside the closed armature: a **plane** at the Area's elevation (at its centre), optionally sloped:
  **slope %** and **direction, degrees from north** (1–360).
- Outside: the profile's sides from the edge (after the optional bench): **cut** where the ground is
  above the edge, **fill** where it is below, each at its own run, to daylight.
- Every pad becomes an Area when a file is opened (its elevation, outline and daylight slope as a
  profile with cut = fill), with the same results.

### Linear
- Along an open armature: the base across it at the armature's height, then the sides. A toggle per
  Linear: **Daylight** (sides run until they meet the ground) or **Fixed width** (sides stop at the
  set width).

## How it grades (Ridge Core, Python)
Each is an `OperationKind` (`kinds.py`), so the regrade, change detection, cut and fill, the panel
and both apps follow without new code there. For each DEM cell the operation reaches: the distance
to the armature's base edge and the design height there give the base or side surface; cut keeps the
lower of ground and the cut surface, fill the higher of ground and the fill surface (Civil 3D's
daylight rule). Plan offsets are Shapely's mitred buffers; heights along a Linear are interpolated
along its 3D armature.

## The panel (both apps)
- **+** in Terrain Operations: **TIN** (from one or more layers / objects), **Area**, **Linear**.
- Each operation: a type icon, a short **ID** (T1, A1, L1; a Ridge_Operation property, as IFC annotations have no Tag) between Time and Name,
  also drawn beside the object in both apps.
- Options: the profile (choose, or New profile…), Z mode, fillet, resample, per-rail settings under
  Advanced; Area: elevation, slope %, direction; Linear: Daylight / Fixed width (and width).

## Later (the structure already allows it)
Profiles varying along a Linear (blended by station, `IfcSectionedSurface` with several
cross-sections); drawn profile curves; crowns and cross-slopes (more widths and slopes in the
profile); editing armature heights; per-rail Z edits; walls and curbs as profile components.

## 0.8.8: rail preview, rail control, exact meshes (agreed 261121)

- **Rail preview** (on by default; a toggle in Terrain Operations): each Area's and Linear's
  BaseEdge and TopOfSlope drawn without a Refresh, worked out from the design and the starting
  terrain (`ridge_core.rails.Rails.of`: from each base-edge point straight out until the side meets
  the ground). QGIS: a "Rail preview" line layer, redrawn when an Area or Linear changes; Blender: a
  "Rail preview" curve object, redrawn after edits. Display only: never in the IFC.
- **Rail control** (Civil 3D's grading targets): a side runs to **Daylight**, a **Fixed width**,
  a **Target elevation**, or a **Target line** you draw (a "Targets" layer / curve object; each
  target is an IfcAnnotation, "Ridge target", picked by id in the operation's options). The
  TopOfSlope rail has its own fillet and resample, like BaseEdge.
- **Exact meshes** (Mesh: Exact, the default; Grid as before): the graded tiles are built on the
  rails as breaklines (`rails.exact_tile`), so an Area's base is flat planes and each side clean
  faces between its two rails. Cut and fill are still counted per DEM cell (the tile's own grid
  points re-heighted to the same design), so volumes match Grid's.

## 0.9.0: Fen's review of 0.8.8 (agreed 261121)

- **TopOfSlope as an outline.** From each base-edge point the side goes straight out (convex corners
  fanned every 10°, like a cone round the corner); the TopOfSlope is the outline of the ground those
  sweeps and the base cover. Lines cast out from the inside of a tight curve cross each other; joining
  their ends tangled the rail and its fillet made stars. An outline can't cross itself or the base.
- **Fillets of rails** are roundings of the outline (closing, then opening, at the radius), never a
  fillet at each point of a dense line. Each rail's fillet and resample are its own; 0 is none.
- **Finding where a side meets the ground**: a coarse march out to the farthest the side can reach
  (60 steps), then 14 halvings where it met (Draft: 6, and rails at twice the DEM cell). Ground
  heights bilinear between DEM cells.
- **Rough preview**: the side's reach from the height difference at the base edge times the slope, and
  once more from the ground where that reached; capped at 50 ft.
- **Mesh: Sharp** (was Exact) / Grid.
