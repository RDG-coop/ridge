"""0.105.50 in Blender (Fen 261224): the labels drawn over the view are in Arial where the computer has it."""

import glob

import pytest
from test_blender import addon  # noqa: F401 (the fixture)


def test_the_views_labels_are_drawn_in_arial_where_the_computer_has_it(monkeypatch):
    """Fen 261224: "can you use Open Sans font for all labels? Its more universal. Or even better Arial". The
    labels over the view (operations' names, stations, contours, plants, a banana's months, dimensions) are drawn
    with the first of Arial's files this computer has, loaded once; with none, with Blender's own font (id 0), and
    nothing fails."""
    from ridge_blender import labels

    assert labels.LABEL_FONT == "Arial" and any("Arial" in f or "arial" in f for f in labels._FONT_FILES)
    # no such file on this computer: Blender's own
    monkeypatch.setattr(labels, "_FONT_FILES", ("/nowhere/Arial.ttf",))
    labels.label_font.id = None
    assert labels.label_font_file() == "" and labels.label_font() == 0 and labels.label_font.file == ""
    # a font file that is here stands for Arial: loaded once, its id used after
    here = sorted(glob.glob("/usr/share/fonts/**/*.ttf", recursive=True))
    if not here:
        pytest.skip("no font file on this computer to load")
    monkeypatch.setattr(labels, "_FONT_FILES", ("/nowhere/Arial.ttf", here[0]))
    labels.label_font.id = None
    fid = labels.label_font()
    assert fid > 0 and labels.label_font.file == here[0]
    monkeypatch.setattr(labels, "_FONT_FILES", ())
    assert labels.label_font() == fid  # (kept: not looked for again at every drawing)
    labels.label_font.id = None
