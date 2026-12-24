"""The Ridge menu in QGIS (0.43, Fen 261209): in the main menu bar (before Help), on the map's right-click menu, and
the tabs by the mouse (Alt+3: a small menu, each tab with its sections). What is in each is ridge_core.panel's MENU,
MENU_TOP and CONTEXT_MENU, the same as Blender's; this draws it with the panel's own buttons and methods."""

from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QMenu

from .ridge_core import log as ridge_log
from .ridge_core import panel


def _do(dock, e):
    """What an entry does in QGIS: the panel's own button or method."""
    if e.startswith("tab:"):
        return lambda: dock.show_tab(e[4:])
    buttons = {"new": "new_btn", "open": "open_btn", "reload": "reload_btn", "save": "save_btn",
               "save_as": "save_as_btn", "flatten": "flatten_btn", "close": "close_btn", "refresh": "refresh_btn",
               "undo": "undo_btn", "redo": "redo_btn",
               "hud": "hud_btn", "cad_export": "cad_export_btn", "cad_refresh": "cad_refresh_btn"}  # fmt: skip
    if e in buttons:
        return lambda: getattr(dock, buttons[e]).click()
    if e == "station_labels":
        return lambda: _toggle(getattr(dock, "station_labels_button", None))
    if e == "work_area_on":
        return lambda: _toggle_box(dock.sections.get("work_area"))
    if e == "sections_on":
        return lambda: _toggle_box(dock.sections.get("sections"))
    if e == "sections_menu":
        return lambda: dock.sections_menu() if hasattr(dock, "sections_menu") else None
    if e == "tabs_pie":
        return lambda: tabs_by_mouse(dock)
    if e == "copy_diagnostics":
        return lambda: dock.copy_diagnostics() if hasattr(dock, "copy_diagnostics") else None
    if e == "check_project":  # (0.104.2)
        return lambda: _check(dock)
    if e == "check_fix":
        return lambda: dock.result("INFO", dock.session.check_fix()) if dock.session else None
    if e.startswith("help_"):  # (0.104.2) Manual, What's new, Shortcuts, Report a problem: a page in the browser
        return lambda: open_help(e)
    return None


def _check(dock) -> None:
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtGui import QDesktopServices

    if dock.session is None:
        return
    said, page = dock.session.check_project("qgis")
    dock.result("INFO", said)
    if page:
        QDesktopServices.openUrl(QUrl(page))


def open_help(e) -> None:
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtGui import QDesktopServices

    from .ridge_core import helpdocs

    QDesktopServices.openUrl(QUrl(helpdocs.url(e, "qgis")))


def _toggle(btn):
    if btn is not None:
        btn.setChecked(not btn.isChecked())


def _toggle_box(box):
    if box is not None and box.isCheckable():
        box.setChecked(not box.isChecked())


def fill(dock, menu, entries) -> int:
    """Add these entries to a QMenu. Returns how many were added."""
    n = 0
    for e in entries:
        if e == "-":
            menu.addSeparator()
            continue
        do = _do(dock, e)
        if do is None:
            ridge_log.note(f"The Ridge menu's “{e}” has nothing to do in QGIS: left out")
            continue
        act = menu.addAction(panel.menu_label(e))
        act.setToolTip(panel.TIPS.get(e, ""))
        act.setObjectName(f"ridge_menu_{e}")

        def run(_checked=False, d=do, what=e):
            try:
                d()
            except Exception as err:  # never silently
                dock._report(err)
                ridge_log.caught(err, f"the Ridge menu's {what}")

        act.triggered.connect(run)
        n += 1
    return n


def build(dock, parent=None) -> QMenu:
    """The whole Ridge menu: its top entries, then a sub-menu a heading."""
    m = QMenu("Ridge", parent)
    m.setObjectName("ridge_menu")
    fill(dock, m, panel.MENU_TOP)
    m.addSeparator()
    for heading, entries in panel.MENU:
        fill(dock, m.addMenu(heading), entries)
    return m


def install(dock):
    """The menu in QGIS's menu bar (before Help), the map's right-click entries, the tabs' shortcut."""
    iface = dock.iface
    if iface is None:
        return None
    win = iface.mainWindow()
    if win is None:  # (QGIS without its window: no menu bar to put it in; 0.104.0, found by the strict mode)
        return None
    bar = win.menuBar()
    menu = build(dock, bar)
    help_menu = next((a for a in bar.actions() if a.text().replace("&", "") == "Help"), None)
    if help_menu is not None:
        bar.insertMenu(help_menu, menu)
    else:
        bar.addMenu(menu)
    dock.ridge_menu = menu
    canvas = iface.mapCanvas()
    if hasattr(canvas, "contextMenuAboutToShow"):  # (QGIS 3.16 and later)
        canvas.contextMenuAboutToShow.connect(lambda m, _e: context(dock, m))
    from qgis.PyQt.QtGui import QAction, QKeySequence

    # 0.105.30 (Fen 261223: "Alt 3 for pop up menu, and Alt ~ for the info menu ... changable in the settings"): each
    # an action registered with QGIS (Settings > Keyboard Shortcuts, search "Ridge": QGIS keeps a changed key). An
    # action fires its shortcut only from a widget it is in (0.91.0, Fen 261217: "nothing in QGIS"): added to the
    # main window
    def keyed(name, key, call):
        a = QAction(name, iface.mainWindow())
        a.setShortcut(QKeySequence(key))
        a.triggered.connect(call)
        a.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        iface.mainWindow().addAction(a)
        iface.registerMainWindowAction(a, key)
        return a

    (pop, click) = (keyed(*k) for k in keys(dock))
    act, dock.click_action = pop, click
    dock.tabs_action = act
    return menu


def keys(dock) -> list:
    """The keys Ridge sets here beside Refresh's (plugin.py): [(the action's name in QGIS's Keyboard Shortcuts, its
    key, what it does)] (0.105.30)."""
    return [
        ("Ridge: pop-up menu", panel.TABS_KEY, lambda: tabs_by_mouse(dock)),
        ("Ridge: Click for options", panel.HUD_KEY, lambda: dock.hud_btn.click()),
    ]


def remove(dock):
    menu = getattr(dock, "ridge_menu", None)
    if menu is not None and dock.iface is not None:
        dock.iface.mainWindow().menuBar().removeAction(menu.menuAction())
        menu.deleteLater()
        dock.ridge_menu = None
    for name in ("tabs_action", "click_action"):  # (0.105.30: Click for options' key too)
        act = getattr(dock, name, None)
        if act is not None and dock.iface is not None:
            try:
                dock.iface.mainWindow().removeAction(act)
                dock.iface.unregisterMainWindowAction(act)
            except Exception as e:  # noqa: BLE001
                ridge_log.caught(e, "unregistering one of Ridge's keys")
            setattr(dock, name, None)


def context(dock, menu) -> int:
    """Ridge's entries at the end of the map's right-click menu."""
    if dock.session is None or dock.session.project is None:
        return 0
    menu.addSeparator()
    sub = menu.addMenu("Ridge")
    return fill(dock, sub, panel.CONTEXT_MENU)


def tabs_by_mouse(dock, at=None):
    """The pop-up menu (Alt+3; 0.91.0, Fen 261217: "a menu of the top panels ... when you click on one of them,
    a second tier menu comes up of all the carrot panels under that tab"): each tab a menu of its sections; choosing
    a section opens it, choosing the tab's own first entry shows the tab."""
    from qgis.PyQt.QtGui import QCursor

    m = QMenu(dock)
    m.setObjectName("ridge_popup_menu")
    for key, label, secs in panel.popup_tabs("qgis"):
        sub = m.addMenu(label)
        sub.setToolTip(panel.TAB_TIPS.get(key, ""))
        show = sub.addAction(f"Show {label}")
        show.triggered.connect(lambda _c=False, k=key: dock.show_tab(k))
        sub.addSeparator()
        for sk, title in secs:
            if sk not in getattr(dock, "sections", {}):
                continue
            act = sub.addAction(title)
            act.setObjectName(f"ridge_popup_{sk}")
            act.triggered.connect(lambda _c=False, k=sk: dock.show_alone(k))  # (0.105.40: alone in the panel)
    if at is not False:
        m.popup(at or QCursor.pos())
    return m
