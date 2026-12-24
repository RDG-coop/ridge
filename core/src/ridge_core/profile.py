"""The Ridge Profile: every custom property set Ridge writes, declared in one place.

Ridge uses standard IFC entities and property sets wherever they fit, and ``Ridge_*``
property sets only where nothing standard does (goal 4). This table is the record of those
sets: which entities carry them, what each property holds, and whether it is **authored**
(set by the designer, editable anywhere) or **derived** (worked out by Ridge, regenerated,
never to be edited by hand).

It does three jobs:

* documentation for people and for other software (``write_templates`` saves it as standard
  IfcPropertySetTemplates in an IFC project library, which Bonsai and other tools can load to
  show the properties with their names and descriptions);
* a check: the tests build projects and fail if Ridge writes a ``Ridge_*`` property that is
  not declared here, so the table cannot fall behind the code;
* the starting point for the IDS file (ARCHITECTURE §5.1), which validates files coming
  back from other software.

To add a property: write it in the code, declare it here, and the tests pass again.
"""

from __future__ import annotations

from dataclasses import dataclass

AUTHORED, DERIVED = "authored", "derived"

# Python type -> IFC measure for a property template
_MEASURE = {"str": "IfcText", "id": "IfcIdentifier", "float": "IfcReal", "int": "IfcInteger", "bool": "IfcBoolean"}


@dataclass(frozen=True)
class Prop:
    name: str
    type: str  # "str", "id", "float", "int", "bool"
    role: str  # AUTHORED or DERIVED
    about: str


@dataclass(frozen=True)
class Pset:
    name: str
    applies_to: tuple  # IFC classes that carry it
    about: str
    props: tuple = ()
    open: str = ""  # non-empty: the property names are not fixed; this says what they are


def _p(name, type_, role, about):
    return Prop(name, type_, role, about)


PSETS = (
    Pset(
        "Ridge_Project",
        ("IfcProject",),
        "What Ridge needs to know about the file itself.",
        (
            _p("RidgeVersion", "str", DERIVED, "The Ridge version that last wrote the file"),
            _p("ClearingsOff", "str", AUTHORED, "0.105.23: JSON, the iterations in which no clearing clears"),
            _p(
                "ClearingLabelsOff",
                "bool",
                AUTHORED,
                "0.105.48: the clearings' labels (a banana's months and hours) not drawn",
            ),
            _p("DrawOrder", "str", AUTHORED, "0.105.26: JSON, the major elements' draw order, bottom to top"),
            _p("Vehicles", "str", AUTHORED, "0.105.29: JSON, Lib › Vehicles: each one's name and lengths"),
            _p(
                "ContextRasters",
                "str",
                AUTHORED,
                "0.105.28: JSON, the QGIS raster layers draped on the ground: "
                "each one's name, its picture's file in Ridge Files and the rectangle it covers",
            ),
            _p("FormatVersion", "int", DERIVED, "The Ridge file format (see project.FORMAT_VERSION)"),
            _p(
                "StandardAssemblies",
                "str",
                DERIVED,
                "0.105.42: which of Ridge's standard sets of assemblies the "
                "project has been given (once: one deleted since stays deleted)",
            ),
            _p("EPSG", "int", AUTHORED, "EPSG code of the project CRS (also on the IfcProjectedCRS)"),
            _p(
                "OfficeCrs",
                "str",
                AUTHORED,
                "EPSG code CAD work is in (0.43, ridge_core.officecrs); empty: the project's",
            ),
            _p(
                "WorkArea",
                "str",
                AUTHORED,
                "0.43's one work area (ridge_core.workarea): a polygon's WKT, local; read as the first of "
                "Ridge_WorkAreas",
            ),
            _p(
                "GroundFrom",
                "str",
                AUTHORED,
                "How graded ground was built in 0.75 to 0.79: tiles or design surfaces. No longer read "
                "(0.80.0: Tiles the only way)",
            ),
            _p(
                "HardscapeFaces",
                "id",
                AUTHORED,
                "How hardscape bodies are made: ngons (each flat part one face, IfcPolygonalFaceSet) or triangles "
                "(0.78.0)",
            ),
            _p(
                "PanelTolerance",
                "float",
                AUTHORED,
                "How closely paving and the design surfaces under it follow the design, in inches (0.78.0)",
            ),
            _p(
                "ContourSnap",
                "float",
                AUTHORED,
                "How far below each level contours are traced, so ground lying at a level (a flat at 1044.00) is "
                "wrapped by its contour, not grazed (0.77.0, Advanced (Terrain); ridge_core.contours.snap)",
            ),
            _p(
                "BaselineContours",
                "str",
                AUTHORED,
                "The existing contours new ones are measured from and tied into: empty (the From terrain's own) or "
                "tin:<GlobalId> (a survey's own lines: a TIN operation whose break lines are contours); 0.88.0, "
                "ridge_core.baseline",
            ),
            _p(
                "OfficeFit",
                "str",
                DERIVED,
                "JSON: the conversion to OfficeCrs fitted over the site, and its worst error",
            ),
            _p(
                "CarbonFactors",
                "str",
                AUTHORED,
                "JSON {material: {low, typical, high, density, stored, source}}: "
                "this project's own carbon figures, before Carbon Conscience's (0.28)",
            ),
            _p("SoilBlend", "float", AUTHORED, "The width over which one soil unit turns into the next (0.27.3)"),
            _p(
                "SoilColours",
                "str",
                AUTHORED,
                "The project's own colors for the soils' key, JSON {name: "
                '"#rrggbb"} (0.31): horizons, fill, rock, the water table, the crossing lines',
            ),
            _p(
                "GroundTreatment",
                "str",
                AUTHORED,
                "JSON {plant type: {assembly, radius}}: the ground treated "
                "round each plant of a type unless its species or the plant says otherwise (0.26)",
            ),
            _p(
                "ElevationColours",
                "str",
                AUTHORED,
                "JSON list of five colors, lowest ground to highest: the "
                "terrain colored by its elevation (0.26); absent: Ridge's own",
            ),
            _p("TileSize", "float", AUTHORED, "Side of a terrain tile, project units"),
            _p("CoordinateDecimals", "int", DERIVED, "Coordinates are stored rounded to this many decimals"),
            _p(
                "Hidden",
                "str",
                AUTHORED,
                "Before 0.23.2: JSON list of what is hidden in both apps' lists. Read, and moved to Ridge_Hidden",
            ),
        ),
    ),
    Pset(
        "Ridge_Assembly",
        ("IfcPavementType", "IfcGeographicElementType"),
        "An assembly: a named build-up of material layers (the type's IfcMaterialLayerSet) shared by what "
        "is typed by it (0.26; ridge_core.assemblies).",
        (
            _p("Use", "str", AUTHORED, "hardscape or planting"),
            _p("Source", "str", AUTHORED, "office when it came from, or was pushed to, the office library"),
            _p("OfficeUpdated", "str", AUTHORED, "The office library's stamp of the copy it matches"),
            _p("Changed", "bool", AUTHORED, "Edited here since it matched the office library's"),
        ),
    ),
    Pset(
        "Ridge_GroundTreatment",
        ("IfcGeographicElementType", "IfcGeographicElement"),
        "The ground treated round a plant (a mulch ring): on a species for all its plants, or on one plant "
        "(0.26). A plant type's is Ridge_Project.GroundTreatment.",
        (
            _p("Assembly", "str", AUTHORED, "A planting assembly's name; (none) for no ring"),
            _p("Radius", "float", AUTHORED, "The ring's radius, project units"),
        ),
    ),
    Pset(
        "Ridge_Materials",
        ("IfcProject",),
        "Materials' looks the project set (0.44, ridge_core.materials): display only.",
        open="One property per material, named by it, holding JSON {color, pattern, size (feet a repeat), picture "
        "(a file in the office library's Materials folder), category}. Authored. One each so changes merge.",
    ),
    Pset(
        "Ridge_HardscapeMerge",
        ("IfcProject",),
        "Hardscapes meeting at seams (0.46, ridge_core.seams).",
        (
            _p("On", "bool", AUTHORED, "Merge where they meet"),
            _p("Distance", "float", AUTHORED, "How far apart two can be and still meet, feet"),
        ),
    ),
    Pset(
        "Ridge_LinkedModel",
        ("IfcBuilding",),
        "An architect's IFC linked as a building (0.46, ridge_core.linked): read from their file, never copied.",
        (
            _p("FileName", "str", DERIVED, "Its file's name"),
            _p("RelativePath", "str", AUTHORED, "Where its file is, from the project's folder"),
            _p("ShiftX", "float", AUTHORED, "Moved east as a whole (project units)"),
            _p("ShiftY", "float", AUTHORED, "Moved north as a whole (project units)"),
            _p("ShiftZ", "float", AUTHORED, "Moved up as a whole (project units)"),
            _p("Scale", "float", AUTHORED, "Made bigger or smaller about its own origin (1: as their file has it)"),
            _p("Rotation", "float", AUTHORED, "Turned about the project's center, degrees anticlockwise"),
            _p("Hidden", "str", AUTHORED, "JSON: its layers hidden here"),
            _p("Removed", "str", AUTHORED, "0.105.35: JSON, the GlobalIds in its file of the parts taken out here"),
            _p("Shown", "str", AUTHORED, "JSON: its layers hidden in their file and shown here"),
            _p("Skip", "str", AUTHORED, "JSON: its elements brought in as Ridge's own (0.94.0 Import), not drawn"),
        ),
    ),
    Pset(
        "Ridge_Imported",
        ("IfcGeographicElement", "IfcBuilding"),
        "Brought in from an outside IFC (0.94.0, ridge_core.ifcimport): a plant made from one of its elements, or "
        "the linked model the rest of it is drawn from.",
        (
            _p("File", "str", DERIVED, "The outside file's name"),
            _p("SourceId", "str", DERIVED, "The element's GlobalId in that file (empty for the linked model)"),
            _p("Category", "str", DERIVED, "Its IFC class there"),
            _p("Said", "str", DERIVED, "JSON: the import's report (on the linked model)"),
        ),
    ),
    Pset(
        "Ridge_Habitat",
        ("IfcProject",),
        "Habitat pattern's settings (0.47, ridge_core.habitat); what it works out is never stored.",
        (
            _p("EdgeDepth", "float", AUTHORED, "How far from an edge interior begins, feet"),
            _p("Years", "float", AUTHORED, "Years after a phase the cover is worked out at"),
            _p("Gap", "float", AUTHORED, "Canopy gaps narrower than this are closed, feet"),
            _p("Reach", "float", AUTHORED, "Patches this near are linked by a corridor, feet"),
            _p("CorridorWidth", "float", AUTHORED, "A corridor's width as drawn and measured, feet"),
            _p("PoolLayer", "str", AUTHORED, "The context layer holding the vernal pools"),
            _p("CanopyHeight", "float", AUTHORED, "Trees at least this tall are canopy, feet"),
        ),
    ),
    Pset(
        "Ridge_ContextBelow",
        ("IfcProject",),
        "Context layers and linked drawings drawn beneath the design (0.45, ridge_core.beneath): display only.",
        (
            _p("NotBelow", "str", AUTHORED, "JSON: the layers ('context:<name>', 'cad:<guid>') NOT kept beneath"),
            _p("Above", "str", AUTHORED, "0.105.23: JSON, the layers always shown above everything"),
            _p("Resample", "str", AUTHORED, "0.105.23: JSON {layer: how often its lines get a point on the ground}"),
        ),
    ),
    Pset(
        "Ridge_WorkAreas",
        ("IfcProject",),
        "The work areas (0.44, ridge_core.workarea): display only.",
        open="One property per work area, named by its id, holding JSON {name, wkt (local coordinates)}, and Active: "
        "the id of the one used (empty: none). Authored. One each so that two people's work areas merge.",
    ),
    Pset(
        "Ridge_Plans",
        ("IfcProject",),
        "The plans (0.71.0, ridge_core.plans): display only.",
        open="One property per plan, named by its id, holding JSON {name, wkt (local coordinates), elevation (true, "
        "project units), depth}, and Active: the id of the one cutting (empty: none). Authored. One each so that two "
        "people's plans merge.",
    ),
    Pset(
        "Ridge_Textures",
        ("IfcProject",),
        "Where the photo-real textures are used (0.95.0, ridge_core.textures); the textures themselves are in the "
        "office library's Textures folder, never in the IFC.",
        (
            _p(
                "Terrain",
                "str",
                AUTHORED,
                "The terrain's look: a texture's key, 'material:<name>' (a material of "
                "the .blend's own, 0.96.0), 'season', or empty (plain)",
            ),
            _p(
                "TerrainMaterial",
                "str",
                AUTHORED,
                "The terrain's material last chosen (0.96.0): back when Texture is Material again",
            ),
            _p(
                "AntiTiling",
                "bool",
                AUTHORED,
                "Ridge's textures with their repeats broken up (0.96.0; on unless false)",
            ),
            _p("Hardscape", "str", AUTHORED, "JSON: {hardscape GlobalId: texture key}"),
            _p("PlantingAreas", "str", AUTHORED, "JSON: {planting area GlobalId: texture key}"),
            _p("GreenUp", "str", AUTHORED, "By the season: the lawn's look from (MMDD)"),
            _p("LeafFall", "str", AUTHORED, "By the season: the leaf litter's look from (MMDD)"),
            _p("Dormant", "str", AUTHORED, "By the season: the dormant grass's look from (MMDD)"),
            _p("Thaw", "str", AUTHORED, "By the season: the thaw's (mud) look from (MMDD)"),
            _p("GreenUpLook", "str", AUTHORED, "By the season: the texture from green-up"),
            _p("LeafFallLook", "str", AUTHORED, "By the season: the texture from leaf fall"),
            _p("DormantLook", "str", AUTHORED, "By the season: the texture from dormancy"),
            _p("ThawLook", "str", AUTHORED, "By the season: the texture from the thaw"),
        ),
    ),
    Pset(
        "Ridge_Snow",
        ("IfcProject",),
        "Snow on the ground (0.95.0, ridge_core.snow): its settings and the site's typical winter.",
        (
            _p("On", "bool", AUTHORED, "Snow worked out and drawn for the season's day"),
            _p("Source", "str", AUTHORED, "Where the winter comes from: 'daymet' or 'typed'"),
            _p("Climate", "str", DERIVED, "JSON: Daymet's median snow water equivalent (mm), each day of the year"),
            _p("FirstSnow", "str", AUTHORED, "Typed in: the first snow, MMDD"),
            _p("Melt", "str", AUTHORED, "Typed in: melted by, MMDD"),
            _p("PeakDepth", "float", AUTHORED, "Typed in: the deepest snow in midwinter (inches)"),
            _p("PileHeight", "float", AUTHORED, "The cleared snow's piles at most this high (ft, 3 to 5)"),
            _p("PileWhere", "str", AUTHORED, "'beside' each hardscape, or on the 'areas' drawn"),
            _p("PileAreas", "str", AUTHORED, "JSON: the pile areas drawn (WKT, local coordinates)"),
            _p("WindFrom", "float", AUTHORED, "The prevailing winter wind comes from (degrees: north 0, east 90)"),
            _p("PlantsFrom", "float", AUTHORED, "The plants show their snow from this deep on open ground (inches)"),
            _p("PlantsRidge", "bool", AUTHORED, "Plants with no model for snow are given Ridge's own"),
        ),
    ),
    Pset(
        "Ridge_Wind",
        ("IfcProject",),
        "Wind (0.103.0, ridge_core.wind, windstudy): the station whose hourly record is used, its years, the site's "
        "roughness and the studies. The record, the cases and the results are in the cache folder, never here.",
        (
            _p("Station", "str", AUTHORED, "NOAA's station (USAF and WBAN numbers, as its files are named)"),
            _p("StationName", "str", AUTHORED, "The station's name, as NOAA gives it"),
            _p("FirstYear", "int", AUTHORED, "The station's record read from this year"),
            _p("LastYear", "int", AUTHORED, "... to this year"),
            _p("Roughness", "str", AUTHORED, "The site's roughness: open, scattered, suburban or woods"),
            _p("Studies", "str", AUTHORED, "JSON: the studies [{id, Name, Season, Detail, HeightFt, Directions}]"),
        ),
    ),
    Pset(
        "Ridge_Ponds",
        ("IfcProject",),
        "The ponds whose water is worked out (0.95.0, ridge_core.water).",
        open="One property per pond, named by its id, holding JSON {name, wkt (local coordinates), by (storm or "
        "level), level (true elevation), outlet (none, orifice or weir), invert (true elevation), size}. Authored.",
    ),
    Pset(
        "Ridge_InputUnits",
        ("IfcProject",),
        "How each length field is typed: the project's unit or inches / centimetres (0.56.5, inputunits).",
        open="One property per field, named by its key, holding 'in' or 'cm' (absent: the project's unit). Authored. "
        "One each so that two people's choices merge.",
    ),
    Pset(
        "Ridge_Hidden",
        ("IfcProject",),
        "What is hidden in both apps' lists, the same in both (0.18).",
        open="One property per hidden item, named 'list:id', true. Authored. One each so that two people "
        "hiding different things never change the same value (0.23.2).",
    ),
    Pset(
        "Ridge_Chunk",
        ("IfcGroup",),
        "Marks a chunk's group.",
        (_p("Key", "id", DERIVED, "The chunk (project.Chunk)"),),
    ),
    Pset(
        "Ridge_Phase",
        ("IfcTask",),
        "A phase: an IfcTask in the 'Ridge phases' work schedule.",
        (
            _p("Start", "id", AUTHORED, "'survey' (the project DEM) or the id of the earlier phase it starts from"),
            _p("Base", "id", DERIVED, "Id of the phase's Base iteration"),
            _p("Order", "float", AUTHORED, "Place in the phase list"),
        ),
    ),
    Pset(
        "Ridge_PhaseSchedule",
        ("IfcWorkSchedule",),
        "On the 'Ridge phases' schedule.",
        (_p("Current", "id", AUTHORED, "The phase marked as current conditions"),),
    ),
    Pset(
        "Ridge_State",
        ("IfcGroup",),
        "An iteration: an IfcGroup with ObjectType RidgeDesignState.",
        (
            _p("Id", "id", DERIVED, "Permanent id (renaming an iteration never changes it)"),
            _p("Parent", "id", AUTHORED, "Id of the iteration this iteration builds on ('' for a Base)"),
            _p("Phase", "id", DERIVED, "Id of the phase the iteration belongs to"),
            _p("Order", "float", AUTHORED, "Place in the iteration list"),
            _p("Empty", "bool", AUTHORED, "Started [Empty]: none of its phase's own elements unless added in it"),
            _p("Signature", "str", DERIVED, "Fingerprint of the inputs its terrain was last built from"),
        ),
    ),
    Pset(
        "Ridge_Hardscape",
        ("IfcPavement", "IfcStair"),
        "A hardscape (0.12): a Linear or an Area of paving with IFC material layers (IfcMaterialLayerSet).",
        (
            _p("RidgeKind", "id", DERIVED, "'hardscape'"),
            _p("Id", "id", DERIVED, "Its short id (H1, H2 …), the same in an iteration's copy"),
            _p("Shape", "id", AUTHORED, "'Alignment' (follows a line) or 'Area' (fills an outline)"),
            _p(
                "BodyKey",
                "str",
                DERIVED,
                "The key of the Body and FootPrint as last written: the same key, nothing is written again (0.50)",
            ),
            _p(
                "Follows",
                "id",
                AUTHORED,
                "The id of the Alignment or Area it follows (L1, A1), or '' for its own line",
            ),
            _p(
                "Width", "float", AUTHORED, "Width, feet; 0: the Alignment's cross-section base width at each station"
            ),
            _p("Side", "id", AUTHORED, "'centre', 'left' or 'right' of the line"),
            _p("Offset", "float", AUTHORED, "Its top above the finished grade, inches"),
            _p("CutTerrain", "bool", AUTHORED, "The ground under it dug out to its bottom (earthworks)"),
            _p("Spacing", "float", AUTHORED, "How closely its top follows the ground, feet"),
            _p("ShowPanels", "bool", AUTHORED, "Its panel lines drawn in plan (0.67.0)"),
            _p(
                "HoldsGround",
                "str",
                AUTHORED,
                "Where a later operation graded over it: 'wall' (its ground put back, a retaining wall along the "
                "step; 0.105.16), 'holds' (put back, a step; 0.89.0) or 'bends'. True and False from before",
            ),
            _p("GradedOver", "str", DERIVED, "What graded over it at each iteration's last regrade, JSON (0.89.0)"),
            _p("Stations", "str", AUTHORED, "JSON [{key, station ft, width ft, offset in}] along its line (0.18)"),
            _p("Rise", "float", AUTHORED, "Stairs (0.46): the highest riser, inches"),
            _p("Run", "float", AUTHORED, "Stairs: the shortest run, inches"),
            _p("Depth", "float", AUTHORED, "Stairs: how far the structure goes below a riser's bottom, inches"),
            _p("TopElevation", "float", AUTHORED, "Stairs: the top's elevation (true; 0: the ground at its end)"),
            _p("FromStation", "id", AUTHORED, "Stairs in an Alignment: the station they start at (its key)"),
            _p("ToStation", "id", AUTHORED, "Stairs in an Alignment: the station they end at (its key)"),
        ),
    ),
    Pset(
        "Ridge_PlantingArea",
        ("IfcGeographicElement",),
        "A Planting Area (0.14): grass, groundcover or a mix of plants scattered over an outline or a painted "
        "grid. Only the area is stored; Ridge Core chooses the plants' places from its seed.",
        (
            _p("RidgeKind", "id", DERIVED, "'planting_area'"),
            _p("Id", "id", DERIVED, "Its short id (P1, P2 …), the same in an iteration's copy"),
            _p(
                "Mode",
                "id",
                AUTHORED,
                "'outline' (in or out, with an edge feather) or 'painted' (its grid's weights)",
            ),
            _p("Level", "id", AUTHORED, "'draft' (grass blades), 'simple' or 'complex' (its plant mix)"),
            _p("Density", "float", AUTHORED, "Plants per square foot"),
            _p("MinSpacing", "float", AUTHORED, "Feet between plants at least (0: half the average spacing)"),
            _p("SizeVariation", "float", AUTHORED, "Each plant's size varies by up to this, percent"),
            _p("EdgeFeather", "float", AUTHORED, "Feet over which an outline fades out at its edge"),
            _p("EdgeFeatherSide", "id", AUTHORED, "'inside' (fades inside the edge) or 'outside' (past it)"),
            _p("KeepClear", "bool", AUTHORED, "Plants stay off hardscape and tree canopies"),
            _p("Seed", "int", AUTHORED, "Where the plants fall: another seed, another scatter"),
            _p("BladeHeight", "float", AUTHORED, "A Draft blade's height, feet"),
            _p("BladeBase", "float", AUTHORED, "A Draft blade's width across its base, feet (0: 12% of its height)"),
            _p("BladeTilt", "float", AUTHORED, "A Draft blade's tilt off vertical at most, degrees"),
            _p("Mix", "str", AUTHORED, "JSON [{plant: its plant type's GlobalId, share: percent}]"),
            _p(
                "Grid",
                "str",
                AUTHORED,
                "JSON painted grid {cell, x0, y0 (project units), cols, rows, w: base64 bytes 0-255}",
            ),
            _p("Events", "str", AUTHORED, "JSON {phase id: Existing|New|Kill|Remove}: its status from that phase on"),
        ),
    ),
    Pset(
        "Ridge_StateOverrides",
        ("IfcProduct",),
        "What iterations say about an element.",
        open="One property per iteration, named by the iteration's id, holding that iteration's small JSON entry "
        "(vis, pos; for operations order, enabled, params). Authored.",
    ),
    Pset(
        "Ridge_Survey",
        ("IfcProject", "IfcAnnotation"),
        "A survey: on the IfcProject, the DEM the terrain comes from; on an IfcAnnotation, a point cloud.",
        (
            _p("RelativePath", "str", DERIVED, "The DEM, relative to the IFC"),
            _p("Path", "str", DERIVED, "Files before 0.8 only: the full path on one computer (removed on open)"),
            _p("FileName", "str", DERIVED, "The DEM's file name"),
            _p("SHA256", "str", DERIVED, "Fingerprint of the DEM's content"),
            _p("Window", "str", DERIVED, "JSON: the part of the DEM used (column, row, width, height)"),
            _p("GeoTransform", "str", DERIVED, "JSON: the DEM's GDAL geotransform"),
            _p("Tolerance", "float", AUTHORED, "Vertical tolerance of the simplified survey terrain"),
            _p("TileSize", "float", AUTHORED, "Tile size the survey terrain was built at"),
            _p("Date", "str", AUTHORED, "When the survey was flown or captured"),
            _p("RidgeKind", "id", DERIVED, "'PointCloud' on a point cloud survey"),
            _p("SurveyId", "id", DERIVED, "The point cloud element's GlobalId"),
            _p("Type", "str", AUTHORED, "Kind of survey"),
            _p("Note", "str", AUTHORED, "A note"),
            _p("Phase", "str", AUTHORED, "The phase the survey records"),
            _p("DesignBasis", "bool", AUTHORED, "Retired in 0.6.3 (phases replace it); kept when present"),
        ),
    ),
    Pset(
        "Ridge_PointCloud",
        ("IfcAnnotation",),
        "The file behind a point cloud survey.",
        (
            _p("RelativePath", "str", DERIVED, "The file, relative to the IFC"),
            _p("Path", "str", DERIVED, "Files before 0.8 only: the full path on one computer (removed on open)"),
            _p("FileName", "str", DERIVED, "Its name"),
            _p("Fingerprint", "str", DERIVED, "Fast fingerprint of its content (33 sampled blocks)"),
            _p("SizeBytes", "int", DERIVED, "File size"),
            _p("PointCount", "int", DERIVED, "Number of points"),
            _p("EPSG", "int", DERIVED, "EPSG code of the cloud's CRS (0 if unknown)"),
            _p("Bounds", "str", DERIVED, "JSON: [[min x, y, z], [max x, y, z]] in the CRS"),
            _p("COPC", "bool", DERIVED, "Whether it is a COPC file (levels of detail)"),
            _p("HasRGB", "bool", DERIVED, "Whether points carry color"),
            _p("Transform", "str", AUTHORED, "JSON: 4x4 alignment transform"),
        ),
    ),
    Pset(
        "Ridge_Zones",
        ("IfcProject",),
        "The accuracy zones of the survey terrain.",
        (
            _p("AllFine", "bool", AUTHORED, "Survey accuracy everywhere (no zones)"),
            _p("Buffer", "float", AUTHORED, "Treated as property beyond the property line, project units"),
            _p("AutoArea", "bool", AUTHORED, "The project area follows the terrain operations (none picked; 0.21)"),
            _p("ProjectArea", "str", AUTHORED, "WKT of the project area (local coordinates), or ''"),
            _p("Property", "str", AUTHORED, "WKT of the property outline (local coordinates), or ''"),
            _p("Tolerances", "str", AUTHORED, "JSON: vertical tolerance per zone (project, property, background)"),
        ),
    ),
    Pset(
        "Ridge_TerrainPrecision",
        ("IfcProject",),
        "Terrain Mode and Terrain Precision (Fen 0.9.0): Draft or Exact, and per mode and zone a tolerance "
        "and a mesh type. Exact's tolerances and buffer are Ridge_Zones' (what the stored terrain is built with).",
        (
            _p("Mode", "id", AUTHORED, "'draft' or 'exact': the terrain mode in use"),
            _p(
                "Settings",
                "str",
                AUTHORED,
                "JSON: {mode: {zone: {tolerance, mesh, smooth, buffer}}} (Exact's tolerances and buffer live in "
                "Ridge_Zones). mesh: grid, triangles (a TIN of the DEM), smoothed (the DEM smoothed by smooth, then "
                "a TIN) or lidar (a TIN of LidarCloud's ground points); 0.77.0",
            ),
            _p(
                "GradedGround",
                "str",
                AUTHORED,
                "How the ground the operations graded is meshed in the end: operations (as they leave it, the "
                "default) or once (each graded area meshed once from its flat faces and edges; 0.85.0)",
            ),
            _p(
                "GradedTolerance",
                "float",
                AUTHORED,
                "Graded ground tolerance: how near the design the ground the operations shape is held, in every "
                "phase after Existing (TIN operations, the Meshed once pass); 0 or absent: as until 0.87 (0.87.0)",
            ),
            _p(
                "GradedBand",
                "float",
                AUTHORED,
                "Band beside the design: within this of the ground the operations shape, the survey's ground is held "
                "to the Graded ground tolerance too (Meshed once); 0 or absent: off (0.92.0)",
            ),
            _p(
                "GradedLongest",
                "float",
                AUTHORED,
                "Graded ground, quality: no fixed edge of the graded ground is left longer than this (0.86.0)",
            ),
            _p(
                "GradedWith",
                "str",
                DERIVED,
                "The Terrain Precision the ground was last graded with (mode, the project area's mesh, tolerance, "
                "smoothing): a change regrades every phase at the next Refresh (0.79.0)",
            ),
            _p(
                "LidarCloud",
                "id",
                AUTHORED,
                "The point cloud (its GlobalId) the lidar mesh is built from (0.77.0)",
            ),
            _p(
                "Built",
                "str",
                DERIVED,
                "JSON: what the stored ground was built with, by zone: {mesh, tolerance, triangles, p95, max} "
                "(how far it is from the DEM at the DEM's own cells; 0.77.0)",
            ),
            _p(
                "BuiltWith",
                "str",
                DERIVED,
                "JSON: {zone: the settings its stored ground was built with}; a zone whose settings differ is "
                "rebuilt at the next Refresh (0.82.0: no Apply and rebuild terrain button)",
            ),
        ),
    ),
    Pset(
        "Ridge_Terrain",
        ("IfcGeographicElement",),
        "A terrain tile or zone surface (PredefinedType TERRAIN).",
        (
            _p("RidgeKind", "id", DERIVED, "'TerrainSurface'"),
            _p("Status", "id", DERIVED, "EXISTING (survey), NEW (a phase changed it) or RETIRED (mid-rebuild)"),
            _p("SurveyDate", "str", DERIVED, "Date of the survey it was cut from"),
            _p("Source", "str", DERIVED, "The survey it was cut from"),
            _p("TileI", "int", DERIVED, "Tile column"),
            _p("TileJ", "int", DERIVED, "Tile row"),
            _p("TileSize", "float", DERIVED, "Tile side, project units"),
            _p("TileHash", "str", DERIVED, "Content hash: unchanged tiles are not rewritten"),
            _p("ZMin", "float", DERIVED, "Lowest elevation (local)"),
            _p("ZMax", "float", DERIVED, "Highest elevation (local)"),
            _p("Zone", "id", DERIVED, "'property' or 'background' on a zone surface"),
            _p("Tolerance", "float", DERIVED, "Vertical tolerance it was simplified to"),
            _p("BlockCol", "int", DERIVED, "Survey tile: first DEM column of its block"),
            _p("BlockRow", "int", DERIVED, "Survey tile: first DEM row of its block"),
            _p("BlockCols", "int", DERIVED, "Survey tile: DEM columns in its block"),
            _p("BlockRows", "int", DERIVED, "Survey tile: DEM rows in its block"),
            _p("Quality", "id", DERIVED, "'draft' on a graded tile worked out in Draft terrain mode (0.9.0)"),
        ),
    ),
    Pset(
        "Ridge_Operation",
        ("IfcAnnotation",),
        "A terrain operation's place in its phase's list (and a TIN's settings).",
        (
            _p("RidgeKind", "id", DERIVED, "The operation kind's key ('TIN', 'Area', 'Alignment'; see kinds)"),
            _p("Order", "float", AUTHORED, "Place in the list: operations run in ascending order"),
            _p("Enabled", "bool", AUTHORED, "Whether it runs"),
            _p("Params", "str", AUTHORED, "JSON: the kind's settings (TIN: see tin.DEFAULTS)"),
            _p("Inputs", "id", DERIVED, "Key joining a TIN to its inputs"),
            _p("Id", "id", AUTHORED, "Its short id, in the list and beside it: A1 (Area), L1 (Alignment), T1 (TIN)"),
        ),
    ),
    Pset(
        "Ridge_Area",
        ("IfcAnnotation",),
        "An Area (0.8.6; was a pad): a base inside a closed armature, the profile's sides outward to daylight.",
        (
            _p("RidgeKind", "id", DERIVED, "'Area'"),
            _p("Elevation", "float", AUTHORED, "The base's height at the center, local (Plane heights)"),
            _p("Slope", "float", AUTHORED, "The base's slope in percent (Plane heights)"),
            _p("Direction", "float", AUTHORED, "The direction the base falls toward, degrees clockwise from north"),
            _p("AreaAnchor", "id", AUTHORED, "Where Elevation is (0.59.0): 'center', 'vertex', 'edge' or 'points'"),
            _p(
                "AnchorVertex",
                "int",
                AUTHORED,
                "The vertex (1: the first) Elevation is at; 'edge': it to the next",
            ),
            _p("AnchorVertex2", "int", AUTHORED, "'points': the second vertex the plane passes through"),
            _p("Elevation2", "float", AUTHORED, "'points': the second vertex's height, local"),
            _p("AnchorRises", "id", AUTHORED, "'edge': 'rises' or 'falls' away from the edge, into the Area"),
            _p("Inner", "id", DERIVED, "The key its spots and break lines inside carry (0.59.0; its copies keep it)"),
            _p(
                "Outer",
                "id",
                DERIVED,
                "The key its spots and break lines on its sides carry (0.80.0; its copies keep it)",
            ),
            _p("ZMode", "id", AUTHORED, "'plane', 'keep' (the armature's heights) or 'project' (the terrain's)"),
            _p("Sides", "id", AUTHORED, "'daylight', 'fixed' (SideWidth), 'elevation' or 'line' (0.8.8)"),
            _p("SideWidth", "float", AUTHORED, "How far the sides reach with fixed sides"),
            _p("Fillet", "float", AUTHORED, "The armature's fillet radius (0: sharp corners)"),
            _p("Resample", "float", AUTHORED, "The armature's resample spacing (0: off; corners kept)"),
            _p(
                "Handles",
                "str",
                AUTHORED,
                "0.48 (Fen 261211): a Bezier line's handles, each point's [left x, y, z, "
                "right x, y, z] from the point (JSON; none: straight); the curve is graded",
            ),
            _p(
                "BaseEdgeFillet",
                "float",
                AUTHORED,
                "The base edge rail's fillet radius (0: none; -1 in 0.8.8 files: none)",
            ),
            _p(
                "BaseEdgeResample",
                "float",
                AUTHORED,
                "The base edge rail's resample spacing (0: none; -1 in 0.8.8 files: none)",
            ),
            _p("Profile", "str", AUTHORED, "The name of its profile (Ridge_Profile)"),
            _p("Offset", "float", AUTHORED, "Added to the terrain's height with Project to terrain (0.8.7)"),
            _p("TargetElevation", "float", AUTHORED, "Sides 'elevation': the height the sides grade to (local)"),
            _p("TargetLine", "str", AUTHORED, "Sides 'line': the GlobalId of the target line (Ridge_Target)"),
            _p("Mesh", "id", AUTHORED, "'sharp' (built on the rails; 'exact' in 0.8.8 files) or 'grid' (DEM cells)"),
            _p("Corners", "id", AUTHORED, "'round' (a cone round outside corners) or 'mitred' (a sharp crease)"),
            _p(
                "TopOfSlopeFillet",
                "float",
                AUTHORED,
                "The daylight line's fillet radius (named TopOfSlope; 0: none; -1 in 0.8.8 files: none)",
            ),
            _p(
                "TopOfSlopeResample",
                "float",
                AUTHORED,
                "The daylight line's resample (named TopOfSlope; 0: none; -1 in 0.8.8 files: none)",
            ),
        ),
    ),
    Pset(
        "Ridge_Linear",
        ("IfcAnnotation",),
        "An Alignment (0.8.6): a profile run along an open armature.",
        (
            _p("RidgeKind", "id", DERIVED, "'Linear'"),
            _p(
                "Outer",
                "id",
                DERIVED,
                "The key its spots and break lines on its sides carry (0.80.0; its copies keep it)",
            ),
            _p(
                "ZMode",
                "id",
                AUTHORED,
                "'keep' (the armature's heights), 'project' (the terrain's) or 'profile' (by station, 0.10.0)",
            ),
            _p(
                "StartFrom",
                "id",
                AUTHORED,
                "With Heights: Profile, where the line starts: 'ground' (plus the offset) "
                "or 'elevation' (StartElevation)",
            ),
            _p(
                "StartElevation",
                "float",
                AUTHORED,
                "With Heights: Profile and StartFrom 'elevation': the start (local)",
            ),
            _p(
                "ProfileBase",
                "id",
                AUTHORED,
                "With Heights: Profile (0.42), what its stations are laid over: "
                "'project' (the ground) or 'keep' (its drawn heights); empty: a line from before 0.42",
            ),
            _p("SlopeLimit", "float", AUTHORED, "Stretches steeper than this (%) are flagged (0: no limit; 0.42)"),
            _p("BaseLine", "id", AUTHORED, "The drawn line is the base's 'centre', 'left' or 'right' edge (0.42)"),
            _p("LongestPanel", "float", AUTHORED, "Paving along it: no panel longer than this (0: no limit; 0.64)"),
            _p("Role", "id", AUTHORED, "'grade' (its own base) or 'wall' (a retaining wall between others; 0.45)"),
            _p("WallThickness", "float", AUTHORED, "A retaining wall's thickness, centered on the line (0.45)"),
            _p("WallCap", "float", AUTHORED, "How far a retaining wall stands above the higher side (0.45)"),
            _p("WallTop", "id", AUTHORED, "A retaining wall's top: 'grade' (follows it) or 'step' (stepped; 0.55)"),
            _p("WallStart", "id", AUTHORED, "Its start: 'inside' or 'outside' its length (0.48; 'step' until 0.55)"),
            _p("WallEnd", "id", AUTHORED, "Its end: 'inside' or 'outside' its length (0.48; 'step' until 0.55)"),
            _p("WallStartLength", "float", AUTHORED, "Until 0.55: over how far its start tapered (not read since)"),
            _p("WallEndLength", "float", AUTHORED, "Until 0.55: over how far its end tapered (not read since)"),
            _p("WallStepHeight", "float", AUTHORED, "A stepped top's step height (0.48)"),
            _p(
                "WallStartMeet",
                "float",
                AUTHORED,
                "Where the two sides meet at its start, % up from the lower (0.55)",
            ),
            _p("WallStartSlopeBehind", "float", AUTHORED, "The ground behind comes down to that at 1 in this (0.55)"),
            _p("WallStartSlopeFront", "float", AUTHORED, "The ground in front comes up to that at 1 in this (0.55)"),
            _p("WallEndMeet", "float", AUTHORED, "Where the two sides meet at its end, % up from the lower (0.55)"),
            _p("WallEndSlopeBehind", "float", AUTHORED, "The ground behind comes down to that at 1 in this (0.55)"),
            _p("WallEndSlopeFront", "float", AUTHORED, "The ground in front comes up to that at 1 in this (0.55)"),
            _p("WallTopOffset", "float", AUTHORED, "A retaining wall's top, up or down from what it inherits (0.54)"),
            _p("WallAssembly", "str", AUTHORED, "A Retaining Wall operation's wall: its assembly's name (0.56.4)"),
            _p("WallGrades", "id", AUTHORED, "Its top and foot: 'fixed' (offsets) or 'relative' (0.56.4)"),
            _p("WallSlopeUpper", "float", AUTHORED, "Relative: down from the upper base at 1 in this"),
            _p("WallSlopeLower", "float", AUTHORED, "Relative: up from the lower base at 1 in this"),
            _p("WallFoundation", "float", AUTHORED, "Its foundation's depth below the ground in front (0.57.0)"),
            _p(
                "WallEmbedment",
                "float",
                AUTHORED,
                "From the lowest ground in front down to its footing's bottom (0.59.0)",
            ),
            _p("WallBottom", "id", AUTHORED, "Its level bottom: 'stepped' or 'flat' (0.59.0)"),
            _p("WallBottomStep", "float", AUTHORED, "A stepped bottom's step height (0.59.0)"),
            _p("WallFootingDepth", "float", AUTHORED, "Its footing's thickness (0: none; 0.59.0)"),
            _p("WallToe", "float", AUTHORED, "How far its footing reaches past the face, in front (0.59.0)"),
            _p("WallHeel", "float", AUTHORED, "How far its footing reaches past the back (0.59.0)"),
            _p("WallBatter", "float", AUTHORED, "Its face leans back this many feet across per 100 up (0.59.0)"),
            _p(
                "WallBehindSection",
                "id",
                AUTHORED,
                "Freestanding: its bench behind, a cross-section ('': basic; 0.59.0)",
            ),
            _p("WallFrontSection", "id", AUTHORED, "Freestanding: its bench in front, a cross-section ('': basic)"),
            _p("WallType", "id", AUTHORED, "'neighbors' (between operations) or 'free' (Freestanding) (0.57.0)"),
            _p("WallRetains", "id", AUTHORED, "Freestanding: the side it retains, 'auto', 'left' or 'right'"),
            _p("WallFreeTop", "id", AUTHORED, "Freestanding: its top 'ground' (plus a height), 'drawn' or 'even'"),
            _p("WallHeight", "float", AUTHORED, "Freestanding: its top above the ground behind it"),
            _p("WallTopStartZ", "float", AUTHORED, "Freestanding, even: its top at its start (true elevation)"),
            _p("WallTopEndZ", "float", AUTHORED, "Freestanding, even: its top at its end (true elevation)"),
            _p("WallBenchBehind", "float", AUTHORED, "Freestanding: the bench behind it, its width"),
            _p("WallBenchBehindSlope", "float", AUTHORED, "Freestanding: the bench behind it, % up (+) away"),
            _p("WallDaylightBehind", "float", AUTHORED, "Freestanding: past the bench behind, to the ground at 1:"),
            _p("WallBenchFront", "float", AUTHORED, "Freestanding: the bench in front, its width"),
            _p("WallBenchFrontSlope", "float", AUTHORED, "Freestanding: the bench in front, % up (+) away"),
            _p("WallDaylightFront", "float", AUTHORED, "Freestanding: past the bench in front, to the ground at 1:"),
            _p(
                "WallFootOffset",
                "float",
                AUTHORED,
                "A retaining wall's foot, up or down from what it inherits (0.54)",
            ),
            _p(
                "WallBlend",
                "float",
                AUTHORED,
                "Until 0.56: a distance within which its ground met the ground (not read)",
            ),
            _p(
                "WallDaylight",
                "float",
                AUTHORED,
                "Where it meets no base and past its ends: to the ground at 1 in this",
            ),
            _p("Sides", "id", AUTHORED, "'daylight', 'fixed' (SideWidth), 'elevation' or 'line' (0.8.8)"),
            _p("SideWidth", "float", AUTHORED, "How far the sides reach with fixed sides"),
            _p("Fillet", "float", AUTHORED, "The armature's fillet radius (0: sharp corners)"),
            _p("Resample", "float", AUTHORED, "The armature's resample spacing (0: off; corners kept)"),
            _p(
                "Handles",
                "str",
                AUTHORED,
                "0.48 (Fen 261211): a Bezier line's handles, each point's [left x, y, z, "
                "right x, y, z] from the point (JSON; none: straight); the curve is graded",
            ),
            _p(
                "BaseEdgeFillet",
                "float",
                AUTHORED,
                "The base edge rail's fillet radius (0: none; -1 in 0.8.8 files: none)",
            ),
            _p(
                "BaseEdgeResample",
                "float",
                AUTHORED,
                "The base edge rail's resample spacing (0: none; -1 in 0.8.8 files: none)",
            ),
            _p("Profile", "str", AUTHORED, "The name of its profile (Ridge_Profile)"),
            _p("Offset", "float", AUTHORED, "Added to the terrain's height with Project to terrain (0.8.7)"),
            _p("TargetElevation", "float", AUTHORED, "Sides 'elevation': the height the sides grade to (local)"),
            _p("TargetLine", "str", AUTHORED, "Sides 'line': the GlobalId of the target line (Ridge_Target)"),
            _p("Mesh", "id", AUTHORED, "'sharp' (built on the rails; 'exact' in 0.8.8 files) or 'grid' (DEM cells)"),
            _p("Corners", "id", AUTHORED, "'round' (a cone round outside corners) or 'mitred' (a sharp crease)"),
            _p(
                "TopOfSlopeFillet",
                "float",
                AUTHORED,
                "The daylight line's fillet radius (named TopOfSlope; 0: none; -1 in 0.8.8 files: none)",
            ),
            _p(
                "TopOfSlopeResample",
                "float",
                AUTHORED,
                "The daylight line's resample (named TopOfSlope; 0: none; -1 in 0.8.8 files: none)",
            ),
        ),
    ),
    Pset(
        "Ridge_Target",
        ("IfcAnnotation",),
        "A target line (0.8.8): an open line an Area's or an Alignment's sides can be graded to.",
        (
            _p("RidgeKind", "id", DERIVED, "'Target'"),
            _p("Id", "str", AUTHORED, "Its short id (G1, G2 …)"),
        ),
    ),
    Pset(
        "Ridge_Stations",
        ("IfcAnnotation",),
        "An Alignment's stations (0.10.0; docs/briefs: design-stations). Its vertices' ids are IFC's own: the "
        "TagList of the armature's IfcCartesianPointList3D.",
        open="StartStation (float: the station at the line's start), and one property per station, named by "
        "its key (S and 6 hex digits), holding JSON: kind 'vertex' (vertex id, offset) or 'number' "
        "(station), its short id (S1, S2 …) and an optional name (up to 12 characters), and what it starts "
        "(a cross-section, a grade point, from 0.39 a fillet radius from there on). From 0.39 also one property "
        "per vertex that has settings of its own, named by the vertex's id (V and 6 hex digits), holding JSON "
        "(fillet: that corner's own radius). Authored.",
    ),
    Pset(
        "Ridge_Alignment",
        ("IfcAlignment",),
        "An IfcAlignment Ridge derives from an Alignment at Refresh (0.10.0): its line and stations as standard IFC.",
        (
            _p("Source", "id", DERIVED, "The Alignment's GlobalId"),
            _p(
                "Signature",
                "str",
                DERIVED,
                "Fingerprint of what it was written from (rewritten only when it changes)",
            ),
        ),
    ),
    Pset(
        "Ridge_RetainingWall",
        ("IfcWall",),
        "A retaining wall worked out from an Alignment's cross-section at each Refresh (0.34; ridge_core.retaining): "
        "never edited by hand, its GlobalId from the Alignment, the side and the wall.",
        (
            _p("Linear", "id", DERIVED, "The GlobalId of the Alignment it belongs to"),
            _p("Side", "str", DERIVED, "'left' or 'right' of the Alignment's line"),
            _p("Tag", "str", DERIVED, "Which of the cross-section's walls ('RetainingWall1' …)"),
            _p("Height", "float", DERIVED, "Its mean height, foot to top (project units)"),
            _p("Thickness", "float", DERIVED, "Its thickness (project units)"),
            _p("Length", "float", DERIVED, "Its length along the line (project units)"),
            _p("Volume", "float", DERIVED, "Its volume (project units cubed)"),
            _p(
                "Shape",
                "str",
                DERIVED,
                "The key of the shape as it was last written: the same key, nothing is written again (0.50)",
            ),
        ),
    ),
    Pset(
        "Ridge_Profile",
        ("IfcOpenCrossProfileDef",),
        "A grading profile's inputs (on its cut IfcOpenCrossProfileDef; see ridge_core.profiles).",
        (
            _p("Name", "str", AUTHORED, "The profile's name, shared by the operations that use it"),
            _p("BaseWidth", "float", AUTHORED, "The base's full width (an Alignment's centered; an Area's bench)"),
            _p("CutRun", "float", AUTHORED, "Cut side: 1 up in this many across"),
            _p("FillRun", "float", AUTHORED, "Fill side: 1 down in this many across"),
            _p("SideWidth", "float", AUTHORED, "0: the sides daylight; otherwise their width"),
            _p(
                "Recipe",
                "str",
                AUTHORED,
                "0.34: the cross-section as made in the Cross-sections list, JSON: its "
                "base (width, crown, cross slope), its pieces in order (swale, retaining wall, curb, shoulder), its "
                "slopes; Points are compiled from it (ridge_core.xsections)",
            ),
            _p("Source", "str", AUTHORED, "0.43: 'office' when it came from the office library (xsectionlib)"),
            _p("OfficeUpdated", "str", AUTHORED, "0.43: when the office library's copy it came from was saved"),
            _p(
                "Points",
                "str",
                AUTHORED,
                "0.10.0: the cross-section's named points, JSON {left, right}: "
                "[[tag, width, slope %], ...] from the line outward (none: a flat base of BaseWidth)",
            ),
        ),
    ),
    Pset(
        "Ridge_Pad",
        ("IfcAnnotation",),
        "Files before 0.8.6: a pad (now an Area; upgraded when the file opens).",
        (
            _p("RidgeKind", "id", DERIVED, "'Pad'"),
            _p("Elevation", "float", AUTHORED, "Pad elevation, local (true elevation minus the origin's)"),
            _p("Slope", "float", AUTHORED, "Daylight slope, horizontal to 1 vertical"),
            _p("Order", "float", AUTHORED, "Files before 0.6.3: place in the list (now in Ridge_Operation)"),
        ),
    ),
    Pset(
        "Ridge_TinInput",
        ("IfcAnnotation",),
        "A break, spot elevation or boundary of a TIN.",
        (
            _p("RidgeKind", "id", DERIVED, "'TinInput'"),
            _p("Role", "id", AUTHORED, "'break', 'spot' or 'boundary'"),
            _p("Inputs", "id", DERIVED, "Key of the TIN it belongs to"),
            _p("Automatic", "bool", DERIVED, "A boundary Ridge worked out (a record, not an input)"),
            _p("Relative", "bool", AUTHORED, "An Area's input (0.59.0): its z is above the Area's base"),
        ),
    ),
    Pset(
        "Ridge_Earthworks",
        ("IfcEarthworksCut", "IfcEarthworksFill"),
        "Cut or fill of one grading source in one iteration (beside the standard quantity sets).",
        (
            _p("RidgeKind", "id", DERIVED, "'Earthworks'"),
            _p("Kind", "id", DERIVED, "'CUT' or 'FILL'"),
            _p("Source", "id", DERIVED, "GlobalId of the operation that caused it"),
            _p("Volume", "float", DERIVED, "Volume in project length units cubed"),
            _p("Points", "int", DERIVED, "DEM cells changed"),
            _p("Key", "id", DERIVED, "What it was made from (0.60.0): the same, it is kept at a regrade"),
        ),
    ),
    Pset(
        "Ridge_Soil",
        ("IfcGeomodel",),
        "A soil map unit over the site (0.27): its outline is its FootPrint, its horizons the "
        "IfcGeotechnicalStratum elements aggregated under it. Depths in project units below the ground.",
        (
            _p("RidgeKind", "id", DERIVED, "'SoilUnit'"),
            _p("MapUnitKey", "str", AUTHORED, "The survey's key of the map unit (SSURGO's mukey)"),
            _p("Symbol", "str", AUTHORED, "The map unit's symbol on the soil map"),
            _p("Component", "str", AUTHORED, "Its main component: the soil covering the most of the map unit"),
            _p("ComponentShare", "float", AUTHORED, "Percent of the map unit the main component covers"),
            _p("Others", "str", AUTHORED, "The other components, by name and share"),
            _p("WaterTable", "float", AUTHORED, "Depth to the seasonal high water table (the year's shallowest)"),
            _p("WaterTableSpring", "float", AUTHORED, "The same for April to June"),
            _p("Restriction", "float", AUTHORED, "Depth to bedrock or a restrictive layer"),
            _p("RestrictionKind", "str", AUTHORED, "What it is ('Bedrock', 'Densic material' ...)"),
            _p("Source", "str", AUTHORED, "The survey it was read from (the geodatabase's name)"),
        ),
    ),
    Pset(
        "Ridge_TestPit",
        ("IfcBorehole",),
        "A test pit dug on site (0.27), placed where it was dug; its horizons aggregated under it "
        "replace the survey's for the soil unit it stands in.",
        (
            _p("RidgeKind", "id", DERIVED, "'TestPit'"),
            _p("WaterTable", "float", AUTHORED, "Depth at which water was met"),
            _p("Restriction", "float", AUTHORED, "Depth at which rock or a restrictive layer was met"),
            _p("RestrictionKind", "str", AUTHORED, "What it was"),
            _p("Date", "str", AUTHORED, "When it was dug"),
            _p("Notes", "str", AUTHORED, "What was seen"),
        ),
    ),
    Pset(
        "Ridge_Horizon",
        ("IfcGeotechnicalStratum",),
        "A soil horizon of a soil unit or a test pit (0.27): its name is the horizon's, its "
        "description the texture. Depths in project units below the ground.",
        (
            _p("Top", "float", AUTHORED, "Depth of its top"),
            _p("Bottom", "float", AUTHORED, "Depth of its bottom"),
            _p("Sand", "float", AUTHORED, "Percent sand"),
            _p("Clay", "float", AUTHORED, "Percent clay"),
            _p("OrganicMatter", "float", AUTHORED, "Percent organic matter"),
            _p("Ksat", "float", AUTHORED, "Saturated conductivity, micrometres a second"),
        ),
    ),
    Pset(
        "Ridge_Section",
        ("IfcAnnotation",),
        "A section line (0.26): where a section is cut, the side it faces and how far it shows.",
        (
            _p("RidgeKind", "id", DERIVED, "'SectionView'"),
            _p("Params", "str", AUTHORED, "JSON: its settings (sectionviews.DEFAULTS)"),
        ),
    ),
    Pset(
        "Ridge_Dimension",
        ("IfcAnnotation",),
        "A dimension (0.105.36): two points, each free or snapped to the design, and how it is drawn; its distance "
        "is worked out each time it is drawn, never stored.",
        (
            _p("RidgeKind", "id", DERIVED, "'dimension'"),
            _p("Params", "str", AUTHORED, "JSON: its points and settings (annotate.DEFAULTS)"),
        ),
    ),
    Pset(
        "Ridge_Leader",
        ("IfcAnnotation",),
        "A leader (0.105.36): a text with a line to the point it is about, free or snapped to the design.",
        (
            _p("RidgeKind", "id", DERIVED, "'leader'"),
            _p(
                "Params",
                "str",
                AUTHORED,
                "JSON: its point, where its text stands from it, its text and settings (annotate.DEFAULTS)",
            ),
        ),
    ),
    Pset(
        "Ridge_Spot",
        ("IfcAnnotation",),
        "A spot elevation (0.45): a point, free or tied to a terrain operation's vertex or station; its elevation is "
        "worked out from the design each time it is drawn, never stored.",
        (
            _p("RidgeKind", "id", DERIVED, "'spot'"),
            _p("Params", "str", AUTHORED, "JSON: where it is and what it is tied to (spots.DEFAULTS)"),
        ),
    ),
    Pset(
        "Ridge_FromScan",
        ("IfcGeographicElement", "IfcBuilding"),
        "Brought in from Ridge Points' (Ridge-PCC's) GeoPackage (0.32): which file and run, its id there, how sure "
        "the scan was, and what it was when brought in (brought in again, what was changed here is left alone)",
        (
            _p("Kind", "id", DERIVED, "'tree' or 'building'"),
            _p("Source", "str", DERIVED, "The GeoPackage's file name"),
            _p("Run", "str", DERIVED, "The run it came from (its date and time)"),
            _p("SourceId", "id", DERIVED, "Its tree_id or building_id in the file"),
            _p("Confidence", "float", DERIVED, "How sure the scan was, 0 to 1"),
            _p("Fingerprint", "id", DERIVED, "What it was when brought in (a hash)"),
            _p("Dbh", "float", DERIVED, "A tree's trunk diameter at breast height"),
            _p("CrownBase", "float", DERIVED, "Height above the ground where a tree's crown starts"),
            _p("TrunkFound", "str", DERIVED, "'stem' (seen) or 'under_top' (placed under the crown's top)"),
            _p("CheckParts", "str", DERIVED, "What of a building the scan was less sure of"),
            _p(
                "FootprintFrom",
                "str",
                DERIVED,
                "'walls', 'roof' or 'roof_edge': where a building's outline came from",
            ),
            _p("Method", "str", DERIVED, "0.33: how a tree was found: 'traced' (from its trunk up) or 'canopy'"),
            _p(
                "Crown",
                "str",
                DERIVED,
                "0.105.27: a scanned tree's own crown: the points that span its points in the "
                "cloud, JSON [[x, y, z], ...] relative to where it stands and the ground there",
            ),
            _p(
                "Trunks",
                "str",
                DERIVED,
                "0.33: a traced tree's stems, JSON [[[x, y, z], ...], ...] in local coordinates",
            ),
        ),
    ),
    Pset(
        "Ridge_SoilCarbon",
        ("IfcGeomodel", "IfcGeographicElement"),
        "Soil carbon (0.33, SOCMA): a soil unit's existing land cover, as read from the study's map; a Planting "
        "Area's land cover and what is under it now",
        (
            _p(
                "ExistingCover", "str", DERIVED, "A soil unit's: JSON {land cover: share}; a Planting Area's: a cover"
            ),
            _p("ReadFrom", "str", DERIVED, "Where a soil unit's existing cover was read from, and when"),
            _p("DesignCover", "id", AUTHORED, "A Planting Area's Land cover choice (soilcarbon.AREA_COVERS)"),
        ),
    ),
    Pset(
        "Ridge_SoilCarbonSettings",
        ("IfcProject",),
        "Soil carbon (0.33, SOCMA): on or off, and the existing land cover where the study's map has none",
        (
            _p("On", "bool", AUTHORED, "Soil carbon worked out and shown"),
            _p("Fallback", "str", AUTHORED, "The existing land cover where the map has none ('' = not counted)"),
        ),
    ),
    Pset(
        "Ridge_FromScanSettings",
        ("IfcProject",),
        "Which of Ridge Points' trees are brought in, and how scanned trees are shown (0.33, Fen 261206)",
        (
            _p(
                "TreesWithin",
                "str",
                AUTHORED,
                "What trees and buildings are brought in within: '@project' (the project area; "
                "the default), '@ground' (all the ground Ridge uses), '@all', or a context layer's name",
            ),
            _p("BuildingsAs", "id", AUTHORED, "0.100.0: 'light' (walls and roof, each one mesh) or 'ifc' (full IFC)"),
            _p("TreesAs", "str", AUTHORED, "0.105.23: the GlobalId of the species scanned trees come in as"),
            _p(
                "TreesTrunks",
                "str",
                AUTHORED,
                "0.105.39: 'true' to bring in and draw Ridge Points' traced trunks (not, unless set)",
            ),
            _p("TreesMinHeight", "float", AUTHORED, "The least height of a tree brought in (project units)"),
            _p("TreesMinConfidence", "float", AUTHORED, "The least confidence of a tree brought in, 0 to 1"),
            _p(
                "TreesShow",
                "id",
                AUTHORED,
                "'plants', 'points' or 'both': a scanned tree drawn as its plant, its points, or both",
            ),
        ),
    ),
    Pset(
        "Ridge_Building",
        ("IfcBuilding",),
        "A building's changes by phase (0.32): Fen 261206, a design can demolish an existing building; 0.33, any "
        "building (Structures), whatever made it",
        (
            _p("Events", "str", AUTHORED, "JSON {phase id: 'Existing'|'Remove'}: its status from that phase on"),
            _p("MadeHere", "bool", AUTHORED, "0.33: made with Structures' New building"),
            _p("BuiltIn", "str", AUTHORED, "0.105.30: the phase it is built in (none: it stands from the start)"),
            _p("GoneIn", "str", AUTHORED, "0.105.55: the phase it is demolished in: gone from that phase on"),
            _p(
                "OnlyIn",
                "str",
                AUTHORED,
                "0.105.24: JSON, the iteration it was made in (of it and what grows from it)",
            ),
            _p("RemovedIn", "str", AUTHORED, "0.105.24: JSON, the iterations it was removed in"),
            _p("Hidden", "bool", AUTHORED, "0.33: not drawn (Structures' eye), in both apps"),
            _p(
                "Light",
                "str",
                DERIVED,
                "0.100.0: JSON: what a light building was made from (walls, roofs, openings, ground), for Make IFC",
            ),
            _p("MadeIfc", "bool", AUTHORED, "0.102.0: made full IFC with Make IFC: kept so when brought in again"),
        ),
    ),
    Pset(
        "Ridge_CadExport",
        ("IfcProject",),
        "The DXF export (0.41, ridge_core.cadexport): where each phase's drawing was written, and its layers",
        (
            _p("Paths", "str", AUTHORED, "JSON {'<phase id>|<state id>': the DXF's path from the project's folder}"),
            _p("Layers", "str", DERIVED, "JSON: the layer table it was last exported with (the office library's)"),
        ),
    ),
    Pset(
        "Ridge_Linework",
        ("IfcProject",),
        "The project's own line weights (0.33): those it changed from Ridge's (ridge_core.linework)",
        (
            _p(
                "Weights",
                "str",
                AUTHORED,
                "JSON {kind: {'mm': weight in QGIS and on the page, 'blender': in Blender}}",
            ),
        ),
    ),
    Pset(
        "Ridge_Vehicle",
        ("IfcAnnotation", "IfcAlignment", "IfcGeographicElement"),
        "0.105.29: the vehicle an Alignment is checked for (Lib › Vehicles): display and a note, never graded from.",
        (_p("Vehicle", "id", AUTHORED, "The vehicle's id in the project's Vehicles list"),),
    ),
    Pset(
        "Ridge_Clearing",
        ("IfcAnnotation",),
        "A clearing (0.31): from its phase on, the plants of its types whose trunk is inside are removed, and "
        "the point clouds' vegetation of those types inside is not drawn.",
        (
            _p("RidgeKind", "id", DERIVED, "'Clearing'"),
            _p("Phase", "id", AUTHORED, "The phase it happens in"),
            _p("Types", "str", AUTHORED, "JSON: the plant types it clears (Tree, Shrub, Forb, Grass)"),
            _p("Kind", "str", AUTHORED, "0.93.0: 'area' (its types inside) or 'solar' (the trees it cuts for sun)"),
            _p("FromMonth", "int", AUTHORED, "Solar: the first month the sun is wanted (1 to 12)"),
            _p("ToMonth", "int", AUTHORED, "Solar: the last month the sun is wanted (1 to 12)"),
            _p("SunHours", "float", AUTHORED, "Solar: the hours of direct sun a day wanted"),
            _p("FromHour", "float", AUTHORED, "0.105.15, Solar: only the sun from this hour counts (solar time)"),
            _p(
                "SunBy",
                "str",
                AUTHORED,
                "0.105.40, Solar: 'hours' (so many a day round noon) or 'window' (from an hour to an hour)",
            ),
            _p(
                "ShowSecondary",
                "bool",
                AUTHORED,
                "0.105.40, Solar: its Secondary sun's line is drawn (0.105.45: its line on the ground)",
            ),
            _p(
                "ShowSecondaryBanana", "bool", AUTHORED, "0.105.45, Solar: its Secondary sun's banana lines are drawn"
            ),
            _p("SecLimit", "str", DERIVED, "0.105.45, Solar: WKT, the limit of what its Secondary sun would clear"),
            _p("SecFor", "str", DERIVED, "0.105.45, Solar: what SecLimit was worked out for (a hash)"),
            _p("Measure", "str", AUTHORED, "0.105.43, Solar: 'hours' (hours of sun, the default) or 'access'"),
            _p("AccessTarget", "float", AUTHORED, "0.105.43, Solar: the solar access wanted, percent"),
            _p("AccessSurface", "str", AUTHORED, "0.105.43, Solar: 'plane', 'flat' or 'sun': what it falls on"),
            _p("Weather", "str", AUTHORED, "0.105.43, Solar: 'clear', 'nasa' or 'nrel' (the record: the cache)"),
            _p("SecFromMonth", "int", AUTHORED, "0.105.40, Solar: the Secondary sun's first month (drawn only)"),
            _p("SecToMonth", "int", AUTHORED, "0.105.40, Solar: the Secondary sun's last month"),
            _p("SecSunBy", "str", AUTHORED, "0.105.40, Solar: the Secondary sun's 'hours' or 'window'"),
            _p("SecSunHours", "float", AUTHORED, "0.105.40, Solar: the Secondary sun's hours a day"),
            _p("SecFromHour", "float", AUTHORED, "0.105.40, Solar: the Secondary sun from this hour"),
            _p("SecToHour", "float", AUTHORED, "0.105.40, Solar: the Secondary sun to this hour"),
            _p("TreeHeight", "float", AUTHORED, "0.105.15, Solar: the flat banana's tree height (0: its reach)"),
            _p("KeepOff", "bool", AUTHORED, "0.105.19, Solar: the trees off the property are left standing"),
            _p("Follows", "id", AUTHORED, "0.105.28, experimental: the hardscape (GlobalId) its outline follows"),
            _p("Buffer", "float", AUTHORED, "0.105.28: how far past that hardscape it reaches, project units"),
            _p("Reach", "float", AUTHORED, "0.105.19, Solar: how far the sun's path goes (0: 750 ft, 0.105.20)"),
            _p("Placed", "str", AUTHORED, "0.105.22, Solar: 'ground', 'float' or 'faces' (where the sun is wanted)"),
            _p("Elevation", "float", AUTHORED, "0.105.22, Solar: a free-floating clearing's height (local)"),
            _p(
                "Plane",
                "str",
                AUTHORED,
                "0.105.22, Solar: JSON [a, b, c], z = a x + b y + c, of the faces it was taken from",
            ),
            _p("OnBuilding", "str", AUTHORED, "0.105.22, Solar: the GlobalId of the building those faces belong to"),
            _p("Faces", "str", AUTHORED, "0.105.30, Solar: JSON, the faces it was taken from, each its corners"),
            _p("FaceRef", "str", AUTHORED, "0.105.30, Solar: JSON, that building's points when they were taken"),
            _p("ShowTreeLimit", "bool", AUTHORED, "0.105.21, Solar: its trees' limit drawn (unset: drawn)"),
            _p("ShowSteps", "bool", AUTHORED, "0.105.45, Solar: its steps of solar access drawn, a line each"),
            _p("ShowCloudLimit", "bool", AUTHORED, "0.105.21, Solar: its point cloud's limit drawn (unset: drawn)"),
            _p(
                "BananaSummer", "str", AUTHORED, "0.105.20, Solar: the banana's color at the summer solstice, #RRGGBB"
            ),
            _p(
                "BananaWinter", "str", AUTHORED, "0.105.20, Solar: the banana's color at the winter solstice, #RRGGBB"
            ),
            _p("LabelSize", "float", AUTHORED, "0.105.20, Solar: the banana's labels' size (1: as other labels)"),
            _p("ToHour", "float", AUTHORED, "0.105.15, Solar: only the sun to this hour counts (solar time)"),
            _p("Cut", "str", AUTHORED, "Solar: JSON, the trees cut ('plant:<id>', 'cloud:<id>:<TreeID>')"),
            _p("Found", "str", DERIVED, "Solar: JSON, the trees in the way last worked out, the hours each takes"),
            _p("Said", "str", DERIVED, "Solar: JSON, the sun before and after, when last worked out"),
            _p(
                "CloudLimit",
                "str",
                DERIVED,
                "0.105.15, Solar: WKT, round the points it takes out of the point clouds",
            ),
            _p(
                "ShowCrowns", "bool", AUTHORED, "0.105.17, Solar: its trees drawn as the sun sees them (their crowns)"
            ),
            _p("Enabled", "bool", AUTHORED, "0.105.17: switched on (a Base's; an iteration's is its override)"),
            _p("Order", "float", AUTHORED, "0.105.17: its place in the list (a Base's; an iteration's its override)"),
            _p("SunMap", "str", AUTHORED, "0.105.17, Solar: its hours-of-sun map shown: '', 'period' or 'month'"),
            _p("SunMapCut", "str", AUTHORED, "0.105.17, Solar: the map 'after' its trees are cut, or 'before'"),
            _p("SunMapOver", "str", AUTHORED, "0.105.17, Solar: the map over the clearing (''), or the whole 'site'"),
            _p("SunMapHow", "str", AUTHORED, "0.105.17, Solar: the map 'quick' (simple crowns) or 'exact' (meshes)"),
            _p("WorkedFor", "str", DERIVED, "0.105.15, Solar: what it asked when last worked out (a hash)"),
            _p("CloudTrees", "str", DERIVED, "0.105.18, Solar: the whole trees of a point cloud it takes (WKT)"),
            _p("CloudFor", "str", DERIVED, "0.105.25, Solar: what its limit in the point clouds was worked out for"),
            _p("WorkedAbove", "str", DERIVED, "0.105.17, Solar: what the clearings above it cut then (a hash)"),
            _p("Keep", "str", AUTHORED, "0.105.15, Area: JSON, the plants kept although they stand inside it"),
            _p("ShowTrees", "bool", AUTHORED, "0.105.15: its options list its trees (Trees cleared)"),
            _p("ShowBanana", "bool", AUTHORED, "0.105.15, Solar: its solar banana is drawn (the sun's sweep)"),
        ),
    ),
    Pset(
        "Ridge_Analysis",
        ("IfcAnnotation",),
        "The definition of a terrain analysis.",
        (
            _p("RidgeKind", "id", DERIVED, "'TerrainAnalysis'"),
            _p("Params", "str", AUTHORED, "JSON: its settings (analysis.DEFAULTS)"),
        ),
    ),
    Pset(
        "Ridge_PlantType",
        ("IfcGeographicElementType",),
        "A species (beside the standard Pset_VegetationCommon).",
        (
            _p("RidgeKind", "id", DERIVED, "'PlantType'"),
            _p(
                "OfficeSymbol",
                "str",
                AUTHORED,
                "0.105.26: the office's plan symbol its plants are drawn with in "
                "QGIS (a name in the office's style database; 'none': Ridge's own; unset: its kind's default)",
            ),
            _p("MatureHeight", "float", AUTHORED, "Height at maturity, project units"),
            _p("MatureSpread", "float", AUTHORED, "Spread at maturity"),
            _p("MatureAge", "float", AUTHORED, "Age at maturity, years"),
            _p("PlantedHeight", "float", AUTHORED, "Height when planted"),
            _p("PlantedWidth", "float", AUTHORED, "Width when planted"),
            _p("PlantedAge", "float", AUTHORED, "Age when planted, years"),
            _p("DeathAge", "float", AUTHORED, "Age it dies at, years (0.18.6)"),
            _p("LeafOut", "str", AUTHORED, "Its leaves come out, MMDD (0.18.6)"),
            _p("LeafFall", "str", AUTHORED, "Its leaves fall, MMDD (0.18.6)"),
            _p("BloomColour", "str", AUTHORED, "Its flowers' color, #rrggbb (0.20.1)"),
            _p("FallColour", "str", AUTHORED, "Its leaves' fall color, #rrggbb (0.21; default brown)"),
            _p(
                "PlanSymbol",
                "id",
                AUTHORED,
                "How its plants are drawn in plan: outline, cloud, branches, spokes, circle (0.21)",
            ),
            _p("FruitColour", "str", AUTHORED, "Its fruit's color, #rrggbb (0.21)"),
            _p("WindTolerance", "str", AUTHORED, "How much wind it takes: Low, Medium (none set) or High (0.103.0)"),
            _p("FromLibrary", "str", DERIVED, "JSON [keys]: values copied from the RDG plant library (0.23)"),
            _p("BloomStart", "str", AUTHORED, "It starts to bloom, MMDD (0.20.1)"),
            _p("BloomEnd", "str", AUTHORED, "It stops blooming, MMDD (0.20.1)"),
            _p("FruitStart", "str", AUTHORED, "It starts to fruit, MMDD (0.20.1)"),
            _p("FruitEnd", "str", AUTHORED, "It stops fruiting, MMDD (0.20.1)"),
            _p("ProxyForm", "id", AUTHORED, "Shape of the simple stand-in body ('round', 'cone')"),
            _p("SizesArePlaceholder", "bool", DERIVED, "Sizes are Ridge's defaults, not from a schedule"),
            _p("LandFXData", "str", DERIVED, "JSON [[DXF code, value]]: LandFX's PLANT data, for a plant added here"),
            _p("LandFXLayer", "str", DERIVED, "Its plants' layer in the LandFX drawing"),
            _p("LandFXScale", "float", DERIVED, "Its block's scale in the LandFX drawing"),
            _p("Concept", "bool", DERIVED, "A LandFX concept plant (a size and kind, no species chosen yet)"),
            _p(
                "HasComplexModel",
                "bool",
                AUTHORED,
                "A Complex model was taken for it in Blender (kept in the .blend)",
            ),
            _p("ModelHeight", "float", DERIVED, "Its model's height (the Simple body's), project units"),
            _p("ModelSpread", "float", DERIVED, "Its model's width (the Simple body's), project units"),
            _p(
                "Texture",
                "str",
                DERIVED,
                "Its Simple model's image, relative to the IFC (0.18.6; also on the Body as "
                "an IfcIndexedTriangleTextureMap)",
            ),
            _p("PlantType", "str", AUTHORED, "LandFX plant type"),
            _p("Code", "str", AUTHORED, "LandFX code"),
            _p("Symbol", "str", AUTHORED, "LandFX symbol"),
            _p("Botanical", "str", AUTHORED, "Botanical name as in the LandFX schedule"),
            _p("Common", "str", AUTHORED, "Common name as in the LandFX schedule"),
            _p("Locked", "str", AUTHORED, "JSON: values edited by hand, kept when the schedule is imported again"),
            _p("Category", "str", AUTHORED, "LandFX category (Trees, Shrubs, Perennials, Ferns/Grasses)"),
            _p("PlantedSize", "str", AUTHORED, "Size when planted, as LandFX gives it ('5 gal.')"),
            _p(
                "RidgeType",
                "id",
                AUTHORED,
                "Tree, Shrub, Forb, Grass or Forest (0.21; Perennial: a Forb; '': "
                "LandFX's; 0.100.0: Forest, trees drawn as a mix of species)",
            ),
            _p("Mix", "str", AUTHORED, "0.100.0: a Forest's mix, JSON [[species GlobalId, share], ...]"),
        ),
    ),
    Pset(
        "Ridge_Plant",
        ("IfcGeographicElement",),
        "A plant (an occurrence of a species type).",
        (
            _p("RidgeKind", "id", DERIVED, "'Plant'"),
            _p("Species", "str", DERIVED, "Its species type's name"),
            _p("SourceFID", "int", DERIVED, "Feature id in the layer it was imported from (-1: drawn)"),
            _p("ZDerivedFromGrade", "bool", DERIVED, "Its Z is taken from the finished terrain"),
            _p("Fingerprint", "str", DERIVED, "Fingerprint of its authored position and species"),
            _p("Status", "id", AUTHORED, "As the LandFX drawing gave it ('Existing'), kept for the record"),
            _p("Events", "str", AUTHORED, "JSON {phase id: Existing|New|Kill|Remove}: its status from that phase on"),
            _p("NeverCut", "bool", AUTHORED, "0.105.17: a solar clearing lists it, in the way, and never cuts it"),
            _p(
                "LandFXData",
                "str",
                DERIVED,
                "JSON [[DXF code, value]]: LandFX's PLANT data from the drawing, for the export back",
            ),
            _p("LandFXLayer", "str", DERIVED, "Its layer in the LandFX drawing"),
            _p("PlantedHeight", "float", AUTHORED, "Its own planted height, project units (0.23)"),
            _p("PlantedWidth", "float", AUTHORED, "Its own planted width, project units (0.23)"),
            _p("PlantedSize", "str", AUTHORED, "The office library's size it was planted at ('15 gal.') (0.23)"),
            _p("PlantedDate", "str", AUTHORED, "YYYYMMDD it was planted (empty: its phase's date) (0.23)"),
            _p("OwnValues", "str", AUTHORED, "JSON: this plant's own values over its species' (0.29)"),
            _p("LandFXSymbol", "str", DERIVED, "Its block (symbol) in the LandFX drawing (0.23: kinds are species)"),
            _p("LandFXScale", "float", DERIVED, "Its block's scale in the LandFX drawing"),
            _p("LandFXRotation", "float", DERIVED, "Its block's rotation in the LandFX drawing, radians"),
        ),
    ),
    Pset(
        "Ridge_Object",
        ("IfcElement",),
        "A hardscape or entourage object.",
        (
            _p("RidgeKind", "id", DERIVED, "'Object'"),
            _p("Kind", "id", AUTHORED, "Its kind (objectkinds.OBJECT_KINDS), which sets its IFC class"),
            _p("TypeLabel", "str", AUTHORED, "Its type name (objects with one name and mesh share a type)"),
            _p("MeshHash", "str", DERIVED, "Content hash of its mesh"),
            _p("FollowGround", "bool", AUTHORED, "Put on the finished terrain at every Refresh"),
            _p("Placeholder", "bool", DERIVED, "A block drawn in QGIS, to be swapped for a model"),
        ),
    ),
    Pset(
        "Ridge_ObjectType",
        ("IfcElementType",),
        "A type holding the geometry its objects share.",
        (
            _p("Kind", "id", DERIVED, "The kind of its objects"),
            _p("MeshHash", "str", DERIVED, "Content hash of its mesh"),
        ),
    ),
    Pset(
        "Ridge_Source",
        ("IfcAnnotation",),
        "A feature imported from a GIS layer (context).",
        (
            _p("RidgeKind", "id", DERIVED, "'ContextFeature'"),
            _p("Layer", "str", DERIVED, "The layer's name"),
            _p("SourceFile", "str", DERIVED, "The file it was read from"),
            _p("SourceFID", "int", DERIVED, "Its feature id in that file"),
            _p("FieldSchema", "str", DERIVED, "JSON: the layer's fields and types"),
            _p(
                "Look",
                "str",
                DERIVED,
                "0.105.44: the class QGIS draws the feature as (a category, a rule, a symbol of "
                "several lines): its lines are the styles '<layer>#<class>~<part>'",
            ),
            _p("Fingerprint", "str", DERIVED, "Fingerprint of its geometry and attributes"),
            _p("GeometryKind", "id", DERIVED, "Point, line or polygon, as imported"),
            _p("SourceZ", "str", AUTHORED, "JSON: the heights its lines or points came with (none: plan only)"),
        ),
    ),
    Pset(
        "Ridge_Life",
        ("IfcProduct",),
        "When a built thing stops being there (0.105.55). When it starts is the phase it is assigned to.",
        (_p("DemolishedIn", "id", AUTHORED, "The phase from which it is gone (it stands in the phases before)"),),
    ),
    Pset(
        "Ridge_Attributes",
        ("IfcProduct",),
        "The attribute values of an imported GIS feature (or plant).",
        open="One property per field of the source layer, named as the field. Authored.",
    ),
    Pset(
        "Ridge_CadLink",
        ("IfcAnnotation",),
        "A linked CAD drawing (0.19, Fen 261201), read only: where it is (as Ridge_PointCloud: relative to "
        "the IFC, nothing about one computer), the fingerprint of the copy kept, and how it shows.",
        (
            _p("RidgeKind", "id", DERIVED, "'CadLink'"),
            _p("FileName", "str", AUTHORED, "The drawing's file name"),
            _p("RelativePath", "str", AUTHORED, "Its path relative to the IFC's folder ('' when there is none)"),
            _p("Fingerprint", "str", DERIVED, "The drawing's fingerprint when its copy was read"),
            _p("ShowHatches", "bool", AUTHORED, "Its hatches shown (off at first)"),
            _p("ShowAnnotations", "bool", AUTHORED, "Its text, dimensions and leaders shown (off at first)"),
            _p("OneColor", "bool", AUTHORED, "Every line of it drawn in one color (0.34; off at first)"),
            _p("OneColorValue", "str", AUTHORED, "That one color, '#rrggbb' (white at first)"),
            _p("HiddenLayers", "str", AUTHORED, "JSON list: the drawing's layers switched off here"),
            _p(
                "DrawingOffLayers",
                "str",
                DERIVED,
                "JSON list: the layers off or frozen in the drawing when it "
                "was last read (0.25): a layer switched since in the drawing follows it here",
            ),
            _p("Units", "id", AUTHORED, "'map' (its numbers are the map's), 'ft', 'usft', 'm', 'in' or 'mm'"),
            _p("Crs", "id", AUTHORED, "Its coordinate system, an EPSG code ('' the project's)"),
            _p("Rotation", "float", AUTHORED, "A turn about the project's origin, degrees anticlockwise"),
            _p("ShiftX", "float", AUTHORED, "Then a shift east, map units"),
            _p("ShiftY", "float", AUTHORED, "And north, map units"),
        ),
    ),
    Pset(
        "Ridge_Cad",
        ("IfcAnnotation",),
        "A piece of a linked drawing's copy (0.19): one layer's lines, hatches or annotations, with the "
        "look of its lines in the drawing (the layer's, or their own). Derived: read again from the drawing "
        "when it changes.",
        (
            _p("Link", "id", DERIVED, "The GlobalId of its Ridge CAD link"),
            _p("Layer", "str", DERIVED, "The drawing's layer"),
            _p("Kind", "id", DERIVED, "'lines', 'hatch' or 'annotations'"),
            _p("Color", "id", DERIVED, "The layer's color, #rrggbb"),
            _p("WidthMm", "float", DERIVED, "The layer's lineweight, millimeters"),
            _p("Dash", "str", DERIVED, "JSON [dash, gap, ...] in map units ('' continuous)"),
            _p("WidthMap", "float", DERIVED, "A polyline's own width, map units (0: none)"),
            _p("LayerColour", "id", DERIVED, "The drawing layer's own color, #rrggbb (a line may have its own)"),
            _p("DrawingOff", "bool", DERIVED, "The layer is off or frozen in the drawing"),
        ),
    ),
    Pset(
        "Ridge_PointCloudView",
        ("IfcAnnotation",),
        "How a point cloud is shown (0.18.6, Fen 261130): as points or as a mesh, and which points are left out.",
        (
            _p("ShowAs", "id", AUTHORED, "'points' or 'mesh'"),
            _p("PointSize", "float", AUTHORED, "Points: their size, project units (0: automatic)"),
            _p("VoxelSize", "float", AUTHORED, "Mesh: the volume's cell, project units"),
            _p("Radius", "float", AUTHORED, "Mesh: each point's reach, project units"),
            _p("Threshold", "float", AUTHORED, "Mesh: the surface's density"),
            _p("MeshMaterial", "str", AUTHORED, "Mesh: a Blender material's name ('': its own colors)"),
            _p("CullGround", "bool", AUTHORED, "Leave out the points near the terrain"),
            _p("GroundDistance", "float", AUTHORED, "How near (±), project units"),
            _p("CullAbove", "bool", AUTHORED, "Leave out the points high over the terrain"),
            _p("AboveHeight", "float", AUTHORED, "How high, project units"),
            _p("CullBuildings", "bool", AUTHORED, "Leave out the points on and near buildings (0.79.0)"),
            _p("BuildingDistance", "float", AUTHORED, "How near a building's footprint, project units"),
            _p("CullPlants", "bool", AUTHORED, "Leave out the points in and near plants' crowns (0.79.0)"),
            _p("PlantDistance", "float", AUTHORED, "How near a plant's crown, project units"),
            _p("Hidden", "str", AUTHORED, "0.105.49: WKT, a MultiPolygon (local): areas whose points are not drawn"),
        ),
    ),
    Pset(
        "Ridge_SlopeAnalysis",
        ("IfcProject",),
        "Slope Analysis's classes (0.18.7, Fen 261201): the terrain colored by slope, hard breaks between.",
        (_p("Breaks", "str", AUTHORED, 'JSON [[upper %, "#rrggbb"], ...], the last [null, color]: open-ended'),),
    ),
    Pset(
        "Ridge_Wetness",
        ("IfcProject",),
        "Wetness Index's settings (0.66.0, Fen 261215): the design storm its weights are worked out for, and which "
        "index is shown. Its results are not stored (the project's cache folder).",
        (
            _p("Storm", "id", AUTHORED, "'1in', '2yr' (24-hour), '10yr' (24-hour) or 'custom'"),
            _p("StormDepth", "float", AUTHORED, "With 'custom': the storm's depth, inches"),
            _p("Show", "id", AUTHORED, "'twi' (Topographic Wetness Index) or 'sti' (soil-topographic index)"),
        ),
    ),
    Pset(
        "Ridge_PlantDefaults",
        ("IfcProject",),
        "What a plant kind takes when it doesn't say (0.18.6, Fen 261130): per plant type, its sizes "
        "(project units), ages (years) and leaf dates (MMDD), over Fen's defaults (plantlife.FEN_DEFAULTS).",
        (
            _p("Tree", "str", AUTHORED, "JSON {key: value}: the Tree defaults edited"),
            _p("Shrub", "str", AUTHORED, "JSON {key: value}: the Shrub defaults edited"),
            _p("Perennial", "str", AUTHORED, "JSON {key: value}: Perennial defaults (before 0.21: Forb's)"),
            _p("Forb", "str", AUTHORED, "JSON {key: value}: the Forb defaults edited (0.21)"),
            _p("Grass", "str", AUTHORED, "JSON {key: value}: the Grass defaults edited (0.21)"),
        ),
    ),
    Pset(
        "Ridge_ListOrder",
        ("IfcProject",),
        "The order a person put a panel list in.",
        open="One property per list (point_clouds, objects, context, analyses, plants): a JSON list of ids. "
        "Authored.",
    ),
    Pset(
        "Ridge_ResultRasters",
        ("IfcProject",),
        "Analysis results kept as raster files beside the IFC (sun hours ...).",
        open="One property per result, named as the result: JSON with its relative path, kind and unit. Derived.",
    ),
)

BY_NAME = {p.name: p for p in PSETS}


def undeclared(model) -> list[str]:
    """'Pset.Property' for every Ridge_* property in an IFC model that this profile doesn't
    declare (and 'Pset' for an undeclared set). Empty when the file matches the profile."""
    out = set()
    for pset in model.by_type("IfcPropertySet"):
        name = pset.Name or ""
        if not name.startswith("Ridge_"):
            continue
        declared = BY_NAME.get(name)
        if declared is None:
            out.add(name)
        elif not declared.open:
            known = {p.name for p in declared.props}
            out.update(f"{name}.{p.Name}" for p in pset.HasProperties if p.Name not in known)
    return sorted(out)


def write_templates(path) -> str:
    """Save the profile as standard property set templates in an IFC project library, for
    Bonsai and other software to load. Returns the path."""
    import ifcopenshell
    import ifcopenshell.api
    import ifcopenshell.guid

    from .project import SCHEMA

    m = ifcopenshell.api.run("project.create_file", version=SCHEMA)
    library = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcProjectLibrary", name="Ridge Profile")
    templates = []
    for pset in PSETS:
        props = [
            m.createIfcSimplePropertyTemplate(
                ifcopenshell.guid.new(),
                None,
                p.name,
                f"{p.about} ({p.role})",
                "P_SINGLEVALUE",
                _MEASURE[p.type],
                None,
                None,
                None,
                None,
                None,
                "READWRITE" if p.role == AUTHORED else "READONLY",
            )
            for p in pset.props
        ]
        if pset.open:  # the names aren't fixed: one template that says what they are
            props.append(
                m.createIfcSimplePropertyTemplate(
                    ifcopenshell.guid.new(),
                    None,
                    "*",
                    pset.open,
                    "P_SINGLEVALUE",
                    "IfcText",
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                )
            )
        templates.append(
            m.createIfcPropertySetTemplate(
                ifcopenshell.guid.new(),
                None,
                pset.name,
                pset.about + (" " + pset.open if pset.open else ""),
                "PSET_OCCURRENCEDRIVEN",
                ",".join(pset.applies_to),
                props,
            )
        )
    m.createIfcRelDeclares(ifcopenshell.guid.new(), None, None, None, library, templates)
    m.write(str(path))
    return str(path)
