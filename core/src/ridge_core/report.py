"""Terrain analysis report as vector pages (SVG), written by Ridge Core so both apps produce the
same report; QGIS also binds the pages into one PDF (Qt's own PDF writer).

Pages (tabloid, landscape):
1. Summary: net cut and fill per elevation band as a chart, the table (sections and the grid
   check side by side), and a key plan (area, baseline, numbered sections, contours of the
   ending terrain solid and of the reference terrain dotted, cut and fill shaded by depth).
2. Sections, tiled along the baseline: reference terrain dashed, refreshed terrain solid, cut
   blue and fill brown, elevation bands drawn and labeled.
3. Bands: one plan per elevation band showing where its cut and fill are, shaded by how much
   of the band's height was cut or filled there, over both sets of contours. A spot shows on
   every band its cut or fill passes through (the cut is a column from the old ground to the
   new), so the plans overlap; the volumes don't (RDG question 261120).

Sections are numbered 1 to n along the baseline (RDG request 261120); the engineering station
(distance along the baseline, "0+20" = 20 ft) is kept beside the number, the way Civil 3D
names sections, so a section can be staked out or matched to a drawing.
"""

from __future__ import annotations

import datetime
from pathlib import Path

import numpy as np
import shapely

from .cutfill_colours import CUT_DEEP, CUT_RAMP, FILL_DEEP, FILL_RAMP, hex_of  # noqa: F401 (the ramps: used here)
from .svgpage import (  # noqa: F401 (0.105.9: the page writer, its own module; its names kept here as they were)
    _NAMED,
    CUT_LIGHT,
    FAINT,
    FILL_LIGHT,
    FONT,
    GREY,
    INK,
    MARGIN,
    SHADES,
    H,
    SvgPage,
    W,
    _page_stream,
    _path_ops,
    _pdf_text,
    _rgb,
    pdf_of,
    shade,
    station,
    text_width,
)

# blue cut, brown fill (0.22, Fen 261203: colour-blind safe; they were red and green)
CUT, FILL = hex_of(CUT_DEEP), hex_of(FILL_DEEP)
CONTOUR, CONTOUR_INDEX = "#9a8f80", "#6b6156"
# 0.61.0 (Fen 261214: "in the Cut/Fill By Elevation PDF export, there line weights for the proposed contours are too
# light to be seen clearly against the backdrop"): the ending (proposed) terrain's contours dark and this much heavier
# than the reference's dotted ones
PROPOSED, PROPOSED_WEIGHT = "#3b3229", 2.5
INDEX_EVERY = 5  # every fifth contour is drawn heavier and labelled
DEPTH_FULL = 3.0  # key plan: full colour at this depth of cut or fill, as the apps' cut and fill display
# CUT_RAMP, FILL_RAMP: pale to full, as the apps show them (cutfill_colours)


BAND_NOTE = (
    "Each plan shows the earth cut (blue) or filled (brown) between its two elevations. A cut or fill deeper than "
    "{h} passes through several bands, so the same spot appears on each of them; darker means more of that "
    "band's height. The volumes are not counted twice: each band holds only its own slice."
)


class PlanView:
    """Maps local plan coordinates into a box on a page (north up, equal scale): as large as
    the box allows, centered in it, or (corner=True) against its top left corner. pad leaves
    room, in page pixels, for labels round the plan."""

    def __init__(self, bounds, x, y, w, h, corner=False, pad=0.0, room=0.0):
        """room (0.25, Fen 261204): the share of the box left free round the plan on each side, the
        plan centered in it; the box is then the plan's whole frame, and what lies round the area
        (the terrain's contours, the context) is drawn out to its edge (extent, clip)."""
        minx, miny, maxx, maxy = bounds
        self.frame = (x, y, w, h)
        x, y, w, h = x + pad, y + pad, max(w - 2 * pad, 1.0), max(h - 2 * pad, 1.0)
        inner_w, inner_h = w * (1 - 2 * room), h * (1 - 2 * room)
        self.s = min(inner_w / max(maxx - minx, 1e-9), inner_h / max(maxy - miny, 1e-9))
        spare_x = 0.0 if corner and not room else (w - (maxx - minx) * self.s) / 2
        spare_y = 0.0 if corner and not room else (h - (maxy - miny) * self.s) / 2
        self.ox = x + spare_x - minx * self.s
        self.oy = y + spare_y + maxy * self.s
        self.box = (x - pad, y - pad, (maxx - minx) * self.s + 2 * pad, (maxy - miny) * self.s + 2 * pad)
        if room:
            self.box = self.frame
        fx, fy, fw, fh = self.frame
        # the frame in plan coordinates: (minx, miny, maxx, maxy)
        self.extent = ((fx - self.ox) / self.s, (self.oy - fy - fh) / self.s,
                       (fx + fw - self.ox) / self.s, (self.oy - fy) / self.s)  # fmt: skip

    def clip(self, geom):
        """geom cut to the frame."""
        return shapely.clip_by_rect(geom, *self.extent)

    def pt(self, x, y):
        return self.ox + x * self.s, self.oy - y * self.s

    def path_of(self, geom) -> str:
        out = []
        for poly in shapely.get_parts(geom):
            if poly.geom_type != "Polygon":
                continue
            for ring in [poly.exterior, *poly.interiors]:
                pts = [self.pt(x, y) for x, y in np.asarray(ring.coords)[:, :2]]
                out.append("M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in pts) + " Z")
        return " ".join(out)

    def line_pts(self, geom):
        lines = [g for g in shapely.get_parts(geom) if g.geom_type in ("LineString", "LinearRing")]
        return [[self.pt(x, y) for x, y in np.asarray(g.coords)[:, :2]] for g in lines]


# ---------------------------------------------------------------------- what lies round an area
# 0.25, Fen 261204: "I'd like these PDFs to also overlay over each map the current context items that
# are visible" ... "if the original contours and underlay could extend past the Box to go to the edge
# of the bounding area that plan is shown in". Each plan now has a frame; inside it, beyond the
# analysis's area, the terrain it is measured against is contoured in grey and the context that shows
# now (GIS layers and linked drawings, with their layers on and off) is drawn under everything else.
ROOM = 0.14  # the share of a plan's frame left round its area, each side
CONTEXT_INK, OUTER_CONTOUR, FRAME_INK = "#7f8790", "#b4b4b4", "#c8c8c8"


def context_lines(project, sid, hidden=frozenset()) -> list:
    """[(lines, width in page pixels)] of the context that shows now, in local plan coordinates:
    each GIS context layer and each linked drawing's shown layers, unless its eye is off
    (hidden: the session's "context:<layer>" and "cad:<GlobalId>")."""
    from . import cad, states
    from .pset_cache import cached_pset

    out = []
    by_layer = {}
    for el in project.model.by_type("IfcAnnotation"):
        src = cached_pset(el, "Ridge_Source")
        if not src or src.get("Layer") is None or f"context:{src['Layer']}" in hidden:
            continue
        if not states.visible(project, el, sid):
            continue
        rep = next((r for r in states.representations(el) if r.RepresentationIdentifier == "FootPrint"), None)
        if rep is None or rep.RepresentationType == "Point":
            continue
        for curve in rep.Items[0].Elements:
            c = np.array(curve.Points.CoordList, float)[:, :2]
            if len(c) < 2:
                continue
            idx = curve.Segments[0].wrappedValue if curve.Segments else None
            if idx and idx[0] == idx[-1]:
                c = np.vstack([c, c[:1]])
            by_layer.setdefault(src["Layer"], []).append(c)
    for lines in by_layer.values():
        out.append((shapely.multilinestrings([shapely.linestrings(c) for c in lines]), 0.6))
    for link in cad.links(project):
        if f"cad:{link.GlobalId}" in hidden:
            continue
        for piece in cad.pieces(project, link):
            info = cad.piece_info(piece)
            if info["Kind"] != cad.LINES or not cad.shown(link, piece):
                continue
            lines = []
            for pts, closed in cad.piece_lines(project, piece):
                pts = np.asarray(pts, float)[:, :2]
                if len(pts) < 2:
                    continue
                lines.append(np.vstack([pts, pts[:1]]) if closed else pts)
            if lines:
                width = min(max(info["WidthMm"] * 1.6, 0.3), 1.0)
                out.append((shapely.multilinestrings([shapely.linestrings(c) for c in lines]), width))
    return out


class Surroundings:
    """What lies round an analysis's area, for its plans (see above). sample: z(xy) of the terrain
    the plans' gray contours are of (local heights; the state's finished ground by default);
    surfaces: an analysis's SurfacePair, so that terrain is the one it is compared against."""

    MOST = 180  # cells along a frame's longer side

    def __init__(self, project, sid, hidden=frozenset(), sample=None, surfaces=None):
        self.project, self.sid = project, sid
        self.hidden = frozenset(hidden)
        self._sample, self.surfaces = sample, surfaces
        self._lines, self._outer = None, {}

    def lines(self) -> list:
        if self._lines is None:
            self._lines = context_lines(self.project, self.sid, self.hidden)
        return self._lines

    def draw_context(self, pg, v) -> int:
        """The context inside the plan's frame, thin and gray. Returns how many lines were drawn."""
        n = 0
        for geom, width in self.lines():
            for pts in v.line_pts(v.clip(geom)):
                if len(pts) > 1:
                    pg.polyline(pts, stroke=CONTEXT_INK, width=width)
                    n += 1
        return n

    def outer_contours(self, extent, area, interval: float) -> dict:
        """{level: lines} of the terrain inside extent (minx, miny, maxx, maxy) but outside area."""
        key = (tuple(round(float(e), 2) for e in extent), round(float(interval), 6))
        if key in self._outer:
            return self._outer[key]
        from .analysis import GroundGrid
        from .sampling import GradeSampler

        minx, miny, maxx, maxy = extent
        step = max(maxx - minx, maxy - miny) / self.MOST
        x, y = np.arange(minx, maxx + step, step), np.arange(miny, maxy + step, step)
        X, Y = np.meshgrid(x, y)
        xy = np.column_stack([X.ravel(), Y.ravel()])
        sample = self._sample or GradeSampler(self.project, self.sid).sample
        z = np.asarray(sample(xy), float).reshape(X.shape) + float(self.project.origin[2])
        if self.surfaces is not None:  # (the terrain it is compared against: the ending one less the change)
            sf, sr = self.surfaces.at(xy)
            z = z - np.where(np.isfinite(sf) & np.isfinite(sr), sf - sr, 0.0).reshape(X.shape)
        outside = shapely.box(*extent).difference(area)
        self._outer[key] = GroundGrid(x, y, z).contours(interval, outside)
        return self._outer[key]

    def draw(self, pg, v, area, interval: float, width=0.4, frame=True) -> None:
        """A plan's surroundings: its frame, the context, the terrain's contours round the area
        (every INDEX_EVERY-th heavier). Drawn first: the area's own drawing goes over it."""
        self.draw_context(pg, v)
        try:
            levels = self.outer_contours(v.extent, area, interval)
        except Exception as e:  # never silently, never stopping the report: the plan without them
            from . import log

            log.caught(e, "the contours round the plan")
            levels = {}
        for level, lines in sorted(levels.items()):
            index = abs(level / interval / INDEX_EVERY - round(level / interval / INDEX_EVERY)) < 1e-6
            for pts in v.line_pts(v.clip(lines)):
                if len(pts) > 1:
                    pg.polyline(pts, stroke=OUTER_CONTOUR, width=width * (2.0 if index else 1.0))
        if frame:
            pg.rect(*v.frame, stroke=FRAME_INK, width=0.6)


class AnalysisReport:
    """Pages for one analysis result."""

    def __init__(self, result, project, unit_label="ft", around=None):
        self.r = result
        self.p = project
        self.around = around  # a Surroundings (0.25): the context and the terrain round the area
        self.conv, self.vol = result.convert(project)
        self.unit = unit_label
        self.name = result.definition.name
        self.when = datetime.date.today().isoformat()
        self._contours = None

    # ------------------------------------------------------------------ sections and contours

    def numbered(self):
        """[(number, section)]: sections numbered 1 to n along the baseline, the same number on
        the key plan and on the section pages."""
        return list(enumerate(self.r.section_list, 1))

    def section_name(self, number, sec) -> str:
        return f"Section {number}  ·  Sta {station(sec.station)}"

    def contour_interval(self) -> float:
        return float(self.r.bands.high[0] - self.r.bands.low[0])

    def contours(self, reference=False) -> dict:
        """{elevation: lines} inside the area, every band height: of the ending terrain, or
        (reference=True) of the terrain it is compared against, only where the two differ."""
        if self._contours is None:
            g, area = getattr(self.r, "ground", None), self.r.definition.area
            step = self.contour_interval()
            ending = g.contours(step, area) if g is not None else {}
            before = {}
            if g is not None and g.zr is not None:
                xy, jj, ii = self.r.surfaces.cell_centres()
                d = self.r.surfaces.zf[jj, ii] - self.r.surfaces.zr[jj, ii]
                cell = max(abs(self.r.surfaces.dx), abs(self.r.surfaces.dy))
                graded = self._cells(xy[np.abs(d) > 1e-9]).buffer(float(g.x[1] - g.x[0]) + cell)
                for level, lines in g.contours(step, area, reference=True).items():
                    lines = shapely.intersection(lines, graded)  # elsewhere it lies under the solid line
                    if not shapely.is_empty(lines):
                        before[level] = lines
            self._contours = (ending, before)
        return self._contours[1 if reference else 0]

    def _draw_contours(self, pg, v, labels=True, width=0.5):
        """Reference terrain dotted, then the ending terrain solid on top; every fifth heavier."""
        step = self.contour_interval()
        for reference in (True, False):
            for level, lines in sorted(self.contours(reference).items()):
                index = abs(level / step / INDEX_EVERY - round(level / step / INDEX_EVERY)) < 1e-6
                parts = [p for p in v.line_pts(lines) if len(p) > 1]
                for pts in parts:
                    pg.polyline(
                        pts,
                        stroke=(CONTOUR_INDEX if index else CONTOUR) if reference else PROPOSED,
                        width=width * (2.0 if index else 1.0) * (1.0 if reference else PROPOSED_WEIGHT),
                        dash="1.5,2.5" if reference else None,
                    )
                if labels and index and parts and not reference:
                    longest = max(parts, key=len)
                    x, y = longest[len(longest) // 2]
                    pg.text(x, y - 2, f"{level:g}", size=8, fill=CONTOUR_INDEX, anchor="middle", halo=True)

    def _shaded(self, pg, v, xy, amount, ramp):
        """Cells drawn in SHADES steps from pale to full color by amount (0..1)."""
        if not len(xy):
            return
        k = np.minimum((np.clip(amount, 0.0, 1.0) * SHADES).astype(int), SHADES - 1)
        for step in range(SHADES):
            g = self._cells(xy[k == step])
            if not g.is_empty:
                pg.path(v.path_of(g), fill=shade(ramp, step))

    def _legend(self, pg, x, y, low, high):
        """Two rows of swatches, pale to full: cut, then fill, with what pale and full stand for."""
        for row, (name, ramp) in enumerate((("cut", CUT_RAMP), ("fill", FILL_RAMP))):
            yy = y + row * 13
            pg.text(x, yy + 8, name, size=9, fill=GREY)
            for k in range(SHADES):
                pg.rect(x + 24 + k * 16, yy, 16, 9, fill=shade(ramp, k))
        pg.text(x + 24 + SHADES * 16, y + 35, f"pale: {low} · dark: {high}", size=8, fill=GREY, anchor="end")

    def _subtitle(self, extra=""):
        return (
            f"{self.p.ifc_project.Name} · this phase's refreshed terrain against {self.r.surfaces.reference} · "
            f"bands of {self.r.bands.high[0] - self.r.bands.low[0]:g} {self.unit} · "
            f"sections every {self.r.definition.params['interval']:g} {self.unit} · {self.when}" + extra
        )

    # ------------------------------------------------------------------ cut/fill outlines

    def _cells(self, xy):
        """Cell squares around cell centers, merged into outlines (vector, compact)."""
        if not len(xy):
            return shapely.GeometryCollection()
        hx, hy = abs(self.r.surfaces.dx) / 2, abs(self.r.surfaces.dy) / 2
        boxes = shapely.box(xy[:, 0] - hx, xy[:, 1] - hy, xy[:, 0] + hx, xy[:, 1] + hy)
        return shapely.union_all(boxes, grid_size=min(hx, hy) / 50)

    # ------------------------------------------------------------------ page 1

    def summary_page(self) -> str:
        pg = SvgPage(f"{self.name}: cut and fill per elevation band", self._subtitle())
        rows_s = self.r.sections.rows(self.conv)
        rows_g = self.r.grid.rows(self.conv)
        n = len(rows_s)
        # chart: one row per band, highest at the top; cut to the left, fill to the right
        cx, cy, cw, ch = MARGIN, 110, 620, H - 110 - MARGIN - 40
        big = max([max(r["cut"], r["fill"]) for r in rows_s] + [1e-9])
        row_h = min(ch / max(n, 1), 28)
        mid = cx + 90 + (cw - 90) / 2
        half = (cw - 90) / 2 - 10
        pg.text(cx, cy - 12, f"Sections (average end area), {self.vol} per band", size=12, weight="bold")
        pg.line(mid, cy, mid, cy + row_h * n, stroke=GREY)
        for k, r in enumerate(reversed(rows_s)):
            y = cy + k * row_h
            pg.text(cx + 80, y + row_h * 0.7, r["band"], anchor="end", size=10)
            if r["cut"]:
                pg.rect(mid - half * r["cut"] / big, y + 3, half * r["cut"] / big, row_h - 6, fill=CUT)
            if r["fill"]:
                pg.rect(mid, y + 3, half * r["fill"] / big, row_h - 6, fill=FILL)
            nx = mid + half * r["net"] / big
            pg.line(nx, y + 1, nx, y + row_h - 1, stroke=INK, width=2)
        yb = cy + row_h * n + 18
        pg.text(mid - half, yb, f"cut {big:,.0f}", fill=CUT, size=10)
        pg.text(mid + half, yb, f"fill {big:,.0f}", fill=FILL, size=10, anchor="end")
        pg.text(mid, yb + 16, "black tick: net (fill − cut)", fill=GREY, size=10, anchor="middle")
        # table
        tx, ty = cx + cw + 40, 110
        cols = [
            ("Band", 90),
            ("Cut", 80),
            ("Fill", 80),
            ("Net", 80),
            ("Grid cut", 85),
            ("Grid fill", 85),
            ("Grid net", 85),
        ]
        pg.text(tx, ty - 12, f"Volumes ({self.vol}); grid = exact check at DEM resolution", size=12, weight="bold")
        x = tx
        for title, wdt in cols:
            pg.text(x + wdt - 6, ty + 14, title, anchor="end", weight="bold", size=10)
            x += wdt
        th = min(16, (H - ty - 160) / max(n + 2, 1))
        y = ty + 22
        pg.line(tx, y, x, y, stroke=GREY)
        for rs, rg in zip(reversed(rows_s), reversed(rows_g)):
            y += th
            vals = [rs["band"], rs["cut"], rs["fill"], rs["net"], rg["cut"], rg["fill"], rg["net"]]
            xx = tx
            for (title, wdt), v in zip(cols, vals):
                txt = (
                    v
                    if isinstance(v, str)
                    else (f"{v:+,.1f}" if title.endswith("Net") or title == "Net" else f"{v:,.1f}")
                )
                colour = CUT if (not isinstance(v, str) and title.endswith("et") and v < -1e-9) else INK
                pg.text(xx + wdt - 6, y, txt, anchor="end", size=min(10, th - 2), fill=colour)
                xx += wdt
        y += 6
        pg.line(tx, y, x, y, stroke=GREY)
        tc, tf, tn = (self.conv(v) for v in self.r.sections.totals())
        gc, gf, gn = (self.conv(v) for v in self.r.grid.totals())
        y += th
        xx = tx
        for (title, wdt), v in zip(cols, ["Total", tc, tf, tn, gc, gf, gn]):
            txt = v if isinstance(v, str) else (f"{v:+,.1f}" if "et" in title else f"{v:,.1f}")
            pg.text(xx + wdt - 6, y, txt, anchor="end", size=10, weight="bold")
            xx += wdt
        # key plan: under the table, left aligned with it, as large as the rest of the page allows
        self._key_plan(pg, tx, y + 34, W - MARGIN - tx, H - MARGIN - (y + 34))
        return pg.svg()

    def _key_plan(self, pg, x, y, w, h):
        if h < 120:
            return
        area = self.r.definition.area
        step = self.contour_interval()
        pg.text(x, y + 10, "Key plan", size=12, weight="bold")
        pg.text(
            x + 62, y + 10,
            f"sections numbered along the baseline (blue) · contours every {step:g} {self.unit}: ending terrain "
            f"solid, {self.r.surfaces.reference} dotted · cut and fill shaded by depth",
            size=10, fill=GREY,
        )  # fmt: skip
        self._legend(pg, x + w - 24 - SHADES * 16, y + 22, "shallow", f"{DEPTH_FULL:g} {self.unit} or more")
        if self.around is not None:  # (its frame the whole space under the title: Fen 261204)
            v = PlanView(area.bounds, x, y + 40, w, h - 40, room=ROOM)
            self.around.draw(pg, v, area, step)
        else:
            v = PlanView(area.bounds, x, y + 18, w, h - 18, corner=True, pad=16)
        xy, jj, ii = self.r.surfaces.cell_centres()
        d = self.r.surfaces.zf[jj, ii] - self.r.surfaces.zr[jj, ii]
        for sel, ramp in ((d < -1e-9, CUT_RAMP), (d > 1e-9, FILL_RAMP)):
            self._shaded(pg, v, xy[sel], np.abs(d[sel]) / DEPTH_FULL, ramp)
        self._draw_contours(pg, v)
        pg.path(v.path_of(area), stroke=INK, width=1.2)
        numbered = [(n, s) for n, s in self.numbered() if not s.line.is_empty]
        gap = self.r.definition.params["interval"] * v.s  # page pixels between neighbouring sections
        every = max(1, int(np.ceil(13.0 / max(gap, 1e-9))))  # thin the labels so they never overlap
        for n, sec in numbered:
            parts = v.line_pts(sec.line)
            for pts in parts:
                pg.polyline(pts, stroke=GREY, width=0.5)
            if (n - 1) % every and n != numbered[-1][0]:
                continue
            (x0, y0), (x1, y1) = parts[0][0], parts[0][1]
            length = max(np.hypot(x0 - x1, y0 - y1), 1e-9)
            lx, ly = x0 + (x0 - x1) / length * 9, y0 + (y0 - y1) / length * 9  # just beyond the line's end
            pg.text(lx, ly + 3, str(n), size=8.5, anchor="middle", weight="bold", halo=True)
        for pts in v.line_pts(self.r.baseline):
            pg.polyline(pts, stroke="#1060c0", width=1.6)
        self.key_plan_box = v.box

    # ------------------------------------------------------------------ sections

    def section_pages(self, per_page=8) -> list[str]:
        named = [(n, s) for n, s in self.numbered() if len(s.offsets)]
        secs = [s for _n, s in named]
        if not secs:
            return []
        total = len(self.r.section_list)
        zs = np.concatenate([np.concatenate([s.zf[np.isfinite(s.zf)], s.zr[np.isfinite(s.zr)]]) for s in secs])
        if not len(zs):
            return []
        e = self.r.bands.edges
        zlo, zhi = min(zs.min(), e[0]), max(zs.max(), e[-1])
        olo = min(s.offsets.min() for s in secs)
        ohi = max(s.offsets.max() for s in secs)
        pages = []
        cols, rows = 2, (per_page + 1) // 2
        pw = (W - 2 * MARGIN - 30) / cols
        ph = (H - 110 - MARGIN) / rows
        hs = (pw - 70) / max(ohi - olo, 1e-9)
        vs = (ph - 46) / max(zhi - zlo, 1e-9)
        exag = vs / hs
        for start in range(0, len(secs), per_page):
            chunk = named[start : start + per_page]
            pg = SvgPage(
                f"{self.name}: sections {chunk[0][0]}–{chunk[-1][0]} of {total}",
                self._subtitle(f" · vertical exaggeration {exag:.1f}×"),
            )
            for k, (number, sec) in enumerate(chunk):
                x0 = MARGIN + (k % cols) * (pw + 30)
                y0 = 100 + (k // cols) * ph
                self._section(pg, sec, x0, y0, pw, ph, olo, zlo, hs, vs, self.section_name(number, sec))
            pages.append(pg.svg())
        return pages

    def _section(self, pg, sec, x0, y0, pw, ph, olo, zlo, hs, vs, name=None):
        def X(o):
            return x0 + 60 + (o - olo) * hs

        def Y(z):
            return y0 + ph - 30 - (z - zlo) * vs

        head = name or f"Sta {station(sec.station)}"
        pg.text(x0, y0 + 14, head, size=12, weight="bold")
        conv = self.conv
        cut = sum(float(v) for v in sec.cut_area) if sec.cut_area is not None else 0.0
        fill = sum(float(v) for v in sec.fill_area) if sec.fill_area is not None else 0.0
        pg.text(
            x0 + text_width(head, 12, bold=True) + 10, y0 + 14,  # just after its heading (Fen 261202)
            f"cut {cut:,.1f} {self.unit}²  fill {fill:,.1f} {self.unit}²",
            size=10, fill=GREY,
        )  # fmt: skip
        for z in self.r.bands.edges:
            pg.line(x0 + 60, Y(z), x0 + pw - 10, Y(z), stroke=FAINT, width=0.6)
            pg.text(x0 + 55, Y(z) + 3, f"{z:g}", size=8, anchor="end", fill=GREY)
        o, zf, zr = sec.offsets, sec.zf, sec.zr
        order = np.argsort(o)
        o, zf, zr = o[order], zf[order], zr[order]
        ok = np.isfinite(zf) & np.isfinite(zr)
        step = np.median(np.diff(o)) if len(o) > 1 else 1.0
        # cut and fill as vertical strips between the surfaces (one per sample)
        for oi, a, b in zip(o[ok], zf[ok], zr[ok]):
            if abs(a - b) < 1e-9:
                continue
            colour = FILL_LIGHT if a > b else CUT_LIGHT
            pg.rect(X(oi - step / 2), Y(max(a, b)), step * hs + 0.3, abs(a - b) * vs, fill=colour)
        for z, dash, colour in ((zr, "4,3", GREY), (zf, None, INK)):
            run = []
            for oi, zi in zip(o, z):
                if np.isfinite(zi):
                    run.append((X(oi), Y(zi)))
                elif run:
                    pg.polyline(run, stroke=colour, width=1.1, dash=dash)
                    run = []
            pg.polyline(run, stroke=colour, width=1.1, dash=dash)
        _ = conv

    # ------------------------------------------------------------------ band plans

    def band_pages(self, per_page=12) -> list[str]:
        gm = self.r.grid_method
        rows = self.r.grid.rows(self.conv)
        bands = [k for k, r in enumerate(rows) if r["cut"] or r["fill"]]
        if not bands:
            return []
        area = self.r.definition.area
        pages = []
        for start in range(0, len(bands), per_page):
            chunk = bands[start : start + per_page]
            # as few columns as the page's plans need, so each plan is as large as it can be
            cols = 2 if len(chunk) <= 4 else 3 if len(chunk) <= 6 else 4
            nrows = -(-len(chunk) // cols)
            pw = (W - 2 * MARGIN - 20 * (cols - 1)) / cols
            ph = (H - 122 - MARGIN) / max(nrows, 2 if cols > 2 else 1)
            height = self.contour_interval()
            pg = SvgPage(
                f"{self.name}: where each band's cut and fill are",
                self._subtitle(
                    f" · contours every {height:g} {self.unit}: ending terrain solid, "
                    f"{self.r.surfaces.reference} dotted"
                ),
            )
            pg.text(MARGIN, MARGIN + 42, BAND_NOTE.format(h=f"{height:g} {self.unit}"), size=11)
            self._legend(pg, W - MARGIN - 24 - SHADES * 16, MARGIN - 14, "a sliver of the band", "its whole height")
            for n, k in enumerate(chunk):
                x0 = MARGIN + (n % cols) * (pw + 20)
                y0 = 112 + (n // cols) * ph
                r = rows[k]
                pg.text(x0, y0 + 12, f"{r['band']}", size=12, weight="bold")
                pg.text(
                    x0 + text_width(str(r["band"]), 12, bold=True) + 10, y0 + 12,  # just after it (Fen 261202)
                    f"cut {r['cut']:,.1f}  fill {r['fill']:,.1f}  net {r['net']:+,.1f} {self.vol}",
                    size=9, fill=GREY,
                )  # fmt: skip
                if self.around is not None:
                    v = PlanView(area.bounds, x0, y0 + 20, pw, ph - 30, room=ROOM)
                    self.around.draw(pg, v, area, height, width=0.3)
                else:
                    v = PlanView(area.bounds, x0, y0 + 20, pw, ph - 30, corner=True)
                c, f, tc, tf = gm.band_cells(k)
                self._shaded(pg, v, c, tc / height, CUT_RAMP)  # by the share of the band's height
                self._shaded(pg, v, f, tf / height, FILL_RAMP)
                self._draw_contours(pg, v, labels=False, width=0.35)
                pg.path(v.path_of(area), stroke=INK, width=0.8)
            pages.append(pg.svg())
        return pages

    # ------------------------------------------------------------------ files

    def pages(self) -> list[str]:
        return [self.summary_page(), *self.section_pages(), *self.band_pages()]

    def write_svgs(self, folder) -> list[Path]:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stem = "".join(c if c.isalnum() or c in "-_ " else "_" for c in self.name).strip() or "analysis"
        out = []
        for i, svg in enumerate(self.pages(), 1):
            path = folder / f"{stem} {i:02d}.svg"
            path.write_text(svg, encoding="utf-8")
            out.append(path)
        return out

    def write_csv(self, path) -> Path:
        path = Path(path)
        lines = [f"band,cut_{self.vol},fill_{self.vol},net_{self.vol},grid_cut,grid_fill,grid_net"]
        for rs, rg in zip(self.r.sections.rows(self.conv), self.r.grid.rows(self.conv)):
            lines.append(
                f"{rs['band']},{rs['cut']:.3f},{rs['fill']:.3f},{rs['net']:.3f},"
                f"{rg['cut']:.3f},{rg['fill']:.3f},{rg['net']:.3f}"
            )
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path
