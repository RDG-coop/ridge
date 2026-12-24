"""0.105.54 in QGIS (Fen 261224): a section's Export PDF and Export DXF."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_sections_pdf_and_dxf_are_saved_from_its_buttons(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261224: "Can you make the PDF export actually work, and also include a button that exports a DXF as
    well?" Each is saved where it is chosen (with no window to ask in: the project's Ridge Files > Drawings), on
    the section's paper, and said by its whole path."""
    import re
    from pathlib import Path

    from ridge_qgis.ridge_core import cadexport

    s = session
    p = s.project
    g = s.sections.add_section((-40.0, 0.0), (40.0, 0.0), name="A-A")
    d = _panel(s)
    said = []
    d.result = lambda *a: said.append(a)
    prov = d.lists["sections"].provider
    opened = []
    from qgis.PyQt.QtGui import QDesktopServices

    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toLocalFile()) or 1))
    pdf = prov.open_pdf(g)
    assert pdf == Path(p.path).parent / "Ridge Files" / "Drawings" / "Section - A-A.pdf" and pdf.is_file()
    assert str(pdf) in said[-1][1] and opened == [str(pdf)]  # (saved, said by its path, and opened)
    s.sections.set_section_option(g, "paper", "Arch C")
    chosen = prov.open_pdf(g, tmp_path / "out" / "mine.pdf")  # (as the Save dialog gives it)
    box = re.search(rb"/MediaBox \[([^\]]+)\]", chosen.read_bytes()).group(1).split()
    assert chosen == tmp_path / "out" / "mine.pdf" and [float(x) for x in box] == [0.0, 0.0, 24 * 72.0, 18 * 72.0]
    dxf = prov.export_dxf(g)
    assert dxf.name == "Section - A-A.dxf" and "RIDGE-SECT-TERRAIN" in cadexport.read_dxf(dxf)["layers"]
    prov.action(g, "section_dxf") if hasattr(prov, "action") else None
    opts = [f.key for f, _v in s.sections.section_options(g).fields]
    assert opts[-3:] == ["paper", "section_pdf", "section_dxf"]
