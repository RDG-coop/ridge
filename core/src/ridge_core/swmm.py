"""SWMM: the ponds' storm over time (0.95.0, Fen 261218: "Re water, would integrating HEC or those other models be
something we could do?"; "Also SWMM now"). EPA's Storm Water Management Model (public domain) through pyswmm (BSD).

Ridge writes a SWMM model (`inp`) from what `water.work_out` found, runs it (`run`, when pyswmm is there) and reads
back each pond's highest water, its outlet's and its bank's peak flow, and whether it overflowed. The model is kept in
the project's cache folder, so it can be opened in EPA SWMM itself.

What Ridge puts in it, and how (said in the model's own title and in the result's notes):

* **A subcatchment per pond**: its catchment (the cells draining into it), its area, how much of it is paved (the
  hardscape), its mean slope, a width of its area over its flow length (taken as the square root of its area: SWMM's
  manual's rule of thumb when the flow length isn't drawn) and the curve number of its unpaved ground (its soils'
  hydrologic groups, as the Wetness Index has them). Infiltration by the curve number method; Manning's n 0.015
  paved, 0.15 unpaved; depression storage 0.05 in paved, 0.15 in unpaved.
* **A storage node per pond**: its stage-storage table (area at each depth, from `water`), its bottom at its lowest
  ground, its full depth at its spill point.
* **Its outlet**: an orifice (a circular pipe of its size in inches, at its invert, discharge coefficient 0.65) or a
  weir (transverse, its size the crest length in feet, at its invert, coefficient 3.33); and **its bank**: a weir at
  the spill elevation, `BANK_FT` long, where it overflows. Both lead to the pond below when the water flows into one,
  else to an outfall.
* **The design storm**: the Wetness Index's depth, spread over 24 hours by NRCS's Type II or Type III distribution
  (TR-55's tables), in 6-minute steps.

US units (CFS, feet, acres, inches) whatever the project's; heights are true elevations."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

STEP_MIN = 6
BANK_FT = 10.0
DISTRIBUTIONS = {  # NRCS 24-hour rainfall distributions (TR-55): (hour, share of the day's rain fallen by then)
    "II": ((0, 0.0), (2, 0.022), (4, 0.048), (6, 0.080), (8, 0.120), (9, 0.147), (10, 0.181), (11, 0.235),
           (11.5, 0.283), (11.75, 0.357), (12, 0.663), (12.5, 0.735), (13, 0.772), (14, 0.820), (16, 0.880),
           (18, 0.922), (20, 0.952), (22, 0.976), (24, 1.0)),
    "III": ((0, 0.0), (2, 0.020), (4, 0.043), (6, 0.072), (8, 0.115), (9, 0.148), (10, 0.189), (11, 0.250),
            (11.5, 0.298), (11.75, 0.339), (12, 0.500), (12.5, 0.702), (13, 0.751), (14, 0.811), (16, 0.886),
            (18, 0.928), (20, 0.958), (22, 0.982), (24, 1.0)),
}  # fmt: skip
DISTRIBUTION_CHOICES = (("III", "NRCS Type III (the Northeast, the coasts)"), ("II", "NRCS Type II (most of the US)"))
DEFAULT_DISTRIBUTION = "III"


class SwmmMissing(RuntimeError):
    """pyswmm isn't installed in this app's Python."""


def available() -> bool:
    try:
        import pyswmm  # noqa: F401

        return True
    except Exception:  # noqa: BLE001 (any failure to load it: not there)
        return False


def hyetograph(p_in: float, kind: str = DEFAULT_DISTRIBUTION) -> list:
    """[(hours, inches in that step)] of the 24-hour storm, every STEP_MIN minutes."""
    t, s = np.array(DISTRIBUTIONS[kind]).T
    steps = np.arange(0, 24 * 60 + STEP_MIN, STEP_MIN) / 60.0
    cum = np.interp(steps, t, s) * float(p_in)
    return [(float(h), float(v)) for h, v in zip(steps[1:], np.diff(cum))]


def _name(text: str, used: set) -> str:
    base = "".join(ch if ch.isalnum() else "_" for ch in str(text))[:20] or "N"
    n, k = base, 2
    while n in used:
        n, k = f"{base}_{k}", k + 1
    used.add(n)
    return n


@dataclass
class Pond:
    """What SWMM is told of a pond (US units: feet, acres, inches)."""

    id: str
    name: str
    bottom_ft: float  # true elevation
    full_depth_ft: float  # to its spill point
    curve: list  # [(depth ft, area sq ft)]
    area_ac: float
    imperv_pct: float
    slope_pct: float
    cn: float
    outlet: str  # none, orifice, weir
    invert_ft: float | None
    size: float  # orifice: diameter (in); weir: crest length (ft)
    to: str = ""  # the pond its water flows into ("" an outfall)


def ponds_of(project, sid, water_result) -> list:
    """The ponds of a water.work_out result, as SWMM is told of them."""
    from . import water as w
    from . import wetness

    ft = w._ft(project)
    oz = project.origin[2]
    kept = {p["id"]: p for p in w.ponds(project, sid)}
    into = {}
    for f in water_result.flows:
        if f.ends.startswith("into ") and f.source:
            target = next((q.id for q in water_result.ponds if f.ends == f"into {q.name}"), "")
            into[f.source] = target
    out = []
    for r in water_result.ponds:
        if not np.isfinite(r.spill) or not r.table:
            continue
        p = kept[r.id]
        bottom = r.bottom
        curve = [(0.0, 0.0)] + [((lv - bottom) / ft, a / ft**2) for lv, a, _v in r.table]
        area_ac = r.catchment / ft**2 / 43560.0
        imperv, cn, slope = 0.0, 74.0, 2.0
        if r.catchment > 0 and getattr(r, "cells_xy", None) is not None and len(r.cells_xy):
            gr = wetness.grids(project, sid, r.cells_xy)
            paved = gr["code"] == 0
            imperv = 100.0 * float(paved.mean())
            cn = float(np.mean(gr["cn"][~paved])) if (~paved).any() else 98.0
            slope = float(getattr(r, "slope_pct", 2.0))
        out.append(Pond(r.id, r.name, bottom / ft + oz / ft, (r.spill - bottom) / ft, curve, area_ac, imperv, slope,
                        cn, p["outlet"], None if p["invert"] is None else p["invert"] / ft, p["size"],
                        into.get(r.id, "")))  # fmt: skip
    return out


def inp(ponds: list, p_in: float, kind: str = DEFAULT_DISTRIBUTION, title: str = "Ridge") -> str:
    """The SWMM model's text."""
    used: set = set()
    names = {p.id: _name(p.name, used) for p in ponds}
    sub = {p.id: _name("C_" + p.name, used) for p in ponds}
    out_node = _name("Outfall", used)
    lines = ["[TITLE]", f"{title}: written by Ridge (see ridge_core.swmm for how)", "",
             "[OPTIONS]", "FLOW_UNITS CFS", "INFILTRATION CURVE_NUMBER", "FLOW_ROUTING DYNWAVE",
             "START_DATE 01/01/2026", "START_TIME 00:00:00", "END_DATE 01/03/2026", "END_TIME 00:00:00",
             "REPORT_STEP 00:05:00", "WET_STEP 00:01:00", "DRY_STEP 00:05:00", "ROUTING_STEP 0:00:05",
             "ALLOW_PONDING NO", "", "[RAINGAGES]", ";Name Format Interval SCF Source",
             f"Gage INTENSITY 0:{STEP_MIN:02d} 1.0 TIMESERIES Storm", "",
             "[SUBCATCHMENTS]", ";Name Gage Outlet Area %Imperv Width %Slope CurbLen"]  # fmt: skip
    for p in ponds:
        width = math.sqrt(max(p.area_ac, 1e-6) * 43560.0)
        lines.append(f"{sub[p.id]} Gage {names[p.id]} {max(p.area_ac, 1e-4):.4f} {p.imperv_pct:.2f} {width:.2f} "
                     f"{max(p.slope_pct, 0.1):.2f} 0")  # fmt: skip
    lines += ["", "[SUBAREAS]", ";Subcatch N-Imperv N-Perv S-Imperv S-Perv PctZero RouteTo"]
    lines += [f"{sub[p.id]} 0.015 0.15 0.05 0.15 25 OUTLET" for p in ponds]
    lines += ["", "[INFILTRATION]", ";Subcatch CurveNum Conductivity DryTime"]
    lines += [f"{sub[p.id]} {min(max(p.cn, 30.0), 98.0):.1f} 0.5 7" for p in ponds]
    lines += [
        "",
        "[OUTFALLS]",
        ";Name Elev Type",
    ]
    low = min(p.bottom_ft for p in ponds) - 50.0 if ponds else 0.0
    lines += [f"{out_node} {low:.3f} FREE NO", "", "[STORAGE]",
              ";Name Elev MaxDepth InitDepth Shape Curve SurDepth Fevap"]  # fmt: skip
    lines += [f"{names[p.id]} {p.bottom_ft:.3f} {p.full_depth_ft + 2.0:.3f} 0 TABULAR SC_{names[p.id]} 0 0"
              for p in ponds]  # fmt: skip
    lines += ["", "[ORIFICES]", ";Name From To Type Offset Qcoeff Gated"]
    weirs, xsec = [], []
    for p in ponds:
        to = names.get(p.to, out_node)
        if p.outlet == "orifice" and p.invert_ft is not None and p.size > 0:
            n = _name("O_" + p.name, used)
            lines.append(f"{n} {names[p.id]} {to} SIDE {max(p.invert_ft - p.bottom_ft, 0):.3f} 0.65 NO")
            xsec.append(f"{n} CIRCULAR {p.size / 12.0:.4f} 0 0 0")
        elif p.outlet == "weir" and p.invert_ft is not None and p.size > 0:
            n = _name("W_" + p.name, used)
            weirs.append(f"{n} {names[p.id]} {to} TRANSVERSE {max(p.invert_ft - p.bottom_ft, 0):.3f} 3.33 NO")
            xsec.append(f"{n} RECT_OPEN 1.0 {p.size:.3f} 0 0")
        n = _name("Bank_" + p.name, used)
        weirs.append(f"{n} {names[p.id]} {to} TRANSVERSE {p.full_depth_ft:.3f} 2.6 NO")
        xsec.append(f"{n} RECT_OPEN 2.0 {BANK_FT:.2f} 0 0")
    lines += ["", "[WEIRS]", ";Name From To Type CrestHt Qcoeff Gated"] + weirs
    lines += ["", "[XSECTIONS]", ";Link Shape Geom1 Geom2 Geom3 Geom4"] + xsec
    lines += ["", "[CURVES]", ";Name Type X Y"]
    for p in ponds:
        for k, (d, a) in enumerate(p.curve):
            lines.append(f"SC_{names[p.id]} {'Storage' if k == 0 else ''} {d:.3f} {a:.2f}")
    lines += ["", "[TIMESERIES]", ";Name Time Value"]
    step_h = STEP_MIN / 60.0
    lines += [f"Storm {h - step_h:.2f} {v / step_h:.5f}" for h, v in hyetograph(p_in, kind)]
    lines += ["Storm 24.10 0", "", "[REPORT]", "SUBCATCHMENTS ALL", "NODES ALL", "LINKS ALL", ""]
    return "\n".join(lines)


@dataclass
class PondResult:
    id: str
    name: str
    peak_ft: float  # its highest water (true elevation, ft)
    peak_time_h: float
    outlet_cfs: float
    bank_cfs: float
    runoff_cf: float  # the storm's runoff into it (cu ft)
    overflowed: bool


@dataclass
class Result:
    ponds: list
    path: Path
    notes: list = field(default_factory=list)


def run(ponds: list, p_in: float, folder: Path, kind: str = DEFAULT_DISTRIBUTION, title: str = "Ridge") -> Result:
    """Write the model to folder, run it with pyswmm and read back each pond's peak. SwmmMissing when pyswmm isn't
    installed (the model is written all the same: open it in EPA SWMM)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "ridge_ponds.inp"
    path.write_text(inp(ponds, p_in, kind, title), encoding="utf-8")
    if not ponds:
        return Result([], path, ["No pond with a low spot to model"])
    try:
        from pyswmm import Links, Nodes, Simulation, Subcatchments
    except Exception as e:  # noqa: BLE001 (not installed: said, the model kept)
        raise SwmmMissing(f"SWMM (pyswmm) isn't installed here: the model is saved for EPA SWMM at {path}") from e
    used: set = set()
    names = {p.id: _name(p.name, used) for p in ponds}
    sub = {p.id: _name("C_" + p.name, used) for p in ponds}
    peak = {p.id: (-math.inf, 0.0) for p in ponds}
    q_out = {p.id: 0.0 for p in ponds}
    q_bank = {p.id: 0.0 for p in ponds}
    runoff = {p.id: 0.0 for p in ponds}
    with Simulation(str(path)) as sim:
        nodes, links, subs = Nodes(sim), Links(sim), Subcatchments(sim)
        sim.step_advance(60)
        link_of = {}
        for p in ponds:
            for ln in links:
                if ln.inlet_node == names[p.id]:
                    link_of.setdefault(p.id, []).append(ln.linkid)
        start = sim.start_time
        for _ in sim:
            h = (sim.current_time - start).total_seconds() / 3600.0
            for p in ponds:
                d = nodes[names[p.id]].depth
                if d > peak[p.id][0]:
                    peak[p.id] = (d, h)
                for lid in link_of.get(p.id, ()):
                    q = abs(links[lid].flow)
                    if lid.startswith("Bank_"):
                        q_bank[p.id] = max(q_bank[p.id], q)
                    else:
                        q_out[p.id] = max(q_out[p.id], q)
        for p in ponds:
            try:
                runoff[p.id] = float(subs[sub[p.id]].statistics.get("runoff", 0.0))
            except Exception:  # noqa: BLE001 (its runoff total unread: 0, the peaks still read)
                runoff[p.id] = 0.0
    out = [PondResult(p.id, p.name, p.bottom_ft + max(peak[p.id][0], 0.0), peak[p.id][1], q_out[p.id], q_bank[p.id],
                      runoff[p.id], q_bank[p.id] > 1e-4) for p in ponds]  # fmt: skip
    return Result(out, path, [f"NRCS Type {kind} {p_in:g} in storm, 24 hours; flow routed by dynamic wave"])


def said(r: PondResult | None) -> list:
    """A pond's lines from the SWMM run."""
    if r is None:
        return []
    out = [f"SWMM: highest water {r.peak_ft:,.2f} ft, {r.peak_time_h:.1f} h into the storm"]
    if r.outlet_cfs > 1e-4:
        out.append(f"SWMM: its outlet's peak flow {r.outlet_cfs:,.2f} cfs")
    out.append(f"SWMM: it overflows its bank, peak {r.bank_cfs:,.2f} cfs" if r.overflowed
               else "SWMM: it doesn't overflow its bank")  # fmt: skip
    return out
