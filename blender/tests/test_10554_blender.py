"""0.105.54 in Blender (Fen 261224): a section's Export PDF and Export DXF."""

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_sections_pdf_and_dxf_are_saved_from_its_buttons(opened, tmp_path):  # noqa: F811
    """Fen 261224: "under section, the Section Drawing export was never figured out. Can you make the PDF export
    actually work, and also include a button that exports a DXF as well?" The buttons save where it is chosen in
    Blender's file browser (`ridge.section_export`; with no window: the project's Ridge Files > Drawings)."""
    from pathlib import Path

    from ridge_blender import list_ops, lists
    from ridge_blender.ridge_core import cadexport

    s = opened
    assert bpy.ops.ridge.add_section(how="MIDDLE") == {"FINISHED"}
    guid = lists.current("sections")
    from ridge_blender.ridge_core.sectionviews import SectionLine

    name = SectionLine.get(s.project, guid).name
    said = list_ops._section_action("section_pdf", guid)
    pdf = Path(s.project.path).parent / "Ridge Files" / "Drawings" / f"Section - {name}.pdf"
    assert pdf.is_file() and pdf.read_bytes().startswith(b"%PDF") and str(pdf) in said
    said = list_ops._section_action("section_dxf", guid)
    dxf = pdf.with_suffix(".dxf")
    assert dxf.is_file() and "RIDGE-SECT-TERRAIN" in cadexport.read_dxf(dxf)["layers"] and str(dxf) in said
    # the file browser's operator, given a place: there, on the paper chosen
    s.sections.set_section_option(guid, "paper", "ANSI D")
    out = tmp_path / "sheets" / "section.pdf"
    assert bpy.ops.ridge.section_export(guid=guid, kind="pdf", filepath=str(out)) == {"FINISHED"}
    assert b"/MediaBox [0 0 2448.00 1584.00]" in out.read_bytes()
    assert bpy.ops.ridge.section_export(guid=guid, kind="dxf", filepath=str(tmp_path / "sheets" / "s")) == {
        "FINISHED"
    }
    assert (tmp_path / "sheets" / "s.dxf").is_file()
