# Brief: the point cloud object finder (a QGIS plugin), from Ridge's side

*Ridge, 5 Dec 2026. For the thread building the new plugin.*

## What Ridge wants

RDG wants a separate QGIS plugin that finds **individual trees** (and later **buildings**) in a lidar
point cloud. It is separate so Ridge does not grow heavy: the plugin does the finding, and Ridge only
brings in what it writes. The plugin must work on any point cloud layer in QGIS, whether Ridge
brought it in or not, and must work without Ridge installed.

The handoff is **ordinary files that any QGIS user can open**. Neither plugin imports the other's code
or knows how the other works inside.

## What the plugin writes for trees

**1. The point cloud, labelled** (LAZ or COPC, beside the source; never overwrite the source).
- Each point keeps its class (ASPRS codes: 2 ground, 3–5 vegetation, 6 building).
- An extra dimension `TreeID` (integer; 0 = not a tree) gives the tree each point belongs to.
- Ridge uses this to show and colour the trees, and later to draw real crown shapes in sections.

**2. A tree table: one point per tree** (a GeoPackage layer named `trees`, point geometry at the trunk).

| Field | Type | Meaning |
|---|---|---|
| `tree_id` | integer | The same number as `TreeID` in the point cloud |
| `ground_z` | real | Ground elevation at the trunk |
| `height` | real | Ground to the highest point |
| `canopy_width` | real | Average crown spread (diameter) |
| `canopy_width_max`, `canopy_width_min` | real | Longest and shortest spread (optional) |
| `crown_base` | real | Height above ground where the crown starts (lowest branches) |
| `confidence` | real 0–1 | How sure the plugin is that this is one whole tree |
| `trunk_found` | text | `stem` (a trunk was seen in the points) or `under_top` (placed under the crown's highest point) |
| `source` | text | The point cloud file it came from |

**3. Crown outlines** (optional; a GeoPackage layer named `crowns`, polygons, same `tree_id`).

Why the plugin, not Ridge, works out the trunk, height and width: the plugin has already grouped the
points, so these numbers cost it almost nothing. Ridge would have to read every point again, which is
slow on large scans and not possible in Ridge's Blender side.

## Units and coordinates (Ridge is strict about these)

- The layers use the **same CRS as the scan**, written into the GeoPackage. RDG's sites are in
  **EPSG:6590** (US survey feet), but the plugin must not assume that.
- Heights and widths are in the **CRS's own vertical and horizontal units**, and the plugin says which
  (a `units` entry in the GeoPackage's metadata, or in each layer's description: "US survey feet").
  Never a bare number with no unit.

## Things to know about the data

- **State lidar** (USGS 3DEP and state programs) is often thin (about 2 points per square metre) and
  often flown leaf-off. Conifers show well, bare deciduous trees poorly, and trunks are rarely seen, so
  most trees will be `under_top`.
- **Drone and terrestrial scans** are denser; trunks are often found (`stem`).
- **Open-grown trees** (yards, campuses, hedgerows) come out well. **Dense woods** merge and split
  crowns, and understory trees are mostly missed; `confidence` should show this.
- Species cannot be read from lidar alone. The plugin does not guess species.

## Suggested methods (look for existing components first)

- Ground: PDAL's SMRF, or the classes the scan already has. Ridge already uses PDAL; see
  `ridge_core/pdaltools.py` for how Ridge finds PDAL on a Mac (Homebrew) and in QGIS.
- Trees: a canopy height model (surface minus ground), treetops as its high points, crowns grown
  outward until they meet (watershed or Dalponte). Check PDAL's own tree filter and PyCrown before
  writing new code.
- AI 3D segmentation (ForAINet, SegmentAnyTree) is a later option; it needs a strong graphics card.
- Settings with a preview: minimum tree height, crown size, and how readily it splits merged crowns.

## Buildings (second step)

A GeoPackage layer `buildings`: footprint polygons with `building_id`, `ground_z`, `roof_z` (highest)
and `eave_z` (typical roof edge), and the same units rule. Use class 6 points when the scan has them;
otherwise find roof planes.

## What Ridge will do with it (Ridge's side, built separately)

- **"Bring in trees from a layer"** (Point Clouds or Planting): each row of `trees` becomes an
  **Existing** plant of type Tree, species "Unknown", at the trunk point and ground elevation, with its
  height, canopy width and crown base. It is marked "from the scan" (with `tree_id`, `confidence` and the
  source file), so low-confidence trees can be shown for checking. This works like Ridge's existing
  LandFX import of existing trees.
- Bringing the same layer in again updates the trees that came from it, matched by `tree_id` and source.
  It never touches trees the designer has edited or added, and it says what it skipped.
- Buildings come in through Ridge's existing context import, as context objects with height.
- Blender gets all of this through the IFC; the plugin is QGIS only.

## Working principles (Fen's, the same as Ridge's)

- Plain-language status text.
- Never fail silently: say what was skipped and why.
- Real progress for long runs.
- A test that reproduces every bug before it is fixed.
- Ask Fen before big design changes, with options and a recommendation.
- Fen tests on a Mac (QGIS 4.2.3, Python 3.12) and installs plugins from zips.
