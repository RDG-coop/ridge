"""Section Views' part of the session: the sections as a list, their lines, options, cuts and drawings (0.26; the
standard list 0.74.0).

The session's part that was `HostSession.SectionMixin` (moved in 0.105.0, the outside review of 0.102.0's R5: the
session composed of services); `session.sections` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401

DRAWINGS = "Drawings"  # in Ridge Files: where a section's PDF and DXF go when nowhere is said (0.105.54)


class SectionService:
    """Section views (0.26, Fen 261204; ridge_core.sectionviews) for both apps' sessions: the list
    of section lines, their settings, and the section as a drawing."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    section_exact = True  # cut as a solid (0.30); False: the draft cut, a modifier that drops triangles
    section_camera = ""  # the GlobalId of the section whose camera the views look through (Blender)
    section_cutting = ""  # the GlobalId of the section cutting the 3D views now (Blender; a view setting)
    sections_on = False  # 0.33 (Fen 261206): Section Views' main switch (a view setting); 0.38: off at first

    def section_items(self):
        from . import panel

        return panel.section_items(self.project)

    def section_options(self, guid):
        from . import panel

        if not guid or self.session._element(guid) is None:
            return None
        se = self.session
        return panel.section_options(self.project, guid, se.sid, se.app, self.section_cutting == guid,
                                     getattr(self, "section_camera", "") == guid, self.section_exact)  # fmt: skip

    def add_section(self, a, b=None, name=None) -> str:
        """A new section line between two points (local x, y), or along points (b None: a is (n, 2),
        bends and all); returns its GlobalId."""
        from .sectionviews import SectionLine

        have = {d.name for d in SectionLine.all(self.project)}
        k = len(have) + 1
        while name is None and f"Section {k}" in have:
            k += 1
        d = SectionLine.create(self.project, name or f"Section {k}", a, b)
        self.session.ifc_dirty = True
        return d.guid

    def middle_section_ends(self) -> tuple:
        """The two ends (local x, y) of a line through the middle of the model: west to east across the
        project's ground, half way up it (0.36, Fen 261208: a new section starts as "a line through the
        middle of the model")."""
        from . import terrain
        from .sectionviews import SectionError

        lo, hi = None, None
        for el in terrain.terrain_view(self.project, self.session.sid, "FINISHED").values():
            pts = terrain.read_surface(el).points
            if len(pts):
                a, b = pts[:, :2].min(axis=0), pts[:, :2].max(axis=0)
                lo = a if lo is None else np.minimum(lo, a)
                hi = b if hi is None else np.maximum(hi, b)
        if lo is None:
            raise SectionError("There is no terrain yet to put a section through: Refresh first")
        y = float((lo[1] + hi[1]) / 2.0)
        return (float(lo[0]), y), (float(hi[0]), y)

    def add_middle_section(self, name=None) -> str:
        """A new section line through the middle of the model; returns its GlobalId."""
        a, b = self.middle_section_ends()
        return self.add_section(a, b, name)

    def set_section_line(self, guid, a, b=None) -> None:
        """Its line: its points ((n, 2) local, bends and all: 0.31), or its two ends a and b."""
        from .sectionviews import SectionLine

        SectionLine.get(self.project, guid).set_line(a, b)
        self.session.ifc_dirty = True

    def set_section_option(self, guid, key, value) -> None:
        from .sectionviews import SectionLine

        sec = SectionLine.get(self.project, guid)
        if key == "flip":  # the switch: on, it faces the right of its line
            from .sectionviews import LEFT, RIGHT

            key, value = "facing", (RIGHT if value else LEFT)
        if key == "scale":
            value = float(value or 0.0)
        sec.set_param(key, value)
        self.session.ifc_dirty = True

    def flip_section(self, guid) -> str:
        from .sectionviews import FACINGS, SectionLine

        new = SectionLine.get(self.project, guid).flip()
        self.session.ifc_dirty = True
        return f"Now facing the {dict(FACINGS)[new].lower().split(' ')[0]} of its line"

    def rename_section(self, guid, name) -> bool:
        from .sectionviews import SectionLine

        if SectionLine.get(self.project, guid).rename(name):
            self.session.ifc_dirty = True
            return True
        return False

    def remove_section(self, guid) -> None:
        from .sectionviews import SectionLine

        SectionLine.get(self.project, guid).remove()
        if self.section_cutting == guid:
            self.section_cutting = ""
        self.session.ifc_dirty = True

    def section_cut(self, guid):
        """The section worked out as the design is now (sectionviews.Cut): the terrains, what is
        built, the plants as the timeline shows them, less what is hidden in the view."""
        from . import plants, sectionviews

        sec = sectionviews.SectionLine.get(self.project, guid)
        life = None
        if getattr(getattr(self.session, "timeline", None), "timeline_on", False):
            els = [el for t in plants.species_types(self.project).values()
                   for el in plants.plants_of(self.project, t, self.session.sid)]  # fmt: skip
            life = self.session.timeline.plant_life(els)
        hidden = {h.split(":", 1)[1] for h in self.session.view_hidden() if ":" in h}
        c = sectionviews.cut(self.project, self.session.sid, sec, self.session.compare_grid(), life, hidden=hidden)
        self.session._section_extras(c)
        return c

    def section_page(self, guid):
        import datetime

        from . import sectionviews

        c = self.section_cut(guid)
        sub = f"{self.project.path.stem if self.project.path else 'Ridge'}  ·  {self.session.phase_name()}, " \
              f"{self.session.state_name()}  ·  {datetime.date.today().isoformat()}"  # fmt: skip
        return sectionviews.page(self.project, c, sub, self.section_unit())

    def section_unit(self) -> str:
        from . import hardscape

        return "ft" if abs(hardscape._ft(self.project) - 1.0) < 0.01 else "m"

    def drawing_path(self, guid, kind: str = "pdf"):
        """Where a section's drawing goes when nowhere is said (0.105.54): "Section - <its name>.pdf" (or .dxf) in
        the project's Ridge Files › Drawings, beside the IFC; a project not saved yet, a temporary folder. The
        folder is not made here."""
        import tempfile
        from pathlib import Path

        from . import sectionviews, team

        name = sectionviews.SectionLine.get(self.project, guid).name
        safe = "".join(ch if ch.isalnum() or ch in " -_." else "_" for ch in name).strip() or "Section"
        if getattr(self.project, "path", None):
            folder = team.folder(Path(self.project.path), DRAWINGS, make=False)
        else:
            folder = Path(tempfile.mkdtemp(prefix="ridge-section-"))
        return folder / f"Section - {safe}.{kind}"

    def section_pdf(self, guid, folder=None, path=None):
        """The section drawing written as a PDF on the sheet the section says (0.105.54: at `path`, the file
        chosen; else in `folder`; else where `drawing_path` says). Returns the file written."""
        from pathlib import Path

        from . import report

        page = self.section_page(guid)
        pdf = Path(path) if path else (Path(folder) / self.drawing_path(guid).name if folder else
                                       self.drawing_path(guid))  # fmt: skip
        if pdf.suffix.lower() != ".pdf":
            pdf = pdf.with_name(pdf.name + ".pdf")
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(report.pdf_of([page]))
        log.did(f"Section drawing written as a PDF ({pdf.name})")
        return pdf

    def section_dxf(self, guid, path=None):
        """The section written as a DXF, at its true size (0.105.54; `cadexport.section_items`). Returns the file."""
        from pathlib import Path

        from . import cadexport

        c = self.section_cut(guid)
        layers, entities = cadexport.section_items(self.project, c, self.section_unit())
        dxf = Path(path) if path else self.drawing_path(guid, "dxf")
        if dxf.suffix.lower() != ".dxf":
            dxf = dxf.with_name(dxf.name + ".dxf")
        cadexport.write_dxf(dxf, layers, entities)
        log.did(f"Section written as a DXF ({dxf.name})")
        return dxf
