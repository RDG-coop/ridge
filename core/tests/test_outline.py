"""Outlines from boundary layers drawn as lines."""

import pytest
import shapely


def test_an_open_property_line_that_nearly_closes_is_closed():
    """Fen 261203: "NoPropertyOutline" for a surveyor's property line layer, an open line."""
    from ridge_core import zones as z

    ring = [(0, 0), (100, 0), (100, 80), (0, 80), (0, 0.6)]  # stops 0.6 short of where it began
    notes = []
    out = z.outline_from_geometries([shapely.LineString(ring)], notes=notes)
    assert out.area == pytest.approx(8000, rel=0.01)
    assert notes and "0.60" in notes[0]
    # drawn as pieces meeting end to end
    pieces = [
        shapely.LineString([(0, 0), (100, 0)]),
        shapely.LineString([(100, 0), (100, 80)]),
        shapely.LineString([(0, 80), (100, 80)]),
        shapely.LineString([(0, 80), (0, 0)]),
    ]
    assert z.outline_from_geometries(pieces).area == pytest.approx(8000)
    # a line with no area to enclose still says so
    with pytest.raises(z.NoPropertyOutline):
        z.outline_from_geometries([shapely.LineString([(0, 0), (100, 0), (200, 0)])])


def test_an_engineers_polyline_is_closed_into_the_property():
    """Fen 261208: "Lets allow importing a polyline and have it close into a polygon (often property lines
    from an engineer come in as polylines)". His "Property Line Engineer" is eleven two-point lines, in no
    order, two of whose ends miss each other by a hundredth of a foot: Ridge said it had no outline."""
    from ridge_core import zones as z

    corners = [(323760.86, 2940214.57), (323917.32, 2940470.55), (323954.25, 2940435.10), (323740.43, 2940085.27),
               (324183.21, 2939761.01), (324154.69, 2939704.09), (323082.65, 2939559.62), (322917.94, 2940175.31),
               (323247.83, 2940190.33), (323609.62, 2940206.82), (323654.21, 2940279.76)]  # fmt: skip
    n = len(corners)
    lines = [[corners[k], corners[(k + 1) % n]] for k in range(n)]
    lines[7][0] = (322917.93, 2940175.31)  # (the next line starts a hundredth away from where the last ended)
    lines = [ln[::-1] if k % 3 == 0 else ln for k, ln in enumerate(lines)]
    lines = [lines[k] for k in (0, 10, 9, 7, 8, 1, 2, 3, 4, 6, 5)]
    notes = []
    out = z.outline_from_geometries([shapely.LineString(ln) for ln in lines], notes=notes)
    assert out.geom_type == "Polygon" and out.area == pytest.approx(shapely.Polygon(corners).area, rel=1e-4)

    # an open polyline: closed straight across, and said
    notes = []
    out = z.outline_from_geometries([shapely.LineString([(0, 0), (100, 0), (100, 80), (0, 80)])], notes=notes)
    assert out.area == pytest.approx(8000) and any("80.00" in t and "open" in t for t in notes)
    # pieces with a small gap between them make one outline; a stray short line elsewhere is left out
    notes = []
    out = z.outline_from_geometries(
        [
            shapely.LineString([(0, 0), (100, 0), (100, 40)]),
            shapely.LineString([(100, 41), (100, 80), (0, 80), (0, 0)]),
            shapely.LineString([(500, 500), (505, 500)]),
        ],
        notes=notes,
    )
    assert out.area == pytest.approx(8000) and any("1.00 gap" in t for t in notes)
    # a line that crosses itself is no outline: said, never a guess
    with pytest.raises(z.NoPropertyOutline, match="cross"):
        z.outline_from_geometries([shapely.LineString([(0, 0), (100, 100), (100, 0), (0, 100)])])
