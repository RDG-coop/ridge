# Stations: elevations and cross-sections along a Linear

Design for discussion (261121, written overnight at Fen's request). **Built in 0.10.0** (261122),
with Fen's answers to §8 (they change some of what follows): plain station numbers ("125.00 ft", no
x+xx); vertex and station-number stations; curves by length or K (both, an option); each stretch by
slope or by end elevation; named points per side with crown and swale presets now, an editor later;
QGIS's own profile view now, Blender's later. What was built: `docs/ARCHITECTURE.md` §5.9a.
Covers both parts, because they share one thing: **stations along the Linear**.

- **A. Elevation by station**: the heights along a Linear set by points at stations, with grades
  between them and vertical curves at the bends (Civil 3D: a *profile*; IFC: a *vertical
  alignment*).
- **B. Cross-section by station**: the base width and side slopes changing along a Linear,
  blended smoothly between stations (Civil 3D: *assemblies* applied over *regions* with
  *transitions*; IFC: a *sectioned surface*).

Agreed with Fen (261121): design A and B together; stations set both by clicking on the line
and by typing a station; blends smooth, a sharp change by two stations close together.

---

## 1. Names (Civil 3D and IFC first)

| Here | Civil 3D | IFC 4.3 | What it is |
|---|---|---|---|
| **Station** | station (US: `1+25.00`, i.e. 125.00 ft) | `IfcReferent` (STATION), `Pset_Stationing` | a distance along the Linear, from its start (which may itself be any number, e.g. `10+00`) |
| **Alignment** | alignment | `IfcAlignment` + `IfcAlignmentHorizontal` | the Linear's line in plan, with its arcs (Ridge's armature after its fillet) |
| **Profile** (vertical) | profile, PVI, vertical curve | `IfcAlignmentVertical`, `IfcAlignmentVerticalSegment` (CONSTANTGRADIENT, PARABOLICARC) | the heights along it |
| **PVI** | PVI (point of vertical intersection) | (the PI method: a segment's start height and grades) | a point at a station and an elevation; straight grades meet there |
| **Vertical curve** | vertical curve, length or K value | PARABOLICARC segment | the parabola rounding a PVI, over a length centred on it |
| **Existing ground profile** | surface profile ("EG") | — (derived) | the terrain's heights along the alignment, for comparison |
| **Profile view** | profile view | — (a drawing) | the side-on graph: ground and design against station |
| **Cross-section** | assembly | `IfcOpenCrossProfileDef` (tagged points) | base and sides (today's Ridge "profile") |
| **Cross-section station** | region / transition | `IfcReferent` (WIDTHEVENT); `IfcSectionedSurface` | where a cross-section applies; between two, a blend |

**A naming problem in Ridge itself.** Since 0.8.6 Ridge calls the cross-section a **"profile"**
(Profile: "Base 6', 1:3"). In Civil 3D and IFC a *profile* is the vertical design (A). Once A
exists, using "profile" for both would confuse anyone who knows Civil 3D. Recommendation:
rename Ridge's cross-section to **"Cross-section"** in the panel (Civil 3D would say *assembly*,
but that word means a whole road template there; "cross-section" is plain and is what IFC's
`IfcOpenCrossProfileDef` is), and keep **"Profile"** for A. The stored property names stay; the
profile database becomes the cross-section library. *Question 1 for Fen.*

---

## 2. Stations

- A Linear's stations run from its start (its first armature point) along the armature **as
  graded** (after its fillet), so arcs are measured along the arc, as in Civil 3D.
- **Start station**: 0+00 by default; can be set (e.g. 10+00 to match a survey). Shown in US style
  (`1+25.00`) in feet projects, `0+125.000` in metres (Civil 3D's defaults).
- **Shown on the map / in the view**: tick marks across the Linear every 25 ft with a label every
  100 ft (`0+00`, `1+00` …), and each station that carries something (a PVI, a cross-section)
  marked and labelled. Both apps; the spacing is a setting.
- **Clicking**: in QGIS a map tool "Add station" snaps to the Linear and adds a station where you
  click (the station worked out from the click). In Blender the same with a click in the viewport
  (or at the 3D cursor). **Typing**: a station value in the table (below).
- **When the line is edited**: stations keep their station *values* (Civil 3D's behaviour: PVIs
  stay at their stations when the alignment changes). If the line gets shorter than a station,
  that station is said to be beyond the end (shown, not silently dropped).

## 3. A. Elevation by station (the vertical profile)

- A new **Heights** choice for a Linear, beside Keep Z and Project to terrain: **Profile**.
- The profile is a list of **PVIs**: station, elevation (ft), and the vertical curve length (ft)
  at that PVI (0: a sharp grade break). The first and last are the Linear's ends. Between PVIs
  the grade is straight (shown as a %, worked out, never typed twice). Curves are symmetric
  parabolas (Civil 3D's default); K value shown beside the length (K = length ÷ change of grade
  in %), as Civil 3D shows it.
- **Getting started**: switching to Profile makes a PVI at each armature point from what it has
  now (Keep Z: its own heights; Project to terrain: the ground + offset), so nothing jumps.
  A button **"From terrain"** makes PVIs that follow the ground within a tolerance (Civil 3D:
  create profile from surface, then simplify).
- **Profile view** (the side-on graph, central to Civil 3D work): ground (starting and finished)
  and the design profile against station, PVIs as handles, grades and curve lengths labelled.
  - QGIS: QGIS has its own **Elevation Profile** tool (3.26+), which draws any layer along a
    line; Ridge would open it on the Linear with the starting and finished terrain and the
    design line (existing component first). Dragging PVIs there isn't possible in QGIS's tool,
    so editing is in the table; the view shows the result.
  - Blender: a profile view drawn in its own window area (a 2D graph Ridge draws), with PVIs
    dragged up and down. More work than QGIS; could follow later, editing in the table first.
- **Offset** (today: added to Project to terrain) also applies to Profile (the base at the
  profile + offset), so a profile can be drawn as the finished surface or as the subgrade.

## 4. B. Cross-section by station

- The same station table, with cross-section columns: at a station, choose a **cross-section**
  from the library (e.g. "Path 6'", "Landing 10'"), and/or change any of its values there (base
  width, cut slope, fill slope, side width).
- **Between two cross-section stations, every value blends smoothly** (Fen: smooth; a sharp
  change is two stations close together). Recommendation: a straight-line blend by station of
  each value (what Civil 3D's linear transitions and IFC's sectioned surface both do), which
  gives a smooth edge with no steps. An eased (S-curve) blend can be an option later.
- Before the first and after the last cross-section station, the nearest one holds.
- **What it changes in grading:**
  - The **base edge** is no longer a simple offset: it is the left and right edges at each
    station's half width, joined (a tapered outline).
  - The **sides** use the blended slopes at each point (the side search already works point by
    point, so each point takes the values at its station).
  - **Sharp mesh**: the cross-section stations add breaklines across the Linear (where a width
    starts to change), so the surface is built on them.
  - The **rail preview** shows the same, as you edit.
- **Later, same structure**: superelevation (a tilted base), a crown (cross slope from the
  middle), ditches: more points in the cross-section, blended the same way (IFC's
  `IfcOpenCrossProfileDef` already allows any number of tagged points).

## 5. How A and B work together

- **One station list per Linear**, each row optional in each part: a PVI only, a cross-section
  only, or both. Most rows will be one or the other (a grade break rarely sits where a path
  widens), so the table shows both columns and leaves blanks.
- The **heights come from A** (the base's middle at the profile), the **shape from B** (width and
  slopes) at the same station. Rails, preview and Sharp mesh use both.
- An **Area** could use stations round its outline later (e.g. steeper sides on one edge); the
  design keeps stations on a closed line possible, but Linears come first.

## 6. Storage (IFC 4.3, standard first)

IfcOpenShell 0.9 (what Ridge uses) has a full alignment toolkit (`ifcopenshell.api.alignment`:
`create_by_pi_method`, `layout_vertical_alignment_by_pi_method`, `add_stationing_referent`,
`distance_along_from_station`), so Ridge writes IFC's own alignment objects rather than inventing
its own:

- **The Linear gets an `IfcAlignment`** made from its graded line (horizontal: lines and arcs from
  the fillet; the PI method, as Civil 3D lays alignments out), linked to the Linear's own object
  (the armature stays the thing you edit; the alignment follows it: derived data, one way).
- **A**: an `IfcAlignmentVertical` laid out by the PI method from the PVIs and curve lengths
  (`PARABOLICARC` / `CONSTANTGRADIENT` segments). The PVIs themselves are what you edit; they are
  kept as the authored input (one small record per PVI, so two people's PVIs merge), and the
  vertical segments are rewritten from them.
- **Stations**: the start station as IFC's stationing referent (`Pset_Stationing.Station`); each
  cross-section station as an `IfcReferent` (type WIDTHEVENT, IFC's word for exactly this) placed
  by distance along the alignment, carrying its cross-section choice and values. One object per
  station: two people adding stations merge cleanly.
- **The designed surface**: an `IfcSectionedSurface` along the alignment's 3D curve
  (`IfcGradientCurve`), with the cross-sections at the stations: IFC's own way to say "this shape,
  blended between these stations". Daylighting sides depend on the ground, so the surface stores
  the designed part; the graded terrain tiles remain the result, as now.
- Other apps (Civil 3D via IFC, Bonsai, BIM viewers) can then read the alignment, its stations and
  profile as alignments, not as Ridge-only data.

## 7. Building it (suggested order)

1. **Stations**: the alignment from a Linear, start station, ticks and labels in both apps,
   stations by click and by typing. Small, and shows the idea working.
2. **A**: PVIs and vertical curves, Heights: Profile, From terrain, the table in both panels; QGIS's
   Elevation Profile opened on the Linear.
3. **B**: cross-section stations, blending, the tapered base edge, sides by station, breaklines,
   preview.
4. **Blender profile view** (drag PVIs), if the table and QGIS's view aren't enough.
5. Rename "profile" to "cross-section" in the panel (with 2, before A's "Profile" appears).

Each step is a release Fen can test. 1 and 2 are moderate; 3 is the large one (it changes how the
base edge and sides are built); 4 is UI work.

## 8. Questions for the morning (recommendations in bold)

1. Rename Ridge's cross-section "profile" to **"Cross-section"**, keeping "Profile" for the
   vertical design (Civil 3D and IFC)?
2. Station format: **US style `1+25.00` in feet projects, `0+125.000` in metres**?
3. Ticks every **25 ft**, labels every **100 ft** (a setting)?
4. Vertical curves by **length** (K shown beside it), or by K value?
5. Blend between cross-sections: **straight-line by station** (smooth edges, Civil 3D's and IFC's
   default), with an eased option later?
6. Profile view: **QGIS's own Elevation Profile first** (view only; edit in the table), a
   Blender profile view with dragging later?
7. Order: **stations → A → B → Blender profile view**?
