"""Rasters a tool made for the project (e.g. Sun Shade's sun hours), recorded in the IFC so
the other app shows them: QGIS loads each as a layer in Terrain + Grading. RDG request (0.7.0):
"the result should be automatically loaded into QGIS".

Recorded on the IfcProject (Ridge_ResultRasters: name -> {path relative to the IFC, kind,
unit}); the files themselves sit in a folder beside the IFC ("<project> results").
"""

from __future__ import annotations

import json
from pathlib import Path

from .pset_cache import cached_pset
from .util import from_rel, portable_rel

PSET = "Ridge_ResultRasters"


class ResultRasters:
    def __init__(self, project):
        self.project = project

    def folder(self) -> Path:
        p = Path(self.project.path)
        return p.parent / f"{p.stem} results"

    def all(self) -> dict:
        ps = cached_pset(self.project.ifc_project, PSET) or {}
        out = {}
        for k, v in ps.items():
            if k == "id":
                continue
            try:
                out[k] = json.loads(v)
            except (TypeError, ValueError):
                continue
        return out

    def add(self, name, path, kind="", unit=""):
        rel = portable_rel(path, Path(self.project.path).parent)
        self.project._set_pset(
            self.project.ifc_project, PSET, {name: json.dumps({"path": rel, "kind": kind, "unit": unit})}
        )

    def path(self, name) -> Path | None:
        rec = self.all().get(name)
        if not rec:
            return None
        return from_rel(Path(self.project.path).parent, rec["path"]).resolve()
