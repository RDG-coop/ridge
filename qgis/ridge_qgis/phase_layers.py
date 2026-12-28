"""Read-only per-phase and per-iteration layer groups, Map Themes, and stale warnings in QGIS.

Each opted-in phase Base or unpromoted iteration gets a read-only group ``Phase: <name>`` or
``Phase: <phase> — <iteration>`` under ``Layout phases``, keeping the active editing group
(``Ridge: <project> [...]``) and ``reconcile.py`` untouched. Phase/iteration layers carry
``ridge/phase_role`` (never ``ridge/role``) so active-workspace lookups and edit diffs ignore
them, seed a ``Ridge Overlay`` named style alongside ``Ridge Default``, and stay linked across
``.qgz`` reopens by preserving QGIS layer IDs.
"""

from __future__ import annotations

import json

from qgis.core import QgsLayerTreeGroup, QgsMapThemeCollection, QgsProject

from .layers import ROLE, LayersMixin
from .ridge_core import log as ridge_log
from .ridge_core import phases, regrade, states
from .ridge_core.naming import Names

PHASE_ROOT_MARK = "ridge/phase_root"
PHASE_GROUP_MARK = "ridge/phase_group"
PHASE_ROLE = "ridge/phase_role"
ENTRY = "layout_phases"
STATE_PREFIX = "state_"

# Site-wide roles that stay in the main Ridge group and are kept visible in phase Map Themes
SITE_WIDE_PREFIXES = ("context:", "cad:", "soil_", "analysis:", "result:")
SITE_WIDE_ROLES = ("test_pits", "section_lines", "plan_cut", "wind", "cloud_hidden")


def layout_targets(project) -> list[dict]:
    """Ordered layout view targets: each phase's Base (`key = pid`) followed by its unpromoted
    iterations (`key = f'state_{sid}'`)."""
    if project is None:
        return []
    out: list[dict] = []
    for ph in phases.phases(project):
        pid = ph["id"]
        pname = ph["name"]
        for st, depth in states.tree(project, pid):
            if depth == 0 and st["id"] == ph["base"]:
                out.append(
                    {
                        "key": pid,
                        "pid": pid,
                        "sid": st["id"],
                        "phase_name": pname,
                        "state_name": None,
                        "depth": 0,
                        "is_base": True,
                    }
                )
            else:
                out.append(
                    {
                        "key": f"{STATE_PREFIX}{st['id']}",
                        "pid": pid,
                        "sid": st["id"],
                        "phase_name": pname,
                        "state_name": st["name"],
                        "depth": max(1, depth),
                        "is_base": False,
                    }
                )
    return out


def resolve_target(project, key: str) -> dict | None:
    """Resolve a layout target key (`pid` or `state_<sid>`) to its phase/state descriptor."""
    for t in layout_targets(project):
        if t["key"] == key:
            return t
    return None


def enabled_phases(project=None) -> list[str]:
    """Opted-in layout target keys (phase IDs and `state_<sid>` iterations, kept with the QGIS project)."""
    raw, ok = QgsProject.instance().readEntry("ridge", ENTRY, "")
    if not (ok and raw):
        return []
    try:
        ids = [str(x) for x in json.loads(raw) if x]
    except (TypeError, ValueError):
        return []
    if project is not None:
        valid = {t["key"] for t in layout_targets(project)}
        ids = [key for key in ids if key in valid]
    return list(dict.fromkeys(ids))


def set_enabled_phases(pids: list[str]) -> None:
    clean = list(dict.fromkeys(str(p) for p in pids if p))
    QgsProject.instance().writeEntry("ridge", ENTRY, json.dumps(clean))


def set_phase_enabled(pid: str, on: bool, project=None) -> list[str]:
    cur = enabled_phases(project)
    if on and pid not in cur:
        cur.append(pid)
    elif not on and pid in cur:
        cur = [x for x in cur if x != pid]
    set_enabled_phases(cur)
    return cur


def _role_parts(layer) -> tuple[str, str] | None:
    raw = str(layer.customProperty(PHASE_ROLE) or "")
    if ":" not in raw:
        return None
    pid, _, role = raw.partition(":")
    return (pid, role) if pid and role else None


def adopt_existing(session) -> None:
    """Re-link phase-group layers already in the QGIS project so layer IDs and Map Themes survive reopen."""
    if not hasattr(session, "phase_layers") or session.phase_layers is None:
        session.phase_layers = {}
    for lyr in QgsProject.instance().mapLayers().values():
        parts = _role_parts(lyr)
        if parts is None:
            continue
        pid, role = parts
        session.phase_layers.setdefault(pid, {})[role] = lyr.id()


def _layouts_root(project, create: bool = True) -> QgsLayerTreeGroup | None:
    from .ridge_core import util

    root = QgsProject.instance().layerTreeRoot()
    here = str(project.path)
    name = util.file_name(here)
    found = [
        g
        for g in root.findGroups(True)
        if g.customProperty(PHASE_ROOT_MARK)
        and util.file_name(str(g.customProperty(PHASE_ROOT_MARK))) == name
    ]
    if found:
        keep = max(found, key=lambda g: len(g.findLayers()))
        keep.setCustomProperty(PHASE_ROOT_MARK, here)
        if keep.name() != Names.PHASE_LAYOUTS_GROUP:
            keep.setName(Names.PHASE_LAYOUTS_GROUP)
        return keep
    if not create:
        return None
    g = root.addGroup(Names.PHASE_LAYOUTS_GROUP)
    g.setCustomProperty(PHASE_ROOT_MARK, here)
    return g


class PhaseView(LayersMixin):
    """Read-only LayersMixin view bound to one phase Base or unpromoted iteration (`key`)."""

    _read_only_view = True

    def __init__(self, session, target_key: str):
        self._session = session
        target = resolve_target(session.project, target_key)
        if target is None:
            raise KeyError(target_key)
        self._key = target["key"]
        self._pid = target["pid"]
        self.project = session.project
        self.sid = target["sid"]
        self._state_name = target["state_name"]
        self.layers = session.phase_layers.setdefault(self._key, {})
        self.loaded = {}
        self.saved_styles = session.saved_styles

    def __getattr__(self, name):
        return getattr(self._session, name)

    def phase_id(self) -> str:
        return self._pid

    def _role_prop(self) -> str:
        return PHASE_ROLE

    def _role_value(self, role: str) -> str:
        return f"{self._key}:{role}"

    def _style_key(self, role: str) -> str:
        return f"phase:{self._key}:{role}"

    def _plant_life(self, shown) -> dict:
        return self._session.timeline.plant_life_for_phase(shown, self._pid)

    def layers_of_role(self, role) -> list:
        want = self._role_value(role)
        return [lyr for lyr in QgsProject.instance().mapLayers().values() if lyr.customProperty(PHASE_ROLE) == want]

    def _is_stale(self) -> bool:
        return self.sid in regrade.stale_states(self.project)

    def _phase_name(self) -> str:
        return phases.phase(self.project, self._pid)["name"]

    def _find_group(self):
        top = _layouts_root(self.project, create=False)
        if top is None:
            return None
        return next((g for g in top.children() if isinstance(g, QgsLayerTreeGroup) and g.customProperty(PHASE_GROUP_MARK) == self._key), None)

    def _root_group(self) -> QgsLayerTreeGroup:
        top = _layouts_root(self.project, create=True)
        g = self._find_group()
        want = Names.phase_group(self._phase_name(), stale=self._is_stale(), state_name=self._state_name)
        if g is not None:
            if g.name() != want:
                g.setName(want)
            return g
        order = [t["key"] for t in layout_targets(self.project)]
        idx = order.index(self._key) if self._key in order else len(order)
        pos = sum(
            1
            for c in top.children()
            if isinstance(c, QgsLayerTreeGroup)
            and c.customProperty(PHASE_GROUP_MARK) in order[:idx]
        )
        g = top.insertGroup(pos, want)
        g.setCustomProperty(PHASE_GROUP_MARK, self._key)
        return g

    def _signature(self) -> tuple:
        p = self.project
        ph = phases.phase(p, self._pid)
        reg_sig = states.StateRegistry.of(p).signature(self.sid)
        c = self._session.contours
        return (
            self.sid,
            ph["name"],
            ph["start"],
            phases.phase_date(p, self._pid),
            reg_sig,
            self._is_stale(),
            getattr(self._session, "edit_count", 0),
            bool(getattr(self._session, "view_dirty", False)),
            bool(self._session.timeline.timeline_on),
            int(self._session.timeline.season_day),
            bool(self._session.plants.plant_labels_on),
            bool(self._session.plants.canopy_outline_on),
            bool(self._session.structures.structure_labels_on),
            bool(self._session.structures.structure_outline_on),
            self._session.compare_to,
            self._session.cutfill_threshold_value(),
            bool(c.new_contours_on),
            c.contours_major,
            c.contours_minor,
            c.contours_major_outside,
            c.contours_minor_outside,
            c.contour_labels_major,
            c.contour_labels_minor,
            c.contour_labels_major_every,
            c.contour_labels_minor_every,
            tuple(sorted(self._session.view_hidden())),
        )

    def _all_alive(self) -> bool:
        if not self.layers:
            return False
        qp = QgsProject.instance()
        return all(qp.mapLayer(lid) is not None for lid in self.layers.values())

    def sync(self, force: bool = False) -> set[str]:
        sig = self._signature()
        keys = self._session.__dict__.setdefault("_phase_sync_keys", {})
        group = self._root_group()
        if not force and keys.get(self._key) == sig and self._all_alive():
            return set(self.layers)

        p = self.project
        oe, on, oh = p.origin
        roles = {
            "areas",
            "linears",
            "targets",
            "plants",
            "plant_outlines",
            "plant_lines",
            "plant_canopy",
            "terrain:finished",
        }
        self._load_grading("group:terrain", oe, on, oh, extras=False)
        self._load_plants("group:planting", oe, on, oh)
        if self.load_hardscape("group:hardscape") is not None:
            roles.add("hardscape")
            roles |= {r for r in ("hardscape_seams", "hardscape_panels") if self.layer(r) is not None}
        if self.load_retaining_walls("group:hardscape") is not None:
            roles.add("retaining_walls")
        roles |= self.load_planting_areas("group:planting")
        roles |= self.load_clearings("group:planting")
        try:
            roles |= self._load_protected("group:planting")
        except Exception as e:
            ridge_log.caught(e, "marking protected trees in layout phase")
        roles |= self.load_buildings("group:hardscape")
        roles |= self.load_ground_rings("group:planting")

        prepared = self.prepare_display(sid=self.sid)
        tg = "group:terrain"
        src, fmt = prepared["FINISHED"]
        self._sync_terrain("terrain:finished", Names.layer("terrain:finished"), src, fmt, True, tg)
        if prepared.get("CONTOURS_FINISHED"):
            from . import styles

            self._sync_file_layer(
                "contours:finished", Names.layer("contours:finished"), prepared["CONTOURS_FINISHED"],
                styles.style_contours, True, tg,
            )
            roles.add("contours:finished")
        for key, role, style_name in (
            ("CUTFILL", "terrain:cutfill", "style_cut_fill"),
            ("CUTFILL_OUTLINE", "terrain:cutfill_outline", "style_cut_fill_outline"),
        ):
            if prepared.get(key):
                from . import styles

                into = self._part_group("group:cutfill", tg)
                self._sync_file_layer(role, Names.layer(role), prepared[key], getattr(styles, style_name), False, into)
                roles.add(role)
        if any(r in roles for r in self.CUTFILL_ROLES):
            self._gather(self.CUTFILL_ROLES, self._part_group("group:cutfill", tg))
        if self.load_new_contours(tg) is not None:
            roles.add("terrain:new_contours")

        for role, lid in list(self.layers.items()):
            if role not in roles:
                if QgsProject.instance().mapLayer(lid) is not None:
                    QgsProject.instance().removeMapLayer(lid)
                del self.layers[role]

        self.apply_contour_extent()
        group.setName(Names.phase_group(self._phase_name(), stale=self._is_stale(), state_name=self._state_name))
        keys[self._key] = sig
        return roles


def _remove_phase(session, pid: str) -> None:
    qp = QgsProject.instance()
    by_role = getattr(session, "phase_layers", {}).pop(pid, {})
    for lid in by_role.values():
        if qp.mapLayer(lid) is not None:
            qp.removeMapLayer(lid)
    for lyr in list(qp.mapLayers().values()):
        parts = _role_parts(lyr)
        if parts and parts[0] == pid:
            qp.removeMapLayer(lyr.id())
    getattr(session, "_phase_sync_keys", {}).pop(pid, None)
    if session.project is not None:
        top = _layouts_root(session.project, create=False)
        if top is not None:
            for g in list(top.children()):
                if isinstance(g, QgsLayerTreeGroup) and g.customProperty(PHASE_GROUP_MARK) == pid:
                    top.removeChildNode(g)
            if not top.children():
                top.parent().removeChildNode(top)


def remove_all(session) -> None:
    """Remove all read-only phase groups and layers (closing the project)."""
    qp = QgsProject.instance()
    for pid in list(getattr(session, "phase_layers", {})):
        _remove_phase(session, pid)
    for lyr in list(qp.mapLayers().values()):
        if lyr.customProperty(PHASE_ROLE):
            qp.removeMapLayer(lyr.id())
    if session.project is not None:
        top = _layouts_root(session.project, create=False)
        if top is not None and not top.children():
            top.parent().removeChildNode(top)
    session.__dict__.pop("_phase_sync_keys", None)


def _is_site_wide(role: str) -> bool:
    return bool(role) and (role.startswith(SITE_WIDE_PREFIXES) or role in SITE_WIDE_ROLES)


THEME_SEEDED_PREFIX = "phase_theme_seeded"


def _theme_seeded_lids(pid: str) -> set[str] | None:
    raw, ok = QgsProject.instance().readEntry("ridge", f"{THEME_SEEDED_PREFIX}/{pid}", "")
    if not (ok and raw):
        return None
    try:
        return {str(x) for x in json.loads(raw) if x}
    except (TypeError, ValueError):
        return None


def _set_theme_seeded_lids(pid: str, lids: set[str]) -> None:
    QgsProject.instance().writeEntry("ridge", f"{THEME_SEEDED_PREFIX}/{pid}", json.dumps(sorted(lids)))


def sync_phase_themes(session, enabled: list[str] | None = None) -> None:
    """Create or update `Ridge: <Phase>` (or `Ridge: <Phase> — <Iteration>`) Map Themes without touching user themes.

    Remember which layer IDs were already seeded per view key so turning a layer off inside
    a Ridge theme (e.g. via QGIS or an external Theme Organizer) is preserved across syncs,
    while newly added layers for that phase/iteration are still included automatically.
    """
    p = session.project
    if p is None:
        return
    from . import styles

    enabled = enabled_phases(p) if enabled is None else list(enabled)
    qp = QgsProject.instance()
    themes = qp.mapThemeCollection()
    root = qp.layerTreeRoot()
    by_key = {t["key"]: t for t in layout_targets(p)}

    # Collect layers belonging to layout groups and active workspace
    phase_lids = {lid for key in enabled for lid in session.phase_layers.get(key, {}).values()}
    active_phase_lids = {
        lid for role, lid in session.layers.items() if not _is_site_wide(role)
    }

    for key in enabled:
        target = by_key.get(key)
        if not target:
            continue
        theme_name = Names.phase_theme(target["phase_name"], state_name=target["state_name"])
        my_lids = set(session.phase_layers.get(key, {}).values())
        rec = QgsMapThemeCollection.MapThemeRecord()
        if themes.hasMapTheme(theme_name):
            old = themes.mapThemeState(theme_name)
            kept_records = []
            seen_lids = set()
            for lr in old.layerRecords():
                lyr = lr.layer()
                if lyr is None:
                    continue
                lid = lyr.id()
                if lid in active_phase_lids or (lid in phase_lids and lid not in my_lids):
                    continue
                kept_records.append(lr)
                seen_lids.add(lid)
            seeded = _theme_seeded_lids(key)
            if seeded is None:
                seeded = seen_lids & my_lids
            else:
                seeded = (seeded & my_lids) | (seen_lids & my_lids)
            for lid in my_lids:
                if lid in seen_lids or lid in seeded:
                    continue
                lyr = qp.mapLayer(lid)
                node = root.findLayer(lid) if lyr is not None else None
                if lyr is not None and (node is None or node.itemVisibilityChecked()):
                    lr = QgsMapThemeCollection.MapThemeLayerRecord(lyr)
                    lr.usingCurrentStyle = True
                    lr.currentStyle = styles.ensure_default_style(lyr)
                    kept_records.append(lr)
                    seeded.add(lid)
            rec.setLayerRecords(kept_records)
            themes.update(theme_name, rec)
            _set_theme_seeded_lids(key, seeded)
            continue

        # New theme: visible non-Ridge layers + visible site-wide Ridge layers + this view's visible layers
        records = []
        seeded = set()
        for node in root.findLayers():
            lyr = node.layer()
            if lyr is None or not node.itemVisibilityChecked():
                continue
            lid = lyr.id()
            if lid in active_phase_lids or (lid in phase_lids and lid not in my_lids):
                continue
            ridge_role = str(lyr.customProperty(ROLE) or "")
            if ridge_role and not _is_site_wide(ridge_role):
                continue
            lr = QgsMapThemeCollection.MapThemeLayerRecord(lyr)
            if lid in my_lids:
                lr.usingCurrentStyle = True
                lr.currentStyle = styles.ensure_default_style(lyr)
                seeded.add(lid)
            records.append(lr)
        rec.setLayerRecords(records)
        themes.insert(theme_name, rec)
        _set_theme_seeded_lids(key, seeded)


def sync_enabled(session, force: bool = False) -> list[str]:
    """Sync all opted-in phase/iteration layout groups and their `Ridge:` Map Themes."""
    p = session.project
    if p is None:
        return []
    if not hasattr(session, "phase_layers") or session.phase_layers is None:
        session.phase_layers = {}
    enabled = enabled_phases(p)
    order = [t["key"] for t in layout_targets(p)]
    for key in list(session.phase_layers):
        if key not in enabled:
            _remove_phase(session, key)
    top = _layouts_root(p, create=False)
    if top is not None:
        for g in list(top.children()):
            mark = g.customProperty(PHASE_GROUP_MARK) if isinstance(g, QgsLayerTreeGroup) else None
            if mark and mark not in enabled:
                top.removeChildNode(g)
        if not top.children() and not enabled:
            top.parent().removeChildNode(top)
    for key in order:
        if key in enabled:
            PhaseView(session, key).sync(force=force)
    if enabled:
        sync_phase_themes(session, enabled)
    return enabled


def order_layers(session, phase_tree: list) -> list:
    """Order layout view layers: later phases/iterations on top of earlier ones, linework over terrain."""
    if not phase_tree or session.project is None:
        return []
    from .ridge_core import draworder

    order = [t["key"] for t in layout_targets(session.project)]
    line_ranks = {r: n for n, r in enumerate(LayersMixin.LINES_ON_TOP)}
    kind_order = {k: i for i, k in enumerate(draworder.order(session.project))}

    def key(lyr):
        parts = _role_parts(lyr)
        if parts is None:
            return (999, 999, 999)
        tkey, role = parts
        t_rank = -(order.index(tkey) if tkey in order else -1)  # later target first (top)
        if role in line_ranks and role not in draworder.ROLES["contours"]:
            return (t_rank, 0, line_ranks[role])
        if role in draworder.ROLES["contours"]:
            return (t_rank, 1, kind_order.get("contours", 99))
        if role in LayersMixin.PAVING:
            return (t_rank, 1, kind_order.get("hardscape", 99))
        if role.startswith("terrain:"):
            return (t_rank, 1, kind_order.get("terrain", 99))
        kind = draworder.kind_of_role(role)
        return (t_rank, 1, kind_order.get(kind, 50))

    return sorted(phase_tree, key=key)


def stale_phases_in_layout(session, layout) -> list[str]:
    """Enabled layout target keys referenced by `layout` (or any enabled target) that are currently stale."""
    if session is None or session.project is None:
        return []
    stale_sids = set(regrade.stale_states(session.project))
    enabled = enabled_phases(session.project)
    by_key = {t["key"]: t for t in layout_targets(session.project)}
    stale_enabled = [key for key in enabled if key in by_key and by_key[key]["sid"] in stale_sids]
    if not stale_enabled or layout is None:
        return stale_enabled
    try:
        from qgis.core import QgsLayoutItemMap

        by_theme = {
            Names.phase_theme(t["phase_name"], state_name=t["state_name"]): t["key"]
            for t in by_key.values()
        }
        stale_set = set(stale_enabled)
        found = []
        any_map = False
        for item in layout.items():
            if not isinstance(item, QgsLayoutItemMap):
                continue
            any_map = True
            preset = item.followVisibilityPresetName() if item.followVisibilityPreset() else ""
            if preset in by_theme and by_theme[preset] in stale_set:
                found.append(by_theme[preset])
            for lyr in item.layers():
                parts = _role_parts(lyr)
                if parts and parts[0] in stale_set:
                    found.append(parts[0])
        if found:
            return [key for key in stale_enabled if key in set(found)]
        return stale_enabled if any_map else []
    except Exception as e:  # never silently
        ridge_log.caught(e, "checking stale phases in layout")
        return stale_enabled


def _stale_names(project, keys: list[str]) -> str:
    by_key = {t["key"]: t for t in layout_targets(project)}
    names = []
    for k in keys:
        t = by_key.get(k)
        if not t:
            names.append(k)
        elif t["state_name"]:
            names.append(f"{t['phase_name']} — {t['state_name']}")
        else:
            names.append(t["phase_name"])
    return ", ".join(names)


def install_designer_hooks(dock) -> None:
    """Connect to iface.layoutDesignerOpened once to warn/prompt before printing stale phase layouts."""
    iface = getattr(dock, "iface", None)
    if iface is None or getattr(dock, "_layout_hooked", False):
        return
    sig = getattr(iface, "layoutDesignerOpened", None)
    if sig is None:
        return
    dock._layout_hooked = True
    sig.connect(lambda designer: on_layout_designer_opened(dock, designer))


def on_layout_designer_opened(dock, designer) -> None:
    """Show a stale-phase banner in the Layout Designer and guard its Print/Export actions."""
    s = getattr(dock, "session", None)
    if s is None or s.project is None or designer is None:
        return
    layout = designer.layout() if hasattr(designer, "layout") else None
    stale_pids = stale_phases_in_layout(s, layout)
    if stale_pids:
        names = _stale_names(s.project, stale_pids)
        msg = f"Ridge layout phase(s) out of date: {names}. Rebuild stale terrain before printing."
        try:
            from qgis.core import Qgis

            bar = designer.messageBar() if hasattr(designer, "messageBar") else dock.iface.messageBar()
            if bar is not None:
                bar.pushMessage("Ridge", msg, Qgis.MessageLevel.Warning, 8)
        except Exception as e:
            ridge_log.caught(e, "layout designer stale warning")
    _hook_designer_actions(dock, designer)


def _hook_designer_actions(dock, designer) -> None:
    from qgis.PyQt.QtWidgets import QMessageBox

    actions = []
    for getter in ("layoutToolbar", "layoutMenu", "actionsToolbar"):
        w = getattr(designer, getter, lambda: None)()
        if w is not None and hasattr(w, "actions"):
            actions.extend(w.actions())
    for act in actions:
        if act.property("ridge_layout_hooked"):
            continue
        name = (act.objectName() or "").lower()
        text = (act.text() or "").lower()
        is_export = any(k in name or k in text for k in ("print", "exportpdf", "exportimage", "exportsvg", "export as"))
        if not is_export:
            continue
        act.setProperty("ridge_layout_hooked", True)
        # Intercept triggered(bool) before QGIS's own slot runs by wrapping connected behavior via prompt flag
        orig_triggers = []
        try:
            # Qt doesn't expose connected slots directly; instead attach a high-priority aboutToShow/hovered check
            # OR intercept via an event filter / menu wrapper. For QActions, we connect a pre-check on triggered
            # only if we can cancel, so we wrap trigger() via QAction subclassing? No: wrap toolbutton / menu!
            pass
        except Exception:
            pass
        orig_triggers.append(act)

    # Intercept menu/toolbar clicks via Qt event filter on the designer window so we can prompt BEFORE export starts
    win = designer.window() if hasattr(designer, "window") else None
    if win is None or win.property("ridge_event_hooked"):
        return
    from qgis.PyQt.QtCore import QEvent, QObject
    from qgis.PyQt.QtWidgets import QMenu, QToolButton

    class _PrintGuard(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.MouseButtonPress and isinstance(obj, QToolButton):
                act = obj.defaultAction()
                if act is not None and act.property("ridge_layout_hooked"):
                    if not _confirm_export(dock, designer, QMessageBox):
                        return True
            elif ev.type() == QEvent.Type.MouseButtonRelease and isinstance(obj, QMenu):
                act = obj.activeAction()
                if act is not None and act.property("ridge_layout_hooked"):
                    if not _confirm_export(dock, designer, QMessageBox):
                        obj.close()
                        return True
            return False

    guard = _PrintGuard(win)
    win.setProperty("ridge_event_hooked", True)
    win._ridge_print_guard = guard
    for tb_name in ("layoutToolbar", "actionsToolbar", "layoutMenu"):
        w = getattr(designer, tb_name, lambda: None)()
        if w is not None:
            w.installEventFilter(guard)
            for child in w.findChildren(QToolButton):
                child.installEventFilter(guard)


def _confirm_export(dock, designer, QMessageBox) -> bool:
    s = getattr(dock, "session", None)
    if s is None or s.project is None:
        return True
    layout = designer.layout() if hasattr(designer, "layout") else None
    stale_pids = stale_phases_in_layout(s, layout)
    if not stale_pids:
        return True
    names = _stale_names(s.project, stale_pids)
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        "Ridge — Stale Layout Phase",
        f"Phase(s) out of date: {names}.\n\nRebuild stale terrain before exporting?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Ignore | QMessageBox.StandardButton.Cancel,
        dock,
    )
    box.button(QMessageBox.StandardButton.Yes).setText("Rebuild && Export")
    box.button(QMessageBox.StandardButton.Ignore).setText("Export Anyway")
    ans = box.exec()
    if ans == QMessageBox.StandardButton.Cancel:
        return False
    if ans == QMessageBox.StandardButton.Yes:
        dock.rebuild_stale_layout_phases()
    return True
