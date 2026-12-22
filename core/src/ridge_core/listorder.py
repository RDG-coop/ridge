"""The order a person put a panel list in (point clouds, entourage, context, analyses).

Terrain operations have a meaning to their order (they run from the top down) and keep it
in their own Order property. The other lists are ordered only for the person's convenience,
so the order is kept in one place for the whole project (property set Ridge_ListOrder on
the IfcProject, one JSON list of ids per list) and both apps show the same order. Items not
in the stored order (new ones) follow in their natural order.
"""

from __future__ import annotations

import json

from .pset_cache import cached_pset

PSET = "Ridge_ListOrder"


class ListOrder:
    """The stored order of one list ("point_clouds", "objects", "context", "analyses")."""

    def __init__(self, project, key: str):
        self.project, self.key = project, key

    def ids(self) -> list:
        p = cached_pset(self.project.ifc_project, PSET) or {}
        try:
            return list(json.loads(p.get(self.key) or "[]"))
        except ValueError:
            return []

    def set(self, ids) -> None:
        ids = [str(i) for i in ids]
        if ids != self.ids():
            self.project._set_pset(self.project.ifc_project, PSET, {self.key: json.dumps(ids)})

    def apply(self, items, key=lambda it: it.id) -> list:
        """items sorted: stored ones first in the stored order, then the rest as they came."""
        rank = {i: n for n, i in enumerate(self.ids())}
        return sorted(items, key=lambda it: (0, rank[key(it)]) if key(it) in rank else (1, 0))

    def move(self, ident, step: int, current: list) -> bool:
        """Move ident up (-1) or down (+1) in the list as currently shown."""
        ids = list(current)
        if ident not in ids:
            return False
        i = ids.index(ident)
        j = i + step
        if not 0 <= j < len(ids):
            return False
        ids[i], ids[j] = ids[j], ids[i]
        self.set(ids)
        return True
