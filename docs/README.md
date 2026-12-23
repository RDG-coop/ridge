# Ridge: start here

Ridge is a landscape design system by **Regenerative Design Group (RDG)**. One **IFC 4.3** file holds a whole
design: terrain, grading, plants, hardscape, buildings, soils, GIS context, point clouds, phases and design
states. **QGIS** (plan) and **Blender** (3D) are two editors of that one file. All the logic is in **Ridge Core**
(`core/`), pure Python on IfcOpenShell; the two plugins (`qgis/`, `blender/`) are thin.

This page is the road map. Whoever you are (a person or an agent), read it first.

## Who does what

- **Maintainers: Fen (GitHub `fenjoh`, RDG's landscape designer and Ridge's owner) and his Claude.** They own
  `main`. Only Fen merges pull requests from others and publishes releases. His Claude builds versions on
  `build/<version>` branches and merges its own builds into `main` once they are delivered and fully tested.
- **Contributors: RDG colleagues and their agents.** They work on a **fork**, open a **pull request**, and leave
  a **brief** of what they did (`docs/briefs/`). They never push to `main`, merge, bump the version or release.

## Get oriented (in this order)

1. **`AGENTS.md`** (at the top of the repository): the rules, the map of the code, the contribution contract.
   Read it whole, person or agent.
2. **`docs/STATUS.md`**: where Ridge stands now and what is next (one page).
3. **The open issues and pull requests on GitHub**: what is being worked on.
4. **`docs/ARCHITECTURE.md` §2** (goals, the working principles in §2.1, and the rules in §2.2): every change is
   checked against them.
5. **`CONTRIBUTING.md`**: the ten rules that protect the user's data and the repository, and where code goes.
6. Then only the part of `docs/ARCHITECTURE.md` that your work touches (it is long: use its section numbers),
   and the newest rows of `docs/DECISIONS.md` on that subject.

## Which document answers which question

| Question | Where |
|---|---|
| How is the code laid out? What must I keep to in each module? | `AGENTS.md`, "Map of the code" |
| What are the rules for contributing? What goes in a pull request? | `AGENTS.md`, "The contract"; `CONTRIBUTING.md` |
| How does a part of Ridge work now, and why? | `docs/ARCHITECTURE.md` (by subject) |
| Why was it decided that way? Is it settled? | `docs/DECISIONS.md` (newest first; "Settled" at the top) |
| What changed in a version? | `docs/CHANGELOG.md` (newest first) |
| What is happening now, what is next? | `docs/STATUS.md`, GitHub issues |
| How do I set up the tests and run them? | `docs/DEVELOPMENT.md` |
| What did someone do before me, and why? | `docs/briefs/` (one note per piece of work) |
| What does Ridge need from Ridge Points? | `docs/ridge-points/` (Ridge Points' contract is its own `docs/CONTRACT.md`) |
| How do the maintainers build, merge and release? | `docs/MAINTAINING.md` |

## Words used in Ridge

| Word | Meaning |
|---|---|
| Operation | A terrain operation, in the Terrain Operations list, graded in list order: Area (a pad), Alignment (a line with a cross-section; "Linear" in code), TIN, Retaining wall |
| Base, rails, daylight | An operation's base outline; the lines it is graded along (`rails.py`); where its slope meets the ground |
| Stations | Points along an Alignment carrying settings from there on (`stations.py`) |
| Phase, iteration | Time (`IfcTask`) and alternatives (`IfcGroup`); Base is the main iteration |
| Refresh | Apply the edits and regrade what changed |
| Draft, Exact | The terrain's two precisions (Terrain Precision) |
| Zones | The project area, the property and the surroundings, each with its own precision |
| Work Area, Plan, Section | Outlines and lines the view is cut to (display only) |
| Lib, office library | What the pulldowns offer (plants, materials, cross-sections), and RDG's shared folder of them |
| Ridge Points | RDG's separate point-cloud classifier; Ridge reads its GeoPackage |
| Check the view | Blender, Advanced › Testing: a self-check of what is drawn |
