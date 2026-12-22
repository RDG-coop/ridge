"""Linked CAD drawings (0.19, Fen 261201: "link to a DWG file, similar to an XREF ... read only ...
strip any XREFS, and show the DWG as a context layer"; options for hatches and annotations, off at
first; the drawing's own layers on and off; its colors, lineweights and linetypes)."""

import math
import os
import shutil

import numpy as np
import pytest
from conftest import EPSG, ORIGIN

from ridge_core import cad, landfx_dwg
from ridge_core.project import RidgeProject

OE, ON = ORIGIN[:2]


def _h(n):
    return [5, 3, n, n]


def _json():
    """A small drawing as LibreDWG's JSON gives it (field names as read from Fen's DWGs, 261201)."""
    return {
        "HEADER": {"INSUNITS": 2},
        "OBJECTS": [
            {"object": "LTYPE", "handle": [0, 1, 30], "name": "HIDDEN",
             "dashes": [{"length": 0.25}, {"length": -0.125}]},
            {"object": "LAYER", "handle": [0, 1, 10], "name": "0", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c3000007"}},
            {"object": "LAYER", "handle": [0, 1, 11], "name": "L-WALL", "flag0": 0, "linewt": 3,
             "color": {"index": 256, "rgb": "c3000001"}},
            {"object": "LAYER", "handle": [0, 1, 12], "name": "L-FENCE", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c2123456"}, "ltype": _h(30)},
            {"object": "LAYER", "handle": [0, 1, 13], "name": "L-HATCH", "flag0": 2, "linewt": 31,
             "color": {"index": 256, "rgb": "c3000003"}},
            {"object": "LAYER", "handle": [0, 1, 14], "name": "L-TEXT", "flag0": 0, "linewt": 31,
             "color": {"index": 256, "rgb": "c3000005"}},
            {"object": "BLOCK_HEADER", "handle": [0, 1, 1], "name": "*Model_Space",
             "entities": [_h(100), _h(101), _h(102), _h(103), _h(104), _h(105), _h(106)]},
            {"object": "BLOCK_HEADER", "handle": [0, 1, 2], "name": "TREE", "base_pt": [0.0, 0.0, 0.0],
             "entities": [_h(200)]},
            {"object": "BLOCK_HEADER", "handle": [0, 1, 3], "name": "Neighbour", "blkisxref": 1,
             "entities": [_h(300)]},
            {"entity": "LINE", "handle": [0, 3, 100], "layer": _h(11), "start": [OE, ON, 0], "end": [OE + 10, ON, 0]},
            {"entity": "LWPOLYLINE", "handle": [0, 3, 101], "layer": _h(12), "flag": 0,
             "points": [[OE, ON + 5], [OE + 10, ON + 5]], "bulges": [1.0, 0.0]},  # a half circle
            {"entity": "INSERT", "handle": [0, 3, 102], "layer": _h(11), "block_header": _h(2),
             "ins_pt": [OE + 20, ON + 20, 0], "scale": [2, 2, 2], "rotation": math.pi / 2},
            {"entity": "INSERT", "handle": [0, 3, 103], "layer": _h(11), "block_header": _h(3),
             "ins_pt": [OE, ON, 0], "scale": [1, 1, 1], "rotation": 0.0},  # an XREF: left out
            {"entity": "HATCH", "handle": [0, 3, 104], "layer": _h(13),
             "paths": [{"polyline_paths": [{"point": [OE, ON]}, {"point": [OE + 5, ON]}, {"point": [OE + 5, ON + 5]}]}]},
            {"entity": "TEXT", "handle": [0, 3, 105], "layer": _h(14), "ins_pt": [OE + 1, ON + 1], "height": 2.0,
             "rotation": 0.0, "text_value": "PATIO"},
            {"entity": "CIRCLE", "handle": [0, 3, 106], "layer": _h(11), "center": [OE + 30, ON, 0], "radius": 3.0,
             "extrusion": [0, 0, 1]},
            {"entity": "LINE", "handle": [0, 3, 200], "layer": _h(10), "start": [0, 0, 0], "end": [1, 0, 0]},
            {"entity": "LINE", "handle": [0, 3, 300], "layer": _h(11), "start": [0, 0, 0], "end": [999, 999, 0]},
        ],
    }  # fmt: skip


def test_a_drawing_is_read_by_layer_with_its_look_blocks_broken_and_xrefs_left_out():
    d = cad.from_json(_json())
    assert d.units == "ft" and d.xrefs == ["Neighbour"]
    wall = d.lines[("L-WALL", cad.LINES)]
    assert len(wall) == 3  # the line, the block's line (layer 0 takes the INSERT's layer), the circle
    block = wall[1]  # turned a quarter and doubled: (0,0)-(1,0) -> (20,20)-(20,22)
    assert np.allclose(block, [[OE + 20, ON + 20], [OE + 20, ON + 22]])
    assert all(p[:, 0].max() < OE + 900 for p in wall)  # the XREF's far line isn't there
    arc = d.lines[("L-FENCE", cad.LINES)][0]
    assert len(arc) > 10 and np.allclose(np.hypot(arc[:, 0] - (OE + 5), arc[:, 1] - (ON + 5)), 5.0)
    assert d.lines[("L-HATCH", cad.HATCH)] and d.texts["L-TEXT"][0][4] == "PATIO"
    lay = d.layers
    assert lay["L-WALL"].colour == "#ff0000" and lay["L-WALL"].width_mm == pytest.approx(0.13)
    assert lay["L-FENCE"].colour == "#123456" and lay["L-FENCE"].dash == (0.25, 0.125)
    assert lay["L-HATCH"].off and lay["0"].colour == "#000000"  # (7: black on paper)


def _linked(tmp_path, json_data=None):
    p = RidgeProject.create("Site", EPSG, *ORIGIN)
    p.path = tmp_path / "site.ifc"
    f = tmp_path / "Plan.dwg"
    f.write_bytes(b"AC1032 not a real drawing")
    el = cad.link_drawing(p, f)
    cad.write_copy(p, el, cad.from_json(json_data or _json()))
    return p, el


def test_linked_drawing_is_kept_in_the_ifc_with_its_look(tmp_path):
    p, el = _linked(tmp_path)
    assert [x.GlobalId for x in cad.links(p)] == [el.GlobalId]
    prm = cad.params(el)
    assert prm["FileName"] == "Plan.dwg" and prm["RelativePath"] == "Plan.dwg"
    assert prm["ShowHatches"] is False and prm["ShowAnnotations"] is False  # off at first (Fen 261201)
    names = [n for n, *_ in cad.layer_names(p, el)]
    assert names == ["L-FENCE", "L-HATCH", "L-TEXT", "L-WALL"]
    by = {cad.piece_info(x)["Layer"] + "/" + cad.piece_info(x)["Kind"]: x for x in cad.pieces(p, el)}
    wall = by["L-WALL/lines"]
    lines = cad.piece_lines(p, wall)
    assert np.allclose(lines[0][0], [[0, 0], [10, 0]], atol=1e-3)  # local: the map's own numbers
    assert lines[2][1]  # the circle, closed
    assert cad.piece_info(by["L-FENCE/lines"])["Dash"] == pytest.approx((0.25, 0.125))
    texts = cad.piece_texts(by["L-TEXT/annotations"])
    assert texts[0][4] == "PATIO" and texts[0][2] == pytest.approx(2.0, rel=1e-4)
    # what shows: hatches and annotations off at first; a layer switched off here
    assert (
        cad.shown(el, wall) and not cad.shown(el, by["L-HATCH/hatch"]) and not cad.shown(el, by["L-TEXT/annotations"])
    )
    cad.set_param(p, el, "ShowHatches", True)
    cad.set_layer_shown(p, el, "L-WALL", False)
    assert cad.shown(el, by["L-HATCH/hatch"]) and not cad.shown(el, wall)
    # read again from the drawing (it changed): the copy replaced
    cad.write_copy(p, el, cad.from_json(_json()))
    assert len(cad.pieces(p, el)) == 4 and cad.hidden_layers(el) == {"L-WALL"}
    # unlinked: nothing left of it (the drawing itself is never written)
    cad.unlink(p, el)
    assert not cad.links(p) and not cad.pieces(p)
    assert (tmp_path / "Plan.dwg").read_bytes() == b"AC1032 not a real drawing"


def test_a_drawing_in_other_units_turned_and_shifted(tmp_path):
    """Fen 261201: "same location but may be in a different system": its units, then a turn about
    the project's origin, then a shift."""
    p, el = _linked(tmp_path)
    cad.set_param(p, el, "Units", "m")  # numbers in metres: 10 m long = 32.8 ft
    cad.write_copy(p, el, cad.from_json(_json()))
    wall = next(x for x in cad.pieces(p, el) if cad.piece_info(x)["Layer"] == "L-WALL")
    a, b = cad.piece_lines(p, wall)[0][0]
    assert np.hypot(*(b - a)) == pytest.approx(10 / 0.3048 / 0.999998, rel=1e-4)
    cad.set_param(p, el, "Units", "map")
    cad.set_param(p, el, "Rotation", 90.0)
    cad.set_param(p, el, "ShiftX", 100.0)
    cad.write_copy(p, el, cad.from_json(_json()))
    wall = next(x for x in cad.pieces(p, el) if cad.piece_info(x)["Layer"] == "L-WALL")
    a, b = cad.piece_lines(p, wall)[0][0]
    assert np.allclose(a, [100 / 0.999998, 0], atol=1e-3) and np.allclose(
        b, [100 / 0.999998, 10 / 0.999998], atol=1e-3
    )
    with pytest.raises(ValueError):
        cad.set_param(p, el, "Crs", "Massachusetts")
    cad.set_param(p, el, "Crs", "EPSG:2249")
    assert cad.params(el)["Crs"] == "2249"  # (the project's own: nothing to change)


def test_the_link_finds_the_drawing_and_reads_it_only_when_it_changed(tmp_path, monkeypatch):
    p, el = _linked(tmp_path)
    reads = []
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: reads.append(path) or cad.from_json(_json()))
    r = cad.refresh(p, el)
    assert r["read"] and len(reads) == 1 and r["xrefs"] == ["Neighbour"]
    assert not cad.refresh(p, el)["read"] and len(reads) == 1  # unchanged: the copy kept
    (tmp_path / "Plan.dwg").write_bytes(b"AC1032 changed")
    assert cad.refresh(p, el)["read"] and len(reads) == 2
    (tmp_path / "Plan.dwg").unlink()
    p.forget(f"source:{el.GlobalId}")
    r = cad.refresh(p, el)
    assert r == {"read": False, "missing": True} and cad.pieces(p, el)  # the last copy still there
    assert any("not found" in line for line in cad.summary(p, el))


def test_a_linked_drawing_survives_save_and_reopen_and_validates(tmp_path):
    p, el = _linked(tmp_path)
    p.save(tmp_path / "site.ifc")
    q = RidgeProject.open(tmp_path / "site.ifc")
    [link] = cad.links(q)
    assert len(cad.pieces(q, link)) == 4 and cad.params(link)["FileName"] == "Plan.dwg"
    import ifcopenshell
    import ifcopenshell.validate

    lines = []

    class Log:
        def error(self, msg, *a, **k):
            lines.append(str(msg))

        warning = info = debug = error

    ifcopenshell.validate.validate(ifcopenshell.open(str(tmp_path / "site.ifc")), Log(), express_rules=True)
    assert not lines, lines[:5]


@pytest.mark.skipif(not (os.environ.get("RIDGE_LANDFX_DWG") and landfx_dwg.dwgread_path()),
                    reason="Fen's DWG and LibreDWG's dwgread are needed")  # fmt: skip
def test_fens_drawing_linked(tmp_path):
    """Fen's planting plan (another project's, 261123): 388 layers, an XREF left out, its hatches
    and notes kept apart; read in a few seconds."""
    import time

    path = tmp_path / "plan.dwg"
    shutil.copyfile(os.environ["RIDGE_LANDFX_DWG"], path)
    p = RidgeProject.create("Glidden", EPSG, 1074800.0, 373960.0, 300.0)
    p.path = tmp_path / "site.ifc"
    el = cad.link_drawing(p, path)
    t = time.time()
    r = cad.refresh(p, el)
    assert time.time() - t < 30
    assert r["read"] and r["xrefs"] and r["counts"][cad.LINES] > 1000 and r["counts"][cad.HATCH] > 100
    kinds = {cad.piece_info(x)["Kind"] for x in cad.pieces(p, el)}
    assert kinds == {cad.LINES, cad.HATCH, cad.NOTES}
    p.save(tmp_path / "site.ifc")


def test_layer_styles_carry_dashes_and_blender_keeps_its_own(tmp_path):
    """Fen 261201: QGIS's line styles in Blender (color, width, dashes), and Blender's own look for a
    layer, kept apart: a later QGIS style never overwrites it."""
    from ridge_core import layerstyles as ls

    p = RidgeProject.create("Site", EPSG, *ORIGIN)
    qgis = ls.LayerStyles(p)
    qgis.write([ls.LayerStyle("context:Fence", None, (1.0, 0.0, 0.0, 1.0), 0.5, (3.0, 1.5))])
    st = qgis.get("context:Fence")
    assert st.dash == (3.0, 1.5) and st.width_mm == 0.5
    look, own = ls.line_look(p, "context:Fence")
    assert not own and look.line == (1.0, 0.0, 0.0, 1.0)
    ls.overrides(p).write([ls.LayerStyle("context:Fence", None, (0.0, 0.0, 1.0, 1.0), 1.0, None)])
    qgis.write([ls.LayerStyle("context:Fence", None, (0.0, 1.0, 0.0, 1.0), 0.3, None)])  # QGIS saves again
    look, own = ls.line_look(p, "context:Fence")
    assert own and look.line == (0.0, 0.0, 1.0, 1.0) and look.dash is None
    assert ls.overrides(p).remove("context:Fence")
    look, own = ls.line_look(p, "context:Fence")
    assert not own and look.line == (0.0, 1.0, 0.0, 1.0)
    p.save(tmp_path / "s.ifc")
    q = RidgeProject.open(tmp_path / "s.ifc")
    assert ls.LayerStyles(q).get("context:Fence").width_mm == 0.3
    # a line cut into its dashes
    pieces = ls.dash_pieces(np.array([[0.0, 0.0], [10.0, 0.0]]), (2.0, 1.0))
    assert (
        len(pieces) == 4 and np.allclose(pieces[0], [[0, 0], [2, 0]]) and np.allclose(pieces[-1], [[9, 0], [10, 0]])
    )
    bent = ls.dash_pieces(np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]), (1.5, 10.0))
    assert np.allclose(bent[0], [[0, 0], [1, 0], [1, 0.5]])  # around the corner


def test_restyling_two_dashed_layers_at_once(tmp_path):
    """(A layer restyled while others are written in the same go: the second was compared with the
    first one's old dash pattern, not the old styles, and failed.)"""
    from ridge_core import layerstyles as ls

    p = RidgeProject.create("Site", EPSG, *ORIGIN)
    st = ls.LayerStyles(p)
    st.write([ls.LayerStyle("a", None, (1, 0, 0, 1), 0.3, (1.0, 1.0)), ls.LayerStyle("b", None, (0, 1, 0, 1), 0.3)])
    assert (
        st.write([ls.LayerStyle("a", None, (1, 0, 0, 1), 0.5, None), ls.LayerStyle("b", None, (0, 0, 1, 1), 0.3)])
        == 2
    )
    assert st.get("a").dash is None and st.get("b").line == (0.0, 0.0, 1.0, 1.0)


def test_lines_keep_their_own_lineweight_linetype_colour_and_width():
    """Fen 261201: "the lineweights and line styles of the items": a line's own lineweight, color
    and linetype (where it doesn't follow its layer), the linetype scales (LTSCALE × the line's),
    a polyline's width, and a block's ByBlock lines taking the INSERT's look."""
    d = _json()
    d["HEADER"]["LTSCALE"] = 10.0
    objs = d["OBJECTS"]
    objs.append({"object": "BLOCK_HEADER", "handle": [0, 1, 4], "name": "MARK", "entities": [_h(400)]})
    objs.append({"entity": "LINE", "handle": [0, 3, 400], "layer": _h(10), "start": [0, 0, 0], "end": [1, 0, 0],
                 "color": {"index": 0}, "linewt": 30})  # fmt: skip
    model = next(o for o in objs if o.get("name") == "*Model_Space")
    model["entities"] += [_h(401), _h(402), _h(403), _h(404)]
    objs += [
        {"entity": "LINE", "handle": [0, 3, 401], "layer": _h(11), "start": [OE, ON + 50, 0],
         "end": [OE + 10, ON + 50, 0], "linewt": 11, "color": {"index": 3}},  # its own: 0.5 mm, green
        {"entity": "LWPOLYLINE", "handle": [0, 3, 402], "layer": _h(12), "flag": 0, "const_width": 0.5,
         "ltype_flags": 2, "points": [[OE, ON + 60], [OE + 10, ON + 60]], "bulges": []},  # continuous, 0.5 wide
        {"entity": "LWPOLYLINE", "handle": [0, 3, 403], "layer": _h(12), "flag": 0, "ltype_scale": 0.5,
         "points": [[OE, ON + 70], [OE + 10, ON + 70]], "bulges": []},  # the layer's dashes, at half scale
        {"entity": "INSERT", "handle": [0, 3, 404], "layer": _h(11), "block_header": _h(4), "ins_pt": [OE, ON, 0],
         "scale": [1, 1, 1], "rotation": 0.0, "color": {"index": 5}, "linewt": 14},
    ]  # fmt: skip
    dwg = cad.from_json(d)
    wall = dict(zip(map(lambda a: tuple(np.round(a[0], 3)), dwg.lines[("L-WALL", cad.LINES)]),
                    dwg.looks[("L-WALL", cad.LINES)]))  # fmt: skip
    own = wall[(OE, ON + 50)]
    assert own.colour == "#00ff00" and own.width_mm == pytest.approx(0.5)
    byblock = [lk for pts, lk in zip(dwg.lines[("L-WALL", cad.LINES)], dwg.looks[("L-WALL", cad.LINES)])
               if pts.shape == (2, 2) and np.allclose(pts, [[OE, ON], [OE + 1, ON]])]  # fmt: skip
    assert byblock and byblock[-1].colour == "#0000ff" and byblock[-1].width_mm == pytest.approx(0.7)
    fence = dict(zip(map(lambda a: round(a[0][1] - ON, 3), dwg.lines[("L-FENCE", cad.LINES)]),
                     dwg.looks[("L-FENCE", cad.LINES)]))  # fmt: skip
    assert fence[60.0].dash is None and fence[60.0].width_map == pytest.approx(0.5)
    assert fence[70.0].dash == pytest.approx((1.25, 0.625))  # 0.25, 0.125 × LTSCALE 10 × 0.5
    assert fence[5.0].dash == pytest.approx((2.5, 1.25))  # the layer's own line: × 10


def test_a_line_with_no_length_is_left_out(tmp_path):
    """Fen 261202 (the site plan drawing sparse in Blender, its eye not hiding it): a line on
    L-LIMIT-N had both ends on one point; draping it failed and Blender drew no more layers. Such a
    line isn't read, and isn't given back from a copy kept before."""
    d = _json()
    d["OBJECTS"].append({"entity": "LINE", "handle": [0, 3, 199], "layer": _h(11), "start": [OE, ON, 0],
                         "end": [OE, ON, 0]})  # fmt: skip
    model = next(o for o in d["OBJECTS"] if o.get("name") == "*Model_Space")
    model["entities"].append(_h(199))
    dwg = cad.from_json(d)
    assert all(np.ptp(pts, axis=0).max() > 0 for pts in dwg.lines[("L-WALL", cad.LINES)])
    p, el = _linked(tmp_path)
    wall = next(x for x in cad.pieces(p, el) if cad.piece_info(x)["Layer"] == "L-WALL")
    curve = wall.Representation.Representations[0].Items[0].Elements[0]
    curve.Points.CoordList = [curve.Points.CoordList[0], curve.Points.CoordList[0]]  # (as a copy kept before)
    assert all(np.ptp(pts, axis=0).max() > 0 for pts, _c in cad.piece_lines(p, wall))


def test_a_linked_drawings_layers_are_on_and_off_as_the_drawing_has_them(tmp_path, monkeypatch):
    """Fen 261204: "when pulling in DWG files under context, as underlays, if it were possible to
    also bring in the visibility state of each layer". The first read takes the drawing's off and
    frozen layers as off; a later read follows only what was switched in the drawing since, so a
    layer switched here in Ridge stays as it was set."""
    import copy

    p = RidgeProject.create("Site", EPSG, *ORIGIN)
    p.path = tmp_path / "site.ifc"
    f = tmp_path / "Plan.dwg"
    f.write_bytes(b"AC1032 v1")
    el = cad.link_drawing(p, f)
    data = copy.deepcopy(_json())
    layer = {o["name"]: o for o in data["OBJECTS"] if o.get("object") == "LAYER"}
    assert layer["L-HATCH"]["flag0"] == 2  # off in the drawing
    layer["L-FENCE"]["flag0"] = 1  # frozen in it
    monkeypatch.setattr(cad, "read", lambda path, dwgread=None: cad.from_json(data))
    r = cad.refresh(p, el)
    assert r["layers_off"] == 2 and cad.hidden_layers(el) == {"L-FENCE", "L-HATCH"}
    by = {cad.piece_info(x)["Layer"]: x for x in cad.pieces(p, el)}
    assert cad.shown(el, by["L-WALL"]) and not cad.shown(el, by["L-FENCE"])
    # here in Ridge: the fence shown after all, the wall hidden
    cad.set_layer_shown(p, el, "L-FENCE", True)
    cad.set_layer_shown(p, el, "L-WALL", False)
    # the drawing changes: its hatch layer is switched on, its text layer off; the fence is still frozen
    layer["L-HATCH"]["flag0"] = 0
    layer["L-TEXT"]["flag0"] = 2
    f.write_bytes(b"AC1032 v2")
    r = cad.refresh(p, el)
    assert r["read"] and r["layers_off"] == 2
    assert cad.hidden_layers(el) == {"L-TEXT", "L-WALL"}  # followed the drawing; Ridge's own two kept
    # read again with nothing switched in the drawing: nothing moves
    f.write_bytes(b"AC1032 v3")
    cad.refresh(p, el)
    assert cad.hidden_layers(el) == {"L-TEXT", "L-WALL"}
    # a link read before 0.25 (no note of the drawing's layers) takes them the next time it is read
    p._set_pset(el, cad.LINK_PSET, {"DrawingOffLayers": None, "HiddenLayers": "[]"})
    f.write_bytes(b"AC1032 v4")
    cad.refresh(p, el)
    assert cad.hidden_layers(el) == {"L-FENCE", "L-TEXT"}
    from ridge_core.cadservice import CadService

    assert "2 layers off, as in the drawing" in CadService._cad_said(el, r)


def test_a_layers_style_is_written_once_not_at_every_refresh(tmp_path):
    """0.50 (review 261211, Site A): a fill's opacity was stored to three places and compared at four, so a
    layer whose opacity was 0.2353 never matched what the IFC held: five layers were written again at every Refresh,
    and each time a color was left behind in the file."""
    from ridge_core import layerstyles as ls

    p = RidgeProject.create("Styles", EPSG, *ORIGIN)
    st = ls.LayerStyles(p)
    areas = ls.LayerStyle("areas", (0.902, 0.5882, 0.2353, 0.2353), (0.7843, 0.4314, 0.1176, 1.0), 0.6, None)
    assert st.write([areas]) == 1
    n = sum(1 for _ in p.model)
    for _ in range(3):
        assert ls.LayerStyles(p).write([areas]) == 0  # the same: nothing written
    assert sum(1 for _ in p.model) == n
    # a real change is written, and the file is no bigger for it (the color it replaced goes)
    redder = ls.LayerStyle("areas", (0.902, 0.5882, 0.2353, 0.2353), (0.9, 0.2, 0.1, 1.0), 0.6, None)
    assert ls.LayerStyles(p).write([redder]) == 1 and ls.LayerStyles(p).get("areas").line[:3] == (0.9, 0.2, 0.1)
    assert sum(1 for _ in p.model) == n


def test_linked_drawings_are_a_standard_list(tmp_path):
    """0.105.12 (the outside review's R4): linked CAD drawings through the one standard list, as both apps call
    it: a row with its eye, its options, and the bin's own words; its + takes the drawing's file."""
    from ridge_core import listkinds, panel
    from ridge_core.hostsession import HostSession

    p, el = _linked(tmp_path)
    s = HostSession()
    s.project = p
    kind = listkinds.get("cad")
    assert kind.eyes and not kind.renamable and panel.LABELS["cad_link"] and panel.TIPS["cad_link"]
    with pytest.raises(ValueError, match="takes its file"):
        s.kept_add("cad", "cad_link")
    assert [it.id for it in s.kept_items("cad")] == [el.GlobalId]
    assert s.kept_options("cad", el.GlobalId) is not None
    assert s.kept_remove("cad", el.GlobalId).startswith("Drawing unlinked") and not s.kept_items("cad")
