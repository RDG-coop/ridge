# Hardscape: paths, roads, patios and curbs with real thickness

Design for 0.12 (261123), from Fen's notes and answers of 261123. **Built in 0.12.0** with Fen's
answers to §8: no fixed kinds (a Linear or an Area, named freely); IFC's material layers; width
from the cross-section by station by default; inches for thickness and offset, feet for widths; the
starter material set. Curbs and edging are layers or pieces of their own for now (IfcKerb later).

What Fen asked for: a **Hardscape** section under Point Clouds, before Planting. Items are drawn on
the armatures already there (a Linear or an Area of the grading) or on their own lines. Each has a
thickness (into the ground), a base width (from the Linear's cross-section and stations by default),
a vertical offset and units. They are **real volumes**: a 6" asphalt road with a 1" offset stands 1"
above the terrain with 5" below it. Linear and Area hardscape, on the same stations. Materials, with
textures at true scale.

Agreed already (261123): the terrain stays the finished grade; the terrain is cut under hardscape
(on by default), which also stops Blender flickering where the two meet; contours come from the
finished grade; single plants and Planting Areas follow later (0.13).

---

## 1. Names (Civil 3D and IFC first)

| Here | Civil 3D | IFC 4.3 | What it is |
|---|---|---|---|
| **Hardscape** (the section) | corridor / feature lines / pavement structure | `IfcPavement`, `IfcCourse`, `IfcKerb` | built surfaces |
| **Linear hardscape** | corridor (a road, a path) | `IfcPavement` along an `IfcAlignment` | follows a line, a width either side |
| **Area hardscape** | feature line pad / grading | `IfcPavement` (or `IfcSlab` for a deck later) | fills an outline |
| **Curb / edging** | subassembly (curb) | `IfcKerb` | a narrow linear piece, its own height |
| **Layers** (surface, base, subbase) | pavement structure / subassembly layers | `IfcCourse` (PAVEMENT, BASE_COURSE … via `IfcMaterialLayerSet`) | what it is built of, top down |
| **Offset** | vertical offset | — | the top above the finished grade (0 by default) |
| **Excavation** | "datum" surface | `IfcEarthworksCut` | the ground dug out for it, in the earthworks |

## 2. What an item is

- **Kind**: Path, Road, Patio (Area), Curb, Edging. Kind sets the IFC class (Path, Road, Patio:
  `IfcPavement`, RIGID or FLEXIBLE from the surface material; Curb, Edging: `IfcKerb`) and its
  starting layers (§4).
- **Follows**: a Linear (L1 …) or an Area (A1 …) of the grading, by its id, or **its own line or
  outline** drawn in the Hardscape layer (QGIS) or collection (Blender). On a Linear it uses that
  Linear's stations; the stations list is the same one (a separate set of hardscape stations is
  left for later, as Fen said).
- **Width** (Linear only): *From the cross-section* (the Linear's base width at each station, so it
  narrows and widens with it) or a number. **Side**: centred, or left / right of the line (a curb on
  one edge of a path).
- **Offset**: the top above the finished grade, in inches (0 default).
- **Layers**: a short list, top down, each a material and a thickness in inches.
- **Cut the terrain** (on by default): the ground under it is dug out to the bottom of its layers;
  the excavation is counted in Cut and Fill ("Hardscape excavation" row).

Stored as Ridge properties on the element (`Ridge_Hardscape`), like an Area's: the parameters are
the record; the solid is worked out from them at Refresh (derived data one way).

## 3. Geometry

- **Top**: the finished grade under its footprint, plus the offset (sampled at the terrain's own
  points and along the edges, so it follows the ground exactly).
- **Solid**: a closed triangulated solid (`IfcTriangulatedFaceSet`, closed) from the top down
  through each layer: one solid per layer (`IfcCourse`), aggregated under the `IfcPavement`
  (`IfcRelAggregates`), each with its material. Viewers that know nothing of Ridge show the real
  build-up.
  - Why not `IfcSectionedSolidHorizontal`: its top would follow the alignment's profile, not the
    ground across the path; Ridge's paths follow the ground. Written later as an extra
    representation when there is a profile (Heights: Profile), if useful.
- **Footprint**: a polygon (FootPrint representation), for QGIS and plan drawings.

## 4. Starting layers and materials

| Kind | Layers (top down) |
|---|---|
| Path | Stone dust 3", Gravel base 4" |
| Road | Asphalt 3", Gravel base 8" |
| Patio | Pavers 2 3/8", Bedding sand 1", Gravel base 6" |
| Curb | Concrete 6" wide × 18" deep, offset 6" |
| Edging | Steel ¼" wide × 4" deep, offset 1" |

Materials (a starter library, `IfcMaterial` with a category and a colour; more can be added):
concrete, asphalt, pavers, stone dust, gravel, bedding sand, wood decking, steel. In Blender each
is a material with procedural textures in true feet (a paver is 4"×8" whatever the size of the
patio), mapped by world position, so neighbouring pieces line up. In QGIS each material is a
colour and hatch on the footprint.

## 5. Terrain and display

- The **terrain stays the finished grade** (no change to the tiles).
- **Blender**: the terrain is cut out under every hardscape footprint (as round graded tiles,
  exactly, with the seam following the hardscape's edge), and the solid fills the hole. Nothing
  sits on top of anything, so nothing flickers, with or without "Cut the terrain".
- **Cut the terrain** only decides the **earthworks**: the excavation (footprint × depth below the
  finished grade) is added to the cut, per item and in the totals.
- **Contours**: from the finished grade (as now), so a path at grade doesn't disturb them.

## 6. Panel (both apps)

- **Hardscape** section (between Point Clouds and Planting): the shared list (icon by kind, eye,
  time, ID H1 …, name), + menu: Linear hardscape, Area hardscape, Curb, From a Linear / Area…
- Options of the picked item, in the split layout: Kind; Follows; Width; Side; Offset; Layers (a
  small table: material dropdown, thickness); Cut the terrain; Advanced (last): sampling spacing.
- QGIS layers: "Hardscape" polygons (footprints, styled by surface material) and "Hardscape lines"
  (their own lines). Blender collection "Hardscape" (already there) holds the solids.

## 7. Tests (written first)

Volumes of a straight path on flat ground (area × depth, exactly); a path on a slope follows it;
width from a Linear's cross-section changes at a station; offset 1" on a 6" road: 1" above, 5"
below; the terrain cut out under it in Blender with no overlap and no hole; excavation in the
earthworks; IFC classes, aggregation and materials valid (schema and buildingSMART's rules).

## 8. Questions for Fen (recommendation first)

1. **Kinds**: Path, Road, Patio, Curb, Edging enough to start? (Steps and walls later, as objects.)
2. **Layers per item** (recommended), or one thickness only for now?
3. **Width from the cross-section** by default for a Linear's hardscape (recommended), or the
   Linear's full width including its side slopes?
4. **Offset and thicknesses in inches** (recommended), lengths and widths in feet?
5. **Materials**: the starter list above, with procedural textures (recommended; no image files to
   carry), or do you have texture images you'd like used?
