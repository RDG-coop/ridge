"""From Ridge Points: its GeoPackage chosen on this computer, its trees and buildings brought in, again or taken
out, and its settings (fromscan.py).

The session's part that was `HostSession.ScanMixin` (moved in 0.105.3, the outside review of 0.102.0's R5: the
session composed of services); `session.scan` in both apps.
"""

from __future__ import annotations


class ScanService:
    """Ridge Points' part of the session: the file chosen is this computer's, so it outlives a project."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- From Ridge Points (0.32, Fen 261206; renamed 0.33)

    scan_path = ""  # Ridge Points' GeoPackage (about this computer: never in the IFC)
    scan_run = None  # fromscan.ScanRun, read when chosen
    scan_last: tuple = ()  # what bringing it in last did, said

    def set_scan_file(self, path) -> None:
        """Choose the point cloud plugin's GeoPackage; raises fromscan.ScanFileError, said plainly."""
        from pathlib import Path

        from . import fromscan

        said = ()
        try:
            run = fromscan.open_run(path)
        except fromscan.ScanFileError as e:
            # 0.100.0: another of Ridge Points' files picked (its scan paths, say): its run file found and said
            other = fromscan.find_run_beside(path) if Path(path).exists() else None
            if other is None or Path(other) == Path(path):
                where = '"Ridge Points to Ridge_<site>_<date>.gpkg" in the project folder (<site>_points.gpkg'
                where += " before)"
                raise fromscan.ScanFileError(f"{e}. Ridge Points' file is {where}") from e
            run = fromscan.open_run(other)
            said = (f"{Path(path).name} isn't Ridge Points' run file: {Path(other).name} was taken instead (in "
                    f"{Path(other).parent.name})",)  # fmt: skip
            path = other
        self.scan_path, self.scan_run, self.scan_last = str(path), run, said

    def scan_lines(self) -> list[str]:
        from . import panel

        label = f"{self.scan_run.label}: {self.scan_run.contents}" if self.scan_run is not None else ""
        return panel.scan_lines(label, list(self.scan_last))

    def _scan(self):
        from . import fromscan

        if self.scan_run is None:
            raise fromscan.ScanFileError("Choose Ridge Points' file (<site>_points.gpkg) first")
        return fromscan.open_run(self.scan_run.path)  # (read again: a new run may have been written since)

    def bring_in_scan_trees(self, progress=None):
        """The scan's trees as existing plants (on the existing ground). Returns the fromscan.Brought. progress:
        fn(fraction) (0.99.0)."""
        import time

        from . import fromscan, log

        run = self._scan()
        t0 = time.perf_counter()
        got = fromscan.bring_in_trees(self.project, run, progress=progress)
        try:  # (0.105.27) each tree's own crown, from its points in the project's point clouds
            kept, notes = fromscan.keep_crowns(self.project)
            if kept:
                got.notes.append(f"{kept} trees' own crowns kept from the point cloud (for their shade)")
            got.notes.extend(notes)
        except Exception as e:  # noqa: BLE001 (never in the way of bringing them in: said)
            log.caught(e, "keeping the scanned trees' crowns")
        log.note(f"Brought in from Ridge Points: {'; '.join(got.said())} ({time.perf_counter() - t0:.1f} s)")
        self.scan_run, self.scan_last = run, tuple(got.said())
        self.session.ifc_dirty = True
        return got

    def bring_in_scan_buildings(self, progress=None):
        """The scan's buildings (light, or full IFC, as the settings say). progress: fn(fraction) (0.100.0)."""
        import time

        from . import fromscan, log

        run = self._scan()
        t0 = time.perf_counter()
        got = fromscan.bring_in_buildings(self.project, run, progress=progress)
        log.note(f"Brought in from Ridge Points: {'; '.join(got.said())} ({time.perf_counter() - t0:.1f} s)")
        self.scan_run, self.scan_last = run, tuple(got.said())
        self.session.ifc_dirty = True
        return got

    def bring_in_scan_again(self, progress=None):
        """Bring in again (0.102.0, Fen 261220: "should there be a 're-import' button to refresh the file?"): the file
        read again, its trees then its buildings, one report. Returns ([the two Brought], what to say)."""

        def part(lo, hi):
            return (lambda f: progress(lo + (hi - lo) * float(f))) if progress else None

        trees = self.bring_in_scan_trees(progress=part(0.0, 0.5))
        buildings = self.bring_in_scan_buildings(progress=part(0.5, 1.0))
        self.scan_last = (*trees.said(), *buildings.said())
        return [trees, buildings], "; ".join(self.scan_last)

    def scan_came_in(self) -> dict:
        """What came from Ridge Points, counted for Remove what was brought in's question."""
        from . import fromscan

        got = fromscan.what_came_in(self.project)
        return {"trees": len(got["trees"]), "buildings": len(got["buildings"]),
                "changed": [el.Name or "?" for el, _k in got["changed"]]}  # fmt: skip

    def remove_scan_all(self, keep_changed: bool = True) -> str:
        """Remove what was brought in (0.102.0): every tree and building from Ridge Points (those changed
        here kept when asked). One step of Undo. Returns what was done."""
        from . import fromscan, log

        got = fromscan.remove_all(self.project, keep_changed=keep_changed)
        self.session.ifc_dirty = True
        self.session.timeline.forget_life()
        self.scan_last = ()
        said = (f"Taken out: {got['trees']:,} trees and {got['buildings']:,} buildings from Ridge Points"
                + (f"; {len(got['kept'])} changed here kept: " + ", ".join(got["kept"][:8])
                   + ("…" if len(got["kept"]) > 8 else "") if got["kept"] else ""))  # fmt: skip
        log.note(said)
        return said

    def forget_scan_file(self) -> None:
        """Let go of the file (0.102.0): none chosen; what was brought in stays."""
        self.scan_path, self.scan_run, self.scan_last = "", None, ()

    def scan_settings(self) -> dict:
        """Which trees are brought in and how scanned trees are shown (0.33): fromscan.settings."""
        from . import fromscan

        return fromscan.settings(self.project)

    def set_scan_setting(self, key, value) -> str:
        """key: within, min_height, min_confidence, show, buildings_as or trees_as. Returns what to say, "" for none
        (0.105.15: Points chosen with no point cloud in the project to show them from)."""
        from . import fromscan

        if key not in ("within", "min_height", "min_confidence", "show", "buildings_as", "trees_as"):
            raise KeyError(key)
        fromscan.set_settings(self.project, **{key: value})
        self.session.ifc_dirty = True
        return self.NO_POINTS if key == "show" and value == "points" and not self._has_clouds() else ""

    NO_POINTS = (
        "No point cloud in the project to show the trees' points from: the trees stay drawn as plants. Add Ridge "
        "Points' labeled cloud in Point Clouds (its “…_classified.copc.laz”), then choose Points"
    )

    def _has_clouds(self) -> bool:
        from . import pointclouds

        return bool(self.project is not None and pointclouds.point_clouds(self.project))

    def scan_hidden_trees(self) -> dict:
        """{GeoPackage file name: TreeIDs} whose points are hidden (Show as Plants), {} otherwise."""
        from . import fromscan

        if fromscan.settings(self.project)["show"] != "plants":
            return {}
        # 0.105.16 (Fen 261222, Site E, 2,697 scanned trees: a Refresh that changed nothing took 46 s; measured, 0.5 s
        # samples of Blender on his file: nearly all of open, Refresh and a redraw was here). Each tree asked for
        # every tree of its file again (`setdefault` works its second argument out whether it is needed or not):
        # 2,697 x 2,697 readings. One pass.
        out = {}
        for el in fromscan.scanned(self.project, "tree"):
            p = fromscan.cached_pset(el, fromscan.PSET) or {}
            src = p.get("Source")
            if not src:
                continue
            ids = out.setdefault(src, set())
            try:
                ids.add(int(p.get("SourceId")))
            except (TypeError, ValueError):
                pass
        return out

    def scan_plants_hidden(self) -> bool:
        """Show as Points: the scanned trees' plants not drawn (when there is a point cloud to show instead)."""
        from . import fromscan

        # (0.105.15, Fen 261222: "when I select show trees from points import as point cloud, it shows nothing": with
        # no point cloud in the project there are no points to show; the plants stay, and choosing Points says so)
        if self.project is None or fromscan.settings(self.project)["show"] != "points":
            return False
        return self._has_clouds()

    def export_scan_area(self, path) -> str:
        """The project area for Ridge Points' Boundary (0.100.0): what was written, said."""
        from . import fromscan

        out, acres = fromscan.export_area(self.project, path)
        return (f"The project area ({acres:,.1f} acres) written to {out.name}: open it in QGIS and choose it as "
                "Ridge Points' Boundary")  # fmt: skip
