"""The office's plan symbols for plants, in QGIS (0.105.26, Fen 261222: "Our firm has a styles database, and in the
attached there are a lot of great parametric tree styles. Ideally in QGIS, Id love for the way trees and plants are
made visibile to use these ... these should be able to be scaled so their diameter is set by the correct diameter
of the tree").

The symbols are the office's own: a QGIS style database (a .db, as QGIS's Style Manager saves one) in the office
library's folder, never in Ridge's repository. This module finds it, lists the plant symbols in it (by their tags:
Tree, Shrub, Plant), and says which symbol a species is drawn with: its own choice, else the office's default for
its kind. QGIS does the drawing (`ridge_qgis.styles.style_plants`), each symbol sized in map units to the plant's
crown. With no database found, or for a kind with no default (forbs, grasses), plants are drawn as before.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .pset_cache import cached_pset

TAGS = ("Tree", "Shrub", "Plant")  # the tags that make a symbol one for a plant
DEFAULTS = {"deciduous": "Deciduous-07", "evergreen": "Evergreen-03", "shrub": "Shrub-02"}  # (Fen 261222)
NONE = "none"  # a species' own choice: Ridge's plan symbol, not the office's
PSET, KEY = "Ridge_PlantType", "OfficeSymbol"
_FOUND: dict = {}  # folder -> (the database's path or None, its symbols)


def _read(db: Path) -> list:
    """[(name, tags)] of the marker symbols in a QGIS style database, [] when it is not one."""
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        rows = con.execute(
            "select s.name, group_concat(t.name, ',') from symbol s left join tagmap m on m.symbol_id = s.id "
            "left join tag t on t.id = m.tag_id where s.xml like '%type=\"marker\"%' group by s.id order by s.name"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    return [(str(n), tuple(sorted(set(str(t or "").split(",")) - {""}))) for n, t in rows]


def database(folder) -> Path | None:
    """The style database in the office library's folder (or its Styles folder): the first .db there that holds
    symbols. None when there is none."""
    return _find(folder)[0]


def _find(folder) -> tuple:
    key = str(folder or "")
    if key in _FOUND:
        return _FOUND[key]
    found = (None, [])
    base = Path(key) if key else None
    if base is not None and base.is_file():  # (0.105.30: a file chosen: that one, wherever it is)
        rows = _read(base)
        found = (base, rows) if rows else (None, [])
    elif base is not None and base.is_dir():
        for d in (base, base / "Styles"):
            for db in sorted(d.glob("*.db")) if d.is_dir() else ():
                rows = _read(db)
                if rows:
                    found = (db, rows)
                    break
            if found[0] is not None:
                break
    _FOUND[key] = found
    return found


def forget() -> None:
    _FOUND.clear()


def said(source, chosen: bool) -> str:
    """Where the office's plan symbols come from, in a line of the panel (0.105.30: it showed nothing when no
    database was found, and Fen could not tell where to put one): the file and how many, or where it was looked
    for."""
    db, rows = _find(source)
    if db is not None:
        n = len(names(source))
        return f"Plan symbols: {db.name}, {n} for plants" + ("" if n else " (none tagged Tree, Shrub or Plant)")
    if chosen:
        return "Plan symbols: the file chosen is not a QGIS style database with symbols in it (a .db)"
    if not source:
        return "Plan symbols: none (no office library folder yet, and no file chosen)"
    return ("Plan symbols: no style database (a .db) in the office library's folder or its Styles folder; put one "
            "there, or choose its file")  # fmt: skip


def names(folder) -> list:
    """The names of the office's plant symbols: those tagged Tree, Shrub or Plant, and the defaults."""
    rows = _find(folder)[1]
    return [n for n, tags in rows if set(tags) & set(TAGS) or n in DEFAULTS.values()]


def own(t) -> str:
    """A species' own choice: a symbol's name, NONE, or "" (the office's default for its kind)."""
    return str((cached_pset(t, PSET) or {}).get(KEY) or "") if t is not None else ""


def set_own(project, t, value) -> None:
    project._set_pset(t, PSET, {KEY: str(value or "")})


def kind_of(project, t) -> str:
    """ "deciduous", "evergreen", "shrub", or "" for a kind the office has no default for."""
    from . import plantlife, plants

    if t is None:
        return ""
    kind = plants.plant_type(t)
    if kind == "Shrub":
        return "shrub"
    if kind != "Tree":
        return ""
    out, fall = plantlife.value(project, t, "LeafOut")[0], plantlife.value(project, t, "LeafFall")[0]
    return plantlife.habit(out, fall)


def symbol_for(project, t, folder) -> str:
    """The office symbol a species' plants are drawn with in QGIS, "" for Ridge's own plan symbol: its own choice
    when the database has it, else the office's default for its kind when the database has that."""
    have = set(names(folder))
    if not have or t is None:
        return ""
    mine = own(t)
    if mine == NONE:
        return ""
    if mine in have:
        return mine
    default = DEFAULTS.get(kind_of(project, t), "")
    return default if default in have else ""


def choices(folder) -> list:
    """[(value, label)] for a species' Office symbol pulldown ([] with no database)."""
    have = names(folder)
    if not have:
        return []
    return [("", "By its kind (the office's default)"), (NONE, "None: Ridge's plan symbol")] + [(n, n) for n in have]
