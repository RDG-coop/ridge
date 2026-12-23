"""What the rolling diagnostics file says by itself (0.56.3, Fen 261213: "while we're building, I wonder if those
diagnostics files can be really robust so you get lots of info").

The file (`log.follow`, `team.diagnostics_file`) held what went wrong and what was slow. It now also says, in one
line each and never more often than something happens:

* **at each opening** (`opened`): the app and its version, the computer, the project's file format, its terrain
  mode, and how much is in it (phases, states, operations by kind, plants, hardscape);
* **at each Refresh** (`refreshed`): what it did, in which phase and state, how many tiles were written, and each
  operation's seconds, with whether it was worked out or replayed from before;
* **for a retaining wall when it is graded** (`wall_graded`, from `wallop.apply`): its length, what it retains,
  how much it moved the ground and how far from itself.

Each app adds what only it knows (Blender: every step of the view's seconds, and a check of the view after each
update; QGIS: which layers were kept with edits waiting). Nothing here may fail an opening or a Refresh: every
function says what went wrong in the log and returns."""

from __future__ import annotations

import platform

from . import log


def opened(session, app: str) -> None:
    """One line about the project just opened and where (app: "Blender 5.3.0", "QGIS 4.4.0 (Qt 6.11.3)")."""
    try:
        from . import __version__, grading, operations, phases, plants, states, wallop
        from .terrain_display import terrain_mode

        p = session.project
        ops = [o for s in states.states(p) if states.is_base(p, s["id"]) for o in operations.operations(p, s["id"])]
        kinds: dict = {}
        for o in ops:
            k = "Retaining wall" if wallop.is_wall(o) else (grading.kind_of(o) or "TIN")
            kinds[k] = kinds.get(k, 0) + 1
        m = p.model
        counts = {
            "plants": len(plants.plants(p)),
            "hardscape": len(m.by_type("IfcPavement")) + len(m.by_type("IfcStair")),
            "buildings": len(m.by_type("IfcBuilding")),
        }
        log.note(
            f"Ridge {__version__} in {app} on {platform.system()} {platform.release()} ({platform.machine()}), "
            f"Python {platform.python_version()}. File format {p.format_version}; terrain mode {terrain_mode(p)}; "
            f"{len(phases.phases(p))} phase(s), {len(states.states(p))} iteration(s); operations: "
            + (", ".join(f"{n} {k}" for k, n in sorted(kinds.items())) or "none")
            + "; "
            + ", ".join(f"{n} {k}" for k, n in counts.items())
        )
    except Exception as e:  # never in the way of opening
        log.caught(e, "noting what was opened in the diagnostics")


def refreshed(session, report: dict, said: str) -> None:
    """One line about the Refresh just done: what it said, where, the tiles, and each operation's time."""
    try:
        from . import operations

        p = session.project
        terrain = (report.get("terrain") or {}).values()
        tiles = "; ".join(
            f"tiles written {sum(int(t.get('written', 0)) for t in terrain)}, kept "
            f"{sum(int(t.get('kept', 0)) for t in terrain)}, removed {sum(int(t.get('removed', 0)) for t in terrain)}"
            for _ in (0,)
            if any(not t.get("skipped") for t in terrain)
        )
        ran = []
        if tiles:
            for op in operations.operations(p, session.sid):
                i = operations.info(p, op)
                if i.get("off"):
                    ran.append(f"{op.Name} off")
                elif i.get("error"):
                    ran.append(f"{op.Name} FAILED ({str(i['error'])[:80]})")
                elif "seconds" in i:
                    ran.append(f"{op.Name} {float(i['seconds']):.1f} s{' (replayed)' if i.get('reused') else ''}")
        line = f"Refresh: {said} | {session.phase_name()}, {session.state_name()}"
        if tiles:
            line += f" | {tiles} | " + ", ".join(ran)
        log.note(line)
    except Exception as e:  # never in the way of a Refresh
        log.caught(e, "noting the Refresh in the diagnostics")


def wall_graded(el, shape, changes: list) -> None:
    """One line about a retaining wall as it was just graded. changes: [(xy, before z, after z)] per tile."""
    try:
        import numpy as np
        import shapely

        moved, far, tiles = 0.0, 0.0, 0
        for xy, z0, z1 in changes:
            dz = np.abs(np.asarray(z1, float) - np.asarray(z0, float))
            k = np.isfinite(dz) & (dz > 0.03 * shape.ft)
            if k.any():
                tiles += 1
                moved = max(moved, float(dz[k].max()))
                far = max(far, float(shapely.distance(shape.wall, shapely.points(np.asarray(xy)[k])).max()))
        rise = shape.plan.high - shape.plan.low
        rise = float(np.nanmax(rise)) if np.isfinite(rise).any() else 0.0
        sides = {s: int(np.isfinite(f["far"]).sum()) for s, f in shape.first.items()}
        log.note(
            f"Retaining wall {el.Name}: {shape.length:.1f} long, retains up to {rise:.2f}; a base met on the left at "
            f"{sides['left']} of {len(shape.d)} points and on the right at {sides['right']}; the terrain's own "
            f"points moved by up to {moved:.2f}, none further than {far:.1f} from the wall, in {tiles} tile(s)"
        )
    except Exception as e:  # never in the way of the grading
        log.caught(e, f"noting the retaining wall {getattr(el, 'Name', '')} in the diagnostics")
