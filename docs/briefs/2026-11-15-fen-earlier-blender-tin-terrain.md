*A brief from Fen's earlier work, before Ridge: the conversation "Debugging Blender geometry nodes TIN terrain" (claude.ai, his previous account, last active Aug 2026). It records decisions and state, not the whole discussion.*

# Blender Geometry Nodes TIN terrain: brief

Aug 2026, Blender 4.2. Fen built a GN node group **`TERRAIN: TIN`** that takes a bounding area and
break objects (break lines/points) and triangulates a terrain. Debugging found the problem was in the
input data (break-line layout and density), not the triangulator: populate break lines well and the
TIN behaves. A Python script to dump a GN tree to text was written here (see the corridor grading
brief).

Relevance to Ridge: Ridge now builds terrain in Python from the DEM (Delatin, verified tolerance).
The future **terrain state chain** includes "surveyor contours (TIN) applied to the DEM"; Fen's
break-line TIN approach is the conceptual input for that step.
