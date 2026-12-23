"""CAD drawings linked as context (0.19, Fen 261201: "allow the system to link to a DWG file,
similar to an XREF ... read only, never writing to a DWG ... strip any XREFS, and show the DWG as
a context layer").

A linked drawing is read with LibreDWG's ``dwgread`` (as the LandFX import does), never written.
What Ridge keeps in the IFC:

* **the link**: an IfcAnnotation ("Ridge CAD link") with an IfcDocumentReference to the file (its
  path relative to the IFC: nothing about one computer), the file's fingerprint, and how it is
  shown (Ridge_CadLink: hatches, annotations, which of its layers are off, its placement);
* **a copy of its linework**: one IfcAnnotation per drawing layer and kind (lines, hatches,
  annotations), its 2D footprint as curves (text as IfcTextLiteralWithExtent), with the layer's
  color, lineweight and linetype from the drawing (Ridge_Cad).

The drawing is the truth: when Ridge opens a project and the file has changed (its fingerprint),
the copy is read again and replaced. Without the file (another computer, a drive not synced),
the last copy shows and the panel says so. XREFs inside the drawing are left out; blocks are
broken into their lines; only model space is read.

Placement (Fen 261201: "they are in the same location but may be in a different system"): the
drawing's numbers are taken as the map's own by default. Its units can be set (feet, US survey
feet, meters, inches, millimeters), its coordinate system (an EPSG code, worked out with pyproj
where it is installed: QGIS), and then a turn and a shift, in that order.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.util.element
import numpy as np

from . import log
from .pset_cache import cached_pset
from .util import portable_rel

LINK_TYPE = "Ridge CAD link"
PIECE_TYPE = "Ridge CAD"
LINK_PSET = "Ridge_CadLink"
PIECE_PSET = "Ridge_Cad"
KIND = "CadLink"
LINES, HATCH, NOTES = "lines", "hatch", "annotations"  # the kinds of a drawing's content

UNITS = (
    ("map", "As the map"),
    ("ft", "Feet"),
    ("usft", "US survey feet"),
    ("m", "Meters"),
    ("in", "Inches"),
    ("mm", "Millimeters"),
)
UNIT_METRES = {"ft": 0.3048, "usft": 1200 / 3937, "m": 1.0, "in": 0.0254, "mm": 0.001}

LINK_DEFAULTS = {
    "ShowHatches": False,  # Fen 261201: "not show hatches and not show annotations ... by default"
    "ShowAnnotations": False,
    "OneColor": False,  # Fen 261207: "makes all the CAD lines the same color ... white being the default"
    "OneColorValue": "#ffffff",
    "HiddenLayers": "[]",  # the drawing's layers switched off here (JSON list of names)
    "Units": "map",
    "Crs": "",  # "" the project's; else an EPSG code ("2249")
    "Rotation": 0.0,  # degrees, anticlockwise, about the project's origin
    "ShiftX": 0.0,  # map units
    "ShiftY": 0.0,
}

ARC_STEP = math.radians(6)  # arcs and circles drawn with a point every 6°


class CadError(RuntimeError):
    """A drawing that can't be linked or read, said in plain words."""


# ---------------------------------------------------------------------- the drawing's look

# AutoCAD's 256 colours (ACI), as LibreDWG's palette (src/dwg.c); 7 is drawn black on paper
ACI = (
    "000000", "ff0000", "ffff00", "00ff00", "00ffff", "0000ff", "ff00ff", "000000",
    "414141", "808080", "ff0000", "ffaaaa", "bd0000", "bd7e7e", "810000", "815656",
    "680000", "684545", "4f0000", "4f3535", "ff3f00", "ffbfaa", "bd2e00", "bd8d7e",
    "811f00", "816056", "681900", "684e45", "4f1300", "4f3b35", "ff7f00", "ffd4aa",
    "bd5e00", "bd9d7e", "814000", "816b56", "683400", "685645", "4f2700", "4f4235",
    "ffbf00", "ffeaaa", "bd8d00", "bdad7e", "816000", "817656", "684e00", "685f45",
    "4f3b00", "4f4935", "ffff00", "ffffaa", "bdbd00", "bdbd7e", "818100", "818156",
    "686800", "686845", "4f4f00", "4f4f35", "bfff00", "eaffaa", "8dbd00", "adbd7e",
    "608100", "768156", "4e6800", "5f6845", "3b4f00", "494f35", "7fff00", "d4ffaa",
    "5ebd00", "9dbd7e", "408100", "6b8156", "346800", "566845", "274f00", "424f35",
    "3fff00", "bfffaa", "2ebd00", "8dbd7e", "1f8100", "608156", "196800", "4e6845",
    "134f00", "3b4f35", "00ff00", "aaffaa", "00bd00", "7ebd7e", "008100", "568156",
    "006800", "456845", "004f00", "354f35", "00ff3f", "aaffbf", "00bd2e", "7ebd8d",
    "00811f", "568160", "006819", "45684e", "004f13", "354f3b", "00ff7f", "aaffd4",
    "00bd5e", "7ebd9d", "008140", "56816b", "006834", "456856", "004f27", "354f42",
    "00ffbf", "aaffea", "00bd8d", "7ebdad", "008160", "568176", "00684e", "45685f",
    "004f3b", "354f49", "00ffff", "aaffff", "00bdbd", "7ebdbd", "008181", "568181",
    "006868", "456868", "004f4f", "354f4f", "00bfff", "aaeaff", "008dbd", "7eadbd",
    "006081", "567681", "004e68", "455f68", "003b4f", "35494f", "007fff", "aad4ff",
    "005ebd", "7e9dbd", "004081", "566b81", "003468", "455668", "00274f", "35424f",
    "003fff", "aabfff", "002ebd", "7e8dbd", "001f81", "566081", "001968", "454e68",
    "00134f", "353b4f", "0000ff", "aaaaff", "0000bd", "7e7ebd", "000081", "565681",
    "000068", "454568", "00004f", "35354f", "3f00ff", "bfaaff", "2e00bd", "8d7ebd",
    "1f0081", "605681", "190068", "4e4568", "13004f", "3b354f", "7f00ff", "d4aaff",
    "5e00bd", "9d7ebd", "400081", "6b5681", "340068", "564568", "27004f", "42354f",
    "bf00ff", "eaaaff", "8d00bd", "ad7ebd", "600081", "765681", "4e0068", "5f4568",
    "3b004f", "49354f", "ff00ff", "ffaaff", "bd00bd", "bd7ebd", "810081", "815681",
    "680068", "684568", "4f004f", "4f354f", "ff00bf", "ffaaea", "bd008d", "bd7ead",
    "810060", "815676", "68004e", "68455f", "4f003b", "4f3549", "ff007f", "ffaad4",
    "bd005e", "bd7e9d", "810040", "81566b", "680034", "684556", "4f0027", "4f3542",
    "ff003f", "ffaabf", "bd002e", "bd7e8d", "81001f", "815660", "680019", "68454e",
    "4f0013", "4f353b", "333333", "505050", "696969", "828282", "bebebe", "ffffff",
)  # fmt: skip

# DWG lineweights by index, in hundredths of a millimetre (29 by layer, 30 by block, 31 default)
LINEWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
DEFAULT_WEIGHT = 0.25  # mm: AutoCAD's "Default"


def colour_of(c: dict | None, fallback: str = "#000000") -> str:
    """A DWG color (LibreDWG's {"index", "rgb"}) as "#rrggbb"; by layer/block: the fallback."""
    if not c:
        return fallback
    rgb = str(c.get("rgb") or "")
    if len(rgb) == 8 and rgb[:2].lower() == "c2":  # a true colour
        return "#" + rgb[2:].lower()
    idx = c.get("index")
    if len(rgb) == 8 and rgb[:2].lower() == "c3":  # a colour by its number
        idx = int(rgb[2:], 16)
    if idx is None or idx in (0, 256) or not 0 < int(idx) < 256:
        return fallback
    return "#" + ACI[int(idx)]


def weight_of(index, fallback: float = DEFAULT_WEIGHT) -> float:
    """A DWG lineweight index as millimeters."""
    try:
        i = int(index)
    except (TypeError, ValueError):
        return fallback
    return LINEWEIGHTS[i] / 100.0 if 0 <= i < len(LINEWEIGHTS) else fallback


@dataclass
class CadLayer:
    """One of the drawing's layers and its look."""

    name: str
    colour: str = "#000000"
    width_mm: float = DEFAULT_WEIGHT
    dash: tuple | None = None  # dash and gap lengths in drawing units (None: continuous)
    off: bool = False  # off or frozen in the drawing


@dataclass(frozen=True)
class Look:
    """How one line is drawn (Fen 261201: "the lineweights and line styles of the items"): its color,
    lineweight (mm), dash pattern (drawing units, the linetype scales applied; None: continuous) and a
    polyline's own width (drawing units; 0: none)."""

    colour: str
    width_mm: float
    dash: tuple | None = None
    width_map: float = 0.0

    def key(self) -> str:
        d = ",".join(f"{x:g}" for x in self.dash) if self.dash else ""
        return f"{self.colour}|{self.width_mm:g}|{d}|{self.width_map:g}"


@dataclass
class Drawing:
    """What Ridge takes from a DWG: its layers, and per (layer, kind) lines and texts, in the
    drawing's own units and coordinates."""

    units: str = "map"  # the drawing's INSUNITS as one of UNITS ("map" when it doesn't say)
    layers: dict = field(default_factory=dict)  # name: CadLayer
    lines: dict = field(default_factory=dict)  # (layer, kind): [np.ndarray (n, 2)]
    closed: dict = field(default_factory=dict)  # (layer, kind): [bool] parallel to lines
    looks: dict = field(default_factory=dict)  # (layer, kind): [Look or None (the layer's)] parallel to lines
    texts: dict = field(default_factory=dict)  # layer: [(x, y, height, rotation (rad), text)]
    xrefs: list = field(default_factory=list)  # the names of the XREFs left out
    current: object = None  # the look of the entity being read (set by from_json)

    def add(self, layer, kind, pts, closed=False, look=None):
        pts = np.asarray(pts, float)[:, :2]
        if len(pts) < 2 or not np.isfinite(pts).all() or np.ptp(pts, axis=0).max() <= 0:
            return  # (no length: a line with both ends on one point stopped Blender drawing the rest, Fen 261202)
        self.lines.setdefault((layer, kind), []).append(pts)
        self.closed.setdefault((layer, kind), []).append(bool(closed))
        self.looks.setdefault((layer, kind), []).append(look if look is not None else self.current)

    def counts(self) -> dict:
        """{kind: number of lines (texts for annotations)}."""
        out = {LINES: 0, HATCH: 0, NOTES: 0}
        for (_l, k), v in self.lines.items():
            out[k] += len(v)
        out[NOTES] += sum(len(v) for v in self.texts.values())
        return out


# ---------------------------------------------------------------------- reading

INSUNITS = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m", 21: "usft"}


def read(path, dwgread=None) -> Drawing:
    """A DWG read with LibreDWG (needs dwgread: see landfx_dwg.INSTALL)."""
    from .landfx_dwg import DwgError, to_json

    try:
        data = to_json(path, dwgread)
    except DwgError as e:
        raise CadError(str(e)) from e
    return from_json(data)


def _h(ref):
    """The absolute handle a LibreDWG reference points at ([code, size, value, absolute])."""
    if isinstance(ref, list) and ref:
        return ref[-1]
    return None


def _strip_mtext(s: str) -> str:
    """MTEXT's formatting codes taken out (\\P new line, {\\f...;}, \\A1; and the like)."""
    s = s.replace("\\P", "\n").replace("\\~", " ")
    s = re.sub(r"\\[ACcFfHhLlOoQqTtWw][^;\\{}]*;", "", s)
    s = re.sub(r"\\[LlOoKk]", "", s)
    s = re.sub(r"\\S([^;]*);", lambda m: m.group(1).replace("^", "/").replace("#", "/"), s)
    return s.replace("{", "").replace("}", "").strip()


def _arc(cx, cy, r, a0, a1):
    """Points along an arc, anticlockwise from a0 to a1 (radians)."""
    while a1 <= a0:
        a1 += 2 * math.pi
    n = max(2, int(math.ceil((a1 - a0) / ARC_STEP)) + 1)
    t = np.linspace(a0, a1, n)
    return np.column_stack([cx + r * np.cos(t), cy + r * np.sin(t)])


def _bulged(pts, bulges, closed):
    """A polyline with bulges (arc segments) as points."""
    pts = np.asarray(pts, float)[:, :2]
    b = list(bulges or [])
    if not any(b):
        return np.vstack([pts, pts[:1]]) if closed and len(pts) > 2 else pts
    out = [pts[0]]
    n = len(pts)
    for i in range(n if closed else n - 1):
        p, q = pts[i], pts[(i + 1) % n]
        bu = b[i] if i < len(b) else 0.0
        if abs(bu) < 1e-9:
            out.append(q)
            continue
        chord = q - p
        d = float(np.hypot(*chord))
        if d < 1e-12:
            continue
        theta = 4 * math.atan(bu)  # the arc's angle, signed (anticlockwise when positive)
        r = d / (2 * math.sin(abs(theta) / 2))
        mid = (p + q) / 2
        normal = np.array([-chord[1], chord[0]]) / d
        h = r * math.cos(abs(theta) / 2)
        c = mid + normal * h * (1 if theta > 0 else -1) * (1 if abs(theta) < math.pi else -1)
        a0 = math.atan2(p[1] - c[1], p[0] - c[0])
        steps = max(2, int(math.ceil(abs(theta) / ARC_STEP)) + 1)
        t = np.linspace(0, theta, steps)
        arc = np.column_stack([c[0] + r * np.cos(a0 + t), c[1] + r * np.sin(a0 + t)])
        out.extend(arc[1:])
    return np.array(out)


def _spline(o):
    """A SPLINE as points: its fit points when it has them, else the curve of its control points."""
    fit = o.get("fit_pts") or []
    if len(fit) >= 2:
        return np.array([[p[0], p[1]] if isinstance(p, list) else [p["x"], p["y"]] for p in fit], float)
    ctrl = o.get("ctrl_pts") or []
    if len(ctrl) < 2:
        return None
    P = np.array([[c["x"], c["y"]] if isinstance(c, dict) else c[:2] for c in ctrl], float)
    w = np.array([float(c.get("w", 1.0)) if isinstance(c, dict) else 1.0 for c in ctrl])
    k = int(o.get("degree") or 3)
    knots = np.array(o.get("knots") or [], float)
    if len(knots) != len(P) + k + 1:
        return P
    ts = np.linspace(knots[k], knots[len(P)], max(8, 6 * len(P)))
    out = []
    for t in ts:  # de Boor, rational
        i = min(max(np.searchsorted(knots, t, side="right") - 1, k), len(P) - 1)
        d = [np.append(P[j] * w[j], w[j]) for j in range(i - k, i + 1)]
        for r in range(1, k + 1):
            for j in range(k, r - 1, -1):
                den = knots[j + 1 + i - r] - knots[j + i - k]
                a = 0.0 if den == 0 else (t - knots[j + i - k]) / den
                d[j] = (1 - a) * d[j - 1] + a * d[j]
        out.append(d[k][:2] / d[k][2])
    return np.array(out)


def _matrix(ins, scale, rot, base):
    """An INSERT's 3x3 transform: block coordinates (less its base point) to its owner's."""
    sx, sy = float(scale[0]), float(scale[1] if len(scale) > 1 else scale[0])
    c, s = math.cos(rot), math.sin(rot)
    m = np.array([[c * sx, -s * sy, 0.0], [s * sx, c * sy, 0.0], [0.0, 0.0, 1.0]])
    m[:2, 2] = np.asarray(ins[:2], float) - m[:2, :2] @ np.asarray(base[:2], float)
    return m


def _apply(m, pts):
    pts = np.asarray(pts, float)[:, :2]
    return pts @ m[:2, :2].T + m[:2, 2]


def from_json(data: dict) -> Drawing:
    """A drawing from LibreDWG's JSON (see read)."""
    objs = data.get("OBJECTS") or []
    by_handle = {}
    for o in objs:
        h = o.get("handle")
        if isinstance(h, list) and len(h) >= 3:
            by_handle[h[2]] = o
    dwg = Drawing(units=INSUNITS.get(int((data.get("HEADER") or {}).get("INSUNITS") or 0), "map"))
    if dwg.units == "cm":
        dwg.units = "m"  # (rare: read as metres ÷ 100 below)
    ltypes = {}
    for o in objs:
        if o.get("object") == "LTYPE":
            dashes = [abs(float(d.get("length") or 0)) for d in o.get("dashes") or []]
            if len(dashes) >= 2 and any(dashes):
                ltypes[o["handle"][2]] = tuple(max(x, 1e-3) for x in dashes)
    layer_by_handle = {}
    for o in objs:
        if o.get("object") != "LAYER":
            continue
        f0 = int(o.get("flag0") or 0)
        lay = CadLayer(
            name=o.get("name") or "0",
            colour=colour_of(o.get("color")),
            width_mm=weight_of(o.get("linewt")),
            dash=ltypes.get(_h(o.get("ltype"))),
            off=bool(f0 & 1) or bool(f0 & 2) or int((o.get("color") or {}).get("index") or 0) < 0,
        )
        dwg.layers[lay.name] = lay
        layer_by_handle[o["handle"][2]] = lay.name
    blocks = {}
    for o in objs:
        if o.get("object") == "BLOCK_HEADER":
            blocks[o["handle"][2]] = o
    xref_blocks = {h for h, b in blocks.items() if b.get("blkisxref") or b.get("xrefoverlaid")}
    dwg.xrefs = sorted({blocks[h].get("name") or "" for h in xref_blocks})
    # entities of each block (by the block's own list, else by their owner)
    owned = {}
    for o in objs:
        if o.get("entity"):
            owned.setdefault(_h(o.get("ownerhandle")), []).append(o)

    def entities(block):
        listed = block.get("entities")
        if isinstance(listed, list) and listed:
            return [by_handle[_h(r)] for r in listed if _h(r) in by_handle]
        return owned.get(block["handle"][2], [])

    ltscale = float((data.get("HEADER") or {}).get("LTSCALE") or 1.0) or 1.0

    def resolve(o, layer, m, inherited):
        """The entity's look: by layer, by block (the INSERT's), or its own. Returns (Look, raw) where
        raw is what an INSERT passes on to its block's entities (color, lineweight, linetype)."""
        lay = dwg.layers.get(layer) or CadLayer(layer)
        c = o.get("color") or {}
        idx, rgb = c.get("index"), str(c.get("rgb") or "")
        if idx == 0 or (len(rgb) == 8 and rgb[:2].lower() == "c1"):
            colour = inherited[0]  # by block
        elif idx in (None, 256) and not (len(rgb) == 8 and rgb[:2].lower() in ("c2", "c3")):
            colour = None  # by layer
        else:
            colour = colour_of(c, None)
        lw = o.get("linewt")
        if lw == 30:
            weight = inherited[1]
        elif lw in (None, 29, 31):
            weight = None
        else:
            weight = weight_of(lw, None)
        flags = int(o.get("ltype_flags") or 0)
        if flags == 1:
            dash = inherited[2]
        elif flags == 2:
            dash = ()  # continuous, whatever the layer says
        elif flags == 3:
            dash = ltypes.get(_h(o.get("ltype")), ())
        else:
            dash = None
        raw = (colour, weight, dash)
        use = lay.dash if dash is None else dash
        k = float(np.sqrt(abs(np.linalg.det(m[:2, :2])))) or 1.0
        scale = ltscale * (float(o.get("ltype_scale") or 1.0) or 1.0) * k
        width = 0.0
        if o.get("entity") == "LWPOLYLINE":
            width = float(o.get("const_width") or 0.0)
        elif o.get("entity") == "POLYLINE_2D":
            sw, ew = float(o.get("start_width") or 0.0), float(o.get("end_width") or 0.0)
            width = sw if abs(sw - ew) < 1e-9 else (sw + ew) / 2
        look = Look(
            colour or lay.colour,
            weight if weight is not None else lay.width_mm,
            tuple(round(x * scale, 6) for x in use) if use else None,
            round(width * k, 6),
        )
        return look, raw

    model = next((b for b in blocks.values() if (b.get("name") or "").upper() == "*MODEL_SPACE"), None)
    if model is not None:
        top = entities(model)
    else:  # (older drawings: model space entities marked so)
        top = [o for o in objs if o.get("entity") and o.get("entmode") == 2]

    def draw(o, m, inherited_layer, depth, inherited=(None, None, None)):
        kind_of = o.get("entity")
        if not kind_of:
            return
        layer = layer_by_handle.get(_h(o.get("layer")), "0")
        if layer == "0" and inherited_layer:
            layer = inherited_layer  # (in a block, layer 0 takes the INSERT's)
        if o.get("invisible"):
            return
        try:
            dwg.current, raw = resolve(o, layer, m, inherited)
            stack.append(raw)
            try:
                _one(o, kind_of, layer, m, depth)
            finally:
                stack.pop()
        except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError, AttributeError) as e:
            log.note(f"A {kind_of} in the drawing couldn't be read and was left out ({e})", "WARNING")

    def _one(o, k, layer, m, depth):
        if k == "LINE":
            dwg.add(layer, LINES, _apply(m, [o["start"], o["end"]]))
        elif k == "LWPOLYLINE":
            closed = bool(int(o.get("flag") or 0) & 512) or bool(int(o.get("flag") or 0) & 1)
            pts = o.get("points") or []
            if len(pts) >= 2:
                dwg.add(layer, LINES, _apply(m, _bulged(pts, o.get("bulges"), closed)), closed)
        elif k in ("POLYLINE_2D", "POLYLINE_3D"):
            verts = [by_handle.get(_h(r)) for r in o.get("vertex") or []]
            verts = [v for v in verts if v is not None and "point" in v]
            closed = bool(int(o.get("flag") or 0) & 1)
            if len(verts) >= 2:
                pts = [v["point"][:2] for v in verts]
                bul = [float(v.get("bulge") or 0.0) for v in verts]
                dwg.add(layer, LINES, _apply(m, _bulged(pts, bul, closed)), closed)
        elif k in ("ARC", "CIRCLE"):
            cx, cy = o["center"][:2]
            r = float(o["radius"])
            a0, a1 = (float(o["start_angle"]), float(o["end_angle"])) if k == "ARC" else (0.0, 2 * math.pi)
            pts = _arc(cx, cy, r, a0, a1)
            if (o.get("extrusion") or [0, 0, 1])[2] < 0:
                pts[:, 0] = -pts[:, 0]  # (drawn from below: mirrored)
            dwg.add(layer, LINES, _apply(m, pts), k == "CIRCLE")
        elif k == "ELLIPSE":
            c = np.asarray(o["center"][:2], float)
            ax = np.asarray(o["sm_axis"][:2], float)
            ratio = float(o["axis_ratio"])
            minor = np.array([-ax[1], ax[0]]) * ratio
            t0, t1 = float(o.get("start_angle") or 0.0), float(o.get("end_angle") or 2 * math.pi)
            while t1 <= t0:
                t1 += 2 * math.pi
            t = np.linspace(t0, t1, max(8, int((t1 - t0) / ARC_STEP) + 1))
            pts = c + np.outer(np.cos(t), ax) + np.outer(np.sin(t), minor)
            if (o.get("extrusion") or [0, 0, 1])[2] < 0:
                pts[:, 0] = -pts[:, 0]
            dwg.add(layer, LINES, _apply(m, pts))
        elif k == "SPLINE":
            pts = _spline(o)
            if pts is not None:
                dwg.add(layer, LINES, _apply(m, pts), bool(o.get("closed_b")))
        elif k in ("SOLID", "TRACE"):
            c = [o.get(f"corner{i}") for i in (1, 2, 4, 3)]
            if all(c):
                q = np.array([p[:2] for p in c] + [c[0][:2]], float)
                dwg.add(layer, LINES, _apply(m, q), True)
        elif k == "HATCH":
            for path in o.get("paths") or []:
                poly = path.get("polyline_paths")
                if poly:
                    pts = [p["point"][:2] for p in poly]
                    bul = [float(p.get("bulge") or 0.0) for p in poly]
                    if len(pts) >= 2:
                        dwg.add(layer, HATCH, _apply(m, _bulged(pts, bul, True)), True)
                    continue
                ring = []
                for seg in path.get("segs") or []:
                    t = seg.get("curve_type")
                    if t == 1 and seg.get("first_endpoint") is not None:  # a line
                        ring += [seg["first_endpoint"][:2], seg["second_endpoint"][:2]]
                    elif t == 2 and seg.get("center") is not None:  # an arc
                        a0, a1 = float(seg["start_angle"]), float(seg["end_angle"])
                        arc = _arc(seg["center"][0], seg["center"][1], float(seg["radius"]), a0, a1)
                        if not seg.get("is_ccw", 1):
                            arc = arc[::-1]
                        ring += arc.tolist()
                if len(ring) >= 3:
                    dwg.add(layer, HATCH, _apply(m, ring + ring[:1]), True)
        elif k in ("TEXT", "ATTRIB", "MTEXT"):
            text = o.get("text_value") if k != "MTEXT" else _strip_mtext(o.get("text") or "")
            if not text:
                return
            p = _apply(m, [o["ins_pt"][:2]])[0]
            h = float(o.get("height") or o.get("text_height") or 1.0) * float(np.sqrt(abs(np.linalg.det(m[:2, :2]))))
            rot = float(o.get("rotation") or 0.0)
            if k == "MTEXT" and o.get("x_axis_dir"):
                rot = math.atan2(o["x_axis_dir"][1], o["x_axis_dir"][0])
            rot += math.atan2(m[1, 0], m[0, 0])
            dwg.texts.setdefault(layer, []).append((float(p[0]), float(p[1]), h, rot, str(text)))
        elif k.startswith("DIMENSION") or k == "LEADER":
            if k == "LEADER":
                pts = o.get("points") or []
                if len(pts) >= 2:
                    dwg.add(layer, NOTES, _apply(m, [q[:2] for q in pts]))
                return
            blk = blocks.get(_h(o.get("block")))
            if blk is not None and depth < 8:
                for e in entities(blk):
                    sub_layer = layer_by_handle.get(_h(e.get("layer")), "0")
                    _one_as(e, layer if sub_layer == "0" else sub_layer, m, depth + 1, NOTES)
        elif k == "MULTILEADER":
            ctx = o.get("ctx") or {}
            for ld in ctx.get("leaders") or []:
                for ln in ld.get("lines") or []:
                    pts = ln.get("points") or []
                    if len(pts) >= 1 and ld.get("lastleaderlinept"):
                        pts = pts + [ld["lastleaderlinept"]]
                    if len(pts) >= 2:
                        dwg.add(layer, NOTES, _apply(m, [q[:2] for q in pts]))
            txt = (ctx.get("content") or {}).get("txt") or {}
            if txt.get("default_text") and txt.get("location"):
                p = _apply(m, [txt["location"][:2]])[0]
                dwg.texts.setdefault(layer, []).append(
                    (float(p[0]), float(p[1]), float(ctx.get("text_height") or 1.0), 0.0,
                     _strip_mtext(txt["default_text"]))
                )  # fmt: skip
        elif k in ("INSERT", "MINSERT"):
            h = _h(o.get("block_header"))
            if h in xref_blocks or depth >= 8:
                return  # XREFs are left out (Fen 261201)
            blk = blocks.get(h)
            if blk is None:
                return
            base = blk.get("base_pt") or [0, 0]
            mi = m @ _matrix(o.get("ins_pt") or [0, 0], o.get("scale") or [1, 1], float(o.get("rotation") or 0),
                             base)  # fmt: skip
            passed = stack[-1] if stack else (None, None, None)
            for e in entities(blk):
                draw(e, mi, layer, depth + 1, passed)

    def _one_as(e, layer, m, depth, kind):
        """A dimension's lines and text, all as annotations."""
        k = e.get("entity")
        if not k:
            return
        if k in ("TEXT", "MTEXT", "ATTRIB"):
            _one(e, k, layer, m, depth)
            return
        before = {key: len(v) for key, v in dwg.lines.items()}
        _one(e, k, layer, m, depth)
        for key in list(dwg.lines):
            if key[1] == kind:
                continue
            n0 = before.get(key, 0)
            moved = dwg.lines[key][n0:]
            flags = dwg.closed[key][n0:]
            looks = dwg.looks[key][n0:]
            if moved:
                del dwg.lines[key][n0:]
                del dwg.closed[key][n0:]
                del dwg.looks[key][n0:]
                for pts, cl, lk in zip(moved, flags, looks):
                    dwg.add(key[0], kind, pts, cl, lk)

    stack = []
    eye = np.eye(3)
    for o in top:
        draw(o, eye, "", 0)
    for name in {k[0] for k in dwg.lines} | set(dwg.texts):
        dwg.layers.setdefault(name, CadLayer(name))
    return dwg


# ---------------------------------------------------------------------- placing


def placement(project, link_params: dict, drawing_units: str):
    """fn(xy (n, 2) drawing coordinates) -> local coordinates, by the link's placement."""
    units = link_params.get("Units") or "map"
    if units == "map" and drawing_units not in ("map",):
        units = "map"  # the drawing's numbers are the map's (its INSUNITS only says what they are)
    map_m = project.length_unit.metres / project.map_scale  # one map unit, in metres
    k = 1.0 if units == "map" else UNIT_METRES.get(units, 1.0) / map_m
    crs = str(link_params.get("Crs") or "").strip().upper().replace("EPSG:", "")
    transformer = None
    if crs and crs.isdigit() and int(crs) != int(project.epsg or 0):
        try:
            from pyproj import Transformer

            transformer = Transformer.from_crs(int(crs), int(project.epsg), always_xy=True)
        except ImportError as e:
            # 0.43: the office's coordinate system has its conversion kept with the project (officecrs), which
            # works where pyproj is not (Blender)
            from . import officecrs

            if officecrs.code(project) == int(crs) and (officecrs.fit(project) or {}).get("epsg") == int(crs):

                class _Fit:
                    @staticmethod
                    def transform(x, y):
                        out, _how = officecrs.from_office(project, np.column_stack([x, y]))
                        return out[:, 0], out[:, 1]

                transformer = _Fit()
            else:
                raise CadError(
                    f"Placing a drawing from EPSG:{crs} needs QGIS (Blender can't convert coordinate systems): "
                    "read it in QGIS once, or set its shift by hand"
                ) from e
        k = 1.0  # (the CRS knows its own units)
    rot = math.radians(float(link_params.get("Rotation") or 0.0))
    sx, sy = float(link_params.get("ShiftX") or 0.0), float(link_params.get("ShiftY") or 0.0)
    oe, on, _ = project.origin

    def place(xy):
        xy = np.asarray(xy, float)[:, :2] * k
        if transformer is not None:
            e, n = transformer.transform(xy[:, 0], xy[:, 1])
            xy = np.column_stack([e, n])
        if rot:
            c, s = math.cos(rot), math.sin(rot)
            d = xy - (oe, on)
            xy = np.column_stack([oe + c * d[:, 0] - s * d[:, 1], on + s * d[:, 0] + c * d[:, 1]])
        xy = xy + (sx, sy)
        return np.column_stack(project.to_local_xy(xy[:, 0], xy[:, 1]))

    return place, k


# ---------------------------------------------------------------------- in the IFC


def links(project) -> list:
    """The linked drawings, in the order they were linked."""
    return [
        el
        for el in project.model.by_type("IfcAnnotation")
        if el.ObjectType == LINK_TYPE and (cached_pset(el, LINK_PSET) or {})
    ]


def params(el) -> dict:
    """A link's settings, with defaults for anything not set."""
    p = dict(LINK_DEFAULTS)
    raw = cached_pset(el, LINK_PSET) or {}
    for k, d in LINK_DEFAULTS.items():
        if raw.get(k) is not None:
            p[k] = type(d)(raw[k]) if not isinstance(d, bool) else bool(raw[k])
    for k in ("FileName", "RelativePath", "Fingerprint", "ReadWith", "Note"):
        p[k] = raw.get(k) or ""
    return p


def one_color(el):
    """The one color every line of the drawing is drawn in ("#rrggbb"), or None when they keep their own."""
    prm = params(el)
    return prm["OneColorValue"] if prm["OneColor"] else None


def hidden_layers(el) -> set:
    try:
        return set(json.loads(params(el)["HiddenLayers"] or "[]"))
    except ValueError:
        return set()


def pieces(project, link=None) -> list:
    """The copy's elements (of one link, or every link)."""
    gid = link.GlobalId if link is not None else None
    out = []
    for el in project.model.by_type("IfcAnnotation"):
        if el.ObjectType != PIECE_TYPE:
            continue
        p = cached_pset(el, PIECE_PSET) or {}
        if p and (gid is None or p.get("Link") == gid):
            out.append(el)
    return out


def piece_info(el) -> dict:
    p = cached_pset(el, PIECE_PSET) or {}
    dash = p.get("Dash") or ""
    return {
        "Link": p.get("Link") or "",
        "Layer": p.get("Layer") or "0",
        "Kind": p.get("Kind") or LINES,
        "Color": p.get("Color") or "#000000",
        "WidthMm": float(p.get("WidthMm") or DEFAULT_WEIGHT),
        "Dash": tuple(json.loads(dash)) if dash else None,
        "WidthMap": float(p.get("WidthMap") or 0.0),
        "LayerColour": p.get("LayerColour") or p.get("Color") or "#000000",
        "DrawingOff": bool(p.get("DrawingOff")),
    }


def style_key(info) -> str:
    """One look of a drawing layer's lines, as a name: "<layer>|<color>|<mm>|<dashes>|<width>"."""
    d = ",".join(f"{x:g}" for x in info["Dash"]) if info["Dash"] else ""
    return f"{info['Layer']}|{info['Color']}|{info['WidthMm']:g}|{d}|{info['WidthMap']:g}"


def shown(link, piece) -> bool:
    """Whether a piece of the copy shows: its kind switched on, its layer not switched off."""
    prm, info = params(link), piece_info(piece)
    if info["Kind"] == HATCH and not prm["ShowHatches"]:
        return False
    if info["Kind"] == NOTES and not prm["ShowAnnotations"]:
        return False
    return info["Layer"] not in hidden_layers(link)


def piece_lines(project, el) -> list:
    """A piece's lines in local coordinates: [(points (n, 2), closed)]."""
    out = []
    for rep in el.Representation.Representations if el.Representation else []:
        if rep.RepresentationIdentifier != "FootPrint" or rep.RepresentationType != "GeometricCurveSet":
            continue
        for item in rep.Items:
            for c in getattr(item, "Elements", None) or []:
                pts = np.array(c.Points.CoordList, float)[:, :2]
                idx = c.Segments[0].wrappedValue if c.Segments else None
                closed = bool(idx) and idx[0] == idx[-1]
                if idx:
                    pts = pts[np.array(idx) - 1]
                if len(pts) < 2 or np.ptp(pts, axis=0).max() <= 0:
                    continue  # (no length: in copies kept before 0.20.0)
                out.append((pts, closed))
    return out


def piece_texts(el) -> list:
    """A piece's texts in local coordinates: [(x, y, height, rotation (rad), text)]."""
    out = []
    for rep in el.Representation.Representations if el.Representation else []:
        if rep.RepresentationIdentifier != "Annotation":
            continue
        for t in rep.Items:
            if not t.is_a("IfcTextLiteral"):
                continue
            pl = t.Placement
            x, y = pl.Location.Coordinates[:2]
            d = pl.RefDirection.DirectionRatios if pl.RefDirection is not None else (1.0, 0.0)
            h = float(t.Extent.SizeInY) if t.is_a("IfcTextLiteralWithExtent") else 1.0
            out.append((float(x), float(y), h, math.atan2(d[1], d[0]), t.Literal))
    return out


def link_drawing(project, path, name: str | None = None) -> object:
    """Link a DWG: its reference and settings in the IFC; read it (copy) with refresh()."""
    path = Path(path).resolve()
    if not path.is_file():
        raise CadError(f"{path} is not a file")
    if path.suffix.lower() != ".dwg":
        raise CadError(f"{path.name} isn't a DWG drawing")
    m = project.model
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name or path.stem)
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = LINK_TYPE
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    rel = _relative(project, path)
    project._set_pset(el, LINK_PSET, {"RidgeKind": KIND, "FileName": path.name, "RelativePath": rel,
                                      "Fingerprint": "", **{k: v for k, v in LINK_DEFAULTS.items()}})  # fmt: skip
    ref = m.createIfcDocumentReference(rel or path.name, None, path.name, "Linked CAD drawing (read only)", None)
    m.createIfcRelAssociatesDocument(ifcopenshell.guid.new(), None, "Ridge CAD link", None, [el], ref)
    from . import sources
    from .project import Chunk

    project.assign_chunk(el, Chunk.MAIN)
    sources.remember(project, el.GlobalId, path)
    project.forget(f"source:{el.GlobalId}")
    return el


def _relative(project, path) -> str:

    if project.path is None:
        return ""
    try:
        return portable_rel(Path(path).resolve(), Path(project.path).resolve().parent)
    except ValueError:
        return ""


def set_param(project, el, key, value) -> None:
    if key not in LINK_DEFAULTS:
        raise ValueError(f"{key!r} isn't a drawing setting")
    d = LINK_DEFAULTS[key]
    if key == "Units" and value not in dict(UNITS):
        raise ValueError(f"A drawing's units are one of {', '.join(dict(UNITS).values())}")
    if key == "Crs":
        v = str(value or "").strip().upper().replace("EPSG:", "")
        if v and not v.isdigit():
            raise ValueError("A coordinate system is an EPSG number (2249), or empty for the project's")
        value = v
    if key == "OneColorValue":
        from .elevation import _hex

        value = _hex(value)
    if isinstance(d, bool):
        value = bool(value)
    elif isinstance(d, float):
        value = float(value)
    project._set_pset(el, LINK_PSET, {key: value})


def set_layer_shown(project, el, layer: str, on: bool) -> None:
    hid = hidden_layers(el)
    (hid.discard if on else hid.add)(layer)
    project._set_pset(el, LINK_PSET, {"HiddenLayers": json.dumps(sorted(hid))})


def layer_names(project, el) -> list:
    """The drawing's layers that have something in the copy, in name order, with their look:
    [(name, color, width mm, dash, kinds)]."""
    out = {}
    for p in pieces(project, el):
        i = piece_info(p)
        cur = out.setdefault(i["Layer"], [i["Layer"], i["LayerColour"], i["WidthMm"], i["Dash"], set()])
        cur[4].add(i["Kind"])
    return [tuple(v) for _k, v in sorted(out.items(), key=lambda kv: kv[0].lower())]


def source(project, el):
    """The link as a sources.Source: found by name or path; any content (a drawing changes)."""
    from .sources import Source

    return Source(el.GlobalId, f"Drawing: {el.Name}", el, LINK_PSET, lambda p: Path(p).suffix.lower() == ".dwg")


def locate(project, el):
    from . import sources

    return sources.find(project, source(project, el))


def fingerprint(path) -> str:
    """The whole file's hash (0.34): a point cloud's sampled fingerprint could miss an edit to a drawing
    between its samples, and a drawing is small enough to read whole (a 50 MB DWG: about 0.1 s)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


def refresh(project, el, force: bool = False, dwgread=None, only_check: bool = False) -> dict:
    """Read the linked drawing again when it changed (or force), replacing the copy.
    Returns {"read": bool, "missing": bool, "counts": {kind: n}, "layers": n, "xrefs": [names]}.
    only_check (0.43, Fen 261209: "I wouldnt want it to read automatically if the file itself changed, just a
    note saying so and I would manually choose to refresh"): a drawing that changed is not read; the result says
    {"changed": True}. (A link with no copy yet is still read: there is nothing to show otherwise.)"""
    path = locate(project, el)
    if path is None:
        return {"read": False, "missing": True}
    from .sources import _stamp

    stamp = _stamp(path)  # (the hash kept while the file's size and time stay: Refresh asks every time)
    kept = project.recall(f"cad-fingerprint:{path}")
    fp = kept[1] if kept is not None and kept[0] == stamp and not force else fingerprint(path)
    project.keep(f"cad-fingerprint:{path}", (stamp, fp))
    prm = params(el)
    if not force and fp == prm["Fingerprint"] and pieces(project, el):
        return {"read": False, "missing": False}
    if only_check and not force and pieces(project, el):
        return {"read": False, "missing": False, "changed": True}
    dwg = read(path, dwgread)
    write_copy(project, el, dwg)
    project._set_pset(el, LINK_PSET, {"Fingerprint": fp, "FileName": Path(path).name})
    off = follow_drawing_layers(project, el, dwg)
    c = dwg.counts()
    return {"read": True, "missing": False, "counts": c, "layers": len(dwg.layers), "xrefs": dwg.xrefs,
            "layers_off": off}  # fmt: skip


def follow_drawing_layers(project, el, dwg: Drawing) -> int:
    """The link's layers on and off as the drawing has them (0.25, Fen 261204: "if it were possible
    to also bring in the visibility state of each layer"). The first time a drawing is read, every
    layer off or frozen in it is off here. When it is read again, only the layers switched in the
    drawing since follow it: what was switched here in Ridge stays as it was set. Returns how many of
    the drawing's layers (with something in the copy) are off in it."""
    used = {layer for layer, _kind in dwg.lines} | set(dwg.texts)
    off_now = {name for name, lay in dwg.layers.items() if lay.off and name in used}
    raw = (cached_pset(el, LINK_PSET) or {}).get("DrawingOffLayers")
    try:
        before = set(json.loads(raw)) if raw else None
    except ValueError:
        before = None
    hid = hidden_layers(el)
    if before is None:
        hid |= off_now
    else:
        hid |= off_now - before  # switched off in the drawing since
        hid -= before - off_now  # switched back on in it
    project._set_pset(el, LINK_PSET, {"HiddenLayers": json.dumps(sorted(hid)),
                                      "DrawingOffLayers": json.dumps(sorted(off_now))})  # fmt: skip
    return len(off_now)


def remove_copy(project, el) -> None:
    for p in pieces(project, el):
        ifcopenshell.api.run("root.remove_product", project.model, product=p)


def unlink(project, el) -> None:
    """The link and its copy taken out of the IFC (the drawing is never touched)."""
    remove_copy(project, el)
    for assoc in list(getattr(el, "HasAssociations", None) or []):
        if assoc.is_a("IfcRelAssociatesDocument"):
            doc = assoc.RelatingDocument
            project.model.remove(assoc)
            if not getattr(doc, "DocumentRefForObjects", None):
                project.model.remove(doc)
    ifcopenshell.api.run("root.remove_product", project.model, product=el)


def write_copy(project, el, dwg: Drawing) -> int:
    """The drawing's linework into the IFC, placed by the link's settings (the old copy replaced):
    one piece per drawing layer, kind and look (Fen 261201: lines drawn with their own lineweight,
    linetype and color where they don't follow their layer). Returns the number of pieces."""
    remove_copy(project, el)
    place, _k = placement(project, params(el), dwg.units)
    groups = {}  # (layer, kind, Look): ([lines], [closed])
    for (layer, kind), lines in dwg.lines.items():
        lay = dwg.layers.get(layer) or CadLayer(layer)
        default = Look(lay.colour, lay.width_mm, lay.dash, 0.0)
        looks = dwg.looks.get((layer, kind)) or [None] * len(lines)
        for pts, cl, lk in zip(lines, dwg.closed[(layer, kind)], looks):
            g = groups.setdefault((layer, kind, lk or default), ([], []))
            g[0].append(pts)
            g[1].append(cl)
    for layer in dwg.texts:  # (each layer's texts with its first annotation piece, or one of their own)
        if not any(k[0] == layer and k[1] == NOTES for k in groups):
            lay = dwg.layers.get(layer) or CadLayer(layer)
            groups[(layer, NOTES, Look(lay.colour, lay.width_mm, None, 0.0))] = ([], [])
    n = 0
    texts_done = set()
    for layer, kind, look in sorted(groups, key=lambda k: (k[0], k[1], k[2].key())):
        lines, closed = groups[(layer, kind, look)]
        texts = []
        if kind == NOTES and layer not in texts_done:
            texts = dwg.texts.get(layer, [])
            texts_done.add(layer)
        if not lines and not texts:
            continue
        _write_piece(project, el, dwg, place, _k, layer, kind, look, lines, closed, texts)
        n += 1
    return n


def _write_piece(project, el, dwg, place, k, layer, kind, look, lines, closed, texts):
    from .project import Chunk

    m = project.model
    lay = dwg.layers.get(layer) or CadLayer(layer)
    p = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=f"{el.Name} | {layer}")
    p.PredefinedType = "USERDEFINED"
    p.ObjectType = PIECE_TYPE
    ifcopenshell.api.run("spatial.assign_container", m, products=[p], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=p)
    reps = []
    if lines:
        curves = []
        for pts, cl in zip(lines, closed):
            loc = np.round(place(pts), 4)
            if cl and len(loc) > 2 and np.allclose(loc[0], loc[-1]):
                loc = loc[:-1]
            plist = m.createIfcCartesianPointList2D(loc.tolist())
            idx = list(range(1, len(loc) + 1)) + ([1] if cl and len(loc) > 2 else [])
            curves.append(m.createIfcIndexedPolyCurve(plist, [m.createIfcLineIndex(idx)], False))
        cset = m.createIfcGeometricCurveSet(curves)
        reps.append(m.createIfcShapeRepresentation(project.context("FootPrint"), "FootPrint", "GeometricCurveSet",
                                                   [cset]))  # fmt: skip
    if texts:
        items = []
        for x, y, h, rot, text in texts:
            at, ahead = place(np.array([[x, y], [x + 1.0, y]]))  # (a unit step along x: turn and scale)
            lx, ly = at
            ang = math.atan2(ahead[1] - at[1], ahead[0] - at[0]) + rot
            scale = float(np.hypot(*(ahead - at)))
            hh = max(h * scale, 1e-3)
            plc = m.createIfcAxis2Placement2D(m.createIfcCartesianPoint([float(lx), float(ly)]),
                                              m.createIfcDirection([math.cos(ang), math.sin(ang)]))  # fmt: skip
            ext = m.createIfcPlanarExtent(max(hh * 0.6 * max(len(text), 1), 1e-3), hh)
            items.append(m.createIfcTextLiteralWithExtent(text[:2000], plc, "RIGHT", ext, "bottom-left"))
        ctx = project.context("Annotation") if _has_ctx(project, "Annotation") else project.context("FootPrint")
        reps.append(m.createIfcShapeRepresentation(ctx, "Annotation", "Annotation2D", items))
    p.Representation = m.createIfcProductDefinitionShape(None, None, reps)
    project._set_pset(
        p,
        PIECE_PSET,
        {
            "Link": el.GlobalId,
            "Layer": layer,
            "Kind": kind,
            "Color": look.colour,
            "WidthMm": float(look.width_mm),
            "Dash": json.dumps([round(float(d) * k, 4) for d in look.dash]) if look.dash else "",
            "WidthMap": round(float(look.width_map) * k, 4),
            "LayerColour": lay.colour,
            "DrawingOff": bool(lay.off),
        },
    )
    project.assign_chunk(p, Chunk.MAIN)


def _has_ctx(project, name) -> bool:
    try:
        project.context(name)
        return True
    except Exception:  # (an IFC without an Annotation context: texts go in FootPrint's)
        return False


def summary(project, el) -> list[str]:
    """The panel's lines about a link."""
    prm = params(el)
    found = locate(project, el)
    out = [f"File: {prm['FileName']}"]
    if found is None:
        out.append("Drawing not found on this computer: its last copy shows (Locate… to point at it)")
    c = {LINES: 0, HATCH: 0, NOTES: 0}
    for p in pieces(project, el):
        c[piece_info(p)["Kind"]] += 1
    out.append(f"{len(layer_names(project, el))} layers with content; read only (never written to)")
    return out


def _register_kind():
    from . import kinds

    @kinds.register
    class CadLink(kinds.ElementKind):
        """A linked CAD drawing (read only), its copy kept with it."""

        key = KIND
        label = "Linked drawing"
        ifc_class = "IfcAnnotation"
        pset = LINK_PSET
        carries_forward = True


_register_kind()
