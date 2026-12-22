# Ecology in the design tool: a proposal (draft for Fen, 261209)

The same proposal as a doc Fen can comment on: https://claude.ai/artifact/VPLx96Xi8BNRbWyBgwmpMi

Not built. Written from a chat with Fen on 9 Dec 2026 and the sources at the end. Region: **New England**; every
table says so, and Ridge warns when a project lies outside it.

## Why
Fen: "One of the things we're trying to do with Ridge is integrate ecological thinking into the design tool
itself." Soils and SOCMA are the first of these. This is the second: the pattern of habitat (Forman's patches,
edges, corridors and barriers), its vertical structure (from the point clouds), and published guidance tied to
animals (Klemens and others), shown at the moment a clearing, a planting or a path is drawn.

## The five layers
1. **Cover and structure.** One map of what covers the ground and which layers are there (ground, shrub,
   understory, canopy; how tall). Existing: from point clouds (Ridge Points). Designed: clearings take layers
   away, planting areas add them and they grow with the Timeline, hardscape and structures are "built". It
   reaches beyond the property (wider point clouds; national land cover only as a backdrop: 30 m cells).
2. **Features**, worked out from 1 and the context layers: patches per habitat type (woodland, shrubland,
   meadow, wetland); edges with their profile in section; corridors and gaps; barriers (Linears and hardscape
   by width and traffic); special places (vernal pools and their rings, streams and wetlands and their buffers).
3. **Measures**: area; interior at each edge depth; shape; edge abruptness (from the layers either side);
   gaps; a corridor's narrowest point; crossings; the developed share inside a ring.
4. **Rule checks**: a published guideline a design passes or fails (the vernal pool practices below). Shown
   differently from a measure.
5. **Species groups**: a table in the office library. A row a group: its habitat type, the least patch it uses,
   its edge depth, the gap it crosses, how paths and roads affect it, and the source of every number. An empty
   cell where the literature gives none. Results are tendencies of a group, never "this species is here".

Where it shows: a before-and-after line in Clearing, Planting Areas and a Linear's options; a "Habitat pattern"
analysis in the Bio tab; one design state against another; over the Timeline. QGIS in plan; Blender in 3D:
faint slabs at each layer's height (denser = more opaque) and the interior depth as a wash on the ground;
recoloring the point cloud only as an option for existing conditions.

## Species groups: three axes, not one label
*Nature in Fragments* (Johnson & Klemens 2005) uses **synanthropes** for species that live alongside people and
gain from them (raccoon, crow, opossum, coyote, deer); the wider literature has urban avoiders, adapters and
exploiters. Each group is classed three ways: **response to people** (sensitive, adapter, synanthrope);
**habitat need** (forest interior, shrubland and young forest, grassland, pool-breeding, stream and wetland);
**size and mobility** (tiny, small, large, flying: what is a barrier and what gap is crossed). A clearing then
reads as several lines at once (interior birds lose, shrubland birds gain if it is large enough, synanthropes
gain edge); Ridge reports them side by side and does not score the design. Klemens's own full set of categories
is to come from the book.

## Patch shape, connectivity and change (Forman; from memory of the book, to be replaced by its figures)
**Shape.** Compact keeps interior, long and thin is all edge; the preferred shape is a rounded core with a few
lobes; a straight boundary sends animals along it, coves and lobes draw them across; soft boundaries beat hard
ones; a patch across the direction of movement intercepts more than one along it. Measured per patch, clearing
and planting area: compactness and interior as a share of area; elongation and the long axis's direction; the
number and depth of lobes and coves; how much of the boundary is straight; **how soft the boundary is**.

**Boundary softness, two ways** (Fen 261209: "a field cutting right to a forest vs a gradated edge
condition"), measured separately:
- *in plan*: the line curves and breaks into coves, lobes and outlying clumps, or runs as one straight cut
  (from the outline);
- *in height*: the vegetation steps down (canopy, understory, shrub, meadow) or drops from tall trees to mown
  field (from the layers either side: how many are in the transition, and how wide the band over which the
  height falls).
For each stretch of edge: the transition's width, the layers in it, the drop in height per foot; a Section View
across the edge shows it as a profile. A planting area along a hard edge softens it in height: shown before and
after, and as it grows over the Timeline.

**Connectivity.** A corridor's narrowest width and its gaps; stepping stones; whether patches are joined by
loops or by one route; stream corridors wide enough for the floodplain and both banks with upland interior on
one side. Patches as points and gaps as links, a network per species group (the gap crossed differs); which
links a design breaks and which it makes.

**Change.** Forman's names for how a patch is altered: perforation (an opening inside: interior lost all
round), dissection (a path or drive through: two patches and a barrier), fragmentation (several pieces),
shrinkage (the edge trimmed back: least interior lost per acre), attrition (a small patch gone: a stepping
stone lost). Ridge names which one a clearing or a Linear is as it is drawn. The same acre cleared at a patch's
edge costs far less interior than in its middle. His larger rules: a few large patches, the main stream
corridors vegetated, the large patches connected, small bits of nature through the rest ("aggregate with
outliers").

**In the tool.** A shape readout while drawing; the same clearing compared in different places; "soften this
edge" (a straight boundary scalloped, with a few outlying clumps, for the designer to adjust); the network by
year over the Timeline. Ridge suggests and reports; it does not redraw an outline unasked.

## Where it lives in the IFC
No ecology entity in IFC 4.3; general slots fit, and most is not stored.
- **Stored (inputs and commitments):** a vernal pool, wetland or stream: `IfcGeographicElement` (arrives as
  context). A ring, buffer or patch committed to keeping: `IfcSpatialZone` (reservation). A rule and its limit:
  `IfcObjective` with `IfcMetric`. The source of a number: `IfcDocumentReference`. Habitat type and species
  group: `IfcClassificationReference`. A Linear's traffic class, a pool's survey ticks: `Ridge_*` property sets
  (declared in `profile.py`).
- **Not stored (worked out each time, like the soil layer cake):** patches, interior, shape, links, edge
  profiles, the before-and-after results.
- **Elsewhere:** the species-group table in the office library; existing cover and structure in the Ridge
  Points file (the IFC points to it).
- **In the panel:** pools, wetlands and streams come in through Context; the analysis and the rule checks are
  in the Bio tab.

## Methodology as built

*Moved to `docs/ARCHITECTURE.md` §5.11d on 16 Dec 2026, where it is kept current.*

## Numbers found so far (to check against clean copies before any goes in a table)
**Vernal pools** (Calhoun & Klemens 2002, Northeast): depression; envelope 0-100 ft; critical terrestrial
habitat 100-750 ft; under 25% of that developed. Pool ranking: biological value (a listed species, two or more
indicator species breeding, or 25+ egg masses: from a field survey) and habitat condition (75%+ of the envelope
and 50%+ of the 100-750 ft ring undeveloped: Ridge can work this out) give Tier I-III. Design rules: nothing
built, cleared or graded in the depression or envelope; no road over 5-10 cars an hour within 750 ft; sloped
(Cape Cod) curbs or none; box culverts 2 ft x 3 ft every 20 ft where a road must cross; stormwater basins 750 ft
away; swale side slopes gentler than 1:4; low-spill lighting within 750 ft. Distances behind 750 ft: spotted
salamander 386 ft mean, Jefferson salamander 477 ft mean (to about 2,050 ft), wood frog juveniles about
1,550 ft (the scan's figure was garbled: check).

**Roads and paths as barriers** (Forman & Alexander 1998): width and traffic decide; surface hardly matters.
Ground beetles and wolf spiders are stopped by 2.5 m; small mammals cross lightly used roads 6-15 m wide at
under a tenth of their usual movement; no width given for amphibians or large mammals (qualitative). Bird
disturbance bands are for highways (about 305 m at 10,000 vehicles a day, 810 m at 50,000, woodland): not for
a driveway. Crossings: amphibian tunnels 30-100 cm wide; large-mammal underpasses 8-30 m wide, 2.5 m high.
So: barrier strength by animal size (tiny, small, large), and a traffic setting on a Linear (cars an hour).

**Shrubland (young forest) birds, New England** (Roberts & King 2017; NRCS CEAP 2017; UNH Good Forestry):
several species use openings of about 0.23 ha (0.6 ac) or less; indigo bunting about 0.56 ha, prairie warbler
about 1.1 ha; openings under 1 ha miss the more area-sensitive species; an effective patch "probably exceeds
2 1/2 acres". These birds are habitat specialists, not edge species. A clearing can therefore be a gain for
this group while a loss for forest-interior birds: Ridge should say both.

**Forest-interior birds**: Mass Audubon / Audubon Vermont focal species guidance is to maximize forest
interior and minimize straight linear openings (wood thrush, scarlet tanager, black-throated blue and green
warblers). Area figures found so far are from Wisconsin (wood thrush 20 ac, scarlet tanager 40 ac, ovenbird
80 ac for a 50% chance of breeding): **not New England; a regional source is still needed.**

**Edge depth**: tens of metres for light and wind; in the northeastern US about 23% of forest is within 30 m
of an edge; bird responses differ by group (specialists down toward an edge, many generalists up). Several
depths, each with its source, not one.

**Streams and wetlands** (Vermont Fish & Wildlife; UNH): about 100 ft of natural vegetation from the top of
bank serves many stream functions; over 500 ft may be needed for most birds. Turtles and frogs use upland far
from water: Blanding's turtle 30-500 m between pools and over 1,000 m for nesting females; wood frogs to
about 1,100 m for populations to stay connected.

## More from the point cloud (a contract change for the Ridge Points thread)
Cover by height band per cell; how evenly foliage is spread across the bands; canopy gaps and their sizes;
evergreen or deciduous where flown leaf-off; the edge profile along each patch boundary.

## Order
1. Cover map with layers; patches; the Clearing readout. In parallel: vernal pool rings and their rule check.
2. Edges, in plan and in section.
3. Barriers from Linears and hardscape; crossings.
4. The species-group table.

## Open
- Forman's own figures for patch shape, edge width and corridor width (*Land Mosaics* 1995; Dramstad, Olson &
  Forman 1996): Fen owns the book; scans or pasted passages to come. Klemens, *Nature in Fragments* (2005). These
  replace the corridor rating's starting figures (Methodology 5).
- A New England source for forest-interior area needs; grassland birds; the Maine vernal pool forestry
  guidelines (the file would not load).
- What Fen can gather: point clouds about 1 km beyond the property; the state's wetlands, streams and vernal
  pool layers; roads with their class.

## Sources
- Forman & Alexander 1998, Roads and their major ecological effects (leg.mn.gov copy).
- Calhoun & Klemens 2002, Best Development Practices (Exhibit B, Connecticut Siting Council petition 1221).
- Calhoun, Miller & Klemens 2005 (library.wcs.org PUB12344).
- Roberts & King 2017, J. Wildlife Management 81(7) (research.fs.usda.gov/treesearch/54739); NRCS CEAP 2017.
- UNH Good Forestry in the Granite State 6.6 and 4.3; UNH wetland buffers presentation.
- Mass Audubon / Audubon Vermont focal bird guides (mass.gov; vt.audubon.org).
- Vermont Fish & Wildlife, Riparian Habitat (Landowner's Guide 14).
- Forest edges in the northeastern US (repository.library.noaa.gov/view/noaa/57185).
- USDA National Agroforestry Center, Conservation Buffers guide 2.9, Corridor width (fs.usda.gov/nac/buffers).
- Forman & Godron 1986 (line, strip and stream corridors), as summarized in McGarigal's FRAGSTATS documentation.
- Wisconsin area-sensitive songbirds table (search.library.wisc.edu) - not regional.
