"""A page drawn as vector graphics (0.105.9, out of report.py: the outside review of 0.102.0's layers): an SVG page,
the PDF made of several, an engineering station's text, the cut and fill colours as the pages show them. Used by the
analysis report, Section Views' drawings and Balance within's page; it reads nothing of a project.
"""

from __future__ import annotations

from html import escape

from .cutfill_colours import CUT_LIGHT as _CL
from .cutfill_colours import FILL_LIGHT as _FL
from .cutfill_colours import hex_of

W, H = 1632, 1056  # 17 x 11 in at 96 px per inch
MARGIN = 48
PX_PER_INCH = 96.0
# 0.105.54 (Fen 261224: "Can there be a standard paper size selector for the PDF too? Say all the Arch and Ansi
# paper sizes?"): the sheets a drawing can be made on, wide side across, in inches. ANSI B is what every page was.
PAPERS = (
    ("ANSI A", 11.0, 8.5), ("ANSI B", 17.0, 11.0), ("ANSI C", 22.0, 17.0), ("ANSI D", 34.0, 22.0),
    ("ANSI E", 44.0, 34.0), ("Arch A", 12.0, 9.0), ("Arch B", 18.0, 12.0), ("Arch C", 24.0, 18.0),
    ("Arch D", 36.0, 24.0), ("Arch E1", 42.0, 30.0), ("Arch E", 48.0, 36.0),
)  # fmt: skip
PAPER = "ANSI B"


def paper_label(name: str) -> str:
    w, h = paper_inches(name)
    return f"{name} ({w:g} x {h:g} in)"


def paper_inches(name: str) -> tuple:
    """A sheet's (width, height) in inches; one not known is ANSI B."""
    by = {n: (w, h) for n, w, h in PAPERS}
    return by.get(str(name or ""), by[PAPER])


def paper_px(name: str) -> tuple:
    """A sheet's (width, height) in page pixels (96 to the inch)."""
    w, h = paper_inches(name)
    return round(w * PX_PER_INCH), round(h * PX_PER_INCH)


SHADES = 5  # steps from pale to full colour
CUT_LIGHT, FILL_LIGHT = hex_of(_CL), hex_of(_FL)


def shade(ramp, k: int) -> str:
    """Color of shade k (0 palest .. SHADES-1 full) on a ramp."""
    t = k / (SHADES - 1)
    return "#" + "".join(f"{round(a + (b - a) * t):02x}" for a, b in zip(*ramp))


INK, GREY, FAINT = "#222", "#888", "#ddd"
FONT = "Helvetica, Arial, sans-serif"


def text_width(s: str, size: float, bold: bool = False) -> float:
    """About how wide text is drawn (the report's sans-serif): to place something just after it."""
    return len(str(s)) * size * (0.62 if bold else 0.56)


class SvgPage:
    """One SVG page: drawing primitives in page pixels (kept too, so the page can be a PDF: pdf_of)."""

    def __init__(self, title: str, subtitle: str = "", size=None):
        self.size = tuple(size) if size else (W, H)  # (0.105.54: its sheet, in page pixels; 17 x 11 in when not said)
        self.parts: list[str] = []
        self.ops: list[tuple] = []  # (kind, args): what pdf_of draws
        self.text(MARGIN, MARGIN, title, size=22, weight="bold")
        if subtitle:
            self.text(MARGIN, MARGIN + 24, subtitle, size=12, fill=GREY)

    def text(self, x, y, s, size=11, fill=INK, anchor="start", weight="normal", rotate=None, halo=False):
        self.ops.append(("text", (x, y, str(s), size, fill, anchor, weight, rotate, halo)))
        tr = f' transform="rotate({rotate} {x:.1f} {y:.1f})"' if rotate else ""
        if halo:  # a white edge so the label reads over lines (drawn first: works in every viewer)
            self.parts.append(
                f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" fill="white" '
                f'stroke="white" stroke-width="3" stroke-linejoin="round" text-anchor="{anchor}" '
                f'font-weight="{weight}"{tr}>{escape(str(s))}</text>'
            )
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}"{tr}>{escape(str(s))}</text>'
        )

    def line(self, x0, y0, x1, y1, stroke=INK, width=1.0, dash=None):
        self.ops.append(("poly", ([(x0, y0), (x1, y1)], stroke, width, dash, "none")))
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" '
            f'stroke="{stroke}" stroke-width="{width}"{d}/>'
        )

    def rect(self, x, y, w, h, fill="none", stroke="none", width=1.0):
        w, h = max(w, 0), max(h, 0)
        d = f"M{x:.1f},{y:.1f} L{x + w:.1f},{y:.1f} L{x + w:.1f},{y + h:.1f} L{x:.1f},{y + h:.1f} Z"
        self.ops.append(("path", (d, fill, stroke, width)))
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{max(h, 0):.1f}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width}"/>'
        )

    def polyline(self, pts, stroke=INK, width=1.0, dash=None, fill="none"):
        if len(pts) < 2:
            return
        self.ops.append(("poly", (list(pts), stroke, width, dash, fill)))
        d = f' stroke-dasharray="{dash}"' if dash else ""
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        tag = "polygon" if fill != "none" else "polyline"
        self.parts.append(f'<{tag} points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"{d}/>')

    def path(self, d, fill="none", stroke="none", width=1.0, rule="evenodd"):
        self.ops.append(("path", (d, fill, stroke, width)))
        self.parts.append(
            f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" fill-rule="{rule}"/>'
        )

    def svg(self) -> str:
        w, h = self.size
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="white"/>' + "".join(self.parts) + "</svg>"
        )


# ---------- PDF (0.22, Fen 261203: "can the preview of 4 tries be a PDF?"): the pages' own drawing,
# written as a PDF with nothing to install (both apps; Helvetica, one of PDF's own fonts)

_NAMED = {"white": "#ffffff", "black": "#000000", "none": None}


def _rgb(colour):
    c = _NAMED.get(colour, colour)
    if not c or not str(c).startswith("#"):
        return None
    c = str(c)[1:]
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return tuple(int(c[i : i + 2], 16) / 255 for i in (0, 2, 4))


def _pdf_text(s: str) -> bytes:
    raw = s.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _path_ops(d: str) -> str:
    out = []
    for tok in d.replace("M", " M ").replace("L", " L ").replace("Z", " Z ").split():
        if tok == "M":
            cmd = "m"
        elif tok == "L":
            cmd = "l"
        elif tok == "Z":
            out.append("h")
        else:
            x, y = tok.split(",")
            out.append(f"{float(x):.2f} {float(y):.2f} {cmd}")
            cmd = "l"
    return "\n".join(out)


def _page_stream(page: SvgPage) -> bytes:
    k = 72 / 96  # page pixels to points
    pw, ph = getattr(page, "size", (W, H))
    out = [f"{k:.4f} 0 0 {-k:.4f} 0 {ph * k:.2f} cm", "1 1 1 rg", f"0 0 {pw} {ph} re f", "1 j 1 J"]
    for kind, a in page.ops:
        if kind == "path":
            d, fill, stroke, width = a
            f, st = _rgb(fill), _rgb(stroke)
            if not f and not st:
                continue
            out.append(_path_ops(d))
            if f:
                out.append("{:.3f} {:.3f} {:.3f} rg".format(*f))
            if st:
                out.append("{:.3f} {:.3f} {:.3f} RG {:.2f} w".format(*st, width))
            out.append("B*" if f and st else ("f*" if f else "S"))
        elif kind == "poly":
            pts, stroke, width, dash, fill = a
            f, st = _rgb(fill), _rgb(stroke)
            out.append(f"{pts[0][0]:.2f} {pts[0][1]:.2f} m " + " ".join(f"{x:.2f} {y:.2f} l" for x, y in pts[1:]))
            if f:
                out.append("h {:.3f} {:.3f} {:.3f} rg".format(*f))
            if st:
                dash_ops = f"[{dash.replace(',', ' ')}] 0 d" if dash else "[] 0 d"
                out.append("{:.3f} {:.3f} {:.3f} RG {:.2f} w {}".format(*st, width, dash_ops))
            out.append("B" if f and st else ("f" if f else "S"))
        elif kind == "text":
            x, y, s, size, fill, anchor, weight, rotate, halo = a
            font = "/F2" if weight == "bold" else "/F1"
            w = text_width(s, size, bold=weight == "bold")
            dx = -w if anchor == "end" else (-w / 2 if anchor == "middle" else 0.0)
            c = _rgb(fill) or (0, 0, 0)
            import math

            r = math.radians(rotate or 0.0)
            cs, sn = math.cos(r), math.sin(r)
            tm = f"{cs:.4f} {sn:.4f} {sn:.4f} {-cs:.4f} {x + dx * cs:.2f} {y + dx * sn:.2f} Tm"
            if halo:
                out.append(f"BT {font} {size} Tf {tm} 2 Tr 1 1 1 rg 1 1 1 RG 3 w (" + _pdf_text(s).decode("latin-1")
                           + ") Tj ET")  # fmt: skip
            out.append("BT {} {} Tf {} 0 Tr {:.3f} {:.3f} {:.3f} rg (".format(font, size, tm, *c)
                       + _pdf_text(s).decode("latin-1") + ") Tj ET")  # fmt: skip
    return "\n".join(out).encode("latin-1")


def pdf_of(pages) -> bytes:
    """A PDF of report pages (SvgPage), one page each, each on its own sheet (17 x 11 in unless it says)."""
    k = 72 / 96
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]  # fmt: skip
    kids = []
    for page in pages:
        stream = _page_stream(page)
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content = len(objs)
        pw, ph = getattr(page, "size", (W, H))
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw * k:.2f} {ph * k:.2f}] /Contents {content} 0 R "
            "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>".encode()
        )
        kids.append(len(objs))
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{n} 0 R' for n in kids)}] /Count {len(kids)} >>".encode()
    out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def station(d: float) -> str:
    """Engineering station: 1230 -> "12+30", 1234.5 -> "12+34.50"."""
    whole, rest = divmod(float(d), 100.0)
    if abs(rest - round(rest)) < 1e-6:
        return f"{int(whole)}+{int(round(rest)):02d}"
    return f"{int(whole)}+{rest:05.2f}"
