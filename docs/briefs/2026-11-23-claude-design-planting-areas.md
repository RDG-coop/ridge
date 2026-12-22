# Planting Areas (0.14.0, Fen 261123)

Grass, groundcover and planted mixes over an area, in both apps, from one stored description.

## What is stored (the IFC)
An `IfcGeographicElement` (USERDEFINED, ObjectType `PLANTINGAREA`; not VEGETATION, which is how
single plants are found) in the Planting chunk, with:

- a **FootPrint** representation: its outline (holes allowed), in project coordinates;
- `Ridge_PlantingArea`: Id (P1 …), Mode, Level, Density (per sq ft), MinSpacing, SizeVariation,
  EdgeFeather, KeepClear, Seed, BladeHeight, BladeTilt, Mix (JSON: plant type GlobalId and share),
  Grid (painted weights, JSON with base64 bytes), Events (status by phase).

Only the area is stored (Fen: "only the area would store"). The plants' places are not in the file.

## Where the plants go (Ridge Core, `plantareas.scatter`)
1. A grid at the density's spacing over the outline's bounds, each point moved at random by at most
   *j* of the spacing, so no two are closer than the minimum spacing (half the average by default).
2. Each point is kept with the area's weight there, against its own random draw: an outline is 1
   inside, fading to 0 over the edge feather; a painted area takes its grid's weights (bilinear).
3. Off hardscape outlines and tree canopies (Keep clear).
4. A plant of the mix by its share, a size (± the variation), a turn about Z, and for Draft blades a
   tilt; then its height on the finished grade.

Every random number comes from the area's seed, drawn for every grid point, so the scatter is the
same each time and in both apps, and a change in one place doesn't move the plants elsewhere. At
most 250,000 plants are drawn per area (the rest are counted and said).

## Levels
- **Draft**: a 4-sided grass blade (a triangle base and a point at the top), its height and tilt in
  the options. Blades aren't counted in the schedule.
- **Simple / Complex**: a mix of up to four of the project's plants, each with its share. Their
  counts go to the plants list (the schedule's numbers). Simple and Complex draw the plant type's
  model; the complex models from Botanique come next.

## In each app
- **QGIS**: the outline (`Planting areas`) and, for a mix, each plant as a point (`Planting area
  plants`), display only. Add from the selected polygon.
- **Blender**: one object per area, one vertex per plant (attributes `ridge_kind`, `ridge_scale`,
  `ridge_rot`), with a Geometry Nodes modifier (its own node group) instancing its plants from a
  collection in the hidden "Ridge plant library". A painted area: **Paint** makes its grid (a mesh
  draped on the ground, vertex group "Ridge paint") and goes into Weight Paint; **Keep the paint**
  stores the weights and redraws the plants.

## Status
As single plants: Existing, New, Kill, Remove as events by phase (`plants.status_in` with the
area's own property set). A Remove takes the area out of later phases.
