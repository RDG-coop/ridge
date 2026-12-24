"""0.105.54 (Fen 261224): a section's drawing saved where it is chosen, on a sheet chosen, and as a DXF."""

import re

import numpy as np
import pytest
import shapely
from test_sectionviews import proj  # noqa: F401 (the fixture)

from ridge_core import assemblies as asm
from ridge_core import cadexport, hardscape, pads, panel, sectionviews, states, svgpage
from ridge_core.hostsession import HostSession
from ridge_core.refresh import refresh


def _session(p):
    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    return s


def test_a_sections_pdf_is_saved_where_chosen_on_the_paper_chosen(proj, tmp_path):  # noqa: F811
    """Fen 261224: "under section, the Section Drawing export was never figured out. Can you make the PDF export
    actually work ... Can there be a standard paper size selector for the PDF too? Say all the Arch and Ansi paper
    sizes?" The drawing was written to a temporary folder, always on 17 x 11 in, and handed to the system to open.
    It is written to the file chosen, on the section's sheet; a scale asked for is true on that sheet."""
    p = proj
    pads.add_pad(p, shapely.box(20, -15, 40, 15), 309.0 - p.origin[2])
    refresh(p)
    s = _session(p)
    g = s.sections.add_section((-60.0, 0.0), (80.0, 0.0), name="A-A")
    names = [n for n, _w, _h in svgpage.PAPERS]
    assert {"ANSI A", "ANSI B", "ANSI C", "ANSI D", "ANSI E", "Arch A", "Arch B", "Arch C", "Arch D", "Arch E1",
            "Arch E"} == set(names)  # fmt: skip
    assert svgpage.paper_inches("Arch D") == (36.0, 24.0) and svgpage.paper_inches("nonsense") == (17.0, 11.0)
    fields = {f.key: (f, v) for f, v in s.sections.section_options(g).fields}
    assert fields["paper"][1] == "ANSI B" and [c for c, _l in fields["paper"][0].choices] == names
    assert fields["section_pdf"][0].type == "button" and fields["section_dxf"][0].type == "button"
    assert all(fields[k][0].group == panel.SECTION_DRAWING for k in ("paper", "section_pdf", "section_dxf"))

    def box(pdf):
        return [float(x) for x in re.search(rb"/MediaBox \[([^\]]+)\]", pdf.read_bytes()).group(1).split()]

    # as it was: 17 x 11 in (the default sheet), now at the place asked for
    out = s.sections.section_pdf(g, path=tmp_path / "drawings" / "my section")
    assert out == tmp_path / "drawings" / "my section.pdf" and out.read_bytes().startswith(b"%PDF")
    assert box(out) == pytest.approx([0, 0, 17 * 72, 11 * 72])
    # Arch D, 1 in = 10 ft: a 36 x 24 in page, the 140 ft line 14 in long on it
    s.sections.set_section_option(g, "paper", "Arch D")
    s.sections.set_section_option(g, "scale", 10.0)
    page = s.sections.section_page(g)
    assert page.size == (36 * 96, 24 * 96)
    out = s.sections.section_pdf(g, path=tmp_path / "d.pdf")
    assert box(out) == pytest.approx([0, 0, 36 * 72, 24 * 72])
    said = " ".join(a[2] for k, a in page.ops if k == "text")
    assert "1 in = 10 ft on Arch D (36 x 24 in)" in said
    ground = max((a[0] for k, a in page.ops if k == "poly" and len(a[0]) > 20), key=len)  # (the terrain's line)
    assert ground[-1][0] - ground[0][0] == pytest.approx(14 * 96, rel=0.01)
    with pytest.raises(sectionviews.SectionError, match="paper"):
        s.sections.set_section_option(g, "paper", "A4")
    # nowhere said: the project's Ridge Files > Drawings, beside the IFC
    p.path = tmp_path / "Site.ifc"
    assert s.sections.drawing_path(g) == tmp_path / "Ridge Files" / "Drawings" / "Section - A-A.pdf"
    assert s.sections.section_pdf(g).is_file() and s.sections.drawing_path(g, "dxf").suffix == ".dxf"


def test_a_section_as_a_dxf_at_its_true_size(proj, tmp_path):  # noqa: F811
    """Fen 261224: "also include a button that exports a DXF as well". The section's lines at their true size in
    the project's units: across, the distance along the line; up, the elevation (times the exaggeration)."""
    p = proj
    pads.add_pad(p, shapely.box(20, -15, 40, 15), 309.0 - p.origin[2])
    refresh(p)
    asm.add_starter(p)
    path = hardscape.add(p, hardscape.LINEAR, "Walk", coords=[(-30.0, -20.0, 0.0), (-30.0, 20.0, 0.0)], Width=6.0)
    asm.assign(p, path, asm.find(p, "Concrete walk"))
    s = _session(p)
    g = s.sections.add_section((-60.0, 0.0), (80.0, 0.0), name="A-A")
    out = s.sections.section_dxf(g, tmp_path / "a-a")
    assert out.name == "a-a.dxf"
    got = cadexport.read_dxf(out)
    assert {"RIDGE-SECT-TERRAIN", "RIDGE-SECT-HARDSCAPE", "RIDGE-SECT-DATUM", "RIDGE-SECT-TEXT"} <= set(got["layers"])
    c = s.sections.section_cut(g)
    terrain = max((e for e in got["entities"] if e["layer"] == "RIDGE-SECT-TERRAIN"), key=lambda e: len(e["points"]))
    xy = np.array(terrain["points"])[:, :2]
    ok = np.isfinite(c.z)
    assert xy[0, 0] == pytest.approx(c.d[ok][0], abs=1e-3) and xy[-1, 0] == pytest.approx(c.d[ok][-1], abs=1e-3)
    assert np.allclose(xy[:, 1], c.z[ok] + p.origin[2], atol=1e-3)  # (true elevations)
    walk = [e for e in got["entities"] if e["layer"] == "RIDGE-SECT-HARDSCAPE" and e["type"] == "POLYLINE"]
    xs = np.concatenate([np.array(e["points"])[:, 0] for e in walk])
    assert 26.0 <= xs.min() <= 28.0 and 32.0 <= xs.max() <= 34.0  # (the 6 ft walk, where the line crosses it)
    assert any(e["type"] == "TEXT" and e["text"] == "Walk" for e in got["entities"])
    assert any(e["type"] == "TEXT" and e["text"].startswith("Section: A-A") for e in got["entities"])
    # heights twice the lengths: the same lines, twice as tall
    s.sections.set_section_option(g, "exaggeration", 2.0)
    again = cadexport.read_dxf(s.sections.section_dxf(g, tmp_path / "b.dxf"))
    t2 = max((e for e in again["entities"] if e["layer"] == "RIDGE-SECT-TERRAIN"), key=lambda e: len(e["points"]))
    assert np.allclose(np.array(t2["points"])[:, 1], 2.0 * (c.z[ok] + p.origin[2]), atol=1e-3)
