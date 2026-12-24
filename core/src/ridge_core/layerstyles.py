"""Layer colors and line styles shared between the apps: QGIS's symbology carried into Blender.

RDG request (0.6.7): the visibility and line styles set in QGIS should show the same in
Blender. Visibility stays separate in each app (decided with RDG); colors and lines are
stored in the IFC with its standard presentation styles, one pair per layer, named after the
layer's role ("Ridge style: context:Wetlands"):

* IfcSurfaceStyle with IfcSurfaceStyleShading: the fill color and its transparency;
* IfcCurveStyle: the line color and width (in millimeters, as QGIS draws it).

QGIS writes them when it saves; Blender draws its lines from them (0.19, Fen 261201: "right now
the linework in Blender gets muddy because its all black"): their color, width and dashes (the
dashes kept as IfcCurveStyleFont, the standard place).

Blender can draw a layer its own way (an override, "Ridge Blender style: <role>"), kept apart so a
later QGIS change never overwrites it and nothing goes back to QGIS (Fen 261201: "maybe best not to
have blender push to QGIS").
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass

import ifcopenshell.api

PREFIX = "Ridge style: "
BLENDER_PREFIX = "Ridge Blender style: "  # Blender's own look for a layer (0.19)

# Dash patterns a layer can take in Blender, in millimetres (as QGIS's simple line styles)
DASHES = (
    ("solid", "Solid", None),
    ("dash", "Dashed", (3.0, 1.5)),
    ("dot", "Dotted", (0.4, 1.0)),
    ("dashdot", "Dash dot", (3.0, 1.0, 0.4, 1.0)),
    ("long", "Long dash", (6.0, 2.0)),
)


@dataclass
class LayerStyle:
    role: str
    fill: tuple | None = None  # (r, g, b, a) 0-1, or None for no fill
    line: tuple | None = None  # (r, g, b, a)
    width_mm: float | None = None
    dash: tuple | None = None  # dash, gap, ... in millimetres (None: solid)

    @property
    def colour(self):
        """The color Blender shows the layer's objects in: the line's for outlines, else the fill."""
        return self.line or self.fill


def _same(a, b, tol: float = 0.002) -> bool:
    """Two layers' styles the same to what the IFC keeps of them (0.50, review 261211). A fill's opacity was stored
    to three places and compared at four, so a layer with an opacity like 0.2353 never matched what was stored
    and was written again at every Refresh (five layers on Site A, a color left behind in the file each
    time)."""
    if a is None or b is None:
        return a is b
    if a.role != b.role or a.dash != b.dash:
        return False
    for x, y in ((a.fill, b.fill), (a.line, b.line)):
        if (x is None) != (y is None):
            return False
        if x is a.line and x is not None:
            x, y = x[:3], y[:3]  # a line's opacity is not kept in the IFC, so it cannot count as a difference
        if x is not None and (
            len(x) != len(y) or any(abs(float(p) - float(q)) > tol for p, q in zip(x, y, strict=True))
        ):
            return False
    if (a.width_mm is None) != (b.width_mm is None):
        return False
    return a.width_mm is None or abs(float(a.width_mm) - float(b.width_mm)) < 1e-3


class LayerStyles:
    """The project's shared layer styles (read and write)."""

    def __init__(self, project, prefix: str = PREFIX):
        self.project = project
        self.model = project.model
        self.prefix = prefix

    def _named(self, ifc_class):
        n = len(self.prefix)
        return {s.Name[n:]: s for s in self.model.by_type(ifc_class) if (s.Name or "").startswith(self.prefix)}

    def all(self) -> dict:
        """{role: LayerStyle} (read once while held(), see there)."""
        if _HELD is not None:
            key = (id(self.model), self.prefix)
            if key not in _HELD:
                _HELD[key] = self._read()
            return _HELD[key]
        return self._read()

    def _read(self) -> dict:
        out = {}
        for role, s in self._named("IfcSurfaceStyle").items():
            st = out.setdefault(role, LayerStyle(role))
            for item in s.Styles or []:
                if item.is_a("IfcSurfaceStyleShading"):
                    c = item.SurfaceColour
                    a = 1.0 - float(getattr(item, "Transparency", None) or 0.0)
                    st.fill = (c.Red, c.Green, c.Blue, a)
        for role, s in self._named("IfcCurveStyle").items():
            st = out.setdefault(role, LayerStyle(role))
            if s.CurveColour is not None and s.CurveColour.is_a("IfcColourRgb"):
                c = s.CurveColour
                st.line = (c.Red, c.Green, c.Blue, 1.0)
            if s.CurveWidth is not None:
                st.width_mm = float(s.CurveWidth.wrappedValue)
            font = s.CurveFont
            if font is not None and font.is_a("IfcCurveStyleFont") and font.PatternList:
                st.dash = tuple(
                    float(v)
                    for pat in font.PatternList
                    for v in (pat.VisibleSegmentLength, pat.InvisibleSegmentLength)
                )
        return out

    def get(self, role) -> LayerStyle | None:
        return self.all().get(role)

    def write(self, styles) -> int:
        """Store each LayerStyle (replacing that layer's earlier one). Returns how many changed."""
        surf, curve = self._named("IfcSurfaceStyle"), self._named("IfcCurveStyle")
        if _HELD is not None:
            _HELD.clear()
        old = self.all()
        changed = 0
        for st in styles:
            if _same(old.get(st.role), st):
                continue
            changed += 1
            if st.fill is not None:
                s = surf.get(st.role) or ifcopenshell.api.run("style.add_style", self.model, name=PREFIX + st.role)
                for item in list(s.Styles or []):
                    if item.is_a("IfcSurfaceStyleShading"):
                        ifcopenshell.api.run("style.remove_surface_style", self.model, style=item)
                ifcopenshell.api.run(
                    "style.add_surface_style",
                    self.model,
                    style=s,
                    ifc_class="IfcSurfaceStyleShading",
                    attributes={
                        "SurfaceColour": {"Name": None, "Red": st.fill[0], "Green": st.fill[1], "Blue": st.fill[2]},
                        "Transparency": round(1.0 - float(st.fill[3]), 4),
                    },
                )
            if st.line is not None:
                c = curve.get(st.role)
                rgb = self.model.createIfcColourRgb(None, *[float(v) for v in st.line[:3]])
                width = (
                    self.model.create_entity("IfcPositiveLengthMeasure", float(st.width_mm)) if st.width_mm else None
                )
                font = self._font(st.dash)
                if c is None:
                    self.model.createIfcCurveStyle(self.prefix + st.role, font, width, rgb, None)
                else:
                    was, was_rgb = c.CurveFont, c.CurveColour
                    c.CurveColour, c.CurveWidth, c.CurveFont = rgb, width, font
                    if was_rgb is not None and was_rgb.is_a("IfcColourRgb") and not self.model.get_inverse(was_rgb):
                        self.model.remove(was_rgb)  # (0.50: the color it replaced was left in the file each time)
                    if was is not None and was.is_a("IfcCurveStyleFont") and was != font:
                        for pat in was.PatternList or []:
                            self.model.remove(pat)
                        self.model.remove(was)
        return changed

    def _font(self, dash):
        """A dash pattern as IfcCurveStyleFont (pairs of drawn and left-out lengths), or None."""
        if not dash:
            return None
        d = [max(float(v), 0.01) for v in dash]
        if len(d) % 2:
            d.append(d[-1])
        pats = [self.model.createIfcCurveStyleFontPattern(d[i], d[i + 1]) for i in range(0, len(d), 2)]
        return self.model.createIfcCurveStyleFont("Ridge dash", pats)

    def remove(self, role) -> bool:
        """A layer's style taken out (Blender's own look: back to QGIS's)."""
        if _HELD is not None:
            _HELD.clear()
        gone = False
        for ifc_class in ("IfcSurfaceStyle", "IfcCurveStyle"):
            st = self._named(ifc_class).get(role)
            if st is None:
                continue
            if ifc_class == "IfcCurveStyle" and st.CurveFont is not None and st.CurveFont.is_a("IfcCurveStyleFont"):
                for pat in st.CurveFont.PatternList or []:
                    self.model.remove(pat)
                self.model.remove(st.CurveFont)
            if ifc_class == "IfcSurfaceStyle":
                ifcopenshell.api.run("style.remove_style", self.model, style=st)
            else:
                self.model.remove(st)
            gone = True
        return gone


_HELD: dict | None = None


@contextlib.contextmanager
def held():
    """While drawing many layers at once, every layer's look is read from the file once, not once
    per layer (Fen 261202: a phase switch read all the looks again for each drawing layer)."""
    global _HELD
    outer = _HELD
    _HELD = {} if outer is None else outer
    try:
        yield
    finally:
        _HELD = outer


def overrides(project) -> LayerStyles:
    """Blender's own looks for layers (never sent to QGIS)."""
    return LayerStyles(project, BLENDER_PREFIX)


def line_look(project, role) -> tuple[LayerStyle | None, bool]:
    """(the look Blender draws a layer's lines with, whether it is Blender's own): its own look if it
    has one, else QGIS's."""
    own = overrides(project).get(role)
    if own is not None and own.line is not None:
        return own, True
    return LayerStyles(project).get(role), False


def hex_colour(rgba) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, float(c))) * 255):02x}" for c in list(rgba)[:3])


def rgba_of(hexstr: str, alpha: float = 1.0) -> tuple:
    h = str(hexstr).lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, alpha)


def dash_pieces(pts, pattern) -> list:
    """A line cut into its dashes: pts (n, 2 or 3), pattern (dash, gap, ...) in the same units as
    pts. Returns the drawn pieces [(m, k) arrays]. No pattern: the line itself."""
    import numpy as np

    pts = np.asarray(pts, float)
    if not pattern or len(pts) < 2 or sum(pattern) <= 0:
        return [pts]
    pat = [max(float(v), 1e-9) for v in pattern]
    if len(pat) % 2:
        pat.append(pat[-1])
    seg = np.linalg.norm(np.diff(pts[:, :2], axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    if total <= 0:
        return [pts]
    period = sum(pat)
    if total / period > 20000:  # (a pattern far too fine for the line: drawn solid)
        return [pts]
    out, t, k = [], 0.0, 0
    while t < total:
        length = pat[k % len(pat)]
        if k % 2 == 0:  # drawn
            a, b = t, min(t + length, total)
            inner = (cum > a) & (cum < b)
            ts = np.concatenate([[a], cum[inner], [b]])
            piece = np.column_stack([np.interp(ts, cum, pts[:, j]) for j in range(pts.shape[1])])
            if len(piece) >= 2 and b > a:
                out.append(piece)
        t += length
        k += 1
    return out


# ---------- a layer drawn by its features' own looks (0.105.44)
# Fen 261223: "When context is imported with QGIS line styles ... They dont seem to come in looking right in
# Blender". A layer had one look: its first symbol's color, width and dashes. A layer styled by categories or rules
# has a symbol for each class of its features; a symbol can be several lines one on another (a road's casing under
# its fill) or marks set along a line. Each class is kept as its parts, bottom first: the roles
# "<layer's role>#<class>~<part>"; each feature keeps its class (`Ridge_Source.Look`); Blender draws a line a part.
LOOK = "Look"


def part_role(role: str, cls: str, part: int) -> str:
    return f"{role}#{cls}~{int(part)}"


def class_parts(project, role: str, cls: str) -> list:
    """The looks a class of a layer is drawn with, bottom first ([] when it has none: the layer's own look)."""
    if cls in (None, ""):
        return []
    head = f"{role}#{cls}~"
    found = [(int(r[len(head) :]), st) for r, st in LayerStyles(project).all().items()
             if r.startswith(head) and r[len(head) :].isdigit()]  # fmt: skip
    return [st for _k, st in sorted(found, key=lambda x: x[0]) if st.line is not None]


def feature_look(el) -> str:
    """The class a feature is drawn as ("": its layer's own look)."""
    from .pset_cache import cached_pset

    return str((cached_pset(el, "Ridge_Source") or {}).get(LOOK) or "")


def set_feature_looks(project, els, by: dict) -> int:
    """Each feature's class kept with it: by {GlobalId: class}; one not in it has none. Returns how many changed."""
    n = 0
    for el in els:
        want = str(by.get(el.GlobalId) or "")
        if feature_look(el) != want:
            project.set_pset(el, "Ridge_Source", {LOOK: want or None})
            n += 1
    return n


def drop_parts(project, role: str, keep) -> int:
    """The parts of a layer's classes that are no longer any class's taken out of the project (a class that had two
    lines and now has one, a layer back to one plain look): keep: the part roles there are now. Returns how many."""
    global _HELD
    styles = LayerStyles(project)
    model = project.model
    head, keep, n = f"{role}#", set(keep), 0
    for r, st in list(styles._named("IfcCurveStyle").items()):
        if not r.startswith(head) or r in keep:
            continue
        font, colour = st.CurveFont, st.CurveColour
        model.remove(st)
        if colour is not None and colour.is_a("IfcColourRgb") and not model.get_inverse(colour):
            model.remove(colour)
        if font is not None and font.is_a("IfcCurveStyleFont") and not model.get_inverse(font):
            for pat in font.PatternList or []:
                model.remove(pat)
            model.remove(font)
        n += 1
    if n and _HELD is not None:
        _HELD.clear()
    return n
