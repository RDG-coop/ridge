"""The terrain analyses' part of the session: the analyses as a list, their options, Cut and Fill by Elevation's
switch, the balance box (0.38).

The session's part that was `HostSession.AnalysisMixin` (moved in 0.105.0, the outside review of 0.102.0's R5: the
session composed of services); `session.analyses` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class AnalysisService:
    """Terrain analyses (cut and fill per elevation band) for both apps' sessions: the same
    list, settings, results and report in QGIS and Blender. Results are kept in memory, one set
    per design state (Fen 261201: "analysis should be state dependent too"): an analysis run in
    one state shows only there, and another state shows its own (none until it is run there)."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    def _analysis_results(self) -> dict:
        """{guid: result or error} of the active design state."""
        if not hasattr(self, "_analyses"):
            self._analyses = {}
        return self._analyses.setdefault(self.session.sid, {})

    def _forget_analysis(self, guid) -> None:
        """Its results in every state forgotten (removed, or its settings changed: run again)."""
        for results in getattr(self, "_analyses", {}).values():
            results.pop(guid, None)

    def analysis_items(self):
        from . import panel

        return panel.analysis_items(self.project)

    def add_analysis(self, name, area, baseline=None) -> str:
        from .analysis import AnalysisDefinition

        d = AnalysisDefinition.create(self.project, name, area, baseline)
        self.session.ifc_dirty = True
        return d.guid

    def remove_analysis(self, guid):
        from .analysis import AnalysisDefinition

        AnalysisDefinition.get(self.project, guid).remove()
        self._forget_analysis(guid)
        self.session.ifc_dirty = True

    def rename_analysis(self, guid, name) -> bool:
        from .analysis import AnalysisDefinition

        changed = AnalysisDefinition.get(self.project, guid).rename(name)
        self.session.ifc_dirty = self.session.ifc_dirty or changed
        return changed

    def set_analysis_option(self, guid, key, value):
        from . import panel
        from .analysis import AnalysisDefinition

        if key in panel.FROM_CHOICES:  # the Area / Baseline / Box pulldowns (0.22, Fen 261203)
            if not value:
                return
            if value == panel.FROM_SELECTION:
                raise ValueError("From selection is read by the app (the selected feature or curve)")
            g = self.layer_geometry(str(value)[len(panel.FROM_LAYER) :], panel.FROM_CHOICES[key])
            if key == "bal_box_from":
                self.set_balance_box(guid, g)
            else:
                self.set_analysis_geometry(guid, **{key.split("_")[0]: g})
            return
        AnalysisDefinition.get(self.project, guid).set_param(key, value)
        self._forget_analysis(guid)  # settings changed: run again
        self.session.ifc_dirty = True

    def layer_geometry(self, layer, want):
        """A Ridge context layer's polygons as one (want "polygon"), or its longest line ("line"),
        in local coordinates."""
        import shapely

        from . import context_read as context

        gs = [context.feature_geometry_map(self.project, el) for el in context.features(self.project, layer)]
        if want == "polygon":
            polys = [g for g in gs if g is not None and g.geom_type in ("Polygon", "MultiPolygon")]
            if not polys:
                raise ValueError(f"“{layer}” has no polygons")
            g = shapely.union_all([shapely.force_2d(q) for q in polys]).buffer(0)
        else:
            lines = [shapely.force_2d(g) for g in gs if g is not None and "Line" in g.geom_type]
            if not lines:
                raise ValueError(f"“{layer}” has no lines")
            merged = shapely.line_merge(shapely.union_all(lines))
            g = max(shapely.get_parts(merged), key=lambda x: x.length)
        return self.project.geom_to_local(g)

    def set_analysis_geometry(self, guid, area=None, baseline=None):
        from .analysis import AnalysisDefinition

        AnalysisDefinition.get(self.project, guid).set_geometry(area, baseline)
        self._forget_analysis(guid)
        self.session.ifc_dirty = True

    def analysis_options(self, guid):
        from . import panel

        res = self._analysis_results().get(guid)
        if isinstance(res, Exception):
            return panel.analysis_options(self.project, guid, error=str(res), sid=self.session.sid)
        return panel.analysis_options(self.project, guid, res, sid=self.session.sid)

    def analysis_against(self, guid) -> str:
        """What an analysis measures against: its own choice, else Show cut and fill's."""
        from . import compare
        from .analysis import AnalysisDefinition

        own = AnalysisDefinition.get(self.project, guid).params.get("against") or ""
        return compare.resolve(self.project, self.session.sid, own) if own else self.session.compare_against()

    def analysis_result(self, guid):
        res = self._analysis_results().get(guid)
        return None if isinstance(res, Exception) else res

    # Cut and Fill Analysis By Elevation on (0.18.7, Fen 261201): its analyses shown, and run again
    # at each Refresh ("so i can Control Shift E when Im working in that mode")
    analyses_on = False  # (0.38, Fen 261208: Cut and Fill by Elevation off until asked for, as in Blender)

    def set_analyses_on(self, on) -> None:
        self.analyses_on = bool(on)

    def run_analyses_with_refresh(self, progress=None) -> dict:
        """Every shown analysis run again (after a Refresh, while Analyses are on). {guid: error
        text} for the ones that couldn't run (kept as their result: the list says so)."""
        from .analysis import AnalysisDefinition

        errors = {}
        if not self.analyses_on or self.project is None:
            return errors
        for d in AnalysisDefinition.all(self.project):
            if self.session.item_hidden("analyses", d.guid):
                continue
            if progress is not None:
                progress(None, f"Running the analysis {d.name}")
            try:
                self.run_analysis(d.guid)
            except Exception as e:  # (kept as its result; said in the list and the report)
                errors[d.guid] = str(e)
                log.caught(e, f"running the analysis {d.name}")
        return errors

    def run_analysis(self, guid):
        """Run on this phase's refreshed terrain against the chosen comparison terrain."""
        from .analysis import AnalysisDefinition, AnalysisError, run

        try:
            se = self.session
            res = run(self.project, se.sid, AnalysisDefinition.get(self.project, guid), se.compare_grid(),
                      self.analysis_against(guid))  # fmt: skip
        except AnalysisError as e:
            self._analysis_results()[guid] = e
            raise
        self._analysis_results()[guid] = res
        return res

    def set_balance_box(self, guid, box) -> None:
        """Balance by elevation's box (0.19.2): a polygon, local coordinates."""
        from .analysis import AnalysisDefinition

        if box is None or box.is_empty or box.geom_type not in ("Polygon", "MultiPolygon"):
            raise ValueError("The balance box is a polygon (QGIS) or a closed curve (Blender)")
        AnalysisDefinition.get(self.project, guid).set_param("bal_box", box.wkt)
        self.session.ifc_dirty = True

    def _balance_settings(self, guid) -> dict:
        import shapely

        from . import balance
        from .analysis import AnalysisDefinition

        d = AnalysisDefinition.get(self.project, guid)
        prm = d.params
        if not prm.get("bal_box"):
            raise balance.BalanceError("Set the balance box first: select a polygon, then Set balance box")
        box = shapely.from_wkt(prm["bal_box"])
        outside = d.area.difference(box) if d.area is not None else None
        st = {k: v for k, v in prm.items() if k.startswith("within_")}
        out = outside.wkt if outside is not None and not outside.is_empty else ""
        st.update(analysis=guid, analysis_name=d.name, box=box.wkt, against=self.analysis_against(guid),
                  band=float(prm["band"]), outside=out)  # fmt: skip
        return st

    def balance_within_box(self, guid, progress=None) -> list[str]:
        """Balance within box (0.19.3; 0.20.1, Fen 261202): four tries added to Terrain Operations in
        this state as Balance operations, the first switched on, each worked out at Refresh from the
        terrain as it stands at its place (after the operations before it), so each foot nets out
        against the analysis's comparison terrain, its area outside the box made up for too. Running
        it again replaces the analysis's earlier tries. Returns what was done, in words."""
        from . import balance_within, operations

        st = self._balance_settings(guid)
        old = balance_within.tries_of(self.project, self.session.sid, guid)
        for el in old:
            operations.remove(self.project, el, self.session.sid)
        self.session.balance_tries = []
        for n, word in enumerate(balance_within.TRIES, 1):
            el = balance_within.add_try(self.project, self.session.sid, word, n, st, enabled=n == 1)
            self.session.balance_tries.append(el.GlobalId)
        self.session.ifc_dirty = True
        was = f" (replacing the {len(old)} before)" if old else ""
        tries = ", ".join(balance_within.TRIES)
        return [
            f"Four tries added to Terrain Operations{was}: {tries}. The first is switched on: Refresh to work it "
            "out and see it. Each is worked out at Refresh from the terrain as it stands at its place in the list."
        ]

    def balance_preview(self, guid, progress=None):
        """The four tries side by side, each foot's net under each (Fen 261202), worked out from the
        terrain as it stands before the analysis's tries: a page in a temporary folder to look at.
        Returns its path."""
        import tempfile
        from pathlib import Path

        import shapely

        from . import balance_within
        from .analysis import volume_units

        st = self._balance_settings(guid)
        box = shapely.from_wkt(st["box"])
        outside = shapely.from_wkt(st["outside"]) if st["outside"] else None
        from . import operations
        from .refresh import refresh

        before = balance_within._BEFORE.get((id(self.project), self.session.sid, guid))
        mine = balance_within.tries_of(self.project, self.session.sid, guid)
        on = [el for el in mine if operations.enabled(self.project, el, self.session.sid)]
        on = [el for el in on if operations.info(self.project, el).get("report")]  # (worked out: in the terrain)
        off = []
        if on and before is None:  # (worked out before this session: the terrain without them, for a moment)
            for el in on:
                operations.set_value(self.project, el, self.session.sid, "enabled", False)
            off, on = on, []
            refresh(self.project, sid=self.session.sid)
        try:
            se = self.session
            ground = balance_within.Ground(self.project, se.sid, st["against"], se.compare_grid(),
                                           before if on else None)  # fmt: skip
            tries = balance_within.run(self.project, se.sid, st["against"], se.compare_grid(), st["band"], box,
                                       st, outside=outside, progress=progress, ground=ground)  # fmt: skip
            setup = balance_within.Setup(self.project, self.session.sid, ground, st["band"], box, st, False, outside)
        finally:
            if off:
                for el in off:
                    operations.set_value(self.project, el, self.session.sid, "enabled", True)
                refresh(self.project, sid=self.session.sid)
        conv, unit = volume_units(self.project)
        from . import report

        reference = dict(self.session.compare_choices()).get(st["against"], "the terrain it's measured against")
        around = report.Surroundings(
            self.project, self.session.sid, self.session.view_hidden(), sample=ground.reference.sample
        )
        page = balance_within.report_page(self.project, tries, setup, st["analysis_name"], conv, unit, reference,
                                          around=around)  # fmt: skip
        folder = Path(tempfile.mkdtemp(prefix="ridge-balance-"))
        pdf = folder / f"Balance Cut and Fill Volumes - {st['analysis_name']}.pdf"  # (a PDF: Fen 261203)
        pdf.write_bytes(report.pdf_of([page]))
        return pdf

    def export_analysis(self, guid, folder) -> list:
        """SVG pages and a CSV table into folder. Returns the files written."""
        from pathlib import Path

        from .report import AnalysisReport

        res = self.analysis_result(guid) or self.run_analysis(guid)
        unit = "m" if self.project.length_unit.is_metric else "ft"
        from .report import Surroundings

        around = Surroundings(self.project, self.session.sid, self.session.view_hidden(), surfaces=res.surfaces)
        rep = AnalysisReport(res, self.project, unit, around=around)
        files = rep.write_svgs(folder)
        files.append(rep.write_csv(Path(folder) / f"{files[0].stem.rsplit(' ', 1)[0]}.csv"))
        return files

    def preview_analysis(self, guid) -> tuple:
        """The report written to a temporary folder to look at, nothing saved by you (Fen 261130:
        "preview the PDF or output somehow, without having to export it all to the drive").
        Returns (files, page.html): one page showing every SVG page in order, for any browser."""
        import html
        import tempfile
        from pathlib import Path

        folder = Path(tempfile.mkdtemp(prefix="ridge-report-"))
        files = self.export_analysis(guid, folder)
        pages = [f for f in files if Path(f).suffix == ".svg"]
        title = html.escape(Path(pages[0]).stem.rsplit(" ", 1)[0]) if pages else "Report"
        imgs = "\n".join(f'<img src="{html.escape(Path(f).name)}" alt="page {k + 1}">' for k, f in enumerate(pages))
        page = folder / "preview.html"
        page.write_text(
            f"<!DOCTYPE html><meta charset='utf-8'><title>{title}</title>"
            "<style>body{background:#666;margin:0;padding:16px;display:flex;flex-direction:column;"
            "align-items:center;gap:16px}img{background:#fff;max-width:100%;box-shadow:0 2px 8px #0006}</style>"
            f"{imgs}",
            encoding="utf-8",
        )
        return files, page
