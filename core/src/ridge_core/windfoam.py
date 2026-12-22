"""A wind study's OpenFOAM case (0.103.0, Fen 261220: "Step 2 first"; "could this be something that Ridge would
handle automatically, and those meshes would live along side?"; the plan:
`docs/briefs/2026-12-20-claude-wind-plan.md`).

One case a wind direction, written by Ridge and run by OpenFOAM (GPL-3.0; the ESI line, v1912 or later; on a Mac the
native OpenFOAM app), in the project's cache folder: never in the IFC.

- **The frame.** The site turned so the wind blows along +x (the domain a box, its inlet at -x). Heights as the
  project's, in metres.
- **The ground** (`ground_stl`): the project's ground sampled on a grid over the whole domain, the bottom of the air.
- **Buildings** (`buildings_stl`): their closed meshes (walls, roofs), solid.
- **Trees**: each crown a cylinder of porous cells (topoSet), slowing the wind by its leaves: a Darcy-Forchheimer
  drag F = 2 Cd LAD (Cd 0.2; the leaf area density by the season: in leaf, bare; an evergreen always in leaf).
- **The air**: steady RANS (simpleFoam, k-epsilon); at the inlet the atmospheric boundary layer of the site's
  roughness (atmBoundaryLayerInlet*: Uref at 10 m), the ground rough (nutkAtmRoughWallFunction).
- **The mesh**: blockMesh's box, cut by the ground and the buildings and refined near them (snappyHexMesh), checked
  (checkMesh) and said when it fails.
- **What is read back**: the wind at the study's points (a height above the ground, the heat map's grid), written by
  a `sets` function object at the end of the run; each point's speed over the station's 10 m open-field speed for the
  same wind (`wind.to_site`): the ratio the season's hours are multiplied by.

The case is only rewritten and run again when what it is made from changed (its fingerprint, `case_key`).
"""

from __future__ import annotations

import hashlib
import math
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

CD = 0.2  # a tree's drag coefficient
LAD_LEAF, LAD_BARE = 1.0, 0.25  # m²/m³: a crown's leaf area density, in leaf and bare
UREF = 10.0  # m/s at ZREF: the inlet's wind (the results are ratios: any speed will do)
ZREF = 10.0
NU = 1.5e-5
DETAIL = {  # (background cell m, ground level, buildings level, iterations): Fen 261220 "That sounds great"
    "draft": (6.0, 1, 2, 300),
    "fine": (3.0, 2, 3, 1000),
}
UPSTREAM, DOWNSTREAM, SIDES, TOP = 5.0, 10.0, 5.0, 6.0  # the domain round the study, in heights of what is tallest
LEAST_H = 10.0  # m: what is tallest, at least this (an open field's study still has air above it)


class FoamError(Exception):
    """OpenFOAM not there, or a step of the case that failed, said in words."""


# ---------------------------------------------------------------------------- finding OpenFOAM


def find(env=None) -> list[str] | None:
    """How OpenFOAM's commands are run here: [] when they are on the PATH (Linux packages), [launcher] for a launcher
    that runs a command given after it (the ESI line's etc/openfoam; the macOS app's), None when there is none.
    RIDGE_OPENFOAM names a launcher (or an installation folder with etc/openfoam) when it is somewhere else."""
    env = os.environ if env is None else env
    own = env.get("RIDGE_OPENFOAM", "")
    if own:
        p = Path(own)
        for cand in (p, p / "etc" / "openfoam", p / "Contents" / "Resources" / "etc" / "openfoam"):
            if cand.is_file():
                return [str(cand)]
    import glob

    for pattern in ("/Applications/OpenFOAM*.app/Contents/Resources/etc/openfoam",
                    str(Path.home() / "Applications" / "OpenFOAM*.app" / "Contents" / "Resources" / "etc"
                        / "openfoam"),
                    "/usr/lib/openfoam/openfoam*/etc/openfoam", "/opt/openfoam*/etc/openfoam",
                    "/usr/share/openfoam/etc/openfoam"):  # fmt: skip
        got = sorted(glob.glob(pattern))
        if got:
            return [got[-1]]
    if shutil.which("simpleFoam") and shutil.which("snappyHexMesh") and env.get("WM_PROJECT_DIR"):
        return []  # (its environment already set: a shell that sourced its bashrc)
    return None


# the native macOS build (downloaded, into Applications), and the ESI line's own page for the other systems
MAC_APP = "https://github.com/gerlero/openfoam-app/releases/latest"
WINDOWS_LINUX = "https://www.openfoam.com/news/main-news/openfoam-v2412"
INSTALL = ("OpenFOAM isn't installed. On a Mac: the OpenFOAM app (Download for Mac below), dragged into Applications "
           "and opened once; on Linux: your distribution's openfoam package. Ridge finds it there (or set "
           "RIDGE_OPENFOAM to its launcher)")  # fmt: skip
INSTALL_STEPS = (
    "Wind studies need OpenFOAM (free, GPL), installed once on this computer:",
    "1. Mac: Download for Mac (the .dmg for your Mac: Apple Silicon is arm64), open it, drag OpenFOAM into "
    "Applications",
    "2. Open OpenFOAM once from Applications (it sets itself up; macOS may ask you to allow it in Privacy & "
    "Security)",
    "3. Back in Ridge: nothing else; the Wind section finds it",
    "Windows or Linux: Other systems (OpenFOAM's own page)",
)


# ---------------------------------------------------------------------------- geometry


@dataclass
class Tree:
    x: float
    y: float
    bottom: float  # m, the crown's bottom (absolute)
    top: float
    radius: float
    evergreen: bool = False


@dataclass
class Study:
    """What one direction's case is made from, in metres, in the project's frame (x east, y north)."""

    ground: tuple  # (xs (nx,), ys (ny,), z (ny, nx)) the ground over the domain's footprint
    buildings: tuple  # (verts (n, 3), tris (m, 3))
    trees: list = field(default_factory=list)
    points: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))  # where the wind is read
    box: tuple = (0.0, 0.0, 0.0, 0.0)  # the study's area: (x0, y0, x1, y1)
    z0: float = 0.25  # the site's roughness length
    season: str = "summer"
    detail: str = "draft"


def turn(xy, angle) -> np.ndarray:
    """Points turned by angle (radians, counterclockwise) about the origin."""
    c, s = math.cos(angle), math.sin(angle)
    xy = np.asarray(xy, float)
    return np.column_stack([c * xy[:, 0] - s * xy[:, 1], s * xy[:, 0] + c * xy[:, 1]])


def frame_angle(from_deg: float) -> float:
    """The turn that makes a wind from `from_deg` (degrees clockwise from north, where it comes from) blow along
    +x."""
    to = math.radians(from_deg + 180.0)
    vx, vy = math.sin(to), math.cos(to)
    return -math.atan2(vy, vx)


def write_stl(path: Path, verts, tris, name: str) -> None:
    """An ASCII STL (its normals worked out)."""
    v = np.asarray(verts, float)
    t = np.asarray(tris, np.int64).reshape(-1, 3)
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    n = np.cross(b - a, c - a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    lines = [f"solid {name}"]
    for k in range(len(t)):
        lines.append(f" facet normal {n[k, 0]:.6e} {n[k, 1]:.6e} {n[k, 2]:.6e}\n  outer loop")
        for p in (a[k], b[k], c[k]):
            lines.append(f"   vertex {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}")
        lines.append("  endloop\n endfacet")
    lines.append(f"endsolid {name}")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def grid_tris(nx: int, ny: int) -> np.ndarray:
    r, c = np.meshgrid(np.arange(ny - 1), np.arange(nx - 1), indexing="ij")
    a = (r * nx + c).ravel()
    return np.concatenate([np.stack([a, a + 1, a + nx + 1], 1), np.stack([a, a + nx + 1, a + nx], 1)])


def tallest(st: Study) -> float:
    """What is tallest above the ground (m), LEAST_H at least."""
    xs, ys, z = st.ground
    base = float(np.nanmin(z))
    h = [LEAST_H]
    if len(st.buildings[0]):
        h.append(float(np.max(np.asarray(st.buildings[0])[:, 2])) - base)
    h += [t.top - base for t in st.trees]
    return max(h)


def domain(st: Study, angle: float) -> tuple:
    """The box (x0, y0, z0, x1, y1, z1) in the turned frame: the study's area turned, then UPSTREAM, DOWNSTREAM, SIDES
    and TOP heights of what is tallest round it; its floor below the ground."""
    x0, y0, x1, y1 = st.box
    corners = turn(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]), angle)
    h = tallest(st)
    lo, hi = corners.min(axis=0), corners.max(axis=0)
    z = st.ground[2]
    zmin, zmax = float(np.nanmin(z)), float(np.nanmax(z))
    return (lo[0] - UPSTREAM * h, lo[1] - SIDES * h, zmin - 2.0, hi[0] + DOWNSTREAM * h, hi[1] + SIDES * h,
            zmax + TOP * h)  # fmt: skip


def footprint(st: Study, angle: float) -> np.ndarray:
    """The domain's footprint in the project's frame (its four corners): where the ground must be sampled."""
    d = domain(st, angle)
    return turn(np.array([[d[0], d[1]], [d[3], d[1]], [d[3], d[4]], [d[0], d[4]]]), -angle)


# ---------------------------------------------------------------------------- the case


def case_key(st: Study, from_deg: float) -> str:
    h = hashlib.sha1()
    for a in (np.asarray(st.ground[2], np.float32), np.asarray(st.buildings[0], np.float32),
              np.asarray(st.buildings[1], np.int64), np.asarray(st.points, np.float32)):  # fmt: skip
        h.update(np.ascontiguousarray(a).tobytes())
    h.update(repr((sorted((round(t.x, 2), round(t.y, 2), round(t.bottom, 2), round(t.top, 2), round(t.radius, 2),
                          t.evergreen) for t in st.trees), st.box, st.z0, st.season, st.detail, round(from_deg, 3),
                   CD, LAD_LEAF, LAD_BARE, DETAIL[st.detail], 1)).encode())  # fmt: skip
    return h.hexdigest()[:16]


HEADER = """FoamFile
{{
    version     2.0;
    format      ascii;
    class       {cls};
    object      {obj};
}}
"""


def _file(path: Path, cls: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HEADER.format(cls=cls, obj=path.name) + body, encoding="ascii")


def _vec(p) -> str:
    return f"({p[0]:.6f} {p[1]:.6f} {p[2]:.6f})"


def write_case(folder: Path, st: Study, from_deg: float) -> dict:
    """The case for the wind from `from_deg`, written in folder (made again from nothing). Returns what it is:
    {"angle", "box", "cells", "points"}."""
    folder = Path(folder)
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "constant" / "triSurface").mkdir(parents=True)
    angle = frame_angle(from_deg)
    box = domain(st, angle)
    cell, lv_ground, lv_build, iters = DETAIL[st.detail]
    xs, ys, z = st.ground
    foot = footprint(st, angle)
    if (foot[:, 0].min() < xs[0] or foot[:, 0].max() > xs[-1] or foot[:, 1].min() < ys[0]
            or foot[:, 1].max() > ys[-1]):  # fmt: skip
        raise FoamError("The ground given doesn't reach the whole of the air round the study (Ridge samples it over "
                        "the domain: footprint)")  # fmt: skip
    if not np.isfinite(z).all():
        raise FoamError("The ground has holes over the air round the study: it must be whole")
    gx, gy = np.meshgrid(xs, ys)
    gv = np.column_stack([turn(np.column_stack([gx.ravel(), gy.ravel()]), angle), np.asarray(z, float).ravel()])
    write_stl(folder / "constant" / "triSurface" / "ground.stl", gv, grid_tris(len(xs), len(ys)), "ground")
    bv, bt = st.buildings
    has_buildings = len(bt) > 0
    if has_buildings:
        bv = np.asarray(bv, float)
        write_stl(folder / "constant" / "triSurface" / "buildings.stl",
                  np.column_stack([turn(bv[:, :2], angle), bv[:, 2]]), bt, "buildings")  # fmt: skip
    # the background box
    nx = max(int(math.ceil((box[3] - box[0]) / cell)), 4)
    ny = max(int(math.ceil((box[4] - box[1]) / cell)), 4)
    nz = max(int(math.ceil((box[5] - box[2]) / (cell * 1.5))), 6)
    v = [
        (box[0], box[1], box[2]),
        (box[3], box[1], box[2]),
        (box[3], box[4], box[2]),
        (box[0], box[4], box[2]),
        (box[0], box[1], box[5]),
        (box[3], box[1], box[5]),
        (box[3], box[4], box[5]),
        (box[0], box[4], box[5]),
    ]
    _file(folder / "system" / "blockMeshDict", "dictionary", f"""
convertToMeters 1;
vertices ( {" ".join(_vec(p) for p in v)} );
blocks ( hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading (1 1 4) );
boundary
(
    inlet {{ type patch; faces ((0 4 7 3)); }}
    outlet {{ type patch; faces ((1 2 6 5)); }}
    sides {{ type patch; faces ((0 1 5 4) (3 7 6 2)); }}
    top {{ type patch; faces ((4 5 6 7)); }}
    floor {{ type wall; faces ((0 3 2 1)); }}
);
""")  # fmt: skip
    # cut by the ground (and the buildings), refined near them
    zmax_ground = float(np.nanmax(z))
    inside = ((box[0] + box[3]) / 2, (box[1] + box[4]) / 2, zmax_ground + 0.6 * (box[5] - zmax_ground))
    geo = "    ground.stl { type triSurfaceMesh; name ground; }\n"
    ref = f"        ground {{ level ({lv_ground} {lv_ground}); patchInfo {{ type wall; }} }}\n"
    if has_buildings:
        geo += "    buildings.stl { type triSurfaceMesh; name buildings; }\n"
        ref += f"        buildings {{ level ({lv_build} {lv_build}); patchInfo {{ type wall; }} }}\n"
    _file(folder / "system" / "snappyHexMeshDict", "dictionary", f"""
castellatedMesh true;
snap true;
addLayers false;
geometry
{{
{geo}}};
castellatedMeshControls
{{
    maxLocalCells 2000000;
    maxGlobalCells 8000000;
    minRefinementCells 10;
    maxLoadUnbalance 0.10;
    nCellsBetweenLevels 3;
    features ( );
    refinementSurfaces
    {{
{ref}    }}
    resolveFeatureAngle 30;
    refinementRegions {{ }}
    locationInMesh {_vec(inside)};
    allowFreeStandingZoneFaces true;
}}
snapControls
{{
    nSmoothPatch 3;
    tolerance 2.0;
    nSolveIter 30;
    nRelaxIter 5;
    nFeatureSnapIter 10;
    implicitFeatureSnap false;
    explicitFeatureSnap false;
    multiRegionFeatureSnap false;
}}
addLayersControls
{{
    relativeSizes true;
    layers {{ }}
    expansionRatio 1.0;
    finalLayerThickness 0.3;
    minThickness 0.1;
    nGrow 0;
    featureAngle 60;
    nRelaxIter 3;
    nSmoothSurfaceNormals 1;
    nSmoothNormals 3;
    nSmoothThickness 10;
    maxFaceThicknessRatio 0.5;
    maxThicknessToMedialRatio 0.3;
    minMedialAxisAngle 90;
    nBufferCellsNoExtrude 0;
    nLayerIter 50;
}}
meshQualityControls
{{
    maxNonOrtho 65;
    maxBoundarySkewness 20;
    maxInternalSkewness 4;
    maxConcave 80;
    minVol 1e-13;
    minTetQuality -1e30;
    minArea -1;
    minTwist 0.02;
    minDeterminant 0.001;
    minFaceWeight 0.05;
    minVolRatio 0.01;
    minTriangleTwist -1;
    nSmoothScale 4;
    errorReduction 0.75;
}}
mergeTolerance 1e-6;
""")  # fmt: skip
    # the trees: their crowns' cells, a zone
    leaf = st.season != "winter"
    trees = [t for t in st.trees if t.top > t.bottom and t.radius > 0]
    if trees:
        acts = []
        for k, t in enumerate(trees):
            c = turn(np.array([[t.x, t.y]]), angle)[0]
            act = "new" if k == 0 else "add"
            p1, p2 = _vec((c[0], c[1], t.bottom)), _vec((c[0], c[1], t.top))
            acts.append(f"""    {{ name crowns; type cellSet; action {act}; source cylinderToCell;
      sourceInfo {{ p1 {p1}; p2 {p2}; radius {t.radius:.4f}; }} }}""")
        acts.append("    { name trees; type cellZoneSet; action new; source setToCellZone; "
                    "sourceInfo { set crowns; } }")  # fmt: skip
        _file(folder / "system" / "topoSetDict", "dictionary", "actions\n(\n" + "\n".join(acts) + "\n);\n")
        lad = np.mean([LAD_LEAF if (leaf or t.evergreen) else LAD_BARE for t in trees])
        f = 2.0 * CD * lad
        _file(folder / "constant" / "fvOptions", "dictionary", f"""
trees
{{
    type            explicitPorositySource;
    active          yes;
    explicitPorositySourceCoeffs
    {{
        selectionMode   cellZone;
        cellZone        trees;
        type            DarcyForchheimer;
        DarcyForchheimerCoeffs
        {{
            d   (0 0 0);
            f   ({f:.5f} {f:.5f} {f:.5f});
            coordinateSystem
            {{
                origin  (0 0 0);
                e1      (1 0 0);
                e2      (0 1 0);
            }}
        }}
    }}
}}
""")  # fmt: skip
    _physics(folder, st, box, iters)
    pts = np.asarray(st.points, float)
    _file(folder / "system" / "controlDict", "dictionary", f"""
application     simpleFoam;
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         {iters};
deltaT          1;
writeControl    timeStep;
writeInterval   {iters};
purgeWrite      1;
writeFormat     ascii;
writePrecision  6;
writeCompression off;
timeFormat      general;
timePrecision   6;
runTimeModifiable false;
functions {{ }}
""")  # fmt: skip
    (folder / "ridge_case.txt").write_text(f"{case_key(st, from_deg)}\n{from_deg}\n", encoding="ascii")
    return {"angle": angle, "box": box, "cells": nx * ny * nz, "points": len(pts)}


def _physics(folder: Path, st: Study, box, iters: int) -> None:
    zg = float(np.nanmin(st.ground[2]))
    _file(folder / "constant" / "transportProperties", "dictionary", f"transportModel Newtonian;\nnu {NU};\n")
    _file(folder / "constant" / "turbulenceProperties", "dictionary",
          "simulationType RAS;\nRAS\n{\n    RASModel kEpsilon;\n    turbulence on;\n    printCoeffs off;\n"
          "    kEpsilonCoeffs { Cmu 0.09; C1 1.44; C2 1.92; sigmak 1.0; sigmaEps 1.11; }\n}\n")  # fmt: skip
    abl = (f"flowDir (1 0 0); zDir (0 0 1); Uref {UREF}; Zref {ZREF}; z0 uniform {st.z0}; zGround uniform {zg}; "
           "value $internalField;")  # fmt: skip
    walls = "ground|buildings|floor"
    kappa, cmu = 0.41, 0.09
    ustar = kappa * UREF / math.log((ZREF + st.z0) / st.z0)
    k0 = ustar**2 / math.sqrt(cmu)
    e0 = ustar**3 / (kappa * (ZREF + st.z0))
    fields = {
        "U": ("volVectorField", "[0 1 -1 0 0 0 0]", f"uniform ({UREF} 0 0)",
              {"inlet": f"type atmBoundaryLayerInletVelocity; {abl}",
               "outlet": "type inletOutlet; inletValue uniform (0 0 0); value $internalField;",
               "sides|top": "type slip;", walls: "type noSlip;"}),
        "p": ("volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0",
              {"inlet": "type zeroGradient;", "outlet": "type fixedValue; value uniform 0;",
               "sides|top": "type slip;", walls: "type zeroGradient;"}),
        "k": ("volScalarField", "[0 2 -2 0 0 0 0]", f"uniform {k0:.6f}",
              {"inlet": f"type atmBoundaryLayerInletK; {abl}",
               "outlet": "type inletOutlet; inletValue $internalField; value $internalField;",
               "sides|top": "type slip;", walls: "type kqRWallFunction; value $internalField;"}),
        "epsilon": ("volScalarField", "[0 2 -3 0 0 0 0]", f"uniform {e0:.6f}",
                    {"inlet": f"type atmBoundaryLayerInletEpsilon; {abl}",
                     "outlet": "type inletOutlet; inletValue $internalField; value $internalField;",
                     "sides|top": "type slip;", walls: "type epsilonWallFunction; value $internalField;"}),
        "nut": ("volScalarField", "[0 2 -1 0 0 0 0]", "uniform 0",
                {"inlet": "type calculated; value uniform 0;", "outlet": "type calculated; value uniform 0;",
                 "sides|top": "type slip;", "ground|floor": f"type nutkAtmRoughWallFunction; z0 uniform {st.z0}; "
                 "value uniform 0;", "buildings": "type nutkWallFunction; value uniform 0;"}),
    }  # fmt: skip
    for name, (cls, dims, internal, bcs) in fields.items():
        bf = "\n".join(f'    "({k})" {{ {v} }}' for k, v in bcs.items())
        _file(
            folder / "0.orig" / name,
            cls,
            f"dimensions {dims};\ninternalField {internal};\nboundaryField\n{{\n{bf}\n}}\n",
        )
    _file(folder / "system" / "fvSchemes", "dictionary", """
ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; grad(U) cellLimited Gauss linear 1; }
divSchemes
{
    default none;
    div(phi,U) bounded Gauss linearUpwindV grad(U);
    div(phi,k) bounded Gauss upwind;
    div(phi,epsilon) bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited 0.5; }
interpolationSchemes { default linear; }
snGradSchemes { default limited 0.5; }
wallDist { method meshWave; }
""")  # fmt: skip
    _file(folder / "system" / "fvSolution", "dictionary", """
solvers
{
    p { solver GAMG; smoother GaussSeidel; tolerance 1e-6; relTol 0.1; }
    "(U|k|epsilon)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-6; relTol 0.1; }
}
SIMPLE
{
    nNonOrthogonalCorrectors 1;
    consistent yes;
    residualControl { p 1e-4; U 1e-5; "(k|epsilon)" 1e-5; }
}
relaxationFactors
{
    equations { U 0.8; ".*" 0.7; }
    fields { p 0.9; }
}
""")  # fmt: skip


# ---------------------------------------------------------------------------- running it


STEPS = ("blockMesh", "snappyHexMesh", "topoSet", "checkMesh", "simpleFoam")


def run(folder: Path, launcher: list[str] | None = None, progress=None, cancel=None) -> None:
    """The case's steps in order, each's output in log.<step>; FoamError in words when one fails (its log's last
    lines). progress(fraction, what); cancel(): True to stop (the step running is stopped)."""
    folder = Path(folder)
    launcher = find() if launcher is None else launcher
    if launcher is None:
        raise FoamError(INSTALL)
    steps = [s for s in STEPS if s != "topoSet" or (folder / "system" / "topoSetDict").exists()]
    for k, step in enumerate(steps):
        if progress is not None:
            progress(k / len(steps), step)
        args = {"snappyHexMesh": ["-overwrite"], "checkMesh": ["-latestTime"]}.get(step, [])
        if step == "simpleFoam":
            if (folder / "0").exists():
                shutil.rmtree(folder / "0")
            shutil.copytree(folder / "0.orig", folder / "0")
        log = folder / f"log.{step}"
        with open(log, "w", encoding="utf-8") as fh:
            proc = subprocess.Popen([*launcher, step, *args, "-case", str(folder)], stdout=fh,
                                    stderr=subprocess.STDOUT, cwd=str(folder))  # fmt: skip
            while True:
                try:
                    proc.wait(timeout=1.0)
                    break
                except subprocess.TimeoutExpired:
                    if cancel is not None and cancel():
                        proc.kill()
                        raise FoamError("Stopped") from None
        text = log.read_text(encoding="utf-8", errors="replace")
        failed = proc.returncode != 0 or "FOAM FATAL" in text
        if step == "checkMesh" and "Failed" in text and "mesh checks" in text:
            failed = True
        if failed:
            tail = "\n".join(text.strip().splitlines()[-12:])
            raise FoamError(f"OpenFOAM's {step} failed (its log: {log}):\n{tail}")
    if progress is not None:
        progress(1.0, "done")


def _body(text: str) -> str:
    """An OpenFOAM list file's list: what is between the first "(" after its count and the last ")"."""
    head = text.find("FoamFile")
    if head >= 0:
        text = text[text.index("}", head) + 1 :]
    a, b = text.index("("), text.rindex(")")
    return text[a + 1 : b]


def _numbers(text: str) -> np.ndarray:
    return np.array(text.replace("(", " ").replace(")", " ").split(), float)


def last_time(folder: Path) -> Path:
    times = []
    for p in Path(folder).iterdir():
        try:
            if p.is_dir() and float(p.name) > 0:
                times.append((float(p.name), p))
        except ValueError:
            continue
    if not times:
        raise FoamError("The run wrote no results")
    return max(times)[1]


def cell_centres(folder: Path) -> np.ndarray:
    """Each cell's centre (n, 3): the mean of its faces' middles (the mesh's own files, constant/polyMesh)."""
    import re

    mesh = Path(folder) / "constant" / "polyMesh"
    pts = _numbers(_body((mesh / "points").read_text(encoding="ascii", errors="replace"))).reshape(-1, 3)
    faces_text = _body((mesh / "faces").read_text(encoding="ascii", errors="replace"))
    faces = re.findall(r"\d+\(([^)]*)\)", faces_text)
    sizes = np.array([f.count(" ") + 1 for f in faces])
    flat = np.array(" ".join(faces).split(), np.int64)
    which = np.repeat(np.arange(len(faces)), sizes)
    mid = np.zeros((len(faces), 3))
    np.add.at(mid, which, pts[flat])
    mid /= sizes[:, None]
    owner = _numbers(_body((mesh / "owner").read_text(encoding="ascii", errors="replace"))).astype(np.int64)
    neigh = _numbers(_body((mesh / "neighbour").read_text(encoding="ascii", errors="replace"))).astype(np.int64)
    n = int(owner.max()) + 1
    tot, cnt = np.zeros((n, 3)), np.zeros(n)
    np.add.at(tot, owner, mid[: len(owner)])
    np.add.at(cnt, owner, 1)
    np.add.at(tot, neigh, mid[: len(neigh)])
    np.add.at(cnt, neigh, 1)
    return tot / np.maximum(cnt, 1)[:, None]


def field_values(folder: Path, name: str = "U") -> np.ndarray:
    """A field's values in each cell at the run's last time ((n, 3) for a vector)."""
    text = (last_time(folder) / name).read_text(encoding="ascii", errors="replace")
    at = text.index("internalField")
    rest = text[at:]
    if "nonuniform" not in rest[: rest.index("(")]:
        raise FoamError(f"The run's {name} is the same everywhere: it did not run")
    end = rest.index("boundaryField")
    body = rest[:end]
    return _numbers(body[body.index("(") : body.rindex(")") + 1]).reshape(-1, 3)


def sample(centres: np.ndarray, values: np.ndarray, points: np.ndarray, near: int = 4, reach: float = 6.0):
    """The values at points: the inverse-distance mean of the `near` nearest cells' (nan with none within reach)."""
    out = np.full((len(points), values.shape[1]), np.nan)
    if not len(points) or not len(centres):
        return out
    lo, hi = points.min(axis=0) - reach, points.max(axis=0) + reach
    keep = np.all((centres >= lo) & (centres <= hi), axis=1)
    c, v = centres[keep], values[keep]
    if not len(c):
        return out
    step = max(1, int(2e7 // max(len(c), 1)))
    for a in range(0, len(points), step):
        p = points[a : a + step]
        d2 = ((p[:, None, :] - c[None, :, :]) ** 2).sum(axis=2)
        k = min(near, len(c))
        idx = np.argpartition(d2, k - 1, axis=1)[:, :k]
        dd = np.sqrt(np.take_along_axis(d2, idx, axis=1))
        w = 1.0 / np.maximum(dd, 1e-6)
        w[dd > reach] = 0.0
        ws = w.sum(axis=1)
        got = (w[:, :, None] * v[idx]).sum(axis=1) / np.maximum(ws, 1e-30)[:, None]
        got[ws == 0] = np.nan
        out[a : a + step] = got
    return out


def ratios(folder: Path, st: Study, from_deg: float) -> np.ndarray:
    """Each study point's speed over the station's 10 m open-field speed for this wind (nan where there is no air
    there: inside a building, below the ground)."""
    from . import wind

    pts = np.asarray(st.points, float)
    if not len(pts):
        return np.zeros(0)
    angle = frame_angle(from_deg)
    tp = np.column_stack([turn(pts[:, :2], angle), pts[:, 2]])
    u = sample(cell_centres(folder), field_values(folder, "U"), tp)
    station = UREF / float(wind.to_site(1.0, ZREF, st.z0))  # (the station's 10 m speed that gives this inlet)
    return np.linalg.norm(u, axis=1) / station
